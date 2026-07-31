"""Chat mode API endpoints."""
import asyncio
import json
import logging
import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Cookie, BackgroundTasks
from fastapi.responses import StreamingResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db
from app.models.client import ClientMaster
from app.services.analytics_service import AnalyticsService, track_api_usage_background
from app.services.ollama_service import OllamaService
from app.services.session_service import SessionService
from app.services.sql_service import SQLService
from app.services.system_prompt_service import SystemPromptService
from app.utils.client_auth import get_hybrid_auth, get_optional_auth, AuthContext
from app.utils.sql_mode_contract import redact_sql_trace
from app.utils.prompts import QA_SYSTEM_PROMPT, CONVERSATION_TITLE_PROMPT
from app.utils.prompts import CHART_EXTRACTION_PROMPT
from app.utils.errors import (
    ResourceNotFoundError,
    ValidationError,
    LLMError,
    ServiceUnavailableError
)

logger = logging.getLogger(__name__)
router = APIRouter()


def _user_requested_code(user_message: Optional[str]) -> bool:
    if not user_message:
        return False
    pattern = re.compile(r"\b(code|script|python|javascript|js|bash|shell|sh|curl|example.*code|show me the code|provide the code|give me the code|provide a script|write a script|give me python code|implementation)\b", re.I)
    return bool(pattern.search(user_message))


def _strip_code_blocks(text: Optional[str]) -> str:
    if not text:
        return ""
    try:
        # Remove fenced code blocks
        cleaned = re.sub(r"(?s)```.*?```", "", text)
        # Remove inline code
        cleaned = re.sub(r"`{1,2}[^`]+`{1,2}", "", cleaned)
        # Remove common code-like single lines (imports, defs, plt., pd., sns., etc.)
        cleaned = re.sub(r"(?m)^\s*(import\s+\w+|from\s+\w+\s+import\s+|def\s+\w+\(|class\s+\w+\(|plt\.|pd\.|sns\.|ax\.|fig\.|#).*?$", "", cleaned)
        # Collapse multiple blank lines
        cleaned = re.sub(r"\n{2,}", "\n\n", cleaned).strip()
        if not cleaned:
            cleaned = "(Response contained code which was removed; ask explicitly for code if you want it.)"
        return cleaned
    except Exception:
        return text or ""


_UNIT_MULTIPLIERS = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000, "t": 1_000_000_000_000}


def _clean_numeric_cell(value: str) -> str:
    """
    Normalize a numeric-looking cell into a plain number string the chart can
    actually plot. Handles:
      '26,850'   -> '26850'
      '$1,200.50'-> '1200.50'
      '26.85T'   -> '26850000000000'
      '600M'     -> '600000000'
      '3.2B'     -> '3200000000'
      '12%'      -> '12'
    A table spanning many orders of magnitude (e.g. a full country GDP list,
    trillions down to millions) very often mixes abbreviated units per row.
    Without unit conversion, only the plain-digit rows parse as numbers and
    every abbreviated one silently becomes 0 on the chart — which is exactly
    why huge economies were showing as flat bars while tiny ones looked huge.
    Leaves genuinely non-numeric text (country/category names) untouched.
    """
    stripped = value.strip()
    match = re.match(r'^\$?-?([\d,]+\.?\d*)\s*([kmbtKMBT])?%?$', stripped)
    if not match or not any(ch.isdigit() for ch in stripped):
        return value
    number_part, unit = match.group(1), match.group(2)
    try:
        number = float(number_part.replace(',', ''))
    except ValueError:
        return value
    if unit:
        number *= _UNIT_MULTIPLIERS[unit.lower()]
    # Keep integers as integers, otherwise trim trailing .0
    return str(int(number)) if number == int(number) else str(number)


def _extract_table_from_text(text: Optional[str]) -> Optional[tuple]:
    """
    Find a pipe-delimited table in freeform text and return (columns, rows).
    Returns None if no usable table found.
    """
    if not text:
        return None
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    block = []
    for ln in lines:
        if '|' in ln and len(ln.split('|')) >= 2:
            block.append(ln)
        else:
            if block:
                break
    if not block or len(block) < 2:
        return None

    header = [h.strip() for h in block[0].split('|') if h.strip()]
    if not header:
        return None

    data_lines = block[1:]
    # skip markdown separator row like |---|---|
    data_lines = [ln for ln in data_lines if not re.match(r'^[\s|:\-]+$', ln)]

    rows = []
    # Cap at 100 rather than 20 — a 20-row cap was silently truncating larger
    # tables (e.g. a 30-country GDP breakdown), dropping data a chart needs.
    for ln in data_lines[:100]:
        cells = [_clean_numeric_cell(c.strip()) for c in ln.split('|') if c.strip() != '']
        if len(cells) < len(header):
            cells += [""] * (len(header) - len(cells))
        row = {header[i]: cells[i] for i in range(min(len(header), len(cells)))}
        rows.append(row)

    if not rows:
        return None
    return header, rows


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=10000, description="Chat message")
    session_id: Optional[str] = Field(None, description="Optional session ID. Auto-generated if not provided")


class SessionCreateRequest(BaseModel):
    mode: str = Field(..., description="Session mode (chat, sql, document)")
    title: Optional[str] = Field(None, max_length=255, description="Session title")


class SessionUpdateRequest(BaseModel):
    title: str = Field(..., max_length=255, description="Updated session title")
    force: bool = Field(
        False,
        description=(
            "If the session's title was already auto-locked (see "
            "_maybe_generate_session_title), this must be true to override it. "
            "Prevents accidental overwrites of a good auto-generated title."
        ),
    )


