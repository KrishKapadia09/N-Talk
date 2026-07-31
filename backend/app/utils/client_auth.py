"""Client and Internal User authentication utilities."""
import logging
from typing import Optional
from dataclasses import dataclass
from fastapi import Request, HTTPException, status, Depends, Cookie
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.services.client_service import ClientService
from app.services.internal_user_service import InternalUserService
from app.models.client import ClientMaster
from app.models.internal_user import InternalUser
from app.api.v1.auth import decode_access_token

logger = logging.getLogger(__name__)


@dataclass
class AuthContext:
    """Authentication context containing either internal user or API client."""
    auth_type: str  # 'internal_user' or 'api_client'
    user: Optional[InternalUser] = None
    client: Optional[ClientMaster] = None

    def get_user_id(self) -> Optional[str]:
        """Get user ID for internal users."""
        if self.user:
            return str(self.user.id)
        return None

    def get_client_id(self) -> Optional[str]:
        """Get client ID for API clients."""
        if self.client:
            return str(self.client.id)
        return None

    def is_internal_user(self) -> bool:
        return self.auth_type == 'internal_user'

    def is_api_client(self) -> bool:
        return self.auth_type == 'api_client'

    def is_admin(self) -> bool:
        """Check if authenticated as admin user."""
        return self.user is not None and self.user.is_admin()


def extract_client_token_from_header(request: Request) -> Optional[str]:
    """
    Extract client security token from request header.

    Looks for the token in the 'X-Client-Token' or 'Authorization' header.
    If using Authorization header, it should be in format: 'Bearer <token>'

    Args:
        request: FastAPI Request object

    Returns:
        Security token string or None if not found
    """
    # Check for X-Client-Token header (preferred method for API clients)
    client_token = request.headers.get("X-Client-Token")
    if client_token:
        return client_token

    # Check for Authorization header as fallback
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        return auth_header[7:]  # Remove "Bearer " prefix

    return None


def get_client_token(request: Request) -> Optional[str]:
    """
    Get client security token from request headers only.

    Query parameter tokens are no longer supported for security reasons
    (tokens in URLs leak via logs, browser history, and referrer headers).

    Args:
        request: FastAPI Request object

    Returns:
        Security token string or None if not found
    """
    return extract_client_token_from_header(request)


def validate_client_token(request: Request) -> str:
    """
    Validate that a client token is present in the request.

    Args:
        request: FastAPI Request object

    Returns:
        Valid client token

    Raises:
        HTTPException: If token is missing or invalid
    """
    token = get_client_token(request)

    if not token:
        logger.warning("Client token missing in request")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Client authentication token not provided. Use 'X-Client-Token' header or 'Authorization: Bearer <token>' header.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not isinstance(token, str) or len(token) < 10:
        logger.warning(f"Invalid client token format")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid client authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return token


async def get_authenticated_client(
    request: Request,
    db: AsyncSession = Depends(get_db)
) -> ClientMaster:
    """
    FastAPI dependency to authenticate API client using X-Client-Token header.

    Args:
        request: FastAPI Request object
        db: Database session

    Returns:
        ClientMaster object if authentication successful

    Raises:
        HTTPException: If token is missing, invalid, or client not found/inactive
    """
    # Get and validate token
    token = validate_client_token(request)

    # Fetch client from database
    client_service = ClientService(db)
    client = await client_service.get_client_by_token(token)

    if not client:
        logger.warning(f"Client not found or inactive for token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked client token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    logger.info(f"Client authenticated: {client.client_name}")
    return client


async def get_hybrid_auth(
    request: Request,
    db: AsyncSession = Depends(get_db),
    session_token: Optional[str] = Cookie(None)
) -> AuthContext:
    """
    FastAPI dependency for hybrid authentication.

    Supports both:
    1. Internal users via JWT session cookie
    2. API clients via X-Client-Token header

    Priority: Internal user session > API client token

    Args:
        request: FastAPI Request object
        db: Database session
        session_token: Session cookie (JWT) for internal users

    Returns:
        AuthContext with either user or client

    Raises:
        HTTPException: If neither authentication method succeeds
    """
    # First, try internal user session authentication (JWT cookie)
    if session_token:
        payload = decode_access_token(session_token)
        if payload:
            user_id = payload.get("sub")
            if user_id:
                user_service = InternalUserService(db)
                user = await user_service.get_user_by_id(user_id)

                if user and user.is_active:
                    logger.info(f"Internal user authenticated: {user.email}")
                    return AuthContext(
                        auth_type='internal_user',
                        user=user,
                        client=None
                    )

    # Second, try API client token authentication
    api_token = get_client_token(request)
    if api_token and len(api_token) >= 10:
        client_service = ClientService(db)
        client = await client_service.get_client_by_token(api_token)

        if client:
            logger.info(f"API client authenticated: {client.client_name}")
            return AuthContext(
                auth_type='api_client',
                user=None,
                client=client
            )

    # Neither authentication method succeeded
    logger.warning("No valid authentication provided")
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required. Please login or provide a valid API token.",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_optional_auth(
    request: Request,
    db: AsyncSession = Depends(get_db),
    session_token: Optional[str] = Cookie(None)
) -> Optional[AuthContext]:
    """
    FastAPI dependency for optional authentication.

    Same as get_hybrid_auth but returns None instead of raising exception.
    Useful for endpoints that can work with or without authentication.
    """
    # Try internal user session authentication (JWT cookie)
    if session_token:
        payload = decode_access_token(session_token)
        if payload:
            user_id = payload.get("sub")
            if user_id:
                user_service = InternalUserService(db)
                user = await user_service.get_user_by_id(user_id)

                if user and user.is_active:
                    return AuthContext(
                        auth_type='internal_user',
                        user=user,
                        client=None
                    )

    # Try API client token authentication
    api_token = get_client_token(request)
    if api_token and len(api_token) >= 10:
        client_service = ClientService(db)
        client = await client_service.get_client_by_token(api_token)

        if client:
            return AuthContext(
                auth_type='api_client',
                user=None,
                client=client
            )

    return None
