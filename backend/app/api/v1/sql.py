"""SQL generation and execution API endpoints."""
import json
import logging
import time
import io
import csv
from typing import Any, Dict, Optional, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Cookie, BackgroundTasks
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.limiter import limiter
from app.db.session import get_db
from app.models.client import ClientMaster
from app.models.internal_user import InternalUser
from app.models.session import ChatMessage, ChatSession
from app.services.session_service import SessionService
from app.services.sql_service import SQLService
from app.services.analytics_service import AnalyticsService, track_api_usage_background
from app.services.db_prompt_service import DBPromptService
from app.services.database_service import DatabaseService
from app.utils.client_auth import get_hybrid_auth, AuthContext
from app.utils.prompts import generate_dynamic_sql_prompt
from app.utils.sql_mode_contract import redact_sql_trace
from app.utils.errors import InvalidSQLError, DatabaseError, ResourceNotFoundError

logger = logging.getLogger(__name__)
router = APIRouter()

class SQLGenerateRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=5000, description="Natural language query")
    session_id: Optional[str] = Field(None, description="Optional session ID. Auto-generated if not provided")
    execute: bool = Field(True, description="Whether to execute the generated SQL")
    chart: bool = Field(True, description="Whether to generate chart configuration")
    page: int = Field(1, ge=1, description="Page number for result pagination")
    page_size: int = Field(100, ge=1, le=1000, description="Rows per page")


class SQLExecuteRequest(BaseModel):
    sql: str = Field(..., min_length=1, description="SQL query to execute")
    session_id: Optional[str] = Field(None, description="Optional session ID for logging")
    page: int = Field(1, ge=1, description="Page number for result pagination")
    page_size: int = Field(100, ge=1, le=1000, description="Rows per page")


class SQLReExecuteRequest(BaseModel):
    message_id: str = Field(..., description="message_id from SQL history")
    session_id: Optional[str] = None
    page: int = Field(1, ge=1, description="Page number for result pagination")
    page_size: int = Field(100, ge=1, le=1000, description="Rows per page")


class SQLExportRequest(BaseModel):
    sql: str = Field(..., min_length=1)
    filename: Optional[str] = Field(None, description="Download filename (without .csv)")


class SQLValidateRequest(BaseModel):
    sql: str = Field(..., min_length=1, max_length=5000)


class SQLResponse(BaseModel):
    """Legacy response format for internal users."""
    success: bool
    sql: Optional[str] = None
    data: Optional[list] = None
    columns: Optional[list] = None
    row_count: Optional[int] = None
    chart: Optional[dict] = None
    error: Optional[str] = None


class ClientSQLResponse(BaseModel):
    """Simplified response format for API clients - only essential fields."""
    sql: Optional[str] = None
    data: Optional[list] = None
    columns: Optional[list] = None
    row_count: Optional[int] = None
    chart: Optional[dict] = None
    session_id: Optional[str] = None


def _parse_allowed_tables(raw) -> List[str]:
    """
    allowed_tables is stored as a JSON-encoded string in the DB
    (e.g. '["internal_users", "chat_messages"]'). Parse it properly instead
    of treating it as a plain comma-separated string, or every table name
    ends up mangled with leftover brackets/quotes and fails allowlist checks.
    """
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(t).strip() for t in raw if str(t).strip()]
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(t).strip() for t in parsed if str(t).strip()]
        except Exception:
            pass
        # Fallback: not valid JSON, treat as comma/newline separated
        return [t.strip() for t in raw.replace("[", "").replace("]", "").replace('"', "").split(",") if t.strip()]
    return []