class SessionResponse(BaseModel):
    id: str
    mode: str
    title: str
    created_at: datetime
    updated_at: datetime
    pinned: bool = False
    parent_session_id: Optional[str] = None
    branched_from_message_id: Optional[str] = None
    branch_id: Optional[str] = None


class ChatMessageResponse(BaseModel):
    id: str
    session_id: str
    role: str
    mode: str
    content: str
    metadata_json: Optional[Dict[str, Any]] = None
    feedback: Optional[str] = None
    created_at: datetime


class BranchSessionRequest(BaseModel):
    message_id: str = Field(..., description="Message ID to branch from")
    title: Optional[str] = Field(None, max_length=255, description="Optional branch title")


class QueryOnlyRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=5000, description="User query without provided dataset")
    session_id: Optional[str] = Field(None, description="Optional session ID. Auto-generated if not provided")


class QueryOnlyResponse(BaseModel):
    success: bool
    session_id: Optional[str] = None
    narrative: Optional[str] = None
    sample_data: Optional[List[Dict[str, Any]]] = None
    display_schema: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


class SessionPinRequest(BaseModel):
    pinned: bool = Field(..., description="True to pin, false to unpin")


class MessageFeedbackRequest(BaseModel):
    feedback: Optional[str] = Field(None, description="'up', 'down', or null to clear")


async def _load_chat_system_prompt(db: AsyncSession) -> str:
    chat_system_prompt = QA_SYSTEM_PROMPT
    try:
        sp_svc = SystemPromptService(db)
        sp_row = await sp_svc.get_by_type('CHAT')
        if sp_row:
            chat_system_prompt = sp_row.prompt_template
            logger.debug("Using CHAT prompt from system_prompts table")
    except Exception as sp_err:
        logger.warning(f"Could not load CHAT system_prompt from DB: {sp_err}")
    return chat_system_prompt


MAX_TITLE_TURNS = 3  # try to name the chat from at most the first 3 user messages


async def _maybe_generate_session_title(
    session_service: SessionService,
    session_id: str,
) -> Optional[str]:
    """Derive the session title from the first few user messages.

    Runs after every assistant turn until either (a) the LLM produces a
    real title, in which case the title is locked immediately, or (b)
    MAX_TITLE_TURNS user messages have passed, in which case whatever
    title we have (LLM-generated or fallback) is locked so it stops
    being overwritten by later messages.
    """
    session = await session_service.get_session(session_id)
    if not session or session.title_locked:
        return None

    user_count = await session_service.count_user_messages(session_id)
    all_msgs = await session_service.list_messages(session_id, limit=MAX_TITLE_TURNS * 2)
    user_msgs = [m.content for m in all_msgs if m.role == "user"][:MAX_TITLE_TURNS]
    combined = "\n".join(u.strip() for u in user_msgs if u and u.strip())

    if not combined:
        return None

    is_last_chance = user_count >= MAX_TITLE_TURNS

    try:
        llm = OllamaService()
        title = await llm.generate(
            prompt=CONVERSATION_TITLE_PROMPT.format(context=combined[:1500], response=""),
            system_prompt="You generate concise conversation titles.",
            temperature=0.2,
            max_tokens=128,
            think=False,  # reasoning models can burn the whole 32-64 token
                          # budget on hidden thinking and return an empty
                          # final response for a task this simple
        )
        clean_title = (title or "").strip().strip('"').strip("'")
        clean_title = clean_title.replace("\n", " ").strip()
        if len(clean_title) > 255:
            clean_title = clean_title[:255].rstrip()
        if clean_title:
            # Real LLM title landed -> lock it now, don't wait for turn 3.
            await session_service.update_session_title(session_id, clean_title, lock=True)
            return clean_title
    except Exception as exc:
        logger.warning(f"Failed to generate conversation title for session {session_id}: {exc}")

    fallback = combined[:80].rstrip()
    if len(combined) > 80:
        fallback += "..."
    if fallback:
        # Only lock the fallback once we've used up all our attempts.
        await session_service.update_session_title(session_id, fallback, lock=is_last_chance)
        return fallback

    return None


def _build_conversation_context(all_messages: List[Any], max_context_messages: int) -> str:
    context_messages = all_messages[:-1] if len(all_messages) > 1 else []

    if len(context_messages) > max_context_messages:
        context_messages = context_messages[-max_context_messages:]

    if not context_messages:
        return ""

    context_lines = []
    for msg in context_messages:
        if msg.role == "user":
            context_lines.append(f"User: {msg.content}")
        elif msg.role == "assistant":
            context_lines.append(f"Assistant: {msg.content}")

    return "\n".join(context_lines)


async def _resolve_or_create_chat_session(
    session_service: SessionService,
    auth: AuthContext,
    session_id: Optional[str],
) -> str:
    if session_id:
        try:
            UUID(session_id)
            session = await session_service.get_session(session_id)
            if session:
                if auth.is_internal_user() and str(session.user_id) != str(auth.user.id):
                    raise ValidationError("Session does not belong to this user")
                if auth.is_api_client() and str(session.client_id) != str(auth.client.id):
                    raise ValidationError("Session does not belong to this API client")
                return session_id
            logger.warning(f"Session not found: {session_id}, auto-creating new one")
        except ValueError as exc:
            logger.warning(f"Invalid session_id format: {session_id}, auto-creating new one: {str(exc)}")

    user_id = auth.get_user_id() if auth.is_internal_user() else None
    client_id = auth.get_client_id() if auth.is_api_client() else None
    session = await session_service.create_session(mode="chat", title="Chat Session", user_id=user_id, client_id=client_id)
    logger.info(f"Auto-created session: {session.id}")
    return str(session.id)


