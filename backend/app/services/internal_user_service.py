"""Service for managing internal users."""
import logging
from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

import bcrypt
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.internal_user import InternalUser, generate_password
from app.utils.errors import ValidationError, ResourceNotFoundError

logger = logging.getLogger(__name__)

class PwdContextWrapper:
    """A direct wrapper for bcrypt to replace buggy/deprecated passlib in Python 3.13."""
    def hash(self, secret: str) -> str:
        pwd_bytes = secret.encode('utf-8')
        salt = bcrypt.gensalt()
        hashed = bcrypt.hashpw(pwd_bytes, salt)
        return hashed.decode('utf-8')

    def verify(self, secret: str, hash: str) -> bool:
        try:
            pwd_bytes = secret.encode('utf-8')
            hash_bytes = hash.encode('utf-8')
            return bcrypt.checkpw(pwd_bytes, hash_bytes)
        except Exception:
            # NOTE: previously fell back to a plaintext `secret == hash`
            # comparison here. That meant ANY caller of verify() — not just
            # the explicit, logged, auto-migrating legacy path in
            # authenticate() below — would silently accept a plaintext
            # match whenever the stored value wasn't a valid bcrypt hash
            # (e.g. a row seeded with a raw password by a migration
            # script). That's an unintentional auth bypass with no
            # logging and no forced rehash. Fail closed instead: a
            # malformed/non-bcrypt hash means "cannot verify", not
            # "compare as plaintext". Legacy plaintext rows are still
            # supported, but only through the explicit branch in
            # authenticate() where it's visible, logged, and migrates
            # the row to bcrypt immediately.
            logger.error("verify() called with a non-bcrypt hash value; rejecting")
            return False

# Bcrypt password hashing context
pwd_context = PwdContextWrapper()


class InternalUserService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_user(
        self,
        first_name: str,
        last_name: str,
        email: str,
        user_type: str = 'internal_user',
        contact_no: Optional[str] = None,
        designation: Optional[str] = None,
        database_master_id: Optional[str] = None,
        version: Optional[str] = None,
    ) -> tuple[InternalUser, str]:
        """
        Create a new internal user with auto-generated password.
        
        Returns:
            Tuple of (user, generated_password)
        """
        # Validate email uniqueness
        query = select(InternalUser).where(InternalUser.email == email)
        result = await self.db.execute(query)
        existing = result.scalar_one_or_none()
        if existing:
            raise ValidationError(f"User with email '{email}' already exists")
        
        # Validate user_type
        if user_type not in ['internal_user', 'admin']:
            raise ValidationError("User type must be 'internal_user' or 'admin'")
        
        # Generate password and hash it
        raw_password = generate_password()
        hashed_password = pwd_context.hash(raw_password)
        
        user = InternalUser(
            first_name=first_name,
            last_name=last_name,
            email=email,
            contact_no=contact_no,
            designation=designation,
            user_type=user_type,
            password=hashed_password,
            database_master_id=UUID(database_master_id) if database_master_id else None,
            version=version,
            is_active=True,
        )
        
        self.db.add(user)
        await self.db.commit()
        await self.db.refresh(user)
        
        logger.info(f"Created internal user: {user.email} (type: {user_type})")
        
        return user, raw_password

    async def get_user_by_id(self, user_id: str) -> Optional[InternalUser]:
        """Get user by ID."""
        try:
            import uuid
            if isinstance(user_id, str):
                try:
                    user_id = uuid.UUID(user_id)
                except ValueError:
                    pass
            query = select(InternalUser).where(InternalUser.id == user_id)
            result = await self.db.execute(query)
            return result.scalar_one_or_none()
        except Exception as e:
            logger.error(f"Failed to get user by id {user_id}: {e}")
            return None

    async def get_user_by_email(self, email: str) -> Optional[InternalUser]:
        """Get user by email."""
        query = select(InternalUser).where(InternalUser.email == email)
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def authenticate(self, email: str, password: str) -> Optional[InternalUser]:
        """
        Authenticate user by email and password.
        
        Supports bcrypt hashed passwords. Legacy plaintext passwords are
        auto-migrated to bcrypt on successful login.
        
        Returns:
            User if authentication successful, None otherwise
        """
        user = await self.get_user_by_email(email)
        
        if not user:
            logger.warning(f"Login attempt for non-existent user: {email}")
            return None
        
        if not user.is_active:
            logger.warning(f"Login attempt for inactive user: {email}")
            return None
        
        # Check if password is already bcrypt-hashed
        if user.password.startswith("$2b$") or user.password.startswith("$2a$"):
            # Bcrypt hashed password — verify with passlib
            if not pwd_context.verify(password, user.password):
                logger.warning(f"Invalid password for user: {email}")
                return None
        else:
            # Legacy plaintext password — compare directly
            if user.password != password:
                logger.warning(f"Invalid password for user: {email}")
                return None
            # Auto-migrate: hash the plaintext password now
            user.password = pwd_context.hash(password)
            logger.info(f"Auto-migrated plaintext password to bcrypt for user: {email}")
        
        # Update last login
        user.last_login_at = datetime.now(timezone.utc)
        await self.db.commit()
        
        logger.info(f"User authenticated: {email}")
        return user

    async def get_all_users(self, active_only: bool = True) -> List[InternalUser]:
        """Get all internal users."""
        query = select(InternalUser)
        if active_only:
            query = query.where(InternalUser.is_active == True)
        query = query.order_by(InternalUser.created_at.desc())
        result = await self.db.execute(query)
        return result.scalars().all()

    async def update_user(
        self,
        user_id: str,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        contact_no: Optional[str] = None,
        designation: Optional[str] = None,
        user_type: Optional[str] = None,
        is_active: Optional[bool] = None,
        database_master_id: Optional[str] = None,
        version: Optional[str] = None,
    ) -> InternalUser:
        """Update user information."""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        if first_name is not None:
            user.first_name = first_name
        if last_name is not None:
            user.last_name = last_name
        if contact_no is not None:
            user.contact_no = contact_no
        if designation is not None:
            user.designation = designation
        if user_type is not None:
            if user_type not in ['internal_user', 'admin']:
                raise ValidationError("User type must be 'internal_user' or 'admin'")
            user.user_type = user_type
        if is_active is not None:
            user.is_active = is_active
        if database_master_id is not None:
            user.database_master_id = UUID(database_master_id) if database_master_id else None
        if version is not None:
            user.version = version
        
        await self.db.commit()
        await self.db.refresh(user)
        
        logger.info(f"Updated internal user: {user.email}")
        return user

    async def reset_password(self, user_id: str) -> tuple[InternalUser, str]:
        """Reset user password and return new password."""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        raw_password = generate_password()
        user.password = pwd_context.hash(raw_password)
        
        await self.db.commit()
        await self.db.refresh(user)
        
        logger.info(f"Password reset for user: {user.email}")
        return user, raw_password

    async def deactivate_user(self, user_id: str) -> InternalUser:
        """Deactivate a user (soft delete)."""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        user.is_active = False
        await self.db.commit()
        await self.db.refresh(user)
        
        logger.info(f"Deactivated internal user: {user.email}")
        return user

    async def delete_user(self, user_id: str) -> bool:
        """Permanently delete a user."""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        self.db.delete(user)
        await self.db.commit()
        
        logger.info(f"Deleted internal user: {user_id}")
        return True