from typing import Dict, Any, Optional, List
import logging
import re
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError, OperationalError
import datetime
from fastapi.encoders import jsonable_encoder
import json

from app.models.chart import ChartConfig
from app.core.config import settings
from app.utils.sql_mode_contract import (
    SQLGenerationArtifact,
    SQLQueryPlan,
    SQLValidationReport,
    build_schema_context,
    build_sql_rice_prompt,
    extract_json_payload,
)
from app.utils.sql_validator import SQLValidator
from app.utils.prompts import SQL_SYSTEM_PROMPT
from app.utils.errors import InvalidSQLError, DatabaseError, LLMError
from app.services.ollama_service import OllamaService
from app.services.system_prompt_service import SystemPromptService
from app.utils.schema_introspection import (
    get_live_schema,
    get_live_schema_snapshot,
    SchemaIntrospectionError,
)
from app.utils.table_retriever import TableRetriever
from app.utils.join_graph import JoinGraph
from app.utils.business_glossary import BusinessGlossary
from app.utils.sql_planner import QueryPlanner
from app.utils import sql_memory, sql_example_bank

logger = logging.getLogger(__name__)


def _truncate_query_intent(text: str, max_length: int = 180) -> str:
    cleaned = (text or "").strip()
    if len(cleaned) <= max_length:
        return cleaned
    return cleaned[: max_length - 3].rstrip() + "..."

MAX_REPAIR_ATTEMPTS = 6

