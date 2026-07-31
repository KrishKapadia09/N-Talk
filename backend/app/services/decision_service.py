"""Decision Intelligence service for business-focused structured recommendations."""
import json
import logging
import re
from typing import Any, Dict, List, Optional

from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import settings
from app.services.ollama_service import OllamaService
from app.utils.errors import LLMError
from app.utils.prompts import DECISION_PROMPT_TEMPLATE, DECISION_SYSTEM_PROMPT

logger = logging.getLogger(__name__)


class DecisionService:
    """Builds deterministic decision JSON from query + SQL/RAG evidence."""

    def __init__(self):
        self.ollama = OllamaService()

    @staticmethod
    def _truncate_text(value: str, max_len: int = 700) -> str:
        text = (value or "").strip()
        if len(text) <= max_len:
            return text
        return text[: max_len - 3].rstrip() + "..."

    @staticmethod
    def _sanitize_confidence(value: Any) -> float:
        try:
            confidence = float(value)
        except (TypeError, ValueError):
            return 0.35
        return max(0.0, min(1.0, confidence))

    @staticmethod
    def _format_sql_evidence(sql_results: Optional[Dict[str, Any]]) -> str:
        if not sql_results:
            return "No SQL evidence provided."

        rows = sql_results.get("data") or []
        columns = sql_results.get("columns") or []
        row_count = sql_results.get("row_count")

        sample_rows = rows[:5]
        return json.dumps(
            {
                "columns": columns,
                "row_count": row_count if row_count is not None else len(rows),
                "sample_rows": sample_rows,
            },
            ensure_ascii=True,
            default=str,
        )

    @staticmethod
    def _format_rag_evidence(rag_context: Optional[List[Dict[str, Any]]]) -> str:
        if not rag_context:
            return "No RAG evidence provided."

        payload = []
        for item in rag_context[:8]:
            payload.append(
                {
                    "filename": item.get("filename"),
                    "similarity": item.get("similarity"),
                    "text": item.get("text", "")[:1000],
                }
            )

        return json.dumps(payload, ensure_ascii=True, default=str)

    @staticmethod
    def _extract_json_block(raw_text: str) -> Dict[str, Any]:
        text = (raw_text or "").strip()
        if not text:
            raise ValueError("Empty model response")

        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Common recovery path if model wraps JSON with text.
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            raise ValueError("No JSON object found in model output")
        return json.loads(match.group(0))

    def _normalize_output(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "insight": self._truncate_text(str(payload.get("insight", ""))),
            "problem": self._truncate_text(str(payload.get("problem", ""))),
            "recommendation": self._truncate_text(str(payload.get("recommendation", ""))),
            "risk": self._truncate_text(str(payload.get("risk", ""))),
            "impact": self._truncate_text(str(payload.get("impact", ""))),
            "confidence": self._sanitize_confidence(payload.get("confidence")),
        }

    def _fallback_output(self, query: str) -> Dict[str, Any]:
        return {
            "insight": f"Decision summary is temporarily unavailable for query: {self._truncate_text(query, 120)}",
            "problem": "Model output could not be validated as strict decision JSON.",
            "recommendation": "Retry the decision request with narrower scope or stronger SQL/RAG evidence.",
            "risk": "Acting without validated evidence can reduce decision reliability.",
            "impact": "No automatic decision recommendation was produced from the model.",
            "confidence": 0.25,
        }

    @retry(
        stop=stop_after_attempt(settings.RETRY_ATTEMPTS),
        wait=wait_exponential(
            multiplier=settings.RETRY_MULTIPLIER,
            min=settings.RETRY_MIN_WAIT,
            max=settings.RETRY_MAX_WAIT,
        ),
        retry=retry_if_exception_type((LLMError, ValueError, json.JSONDecodeError)),
    )
    async def _generate_once(self, prompt: str) -> Dict[str, Any]:
        response = await self.ollama.generate(
            prompt=prompt,
            system_prompt=DECISION_SYSTEM_PROMPT,
            temperature=0.1,
            max_tokens=900,
        )
        parsed = self._extract_json_block(response)
        return self._normalize_output(parsed)

    async def generate_decision(
        self,
        query: str,
        sql_results: Optional[Dict[str, Any]] = None,
        rag_context: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Generate strict decision JSON from user query plus optional evidence."""
        if not query or not query.strip():
            raise ValueError("Query cannot be empty")

        prompt = DECISION_PROMPT_TEMPLATE.format(
            query=query.strip(),
            sql_evidence=self._format_sql_evidence(sql_results),
            rag_evidence=self._format_rag_evidence(rag_context),
        )

        try:
            return await self._generate_once(prompt)
        except Exception as exc:
            logger.error("Decision generation failed, returning fallback: %s", exc)
            return self._fallback_output(query)
