"""Service for document processing and embeddings."""
import logging
import hashlib
import re
from typing import List, Dict, Any
from pathlib import Path
import pdfplumber
import aiohttp
import asyncio
from concurrent.futures import ThreadPoolExecutor
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
)

from app.core.config import settings
from app.utils.errors import EmbeddingError
from app.services.ocr_service import HybridDocumentExtractor

logger = logging.getLogger(__name__)


class EmbeddingService:
    """Generate embeddings using Ollama with caching and retry logic."""
    
    _embedding_cache: Dict[str, List[float]] = {}
    
    def __init__(self):
        self.base_url = settings.OLLAMA_BASE_URL
        self.api_key = settings.OLLAMA_API_KEY
        self.model = settings.EMBEDDING_MODEL_NAME
        self.max_concurrent_requests = settings.MAX_CONCURRENT_EMBEDDING_REQUESTS
        self.semaphore = asyncio.Semaphore(self.max_concurrent_requests)
        self.timeout = settings.EMBEDDING_TIMEOUT
        self.max_cache_items = getattr(settings, "EMBEDDING_CACHE_MAX_ITEMS", 5000)
        self._embedding_cache = EmbeddingService._embedding_cache
    
    @staticmethod
    def _cache_key(text: str) -> str:
        """Build a stable cache key for text embeddings."""
        normalized = " ".join(text.split())
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    
    @retry(
        stop=stop_after_attempt(settings.RETRY_ATTEMPTS),
        wait=wait_exponential(multiplier=settings.RETRY_MULTIPLIER, min=settings.RETRY_MIN_WAIT, max=settings.RETRY_MAX_WAIT),
        retry=retry_if_exception_type(aiohttp.ClientError),
    )
    async def generate_embedding(self, text: str) -> List[float]:
        """
        Generate embedding for text using Ollama with retry logic and concurrency control.
        
        Args:
            text: Text to embed
            
        Returns:
            Embedding vector (768 dimensions)
            
        Raises:
            EmbeddingError: If embedding generation fails
        """
        if not text or not text.strip():
            raise ValueError("Text cannot be empty")
        
        key = self._cache_key(text)
        cached = self._embedding_cache.get(key)
        if cached is not None:
            return cached
        
        async with self.semaphore:  # Limit concurrent requests
            headers = {
                'Authorization': f'Bearer {self.api_key}',
                'Content-Type': 'application/json'
            }
            
            payload = {
                "model": self.model,
                "input": text
            }
            
            url = f"{self.base_url.rstrip('/')}/api/embed"
            
            logger.debug(f"Embedding request - Model: {self.model}, Text length: {len(text)}")
            
            try:
                from app.utils.http_client import get_http_session
                session = get_http_session()
                async with session.post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=self.timeout)
                ) as response:
                    if response.status != 200:
                        error_text = await response.text()
                        logger.error(f"Ollama embed API error ({response.status}): {error_text}")
                        raise EmbeddingError(f"API returned status {response.status}: {error_text}")
                    
                    try:
                        result = await response.json()
                    except Exception as e:
                        logger.error(f"Failed to parse embedding response: {str(e)}")
                        raise EmbeddingError(f"Invalid response format: {str(e)}")
                    
                    # Handle different possible response formats
                    embedding = result.get('embedding') or result.get('embeddings')
                    
                    if embedding:
                        if isinstance(embedding, list):
                            # If embedding is a list of lists, extract the first one
                            if embedding and isinstance(embedding[0], list):
                                embedding = embedding[0]
                            
                            if len(self._embedding_cache) >= self.max_cache_items:
                                # Evict oldest inserted item to keep memory bounded.
                                self._embedding_cache.pop(next(iter(self._embedding_cache)))
                            self._embedding_cache[key] = embedding
                            return embedding
                        else:
                            raise EmbeddingError(f"Invalid embedding type: {type(embedding)}")
                    else:
                        raise EmbeddingError(f"No embedding in response. Check model name and API key.")

                            
            except aiohttp.ClientConnectionError as e:
                logger.error(f"Cannot connect to Ollama at {self.base_url}: {str(e)}")
                raise EmbeddingError(f"Cannot connect to Ollama service")
            except asyncio.TimeoutError as e:
                logger.error(f"Embedding request timeout: {str(e)}")
                raise EmbeddingError(f"Request timeout")
            except EmbeddingError:
                raise
            except Exception as e:
                logger.error(f"Embedding generation error: {str(e)}")
                raise EmbeddingError(f"Generation failed: {str(e)}")
    
    async def generate_embeddings_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts concurrently with fallback handling.
        
        Args:
            texts: List of texts to embed
            
        Returns:
            List of embedding vectors
        """
        logger.info(f"Generating embeddings for {len(texts)} texts")

        # Deduplicate identical chunks to reduce embedding requests for large docs.
        unique_texts = list(dict.fromkeys(texts))
        logger.info(f"Unique chunks for embedding: {len(unique_texts)}")

        tasks = [self.generate_embedding(text) for text in unique_texts]
        unique_embeddings = await asyncio.gather(*tasks, return_exceptions=True)

        text_to_embedding: Dict[str, List[float]] = {}
        failed_count = 0
        for idx, embedding in enumerate(unique_embeddings):
            if isinstance(embedding, Exception):
                logger.warning(f"Failed to embed unique text {idx}: {str(embedding)}")
                failed_count += 1
                text_to_embedding[unique_texts[idx]] = [0.0] * settings.EMBEDDING_DIMENSIONS
            else:
                text_to_embedding[unique_texts[idx]] = embedding

        if failed_count > 0:
            logger.warning(f"Failed to embed {failed_count}/{len(unique_texts)} unique texts")

        return [text_to_embedding[text] for text in texts]


class DocumentProcessor:
    """Extract and chunk documents."""
    
    def __init__(self, settings=None):
        self.chunk_size = settings.CHUNK_SIZE if settings else 1500
        self.chunk_overlap = settings.CHUNK_OVERLAP if settings else 400
        self.chunk_size = max(200, self.chunk_size)
        self.chunk_overlap = max(0, min(self.chunk_overlap, self.chunk_size - 1))
        
        # Initialize hybrid extractor with optional settings
        if settings and hasattr(settings, 'TESSERACT_PATH'):
            self.hybrid_extractor = HybridDocumentExtractor(tesseract_path=settings.TESSERACT_PATH)
        else:
            self.hybrid_extractor = HybridDocumentExtractor()
    
    @staticmethod
    def extract_text_from_pdf(file_path: str) -> str:
        """Extract text from PDF file using pdfplumber for better table and formatting support."""
        text = []
        try:
            with pdfplumber.open(file_path) as pdf:
                for page_num, page in enumerate(pdf.pages):
                    # Add page marker for debugging
                    text.append(f"\n[PAGE {page_num + 1}]\n")
                    
                    # Extract body text
                    page_text = page.extract_text()
                    if page_text:
                        text.append(page_text)
                    
                    # Extract tables (critical for tender documents with dates, schedules, amounts)
                    tables = page.extract_tables()
                    if tables:
                        text.append(f"\n[TABLES ON PAGE {page_num + 1}]")
                        for table_idx, table in enumerate(tables):
                            text.append(f"[Table {table_idx + 1}]")
                            for row_idx, row in enumerate(table):
                                # Convert each cell to string, handle None values from empty cells
                                row_str = " | ".join(
                                    str(cell).strip() if cell else ""
                                    for cell in row
                                )
                                if row_str.strip():
                                    text.append(row_str)
                            text.append("")  # Blank line between tables
            
            result = "\n".join(text)
            logger.info(f"Extracted {len(result)} chars from PDF using pdfplumber (includes tables and text)")
            return result
            
        except Exception as e:
            logger.error(f"PDF extraction error with pdfplumber: {str(e)}")
            raise
    
    @staticmethod
    def extract_text_from_txt(file_path: str) -> str:
        """Extract text from TXT file."""
        try:
            with open(file_path, 'r', encoding='utf-8') as file:
                return file.read()
        except Exception as e:
            logger.error(f"TXT extraction error: {str(e)}")
            raise
    
    @classmethod
    def extract_text(cls, file_path: str, file_type: str) -> str:
        """Extract text from document based on file type."""
        if file_type.lower() == 'pdf':
            return cls.extract_text_from_pdf(file_path)
        elif file_type.lower() == 'txt':
            return cls.extract_text_from_txt(file_path)
        else:
            raise ValueError(f"Unsupported file type: {file_type}")
    
    async def extract_text_with_ocr(self, file_path: str, file_type: str, 
                                    use_ocr: bool = True, ocr_lang: str = "eng") -> Dict[str, Any]:
        """
        Extract text from document with optional OCR for scanned PDFs.
        
        This hybrid approach:
        1. First tries standard PDF text extraction (pdfplumber)
        2. If insufficient text is found, supplements with OCR (Tesseract)
        3. Returns both standard and OCR-extracted text
        
        Args:
            file_path: Path to document file
            file_type: Type of file (pdf, txt)
            use_ocr: Whether to use OCR if standard extraction is insufficient
            ocr_lang: Language code for OCR (default: "eng" for English)
        
        Returns:
            Dict with:
                - text: Extracted text (combined if both methods used)
                - extraction_method: "standard" | "ocr" | "hybrid"
                - standard_chars: Character count from standard extraction
                - ocr_chars: Character count from OCR
                - ocr_metadata: Metadata from OCR if used
        """
        if file_type.lower() != 'pdf':
            # For non-PDF files, use standard extraction only
            text = self.extract_text(file_path, file_type)
            return {
                "text": text,
                "extraction_method": "standard",
                "standard_chars": len(text),
                "ocr_chars": 0,
                "ocr_metadata": None
            }
        
        # For PDFs, try standard extraction first
        standard_text = self.extract_text(file_path, "pdf")
        
        # Use hybrid approach if OCR is enabled
        if use_ocr:
            result = await self.hybrid_extractor.extract_with_hybrid_approach(
                file_path,
                standard_text=standard_text,
                use_ocr=True,
                ocr_lang=ocr_lang
            )
            return result
        else:
            return {
                "text": standard_text,
                "extraction_method": "standard",
                "standard_chars": len(standard_text),
                "ocr_chars": 0,
                "ocr_metadata": None
            }
    
    def chunk_text(self, text: str) -> List[str]:
        """Split text into overlapping chunks with paragraph-aware boundaries."""
        if not text or not text.strip():
            return []

        units = [u.strip() for u in re.split(r"\n\s*\n", text) if u and u.strip()]
        if not units:
            units = [text]

        chunks: List[str] = []
        current = ""

        for unit in units:
            remaining_unit = unit
            while remaining_unit:
                separator = "\n\n" if current else ""
                remaining_capacity = self.chunk_size - len(current) - len(separator)

                if remaining_capacity <= 0:
                    if current.strip():
                        chunks.append(current.strip())
                    overlap = current[-self.chunk_overlap:].strip() if self.chunk_overlap > 0 else ""
                    current = overlap
                    continue

                if len(remaining_unit) <= remaining_capacity:
                    current = f"{current}{separator}{remaining_unit}" if current else remaining_unit
                    remaining_unit = ""
                else:
                    piece = remaining_unit[:remaining_capacity]
                    split_candidates = [piece.rfind("\n"), piece.rfind(". "), piece.rfind(" ")]
                    split_at = max(split_candidates)
                    if split_at > int(remaining_capacity * 0.6):
                        piece = piece[:split_at + 1].rstrip()
                        remaining_unit = remaining_unit[split_at + 1:].lstrip()
                    else:
                        remaining_unit = remaining_unit[remaining_capacity:].lstrip()

                    current = f"{current}{separator}{piece}" if current else piece
                    if current.strip():
                        chunks.append(current.strip())
                    overlap = current[-self.chunk_overlap:].strip() if self.chunk_overlap > 0 else ""
                    current = overlap

        if current.strip():
            chunks.append(current.strip())

        # Remove accidental duplicate chunks caused by overlap in repetitive text.
        deduped: List[str] = []
        seen = set()
        for chunk in chunks:
            key = hashlib.sha1(chunk.encode("utf-8")).hexdigest()
            if key not in seen:
                deduped.append(chunk)
                seen.add(key)

        return deduped