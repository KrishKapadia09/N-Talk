"""Authentication API endpoints for internal users."""
import logging
import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response, Cookie, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from jose import jwt, JWTError
from app.core.limiter import limiter
from app.core.config import settings
from app.db.session import get_db
from app.models.internal_user import InternalUser
from app.services.internal_user_service import InternalUserService, pwd_context
from sqlalchemy import func, select
from app.models.session import ChatSession
from app.models.document import Document
from app.models.database_master import DatabaseMaster
from app.models.analytics import APIUsageAnalytics
from app.utils.token_revocation import is_token_revoked, revoke_token

logger = logging.getLogger(__name__)
router = APIRouter()


def _is_secure_cookie(request: Request) -> bool:
    """Only use secure cookies when the request is truly HTTPS."""
    forwarded_proto = request.headers.get("x-forwarded-proto", "")
    is_https = request.url.scheme == "https" or forwarded_proto.lower().startswith("https")
    return settings.ENVIRONMENT == "production" and is_https


# ======================== JWT Token Helpers ========================

def create_access_token(user_id: str, user_type: str, expire_minutes: Optional[int] = None) -> str:
    """Create a signed JWT access token with expiry and a unique jti (for revocation).

    expire_minutes overrides the default JWT_ACCESS_TOKEN_EXPIRE_MINUTES —
    used for the sliding 30-minute idle-session cookie (see /auth/touch),
    which is a shorter, activity-based expiry distinct from the general
    default used elsewhere (e.g. API-client tokens).
    """
    minutes = expire_minutes if expire_minutes is not None else settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES
    payload = {
        "sub": str(user_id),
        "type": user_type,
        "jti": str(uuid.uuid4()),
        "exp": datetime.now(timezone.utc) + timedelta(minutes=minutes),
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    """
    Decode and verify a JWT access token.

    Returns the payload dict if valid and not revoked, None otherwise.
    """
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None

    jti = payload.get("jti")
    if jti and is_token_revoked(jti):
        return None

    return payload


# Request/Response Models

class LoginRequest(BaseModel):
    email: str = Field(..., description="User email")
    password: str = Field(..., description="User password")


class LoginResponse(BaseModel):
    success: bool
    message: str
    user: Optional[dict] = None


class UserResponse(BaseModel):
    success: bool
    user: Optional[dict] = None


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., description="User's current password, required to authorize the change")
    new_password: str = Field(..., min_length=8, description="New password")

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if not any(c.isupper() for c in v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one digit")
        return v

    @field_validator("new_password")
    @classmethod
    def validate_not_same_as_current(cls, v: str, info) -> str:
        current = info.data.get("current_password")
        if current is not None and v == current:
            raise ValueError("New password must be different from current password")
        return v


# Helper function to get authenticated internal user (for use in other endpoints)
async def get_authenticated_internal_user(
    db: AsyncSession = Depends(get_db),
    session_token: Optional[str] = Cookie(None)
) -> Optional[InternalUser]:
    """
    FastAPI dependency to get authenticated internal user.

    Validates the JWT token stored in the session cookie.
    Returns user if authenticated, None otherwise.
    Does NOT raise exception - allows fallback to API token auth.
    """
    if not session_token:
        return None

    payload = decode_access_token(session_token)
    if not payload:
        return None

    user_id = payload.get("sub")
    if not user_id:
        return None

    service = InternalUserService(db)
    user = await service.get_user_by_id(user_id)

    if not user or not user.is_active:
        return None

    return user


async def require_authenticated_internal_user(
    db: AsyncSession = Depends(get_db),
    session_token: Optional[str] = Cookie(None)
) -> InternalUser:
    """
    FastAPI dependency to require authenticated internal user.

    Raises 401 if not authenticated.
    """
    user = await get_authenticated_internal_user(db, session_token)

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please login."
        )

    return user


async def require_admin_user(
    user: InternalUser = Depends(require_authenticated_internal_user)
) -> InternalUser:
    """
    FastAPI dependency to require admin user.

    Raises 403 if user is not admin.
    """
    if not user.is_admin():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required"
        )

    return user


