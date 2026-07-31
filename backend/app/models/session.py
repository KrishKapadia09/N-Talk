"""Chat session and message models."""
from datetime import datetime, timezone
import uuid

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mode = Column(String(20), nullable=False, index=True)
    title = Column(String(255), nullable=False)

    # NEW: once True, title generation stops touching this session's title
    title_locked = Column(Boolean, nullable=False, default=False)

    # NEW: pin state — pinned sessions surface above date-grouped history
    pinned = Column(Boolean, nullable=False, default=False, index=True)

    # User who owns this session (internal user)
    user_id = Column(UUID(as_uuid=True), ForeignKey("internal_users.id", ondelete="CASCADE"), nullable=True, index=True)
    # API client owner for external users
    client_id = Column(UUID(as_uuid=True), ForeignKey("client_masters.id", ondelete="CASCADE"), nullable=True, index=True)
    # Dataset associated with this session
    dataset_id = Column(UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True, index=True)

    # Branch lineage for cloned conversations
    parent_session_id = Column(UUID(as_uuid=True), ForeignKey("chat_sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    branched_from_message_id = Column(UUID(as_uuid=True), ForeignKey("chat_messages.id", ondelete="SET NULL"), nullable=True, index=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    messages = relationship(
        "ChatMessage",
        back_populates="session",
        cascade="all, delete-orphan",
        foreign_keys="[ChatMessage.session_id]",
    )
    parent_session = relationship("ChatSession", remote_side=[id], foreign_keys=[parent_session_id])
    branched_from_message = relationship("ChatMessage", foreign_keys=[branched_from_message_id])


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(UUID(as_uuid=True), ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(20), nullable=False)
    mode = Column(String(20), nullable=False, index=True)
    content = Column(Text, nullable=False)
    metadata_json = Column(JSON, nullable=True)

    # NEW: thumbs up/down on assistant responses. Values: 'up' | 'down' | None
    feedback = Column(String(10), nullable=True, index=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    session = relationship(
        "ChatSession",
        back_populates="messages",
        foreign_keys=[session_id],
    )