@router.post("/sessions", response_model=SessionResponse)
async def create_session(
    http_request: Request,
    request: SessionCreateRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: Optional[AuthContext] = Depends(get_optional_auth)
):
    """
    Create a new chat session.
    
    - Initializes session with specified mode
    - Sets initial title or generates default
    - Associates with user if authenticated
    """
    start_time = time.time()
    status_code = 200
    error_message = None
    
    try:
        if not request.mode or not request.mode.strip():
            raise ValidationError("Mode cannot be empty")
        
        service = SessionService(db)
        user_id = auth.get_user_id() if auth and auth.is_internal_user() else None
        client_id = auth.get_client_id() if auth and auth.is_api_client() else None
        session = await service.create_session(mode=request.mode, title=request.title, user_id=user_id, client_id=client_id)
        
        logger.info(f"Created session: {session.id} with mode: {request.mode}")
        
        return SessionResponse(
            id=str(session.id),
            mode=session.mode,
            title=session.title,
            created_at=session.created_at,
            updated_at=session.updated_at,
            pinned=session.pinned,
            parent_session_id=str(session.parent_session_id) if session.parent_session_id else None,
            branched_from_message_id=str(session.branched_from_message_id) if session.branched_from_message_id else None,
            branch_id=str(session.id),
        )
    except ValidationError as e:
        status_code = 422
        error_message = str(e)
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        status_code = 500
        error_message = str(e)
        logger.error(f"Session creation error: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to create session")
    finally:
        # Track analytics
        try:
            response_time_ms = (time.time() - start_time) * 1000
            user_id = auth.get_user_id() if auth and auth.is_internal_user() else None
            client_id = auth.get_client_id() if auth and auth.is_api_client() else None
            
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/chat/sessions",
                method=http_request.method,
                query_type="session_create",
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=0,
                data_size_bytes=0,
                error_message=error_message,
                user_agent=http_request.headers.get("user-agent"),
                ip_address=http_request.client.host if http_request.client else None,
                user_id=user_id,
                client_id=client_id,
                request_id=getattr(http_request.state, "request_id", None),
            )
        except Exception as e:
            logger.error(f"Failed to schedule analytics: {str(e)}")


@router.get("/sessions", response_model=List[SessionResponse])
async def list_sessions(
    http_request: Request,
    background_tasks: BackgroundTasks,
    mode: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    auth: Optional[AuthContext] = Depends(get_optional_auth)
):
    """
    List chat sessions.
    
    - Optionally filter by mode
    - Returns sessions ordered by pinned first, then most recent
    - For internal users, only shows their sessions
    """
    start_time = time.time()
    status_code = 200
    error_message = None
    sessions = []
    
    try:
        service = SessionService(db)
        user_id = auth.get_user_id() if auth and auth.is_internal_user() else None
        client_id = auth.get_client_id() if auth and auth.is_api_client() else None
        sessions = await service.list_sessions(mode=mode, user_id=user_id, client_id=client_id)
        
        logger.debug(f"Listed {len(sessions)} sessions")
        
        return [
            SessionResponse(
                id=str(s.id),
                mode=s.mode,
                title=s.title,
                created_at=s.created_at,
                updated_at=s.updated_at,
                pinned=s.pinned,
                parent_session_id=str(s.parent_session_id) if getattr(s, 'parent_session_id', None) else None,
                branched_from_message_id=str(s.branched_from_message_id) if getattr(s, 'branched_from_message_id', None) else None,
                branch_id=str(s.id),
            )
            for s in sessions
        ]
    except Exception as e:
        status_code = 500
        error_message = str(e)
        logger.error(f"Session listing error: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to list sessions")
    finally:
        # Track analytics
        try:
            response_time_ms = (time.time() - start_time) * 1000
            user_id = auth.get_user_id() if auth and auth.is_internal_user() else None
            client_id = auth.get_client_id() if auth and auth.is_api_client() else None
            
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/chat/sessions",
                method=http_request.method,
                query_type="session_list",
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=len(sessions),
                data_size_bytes=0,
                error_message=error_message,
                user_agent=http_request.headers.get("user-agent"),
                ip_address=http_request.client.host if http_request.client else None,
                user_id=user_id,
                client_id=client_id,
                request_id=getattr(http_request.state, "request_id", None),
            )
        except Exception as e:
            logger.error(f"Failed to schedule analytics: {str(e)}")


