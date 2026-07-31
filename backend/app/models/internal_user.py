"""Internal users model for direct app users."""
from datetime import datetime, timezone
import uuid
import secrets
import string

from sqlalchemy import Column, DateTime, String, Boolean, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


def generate_password(length: int = 12) -> str:
    """Generate a random password."""
    alphabet = string.ascii_letters + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(length))


class InternalUser(Base):
    """Internal users for direct app access."""
    __tablename__ = "internal_users"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    # User Information
    first_name = Column(String(255), nullable=False)
    last_name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False, unique=True, index=True)
    contact_no = Column(String(20), nullable=True)
    designation = Column(String(100), nullable=True)
    
    # User Type: 'internal_user' or 'admin'
    user_type = Column(String(50), nullable=False, default='internal_user')
    
    # Authentication - bcrypt hashed password
    password = Column(String(255), nullable=False)
    
    # Assigned Database
    database_master_id = Column(UUID(as_uuid=True), ForeignKey("database_master.id", ondelete="SET NULL"), nullable=True, index=True)
    assigned_database = relationship("DatabaseMaster", foreign_keys=[database_master_id])
    
    # Version — used for version-specific prompt generation (overrides database config version)
    version = Column(String(20), nullable=True)
    
    # Status
    is_active = Column(Boolean, default=True, nullable=False)
    
    # Metadata
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    
    @property
    def name(self):
        """Full name for backward compatibility."""
        return f"{self.first_name} {self.last_name}"

    def __repr__(self):
        return f"<InternalUser(id={self.id}, name={self.name}, email={self.email}, user_type={self.user_type})>"
    
    def to_dict(self, include_password: bool = False):
        """Convert model to dictionary."""
        data = {
            "id": str(self.id),
            "name": self.name,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "email": self.email,
            "contact_no": self.contact_no,
            "designation": self.designation,
            "user_type": self.user_type,
            "database_master_id": str(self.database_master_id) if self.database_master_id else None,
            "version": self.version,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "last_login_at": self.last_login_at.isoformat() if self.last_login_at else None,
        }
        if include_password:
            data["password"] = self.password
        return data
    
    def is_admin(self) -> bool:
        """Check if user is an admin."""
        return self.user_type == 'admin'
