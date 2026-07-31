"""
LAYER 13 — Follow-up Questions (context-aware, no full regeneration)
LAYER 14 — SQL Memory ("compare with last month" knows last query/filters)

Keeps the last N generated artifacts per session in memory (swap the
in-memory dict for a Redis/DB-backed store for multi-instance prod — the
interface is the same either way, see `SQLMemoryStore`).

This does NOT try to be clever about rewriting SQL itself — that's still
the LLM's job. What it does is:
  1. Detect whether the current message is a follow-up / refinement of the
     previous one (heuristic — short message, starts with a refinement
     word, or references "last"/"previous"/"compare").
  2. If so, hand the previous turn's tables/filters/SQL to the prompt
     builder as extra context, so the model refines instead of starting
     from a blank schema dump and possibly picking different tables.
"""
from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional

_REFINEMENT_STARTERS = (
    "only", "just", "now", "what about", "and", "but", "also",
    "instead", "excluding", "exclude", "filter", "narrow",
)
_REFERENCE_WORDS = ("last", "previous", "same", "that query", "compare", "again", "this time")


@dataclass
class SQLTurn:
    user_query: str
    sql: str
    tables_used: List[str]
    filters_text: str
    created_at: float = field(default_factory=time.time)


class SQLMemoryStore:
    """In-memory turn history per session. Swap internals for Redis/DB later
    without changing the call sites — same three methods."""

    _store: Dict[str, Deque[SQLTurn]] = {}
    _MAX_TURNS_PER_SESSION = 5

    @classmethod
    def record_turn(cls, session_id: str, turn: SQLTurn) -> None:
        history = cls._store.setdefault(session_id, deque(maxlen=cls._MAX_TURNS_PER_SESSION))
        history.append(turn)

    @classmethod
    def last_turn(cls, session_id: str) -> Optional[SQLTurn]:
        history = cls._store.get(session_id)
        if not history:
            return None
        return history[-1]

    @classmethod
    def history(cls, session_id: str) -> List[SQLTurn]:
        return list(cls._store.get(session_id, []))

    @classmethod
    def clear(cls, session_id: str) -> None:
        cls._store.pop(session_id, None)


def looks_like_followup(user_query: str) -> bool:
    q = user_query.strip().lower()
    if not q:
        return False
    if len(q.split()) <= 6 and any(q.startswith(w) for w in _REFINEMENT_STARTERS):
        return True
    if any(w in q for w in _REFERENCE_WORDS):
        return True
    return False


def build_followup_context(session_id: str, user_query: str) -> str:
    """
    Returns a text block to append to the SQL prompt's Context section
    when the current question is a refinement of the previous one.
    Empty string if there's no relevant prior turn or this doesn't look
    like a follow-up — never forces memory onto an unrelated new question.
    """
    if not looks_like_followup(user_query):
        return ""

    last = SQLMemoryStore.last_turn(session_id)
    if not last:
        return ""

    lines = [
        "Conversation Memory (the current question likely refines this — reuse its "
        "tables/joins/filters unless the new question clearly contradicts them):",
        f"  Previous question: {last.user_query}",
        f"  Previous SQL: {last.sql}",
        f"  Previous tables used: {', '.join(last.tables_used) if last.tables_used else 'none'}",
    ]
    if last.filters_text:
        lines.append(f"  Previous filters: {last.filters_text}")
    return "\n".join(lines)


def record_successful_turn(
    session_id: str,
    user_query: str,
    sql: str,
    tables_used: List[str],
    filters_text: str = "",
) -> None:
    SQLMemoryStore.record_turn(
        session_id,
        SQLTurn(user_query=user_query, sql=sql, tables_used=tables_used or [], filters_text=filters_text),
    )