class SQLService:
    """Service for SQL generation, execution, and chart configuration.

    Pipeline (see PATCHES.md / layered architecture doc for the full
    rationale of each stage):

        user question
          -> live schema snapshot (schema_introspection: tables, FKs, columns)
          -> TableRetriever          (layer 3 — pick ~12 relevant tables, not all)
          -> QueryPlanner            (layer 5 — tables/joins/metrics plan, no LLM)
          -> JoinGraph               (layer 2 — real FK-based join path)
          -> BusinessGlossary        (layer 4/16 — business term -> SQL expression)
          -> sql_memory              (layer 13/14 — follow-up question context)
          -> LLM SQL generation      (layer 6)
          -> SQLValidator            (layer 7 — safety + table/column existence)
          -> repair loop, up to MAX_REPAIR_ATTEMPTS, using real EXPLAIN
             errors from the target DB as repair signal (layer 8)
          -> execute_sql             (layer 10)
          -> generate_chart_config / summarize_results (layers 11/12)
    """

    _engines = {}  # Cache engines by database URL
    _generation_cache = {}  # In-memory SQL generation cache
    _CACHE_MAX = 200  # Max cached queries
    MAX_REPAIR_ATTEMPTS = 4
    TABLE_RETRIEVAL_TOP_K = 12
    # below this table count, retrieval adds no value — send the whole schema
    RETRIEVAL_TRIGGER_TABLE_COUNT = 12

    @staticmethod
    def _cache_key(query: str, context: dict) -> str:
        """Build a stable cache key from query + schema context."""
        import hashlib
        allowed_tables = str(sorted(context.get("allowed_tables") or []))
        db_type = context.get("database_type", "")
        raw = f"{query.strip().lower()}|{db_type}|{allowed_tables}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def __init__(self, system_prompt: Optional[str] = None, db_session: Optional[AsyncSession] = None):
        self.ollama = OllamaService()
        self.validator = SQLValidator()
        self.db_session = db_session

        # Use provided system prompt or default
        self.system_prompt = system_prompt or SQL_SYSTEM_PROMPT

    @staticmethod
    def _safe_float(value: Any, default: float = 0.0) -> float:
        try:
            return float(value)
        except Exception:
            return default

    @staticmethod
    def _infer_chart_type(user_query: str) -> Optional[str]:
        lowered = (user_query or "").lower()
        if any(token in lowered for token in ["trend", "over time", "timeline", "monthly", "weekly", "daily"]):
            return "line"
        if any(token in lowered for token in ["share", "portion", "breakdown", "distribution"]):
            return "pie"
        if any(token in lowered for token in ["compare", "top", "rank", "count", "volume"]):
            return "bar"
        return None

    def _infer_query_plan(self, user_query: str, schema_context: Dict[str, Any]) -> SQLQueryPlan:
        """Legacy heuristic fallback — used only when the live schema snapshot
        (and therefore TableRetriever/JoinGraph) isn't available, e.g. stored
        schema text fallback path. QueryPlanner supersedes this whenever a
        live snapshot exists."""
        allowed_tables = [table.lower() for table in schema_context.get("allowed_tables", [])]
        query_lower = (user_query or "").lower()
        matched_tables = [table for table in allowed_tables if table and table in query_lower]

        if not matched_tables and "internal_users" in allowed_tables:
            if re.search(r"\busers?\b", query_lower):
                matched_tables.append("internal_users")

        vague_request_terms = ["something", "stuff", "data", "details", "info", "information", "anything"]
        is_vague_request = not matched_tables and len(query_lower.split()) <= 4 and any(
            term in query_lower for term in vague_request_terms
        )

        confidence = 0.32
        if matched_tables:
            confidence += min(0.4, 0.16 * len(matched_tables))
        if any(term in query_lower for term in ["how many", "count", "total", "average", "avg", "sum"]):
            confidence += 0.15
        if any(term in query_lower for term in ["today", "yesterday", "this month", "last month", "year", "month"]):
            confidence += 0.08
        if is_vague_request:
            confidence = min(confidence, 0.35)

        chart_type = self._infer_chart_type(user_query)
        if not chart_type and re.search(r"\bpie\b|piechart|pie chart|distribution|breakdown|share\b", query_lower):
            chart_type = "pie"

        metrics = [term for term in ["count", "sum", "avg"] if term in query_lower]
        if chart_type == "pie" and not metrics:
            metrics = ["count"]

        return SQLQueryPlan(
            intent=_truncate_query_intent(user_query),
            tables=matched_tables[:4],
            joins=[],
            metrics=metrics,
            filters=[],
            grouping=[],
            time_dimension="date" if any(term in query_lower for term in ["date", "month", "year", "day", "week"]) else None,
            chart_type=chart_type,
            confidence=round(max(0.05, min(0.95, confidence)), 2),
            needs_clarification=False,
            clarification_question=None,
        )

    @staticmethod
    def _build_schema_alias_hints(schema_text: str) -> str:
        """
        Parse the schema and produce a compact alias hint block to inject into the prompt.
        Tells the LLM what the actual column names are, preventing hallucinations.
        """
        if not schema_text:
            return ""
        hints = []
        table_blocks = re.findall(
            r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)\s*\(([^;]+)\)",
            schema_text,
            re.IGNORECASE | re.DOTALL,
        )
        for table_name, columns_block in table_blocks:
            col_names = []
            for line in columns_block.split("\n"):
                line_clean = line.strip()
                if not line_clean or line_clean.upper().startswith(("CONSTRAINT", "PRIMARY KEY", "FOREIGN KEY", "UNIQUE", "INDEX")):
                    continue
                match = re.match(r"^(\w+)", line_clean)
                if match:
                    col_names.append(match.group(1))
            if col_names:
                hints.append(f"- {table_name}: {', '.join(col_names[:15])}")

        if hints:
            return "Known column names (use these exactly, no guessing):\n" + "\n".join(hints)
        return ""

    def _build_context(self, context: Optional[Dict[str, Any]], system_prompt: Optional[str]) -> Dict[str, Any]:
        context = context or {}
        schema_context = build_schema_context(
            database_schema=context.get("database_schema") or "",
            allowed_tables=context.get("allowed_tables") or [],
            database_description=context.get("database_description"),
            instructions=context.get("instructions"),
            sample_values=context.get("sample_values"),
        )
        if system_prompt and system_prompt.strip():
            schema_context.setdefault("business_rules", [])
            schema_context["business_rules"].append(system_prompt.strip())

        alias_hints = SQLService._build_schema_alias_hints(context.get("database_schema") or "")
        if alias_hints:
            schema_context.setdefault("business_rules", [])
            schema_context["business_rules"].append(alias_hints)

        # LAYER 2/4/13 — join path, business glossary, and follow-up memory
        # hints, if the caller (generate_sql) has already computed them.
        for extra_key in ("join_hint_text", "glossary_hint_text", "followup_context_text", "example_context_text"):
            extra_value = context.get(extra_key)
            if extra_value:
                schema_context.setdefault("business_rules", [])
                schema_context["business_rules"].append(extra_value)

        return schema_context

    def _build_generation_prompt(
        self,
        user_query: str,
        schema_context: Dict[str, Any],
        plan_hint: SQLQueryPlan,
    ) -> str:
        return build_sql_rice_prompt(
            database_type=schema_context.get("database_type", "PostgreSQL"),
            version=schema_context.get("version", "16"),
            schema_context=schema_context,
            user_query=user_query,
            query_plan_hint=plan_hint,
            chart_hint=schema_context.get("chart_hint"),
        )

    async def _generate_structured_response(
        self,
        prompt: str,
        max_tokens: int,
        temperature: float,
    ) -> str:
        return await self.ollama.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    async def _attempt_repair(
        self,
        original_sql: str,
        validation_report: SQLValidationReport,
        user_query: str,
        schema_context: Dict[str, Any],
        db_error: Optional[str] = None,
    ) -> Optional[str]:
        """
        LAYER 8 — Auto Repair. `db_error` is the highest-signal input here:
        a real EXPLAIN failure from the target database names the exact
        missing column/table/type mismatch, where static validation can
        only guess. Included whenever the caller has one.
        """
        context_lines = [
            f"User Query: {user_query}",
            f"Original SQL: {original_sql}",
            f"Validation Errors: {validation_report.errors}",
            f"Validation Warnings: {validation_report.warnings}",
            f"Allowed Tables: {schema_context.get('allowed_tables', [])}",
            f"Relevant Schema: {schema_context.get('database_schema_lines', [])[:24]}",
        ]
        if db_error:
            context_lines.append(f"Database Execution Error (fix this specifically): {db_error}")

        repair_prompt = "\n\n".join(
            [
                "Role:\nYou are repairing a generated SQL query. Preserve intent and make the smallest possible fix.",
                "Instructions:\n- Return valid JSON only.\n- Output the repaired SQL in the sql field.\n"
                "- Do not invent schema.\n- Keep SELECT-only SQL for the target database type.\n"
                "- If a Database Execution Error is given, that is real ground truth from the actual "
                "database — trust it over your own assumptions about the schema.",
                "Context:\n" + "\n".join(context_lines),
                "Output JSON Shape:\n{\"sql\": \"SELECT ...\", \"explanation\": \"short reason\"}",
                "Return only JSON.",
            ]
        )

        try:
            raw = await self._generate_structured_response(
                prompt=repair_prompt,
                max_tokens=min(settings.MAX_TOKENS_SQL, 900),
                temperature=0.1,
            )
            parsed = extract_json_payload(raw)
            if isinstance(parsed, dict):
                repaired_sql = (parsed.get("sql") or "").strip()
                if repaired_sql:
                    return repaired_sql
        except Exception as exc:
            logger.warning(f"SQL repair attempt failed: {exc}")
        return None

    async def _explain_check(self, sql: str, database_url: Optional[str]) -> Optional[str]:
        """
        Run EXPLAIN against the real target DB without executing the query.
        Catches unknown-column/ambiguous-join/type errors static validation
        can't see. Returns None if it passes, or the error string if not.
        Never raises — a DB that doesn't support EXPLAIN (or is briefly
        unreachable) just skips this check rather than failing generation.
        """
        try:
            engine = self._get_engine(database_url)
            async with engine.connect() as conn:
                await conn.execute(text(f"EXPLAIN {sql}"))
                await conn.rollback()
            return None
        except Exception as db_err:
            return str(db_err)[:500]

    def _build_public_summary(self, artifact: SQLGenerationArtifact) -> str:
        if artifact.needs_clarification:
            question = artifact.clarification_question or "Can you clarify the request?"
            return question
        if artifact.final_user_response:
            return artifact.final_user_response
        if artifact.explanation:
            return artifact.explanation
        return "SQL query generated successfully."

    @staticmethod
    def _get_async_database_url(url: str) -> str:
        """Convert sync database URL to async variant."""
        if "sqlite" in url:
            return url.replace("sqlite://", "sqlite+aiosqlite://")
        elif "postgresql" in url:
            url = url.replace("postgresql+psycopg2://", "postgresql+asyncpg://")
            url = url.replace("postgresql://", "postgresql+asyncpg://")
            return url
        elif "mysql" in url:
            url = url.replace("mysql+pymysql://", "mysql+aiomysql://")
            url = url.replace("mysql://", "mysql+aiomysql://")
            return url
        return url

    @staticmethod
    def _get_engine(database_url: str = None):
        """Get or create a cached async engine for the given database URL."""
        url = database_url or settings.DATABASE_URL
        async_url = SQLService._get_async_database_url(url)

        if async_url not in SQLService._engines:
            if len(SQLService._engines) >= 50:
                oldest_key = next(iter(SQLService._engines))
                oldest_engine = SQLService._engines.pop(oldest_key)
                logger.info(f"Cache size limit reached. Evicting oldest database engine: {oldest_key}")
                try:
                    import asyncio
                    asyncio.create_task(oldest_engine.dispose())
                except Exception as e:
                    logger.warning(f"Failed to dispose evicted engine: {e}")

            connect_args = (
                {"check_same_thread": False, "timeout": settings.CONNECTION_TIMEOUT_SQLITE}
                if "sqlite" in async_url
                else {"timeout": settings.CONNECTION_TIMEOUT_POSTGRES, "command_timeout": settings.COMMAND_TIMEOUT_POSTGRES}
            )
            SQLService._engines[async_url] = create_async_engine(
                async_url,
                echo=False,
                pool_size=settings.SQL_POOL_SIZE,
                max_overflow=settings.SQL_MAX_OVERFLOW,
                pool_timeout=settings.SQL_POOL_TIMEOUT,
                pool_recycle=settings.POOL_RECYCLE_SECONDS,
                pool_pre_ping=True,
                connect_args=connect_args,
            )
        return SQLService._engines[async_url]

    async def generate_sql(
        self,
        user_query: str,
        system_prompt: str = None,
        context: Optional[Dict[str, Any]] = None,
        session_id: Optional[str] = None,
        client_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generate structured SQL artifacts from a natural language query.

        Args:
            user_query: Natural language query
            system_prompt: Optional prompt overlay or legacy prompt string
            context: Optional structured SQL context from the caller
            session_id: Chat session id — enables follow-up memory (layer 13/14).
                        Optional; if omitted, follow-up context is simply skipped.
            client_id: Tenant/client id — scopes the business glossary
                       (layer 4/16). Optional; defaults to a shared glossary.

        Returns:
            Dict with structured SQL plan, query, validation, and summary fields
        """
        if not user_query or not user_query.strip():
            raise InvalidSQLError("Query cannot be empty")

        if len(user_query) > settings.MAX_QUERY_LENGTH:
            raise InvalidSQLError(f"Query too long (max {settings.MAX_QUERY_LENGTH} characters)")

        try:
            logger.info(f"Generating SQL for query: {user_query[:100]}...")

            context = dict(context or {})
            context["schema_source"] = "stored_text"

            database_url = context.get("database_url")
            retriever: Optional[TableRetriever] = None
            join_graph: Optional[JoinGraph] = None
            column_index: Dict[str, List[str]] = {}

            # ROOT CAUSE FIX (unchanged): prefer the real, live schema over
            # the hand-typed database_schema text field.
            if database_url:
                try:
                    snapshot = await get_live_schema_snapshot(
                        database_url,
                        allowed_tables=context.get("allowed_tables"),
                    )
                    context["database_schema"] = snapshot.schema_text
                    context["schema_source"] = "live_introspection"
                    column_index = snapshot.column_index

                    all_tables = snapshot.table_names

                    # LAYER 3 — retrieval. Only bother narrowing down when the
                    # schema is actually big enough for it to matter.
                    if len(all_tables) > self.RETRIEVAL_TRIGGER_TABLE_COUNT:
                        retriever = TableRetriever.from_schema_text(snapshot.schema_text)
                        relevant_tables = retriever.retrieve(
                            user_query,
                            top_k=self.TABLE_RETRIEVAL_TOP_K,
                            always_include=context.get("pinned_tables"),
                        )
                        # re-fetch schema text scoped to just the relevant
                        # tables — cache makes this a near-free repeat call
                        narrowed_snapshot = await get_live_schema_snapshot(
                            database_url, allowed_tables=relevant_tables
                        )
                        context["database_schema"] = narrowed_snapshot.schema_text
                        context["allowed_tables"] = narrowed_snapshot.table_names
                        column_index = narrowed_snapshot.column_index
                        fk_edges_for_graph = narrowed_snapshot.fk_edges or snapshot.fk_edges
                    else:
                        context["allowed_tables"] = all_tables
                        fk_edges_for_graph = snapshot.fk_edges

                    # LAYER 2 — join graph over the (possibly narrowed) FK set.
                    # Build from the FULL snapshot's edges when available so
                    # multi-hop paths through a table outside the narrowed
                    # set can still be found; fall back to the narrowed set.
                    if snapshot.fk_edges:
                        join_graph = JoinGraph.from_introspected_fks(snapshot.fk_edges)
                        join_hint_text = join_graph.render_join_hint(context["allowed_tables"])
                        if join_hint_text:
                            context["join_hint_text"] = join_hint_text

                    logger.debug(
                        f"Using live-introspected schema ({len(context['allowed_tables'])} tables, "
                        f"{len(snapshot.fk_edges)} FK edges) instead of stored text"
                    )
                except SchemaIntrospectionError as exc:
                    logger.warning(
                        f"Live schema introspection failed, falling back to stored "
                        f"database_schema text: {exc}"
                    )

            # LAYER 4/16 — business glossary, scoped to client if given.
            glossary = BusinessGlossary(client_id=client_id or "default")
            glossary_hint = glossary.render_for_prompt(user_query)
            if glossary_hint:
                context["glossary_hint_text"] = glossary_hint

            # LAYER 13/14 — follow-up / conversational memory.
            if session_id:
                followup_hint = sql_memory.build_followup_context(session_id, user_query)
                if followup_hint:
                    context["followup_context_text"] = followup_hint

            # LAYER 15 — cross-session semantic example bank (new).
            if self.db_session:
                try:
                    example_hint = await sql_example_bank.retrieve_examples(self.db_session, user_query)
                    if example_hint:
                        context["example_context_text"] = example_hint
                except Exception as exc:
                    logger.warning(f"SQL example bank retrieval failed, continuing without it: {exc}")

            structured_context = self._build_context(context, system_prompt)
            structured_context["schema_source"] = context["schema_source"]
            structured_context.setdefault("database_type", context.get("database_type") if context else "PostgreSQL")
            structured_context.setdefault("version", context.get("version") if context else "16")

            key = self._cache_key(user_query, structured_context)
            cached = SQLService._generation_cache.get(key)
            if cached:
                logger.info(f"SQL cache hit for query: {user_query[:60]}")
                return {**cached, "cache_hit": True}

            # LAYER 5 — Planner Agent. Falls back to the legacy heuristic
            # only when there's no live snapshot to build a retriever/graph from.
            if retriever or join_graph:
                planner = QueryPlanner(retriever=retriever, join_graph=join_graph, glossary=glossary)
                plan_dict = planner.plan(
                    user_query,
                    all_allowed_tables=structured_context.get("allowed_tables", []),
                    top_k=self.TABLE_RETRIEVAL_TOP_K,
                    pinned_tables=context.get("pinned_tables"),
                )
                plan_dict = {k: v for k, v in plan_dict.items() if not k.startswith("_")}
                plan_hint = SQLQueryPlan(**plan_dict)
            else:
                plan_hint = self._infer_query_plan(user_query, structured_context)

            structured_context["chart_hint"] = structured_context.get("chart_hint") or plan_hint.chart_type

            prompt = self._build_generation_prompt(user_query, structured_context, plan_hint)

            logger.debug(f"Calling Ollama with model={self.ollama.model}, temp={settings.SQL_TEMPERATURE}")
            raw_output = await self._generate_structured_response(
                prompt=prompt,
                max_tokens=settings.MAX_TOKENS_SQL,
                temperature=settings.SQL_TEMPERATURE,
            )
            logger.info(f"[SQL] Ollama raw response (full):\n{raw_output if raw_output else 'EMPTY'}")

            parsed_output = extract_json_payload(raw_output)
            if not isinstance(parsed_output, dict):
                # A response that looks like JSON but doesn't parse is, in
                # practice, almost always mid-token truncation on a large
                # multi-CTE query hitting MAX_TOKENS_SQL - not a genuinely
                # malformed model output. Retry once with a much bigger
                # budget before giving up, since failing here means the
                # user gets nothing for a query that was otherwise fine.
                looks_truncated = bool(raw_output) and not raw_output.rstrip().endswith("}")
                logger.warning(
                    f"[SQL] JSON parse failed, len={len(raw_output or '')}, "
                    f"looks_truncated={looks_truncated}, tail={raw_output[-120:] if raw_output else ''!r}"
                )
                if looks_truncated:
                    retry_budget = max(settings.MAX_TOKENS_SQL * 3, 6000)
                    logger.warning(f"[SQL] Retrying with max_tokens={retry_budget} after apparent truncation")
                    raw_output = await self._generate_structured_response(
                        prompt=prompt,
                        max_tokens=retry_budget,
                        temperature=settings.SQL_TEMPERATURE,
                    )
                    logger.info(f"[SQL] Ollama raw response after retry (full):\n{raw_output if raw_output else 'EMPTY'}")
                    parsed_output = extract_json_payload(raw_output)

            if not isinstance(parsed_output, dict):
                raise InvalidSQLError("SQL model output was not valid JSON")

            artifact = SQLGenerationArtifact(raw_model_output=raw_output)
            artifact.query_plan = plan_hint
            if isinstance(parsed_output.get("query_plan"), dict):
                try:
                    artifact.query_plan = SQLQueryPlan(**parsed_output["query_plan"])
                except Exception:
                    logger.warning("Model returned invalid query_plan JSON; using heuristic plan")

            artifact.sql = (parsed_output.get("sql") or "").strip()
            artifact.tables_used = parsed_output.get("tables_used") or artifact.query_plan.tables
            artifact.confidence = self._safe_float(parsed_output.get("confidence"), artifact.query_plan.confidence)
            artifact.needs_clarification = bool(parsed_output.get("needs_clarification", artifact.query_plan.needs_clarification))
            artifact.clarification_question = parsed_output.get("clarification_question") or artifact.query_plan.clarification_question
            artifact.explanation = (parsed_output.get("explanation") or "").strip()
            artifact.chart_recommended = bool(parsed_output.get("chart_recommended", False))
            artifact.final_user_response = artifact.clarification_question if artifact.needs_clarification else artifact.explanation

            if artifact.needs_clarification:
                return {
                    "success": True,
                    "needs_clarification": True,
                    "clarification_question": artifact.clarification_question,
                    "confidence": artifact.confidence,
                    "query_plan": artifact.query_plan.model_dump(),
                    "summary": artifact.final_user_response,
                    "message": artifact.final_user_response,
                }

            artifact.sql = self._repair_common_schema_mismatches(artifact.sql)
            artifact.validated_sql = self.validator.add_limit(artifact.sql, settings.MAX_SQL_ROWS)
            artifact.sql = artifact.validated_sql

            # LAYER 7/8 — validate, then repair-loop against real EXPLAIN
            # feedback from the target DB (up to MAX_REPAIR_ATTEMPTS), not
            # just a single static-validation-triggered repair.
            db_error: Optional[str] = None
            for attempt in range(self.MAX_REPAIR_ATTEMPTS):
                validation_report = self.validator.analyze(
                    artifact.sql,
                    allowed_tables=structured_context.get("allowed_tables"),
                    allowed_columns=column_index or None,
                    max_rows=settings.MAX_SQL_ROWS,
                )
                artifact.validation = validation_report

                static_ok = validation_report.is_valid
                if static_ok and database_url:
                    db_error = await self._explain_check(artifact.sql, database_url)
                else:
                    db_error = None

                if static_ok and not db_error:
                    break  # validated AND (if checkable) explainable — done

                if attempt == self.MAX_REPAIR_ATTEMPTS - 1:
                    break  # out of attempts, fall through with best-effort SQL

                repaired_sql = await self._attempt_repair(
                    original_sql=artifact.sql,
                    validation_report=validation_report,
                    user_query=user_query,
                    schema_context=structured_context,
                    db_error=db_error,
                )
                if not repaired_sql:
                    break

                reason = (
                    db_error
                    or (validation_report.errors[0] if validation_report.errors else "Validation failed")
                )
                artifact.repair_steps.append(
                    {
                        "attempt": attempt + 1,
                        "reason": reason,
                        "original_sql": artifact.sql,
                        "repaired_sql": repaired_sql,
                    }
                )
                repaired_sql = self._repair_common_schema_mismatches(repaired_sql)
                repaired_sql = self.validator.add_limit(repaired_sql, settings.MAX_SQL_ROWS)
                artifact.sql = repaired_sql
                artifact.validated_sql = repaired_sql

            if not artifact.validation.is_valid:
                raise InvalidSQLError(artifact.validation.errors[0] if artifact.validation.errors else "Generated SQL failed validation")

            # LAYER 20 — confidence score. Blend model confidence with hard
            # signal: did we need repairs, and did the final query pass a
            # real EXPLAIN against the DB.
            repair_penalty = 0.06 * len(artifact.repair_steps)
            explain_bonus = 0.05 if (database_url and not db_error) else 0.0
            artifact.confidence = round(max(0.05, min(0.99, artifact.confidence - repair_penalty + explain_bonus)), 2)

            artifact.final_user_response = artifact.explanation or "SQL query generated successfully."

            # LAYER 19 — explain SQL in plain language (deterministic, no
            # extra LLM call — built from the join hint already computed).
            join_explanation = context.get("join_hint_text", "")

            artifact.execution_metadata = {
                "model": getattr(self.ollama, "model", None),
                "temperature": settings.SQL_TEMPERATURE,
                "max_tokens": settings.MAX_TOKENS_SQL,
                "schema_tables": structured_context.get("allowed_tables", []),
                "schema_source": structured_context.get("schema_source", "stored_text"),
                "validation_warnings": artifact.validation.warnings,
                "repair_attempts": len(artifact.repair_steps),
                "explain_checked": bool(database_url),
                "explain_passed": database_url is not None and not db_error,
                "join_explanation": join_explanation,
            }

            logger.info(f"[SQL] Successfully generated SQL (full):\n{artifact.sql}")

            result = {
                "success": True,
                "sql": artifact.sql,
                "validated_sql": artifact.validated_sql,
                "query_plan": artifact.query_plan.model_dump(),
                "tables_used": artifact.tables_used,
                "confidence": artifact.confidence,
                "needs_clarification": artifact.needs_clarification,
                "clarification_question": artifact.clarification_question,
                "explanation": artifact.explanation,
                "chart_recommended": artifact.chart_recommended,
                "validation": artifact.validation.model_dump(),
                "repair_steps": artifact.repair_steps,
                "execution_metadata": artifact.execution_metadata,
                "summary": artifact.final_user_response or artifact.explanation or "SQL query generated successfully.",
                "raw_model_output": artifact.raw_model_output,
                "message": artifact.final_user_response or artifact.explanation or "SQL query generated successfully.",
            }

            if len(SQLService._generation_cache) >= SQLService._CACHE_MAX:
                oldest_key = next(iter(SQLService._generation_cache))
                SQLService._generation_cache.pop(oldest_key, None)
            SQLService._generation_cache[key] = result

            # LAYER 13/14 — remember this turn for follow-up questions.
            if session_id:
                sql_memory.record_successful_turn(
                    session_id=session_id,
                    user_query=user_query,
                    sql=artifact.sql,
                    tables_used=artifact.tables_used or [],
                )

            # LAYER 15 — grow the persistent example bank (new).
            if self.db_session:
                try:
                    await sql_example_bank.record_example(
                        self.db_session,
                        question=user_query,
                        sql=artifact.sql,
                        tables_used=artifact.tables_used or [],
                        had_repair=len(artifact.repair_steps),
                    )
                except Exception as exc:
                    logger.warning(f"Failed to record SQL example: {exc}")

            return result

        except LLMError as e:
            logger.error(f"LLM error in SQL generation: {str(e)}")
            raise
        except InvalidSQLError as e:
            logger.error(f"Invalid SQL error: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error in SQL generation: {str(e)}")
            raise LLMError(f"Failed to generate SQL: {str(e)}")

    @staticmethod
    def _extract_alias_table_map(sql: str) -> Dict[str, str]:
        """
        Map every alias used in FROM/JOIN clauses to the real table it's
        bound to, e.g. {"c": "customers", "o": "orders"}. Unaliased tables
        map to themselves (lowercased). Used so the legacy rewrite rules
        below only fire for the *specific table* they were written for,
        never for an unrelated table that happens to reuse the same
        one-letter alias.
        """
        alias_map: Dict[str, str] = {}
        # FROM/JOIN table_name [AS] alias  — alias is optional
        pattern = re.compile(
            r"\b(?:FROM|JOIN)\s+([a-zA-Z_][\w]*)(?:\s+(?:AS\s+)?([a-zA-Z_][\w]*))?",
            re.IGNORECASE,
        )
        reserved = {
            "on", "where", "group", "order", "having", "limit", "select",
            "inner", "left", "right", "outer", "full", "cross", "join",
            "as", "using",
        }
        for match in pattern.finditer(sql):
            table = match.group(1).lower()
            alias = (match.group(2) or "").lower()
            if alias and alias not in reserved:
                alias_map[alias] = table
            alias_map[table] = table  # allow unaliased table.column references too
        return alias_map

    @staticmethod
    def _repair_common_schema_mismatches(sql: str) -> str:
        """Fix frequent SQL generation mismatches against known metadata tables.

        ALIAS-AWARE: every rewrite below first checks which real table the
        alias in `sql` is actually bound to (via _extract_alias_table_map)
        before touching it. Earlier versions rewrote `c.name` -> `c.client_name`
        for ANY alias literally named `c`, including a real `customers c`
        table that never had a `client_name` column — corrupting valid SQL
        instead of fixing broken SQL. Every rule here now only fires when
        the alias resolves to the specific legacy table it was written for.

        Kept as a fast-path safety net even with live introspection + the
        column-existence validator + the EXPLAIN repair loop now in place —
        it catches the exact same handful of recurring aliases before they
        even reach validation, saving a repair round-trip. Not a substitute
        for the layers above; a supplement to them.
        """
        repaired = sql
        alias_map = SQLService._extract_alias_table_map(repaired)

        def _alias_is(alias: str, *table_names: str) -> bool:
            return alias_map.get(alias.lower()) in {t.lower() for t in table_names}

        if re.search(r"\bfrom\s+documents\b", repaired, flags=re.IGNORECASE):
            repaired = re.sub(r"\bcontent\b", "filename", repaired, flags=re.IGNORECASE)
            repaired = re.sub(r"\btitle\b", "filename", repaired, flags=re.IGNORECASE)

        # "clients" as a table name doesn't exist in this DB — it's really
        # client_masters. Renaming the table itself is always safe (a table
        # named literally "clients" never resolves anyway).
        repaired = re.sub(r"\bjoin\s+clients\b", "JOIN client_masters", repaired, flags=re.IGNORECASE)
        repaired = re.sub(r"\bfrom\s+clients\b", "FROM client_masters", repaired, flags=re.IGNORECASE)
        # re-map alias table names post-rename so the checks below see it
        alias_map = SQLService._extract_alias_table_map(repaired)

        # c.name -> c.client_name — ONLY when c is actually client_masters.
        # A `customers c` table (different table, real `name` or similar
        # column) must never be touched by this rule.
        for alias, table in list(alias_map.items()):
            if table in ("client_masters", "clients") and alias != table:
                repaired = re.sub(
                    rf"\b{re.escape(alias)}\.name\b", f"{alias}.client_name", repaired, flags=re.IGNORECASE
                )
        repaired = re.sub(r"\bclients\.name\b", "client_masters.client_name", repaired, flags=re.IGNORECASE)

        # d.client_id -> d.owner_client_id — ONLY when d is datasets.
        for alias, table in list(alias_map.items()):
            if table == "datasets" and alias != table:
                repaired = re.sub(
                    rf"\b{re.escape(alias)}\.client_id\b", f"{alias}.owner_client_id", repaired, flags=re.IGNORECASE
                )
                repaired = re.sub(
                    rf"\b{re.escape(alias)}\.name\b", f"{alias}.dataset_name", repaired, flags=re.IGNORECASE
                )

        repaired = re.sub(r"\bjoin\s+messages\b", "JOIN chat_messages", repaired, flags=re.IGNORECASE)
        repaired = re.sub(r"\bfrom\s+messages\b", "FROM chat_messages", repaired, flags=re.IGNORECASE)

        # users -> internal_users, plus its column renames — ONLY applied to
        # aliases actually bound to the (renamed) internal_users table, and
        # ONLY when the query touches internal_users/users at all.
        repaired = re.sub(r"\bfrom\s+users\b", "FROM internal_users", repaired, flags=re.IGNORECASE)
        repaired = re.sub(r"\bjoin\s+users\b", "JOIN internal_users", repaired, flags=re.IGNORECASE)
        alias_map = SQLService._extract_alias_table_map(repaired)
        for alias, table in list(alias_map.items()):
            if table in ("internal_users", "users") and alias != table:
                repaired = re.sub(rf"\b{re.escape(alias)}\.username\b", f"{alias}.email", repaired, flags=re.IGNORECASE)
                repaired = re.sub(rf"\b{re.escape(alias)}\.name\b", f"{alias}.full_name", repaired, flags=re.IGNORECASE)
                repaired = re.sub(rf"\b{re.escape(alias)}\.first_name\b", f"{alias}.full_name", repaired, flags=re.IGNORECASE)
                repaired = re.sub(rf"\b{re.escape(alias)}\.last_name\b", f"{alias}.full_name", repaired, flags=re.IGNORECASE)
                repaired = re.sub(rf"\b{re.escape(alias)}\.user_id\b", f"{alias}.id", repaired, flags=re.IGNORECASE)

        repaired = re.sub(r"\bOR\s+OR\b", "OR", repaired, flags=re.IGNORECASE)

        return repaired

    @staticmethod
    def _should_fallback_to_default_database(error: Exception) -> bool:
        message = str(error).lower()
        return (
            "does not exist" in message
            and "database" in message
        ) or (
            "unknown database" in message
        )

    async def execute_sql(self, sql: str, database_url: str = None, page: int = 1, page_size: int = 100) -> Dict[str, Any]:
        """
        Execute validated SQL query.

        Args:
            sql: SQL query to execute
            database_url: Target database URL (uses system database if None)
            page: Page number for result pagination
            page_size: Rows per page

        Returns:
            Dict with success status, data, columns, and row count
        """
        if not sql or not sql.strip():
            raise InvalidSQLError("SQL cannot be empty")

        sql = self._repair_common_schema_mismatches(sql.strip())

        validation_report = self.validator.analyze(sql, max_rows=settings.MAX_SQL_ROWS)
        if not validation_report.is_valid:
            raise InvalidSQLError(validation_report.errors[0] if validation_report.errors else "Invalid SQL")

        try:
            logger.info(f"[SQL] Executing SQL (full):\n{sql}")

            engine = self._get_engine(database_url)
            explain_plan = None

            async with engine.connect() as conn:
                if database_url and "postgres" in (database_url or "").lower():
                    try:
                        explain_result = await conn.execute(text(f"EXPLAIN (FORMAT JSON) {sql}"))
                        explain_row = explain_result.fetchone()
                        if explain_row:
                            explain_plan = explain_row[0]
                    except Exception as explain_error:
                        logger.debug(f"EXPLAIN plan inspection skipped: {explain_error}")
                        await conn.rollback()

                result = await conn.execute(
                    text(sql).execution_options(timeout=settings.SQL_TIMEOUT)
                )

                fetched_rows = result.fetchall()
                rows = [dict(row._mapping) for row in fetched_rows]
                rows = self._serialize_rows(rows)
                columns = list(rows[0].keys()) if rows else []

                offset = (page - 1) * page_size
                total_rows = len(rows)
                page_rows = rows[offset : offset + page_size]

                response_data = {
                    "data": page_rows,
                    "columns": columns,
                    "row_count": len(page_rows),
                    "total_rows": total_rows,
                    "page": page,
                    "page_size": page_size,
                    "total_pages": (total_rows + page_size - 1) // page_size,
                    "has_next": offset + page_size < total_rows,
                    "has_prev": page > 1,
                    "data_truncated": total_rows > page_size,
                    "explain_plan": explain_plan,
                }

                logger.info(f"SQL executed successfully: {total_rows} total rows, returning {len(page_rows)} rows for page {page}")

                if total_rows == 0:
                    # Zero rows from a query that parses and runs fine is
                    # almost always a bad JOIN condition or an overly
                    # strict WHERE, not a system failure. Log the plan and
                    # a per-table row count so the actual empty link in the
                    # join chain is visible instead of guessed at.
                    logger.warning(f"[SQL] ZERO ROWS returned. Explain plan: {explain_plan}")
                    try:
                        table_names = re.findall(r'(?:FROM|JOIN)\s+"?([a-zA-Z_][a-zA-Z0-9_]*)"?', sql, re.IGNORECASE)
                        seen = []
                        for t in table_names:
                            if t.lower() in seen:
                                continue
                            seen.append(t.lower())
                            try:
                                count_result = await conn.execute(text(f'SELECT COUNT(*) FROM "{t}"'))
                                cnt = count_result.scalar()
                                logger.warning(f"[SQL] table '{t}' has {cnt} row(s) (unfiltered)")
                            except Exception as count_err:
                                logger.warning(f"[SQL] could not count table '{t}': {count_err}")
                                await conn.rollback()
                    except Exception as diag_err:
                        logger.warning(f"[SQL] zero-row diagnostics failed: {diag_err}")

                return {
                    "success": True,
                    **response_data,
                    "validated_sql": sql,
                    "execution_metadata": {
                        "timeout_seconds": settings.SQL_TIMEOUT,
                        "max_rows": settings.MAX_SQL_ROWS,
                        "explain_available": explain_plan is not None,
                    },
                }

        except OperationalError as e:
            logger.error(f"Database operational error: {str(e)}")
            if database_url and database_url != settings.DATABASE_URL and self._should_fallback_to_default_database(e):
                logger.warning(
                    "Falling back to configured workspace database after target database lookup failed: %s",
                    database_url,
                )
                return await self.execute_sql(sql, database_url=settings.DATABASE_URL)
            raise DatabaseError(f"Database connection error: {str(e)}")
        except SQLAlchemyError as e:
            logger.error(f"SQL execution error: {str(e)}")
            raise DatabaseError(f"Query execution failed: {str(e)}")
        except Exception as e:
            logger.error(f"Unexpected error in SQL execution: {str(e)}")
            if database_url and database_url != settings.DATABASE_URL and self._should_fallback_to_default_database(e):
                logger.warning(
                    "Falling back to configured workspace database after target database lookup failed: %s",
                    database_url,
                )
                return await self.execute_sql(sql, database_url=settings.DATABASE_URL)
            raise DatabaseError(f"Execution failed: {str(e)}")

    @staticmethod
    def _serialize_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Serialize rows with proper type handling."""
        serialized: List[Dict[str, Any]] = []
        for row in rows:
            new_row: Dict[str, Any] = {}
            for k, v in row.items():
                if isinstance(v, datetime.datetime):
                    if v.hour == 0 and v.minute == 0 and v.second == 0:
                        new_row[k] = v.strftime('%Y-%m-%d')
                    else:
                        new_row[k] = v.strftime('%Y-%m-%d %H:%M:%S')
                elif isinstance(v, datetime.date):
                    new_row[k] = v.strftime('%Y-%m-%d')
                elif isinstance(v, datetime.time):
                    new_row[k] = v.strftime('%H:%M:%S')
                else:
                    new_row[k] = v
            serialized.append(new_row)
        return serialized

    @staticmethod
    def _humanize_column(col: str) -> str:
        """Fallback if the LLM label call fails: strip alias prefix, title-case."""
        name = col.split(".")[-1].replace("_", " ").strip()
        return " ".join(w.capitalize() for w in name.split()) or col

    async def _generate_friendly_labels(self, columns: List[str], user_query: str) -> Dict[str, str]:
        """Ask the model for short, human-friendly display labels for raw
        SQL column names, so the user never sees `salesperson_email` or
        `oi.qty` in a table header. Cheap, small, single call. Falls back
        to a deterministic title-case if the model call fails for any
        reason - the user should never see a raw column name either way.
        """
        if not columns:
            return {}
        fallback = {c: self._humanize_column(c) for c in columns}
        try:
            prompt = (
                f"User question: {user_query}\n\n"
                f"Raw SQL column names: {json.dumps(columns)}\n\n"
                "For each raw column name, produce a short, human-friendly display "
                "label: Title Case, 1-4 words, no underscores, no table prefixes, "
                "no abbreviations unless universally understood (e.g. SKU, ID).\n"
                "Return ONLY a flat JSON object mapping each raw column name to its "
                "label, e.g. {\"customer_name\": \"Customer Name\", \"pay_status\": "
                "\"Payment Status\"}. No markdown, no extra text."
            )
            raw = await self.ollama.generate(
                prompt=prompt,
                system_prompt="You return only valid JSON mapping technical column names to short human-friendly labels.",
                temperature=0.1,
                max_tokens=500,
            )
            parsed = extract_json_payload(raw)
            if isinstance(parsed, dict):
                return {c: (parsed.get(c) or fallback[c]) for c in columns}
        except Exception as e:
            logger.warning(f"[SQL] friendly label generation failed, using heuristic fallback: {e}")
        return fallback

    @staticmethod
    def _format_indian_number(value: Any) -> str:
        """Format a large number using the Indian numbering system
        (Lakh = 1,00,000, Crore = 1,00,00,000), which is what makes a
        figure like 123456789 actually readable to the user instead of
        a wall of digits. Small numbers pass through with normal
        thousands separators.
        """
        try:
            num = float(value)
        except (TypeError, ValueError):
            return value
        negative = num < 0
        num = abs(num)
        if num >= 1_00_00_000:
            out = f"{num / 1_00_00_000:.2f} Cr"
        elif num >= 1_00_000:
            out = f"{num / 1_00_000:.2f} L"
        elif num >= 1_000:
            out = f"{num:,.0f}"
        else:
            out = f"{num:,.2f}" if not float(num).is_integer() else f"{num:,.0f}"
        return f"-{out}" if negative else out

    def _apply_number_formatting(
        self, columns: List[str], rows: List[Dict[str, Any]], threshold: float = 100_000
    ) -> List[Dict[str, Any]]:
        """Reformat any numeric column whose values commonly run large
        (amounts, revenue, totals - anything crossing into lakhs/crores)
        into Indian short-form. Only touches columns where every non-null
        value is numeric, so IDs, dates already-stringified, etc. are
        left untouched. Operates on a copy - callers doing chart
        generation from the same data should run that BEFORE calling this,
        since charts need real numbers, not formatted strings.
        """
        if not rows:
            return rows

        numeric_cols = set()
        for col in columns:
            vals = [r.get(col) for r in rows if r.get(col) is not None]
            if not vals:
                continue
            if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
                if max(abs(v) for v in vals) >= threshold:
                    numeric_cols.add(col)

        if not numeric_cols:
            return rows

        formatted_rows = []
        for r in rows:
            nr = dict(r)
            for col in numeric_cols:
                v = nr.get(col)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    nr[col] = self._format_indian_number(v)
            formatted_rows.append(nr)
        return formatted_rows

    async def prepare_display_result(
        self, user_query: str, columns: List[str], rows: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Turn a raw execution result into what the user should actually
        see: friendly column labels instead of raw SQL names, and large
        numbers formatted in lakhs/crores. Call this LAST, after chart
        config generation (which needs real column names and real
        numbers), never before.
        """
        if not columns:
            return {"columns": columns, "data": rows}

        labels = await self._generate_friendly_labels(columns, user_query)
        formatted_rows = self._apply_number_formatting(columns, rows)

        display_columns = [labels.get(c, c) for c in columns]
        display_rows = [
            {labels.get(c, c): row.get(c) for c in columns}
            for row in formatted_rows
        ]
        return {"columns": display_columns, "data": display_rows}

    async def generate_chart_config(
        self,
        user_query: str,
        columns: List[str],
        rows: List[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        """
        Generate chart configuration from query and result set.
        Determines whether to display as table or chart based on user query hints.

        Args:
            user_query: Original user query
            columns: Column names from query result
            rows: Sample rows from query result

        Returns:
            ChartConfig dict or None if generation fails
        """
        if not rows or not columns:
            logger.debug("Cannot generate chart - no rows or columns")
            return None

        try:
            sample_rows = jsonable_encoder(rows[:5])
            chart_json = json.dumps(sample_rows)

            _chart_template = None
            if self.db_session:
                try:
                    _sp_svc = SystemPromptService(self.db_session)
                    _sp_row = await _sp_svc.get_by_type('CHART_CONFIG')
                    if _sp_row:
                        _chart_template = _sp_row.prompt_template
                        logger.debug("Using CHART_CONFIG prompt from system_prompts table")
                except Exception as _sp_err:
                    logger.warning(f"Could not load CHART_CONFIG system_prompt from DB: {_sp_err}")

            if _chart_template:
                normalized_template = _chart_template
                template_replacements = {
                    "{json.dumps(sample_rows)}": "{json_data}",
                    "{json.dumps(rows)}": "{json_data}",
                    "{json.dumps(data)}": "{json_data}",
                }
                for old_token, new_token in template_replacements.items():
                    normalized_template = normalized_template.replace(old_token, new_token)

                class _SafeFormatDict(dict):
                    def __missing__(self, key):
                        return "{" + key + "}"

                prompt_values = {
                    "user_query": user_query,
                    "columns": columns,
                    "json_data": chart_json,
                    "json": chart_json,
                    "rows": chart_json,
                    "sample_rows": chart_json,
                }

                try:
                    prompt = normalized_template.format_map(_SafeFormatDict(prompt_values))
                except Exception as _fmt_err:
                    logger.warning(f"CHART_CONFIG template formatting failed: {_fmt_err}. Falling back to default prompt")
                    _chart_template = None

            if not _chart_template:
                prompt = f"""Analyze this query and data, then respond with ONLY a valid JSON object. No markdown, no explanations.

User request: {user_query}
Columns: {columns}
Sample rows: {chart_json}

CRITICAL INSTRUCTIONS:
1. If user query mentions: chart, graph, plot, visualize, trend, compare, or chart type -> set type=chart
2. Otherwise -> set type=table
3. ONLY include fields based on type:
   - type=table: only return {{"type": "table", "description": "..."}}
   - type=chart: only return {{"type": "chart", "chart": {{...}}, "description": "..."}}
4. Chart must have: type (bar/line/pie/area/scatter), x, y, title, series (optional)
5. y can be: single column string OR array of columns for multi-series charts
6. series is for additional grouping dimension (optional, set to null if not needed)
7. Response MUST be ONLY valid JSON - no extra text
8. description should be of 1-2 line consisting of summary of data and chartgeneration
EXAMPLES:

Single Column Chart:
{{"type": "chart",
 "chart": {{"type": "bar",
   "x": "priority",
   "y": "count",
   "series": null,
   "title": "Tickets by Priority"}},
"description": "Displays the count of tickets grouped by their priority level."}}

Multi-Column Chart:
{{"type": "chart",
 "chart": {{"type": "line",
   "x": "month",
   "y": ["revenue", "profit", "cost"],
   "series": null,
   "title": "Monthly Financials"}},
   "description": "Shows revenue, profit, and cost trends across months."}}

With Series Grouping:
{{"type": "chart",
"chart": {{"type": "bar",
 "x": "product",
 "y": "sales",
 "series": "region",
 "title": "Sales by Product and Region"}},
 "description": "Compares sales performance by product category across different regions."}}

Table Response:
{{"type": "table",
 "description": "Displays detailed transaction records in tabular format."}}

Now respond with ONLY JSON for the user request:"""

            raw = await self.ollama.generate(
                prompt=prompt,
                system_prompt=settings.CHART_CONFIG_FALLBACK_SYSTEM_PROMPT,
                temperature=settings.CHART_CONFIG_TEMPERATURE,
                max_tokens=settings.MAX_TOKENS_CHART_CONFIG
            )

            raw = raw.strip()
            raw = raw.replace("```json", "").replace("```", "").strip()

            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as e:
                logger.warning(f"Failed to parse chart JSON: {e}")
                return None

            try:
                chart_cfg = ChartConfig(**parsed)
            except Exception as e:
                logger.warning(f"ChartConfig validation error: {e}")
                return None

            if chart_cfg.type == "chart" and chart_cfg.chart:
                missing = set()
                if chart_cfg.chart.x not in columns:
                    missing.add(chart_cfg.chart.x)

                y_items = chart_cfg.chart.y if isinstance(chart_cfg.chart.y, list) else [chart_cfg.chart.y]
                for col in y_items:
                    if col not in columns:
                        missing.add(col)

                if chart_cfg.chart.series and chart_cfg.chart.series not in columns:
                    missing.add(chart_cfg.chart.series)

                if missing:
                    logger.warning(f"Chart references unknown columns: {missing}")
                    return None
            logger.info(f"result that will be returned: {chart_cfg.model_dump()}")
            logger.info(f"Generated config: type={chart_cfg.type}")
            return chart_cfg.model_dump()

        except LLMError as e:
            logger.warning(f"LLM error in chart config: {e}")
            return None
        except Exception as e:
            logger.warning(f"Error generating chart config: {e}")
            return None

    async def summarize_results(
        self,
        user_query: str,
        sql: str,
        columns: List[str],
        rows: List[Dict[str, Any]],
        max_rows_in_prompt: int = 20,
    ) -> str:
        """
        Generate a natural language summary of SQL execution results.
        Uses the LLM to interpret the data in context of the user's original question.
        """
        if not rows:
            return "The query returned no results."

        sample_rows = rows[:max_rows_in_prompt]
        rows_text = json.dumps(sample_rows, default=str, ensure_ascii=False)[:3000]

        prompt = (
            f"The user asked: {user_query}\n\n"
            f"SQL query executed:\n{sql}\n\n"
            f"Columns: {', '.join(columns)}\n"
            f"Total rows returned: {len(rows)}\n"
            f"Sample data (first {len(sample_rows)} rows):\n{rows_text}\n\n"
            "Write a 1-3 sentence plain English summary of what this data shows "
            "in direct answer to the user's question. Be specific with numbers. "
            "Do not mention SQL or technical details."
        )

        system = (
            "You are a data analyst summarizing query results for a business user. "
            "Be concise, specific, and use the actual numbers from the data."
        )

        try:
            summary = await self.ollama.generate(
                prompt=prompt,
                system_prompt=system,
                temperature=0.3,
                max_tokens=200,
            )
            return summary.strip()
        except Exception as e:
            logger.warning(f"Failed to generate natural language results summary: {e}")
            return f"Query returned {len(rows)} row(s)."