async def _resolve_database_context(auth: AuthContext, db: AsyncSession, execute: bool = True):
    """
    Resolve the database URL and SQL prompt for the authenticated user/client.

    For internal users:
        - User has database_master_id → get DatabaseMaster.database_url
        - Get InternalDBConfig for that database_master_id → build dynamic prompt

    For API clients:
        - If execute=True AND database_access=False → 403 Error
        - If execute=True AND database_access=True AND no database → 400 Error
        - If execute=True AND database_access=True AND database assigned → Use database
        - If execute=False (SQL generation only) → Always allowed, no database needed

    Args:
        auth: Authentication context
        db: Database session
        execute: Whether SQL will be executed

    Returns: (database_url, sql_prompt, identifier_label, sql_context)
    """
    db_service = DatabaseService(db)

    if auth.is_internal_user():
        user: InternalUser = auth.user
        if not user.database_master_id:
            raise HTTPException(
                status_code=400,
                detail="No database assigned to your account. Contact your administrator."
            )

        db_master = await db_service.get_database_by_id(str(user.database_master_id))
        if not db_master or not db_master.is_active:
            raise HTTPException(status_code=400, detail="Assigned database is not available.")

        # Get internal config for prompt generation
        config = await db_service.get_internal_config_by_master_id(str(db_master.id))
        if not config:
            raise HTTPException(
                status_code=400,
                detail="Database configuration not found. Contact your administrator."
            )

        # User version overrides config version when set
        effective_version = user.version or config.version or "16"

        dynamic_prompt = generate_dynamic_sql_prompt(
            database_type=config.database_type,
            version=effective_version,
            database_schema=config.database_schema,
            allowed_tables=config.allowed_tables,
            database_description=config.description,
        )

        sql_context: Dict[str, Any] = {
            "database_type": config.database_type or "PostgreSQL",
            "version": effective_version,
            "database_schema": config.database_schema or "",
            "allowed_tables": _parse_allowed_tables(config.allowed_tables),
            "database_description": config.description or "",
            "database_name": config.database_name or "",
            "instructions": getattr(config, "instructions", None) or "",
            "user_email": user.email or "",
            "user_name": user.name or "",
            "chart_hint": None,
            # ROOT CAUSE FIX: without this, SQLService.generate_sql never sees
            # a database_url in context, so it can never call get_live_schema()
            # and always falls back to the hand-typed (and frequently stale)
            # config.database_schema text field above — which is exactly how
            # the model kept generating SQL against columns that don't exist.
            "database_url": db_master.database_url,
        }

        return db_master.database_url, dynamic_prompt, f"user:{user.email}", sql_context

    # API client flow
    client: ClientMaster = auth.client

    # Check if execution is requested but database access is disabled
    if execute and not client.database_access:
        raise HTTPException(
            status_code=403,
            detail="Database access is disabled for this client. Set execute=False for SQL generation only."
        )

    # If executing, check database assignment
    if execute and client.database_access:
        if not client.database_master_id:
            raise HTTPException(
                status_code=400,
                detail="Database must be assigned to execute SQL. Set execute=False for SQL generation only."
            )

    # Build prompt for SQL generation (works for both execution and SQL-only clients)
    # If no database assigned (SQL-only), prompt won't include specific schema
    if client.database_master_id and client.database_access:
        # Client with database assigned: use specific schema
        db_master = await db_service.get_database_by_id(str(client.database_master_id))
        if not db_master or not db_master.is_active:
            raise HTTPException(status_code=400, detail="Assigned database is not available.")
        database_url = db_master.database_url
    else:
        # SQL-only client: no specific database
        database_url = None

    dynamic_prompt = generate_dynamic_sql_prompt(
        database_type=client.database_type or "PostgreSQL",
        version=client.version or "16",
        database_schema=client.database_schema or "",
        allowed_tables=client.allowed_tables or "",
        database_description=client.database_description,
        instructions=client.instructions,
    )

    sql_context = {
        "database_type": client.database_type or "PostgreSQL",
        "version": client.version or "16",
        "database_schema": client.database_schema or "",
        "allowed_tables": _parse_allowed_tables(client.allowed_tables),
        "database_description": client.database_description or "",
        "instructions": client.instructions or "",
        "chart_hint": None,
        # ROOT CAUSE FIX: same as the internal-user branch above — this key
        # is what lets SQLService.generate_sql trigger live schema
        # introspection instead of trusting the stale stored schema text.
        "database_url": database_url,
    }

    return database_url, dynamic_prompt, f"client:{client.client_name}", sql_context


