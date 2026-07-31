"""
LAYER 4 — Business Metadata / Semantic Layer
LAYER 16 — Learning System (corrections persist and get reused)

Teaches the model business language instead of raw column names:

    "revenue"        -> SUM(net_amount)
    "completed sale"  -> status = 'Completed'
    "active customer" -> last_order_date >= NOW() - INTERVAL '90 days'

Two tiers:
  - `DEFAULT_TERMS`: seed glossary you configure per client/database.
  - `_CORRECTIONS`: things the user explicitly corrected mid-conversation
    ("no, revenue means SUM(net_amount) not SUM(total_amount)"). These are
    stored in-memory here with a `persist_fn` hook so the caller can back
    them with a real table (e.g. a `business_glossary_terms` model) —
    without a real table this still works process-lifetime, which is fine
    for dev/single-instance; wire persist_fn for multi-instance prod.

Usage:
    glossary = BusinessGlossary(client_id="acme")
    glossary.add_term("revenue", "SUM(net_amount)", note="client override")
    glossary.render_for_prompt()   # -> text block for the SQL prompt
    glossary.learn_correction(user_query, wrong_expr, correct_expr)
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class GlossaryTerm:
    term: str
    expression: str
    note: str = ""
    source: str = "default"  # "default" | "correction"


# process-lifetime store: client_id -> {term_lower: GlossaryTerm}
_CORRECTIONS: Dict[str, Dict[str, GlossaryTerm]] = {}


class BusinessGlossary:
    def __init__(
        self,
        client_id: str = "default",
        default_terms: Optional[List[GlossaryTerm]] = None,
        persist_fn: Optional[Callable[[str, GlossaryTerm], None]] = None,
    ):
        self.client_id = client_id
        self.default_terms = {t.term.lower(): t for t in (default_terms or [])}
        self.persist_fn = persist_fn
        _CORRECTIONS.setdefault(client_id, {})

    def add_term(self, term: str, expression: str, note: str = "") -> None:
        self.default_terms[term.lower()] = GlossaryTerm(term=term, expression=expression, note=note)

    def learn_correction(self, term: str, correct_expression: str, note: str = "") -> None:
        """
        Call this when a user corrects the model mid-conversation
        ("revenue means SUM(net_amount), not SUM(total_amount)"). The
        correction outranks the default term from then on for this client.
        """
        gt = GlossaryTerm(term=term, expression=correct_expression, note=note, source="correction")
        _CORRECTIONS[self.client_id][term.lower()] = gt
        if self.persist_fn:
            try:
                self.persist_fn(self.client_id, gt)
            except Exception as exc:
                logger.warning(f"Failed to persist glossary correction: {exc}")

    def detect_correction_in_message(self, user_message: str) -> Optional[GlossaryTerm]:
        """
        Best-effort pattern match for a correction stated in plain language.
        Matches things like:
          "revenue means SUM(net_amount) not SUM(total_amount)"
          "no, revenue = sum(net_amount)"
          "actually revenue should be sum(net_amount)"
        Returns a GlossaryTerm to pass to learn_correction(), or None.
        This is intentionally conservative — false negatives (missing a
        correction) are far cheaper than false positives (silently
        overwriting a term the user didn't actually mean to redefine).
        """
        patterns = [
            r"\b(\w[\w\s]{0,30}?)\s+means\s+([A-Za-z0-9_.\(\)\s\*\+\-\/]+?)(?:,?\s+not\s+.+)?$",
            r"\b(\w[\w\s]{0,30}?)\s*(?:=|should be|is)\s+([A-Za-z0-9_.\(\)\s\*\+\-\/]+)$",
        ]
        cleaned = user_message.strip().rstrip(".")
        for pattern in patterns:
            m = re.search(pattern, cleaned, re.IGNORECASE)
            if m:
                term = m.group(1).strip().lower()
                expr = m.group(2).strip()
                if term and expr and len(term) < 40 and len(expr) < 120:
                    return GlossaryTerm(term=term, expression=expr, source="correction")
        return None

    def resolve(self, term: str) -> Optional[GlossaryTerm]:
        term_lower = term.lower()
        correction = _CORRECTIONS.get(self.client_id, {}).get(term_lower)
        if correction:
            return correction
        return self.default_terms.get(term_lower)

    def all_terms(self) -> List[GlossaryTerm]:
        merged: Dict[str, GlossaryTerm] = dict(self.default_terms)
        merged.update(_CORRECTIONS.get(self.client_id, {}))
        return list(merged.values())

    def relevant_terms(self, user_query: str) -> List[GlossaryTerm]:
        """Only surface glossary entries whose term is actually mentioned —
        dumping the whole glossary into every prompt wastes tokens and,
        worse, invites the model to force-fit an unrelated metric."""
        query_lower = user_query.lower()
        return [t for t in self.all_terms() if t.term.lower() in query_lower]

    def render_for_prompt(self, user_query: Optional[str] = None) -> str:
        terms = self.relevant_terms(user_query) if user_query else self.all_terms()
        if not terms:
            return ""
        lines = ["Business Glossary (use these exact definitions when the term appears in the question):"]
        for t in terms:
            tag = " [user-corrected]" if t.source == "correction" else ""
            note = f" ({t.note})" if t.note else ""
            lines.append(f"  {t.term} = {t.expression}{note}{tag}")
        return "\n".join(lines)