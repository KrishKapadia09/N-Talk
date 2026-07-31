"""
LAYER 5 — Planner Agent

Separates "what does this question need" from "write the SQL for it".
Runs entirely off retrieval + the join graph + cheap heuristics — no LLM
call required, so it's fast and deterministic. sql_service.py calls this
BEFORE the SQL-generation LLM call and feeds the resulting plan into the
prompt as a hint, the same way the old `_infer_query_plan` heuristic did —
this supersedes that function with real table retrieval and real join
paths instead of naive substring matching against the full table list.

Returns a plain dict shaped like SQLQueryPlan's fields (sql_mode_contract.py)
so the caller can do `SQLQueryPlan(**plan_dict)` directly.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from app.utils.table_retriever import TableRetriever
from app.utils.join_graph import JoinGraph
from app.utils.business_glossary import BusinessGlossary


def _truncate(text: str, max_length: int = 180) -> str:
    cleaned = (text or "").strip()
    if len(cleaned) <= max_length:
        return cleaned
    return cleaned[: max_length - 3].rstrip() + "..."


def _infer_chart_type(user_query: str) -> Optional[str]:
    lowered = (user_query or "").lower()
    if any(t in lowered for t in ["trend", "over time", "timeline", "monthly", "weekly", "daily"]):
        return "line"
    if any(t in lowered for t in ["share", "portion", "breakdown", "distribution"]):
        return "pie"
    if any(t in lowered for t in ["compare", "top", "rank", "count", "volume"]):
        return "bar"
    return None


class QueryPlanner:
    def __init__(
        self,
        retriever: Optional[TableRetriever] = None,
        join_graph: Optional[JoinGraph] = None,
        glossary: Optional[BusinessGlossary] = None,
    ):
        self.retriever = retriever
        self.join_graph = join_graph
        self.glossary = glossary

    def plan(
        self,
        user_query: str,
        all_allowed_tables: List[str],
        top_k: int = 12,
        pinned_tables: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        query_lower = (user_query or "").lower()
        pinned_tables = pinned_tables or []

        # --- table selection -------------------------------------------------
        if self.retriever:
            relevant_tables = self.retriever.retrieve(
                user_query, top_k=top_k, always_include=pinned_tables
            )
        else:
            allowed_lower = [t.lower() for t in all_allowed_tables]
            relevant_tables = [t for t in allowed_lower if t in query_lower] or allowed_lower[:top_k]

        # user-related wording -> internal_users, same mapping the old
        # heuristic had, kept because it's a real recurring pattern here
        if "internal_users" in [t.lower() for t in all_allowed_tables] and re.search(r"\busers?\b", query_lower):
            if "internal_users" not in relevant_tables:
                relevant_tables.append("internal_users")

        # --- join path ---------------------------------------------------------
        joins: List[str] = []
        join_hint_text = ""
        if self.join_graph and len(relevant_tables) > 1:
            edges = self.join_graph.path_for_tables(relevant_tables)
            joins = [f"{e.from_table}.{e.from_column} = {e.to_table}.{e.to_column}" for e in edges]
            join_hint_text = self.join_graph.render_join_hint(relevant_tables)

        # --- metrics / grouping / chart -----------------------------------------
        vague_terms = ["something", "stuff", "data", "details", "info", "information", "anything"]
        is_vague = not relevant_tables and len(query_lower.split()) <= 4 and any(t in query_lower for t in vague_terms)

        confidence = 0.32
        if relevant_tables:
            confidence += min(0.4, 0.16 * len(relevant_tables))
        if any(t in query_lower for t in ["how many", "count", "total", "average", "avg", "sum"]):
            confidence += 0.15
        if any(t in query_lower for t in ["today", "yesterday", "this month", "last month", "year", "month"]):
            confidence += 0.08
        if joins:
            confidence += 0.05  # a resolved join path is real signal the plan is grounded
        if is_vague:
            confidence = min(confidence, 0.35)

        chart_type = _infer_chart_type(user_query)
        if not chart_type and re.search(r"\bpie\b|piechart|pie chart|distribution|breakdown|share\b", query_lower):
            chart_type = "pie"

        metrics = [term for term in ["count", "sum", "avg"] if term in query_lower]
        if chart_type == "pie" and not metrics:
            metrics = ["count"]

        glossary_hint = self.glossary.render_for_prompt(user_query) if self.glossary else ""

        return {
            "intent": _truncate(user_query),
            "tables": relevant_tables[:top_k],
            "joins": joins,
            "metrics": metrics,
            "filters": [],
            "grouping": [],
            "time_dimension": "date" if any(t in query_lower for t in ["date", "month", "year", "day", "week"]) else None,
            "chart_type": chart_type,
            "confidence": round(max(0.05, min(0.95, confidence)), 2),
            "needs_clarification": False,
            "clarification_question": None,
            # extra fields not part of SQLQueryPlan but useful to the caller —
            # pop these before constructing SQLQueryPlan(**plan) if it's strict
            "_join_hint_text": join_hint_text,
            "_glossary_hint_text": glossary_hint,
        }