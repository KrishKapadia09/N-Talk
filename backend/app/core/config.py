from pydantic_settings import BaseSettings
from pydantic import ConfigDict, model_validator
from typing import List, Optional
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE_PATH = BACKEND_DIR / ".env"

# Always load backend/.env, regardless of where uvicorn is started from.
load_dotenv(dotenv_path=ENV_FILE_PATH)

class Settings(BaseSettings):
    model_config = ConfigDict(
        env_file=str(ENV_FILE_PATH),
        case_sensitive=True,
        extra="ignore"
    )
    # API Settings
    API_TITLE: str = "n-Talk API"
    API_VERSION: str = "1.0.0"
    PROJECT_NAME: str = "ntalk"
    API_PREFIX: str = "/ntalk/api/v1"
    
    # Ollama Configuration
    OLLAMA_BASE_URL: str = "http://ollama:11434" # Set via environment variable
    OLLAMA_API_KEY: str = "local"  # Set via environment variable
    OLLAMA_MODEL_NAME: str = "qwen2.5:7b-instruct"
    EMBEDDING_MODEL_NAME: str = "nomic-embed-text"  # For document embeddings (768-dim)
    OLLAMA_TIMEOUT: int = 300  # 5 minutes for LLM requests
    EMBEDDING_TIMEOUT: int = 300  # 5 minutes for embedding requests
    OLLAMA_NUM_CTX: int = 16384
    
    # Database Configuration
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@db:5432/postgres" # Set via environment variable
    DATABASE_POOL_SIZE: int = 10
    DATABASE_MAX_OVERFLOW: int = 20
    DATABASE_POOL_TIMEOUT: int = 30
    DATABASE_POOL_RECYCLE: int = 1800
    # Database Connection Timeouts (in seconds)
    CONNECTION_TIMEOUT_SQLITE: int = 30  # SQLite connection timeout
    CONNECTION_TIMEOUT_POSTGRES: int = 10  # PostgreSQL connection timeout
    COMMAND_TIMEOUT_POSTGRES: int = 30  # PostgreSQL command timeout
    POOL_RECYCLE_SECONDS: int = 1800  # Connection recycle time (30 minutes)
    
    # Security
    # Note: CORS is now configured with regex pattern for any private network IP
    ALLOWED_ORIGINS: List[str] = []  # Not used - using allow_origin_regex in main.py

    
    # SQL Security
    MAX_SQL_ROWS: int = 1000
    MAX_UI_ROWS: int = 100
    SQL_TIMEOUT: int = 30  # Increased from 10
    MAX_QUERY_LENGTH: int = 5000
    
    # File Upload
    UPLOAD_DIR: str = str(BACKEND_DIR / "data" / "documents")
    MAX_UPLOAD_SIZE: int = 50 * 1024 * 1024  # 50MB
    ALLOWED_EXTENSIONS: List[str] = [".pdf", ".txt", ".docx"]
    
    # Document Processing - Chunking parameters
    CHUNK_SIZE: int = 1500  # Increased from 750 - keeps dates + context together
    CHUNK_OVERLAP: int = 400  # Increased from 200 - better context continuity at boundaries
    MIN_CHUNK_SIZE: int = 100  # Increased from 50
    
    # RAG Configuration
    RETRIEVAL_K: int = 50  # Increased from 30 - get more candidate chunks
    SIMILARITY_THRESHOLD: float = 0.2  # Lowered from 0.3 - be more permissive for date matching
    MIN_SIMILARITY_THRESHOLD: float = 0.15  # Lowered from 0.2 - accept lower similarity for sparse content
    MAX_CONTEXT_LENGTH: int = 10000
    MAX_TOKENS_RESPONSE: Optional[int] = None  # Unlimited for document Q&A responses
    MAX_TOKENS_CHAT: Optional[int] = None  # Unlimited for general chat responses
    
    # Conversation Memory Configuration
    MAX_CONTEXT_MESSAGES: int = 10  # Number of previous messages to include in chat context
    DOC_QA_TEMPERATURE: float = 0.3  # Temperature for document Q&A responses (lower = more focused)
    DOC_QA_SYSTEM_PROMPT_TYPE: str = "DOCUMENT_QA"  # Type key in system_prompts table
    CHAT_TEMPERATURE: float = 0.7  # Temperature for chat responses
    CHAT_SYSTEM_PROMPT_TYPE: str = "CHAT"  # Type key in system_prompts table
    SQL_TEMPERATURE: float = 0.2  # Temperature for SQL generation (lower = more consistent)
    CHART_CONFIG_TEMPERATURE: float = 0.1  # Temperature for chart config generation
    MAX_TOKENS_SQL: int = 2048  # Max tokens for SQL generation
    MAX_TOKENS_CHART_CONFIG: int = 1024  # Max tokens for chart config generation
    
    # SQL Service Configuration
    SQL_POOL_SIZE: int = 5  # Connection pool size for SQL queries
    SQL_MAX_OVERFLOW: int = 10  # Max overflow connections
    SQL_POOL_TIMEOUT: int = 30  # Timeout for pool connection
    MAX_CONCURRENT_EMBEDDING_REQUESTS: int = 10  # Increased for better throughput
    EMBEDDING_BATCH_SIZE: int = 20
    EMBEDDING_CACHE_MAX_ITEMS: int = 5000  # In-memory cache size for repeated chunk embeddings
    
    # Retry Configuration
    RETRY_ATTEMPTS: int = 3  # Maximum retry attempts for API calls
    RETRY_MULTIPLIER: int = 1  # Exponential backoff multiplier
    RETRY_MIN_WAIT: int = 2  # Minimum wait time in seconds
    RETRY_MAX_WAIT: int = 10  # Maximum wait time in seconds
    
    # RAG Fallback Configuration
    RAG_FALLBACK_K_MULTIPLIER: int = 5  # Increased from 3 - better fallback retrieval diversity
    RAG_FALLBACK_SYSTEM_PROMPT: str = "You are a helpful assistant answering questions based on provided document excerpts. Be accurate and concise."
    CHART_CONFIG_FALLBACK_SYSTEM_PROMPT: str = "You are a JSON generator. Output ONLY a valid JSON object. Never include markdown, explanations, or text outside the JSON."
    
    # Request validation
    MAX_MESSAGE_LENGTH: int = 100000
    MAX_QUESTION_LENGTH: int = 5000
    
    # OCR Configuration
    ENABLE_OCR: bool = True  # Enable OCR for scanned PDFs
    TESSERACT_PATH: Optional[str] = None  # Path to tesseract executable (auto-detect if None)
    OCR_LANGUAGE: str = "eng"  # Tesseract language code
    OCR_DPI: int = 300  # DPI for PDF to image conversion (higher = better quality, slower)
    OCR_WORKERS: int = 4  # Number of parallel workers for OCR
    OCR_MIN_TEXT_LENGTH: int = 100  # Minimum characters to consider standard extraction successful
    
    # Embedding Configuration
    EMBEDDING_DIMENSIONS: int = 768  # Dimension of embeddings from nomic-embed-text model

    @model_validator(mode="after")
    def normalize_paths(self):
        """Normalize relative configured paths against backend root."""
        upload_path = Path(self.UPLOAD_DIR)
        if not upload_path.is_absolute():
            self.UPLOAD_DIR = str((BACKEND_DIR / upload_path).resolve())
        return self
    
    # Session & Authentication Configuration
    SESSION_TTL_HOURS: int = 24  # Session time-to-live in hours

    # JWT Authentication
    JWT_SECRET: str = "CHANGE-ME-use-a-strong-random-secret-in-production"  # Override via .env
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours

    # Idle timeout for internal-user browser sessions specifically (not
    # API-client bearer tokens, which still use JWT_ACCESS_TOKEN_EXPIRE_MINUTES
    # above). The session cookie is reissued with a fresh 30-minute expiry
    # on every /auth/touch call the frontend makes on user activity — so a
    # session that's actually in use never expires, but one left idle in a
    # background tab logs out after this many minutes of no activity.
    IDLE_SESSION_TIMEOUT_MINUTES: int = 30
    
    # DB URL Encryption (separate from JWT_SECRET for secure key rotation)
    ENCRYPTION_KEY: str = ""  # Override via .env
    
    # Server Configuration
    SERVER_HOST: str = "0.0.0.0"
    SERVER_PORT: int = 8000
    CORS_CACHE_MAX_AGE: int = 3600  # CORS max age in seconds (1 hour)
    
    # Logging
    LOG_LEVEL: str = "INFO"
    STRUCTURED_LOGGING: bool = True
    
    # Environment
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    
    # Performance
    ENABLE_QUERY_OPTIMIZATION: bool = True
    PREFETCH_EMBEDDINGS: bool = True


settings = Settings()