@router.get("/sessions/{session_id}/messages", response_model=List[ChatMessageResponse])
async def list_messages(
    http_request: Request,
    session_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Get message history for a session.
    
    - Returns all messages in chronological order
    - Empty list if session is empty
    """
    start_time = time.time()
    status_code = 200
    error_message = None
    messages = []
    
    try:
        service = SessionService(db)
        session = await service.get_session(session_id)
        if not session:
            raise ResourceNotFoundError("Session", session_id)

        # Ownership check
        if auth.is_internal_user():
            if session.user_id is not None and str(session.user_id) != str(auth.user.id):
                raise HTTPException(status_code=403, detail="Session does not belong to your user account")
        elif auth.is_api_client():
            if session.client_id is not None and str(session.client_id) != str(auth.client.id):
                raise HTTPException(status_code=403, detail="Session does not belong to this API client")

        messages = await service.list_messages(session_id)
        
        logger.debug(f"Retrieved {len(messages)} messages from session {session_id}")
        
        viewer_is_admin = auth.is_admin()

        return [
            ChatMessageResponse(
                id=str(m.id),
                session_id=str(m.session_id),
                role=m.role,
                mode=m.mode,
                content=m.content,
                metadata_json=redact_sql_trace(m.metadata_json, is_admin=viewer_is_admin) if m.mode == "sql" else m.metadata_json,
                feedback=m.feedback,
                created_at=m.created_at,
            )
            for m in messages
        ]
    except HTTPException:
        raise
    except ResourceNotFoundError as e:
        status_code = 404
        error_message = str(e)
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        status_code = 500
        error_message = str(e)
        logger.error(f"Message retrieval error: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to retrieve messages")
    finally:
        # Track analytics
        try:
            response_time_ms = (time.time() - start_time) * 1000
            
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/chat/sessions/{session_id}/messages",
                method=http_request.method,
                query_type="session_messages",
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=len(messages),
                data_size_bytes=0,
                error_message=error_message,
                user_agent=http_request.headers.get("user-agent"),
                ip_address=http_request.client.host if http_request.client else None,
                client_id=str(auth.client.id) if auth.is_api_client() else None,
                user_id=str(auth.user.id) if auth.is_internal_user() else None,
                request_id=getattr(http_request.state, "request_id", None),
            )
        except Exception as e:
            logger.error(f"Failed to schedule analytics: {str(e)}")


@router.delete("/sessions/{session_id}")
async def delete_session(
    http_request: Request,
    session_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Delete a chat session and all its messages.
    
    - Deletes the session and all associated messages
    - Cascading delete is handled by the database
    """
    start_time = time.time()
    status_code = 200
    error_message = None
    
    try:
        service = SessionService(db)
        session = await service.get_session(session_id)
        if not session:
            raise ResourceNotFoundError("Session", session_id)
        
        # Ownership check
        if auth.is_internal_user():
            if session.user_id is not None and str(session.user_id) != str(auth.user.id):
                raise HTTPException(status_code=403, detail="Session does not belong to your user account")
        elif auth.is_api_client():
            if session.client_id is not None and str(session.client_id) != str(auth.client.id):
                raise HTTPException(status_code=403, detail="Session does not belong to this API client")

        success = await service.delete_session(session_id)
        
        if success:
            logger.info(f"Deleted session: {session_id}")
            return {"success": True, "message": "Session deleted successfully"}
        else:
            raise HTTPException(status_code=500, detail="Failed to delete session")
    
    except HTTPException:
        raise
    except ResourceNotFoundError as e:
        status_code = 404
        error_message = str(e)
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        status_code = 500
        error_message = str(e)
        logger.error(f"Session deletion error: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to delete session")
    finally:
        # Track analytics
        try:
            response_time_ms = (time.time() - start_time) * 1000
            
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/chat/sessions/{session_id}",
                method=http_request.method,
                query_type="session_delete",
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=0,
                data_size_bytes=0,
                error_message=error_message,
                user_agent=http_request.headers.get("user-agent"),
                ip_address=http_request.client.host if http_request.client else None,
                client_id=str(auth.client.id) if auth.is_api_client() else None,
                user_id=str(auth.user.id) if auth.is_internal_user() else None,
                request_id=getattr(http_request.state, "request_id", None),
            )
        except Exception as e:
            logger.error(f"Failed to schedule analytics: {str(e)}")


@router.post("/sessions/{session_id}/branch", response_model=SessionResponse)
async def branch_session(
    http_request: Request,
    session_id: str,
    request: BranchSessionRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """Create a new branched conversation from an existing session up to a selected message."""
    start_time = time.time()
    status_code = 200
    error_message = None

    try:
        service = SessionService(db)
        session = await service.get_session(session_id)
        if not session:
            raise ResourceNotFoundError("Session", session_id)

        if auth.is_internal_user():
            if session.user_id is not None and str(session.user_id) != str(auth.user.id):
                raise HTTPException(status_code=403, detail="Session does not belong to your user account")
        elif auth.is_api_client():
            if session.client_id is not None and str(session.client_id) != str(auth.client.id):
                raise HTTPException(status_code=403, detail="Session does not belong to this API client")

        branch = await service.branch_session(
            session_id=session_id,
            branch_from_message_id=request.message_id,
            title=request.title,
        )
        if not branch:
            raise HTTPException(status_code=400, detail="Unable to branch conversation from the selected message")

        return SessionResponse(
            id=str(branch.id),
            mode=branch.mode,
            title=branch.title,
            created_at=branch.created_at,
            updated_at=branch.updated_at,
            pinned=branch.pinned,
            parent_session_id=str(branch.parent_session_id) if branch.parent_session_id else None,
            branched_from_message_id=str(branch.branched_from_message_id) if branch.branched_from_message_id else None,
            branch_id=str(branch.id),
        )
    except HTTPException:
        raise
    except ResourceNotFoundError as e:
        status_code = 404
        error_message = str(e)
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        status_code = 500
        error_message = str(e)
        logger.error(f"Branch session error: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to branch session")
    finally:
        try:
            response_time_ms = (time.time() - start_time) * 1000
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/chat/sessions/{session_id}/branch",
                method=http_request.method,
                query_type="session_branch",
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=0,
                data_size_bytes=0,
                error_message=error_message,
                user_agent=http_request.headers.get("user-agent"),
                ip_address=http_request.client.host if http_request.client else None,
                client_id=str(auth.client.id) if auth.is_api_client() else None,
                user_id=str(auth.user.id) if auth.is_internal_user() else None,
                request_id=getattr(http_request.state, "request_id", None),
            )
        except Exception as e:
            logger.error(f"Failed to schedule branch analytics: {str(e)}")


@router.put("/sessions/{session_id}", response_model=SessionResponse)
async def update_session(
    http_request: Request,
    session_id: str,
    request: SessionUpdateRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Update a chat session title.
    
    - Updates the session title
    - Returns the updated session
    """
    start_time = time.time()
    status_code = 200
    error_message = None
    
    try:
        service = SessionService(db)
        session = await service.get_session(session_id)
        if not session:
            raise ResourceNotFoundError("Session", session_id)
        
        # Ownership check
        if auth.is_internal_user():
            if session.user_id is not None and str(session.user_id) != str(auth.user.id):
                raise HTTPException(status_code=403, detail="Session does not belong to your user account")
        elif auth.is_api_client():
            if session.client_id is not None and str(session.client_id) != str(auth.client.id):
                raise HTTPException(status_code=403, detail="Session does not belong to this API client")

        if session.title_locked and not request.force:
            raise HTTPException(
                status_code=409,
                detail="Session title is locked. Pass force=true to override it.",
            )

        # A manual rename is deliberate, so it locks the title too — it
        # shouldn't get clobbered later by auto title generation either.
        session = await service.update_session_title(session_id, request.title, lock=True)

        logger.info(f"Updated session title: {session_id}")
        
        return SessionResponse(
            id=str(session.id),
            mode=session.mode,
            title=session.title,
            created_at=session.created_at,
            updated_at=session.updated_at,
            pinned=session.pinned,
        )
    
    except HTTPException:
        raise
    except ResourceNotFoundError as e:
        status_code = 404
        error_message = str(e)
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        status_code = 500
        error_message = str(e)
        logger.error(f"Session update error: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to update session")
    finally:
        # Track analytics
        try:
            response_time_ms = (time.time() - start_time) * 1000
            
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/chat/sessions/{session_id}",
                method=http_request.method,
                query_type="session_update",
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=0,
                data_size_bytes=0,
                error_message=error_message,
                user_agent=http_request.headers.get("user-agent"),
                ip_address=http_request.client.host if http_request.client else None,
                client_id=str(auth.client.id) if auth.is_api_client() else None,
                user_id=str(auth.user.id) if auth.is_internal_user() else None,
                request_id=getattr(http_request.state, "request_id", None),
            )
        except Exception as e:
            logger.error(f"Failed to schedule analytics: {str(e)}")


# ── NEW: pin / unpin session ─────────────────────────────────────────
@router.put("/sessions/{session_id}/pin", response_model=SessionResponse)
async def set_session_pin(
    session_id: str,
    request: SessionPinRequest,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """Pin or unpin a session so it surfaces above date-grouped history."""
    service = SessionService(db)
    session = await service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    if auth.is_internal_user():
        if session.user_id is not None and str(session.user_id) != str(auth.user.id):
            raise HTTPException(status_code=403, detail="Session does not belong to your user account")
    elif auth.is_api_client():
        if session.client_id is not None and str(session.client_id) != str(auth.client.id):
            raise HTTPException(status_code=403, detail="Session does not belong to this API client")

    session = await service.set_pinned(session_id, request.pinned)
    return SessionResponse(
        id=str(session.id),
        mode=session.mode,
        title=session.title,
        created_at=session.created_at,
        updated_at=session.updated_at,
        pinned=session.pinned,
        parent_session_id=str(session.parent_session_id) if session.parent_session_id else None,
        branched_from_message_id=str(session.branched_from_message_id) if session.branched_from_message_id else None,
        branch_id=str(session.id),
    )


# ── NEW: message feedback (thumbs up/down) ───────────────────────────
@router.put("/messages/{message_id}/feedback", response_model=ChatMessageResponse)
async def set_message_feedback(
    message_id: str,
    request: MessageFeedbackRequest,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """Record thumbs up/down on an assistant message. Pass feedback: null to clear."""
    service = SessionService(db)
    try:
        msg = await service.set_message_feedback(message_id, request.feedback)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
    return ChatMessageResponse(
        id=str(msg.id),
        session_id=str(msg.session_id),
        role=msg.role,
        mode=msg.mode,
        content=msg.content,
        metadata_json=msg.metadata_json,
        feedback=msg.feedback,
        created_at=msg.created_at,
    )


# ── NEW: export session ───────────────────────────────────────────────
@router.get("/sessions/{session_id}/export")
async def export_session(
    session_id: str,
    format: str = "json",  # json | markdown | txt
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """Export a session's full message history as JSON, Markdown, or plain text."""
    if format not in ("json", "markdown", "txt"):
        raise HTTPException(status_code=422, detail="format must be 'json', 'markdown', or 'txt'")

    service = SessionService(db)
    session = await service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    if auth.is_internal_user():
        if session.user_id is not None and str(session.user_id) != str(auth.user.id):
            raise HTTPException(status_code=403, detail="Session does not belong to your user account")
    elif auth.is_api_client():
        if session.client_id is not None and str(session.client_id) != str(auth.client.id):
            raise HTTPException(status_code=403, detail="Session does not belong to this API client")

    result = await service.export_session(session_id, fmt=format)
    if not result:
        raise HTTPException(status_code=404, detail="Session not found")

    return Response(
        content=result["body"],
        media_type=result["content_type"],
        headers={"Content-Disposition": f'attachment; filename="{result["filename"]}"'},
    )


@router.post("/general")
async def general_chat(
    http_request: Request,
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth)
):
    """
    General Q&A chat endpoint.
    
    **Authentication Required**: Session cookie (internal users) or X-Client-Token header (API users)
    
    - Auto-generates session if not provided
    - Generates response using LLM
    - Saves conversation to session
    - Tracks API usage analytics
    - Returns response with error handling
    """
    start_time = time.time()
    result = {"success": False}
    error_message = None
    status_code = 500
    response_length = 0
    
    # Get client for analytics (API users) or None (internal users)
    client = auth.client if auth.is_api_client() else None
    
    try:
        # Validate input
        if not request.message or not request.message.strip():
            raise ValidationError("Message cannot be empty")
        
        if len(request.message) > settings.MAX_MESSAGE_LENGTH:
            raise ValidationError(f"Message too long (max {settings.MAX_MESSAGE_LENGTH} characters)")
        
        # Auto-create session if not provided or invalid
        session_service = SessionService(db)
        session_id = None
        
        if request.session_id:
            try:
                # Validate UUID format
                UUID(request.session_id)
                session = await session_service.get_session(request.session_id)
                if session:
                    if auth.is_internal_user() and str(session.user_id) != str(auth.user.id):
                        raise ValidationError("Session does not belong to this user")
                    if auth.is_api_client() and str(session.client_id) != str(auth.client.id):
                        raise ValidationError("Session does not belong to this API client")
                    session_id = request.session_id
                else:
                    logger.warning(f"Session not found: {request.session_id}, auto-creating new one")
            except ValueError as e:
                logger.warning(f"Invalid session_id format: {request.session_id}, auto-creating new one: {str(e)}")
        
        # Auto-create if not provided or invalid
        if not session_id:
            user_id = auth.get_user_id() if auth.is_internal_user() else None
            client_id = auth.get_client_id() if auth.is_api_client() else None
            session = await session_service.create_session(mode="chat", title="Chat Session", user_id=user_id, client_id=client_id)
            session_id = str(session.id)
            logger.info(f"Auto-created session: {session_id}")

        # Save user message
        await session_service.save_message(
            session_id=session_id,
            role="user",
            mode="chat",
            content=request.message,
        )

        try:
            # Fetch CHAT prompt from system_prompts, fallback to hardcoded
            chat_system_prompt = QA_SYSTEM_PROMPT
            try:
                sp_svc = SystemPromptService(db)
                sp_row = await sp_svc.get_by_type('CHAT')
                if sp_row:
                    chat_system_prompt = sp_row.prompt_template
                    logger.debug("Using CHAT prompt from system_prompts table")
            except Exception as _sp_err:
                logger.warning(f"Could not load CHAT system_prompt from DB: {_sp_err}")

            # Build conversation context from message history
            all_messages = await session_service.list_messages(session_id)
            
            # Get last N-1 messages (exclude current user message which was just saved)
            # We want the previous messages to provide context
            context_messages = all_messages[:-1] if len(all_messages) > 1 else []
            
            # Limit to MAX_CONTEXT_MESSAGES to avoid excessive context
            if len(context_messages) > settings.MAX_CONTEXT_MESSAGES:
                context_messages = context_messages[-settings.MAX_CONTEXT_MESSAGES:]
            
            # Format conversation context
            conversation_context = ""
            if context_messages:
                context_lines = []
                for msg in context_messages:
                    if msg.role == "user":
                        context_lines.append(f"User: {msg.content}")
                    elif msg.role == "assistant":
                        context_lines.append(f"Assistant: {msg.content}")
                
                conversation_context = "\n".join(context_lines)
                logger.debug(f"Including {len(context_messages)} previous messages in context")
            
            # Build full prompt with context
            if conversation_context:
                full_prompt = f"""Previous conversation:
{conversation_context}

New user message: {request.message}"""
            else:
                full_prompt = request.message

            # Generate response
            ollama = OllamaService()
            response = await ollama.generate(
                prompt=full_prompt,
                system_prompt=chat_system_prompt,
                temperature=settings.CHAT_TEMPERATURE,
                max_tokens=settings.MAX_TOKENS_CHAT  # None = unlimited
            )
            
            response_length = len(response) if response else 0
            
            # Save assistant response (with optional chart extraction)
            metadata = None
            chart_cfg = None
            try:
                # Heuristic: user asked for a chart, and response contains an actual table
                user_asks_chart = any(k in request.message.lower() for k in ("chart", "plot", "graph", "visualize"))
                table_data = _extract_table_from_text(response)

                if (user_asks_chart or table_data) and table_data:
                    columns, rows = table_data
                    sql_service = SQLService(db_session=db)
                    chart_cfg = await sql_service.generate_chart_config(
                        user_query=request.message,
                        columns=columns,
                        rows=rows,
                    )
                    if chart_cfg:
                        chart_cfg["rows"] = rows
                        chart_cfg["columns"] = columns

                # If we produced a chart config, remove code blocks / raw table from the assistant response
                if chart_cfg and response:
                    try:
                        # Remove fenced code blocks (```...```) and inline backticks
                        cleaned = re.sub(r"(?s)```.*?```", "", response)
                        cleaned = re.sub(r"`{1,2}[^`]+`{1,2}", "", cleaned)
                        # Remove the raw pipe-table now shown as a chart
                        cleaned = re.sub(r"(?m)^\s*\|.*\|\s*$", "", cleaned)
                        # Remove common matplotlib / plotly one-line statements
                        cleaned = re.sub(r"^\s*(plt\.|import\s+matplotlib|import\s+seaborn|import\s+plotly|pd\.DataFrame\(|sns\.)[^\n]*$", "", cleaned, flags=re.MULTILINE)
                        # Collapse multiple blank lines
                        cleaned = re.sub(r"\n{2,}", "\n\n", cleaned).strip()
                        # If cleaning leaves nothing, keep a short placeholder explanation
                        if not cleaned:
                            cleaned = "Rendered chart is attached below."
                        response = cleaned
                    except Exception:
                        # If cleaning fails, keep original response
                        pass

            except Exception as _chart_err:
                logger.warning(f"Chart extraction failed in chat mode: {_chart_err}")

            # If the user did NOT explicitly request code, strip code blocks from the assistant response
            try:
                if not _user_requested_code(request.message):
                    response = _strip_code_blocks(response)
            except Exception:
                pass

            metadata = {"chart": chart_cfg} if chart_cfg else None

            await session_service.save_message(
                session_id=session_id,
                role="assistant",
                mode="chat",
                content=response,
                metadata_json=metadata,
            )

            await _maybe_generate_session_title(session_service, session_id)

            logger.info(f"Generated chat response for session {session_id}")
            
            result = {
                "success": True,
                "session_id": session_id,
                "response": response,
                "message_id": None,
                "chart": chart_cfg,
                # Previously absent entirely — the frontend's "model badge"
                # had nothing real to read and just showed the chat mode
                # name instead. settings.OLLAMA_MODEL_NAME is what actually
                # generated this response.
                "model": settings.OLLAMA_MODEL_NAME,
            }
            status_code = 200

            return result
        
        except LLMError as e:
            logger.error(f"LLM error in chat: {str(e)}")
            error_message = str(e)
            status_code = 503
            raise ServiceUnavailableError("LLM", str(e))
        
    except ValidationError as e:
        error_message = str(e)
        status_code = 422
        raise HTTPException(status_code=422, detail=str(e))
    except ResourceNotFoundError as e:
        error_message = str(e)
        status_code = 404
        raise HTTPException(status_code=404, detail=str(e))
    except ServiceUnavailableError as e:
        error_message = str(e)
        status_code = 503
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        error_message = str(e)
        logger.error(f"Chat endpoint error: {str(e)}")
        raise HTTPException(status_code=500, detail="Chat processing failed")
    
    finally:
        # Track analytics (only for API clients)
        if client:
            try:
                response_time_ms = (time.time() - start_time) * 1000
                background_tasks.add_task(
                    track_api_usage_background,
                    client_id=str(client.id),
                    endpoint="/api/v1/chat/general",
                    method=http_request.method,
                    query_type="chat",
                    status_code=status_code,
                    response_time_ms=response_time_ms,
                    rows_affected=0,
                    data_size_bytes=response_length,
                    error_message=error_message,
                    user_agent=http_request.headers.get("user-agent"),
                    ip_address=http_request.client.host if http_request.client else None,
                    request_id=getattr(http_request.state, "request_id", None),
                )
            except Exception as e:
                logger.error(f"Failed to schedule analytics for chat: {str(e)}")


