"""SystemPrompt model for global Chat / Document QA / Chart Config prompts."""
from datetime import datetime, timezone
import uuid

from sqlalchemy import Column, DateTime, String, Text, Boolean
from sqlalchemy.dialects.postgresql import UUID

from app.db.base import Base

VALID_PROMPT_TYPES = (
    "CHAT", 
    "DOCUMENT_QA", 
    "DOCUMENT_QA_SYSTEM_PROMPT",  # System instruction for Document Q&A
    "CHART_CONFIG"
)


class SystemPrompt(Base):
    """Model for system_prompts table — one active prompt per type."""
    __tablename__ = "system_prompts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    prompt_type = Column(String(50), nullable=False, unique=True, index=True)  # CHAT | DOCUMENT_QA | CHART_CONFIG
    prompt_name = Column(String(255), nullable=False)
    prompt_template = Column(Text, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    def __repr__(self):
        return f"<SystemPrompt(id={self.id}, prompt_type={self.prompt_type}, is_active={self.is_active})>"

    def to_dict(self):
        return {
            "id": str(self.id),
            "prompt_type": self.prompt_type,
            "prompt_name": self.prompt_name,
            "prompt_template": self.prompt_template,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
