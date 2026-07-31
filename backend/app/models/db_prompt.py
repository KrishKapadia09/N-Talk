"""DBPrompt model for database-type-specific SQL generation prompts."""
from datetime import datetime, timezone
import uuid

from sqlalchemy import Column, DateTime, String, Text, Boolean
from sqlalchemy.dialects.postgresql import UUID

from app.db.base import Base


class DBPrompt(Base):
    """Model for db_prompts table — one prompt per database type (PostgreSQL, MySQL, etc.)."""
    __tablename__ = "db_prompts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    database_type = Column(String(50), nullable=False, unique=True, index=True)  # e.g., PostgreSQL
    prompt_name = Column(String(255), nullable=False)
    prompt_template = Column(Text, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    def __repr__(self):
        return f"<DBPrompt(id={self.id}, database_type={self.database_type}, is_active={self.is_active})>"

    def to_dict(self):
        return {
            "id": str(self.id),
            "database_type": self.database_type,
            "prompt_name": self.prompt_name,
            "prompt_template": self.prompt_template,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
