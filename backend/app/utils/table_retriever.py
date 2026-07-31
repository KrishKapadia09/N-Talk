"""
Table retrieval v2 — semantic, not keyword.

Same public interface as original table_retriever.py (retrieve(), from_schema_text())
so sql_service.py needs ZERO changes to callers. Only internals swapped:
BM25 keyword scoring -> local embedding cosine similarity.

Uses sentence-transformers with a small local model (bge-small-en-v1.5, ~130MB,
CPU-fast). Vectors cached in-memory per schema build — schema doesn't change
often, so no DB/pgvector needed here (unlike doc RAG which needs persistence
across requests/restarts).

Install: pip install sentence-transformers --break-system-packages
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np

_MODEL_NAME = "BAAI/bge-small-en-v1.5"
_model = None
_model_lock = threading.Lock()


def _get_model():
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from sentence_transformers import SentenceTransformer
                _model = SentenceTransformer(_MODEL_NAME)
    return _model


def _embed(texts: List[str]) -> np.ndarray:
    model = _get_model()
    # bge models want a query instruction prefix for queries, not for docs
    vecs = model.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
    return vecs


@dataclass
class TableDoc:
    name: str
    columns: List[str] = field(default_factory=list)
    description: str = ""

    def corpus_text(self) -> str:
        return f"Table {self.name}. Columns: {', '.join(self.columns)}. {self.description}".strip()


class TableRetriever:
    """
    Build once per schema (cache alongside live schema cache — rebuilding
    re-embeds every table, don't do it per-request).
    Call retrieve(question, top_k) per request — that part is cheap
    (one query embedding + cosine dot product against cached matrix).
    """

    def __init__(self, tables: List[TableDoc]):
        self.tables = {t.name.lower(): t for t in tables}
        self._names = list(self.tables.keys())
        if self._names:
            corpus = [self.tables[n].corpus_text() for n in self._names]
            self._doc_vecs = _embed(corpus)  # shape (n_tables, dim), already normalized
        else:
            self._doc_vecs = np.zeros((0, 384))

    def score_tables(self, question: str) -> Dict[str, float]:
        if not self._names:
            return {}
        q_vec = _embed([question])[0]  # normalized
        sims = self._doc_vecs @ q_vec  # cosine similarity since both normalized
        scores = {name: float(sims[i]) for i, name in enumerate(self._names)}

        # exact table-name mention is still a strong signal, keep the boost —
        # semantic similarity alone can miss short exact identifiers
        q_lower = question.lower()
        for name in self._names:
            if name in q_lower or name.rstrip("s") in q_lower:
                scores[name] = scores.get(name, 0.0) + 0.5
        return scores

    def retrieve(
        self,
        question: str,
        top_k: int = 12,
        min_score: float = 0.0,
        always_include: Optional[List[str]] = None,
    ) -> List[str]:
        """Returns table names, ranked, capped at top_k, plus forced includes."""
        if len(self.tables) <= top_k:
            return list(self.tables.keys())

        scores = self.score_tables(question)
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        # cosine sim floor ~0.2-0.25 is a reasonable "not garbage" cutoff for bge-small
        floor = max(min_score, 0.2)
        picked = [name for name, s in ranked if s > floor][:top_k]

        for forced in (always_include or []):
            fl = forced.lower()
            if fl in self.tables and fl not in picked:
                picked.append(fl)

        if not picked:
            picked = [name for name, _ in ranked[:top_k]]

        return picked

    @classmethod
    def from_schema_text(cls, schema_text: str, descriptions: Optional[Dict[str, str]] = None) -> "TableRetriever":
        """Parse CREATE TABLE blocks (same format schema_introspection.py emits)."""
        descriptions = descriptions or {}
        docs = []
        table_blocks = re.findall(
            r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)\s*\(([^;]+)\)",
            schema_text,
            re.IGNORECASE | re.DOTALL,
        )
        for table_name, columns_block in table_blocks:
            cols = []
            for line in columns_block.split("\n"):
                line_clean = line.strip()
                if not line_clean or line_clean.upper().startswith(
                    ("CONSTRAINT", "PRIMARY KEY", "FOREIGN KEY", "UNIQUE", "INDEX")
                ):
                    continue
                m = re.match(r"^(\w+)", line_clean)
                if m:
                    cols.append(m.group(1))
            docs.append(TableDoc(name=table_name, columns=cols, description=descriptions.get(table_name, "")))
        return cls(docs)