@router.post("/generate", response_model=dict)
@limiter.limit("30/minute")
async def generate_sql(
    request: Request,
    payload: SQLGenerateRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Generate SQL from natural language query.

    **Authentication Required**: Session cookie (internal users) or X-Client-Token header (API users)

    - Internal users: uses assigned database from database_master + internal_db_config prompt
    - API clients (with database): uses assigned database from database_master + client schema prompt
    - API clients (SQL-only): generates SQL without execution (set execute=False)
    - Optionally executes and generates chart config
    - Tracks API usage analytics

    **For SQL-only clients (no database assigned):**
    - Set execute=False in request
    - Will receive: sql, session_id (no execution or chart)
    - You can generate charts later using chart API with your sample data
    """
    start_time = time.time()
    result = {"success": False}
    error_message = None
    status_code = 500

    database_url, _, identity_label, sql_context = await _resolve_database_context(auth, db, execute=payload.execute)

    try:
        session_service = SessionService(db)
        session_id = None

        if payload.session_id:
            try:
                UUID(payload.session_id)
                session = await session_service.get_session(payload.session_id)
                if session:
                    session_id = payload.session_id
            except (ValueError, Exception) as exc:
                logger.warning(f"Invalid session_id format: {payload.session_id}: {exc}")

        if not session_id:
            user_id = auth.get_user_id() if auth.is_internal_user() else None
            session = await session_service.create_session(mode="sql", title="SQL Session", user_id=user_id)
            session_id = str(session.id)

        await session_service.save_message(
            session_id=session_id,
            role="user",
            mode="sql",
            content=payload.query,
        )

        # Every SQL-mode turn needs to know what happened recently in this
        # session — not just clarification replies. Follow-ups like "in pie
        # chart format pls", "yes", "now filter that by date" all refer back
        # to the previous turn's table/columns/SQL. Without this, the model
        # has zero anchor and either asks a pointless question or hallucinates
        # an unrelated table.
        effective_query = payload.query
        try:
            all_messages = await session_service.list_messages(session_id)
            prior = all_messages[:-1] if len(all_messages) > 1 else []

            # Look at the last few exchanges (not just clarification chains)
            recent = prior[-8:]  # last ~4 user/assistant pairs
            history_lines = []
            for m in recent:
                if m.role == "user":
                    history_lines.append(f"User said: {(m.content or '')[:500]}")
                elif m.role == "assistant":
                    meta = m.metadata_json or {}
                    if meta.get("needs_clarification"):
                        history_lines.append(
                            f"You asked for clarification: {(meta.get('clarification_question') or m.content or '')[:500]}"
                        )
                    else:
                        sql_used = meta.get("validated_sql") or meta.get("sql")
                        summary = meta.get("result_summary") or meta.get("explanation") or m.content
                        if sql_used:
                            # Unbounded here is what caused the context-length
                            # failure: one big multi-CTE stress-test query,
                            # replayed verbatim across the next several turns,
                            # was enough to blow past the model's context
                            # window on its own. Keep enough to recognize the
                            # query's shape, not the whole thing.
                            sql_snippet = sql_used if len(sql_used) <= 600 else sql_used[:600] + " ...[truncated]"
                            history_lines.append(
                                f"You answered with SQL: {sql_snippet}\nSummary: {(summary or '')[:300]}"
                            )
                        else:
                            history_lines.append(f"You said: {(summary or '')[:300]}")

            if history_lines:
                history_block = "\n".join(history_lines)
                logger.info(
                    f"[SQL] session={session_id} history block size: "
                    f"{len(history_lines)} line(s), {len(history_block)} char(s)"
                )
                effective_query = (
                    "Recent conversation in this session (most recent last):\n"
                    f"{history_block}\n\n"
                    "The user's new message below may refer back to the table, columns, or SQL from "
                    "this history (e.g. 'chart that', 'yes', 'filter it by X'). Resolve any such "
                    "reference using the history above instead of asking what they mean.\n\n"
                    f"User's new message: {payload.query}"
                )
                logger.info(f"Attached {len(recent)} prior message(s) as conversation context")
        except Exception as ctx_err:
            logger.warning(f"Could not build SQL conversation context: {ctx_err}")


        prompt_overlay = None
        try:
            db_prompt_svc = DBPromptService(db)
            db_type_for_prompt = sql_context.get("database_type")
            if db_type_for_prompt:
                db_prompt_row = await db_prompt_svc.get_by_database_type(db_type_for_prompt)
                if db_prompt_row:
                    prompt_overlay = db_prompt_row.prompt_template
                    replacements = {
                        "{database_type}": db_type_for_prompt,
                        "{version}": sql_context.get("version") or "16",
                        "{database_description}": sql_context.get("database_description") or "",
                        "{database_schema}": sql_context.get("database_schema") or "",
                        "{schema}": sql_context.get("database_schema") or "",
                        "{allowed_tables}": ", ".join(sql_context.get("allowed_tables") or []),
                        "{instructions}": sql_context.get("instructions") or "",
                        "{query}": payload.query,
                        "{database_name}": sql_context.get("database_name") or "",
                        "{user_email}": sql_context.get("user_email") or "",
                        "{user_name}": sql_context.get("user_name") or "",
                    }
                    for key, value in replacements.items():
                        prompt_overlay = prompt_overlay.replace(key, str(value))
        except Exception as prompt_error:
            logger.warning(f"Could not load db_prompt from DB: {prompt_error}")

        sql_service = SQLService(db_session=db)
        result = await sql_service.generate_sql(
            effective_query,
            system_prompt=prompt_overlay,
            context={**sql_context, "chart_hint": "chart" if payload.chart else None},
        )
        result["query"] = payload.query

        # The user is non-technical and cannot answer "which columns/fields/
        # details do you want?" — prompt wording alone isn't reliable enough
        # to stop the model asking this, so enforce it here: detect a
        # column-selection-style clarification and auto-retry with a forced
        # instruction, without ever surfacing this kind of question to the user.
        _column_clarification_keywords = (
            "column", "columns", "field", "fields", "detail", "details",
            "information", "attribute", "attributes", "properties",
        )
        auto_resolve_attempts = 0
        while (
            result.get("success")
            and result.get("needs_clarification")
            and auto_resolve_attempts < 2
            and any(
                k in (result.get("clarification_question") or "").lower()
                for k in _column_clarification_keywords
            )
        ):
            auto_resolve_attempts += 1
            forced_query = (
                f"{effective_query}\n\n"
                "System instruction: Do not ask which columns, fields, or details to include. "
                "Automatically include all reasonable, non-sensitive columns from the relevant "
                "table's schema and proceed."
            )
            logger.info(f"Auto-resolving column-selection clarification (attempt {auto_resolve_attempts})")
            result = await sql_service.generate_sql(
                forced_query,
                system_prompt=prompt_overlay,
                context={**sql_context, "chart_hint": "chart" if payload.chart else None},
            )
            result["query"] = payload.query

        if not result.get("success"):
            status_code = 400
            error_message = result.get("error", "Failed to generate SQL")
            await session_service.save_message(
                session_id=session_id,
                role="assistant",
                mode="sql",
                content=error_message,
                metadata_json=jsonable_encoder(result),
            )
            raise InvalidSQLError(error_message)

        sql_query = result.get("validated_sql") or result.get("sql")
        status_code = 200

        # When the model asks for clarification, there is no SQL yet — do not
        # attempt to execute or chart it, just save + return the clarification.
        if result.get("needs_clarification"):
            assistant_summary = (
                result.get("clarification_question")
                or result.get("summary")
                or "Please clarify your request."
            )
            await session_service.save_message(
                session_id=session_id,
                role="assistant",
                mode="sql",
                content=assistant_summary,
                metadata_json=jsonable_encoder(result),
            )
            response_data = {
                **result,
                "session_id": session_id,
                "message": assistant_summary,
                "model": settings.OLLAMA_MODEL_NAME,
            }
            logger.info(f"SQL clarification requested for {identity_label}")
            return response_data

        if payload.execute and database_url:
            try:
                exec_result = await sql_service.execute_sql(
                    sql_query,
                    database_url=database_url,
                    page=payload.page,
                    page_size=payload.page_size,
                )
                result["execution"] = exec_result

                # Natural language summary of results
                if exec_result.get("success") and exec_result.get("data"):
                    try:
                        result["result_summary"] = await sql_service.summarize_results(
                            user_query=payload.query,
                            sql=sql_query,
                            columns=exec_result.get("columns", []),
                            rows=exec_result.get("data", []),
                        )
                    except Exception as summary_err:
                        logger.warning(f"Could not generate results summary: {summary_err}")

                if payload.chart and exec_result.get("success"):
                    chart_cfg = await sql_service.generate_chart_config(
                        user_query=payload.query,
                        columns=exec_result.get("columns", []),
                        rows=exec_result.get("data", []),
                    )
                    if chart_cfg:
                        result["chart"] = chart_cfg
            except (InvalidSQLError, DatabaseError) as exc:
                error_text = str(exc)
                logger.error(f"SQL execution error: {error_text}")
                result["execution"] = {"success": False, "error": error_text}

                # Column/table-not-found usually means the stored schema
                # description doesn't quite match the real database (or the
                # model misread it) — rather than just failing, give the
                # model one chance to correct itself with the actual error
                # in hand, since it names the exact bad identifier.
                schema_mismatch = any(
                    marker in error_text
                    for marker in ("UndefinedColumn", "UndefinedTable", "does not exist")
                )
                if schema_mismatch:
                    try:
                        logger.info("Retrying SQL generation after schema-mismatch error")
                        corrected_query = (
                            f"{effective_query}\n\n"
                            f"Your previous SQL failed with this exact database error: {error_text}\n"
                            "Re-check the schema you were given and rewrite the query using only "
                            "column and table names that genuinely exist there. Do not repeat the "
                            "identifier that caused this error."
                        )
                        retry_result = await sql_service.generate_sql(
                            corrected_query,
                            system_prompt=prompt_overlay,
                            context={**sql_context, "chart_hint": "chart" if payload.chart else None},
                        )
                        retry_sql = retry_result.get("validated_sql") or retry_result.get("sql")
                        if retry_sql and not retry_result.get("needs_clarification"):
                            retry_exec = await sql_service.execute_sql(
                                retry_sql,
                                database_url=database_url,
                                page=payload.page,
                                page_size=payload.page_size,
                            )
                            if retry_exec.get("success"):
                                result = retry_result
                                result["query"] = payload.query
                                sql_query = retry_sql
                                result["execution"] = retry_exec
                                if retry_exec.get("data"):
                                    try:
                                        result["result_summary"] = await sql_service.summarize_results(
                                            user_query=payload.query,
                                            sql=retry_sql,
                                            columns=retry_exec.get("columns", []),
                                            rows=retry_exec.get("data", []),
                                        )
                                    except Exception as summary_err:
                                        logger.warning(f"Could not generate results summary on retry: {summary_err}")
                                if payload.chart:
                                    chart_cfg = await sql_service.generate_chart_config(
                                        user_query=payload.query,
                                        columns=retry_exec.get("columns", []),
                                        rows=retry_exec.get("data", []),
                                    )
                                    if chart_cfg:
                                        result["chart"] = chart_cfg
                                logger.info("Self-correction retry succeeded")
                    except (InvalidSQLError, DatabaseError) as retry_exc:
                        logger.warning(f"Self-correction retry also failed: {retry_exc}")
                    except Exception as retry_exc:
                        logger.warning(f"Self-correction retry errored unexpectedly: {retry_exc}")
        elif payload.execute and not database_url:
            result["execution"] = {
                "success": False,
                "error": "This is a SQL-generation-only client. No database is assigned for execution. Please use execute=False.",
            }

        # Never surface raw SQL column/table names to the user, and never
        # dump a wall of digits for large amounts. This runs LAST, after
        # chart_cfg generation above (charts need the real column names
        # and real numeric values, not friendly labels or "1.23 Cr"
        # strings), and only touches what gets displayed - not the SQL,
        # not the chart config, not the conversation-history summary.
        exec_block = result.get("execution") or {}
        if exec_block.get("success") and exec_block.get("data"):
            try:
                display = await sql_service.prepare_display_result(
                    user_query=payload.query,
                    columns=exec_block.get("columns") or [],
                    rows=exec_block.get("data") or [],
                )
                exec_block["columns"] = display["columns"]
                exec_block["data"] = display["data"]
            except Exception as display_err:
                logger.warning(f"[SQL] display formatting failed, showing raw result instead: {display_err}")

        assistant_summary = (
            result.get("result_summary")
            or result.get("summary")
            or result.get("clarification_question")
            or result.get("explanation")
            or "SQL query generated successfully."
        )

        await session_service.save_message(
            session_id=session_id,
            role="assistant",
            mode="sql",
            content=assistant_summary,
            metadata_json=jsonable_encoder(result),
        )

        if auth.is_internal_user():
            response_data = redact_sql_trace(result, is_admin=auth.is_admin())
            response_data.update({
                "success": True,
                "session_id": session_id,
                "message": assistant_summary,
            })
            if result.get("execution"):
                response_data["execution"] = result["execution"]
        else:
            response_data = {
                **result,
                "session_id": session_id,
                "message": assistant_summary,
            }
            if result.get("execution"):
                response_data["data"] = result["execution"].get("data")
                response_data["columns"] = result["execution"].get("columns")
                response_data["row_count"] = result["execution"].get("row_count")
                response_data["execution"] = result["execution"]

        # Previously absent — see the same note in chat.py's /general
        # response. Same single Ollama model serves chat, SQL, and
        # decision generation (see OllamaService), so this is accurate
        # for all of them.
        response_data["model"] = settings.OLLAMA_MODEL_NAME

        logger.info(f"SQL generated for {identity_label}")
        return response_data

    except InvalidSQLError as exc:
        status_code = 400
        error_message = str(exc)
        raise HTTPException(status_code=status_code, detail=error_message)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(f"SQL generation endpoint error: {exc}")
        status_code = 500
        error_message = "Internal server error"
        raise HTTPException(status_code=status_code, detail=error_message)
    finally:
        try:
            response_time_ms = (time.time() - start_time) * 1000

            rows_affected = 0
            data_size_bytes = 0
            if result.get("execution", {}).get("success"):
                rows_affected = result.get("execution", {}).get("row_count", 0)
                if result.get("execution", {}).get("data"):
                    data_size_bytes = len(json.dumps(jsonable_encoder(result["execution"]["data"])))

            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/sql/generate",
                method=request.method,
                query_type="sql",
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=rows_affected,
                data_size_bytes=data_size_bytes,
                error_message=error_message,
                user_agent=request.headers.get("user-agent"),
                ip_address=request.client.host if request.client else None,
                client_id=str(auth.client.id) if auth.is_api_client() else None,
                user_id=str(auth.user.id) if auth.is_internal_user() else None,
                request_id=getattr(request.state, "request_id", None),
            )
        except Exception as exc:
            logger.error(f"Failed to schedule analytics background task: {exc}")


@router.post("/execute", response_model=dict)
async def execute_sql(
    request: Request,
    payload: SQLExecuteRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Execute a validated SQL query directly.

    **Authentication Required**: Session cookie (internal users) or X-Client-Token header (API users)

    Uses the assigned database from database_master for execution.
    """
    start_time = time.time()
    result = {"success": False}
    error_message = None
    status_code = 500

    # Resolve database URL from auth context
    database_url, _, identity_label, _ = await _resolve_database_context(auth, db)

    try:
        sql_service = SQLService()
        result = await sql_service.execute_sql(
            payload.sql,
            database_url=database_url,
            page=payload.page,
            page_size=payload.page_size,
        )
        status_code = 200 if result.get("success") else 400

        # Log to session if provided
        if payload.session_id:
            try:
                session_service = SessionService(db)
                await session_service.save_message(
                    session_id=payload.session_id,
                    role="assistant",
                    mode="sql",
                    content=payload.sql,
                    metadata_json=result,
                )
            except Exception as e:
                logger.warning(f"Failed to log execution to session: {str(e)}")

        logger.info(f"SQL executed for {identity_label}")

        # Build response based on user type
        if auth.is_internal_user():
            # Internal users: include success and error fields
            return {
                "success": result.get("success", False),
                "data": result.get("data"),
                "columns": result.get("columns"),
                "row_count": result.get("row_count"),
                "total_rows": result.get("total_rows"),
                "page": result.get("page"),
                "page_size": result.get("page_size"),
                "total_pages": result.get("total_pages"),
                "has_next": result.get("has_next"),
                "has_prev": result.get("has_prev"),
                "data_truncated": result.get("data_truncated"),
                "explain_plan": result.get("explain_plan"),
                "error": result.get("error")
            }
        else:
            # API clients: minimal format - only essential fields
            return {
                "data": result.get("data"),
                "columns": result.get("columns"),
                "row_count": result.get("row_count"),
                "total_rows": result.get("total_rows"),
                "page": result.get("page"),
                "page_size": result.get("page_size"),
                "total_pages": result.get("total_pages"),
                "has_next": result.get("has_next"),
                "has_prev": result.get("has_prev"),
                "data_truncated": result.get("data_truncated")
            }

    except InvalidSQLError as e:
        status_code = 400
        error_message = str(e)
        raise HTTPException(status_code=status_code, detail=error_message)
    except DatabaseError as e:
        status_code = 500
        error_message = str(e)
        raise HTTPException(status_code=status_code, detail=error_message)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"SQL execution endpoint error: {str(e)}")
        status_code = 500
        error_message = "Internal server error"
        raise HTTPException(status_code=500, detail=error_message)
    finally:
        # Track analytics
        try:
            response_time_ms = (time.time() - start_time) * 1000

            rows_affected = result.get("row_count", 0)
            data_size_bytes = 0
            if result.get("data"):
                # Convert Decimal objects to JSON-serializable format
                data_size_bytes = len(json.dumps(jsonable_encoder(result["data"])))

            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/sql/execute",
                method=request.method,
                query_type="sql",
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=rows_affected,
                data_size_bytes=data_size_bytes,
                error_message=error_message,
                user_agent=request.headers.get("user-agent"),
                ip_address=request.client.host if request.client else None,
                client_id=str(auth.client.id) if auth.is_api_client() else None,
                user_id=str(auth.user.id) if auth.is_internal_user() else None,
                request_id=getattr(request.state, "request_id", None),
            )
        except Exception as e:
            logger.error(f"Failed to schedule analytics background task: {str(e)}")


