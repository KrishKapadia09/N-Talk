"""Document upload and Q&A API endpoints."""
import json
import logging
import os
import re
import time
import uuid
import hashlib
from pathlib import Path
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, Cookie, BackgroundTasks
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.limiter import limiter
from app.db.session import get_db
from app.models.client import ClientMaster
from app.models.document import Document, DocumentChunk
from app.core.config import settings
from app.services.analytics_service import AnalyticsService, track_api_usage_background
from app.services.document_service import DocumentProcessor, EmbeddingService
from app.services.rag_service import RAGService
from app.services.session_service import SessionService
from app.services.access_policy_service import AccessPolicyService
from app.services.dataset_service import DatasetService
from app.utils.client_auth import get_hybrid_auth, get_optional_auth, AuthContext
from app.utils.errors import (
    ValidationError,
    ResourceNotFoundError,
    EmbeddingError,
    DatabaseError
)

logger = logging.getLogger(__name__)
router = APIRouter()


# Ensure upload directory exists
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)


def _sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _sha256_file(file_path: str) -> Optional[str]:
    try:
        hasher = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                hasher.update(chunk)
        return hasher.hexdigest()
    except Exception:
        return None


def _sanitize_upload_filename(raw_filename: str) -> str:
    """Strip path components and dangerous characters from a client-supplied
    filename before it ever touches the filesystem. `file.filename` comes
    straight from the multipart request — a name like "../../app/main.py"
    or an absolute path would otherwise let an upload write (or overwrite)
    a file outside UPLOAD_DIR."""
    # Drop any directory portion (handles both "/" and "\" separators,
    # and rejects Windows drive-letter / UNC style prefixes too).
    name = os.path.basename((raw_filename or "").replace("\\", "/"))
    name = name.replace("\x00", "")
    # Only allow a conservative character set; everything else becomes "_".
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    # Strip leading dots so it can't resolve to "." or ".." or a hidden
    # dotfile-only name, then fall back to a safe default if empty.
    name = name.lstrip(".") or "upload"
    return name[:200]


class DocumentQuestion(BaseModel):
    question: str = Field(..., min_length=1, max_length=5000, description="Question about documents")
    session_id: Optional[str] = Field(None, description="Optional session ID. Auto-generated if not provided")
    document_id: Optional[str] = Field(None, description="Optional specific document ID")
    chart: Optional[bool] = Field(False, description="If true, attempt to generate a chart configuration based on document tables or numeric data")


class DocumentUploadResponse(BaseModel):
    success: bool
    session_id: Optional[str] = None
    document_id: Optional[str] = None
    filename: Optional[str] = None
    chunks_created: Optional[int] = None
    error: Optional[str] = None


class DocumentInfo(BaseModel):
    id: str
    filename: str
    chunk_count: int


class DocumentQAResponse(BaseModel):
    success: bool
    session_id: Optional[str] = None
    answer: Optional[str] = None
    sources: Optional[list] = None
    retrieved_chunks: Optional[int] = None
    confidence_scores: Optional[list] = None
    chart: Optional[dict] = None
    error: Optional[str] = None
    # Was never returned anywhere in the API — the frontend's model badge
    # had no real field to read from any response. Adding it to the
    # schema itself, not just the returned dict, since FastAPI's
    # response_model=DocumentQAResponse silently strips any key not
    # declared here.
    model: Optional[str] = None