@router.post("/general/stream")
async def general_chat_stream(
    http_request: Request,
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth)
):
    """Stream a general chat response as server-sent events."""
    start_time = time.time()
    status_code = 200
    error_message = None
    response_length = 0
    session_service = SessionService(db)
    client = auth.client if auth.is_api_client() else None

    if not request.message or not request.message.strip():
        raise ValidationError("Message cannot be empty")

    if len(request.message) > settings.MAX_MESSAGE_LENGTH:
        raise ValidationError(f"Message too long (max {settings.MAX_MESSAGE_LENGTH} characters)")

    session_id = await _resolve_or_create_chat_session(session_service, auth, request.session_id)

    await session_service.save_message(
        session_id=session_id,
        role="user",
        mode="chat",
        content=request.message,
    )

    chat_system_prompt = await _load_chat_system_prompt(db)
    all_messages = await session_service.list_messages(session_id)
    conversation_context = _build_conversation_context(all_messages, settings.MAX_CONTEXT_MESSAGES)

    if conversation_context:
        full_prompt = f"""Previous conversation:
{conversation_context}

New user message: {request.message}"""
    else:
        full_prompt = request.message

    ollama = OllamaService()

    async def event_stream():
        nonlocal response_length, error_message, status_code
        partial_response = []
        assistant_saved = False

        try:
            logger.info(f"[CHAT] session={session_id} stream begin, prompt_len={len(full_prompt)}")
            yield f"event: session\ndata: {json.dumps({'session_id': session_id})}\n\n"
            async for chunk in ollama.generate_stream(
                prompt=full_prompt,
                system_prompt=chat_system_prompt,
                temperature=settings.CHAT_TEMPERATURE,
                max_tokens=settings.MAX_TOKENS_CHAT,
            ):
                partial_response.append(chunk)
                response_length += len(chunk)
                yield f"event: token\ndata: {json.dumps({'chunk': chunk})}\n\n"

            final_response = ''.join(partial_response).strip()
            logger.info(
                f"[CHAT] session={session_id} stream end, "
                f"chunks={len(partial_response)}, response_len={len(final_response)}"
            )

            if not final_response:
                # Model produced zero usable text. Previously this silently
                # saved an empty assistant message and fired a "done" event
                # with response: "" -> frontend showed nothing, no error.
                logger.error(f"[CHAT] session={session_id} EMPTY final_response, aborting as error")
                error_message = "Model returned an empty response"
                status_code = 502
                yield f"event: error\ndata: {json.dumps({'error': error_message, 'session_id': session_id})}\n\n"
                return

            # Attempt chart extraction for streaming responses as well
            chart_cfg = None
            try:
                user_asks_chart = any(k in request.message.lower() for k in ("chart", "plot", "graph", "visualize"))
                table_data = _extract_table_from_text(final_response)

                if (user_asks_chart or table_data) and table_data:
                    columns, rows = table_data
                    sql_service = SQLService(db_session=db)
                    chart_cfg = await sql_service.generate_chart_config(
                        user_query=request.message,
                        columns=columns,
                        rows=rows,
                    )
                    if chart_cfg:
                        chart_cfg["rows"] = rows
                        chart_cfg["columns"] = columns
            except Exception:
                chart_cfg = None

            metadata_to_save = {"streaming": True, "status": "complete"}
            if chart_cfg:
                metadata_to_save["chart"] = chart_cfg

            # If user did not ask for code explicitly, strip any code blocks produced during streaming
            try:
                if not _user_requested_code(request.message):
                    final_response = _strip_code_blocks(final_response)
            except Exception:
                pass

            await session_service.save_message(
                session_id=session_id,
                role="assistant",
                mode="chat",
                content=final_response,
                metadata_json=metadata_to_save,
            )
            await _maybe_generate_session_title(session_service, session_id)
            assistant_saved = True
            done_payload = {'session_id': session_id, 'response': final_response, 'model': settings.OLLAMA_MODEL_NAME}
            if chart_cfg:
                done_payload['chart'] = chart_cfg
            yield f"event: done\ndata: {json.dumps(done_payload)}\n\n"
        except asyncio.CancelledError:
            final_response = ''.join(partial_response).strip()
            if final_response and not assistant_saved:
                try:
                    await session_service.save_message(
                        session_id=session_id,
                        role="assistant",
                        mode="chat",
                        content=final_response,
                        metadata_json={
                            "streaming": True,
                            "status": "cancelled",
                        },
                    )
                except Exception as save_error:
                    logger.warning(f"Failed to persist cancelled chat stream: {save_error}")
            raise
        except LLMError as e:
            error_message = str(e)
            status_code = 503
            yield f"event: error\ndata: {json.dumps({'error': str(e), 'session_id': session_id})}\n\n"
        except Exception as e:
            error_message = str(e)
            status_code = 500
            logger.error(f"Streaming chat error: {str(e)}")
            yield f"event: error\ndata: {json.dumps({'error': 'Chat processing failed', 'session_id': session_id})}\n\n"
        finally:
            if client:
                try:
                    response_time_ms = (time.time() - start_time) * 1000
                    await track_api_usage_background(
                        client_id=str(client.id),
                        endpoint="/api/v1/chat/general/stream",
                        method=http_request.method,
                        query_type="chat",
                        status_code=status_code,
                        response_time_ms=response_time_ms,
                        rows_affected=0,
                        data_size_bytes=response_length,
                        error_message=error_message,
                        user_agent=http_request.headers.get("user-agent"),
                        ip_address=http_request.client.host if http_request.client else None,
                        request_id=getattr(http_request.state, "request_id", None),
                    )
                except Exception as e:
                    logger.error(f"Failed to schedule analytics for streaming chat: {str(e)}")

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.post("/query-only", response_model=QueryOnlyResponse)
async def query_only_mode(
    http_request: Request,
    request: QueryOnlyRequest,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Third mode: user provides query without any dataset.

    The API generates:
    1) Narrative answer
    2) Sample data rows
    3) JSON display schema for frontend rendering
    """
    session_service = SessionService(db)
    session_id = request.session_id

    try:
        if session_id:
            session = await session_service.get_session(session_id)
            if not session:
                raise ValidationError("Session not found")
            if auth.is_internal_user() and str(session.user_id) != str(auth.user.id):
                raise ValidationError("Session does not belong to this user")
            if auth.is_api_client() and str(session.client_id) != str(auth.client.id):
                raise ValidationError("Session does not belong to this API client")
        else:
            user_id = auth.get_user_id() if auth.is_internal_user() else None
            client_id = auth.get_client_id() if auth.is_api_client() else None
            session = await session_service.create_session(
                mode="query_only",
                title="Query Only Session",
                user_id=user_id,
                client_id=client_id,
            )
            session_id = str(session.id)

        await session_service.save_message(
            session_id=session_id,
            role="user",
            mode="query_only",
            content=request.query,
        )

        llm = OllamaService()
        prompt = f"""