@router.get("/history")
async def get_sql_history(
    request: Request,
    background_tasks: BackgroundTasks,
    session_id: Optional[str] = None,
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Return past SQL queries for the authenticated user/client.
    Each entry includes the original natural language query, the generated SQL,
    execution result summary, and timestamp.
    """
    start_time = time.time()
    status_code = 200
    error_message = None

    try:
        user_id = auth.get_user_id() if auth.is_internal_user() else None
        client_id = auth.get_client_id() if auth.is_api_client() else None

        # Build session filter
        session_query = select(ChatSession).where(ChatSession.mode == "sql")
        if user_id:
            session_query = session_query.where(ChatSession.user_id == user_id)
        if client_id:
            session_query = session_query.where(ChatSession.client_id == client_id)
        if session_id:
            try:
                UUID(session_id)
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid session ID format")
            session_query = session_query.where(ChatSession.id == session_id)

        sessions_result = await db.execute(session_query)
        session_ids = [str(s.id) for s in sessions_result.scalars().all()]

        if not session_ids:
            return {"success": True, "count": 0, "data": []}

        # Fetch assistant messages from those sessions (they contain the SQL in metadata)
        msg_query = (
            select(ChatMessage)
            .where(
                ChatMessage.mode == "sql",
                ChatMessage.role == "assistant",
                ChatMessage.session_id.in_(session_ids),
            )
            .order_by(ChatMessage.created_at.desc())
            .limit(limit)
        )
        result = await db.execute(msg_query)
        messages = result.scalars().all()

        history = []
        for msg in messages:
            meta = msg.metadata_json or {}
            sql_text = meta.get("validated_sql") or meta.get("sql")
            exec_info = meta.get("execution", {})
            history.append({
                "message_id": str(msg.id),
                "session_id": str(msg.session_id),
                "sql": sql_text,
                "query": meta.get("query") or meta.get("user_query") or "",
                "explanation": meta.get("explanation") or meta.get("summary"),
                "row_count": exec_info.get("row_count") if exec_info else None,
                "success": exec_info.get("success") if exec_info else None,
                "confidence": meta.get("confidence"),
                "created_at": msg.created_at.isoformat(),
            })

        return {"success": True, "count": len(history), "data": history}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching SQL history: {e}")
        status_code = 500
        error_message = str(e)
        raise HTTPException(status_code=500, detail="Internal server error")
    finally:
        try:
            response_time_ms = (time.time() - start_time) * 1000
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/sql/history",
                method=request.method,
                query_type="sql",
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=0,
                data_size_bytes=0,
                error_message=error_message,
                user_agent=request.headers.get("user-agent"),
                ip_address=request.client.host if request.client else None,
                client_id=str(auth.client.id) if auth.is_api_client() else None,
                user_id=str(auth.user.id) if auth.is_internal_user() else None,
                request_id=getattr(request.state, "request_id", None),
            )
        except Exception as exc:
            logger.error(f"Failed to schedule analytics background task: {exc}")


@router.post("/re-execute", response_model=dict)
@limiter.limit("30/minute")
async def re_execute_sql(
    request: Request,
    payload: SQLReExecuteRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Re-execute a previously generated SQL query by message ID.
    Skips LLM generation entirely — directly re-runs the validated SQL
    from history against the user's current assigned database.
    """
    start_time = time.time()
    result = {"success": False}
    error_message = None
    status_code = 500

    # Resolve database URL
    database_url, _, identity_label, _ = await _resolve_database_context(auth, db)

    try:
        try:
            UUID(payload.message_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid message ID format")

        # Load the original message
        msg_query = select(ChatMessage).where(ChatMessage.id == payload.message_id)
        msg_res = await db.execute(msg_query)
        msg = msg_res.scalar_one_or_none()
        if not msg:
            raise HTTPException(status_code=404, detail="Message not found")

        # Verify session ownership
        session_service = SessionService(db)
        session = await session_service.get_session(str(msg.session_id))
        if session:
            if auth.is_internal_user() and session.user_id and str(session.user_id) != auth.get_user_id():
                if not auth.is_admin():
                    raise HTTPException(status_code=403, detail="Access denied")
            elif auth.is_api_client() and str(session.client_id) != auth.get_client_id():
                raise HTTPException(status_code=403, detail="Access denied")

        meta = msg.metadata_json or {}
        sql_text = meta.get("validated_sql") or meta.get("sql")
        if not sql_text:
            raise HTTPException(status_code=400, detail="No SQL query found in this message history")

        # Execute
        sql_service = SQLService()
        result = await sql_service.execute_sql(
            sql_text,
            database_url=database_url,
            page=payload.page,
            page_size=payload.page_size,
        )
        status_code = 200 if result.get("success") else 400

        # Log to session if provided
        session_to_log = payload.session_id or str(msg.session_id)
        if session_to_log:
            try:
                await session_service.save_message(
                    session_id=session_to_log,
                    role="assistant",
                    mode="sql",
                    content=f"Re-executed SQL: {sql_text}",
                    metadata_json=result,
                )
            except Exception as e:
                logger.warning(f"Failed to log execution to session: {str(e)}")

        logger.info(f"SQL re-executed for {identity_label}")

        # Build response based on user type
        if auth.is_internal_user():
            return {
                "success": result.get("success", False),
                "sql": sql_text,
                "data": result.get("data"),
                "columns": result.get("columns"),
                "row_count": result.get("row_count"),
                "total_rows": result.get("total_rows"),
                "page": result.get("page"),
                "page_size": result.get("page_size"),
                "total_pages": result.get("total_pages"),
                "has_next": result.get("has_next"),
                "has_prev": result.get("has_prev"),
                "data_truncated": result.get("data_truncated"),
                "explain_plan": result.get("explain_plan"),
                "original_message_id": payload.message_id,
                "error": result.get("error")
            }
        else:
            return {
                "success": result.get("success", False),
                "sql": sql_text,
                "data": result.get("data"),
                "columns": result.get("columns"),
                "row_count": result.get("row_count"),
                "total_rows": result.get("total_rows"),
                "page": result.get("page"),
                "page_size": result.get("page_size"),
                "total_pages": result.get("total_pages"),
                "has_next": result.get("has_next"),
                "has_prev": result.get("has_prev"),
                "data_truncated": result.get("data_truncated"),
                "original_message_id": payload.message_id
            }

    except InvalidSQLError as e:
        status_code = 400
        error_message = str(e)
        raise HTTPException(status_code=status_code, detail=error_message)
    except DatabaseError as e:
        status_code = 500
        error_message = str(e)
        raise HTTPException(status_code=status_code, detail=error_message)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"SQL re-execution endpoint error: {str(e)}")
        status_code = 500
        error_message = "Internal server error"
        raise HTTPException(status_code=500, detail=error_message)
    finally:
        try:
            response_time_ms = (time.time() - start_time) * 1000
            rows_affected = result.get("row_count", 0)
            data_size_bytes = 0
            if result.get("data"):
                data_size_bytes = len(json.dumps(jsonable_encoder(result["data"])))

            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/sql/re-execute",
                method=request.method,
                query_type="sql",
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=rows_affected,
                data_size_bytes=data_size_bytes,
                error_message=error_message,
                user_agent=request.headers.get("user-agent"),
                ip_address=request.client.host if request.client else None,
                client_id=str(auth.client.id) if auth.is_api_client() else None,
                user_id=str(auth.user.id) if auth.is_internal_user() else None,
                request_id=getattr(request.state, "request_id", None),
            )
        except Exception as e:
            logger.error(f"Failed to schedule analytics background task: {str(e)}")