@router.post("/upload", response_model=DocumentUploadResponse)
@limiter.limit("10/minute")
async def upload_document(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    session_id: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):

    """
    Upload a document (PDF or TXT) for Q&A.
    
    **Authentication Required**: Session cookie (internal users) or X-Client-Token header (API users)
    
    Process:
    - Auto-generates session if not provided
    - Validates file type and size
    - Extracts text content
    - Splits into overlapping chunks
    - Generates embeddings
    - Stores in pgvector database
    - Tracks API usage analytics
    """
    start_time = time.time()
    result = {"success": False}
    error_message = None
    status_code = 500
    data_size_bytes = 0
    
    # Get client for analytics (API users) or None (internal users)
    client = auth.client if auth.is_api_client() else None
    
    session_service = SessionService(db)
    access_policy = AccessPolicyService(db)
    dataset_service = DatasetService(db)
    file_path = None
    
    try:
        # Auto-create session if not provided or invalid
        final_session_id = None
        
        session_dataset_id = None

        if session_id:
            try:
                # Validate UUID format
                UUID(session_id)
                session = await session_service.get_session(session_id)
                if session:
                    if auth.is_internal_user():
                        allowed = await access_policy.can_write_dataset(str(auth.user.id), str(session.dataset_id) if session.dataset_id else None)
                        if not allowed:
                            raise ValidationError("You are not allowed to upload to this dataset")
                    elif auth.is_api_client() and str(session.client_id) != str(auth.client.id):
                        raise ValidationError("Session does not belong to this API client")

                    final_session_id = session_id
                    session_dataset_id = str(session.dataset_id) if session.dataset_id else None
                else:
                    logger.warning(f"Session not found: {session_id}, auto-creating new one")
            except ValueError as e:
                logger.warning(f"Invalid session_id format: {session_id}, auto-creating new one: {str(e)}")
        
        # Auto-create if not provided or invalid
        if not final_session_id:
            user_id = auth.get_user_id() if auth.is_internal_user() else None
            client_id = auth.get_client_id() if auth.is_api_client() else None

            if auth.is_internal_user():
                writable_dataset_ids = await access_policy.list_user_writable_dataset_ids(str(auth.user.id))
                if not writable_dataset_ids:
                    raise ValidationError("No writable dataset assigned. Ask admin to grant dataset access.")
                session_dataset_id = writable_dataset_ids[0]
            else:
                default_dataset = await dataset_service.ensure_client_default_dataset(auth.client)
                session_dataset_id = str(default_dataset.id)

            session = await session_service.create_session(
                mode="document",
                title="Document Session",
                user_id=user_id,
                client_id=client_id,
                dataset_id=session_dataset_id,
            )
            final_session_id = str(session.id)
            logger.info(f"Auto-created session: {final_session_id}")
        
        session_id = final_session_id

        # Validate file
        if not file.filename:
            raise ValidationError("No filename provided")

        # Check file size
        content = await file.read()
        data_size_bytes = len(content)
        if len(content) > settings.MAX_UPLOAD_SIZE:
            raise ValidationError(
                f"File too large (max {settings.MAX_UPLOAD_SIZE / 1024 / 1024:.0f}MB)"
            )

        upload_hash = _sha256_bytes(content)

        # Validate file type
        file_ext = Path(file.filename).suffix.lower()
        if file_ext not in settings.ALLOWED_EXTENSIONS:
            raise ValidationError(
                f"Unsupported file type. Allowed: {', '.join(settings.ALLOWED_EXTENSIONS)}"
            )

        file_type = file_ext[1:]  # Remove the dot

        # Reuse existing processed document in the same session if file content matches.
        existing_docs_query = (
            select(Document)
            .where(
                Document.session_id == session_id,
                Document.filename == file.filename,
                Document.file_size == len(content),
            )
            .order_by(Document.created_at.desc())
            .limit(5)
        )
        existing_docs_result = await db.execute(existing_docs_query)
        existing_docs = existing_docs_result.scalars().all()

        for existing_doc in existing_docs:
            existing_hash = _sha256_file(existing_doc.file_path)
            if existing_hash and existing_hash == upload_hash:
                chunk_count_query = select(func.count(DocumentChunk.id)).where(
                    DocumentChunk.document_id == existing_doc.id
                )
                chunk_count_result = await db.execute(chunk_count_query)
                existing_chunk_count = int(chunk_count_result.scalar() or 0)

                if existing_chunk_count > 0:
                    logger.info(
                        "Reusing already-processed document %s for session %s (no re-embedding)",
                        existing_doc.id,
                        session_id,
                    )
                    return DocumentUploadResponse(
                        success=True,
                        session_id=session_id,
                        document_id=str(existing_doc.id),
                        filename=existing_doc.filename,
                        chunks_created=existing_chunk_count,
                    )

        # Save file uniquely — sanitize the client-supplied filename first.
        # `file.filename` is attacker-controlled; without stripping path
        # separators (e.g. "../../app/main.py") a crafted upload name could
        # write or overwrite a file outside UPLOAD_DIR.
        safe_name = _sanitize_upload_filename(file.filename)
        unique_filename = f"{uuid.uuid4()}_{safe_name}"
        file_path = os.path.join(settings.UPLOAD_DIR, unique_filename)

        # Belt-and-suspenders: confirm the resolved path never escapes
        # UPLOAD_DIR even if some future change loosens sanitization above.
        upload_root = os.path.realpath(settings.UPLOAD_DIR)
        resolved_path = os.path.realpath(file_path)
        if os.path.commonpath([upload_root, resolved_path]) != upload_root:
            raise ValidationError("Invalid filename")

        with open(file_path, "wb") as f:
            f.write(content)

        logger.info(f"Saved file: {file_path} ({len(content)} bytes)")

        # Extract text with OCR support for scanned PDFs
        processor = DocumentProcessor(settings=settings)
        extraction_result = await processor.extract_text_with_ocr(
            file_path, 
            file_type,
            use_ocr=True,
            ocr_lang="eng"
        )
        
        text = extraction_result["text"]
        extraction_method = extraction_result["extraction_method"]
        ocr_metadata = extraction_result.get("ocr_metadata")
        
        logger.info(f"Extraction method: {extraction_method}, "
                   f"Chars: {extraction_result['standard_chars']} (standard) + "
                   f"{extraction_result['ocr_chars']} (OCR)")
        
        if ocr_metadata and ocr_metadata.get("error"):
            logger.warning(f"OCR metadata error: {ocr_metadata['error']}")
        elif ocr_metadata:
            logger.info(f"OCR Confidence: {ocr_metadata.get('average_confidence', 0):.2%}")

        if not text or not text.strip():
            raise ValidationError("Document is empty or contains no extractable text")

        # Chunk text
        chunks = processor.chunk_text(text)
        logger.info(f"Created {len(chunks)} chunks from {file.filename} (method: {extraction_method})")

        if not chunks:
            raise ValidationError("Could not create valid chunks from document")

        # Generate embeddings
        try:
            embedding_service = EmbeddingService()
            logger.info(f"Generating embeddings for {len(chunks)} chunks...")
            embeddings = await embedding_service.generate_embeddings_batch(chunks)
            logger.info(f"Generated {len(embeddings)} embeddings")
        except EmbeddingError as e:
            logger.error(f"Embedding generation failed: {str(e)}")
            raise

        # Save document metadata and chunks
        try:
            rag_service = RAGService(db_session=db)

            # Save document metadata
            doc_id = await rag_service.save_document_metadata(
                session_id=session_id,
                filename=file.filename,
                file_type=file_type,
                file_path=file_path,
                file_size=len(content),
                chunk_count=len(chunks),
                dataset_id=session_dataset_id,
                uploaded_by_user_id=auth.get_user_id(),
                uploaded_by_client_id=auth.get_client_id(),
            )

            # Store chunks and embeddings
            await rag_service.store_chunks(doc_id, chunks, embeddings)

            logger.info(f"Successfully processed document {doc_id}")
            
            result = {
                "success": True,
                "session_id": session_id,
                "document_id": doc_id,
                "filename": file.filename,
                "chunks_created": len(chunks),
            }
            status_code = 200

            return DocumentUploadResponse(
                success=True,
                session_id=session_id,
                document_id=doc_id,
                filename=file.filename,
                chunks_created=len(chunks),
            )

        except DatabaseError as e:
            logger.error(f"Database error while saving document: {str(e)}")
            error_message = str(e)
            status_code = 500
            # Clean up file if database operation fails
            if file_path and os.path.exists(file_path):
                try:
                    os.remove(file_path)
                except OSError:
                    pass
            raise

    except ValidationError as e:
        logger.warning(f"Validation error in upload: {str(e)}")
        error_message = str(e)
        status_code = 422
        # Clean up file
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError:
                pass
        return DocumentUploadResponse(success=False, error=str(e))
    
    except ResourceNotFoundError as e:
        logger.warning(f"Resource not found: {str(e)}")
        error_message = str(e)
        status_code = 404
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError:
                pass
        return DocumentUploadResponse(success=False, error=str(e))
    
    except (EmbeddingError, DatabaseError) as e:
        logger.error(f"Error in document upload: {str(e)}")
        error_message = str(e)
        status_code = 500
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError:
                pass
        return DocumentUploadResponse(success=False, error=str(e))
    
    except Exception as e:
        logger.error(f"Unexpected error in document upload: {str(e)}")
        error_message = str(e)
        status_code = 500
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError:
                pass
        return DocumentUploadResponse(success=False, error="Document upload failed")
    
    finally:
        # Track analytics (only for API clients)
        if client:
            try:
                response_time_ms = (time.time() - start_time) * 1000
                background_tasks.add_task(
                    track_api_usage_background,
                    client_id=str(client.id),
                    endpoint="/api/v1/documents/upload",
                    method=request.method,
                    query_type="document_upload",
                    status_code=status_code,
                    response_time_ms=response_time_ms,
                    rows_affected=0,
                    data_size_bytes=data_size_bytes,
                    error_message=error_message,
                    user_agent=request.headers.get("user-agent"),
                    ip_address=request.client.host if request.client else None,
                    request_id=getattr(request.state, "request_id", None),
                )
            except Exception as e:
                logger.error(f"Failed to schedule analytics for document upload: {str(e)}")