def _get_token_payload_from_cookie(session_token: Optional[str]) -> Optional[dict]:
    """Helper to peek at the raw payload (used to grab jti on logout)."""
    if not session_token:
        return None
    try:
        return jwt.decode(session_token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None


# Endpoints

@router.post("/login", response_model=LoginResponse)
@limiter.limit("10/minute")
async def login(
    payload: LoginRequest,
    response: Response,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Login endpoint for internal users.

    Issues a signed JWT token as an httpOnly session cookie.
    """
    service = InternalUserService(db)
    user = await service.authenticate(payload.email, payload.password)

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )

    # Create JWT token — idle-session length (see IDLE_SESSION_TIMEOUT_MINUTES),
    # refreshed on activity by /auth/touch rather than a flat 24h expiry.
    token = create_access_token(str(user.id), user.user_type, expire_minutes=settings.IDLE_SESSION_TIMEOUT_MINUTES)

    # Set cookie with JWT
    response.set_cookie(
        key="session_token",
        value=token,
        max_age=settings.IDLE_SESSION_TIMEOUT_MINUTES * 60,
        httponly=True,
        samesite="lax",
        secure=_is_secure_cookie(request),
        path="/"
    )

    logger.info(f"User logged in: {user.email}")

    return LoginResponse(
        success=True,
        message="Login successful",
        user={
            "id": str(user.id),
            "name": user.name,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "email": user.email,
            "user_type": user.user_type,
            "designation": user.designation,
            "database_master_id": str(user.database_master_id) if user.database_master_id else None,
        }
    )


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    session_token: Optional[str] = Cookie(None)
):
    """
    Logout endpoint.

    Clears the session cookie AND revokes the token's jti so a captured
    cookie can't be replayed after logout, even before natural expiry.
    """
    payload = _get_token_payload_from_cookie(session_token)
    if payload:
        jti = payload.get("jti")
        exp = payload.get("exp")
        if jti:
            revoke_token(jti, exp)

    response.delete_cookie(
        key="session_token",
        path="/",
        httponly=True,
        samesite="lax",
        secure=_is_secure_cookie(request)
    )

    return {"success": True, "message": "Logged out successfully"}


@router.get("/me", response_model=UserResponse)
async def get_current_user(
    db: AsyncSession = Depends(get_db),
    session_token: Optional[str] = Cookie(None)
):
    """
    Get current logged-in user info.

    Returns user data if authenticated, null otherwise.
    """
    if not session_token:
        return UserResponse(success=False, user=None)

    payload = decode_access_token(session_token)
    if not payload:
        return UserResponse(success=False, user=None)

    user_id = payload.get("sub")
    if not user_id:
        return UserResponse(success=False, user=None)

    service = InternalUserService(db)
    user = await service.get_user_by_id(user_id)

    if not user or not user.is_active:
        return UserResponse(success=False, user=None)

    return UserResponse(
        success=True,
        user={
            "id": str(user.id),
            "name": user.name,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "email": user.email,
            "user_type": user.user_type,
            "designation": user.designation,
            "contact_no": user.contact_no,
            "database_master_id": str(user.database_master_id) if user.database_master_id else None,
        }
    )


@router.post("/touch")
@limiter.limit("60/minute")
async def touch_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    session_token: Optional[str] = Cookie(None),
):
    """
    Slide the idle-session cookie forward by IDLE_SESSION_TIMEOUT_MINUTES.

    Called by the frontend on real user activity (click/keypress/scroll —
    see useIdleSessionTimeout on the frontend), NOT on a plain timer, so a
    session that's genuinely in use never expires, but one left idle in a
    background tab logs out after IDLE_SESSION_TIMEOUT_MINUTES. Only
    extends a token that's still currently valid — an already-expired or
    revoked cookie is rejected here rather than silently resurrected.
    """
    if not session_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    payload = decode_access_token(session_token)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    user_id = payload.get("sub")
    user_type = payload.get("type")
    if not user_id or not user_type:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    service = InternalUserService(db)
    user = await service.get_user_by_id(user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    # Retire the old jti — it's about to be superseded, no reason to let a
    # copy of it keep working for its remaining natural life.
    old_jti = payload.get("jti")
    old_exp = payload.get("exp")
    if old_jti:
        revoke_token(old_jti, old_exp)

    new_token = create_access_token(str(user.id), user.user_type, expire_minutes=settings.IDLE_SESSION_TIMEOUT_MINUTES)
    response.set_cookie(
        key="session_token",
        value=new_token,
        max_age=settings.IDLE_SESSION_TIMEOUT_MINUTES * 60,
        httponly=True,
        samesite="lax",
        secure=_is_secure_cookie(request),
        path="/",
    )

    return {"success": True, "expires_in_minutes": settings.IDLE_SESSION_TIMEOUT_MINUTES}


@router.post("/change-password")
@limiter.limit("5/minute")
async def change_password(
    request: Request,
    payload: ChangePasswordRequest,
    db: AsyncSession = Depends(get_db),
    user: InternalUser = Depends(require_authenticated_internal_user),
    session_token: Optional[str] = Cookie(None),
):
    """
    Change password for authenticated user.

    Requires the CURRENT password to be supplied and verified before the
    change is allowed. This closes the account-takeover gap where a stolen
    session cookie alone was previously enough to permanently lock out the
    real account owner.

    On success, revokes the current session token so the user must log in
    again with the new password (standard security hygiene after a
    credential change).
    """
    try:
        if not pwd_context.verify(payload.current_password, user.password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Current password is incorrect"
            )

        # Hash and update password
        user.password = pwd_context.hash(payload.new_password)
        await db.commit()
        await db.refresh(user)

        # Revoke the current token so the old session can't keep being used
        current_payload = _get_token_payload_from_cookie(session_token)
        if current_payload:
            jti = current_payload.get("jti")
            exp = current_payload.get("exp")
            if jti:
                revoke_token(jti, exp)

        logger.info(f"User changed password: {user.email}")

        return {
            "success": True,
            "message": "Password changed successfully. Please log in again."
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error changing password: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to change password"
        )


class WorkspaceStatsResponse(BaseModel):
    success: bool
    sessions: int
    documents: int
    databases: int
    queries: int


@router.get("/workspace-stats", response_model=WorkspaceStatsResponse)
async def get_workspace_stats(
    db: AsyncSession = Depends(get_db),
    user: InternalUser = Depends(require_authenticated_internal_user)
):
    """
    Get dynamic workspace stats for the logged-in user.
    """
    try:
        user_id = user.id

        # 1. Sessions Count
        sessions_query = select(func.count(ChatSession.id)).where(ChatSession.user_id == user_id)
        sessions_res = await db.execute(sessions_query)
        sessions_count = sessions_res.scalar() or 0

        # 2. Documents Count
        docs_query = select(func.count(Document.id)).where(Document.uploaded_by_user_id == user_id)
        docs_res = await db.execute(docs_query)
        docs_count = docs_res.scalar() or 0

        # 3. Databases Count
        if user.user_type == "admin":
            db_query = select(func.count(DatabaseMaster.id)).where(DatabaseMaster.is_active == True)
            db_res = await db.execute(db_query)
            db_count = db_res.scalar() or 0
        else:
            db_count = 1 if user.database_master_id else 0

        # 4. Queries Count
        queries_query = select(func.count(APIUsageAnalytics.id)).where(APIUsageAnalytics.user_id == user_id)
        queries_res = await db.execute(queries_query)
        queries_count = queries_res.scalar() or 0

        return WorkspaceStatsResponse(
            success=True,
            sessions=sessions_count,
            documents=docs_count,
            databases=db_count,
            queries=queries_count
        )
    except Exception as e:
        logger.error(f"Error fetching user workspace stats: {str(e)}")
        return WorkspaceStatsResponse(
            success=False,
            sessions=0,
            documents=0,
            databases=0,
            queries=0
        )
