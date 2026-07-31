"""RAG (Retrieval Augmented Generation) service for document Q&A."""
import logging
import os
from typing import Any, Dict, List, Optional

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker

from app.core.config import settings
from app.models.document import Document, DocumentChunk
from app.services.ollama_service import OllamaService
from app.services.system_prompt_service import SystemPromptService
from app.utils.prompts import DOCUMENT_QA_PROMPT
from app.utils.errors import DatabaseError, LLMError

logger = logging.getLogger(__name__)


class RAGService:
    """Retrieval Augmented Generation for document Q&A with optimizations."""
    
    _engine = None
    _session_factory = None

    def __init__(self, db_session: Optional[AsyncSession] = None):
        self.ollama = OllamaService()
        self.db_session = db_session

        # Use singleton async engine
        if RAGService._engine is None:
            RAGService._engine = self._create_engine()
        
        if RAGService._session_factory is None:
            RAGService._session_factory = async_sessionmaker(
                bind=RAGService._engine,
                class_=AsyncSession,
                expire_on_commit=False
            )
        
        self.engine = RAGService._engine
        self.SessionLocal = RAGService._session_factory
        self.retrieval_k = settings.RETRIEVAL_K
        self.similarity_threshold = settings.SIMILARITY_THRESHOLD

    @staticmethod
    def _create_engine():
        """Create async database engine with pooling."""
        # Convert URL to async driver
        url = settings.DATABASE_URL
        if "postgresql://" in url:
            url = url.replace("postgresql://", "postgresql+asyncpg://")
        elif "postgresql+psycopg2://" in url:
            url = url.replace("postgresql+psycopg2://", "postgresql+asyncpg://")
        elif "sqlite:///" in url:
            url = url.replace("sqlite:///", "sqlite+aiosqlite:///")
        
        connect_args = {}
        if "sqlite" in url:
            connect_args = {"check_same_thread": False, "timeout": settings.CONNECTION_TIMEOUT_SQLITE}
        elif "asyncpg" in url:
            connect_args = {"timeout": settings.CONNECTION_TIMEOUT_POSTGRES, "command_timeout": settings.COMMAND_TIMEOUT_POSTGRES}
        
        engine = create_async_engine(
            url,
            pool_size=settings.DATABASE_POOL_SIZE,
            max_overflow=settings.DATABASE_MAX_OVERFLOW,
            pool_timeout=settings.DATABASE_POOL_TIMEOUT,
            pool_recycle=settings.DATABASE_POOL_RECYCLE,
            echo=False,
            connect_args=connect_args,
        )
        return engine

    async def retrieve_similar_chunks(
        self,
        query_embedding: List[float],
        session_id: str,
        top_k: Optional[int] = None,
        threshold: Optional[float] = None,
        document_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Retrieve top-K similar chunks using pgvector similarity search.
        
        Args:
            query_embedding: Query embedding vector
            session_id: Session ID to filter documents
            top_k: Number of chunks to retrieve
            threshold: Similarity threshold
            document_id: Optional document ID to search within
            
        Returns:
            List of similar chunks with metadata
        """
        async with self.SessionLocal() as session:
            try:
                if not query_embedding:
                    logger.warning("Empty query embedding provided")
                    return []
                
                # Build async query with select()
                query = (
                    select(
                        DocumentChunk.id,
                        DocumentChunk.text,
                        DocumentChunk.document_id,
                        Document.filename,
                        (1 - (DocumentChunk.embedding.cosine_distance(query_embedding))).label("similarity"),
                    )
                    .join(Document, DocumentChunk.document_id == Document.id)
                    .where(Document.session_id == session_id)
                )

                if document_id:
                    query = query.where(DocumentChunk.document_id == document_id)

                # Order by similarity and limit results
                query = query.order_by(DocumentChunk.embedding.cosine_distance(query_embedding))
                query = query.limit(top_k or self.retrieval_k)

                result = await session.execute(query)
                rows = result.fetchall()
                
                min_score = settings.SIMILARITY_THRESHOLD if threshold is None else threshold
                results = []
                
                for row in rows:
                    if row.similarity >= min_score:
                        results.append(
                            {
                                "chunk_id": str(row.id),
                                "text": row.text,
                                "document_id": str(row.document_id),
                                "filename": row.filename,
                                "similarity": float(row.similarity),
                            }
                        )

                logger.debug(f"Retrieved {len(results)} similar chunks")
                return results
                
            except Exception as e:
                logger.error(f"Similarity search error: {str(e)}")
                raise DatabaseError(f"Similarity search failed: {str(e)}")

    async def answer_question(
        self,
        question: str,
        query_embedding: List[float],
        session_id: str,
        document_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Answer a question using retrieved document chunks.
        
        Args:
            question: Question to answer
            query_embedding: Embedding of the question
            session_id: Session ID for document filtering
            document_id: Optional document ID to search within
            
        Returns:
            Dict with answer, sources, and metadata
        """
        try:
            chunks = await self.retrieve_similar_chunks(
                query_embedding=query_embedding,
                session_id=session_id,
                document_id=document_id,
            )

            # Fallback: if strict threshold filters out everything, use lower threshold
            if not chunks:
                logger.debug("No chunks found with standard threshold, lowering threshold")
                chunks = await self.retrieve_similar_chunks(
                    query_embedding=query_embedding,
                    session_id=session_id,
                    top_k=max(settings.RAG_FALLBACK_K_MULTIPLIER, self.retrieval_k),
                    threshold=settings.MIN_SIMILARITY_THRESHOLD,
                    document_id=document_id,
                )

            if not chunks:
                logger.info("No relevant documents found for question")
                return {
                    "success": True,
                    "answer": "I could not find relevant information in the uploaded documents to answer your question.",
                    "sources": [],
                    "retrieved_chunks": 0,
                    "confidence_scores": [],
                }

            # Build context from chunks, respecting max context length
            context_parts = []
            for c in chunks:
                chunk_text = f"[{c['filename']}]\n{c['text']}"
                if sum(len(p) for p in context_parts) + len(chunk_text) < settings.MAX_CONTEXT_LENGTH:
                    context_parts.append(chunk_text)
            
            context = "\n\n".join(context_parts)

            # Fetch question prompt template from system_prompts table, fallback to hardcoded
            doc_template = DOCUMENT_QA_PROMPT
            # Fetch system prompt from system_prompts table, with fallback
            system_prompt_text = settings.RAG_FALLBACK_SYSTEM_PROMPT
            
            if self.db_session:
                try:
                    sp_svc = SystemPromptService(self.db_session)
                    
                    # Fetch DOCUMENT_QA question/context template
                    qa_row = await sp_svc.get_by_type(settings.DOC_QA_SYSTEM_PROMPT_TYPE)
                    if qa_row:
                        doc_template = qa_row.prompt_template
                        logger.debug(f"Using {settings.DOC_QA_SYSTEM_PROMPT_TYPE} prompt template from system_prompts table")
                    
                    # Fetch DOCUMENT_QA_SYSTEM_PROMPT for the system prompt
                    sys_row = await sp_svc.get_by_type('DOCUMENT_QA_SYSTEM_PROMPT')
                    if sys_row:
                        system_prompt_text = sys_row.prompt_template
                        logger.debug("Using DOCUMENT_QA_SYSTEM_PROMPT from system_prompts table")
                except Exception as _sp_err:
                    logger.warning(f"Could not load DOCUMENT_QA prompts from DB: {_sp_err}")

            prompt = doc_template.format(question=question, context=context)

            # Generate answer using LLM
            try:
                response = await self.ollama.generate(
                    prompt=prompt,
                    system_prompt=system_prompt_text,
                    temperature=settings.DOC_QA_TEMPERATURE,
                    max_tokens=settings.MAX_TOKENS_RESPONSE  # None = unlimited
                )
            except LLMError as e:
                logger.error(f"LLM error while answering question: {e}")
                return {
                    "success": False,
                    "error": str(e),
                    "answer": None
                }

            result = {
                "success": True,
                "answer": response,
                "sources": list(set([c["filename"] for c in chunks])),
                "retrieved_chunks": len(chunks),
                "confidence_scores": [c["similarity"] for c in chunks],
            }
            # Include limited chunks for downstream features (e.g. table/chart extraction)
            try:
                result["chunks"] = [
                    {"chunk_id": c["chunk_id"], "filename": c["filename"], "text": (c["text"][:4000] + "..." if len(c["text"]) > 4000 else c["text"])}
                    for c in chunks[:20]
                ]
            except Exception:
                result["chunks"] = []
            
            logger.info(f"Generated answer using {len(chunks)} chunks from {len(result['sources'])} sources")
            return result

        except DatabaseError as e:
            logger.error(f"Database error in Q&A: {e}")
            return {"success": False, "error": str(e), "answer": None}
        except Exception as e:
            logger.error(f"Question answering error: {str(e)}")
            return {"success": False, "error": str(e), "answer": None}

    async def store_chunks(self, document_id: str, chunks: List[str], embeddings: List[List[float]]) -> bool:
        """
        Store document chunks and their embeddings in database.
        
        Args:
            document_id: Document ID
            chunks: List of text chunks
            embeddings: List of embedding vectors
            
        Returns:
            True if successful
        """
        if len(chunks) != len(embeddings):
            raise ValueError("Number of chunks and embeddings must match")
        
        async with self.SessionLocal() as session:
            try:
                for idx, (chunk_text, embedding) in enumerate(zip(chunks, embeddings)):
                    doc_chunk = DocumentChunk(
                        document_id=document_id,
                        chunk_index=idx,
                        text=chunk_text,
                        embedding=embedding,
                        chunk_length=len(chunk_text),
                    )
                    session.add(doc_chunk)

                await session.commit()
                logger.info(f"Stored {len(chunks)} chunks for document {document_id}")
                return True
                
            except Exception as e:
                await session.rollback()
                logger.error(f"Error storing chunks: {str(e)}")
                raise DatabaseError(f"Failed to store chunks: {str(e)}")

    async def save_document_metadata(
        self,
        session_id: str,
        filename: str,
        file_type: str,
        file_path: str,
        file_size: int,
        chunk_count: int,
        dataset_id: Optional[str] = None,
        uploaded_by_user_id: Optional[str] = None,
        uploaded_by_client_id: Optional[str] = None,
    ) -> str:
        """
        Save document metadata to database.
        
        Args:
            session_id: Session ID
            filename: Original filename
            file_type: File type (pdf, txt, docx)
            file_path: Path where file is stored
            file_size: File size in bytes
            chunk_count: Number of chunks
            
        Returns:
            Document ID
        """
        async with self.SessionLocal() as session:
            try:
                document = Document(
                    session_id=session_id,
                    filename=filename,
                    file_type=file_type,
                    file_path=file_path,
                    file_size=file_size,
                    chunk_count=chunk_count,
                    dataset_id=dataset_id,
                    uploaded_by_user_id=uploaded_by_user_id,
                    uploaded_by_client_id=uploaded_by_client_id,
                )
                session.add(document)
                await session.commit()
                await session.refresh(document)
                doc_id = str(document.id)
                logger.info(f"Saved document metadata: {doc_id} ({filename})")
                return doc_id
                
            except Exception as e:
                await session.rollback()
                logger.error(f"Error saving document metadata: {str(e)}")
                raise DatabaseError(f"Failed to save document metadata: {str(e)}")

    async def delete_document(self, document_id: str, session_id: str) -> bool:
        """
        Delete document and its chunks from DB, and remove stored file.
        
        Args:
            document_id: Document ID to delete
            session_id: Session ID for verification
            
        Returns:
            True if successful, False if not found
        """
        async with self.SessionLocal() as session:
            try:
                query = select(Document).where(
                    Document.id == document_id,
                    Document.session_id == session_id
                )
                result = await session.execute(query)
                document = result.scalar_one_or_none()
                
                if not document:
                    logger.warning(f"Document not found: {document_id}")
                    return False

                file_path = document.file_path
                await session.delete(document)
                await session.commit()

                # Remove file from disk
                if file_path and os.path.exists(file_path):
                    try:
                        os.remove(file_path)
                        logger.info(f"Deleted file: {file_path}")
                    except OSError as e:
                        logger.warning(f"Failed to remove file from disk: {file_path} - {str(e)}")
                
                logger.info(f"Deleted document: {document_id}")
                return True
                
            except Exception as e:
                await session.rollback()
                logger.error(f"Error deleting document: {str(e)}")
                raise DatabaseError(f"Failed to delete document: {str(e)}")