@router.post("/export/csv")
@limiter.limit("10/minute")
async def export_sql_csv(
    request: Request,
    payload: SQLExportRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Execute SQL and return results as a downloadable CSV file.
    Respects MAX_SQL_ROWS limit but uses the full row count, not the UI-truncated 100.
    """
    start_time = time.time()
    status_code = 200
    error_message = None
    rows_affected = 0
    data_size_bytes = 0

    database_url, _, identity_label, _ = await _resolve_database_context(auth, db)

    try:
        sql_service = SQLService()
        exec_result = await sql_service.execute_sql(
            payload.sql,
            database_url=database_url,
            page=1,
            page_size=settings.MAX_SQL_ROWS,
        )

        if not exec_result.get("success"):
            raise HTTPException(status_code=400, detail=exec_result.get("error") or "Query execution failed")

        columns = exec_result.get("columns", [])
        data = exec_result.get("data", [])
        rows_affected = len(data)

        # Generate CSV in memory
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(data)

        # Convert to bytes stream
        csv_data = output.getvalue()
        data_size_bytes = len(csv_data.encode('utf-8'))

        filename = payload.filename or "query_results"
        filename = "".join(c for c in filename if c.isalnum() or c in "_-")[:50] or "results"

        return StreamingResponse(
            io.BytesIO(csv_data.encode('utf-8')),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'},
        )
    except InvalidSQLError as e:
        status_code = 400
        error_message = str(e)
        raise HTTPException(status_code=400, detail=error_message)
    except DatabaseError as e:
        status_code = 500
        error_message = str(e)
        raise HTTPException(status_code=500, detail=error_message)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"CSV export error: {e}")
        status_code = 500
        error_message = str(e)
        raise HTTPException(status_code=500, detail="Internal server error")
    finally:
        try:
            response_time_ms = (time.time() - start_time) * 1000
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/sql/export/csv",
                method=request.method,
                query_type="sql",
                status_code=status_code,
                rows_affected=rows_affected,
                data_size_bytes=data_size_bytes,
                error_message=error_message,
                user_agent=request.headers.get("user-agent"),
                ip_address=request.client.host if request.client else None,
                client_id=str(auth.client.id) if auth.is_api_client() else None,
                user_id=str(auth.user.id) if auth.is_internal_user() else None,
                request_id=getattr(request.state, "request_id", None),
            )
        except Exception as exc:
            logger.error(f"Failed to schedule analytics background task: {exc}")


@router.post("/validate")
async def validate_sql(
    request: Request,
    payload: SQLValidateRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Validate a SQL query without executing it.
    Returns: is_valid, errors, warnings, tables_used, complexity score.
    Useful for pre-flight checks before execution.
    """
    start_time = time.time()
    status_code = 200
    error_message = None

    try:
        from app.utils.sql_validator import SQLValidator
        from app.services.database_service import DatabaseService

        # Get the allowed tables for this user/client to validate against
        allowed_tables = []
        try:
            db_service = DatabaseService(db)
            if auth.is_internal_user() and auth.user.database_master_id:
                config = await db_service.get_internal_config_by_master_id(
                    str(auth.user.database_master_id)
                )
                if config and config.allowed_tables:
                    import json
                    raw = config.allowed_tables
                    allowed_tables = json.loads(raw) if isinstance(raw, str) else raw
            elif auth.is_api_client():
                raw = auth.client.allowed_tables
                if raw:
                    import json
                    allowed_tables = json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            pass  # If we can't get allowed tables, validate without them

        validator = SQLValidator()
        report = validator.analyze(
            payload.sql,
            allowed_tables=allowed_tables or None,
            max_rows=settings.MAX_SQL_ROWS,
        )

        return {
            "success": True,
            "is_valid": report.is_valid,
            "errors": report.errors,
            "warnings": report.warnings,
            "tables_used": report.tables_used,
            "join_count": report.join_count,
            "subquery_depth": report.subquery_depth,
            "complexity_score": report.estimated_complexity,
            "limit_present": report.limit_present,
        }
    except Exception as e:
        logger.error(f"SQL validation endpoint error: {e}")
        status_code = 500
        error_message = str(e)
        raise HTTPException(status_code=500, detail="Internal server error")
    finally:
        try:
            response_time_ms = (time.time() - start_time) * 1000
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/sql/validate",
                method=request.method,
                query_type="sql",
                status_code=status_code,
                rows_affected=0,
                data_size_bytes=0,
                response_time_ms=response_time_ms,
                error_message=error_message,
                user_agent=request.headers.get("user-agent"),
                ip_address=request.client.host if request.client else None,
                client_id=str(auth.client.id) if auth.is_api_client() else None,
                user_id=str(auth.user.id) if auth.is_internal_user() else None,
                request_id=getattr(request.state, "request_id", None),
            )
        except Exception as exc:
            logger.error(f"Failed to schedule analytics background task: {exc}")


