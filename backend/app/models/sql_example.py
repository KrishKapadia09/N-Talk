"""
New table: sql_examples.

Stores every SUCCESSFUL (question -> SQL) pair permanently, embedded,
so future questions — from ANY session, ANY user — can retrieve similar
past examples as few-shot context. This is separate from sql_memory.py
(which is same-session follow-up only, cleared per conversation).

This bank only grows. It's also your fine-tune dataset later — same
data, two uses.

Add to your models file (e.g. app/models/sql_example.py), then run
alembic migration same way you did for document_chunks.
"""
import uuid
from datetime import datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID, ARRAY

from app.db.base import Base

EMBEDDING_DIM = 768  # nomic-embed-text output dim — matches EmbeddingService (app/services/document_service.py)


class SQLExample(Base):
    __tablename__ = "sql_examples"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    question = Column(Text, nullable=False)
    sql = Column(Text, nullable=False)
    tables_used = Column(ARRAY(String), nullable=True)

    embedding = Column(Vector(EMBEDDING_DIM), nullable=False)

    # quality signals — used to prefer better examples at retrieval time
    had_repair = Column(Integer, nullable=False, default=0)   # repair attempts it took, 0 = clean first try
    feedback = Column(String(10), nullable=True)              # 'up' | 'down' | None, if user rated it
    usage_count = Column(Integer, nullable=False, default=0)  # times retrieved & used as a few-shot example

    dataset_id = Column(UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True, index=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    def to_dict(self):
        return {
            "id": str(self.id),
            "question": self.question,
            "sql": self.sql,
            "tables_used": self.tables_used or [],
            "had_repair": self.had_repair,
            "feedback": self.feedback,
            "usage_count": self.usage_count,
            "dataset_id": str(self.dataset_id) if self.dataset_id else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }