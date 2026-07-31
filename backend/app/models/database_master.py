"""Database master model for managing database connections."""
from datetime import datetime, timezone
import uuid

from sqlalchemy import Column, DateTime, String, Boolean, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.types import TypeDecorator

from app.db.base import Base
from app.utils.security import encrypt_url, decrypt_url


class EncryptedString(TypeDecorator):
    """Custom SQLAlchemy type that encrypts strings on write and decrypts them on read."""
    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None:
            return encrypt_url(value)
        return value

    def process_result_value(self, value, dialect):
        if value is not None:
            return decrypt_url(value)
        return value


class DatabaseMaster(Base):
    """Master table for all database connections (client and internal)."""
    __tablename__ = "database_master"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Database Information
    db_name = Column(String(255), nullable=False)
    database_url = Column(EncryptedString(500), nullable=False)

    db_type = Column(String(50), nullable=False)  # 'client_db' or 'internal_db'

    # Status
    is_active = Column(Boolean, default=True, nullable=False)

    # Metadata
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    internal_config = relationship("InternalDBConfig", back_populates="database_master",
                                   uselist=False, cascade="all, delete-orphan")

    def __repr__(self):
        return f"<DatabaseMaster(id={self.id}, db_name={self.db_name}, db_type={self.db_type})>"

    def to_dict(self):
        return {
            "id": str(self.id),
            "db_name": self.db_name,
            "database_url": self.database_url,
            "db_type": self.db_type,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "internal_config": self.internal_config.to_dict() if self.internal_config else None,
        }