@router.post("/explain")
async def explain_sql(
    request: Request,
    payload: SQLValidateRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Run EXPLAIN ANALYZE on a SQL query and return the execution plan.
    Only available for internal users (admins and regular users with DB access).
    Useful for understanding slow queries.
    """
    start_time = time.time()
    status_code = 200
    error_message = None

    if not auth.is_internal_user():
        raise HTTPException(status_code=403, detail="EXPLAIN is only available to internal users")

    database_url, _, _, _ = await _resolve_database_context(auth, db)
    if not database_url:
        raise HTTPException(status_code=400, detail="No database assigned")

    try:
        from app.utils.sql_validator import SQLValidator
        validator = SQLValidator()
        report = validator.analyze(payload.sql)
        if not report.is_valid:
            raise HTTPException(status_code=400, detail=report.errors[0])

        sql_service = SQLService(db_session=db)
        engine = sql_service._get_engine(database_url)
        db_url_str = str(engine.url).lower()

        try:
            async with engine.connect() as conn:
                if "sqlite" in db_url_str:
                    explain_query = f"EXPLAIN QUERY PLAN {payload.sql}"
                    explain_result = await conn.execute(text(explain_query))
                    plan = [dict(row._mapping) for row in explain_result.fetchall()]
                elif "mysql" in db_url_str:
                    explain_query = f"EXPLAIN FORMAT=JSON {payload.sql}"
                    explain_result = await conn.execute(text(explain_query))
                    explain_row = explain_result.fetchone()
                    plan = explain_row[0] if explain_row else None
                    if isinstance(plan, str):
                        plan = json.loads(plan)
                else:
                    # Postgres
                    try:
                        explain_result = await conn.execute(
                            text(f"EXPLAIN (ANALYZE, FORMAT JSON, BUFFERS) {payload.sql}")
                        )
                        row = explain_result.fetchone()
                        plan = row[0] if row else None
                    except Exception as pg_explain_err:
                        logger.debug(f"Detailed PG EXPLAIN failed: {pg_explain_err}. Trying simple EXPLAIN (FORMAT JSON)")
                        explain_result = await conn.execute(
                            text(f"EXPLAIN (FORMAT JSON) {payload.sql}")
                        )
                        row = explain_result.fetchone()
                        plan = row[0] if row else None

                    if isinstance(plan, str):
                        plan = json.loads(plan)

            return {
                "success": True,
                "sql": payload.sql,
                "plan": plan,
            }
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"EXPLAIN failed: {str(e)}")

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"SQL explain endpoint error: {e}")
        status_code = 500
        error_message = str(e)
        raise HTTPException(status_code=500, detail=f"Failed to explain query: {str(e)}")
    finally:
        try:
            response_time_ms = (time.time() - start_time) * 1000
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/sql/explain",
                method=request.method,
                query_type="sql",
                status_code=status_code,
                rows_affected=0,
                data_size_bytes=0,
                response_time_ms=response_time_ms,
                error_message=error_message,
                user_agent=request.headers.get("user-agent"),
                ip_address=request.client.host if request.client else None,
                client_id=str(auth.client.id) if auth.is_api_client() else None,
                user_id=str(auth.user.id) if auth.is_internal_user() else None,
                request_id=getattr(request.state, "request_id", None),
            )
        except Exception as exc:
            logger.error(f"Failed to schedule analytics background task: {exc}")


@router.get("/schema")
async def get_user_schema(
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Return the database schema and allowed tables for the authenticated user/client.
    Used by the frontend to show the user what they can query.
    """
    start_time = time.time()
    status_code = 200
    error_message = None
    db_service = DatabaseService(db)

    try:
        if auth.is_internal_user():
            user = auth.user
            if not user.database_master_id:
                return {"success": True, "schema": None, "allowed_tables": [], "database_type": None}
            config = await db_service.get_internal_config_by_master_id(str(user.database_master_id))
            if not config:
                return {"success": True, "schema": None, "allowed_tables": [], "database_type": None}
            import json
            allowed = json.loads(config.allowed_tables) if isinstance(config.allowed_tables, str) else (config.allowed_tables or [])
            return {
                "success": True,
                "database_type": config.database_type,
                "database_name": config.database_name,
                "allowed_tables": allowed,
                "schema_summary": config.database_schema[:2000] if config.database_schema else None,
            }

        elif auth.is_api_client():
            client = auth.client
            import json
            allowed = json.loads(client.allowed_tables) if isinstance(client.allowed_tables, str) else (client.allowed_tables or [])
            return {
                "success": True,
                "database_type": client.database_type,
                "allowed_tables": allowed,
                "schema_summary": client.database_schema[:2000] if client.database_schema else None,
            }
    except Exception as e:
        logger.error(f"SQL schema endpoint error: {e}")
        status_code = 500
        error_message = str(e)
        raise HTTPException(status_code=500, detail="Internal server error")
    finally:
        try:
            response_time_ms = (time.time() - start_time) * 1000
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/sql/schema",
                method=request.method,
                query_type="sql",
                status_code=status_code,
                rows_affected=0,
                data_size_bytes=0,
                response_time_ms=response_time_ms,
                error_message=error_message,
                user_agent=request.headers.get("user-agent"),
                ip_address=request.client.host if request.client else None,
                client_id=str(auth.client.id) if auth.is_api_client() else None,
                user_id=str(auth.user.id) if auth.is_internal_user() else None,
                request_id=getattr(request.state, "request_id", None),
            )
        except Exception as exc:
            logger.error(f"Failed to schedule analytics background task: {exc}")