User query: {request.query}

Return ONLY valid JSON with this exact structure:
{{
  "narrative": "short helpful explanation",
  "sample_data": [
    {{"field1": "value", "field2": 123}}
  ],
  "display_schema": {{
    "type": "table_or_chart",
    "columns": [{{"name": "field1", "type": "string"}}, {{"name": "field2", "type": "number"}}],
    "suggested_visualization": "table|bar|line|pie"
  }}
}}
Rules:
- Use local model prior knowledge only.
- sample_data should have 5-10 realistic rows.
- display_schema must match sample_data keys.
- No markdown, no extra text.
"""

        response_text = await llm.generate(
            prompt=prompt,
            system_prompt="You generate strict JSON for query-only analytics mock data.",
            temperature=0.3,
            max_tokens=2400,
        )

        try:
            parsed = json.loads(response_text)
        except json.JSONDecodeError:
            # Fallback wrapper when model emits non-JSON text.
            parsed = {
                "narrative": response_text[:1000],
                "sample_data": [{"query": request.query, "note": "Model returned non-JSON response"}],
                "display_schema": {
                    "type": "table",
                    "columns": [
                        {"name": "query", "type": "string"},
                        {"name": "note", "type": "string"},
                    ],
                    "suggested_visualization": "table",
                },
            }

        await session_service.save_message(
            session_id=session_id,
            role="assistant",
            mode="query_only",
            content=parsed.get("narrative", ""),
            metadata_json=parsed,
        )

        return QueryOnlyResponse(
            success=True,
            session_id=session_id,
            narrative=parsed.get("narrative"),
            sample_data=parsed.get("sample_data"),
            display_schema=parsed.get("display_schema"),
        )

    except ValidationError as e:
        return QueryOnlyResponse(success=False, session_id=session_id, error=str(e))
    except Exception as e:
        logger.error(f"Query-only mode failed: {str(e)}")