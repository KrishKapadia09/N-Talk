"""Platform-level APIs for Decision Intelligence features."""
import json
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Request, BackgroundTasks
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.core.config import settings
from app.models.client import ClientMaster
from app.models.internal_user import InternalUser
from app.services.access_policy_service import AccessPolicyService
from app.services.analytics_service import AnalyticsService, track_api_usage_background
from app.services.database_service import DatabaseService
from app.services.decision_service import DecisionService
from app.services.document_service import EmbeddingService
from app.services.rag_service import RAGService
from app.services.session_service import SessionService
from app.services.sql_service import SQLService
from app.utils.client_auth import AuthContext, get_hybrid_auth
from app.utils.prompts import generate_dynamic_sql_prompt

logger = logging.getLogger(__name__)
router = APIRouter()


class DecisionRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=5000)
    use_sql: bool = Field(default=True)
    use_rag: bool = Field(default=True)


class DecisionPayload(BaseModel):
    insight: str
    problem: str
    recommendation: str
    risk: str
    impact: str
    confidence: float


class DecisionResponse(BaseModel):
    success: bool
    decision: DecisionPayload
    metadata: Dict[str, Any]


async def _resolve_sql_context(auth: AuthContext, db: AsyncSession, query: Optional[str] = None) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Resolve DB URL and SQL prompt based on existing auth model."""
    db_service = DatabaseService(db)

    # Gather baseline configuration
    config = None
    db_master = None
    schema_val = ""
    allowed_tables_val = ""
    db_desc = ""
    db_ver = "16.0"
    instructions_val = ""
    db_type_for_prompt = "PostgreSQL"
    database_url = None

    if auth.is_internal_user():
        user: InternalUser = auth.user
        if not user.database_master_id:
            return None, None, "No database assigned to internal user"

        db_master = await db_service.get_database_by_id(str(user.database_master_id))
        if not db_master or not db_master.is_active:
            return None, None, "Assigned database is unavailable"

        config = await db_service.get_internal_config_by_master_id(str(db_master.id))
        if not config:
            return None, None, "Internal database config not found"

        schema_val = config.database_schema or ""
        allowed_tables_val = config.allowed_tables or ""
        db_desc = config.description or ""
        db_ver = user.version or config.version or "16.0"
        db_type_for_prompt = config.database_type or "PostgreSQL"
        database_url = db_master.database_url
    else:
        client: ClientMaster = auth.client
        if not client.database_access:
            return None, None, "Database access disabled for this API client"
        if not client.database_master_id:
            return None, None, "No database assigned to this API client"

        db_master = await db_service.get_database_by_id(str(client.database_master_id))
        if not db_master or not db_master.is_active:
            return None, None, "Assigned database is unavailable"

        schema_val = client.database_schema or ""
        allowed_tables_val = client.allowed_tables or ""
        db_desc = client.database_description or ""
        db_ver = client.version or "16.0"
        instructions_val = client.instructions or ""
        db_type_for_prompt = client.database_type or "PostgreSQL"
        database_url = db_master.database_url

    # Check for custom prompt overrides from the db_prompts table
    effective_sql_prompt = None
    try:
        from app.services.db_prompt_service import DBPromptService
        db_prompt_svc = DBPromptService(db)
        db_prompt_row = await db_prompt_svc.get_by_database_type(db_type_for_prompt)
        if db_prompt_row:
            raw_template = db_prompt_row.prompt_template
            formatted_prompt = raw_template
            replacements = {
                "{database_type}": db_type_for_prompt,
                "{version}": db_ver,
                "{database_description}": db_desc,
                "{database_schema}": schema_val,
                "{schema}": schema_val,
                "{allowed_tables}": allowed_tables_val,
                "{instructions}": instructions_val,
                "{query}": query or "",
                "{database_name}": getattr(config, 'database_name', '') if config else '',
                "{user_email}": getattr(user, 'email', '') if auth.is_internal_user() else '',
                "{user_name}": getattr(user, 'name', '') if auth.is_internal_user() else '',
            }
            for k, v in replacements.items():
                formatted_prompt = formatted_prompt.replace(k, str(v))
            effective_sql_prompt = formatted_prompt
    except Exception as _dp_err:
        logger.warning(f"Could not load db_prompt from DB in platform context: {_dp_err}")

    # Fallback to default dynamic SQL prompt if no override is active
    if not effective_sql_prompt:
        effective_sql_prompt = generate_dynamic_sql_prompt(
            database_type=db_type_for_prompt,
            version=db_ver,
            database_schema=schema_val,
            allowed_tables=allowed_tables_val,
            database_description=db_desc,
            instructions=instructions_val,
        )

    return database_url, effective_sql_prompt, None


async def _collect_sql_evidence(query: str, auth: AuthContext, db: AsyncSession) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    db_url, sql_prompt, err = await _resolve_sql_context(auth, db, query=query)
    if err:
        return None, err

    sql_service = SQLService(db_session=db)
    generated = await sql_service.generate_sql(query, system_prompt=sql_prompt)
    sql_text = generated.get("sql")
    if not sql_text:
        return None, "SQL generation did not return a query"

    executed = await sql_service.execute_sql(sql_text, database_url=db_url)
    return {
        "sql": sql_text,
        "columns": executed.get("columns", []),
        "row_count": executed.get("row_count", 0),
        "data": executed.get("data", []),
    }, None


async def _collect_rag_evidence(query: str, auth: AuthContext, db: AsyncSession) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    session_service = SessionService(db)
    access_policy = AccessPolicyService(db)

    user_id = auth.get_user_id() if auth.is_internal_user() else None
    client_id = auth.get_client_id() if auth.is_api_client() else None

    sessions = await session_service.list_sessions(mode="document", user_id=user_id, client_id=client_id)
    if not sessions:
        return [], "No document session found for this principal"

    target_session = None
    for s in sessions:
        if auth.is_internal_user():
            allowed = await access_policy.can_read_dataset(str(auth.user.id), str(s.dataset_id) if s.dataset_id else None)
            if not allowed:
                continue
        target_session = s
        break

    if target_session is None:
        return [], "No readable dataset-backed document session found"

    embedding_service = EmbeddingService()
    query_embedding = await embedding_service.generate_embedding(query)

    rag_service = RAGService(db_session=db)
    chunks = await rag_service.retrieve_similar_chunks(
        query_embedding=query_embedding,
        session_id=str(target_session.id),
        top_k=8,
    )

    return chunks, None


@router.post("/decision", response_model=DecisionResponse)
async def decision_api(
    http_request: Request,
    request: DecisionRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """Decision Intelligence endpoint that fuses SQL and RAG evidence into strict JSON output."""
    start_time = time.time()
    status_code = 200
    error_message: Optional[str] = None

    sql_evidence: Optional[Dict[str, Any]] = None
    rag_evidence: List[Dict[str, Any]] = []
    warnings: List[str] = []

    try:
        query = request.query.strip()
        if not query:
            raise HTTPException(status_code=422, detail="query cannot be empty")

        if request.use_sql:
            try:
                sql_evidence, sql_warning = await _collect_sql_evidence(query, auth, db)
                if sql_warning:
                    warnings.append(sql_warning)
            except Exception as exc:
                logger.warning("Decision SQL evidence failed: %s", exc)
                warnings.append("SQL evidence unavailable for this request")

        if request.use_rag:
            try:
                rag_evidence, rag_warning = await _collect_rag_evidence(query, auth, db)
                if rag_warning:
                    warnings.append(rag_warning)
            except Exception as exc:
                logger.warning("Decision RAG evidence failed: %s", exc)
                warnings.append("RAG evidence unavailable for this request")

        decision_service = DecisionService()
        decision = await decision_service.generate_decision(
            query=query,
            sql_results=sql_evidence,
            rag_context=rag_evidence,
        )

        metadata = {
            "use_sql": request.use_sql,
            "use_rag": request.use_rag,
            "sql_row_count": (sql_evidence or {}).get("row_count", 0),
            "rag_chunks": len(rag_evidence),
            "warnings": warnings,
            "model": settings.OLLAMA_MODEL_NAME,
        }

        return DecisionResponse(
            success=True,
            decision=DecisionPayload(**decision),
            metadata=metadata,
        )

    except HTTPException as exc:
        status_code = exc.status_code
        error_message = str(exc.detail)
        raise
    except Exception as exc:
        status_code = 500
        error_message = str(exc)
        logger.error("Decision API failed: %s", exc)
        raise HTTPException(status_code=500, detail="Decision processing failed")
    finally:
        try:
            response_time_ms = (time.time() - start_time) * 1000
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/decision",
                method=http_request.method,
                query_type="decision",
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=(sql_evidence or {}).get("row_count", 0),
                data_size_bytes=0,
                error_message=error_message,
                user_agent=http_request.headers.get("user-agent"),
                ip_address=http_request.client.host if http_request.client else None,
                client_id=str(auth.client.id) if auth.is_api_client() else None,
                user_id=str(auth.user.id) if auth.is_internal_user() else None,
                request_id=getattr(http_request.state, "request_id", None),
            )
        except Exception as exc:
            logger.error("Failed to schedule decision analytics: %s", exc)


@router.post("/decision/stream")
async def decision_api_stream(
    http_request: Request,
    request: DecisionRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Stage-based SSE version of /decision.

    NOTE on why this isn't token-level streaming like /chat/general/stream:
    generate_decision() asks the model for one strict JSON blob and, on a
    parse failure, retries the WHOLE generation (see DecisionService's
    @retry decorator) rather than continuing a partial response. Streaming
    that token-by-token would mean rendering half a JSON key on screen and
    then possibly discarding it entirely on a retry — worse than the
    current silent wait, not better.

    What's actually safe to stream is *stage progress*: evidence
    gathering and generation are genuinely sequential steps that each take
    real time, so telling the frontend which one is in flight is accurate
    and turns "one silent wait" into real progress, without pretending to
    stream something that can't safely be streamed partially.
    """
    start_time = time.time()
    status_code = 200
    error_message: Optional[str] = None
    sql_evidence: Optional[Dict[str, Any]] = None
    rag_evidence: List[Dict[str, Any]] = []
    warnings: List[str] = []

    query = request.query.strip()
    if not query:
        raise HTTPException(status_code=422, detail="query cannot be empty")

    async def event_stream():
        nonlocal sql_evidence, rag_evidence, warnings, status_code, error_message

        try:
            if request.use_sql:
                yield f"event: stage\ndata: {json.dumps({'stage': 'sql'})}\n\n"
                try:
                    sql_evidence, sql_warning = await _collect_sql_evidence(query, auth, db)
                    if sql_warning:
                        warnings.append(sql_warning)
                except Exception as exc:
                    logger.warning("Decision SQL evidence failed: %s", exc)
                    warnings.append("SQL evidence unavailable for this request")

            if request.use_rag:
                yield f"event: stage\ndata: {json.dumps({'stage': 'rag'})}\n\n"
                try:
                    rag_evidence, rag_warning = await _collect_rag_evidence(query, auth, db)
                    if rag_warning:
                        warnings.append(rag_warning)
                except Exception as exc:
                    logger.warning("Decision RAG evidence failed: %s", exc)
                    warnings.append("RAG evidence unavailable for this request")

            yield f"event: stage\ndata: {json.dumps({'stage': 'generating'})}\n\n"

            decision_service = DecisionService()
            decision = await decision_service.generate_decision(
                query=query,
                sql_results=sql_evidence,
                rag_context=rag_evidence,
            )

            metadata = {
                "use_sql": request.use_sql,
                "use_rag": request.use_rag,
                "sql_row_count": (sql_evidence or {}).get("row_count", 0),
                "rag_chunks": len(rag_evidence),
                "warnings": warnings,
                "model": settings.OLLAMA_MODEL_NAME,
            }

            yield f"event: done\ndata: {json.dumps({'success': True, 'decision': decision, 'metadata': metadata})}\n\n"

        except Exception as exc:
            status_code = 500
            error_message = str(exc)
            logger.error("Decision stream failed: %s", exc)
            yield f"event: error\ndata: {json.dumps({'error': 'Decision processing failed'})}\n\n"
        finally:
            try:
                response_time_ms = (time.time() - start_time) * 1000
                background_tasks.add_task(
                    track_api_usage_background,
                    endpoint="/api/decision/stream",
                    method=http_request.method,
                    query_type="decision",
                    status_code=status_code,
                    response_time_ms=response_time_ms,
                    rows_affected=(sql_evidence or {}).get("row_count", 0),
                    data_size_bytes=0,
                    error_message=error_message,
                    user_agent=http_request.headers.get("user-agent"),
                    ip_address=http_request.client.host if http_request.client else None,
                    client_id=str(auth.client.id) if auth.is_api_client() else None,
                    user_id=str(auth.user.id) if auth.is_internal_user() else None,
                    request_id=getattr(http_request.state, "request_id", None),
                )
            except Exception as exc:
                logger.error("Failed to schedule decision stream analytics: %s", exc)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )

