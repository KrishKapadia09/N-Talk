"""
LAYER 15 — cross-session semantic example bank.

Stores every SUCCESSFUL (question -> SQL) pair permanently in the
`sql_examples` table (see app/models/sql_example.py), embedded, so
future questions from ANY session/user can retrieve similar past
queries as few-shot context. Separate from sql_memory.py, which is
same-session follow-up only and cleared per conversation.

Answer text (generated SQL) lives with the question in the same row,
so DB, not app.log, is the source of truth fine-tune data pull from.
"""
from typing import Any, Dict, List, Optional
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.sql_example import SQLExample
from app.services.document_service import EmbeddingService

logger = logging.getLogger(__name__)

TOP_K = 3
MIN_SIMILARITY = 0.55
MAX_QUESTION_CHARS = 500

_embedder = EmbeddingService()


async def retrieve_examples(db_session: AsyncSession, user_query: str) -> str:
    """Return a formatted few-shot hint block of the most similar past
    (question -> SQL) pairs, or "" if none are similar enough / on error."""
    if not user_query or not user_query.strip():
        return ""

    query_embedding = await _embedder.generate_embedding(user_query[:MAX_QUESTION_CHARS])
    if not query_embedding:
        return ""

    stmt = (
        select(
            SQLExample.id,
            SQLExample.question,
            SQLExample.sql,
            (1 - SQLExample.embedding.cosine_distance(query_embedding)).label("similarity"),
        )
        .order_by(SQLExample.embedding.cosine_distance(query_embedding))
        .limit(TOP_K)
    )
    result = await db_session.execute(stmt)
    rows = result.fetchall()

    matched = [row for row in rows if row.similarity is not None and row.similarity >= MIN_SIMILARITY]
    if not matched:
        return ""

    # bump usage_count for whatever we actually surface to the prompt
    matched_ids = [row.id for row in matched]
    await db_session.execute(
        SQLExample.__table__.update()
        .where(SQLExample.id.in_(matched_ids))
        .values(usage_count=SQLExample.usage_count + 1)
    )
    await db_session.commit()

    lines = ["Similar past questions and their correct SQL (for reference, adapt as needed):"]
    for row in matched:
        lines.append(f"Q: {row.question}\nSQL: {row.sql}")
    return "\n\n".join(lines)


async def record_example(
    db_session: AsyncSession,
    question: str,
    sql: str,
    tables_used: Optional[List[str]] = None,
    had_repair: int = 0,
) -> None:
    """Persist a successful (question -> SQL) pair, with its answer, for future
    retrieval AND as the fine-tune dataset source (replaces app.log for this)."""
    if not question or not sql:
        return

    embedding = await _embedder.generate_embedding(question[:MAX_QUESTION_CHARS])
    if not embedding:
        return

    example = SQLExample(
        question=question,
        sql=sql,
        tables_used=tables_used or [],
        embedding=embedding,
        had_repair=had_repair,
    )
    db_session.add(example)
    await db_session.commit()