@router.get("", response_model=List[DocumentInfo])
async def list_documents(
    http_request: Request,
    session_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    List all documents in a session.
    
    - Returns document metadata
    - Ordered by upload date (newest first)
    """
    start_time = time.time()
    status_code = 200
    error_message = None
    docs = []
    session_service = SessionService(db)
    access_policy = AccessPolicyService(db)
    
    try:
        session = await session_service.get_session(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")

        if auth.is_internal_user():
            allowed = await access_policy.can_read_dataset(str(auth.user.id), str(session.dataset_id) if session.dataset_id else None)
            if not allowed:
                raise HTTPException(status_code=403, detail="Dataset access denied")
        elif auth.is_api_client() and str(session.client_id) != str(auth.client.id):
            raise HTTPException(status_code=403, detail="Session does not belong to this API client")

        query = (
            select(Document)
            .where(Document.session_id == session_id)
            .order_by(Document.created_at.desc())
        )
        result = await db.execute(query)
        docs = result.scalars().all()
        
        logger.debug(f"Listed {len(docs)} documents for session {session_id}")
        
        return [
            DocumentInfo(
                id=str(d.id),
                filename=d.filename,
                chunk_count=d.chunk_count or 0
            )
            for d in docs
        ]
    except Exception as e:
        status_code = 500
        error_message = str(e)
        logger.error(f"Error listing documents: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to list documents")
    finally:
        # Track analytics
        try:
            response_time_ms = (time.time() - start_time) * 1000
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/documents",
                method=http_request.method,
                query_type="document_list",
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=len(docs),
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


@router.delete("/{document_id}")
async def delete_document(
    http_request: Request,
    document_id: str,
    session_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth),
):
    """
    Delete a document and its embeddings.
    
    - Removes from database
    - Deletes file from disk
    - Cleans up all chunks and embeddings
    """
    start_time = time.time()
    status_code = 200
    error_message = None
    session_service = SessionService(db)
    access_policy = AccessPolicyService(db)
    
    try:
        session = await session_service.get_session(session_id)
        if not session:
            raise ResourceNotFoundError("Session", session_id)

        if auth.is_internal_user():
            allowed = await access_policy.can_write_dataset(str(auth.user.id), str(session.dataset_id) if session.dataset_id else None)
            if not allowed:
                raise HTTPException(status_code=403, detail="Dataset access denied")
        elif auth.is_api_client() and str(session.client_id) != str(auth.client.id):
            raise HTTPException(status_code=403, detail="Session does not belong to this API client")

        rag_service = RAGService(db_session=db)
        deleted = await rag_service.delete_document(document_id=document_id, session_id=session_id)
        
        if not deleted:
            raise ResourceNotFoundError("Document", document_id)
        
        logger.info(f"Deleted document {document_id}")
        
        return {"success": True, "message": "Document deleted successfully"}
    
    except ResourceNotFoundError as e:
        status_code = 404
        error_message = str(e)
        raise HTTPException(status_code=404, detail=str(e))
    except DatabaseError as e:
        status_code = 500
        error_message = str(e)
        logger.error(f"Database error in delete: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        status_code = 500
        error_message = str(e)
        logger.error(f"Error deleting document: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to delete document")
    finally:
        # Track analytics
        try:
            response_time_ms = (time.time() - start_time) * 1000
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/documents/{document_id}",
                method=http_request.method,
                query_type="document_delete",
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


@router.post("/ask", response_model=DocumentQAResponse)
async def ask_document(
    http_request: Request,
    request: DocumentQuestion,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    auth: AuthContext = Depends(get_hybrid_auth)
):
    """
    Ask a question about uploaded documents.
    
    **Authentication Required**: Session cookie (internal users) or X-Client-Token header (API users)
    
    Process:
    - Auto-generates session if not provided
    - Validates question
    - Generates embedding for question
    - Retrieves similar chunks using vector similarity
    - Generates answer using LLM with retrieved context
    - Tracks API usage analytics
    - Returns answer with source documents and confidence scores
    """
    start_time = time.time()
    result = {"success": False}
    error_message = None
    status_code = 500
    answer_length = 0
    
    # Get client for analytics (API users) or None (internal users)
    client = auth.client if auth.is_api_client() else None
    
    session_service = SessionService(db)
    access_policy = AccessPolicyService(db)
    dataset_service = DatasetService(db)
    
    try:
        # Auto-create session if not provided or invalid
        session_id = None
        session_dataset_id = None
        
        if request.session_id:
            try:
                # Validate UUID format
                UUID(request.session_id)
                session = await session_service.get_session(request.session_id)
                if session:
                    if auth.is_internal_user():
                        allowed = await access_policy.can_read_dataset(str(auth.user.id), str(session.dataset_id) if session.dataset_id else None)
                        if not allowed:
                            raise ValidationError("You are not allowed to query this dataset")
                    elif auth.is_api_client() and str(session.client_id) != str(auth.client.id):
                        raise ValidationError("Session does not belong to this API client")

                    session_id = request.session_id
                    session_dataset_id = str(session.dataset_id) if session.dataset_id else None
                else:
                    logger.warning(f"Session not found: {request.session_id}, auto-creating new one")
            except ValueError as e:
                logger.warning(f"Invalid session_id format: {request.session_id}, auto-creating new one: {str(e)}")
        
        # Auto-create if not provided or invalid
        if not session_id:
            user_id = auth.get_user_id() if auth.is_internal_user() else None
            client_id = auth.get_client_id() if auth.is_api_client() else None

            if auth.is_internal_user():
                readable_dataset_ids = await access_policy.list_user_dataset_ids(str(auth.user.id))
                if not readable_dataset_ids:
                    raise ValidationError("No readable dataset assigned. Ask admin to grant dataset access.")
                session_dataset_id = readable_dataset_ids[0]
            else:
                default_dataset = await dataset_service.ensure_client_default_dataset(auth.client)
                session_dataset_id = str(default_dataset.id)

            session = await session_service.create_session(
                mode="document",
                title="Document Session",
                user_id=user_id,
                client_id=client_id,
                dataset_id=session_dataset_id,
            )
            session_id = str(session.id)
            logger.info(f"Auto-created session: {session_id}")

        # Validate question
        if not request.question.strip():
            raise ValidationError("Question cannot be empty")

        if len(request.question) > settings.MAX_QUESTION_LENGTH:
            raise ValidationError(f"Question too long (max {settings.MAX_QUESTION_LENGTH} characters)")

        # Save user question
        await session_service.save_message(
            session_id=session_id,
            role="user",
            mode="document",
            content=request.question,
        )

        # Generate embedding for question
        try:
            embedding_service = EmbeddingService()
            query_embedding = await embedding_service.generate_embedding(request.question)
        except EmbeddingError as e:
            logger.error(f"Embedding generation failed for question: {str(e)}")
            error_message = str(e)
            status_code = 503
            raise

        # Use RAG to answer
        try:
            rag_service = RAGService(db_session=db)
            result = await rag_service.answer_question(
                request.question,
                query_embedding,
                session_id=session_id,
                document_id=request.document_id,
            )

            if not result.get("success"):
                await session_service.save_message(
                    session_id=session_id,
                    role="assistant",
                    mode="document",
                    content=result.get("error", "Failed to answer question"),
                    metadata_json=jsonable_encoder(result),
                )
                error_message = result.get("error", "Failed to answer question")
                status_code = 500
                return DocumentQAResponse(
                    success=False,
                    error=result.get("error", "Failed to answer question"),
                )

            # Optionally attempt to generate a chart from document tables when requested
            chart_cfg = None
            if request.chart:
                try:
                    chunks_for_tables = result.get("chunks") or []
                    # Look for a simple pipe-separated table in the first few chunks
                    table_lines = None
                    for ch in chunks_for_tables:
                        text = ch.get("text") or ""
                        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
                        # Find contiguous block of lines that look like a table (contain at least one '|')
                        block = []
                        for ln in lines:
                            if '|' in ln and len(ln.split('|')) >= 2:
                                block.append(ln)
                            else:
                                if block:
                                    break
                        if block and len(block) >= 2:
                            table_lines = block
                            break

                    if table_lines:
                        # First line as header or infer columns
                        header = [h.strip() for h in table_lines[0].split('|') if h.strip()]
                        if not header:
                            # fallback to generic column names
                            col_count = len([c for c in table_lines[1].split('|') if c.strip()])
                            header = [f"col_{i+1}" for i in range(col_count)]

                        _unit_multipliers = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000, "t": 1_000_000_000_000}

                        def _clean_numeric_cell(c: str) -> str:
                            match = re.match(r'^\$?-?([\d,]+\.?\d*)\s*([kmbtKMBT])?%?$', c)
                            if not match or not any(ch.isdigit() for ch in c):
                                return c
                            number_part, unit = match.group(1), match.group(2)
                            try:
                                number = float(number_part.replace(',', ''))
                            except ValueError:
                                return c
                            if unit:
                                number *= _unit_multipliers[unit.lower()]
                            return str(int(number)) if number == int(number) else str(number)

                        rows = []
                        # Sample up to 100 rows rather than 5 — a 5-row cap was
                        # discarding most of a table's data before it ever
                        # reached the chart.
                        for ln in table_lines[1:101]:
                            raw_cells = [c.strip() for c in ln.split('|')]
                            # Normalize numeric cells with unit suffixes (26.85T,
                            # 600M, 3.2B) into plain numbers. A table spanning
                            # trillions down to millions mixes abbreviated units
                            # per row — without conversion, only plain-digit
                            # rows parse as numbers and every abbreviated one
                            # silently becomes 0 on the chart.
                            cells = [_clean_numeric_cell(c) for c in raw_cells]
                            if len(cells) < len(header):
                                # pad cells
                                cells += [""] * (len(header) - len(cells))
                            row = {header[i]: cells[i] for i in range(min(len(header), len(cells)))}
                            rows.append(row)

                        if rows and header:
                            from app.services.sql_service import SQLService
                            sql_svc = SQLService(db_session=db)
                            chart_cfg = await sql_svc.generate_chart_config(
                                user_query=request.question,
                                columns=header,
                                rows=rows,
                            )
                            if chart_cfg:
                                chart_cfg["rows"] = rows
                                chart_cfg["columns"] = header
                except Exception as _chart_err:
                    logger.warning(f"Chart extraction/generation failed for document mode: {_chart_err}")

            # Save assistant response
            answer_text = result.get("answer") or ""
            answer_length = len(answer_text)
            metadata = jsonable_encoder(result)
            if chart_cfg:
                metadata["chart"] = chart_cfg

            await session_service.save_message(
                session_id=session_id,
                role="assistant",
                mode="document",
                content=answer_text,
                metadata_json=metadata,
            )

            logger.info(f"Generated answer using {result.get('retrieved_chunks')} chunks")
            
            status_code = 200

            return DocumentQAResponse(
                success=True,
                session_id=session_id,
                answer=answer_text,
                sources=result.get("sources"),
                retrieved_chunks=result.get("retrieved_chunks"),
                confidence_scores=result.get("confidence_scores"),
                chart=chart_cfg,
                model=settings.OLLAMA_MODEL_NAME,
            )

        except DatabaseError as e:
            logger.error(f"Database error in Q&A: {str(e)}")
            error_message = str(e)
            status_code = 500
            await session_service.save_message(
                session_id=session_id,
                role="assistant",
                mode="document",
                content=str(e),
            )
            return DocumentQAResponse(success=False, session_id=session_id, error=str(e))

    except ValidationError as e:
        logger.warning(f"Validation error in Q&A: {str(e)}")
        error_message = str(e)
        status_code = 422
        return DocumentQAResponse(success=False, error=str(e))
    
    except ResourceNotFoundError as e:
        logger.warning(f"Resource not found in Q&A: {str(e)}")
        error_message = str(e)
        status_code = 404
        return DocumentQAResponse(success=False, error=str(e))
    
    except EmbeddingError as e:
        logger.error(f"Embedding error in Q&A: {str(e)}")
        error_message = str(e)
        status_code = 503
        return DocumentQAResponse(success=False, error=str(e))
    
    except Exception as e:
        logger.error(f"Unexpected error in document Q&A: {str(e)}")
        error_message = str(e)
        status_code = 500
        return DocumentQAResponse(success=False, error="Question processing failed")
    
    finally:
        # Track analytics (only for API clients)
        if client:
            try:
                response_time_ms = (time.time() - start_time) * 1000
                background_tasks.add_task(
                    track_api_usage_background,
                    client_id=str(client.id),
                    endpoint="/api/v1/documents/ask",
                    method=http_request.method,
                    query_type="document_qa",
                    status_code=status_code,
                    response_time_ms=response_time_ms,
                    rows_affected=0,
                    data_size_bytes=answer_length,
                    error_message=error_message,
                    user_agent=http_request.headers.get("user-agent"),
                    ip_address=http_request.client.host if http_request.client else None,
                    request_id=getattr(http_request.state, "request_id", None),
                )
            except Exception as e:
                logger.error(f"Failed to schedule analytics for document Q&A: {str(e)}")
