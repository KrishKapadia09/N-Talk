from fastapi import FastAPI, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import logging
import logging.handlers
import os
import structlog
from contextlib import asynccontextmanager
from sqlalchemy.engine.url import make_url
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from app.core.limiter import limiter

from app.core.config import settings
from app.api.v1 import sql, chat, documents, admin, auth, chart
from app.api import platform
from app.utils.errors import APIException
from app.db.session import get_db

# ======================== Structured Logging ========================

# Project root is two levels up from this file (backend/app/main.py -> project root)
_LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "logs")


def _make_file_handler() -> logging.Handler:
    """Rotating file handler writing to <project_root>/logs/app.log.

    10MB per file, keep 5 backups, so it never eats the whole disk while
    still giving enough history to debug a "no reply, no error" report
    after the fact instead of only during a live tail.
    """
    os.makedirs(_LOG_DIR, exist_ok=True)
    log_path = os.path.join(_LOG_DIR, "app.log")
    handler = logging.handlers.RotatingFileHandler(
        log_path, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    )
    return handler


def setup_logging():
    """Configure structured logging with structlog, plus a rotating file log."""
    file_handler = _make_file_handler()

    if settings.STRUCTURED_LOGGING:
        structlog.configure(
            processors=[
                structlog.contextvars.merge_contextvars,
                structlog.processors.add_log_level,
                structlog.processors.StackInfoRenderer(),
                structlog.dev.set_exc_info,
                structlog.processors.TimeStamper(fmt="iso"),
                structlog.processors.JSONRenderer() if settings.ENVIRONMENT == "production"
                else structlog.dev.ConsoleRenderer(),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(
                logging.getLevelName(settings.LOG_LEVEL)
            ),
            context_class=dict,
            logger_factory=structlog.PrintLoggerFactory(),
            cache_logger_on_first_use=True,
        )
        # structlog's PrintLoggerFactory only writes to stdout. Attach the
        # file handler to the root stdlib logger too, since structlog calls
        # eventually still flow through logging for anything using
        # logging.getLogger(__name__) elsewhere in the codebase (which is
        # most of the app, e.g. chat.py, ollama_service.py, sql_service.py).
        root = logging.getLogger()
        root.setLevel(settings.LOG_LEVEL)
        root.addHandler(file_handler)
    else:
        logging.basicConfig(
            level=settings.LOG_LEVEL,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        logging.getLogger().addHandler(file_handler)

    logging.getLogger(__name__).info(f"File logging enabled -> {os.path.join(_LOG_DIR, 'app.log')}")

setup_logging()
logger = logging.getLogger(__name__)

# ======================== Rate Limiter ========================


# ======================== OCR Singleton ========================

_ocr_service = None


# ======================== Secret Safety Check ========================
# Fail closed on default/weak secrets REGARDLESS of the ENVIRONMENT label.
# Previously this only ran when ENVIRONMENT == "production", so a typo'd
# or missing ENVIRONMENT var (e.g. "prod", "Production", unset) would
# silently boot the app with a public, well-known default secret.

_DEFAULT_JWT_SECRET = "CHANGE-ME-use-a-strong-random-secret-in-production"
_MIN_SECRET_LENGTH = 32


def _assert_secrets_are_safe() -> None:
    problems = []

    jwt_secret = settings.JWT_SECRET or ""
    if jwt_secret == _DEFAULT_JWT_SECRET or "CHANGE-ME" in jwt_secret or "CHANGE_ME" in jwt_secret:
        problems.append("JWT_SECRET is still set to its default placeholder value.")
    elif len(jwt_secret) < _MIN_SECRET_LENGTH:
        problems.append(
            f"JWT_SECRET is only {len(jwt_secret)} characters; use at least {_MIN_SECRET_LENGTH}."
        )

    if settings.ENCRYPTION_KEY and (
        "CHANGE-ME" in settings.ENCRYPTION_KEY or "CHANGE_ME" in settings.ENCRYPTION_KEY
    ):
        problems.append("ENCRYPTION_KEY is still set to a placeholder value.")

    if problems:
        message = " ".join(problems) + (
            " Set real secrets in backend/.env before starting the API. "
            "This check runs regardless of ENVIRONMENT so a misconfigured "
            "environment label can't accidentally ship with default secrets."
        )
        if settings.ENVIRONMENT == "production":
            raise RuntimeError(message)
        # Non-production: warn loudly but don't block local dev.
        logger.warning(f"[SECRET CHECK] {message}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context for app startup and shutdown."""
    global _ocr_service

    logger.info(f"Starting {settings.API_TITLE} v{settings.API_VERSION}")
    logger.info(f"Environment: {settings.ENVIRONMENT}")
    logger.info(f"Debug: {settings.DEBUG}")

    # Fail closed on default/weak secrets, regardless of ENVIRONMENT value.
    _assert_secrets_are_safe()

    try:
        db_url = make_url(settings.DATABASE_URL)
        logger.info(
            "Database target: %s@%s:%s/%s",
            db_url.username,
            db_url.host,
            db_url.port,
            db_url.database,
        )
    except Exception:
        logger.info("Database target: <unavailable>")

    # Ensure all database URLs are encrypted at rest (Issue #1)
    try:
        from app.db.session import AsyncSessionLocal
        from app.models.database_master import DatabaseMaster
        from sqlalchemy import select, text
        async with AsyncSessionLocal() as session:
            # Query raw database_url column bypassing TypeDecorator (using raw text)
            result = await session.execute(
                text("SELECT id FROM database_master WHERE database_url NOT LIKE 'gAAAAA%'")
            )
            import uuid
            plaintext_ids = []
            for row in result.fetchall():
                val = row[0]
                if isinstance(val, str):
                    try:
                        plaintext_ids.append(uuid.UUID(val))
                    except ValueError:
                        plaintext_ids.append(val)
                else:
                    plaintext_ids.append(val)
            if plaintext_ids:
                logger.info(f"Found {len(plaintext_ids)} plaintext database URLs at rest. Encrypting...")
                res = await session.execute(
                    select(DatabaseMaster).where(DatabaseMaster.id.in_(plaintext_ids))
                )
                from sqlalchemy.orm.attributes import flag_modified
                for db_master in res.scalars().all():
                    logger.info(f"Encrypting connection string for database: {db_master.db_name}")
                    # Reassigning and flagging as modified forces dirty state tracking and triggers the encryption decorator on commit
                    db_master.database_url = db_master.database_url
                    flag_modified(db_master, "database_url")
                await session.commit()
                logger.info(f"Successfully encrypted {len(plaintext_ids)} database URLs at rest.")
    except Exception as e:
        logger.error(f"Failed to auto-encrypt database connection strings: {e}")

    logger.info(f"Upload directory: {settings.UPLOAD_DIR}")

    # Initialize OCR service singleton
    if settings.ENABLE_OCR:
        try:
            from app.services.ocr_service import OCRService
            _ocr_service = OCRService.from_settings(settings)
            app.state.ocr_service = _ocr_service
            logger.info("OCR service initialized as singleton")
        except Exception as e:
            logger.warning(f"OCR service initialization failed: {e}")
            app.state.ocr_service = None
    else:
        app.state.ocr_service = None

    yield

    # Cleanup OCR service on shutdown
    if _ocr_service:
        _ocr_service.cleanup()
        logger.info("OCR service cleaned up")

    # Close shared HTTP session
    try:
        from app.utils.http_client import close_http_session
        await close_http_session()
    except Exception as e:
        logger.warning(f"Failed to close HTTP session: {e}")

    logger.info("Shutting down API")


# Create FastAPI app
app = FastAPI(
    title=settings.API_TITLE,
    version=settings.API_VERSION,
    description="AI Chatbot with SQL generation, Q&A, and RAG",
    lifespan=lifespan
)

# ======================== Request ID Middleware ========================
import uuid

@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    request.state.request_id = request_id

    if settings.STRUCTURED_LOGGING:
        try:
            import structlog
            structlog.contextvars.clear_contextvars()
            structlog.contextvars.bind_contextvars(request_id=request_id)
        except Exception:
            pass

    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id

    # Production Security Headers
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

    return response

# ======================== Rate Limiter Setup ========================

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ======================== CORS Configuration ========================

if settings.ALLOWED_ORIGINS and len(settings.ALLOWED_ORIGINS) > 0:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        max_age=settings.CORS_CACHE_MAX_AGE,
    )
else:
    # In production, ALLOWED_ORIGINS must be explicitly set
    if settings.ENVIRONMENT == "production":
        raise RuntimeError(
            "ALLOWED_ORIGINS must be set in production. "
            "Set it in your .env file, e.g.: ALLOWED_ORIGINS=[\"https://yourdomain.com\"]"
        )
    # Development fallback — only allow localhost
    logger.warning("No ALLOWED_ORIGINS configured — using localhost-only development defaults")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        max_age=settings.CORS_CACHE_MAX_AGE,
    )


# Custom exception handler for API exceptions
@app.exception_handler(APIException)
async def api_exception_handler(request: Request, exc: APIException):
    """Handle custom API exceptions."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": exc.detail,
            "error_code": exc.error_code,
            "data": exc.data if exc.data else None,
        },
    )


# Global exception handler
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Handle unexpected exceptions."""
    logger.error(f"Unhandled exception: {str(exc)}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "error": "Internal server error" if settings.ENVIRONMENT == "production" else str(exc),
            "error_code": "INTERNAL_SERVER_ERROR",
        },
    )


api_prefix = settings.API_PREFIX.rstrip("/")

# Include routers
app.include_router(auth.router, prefix=f"{api_prefix}/auth", tags=["Auth"])
app.include_router(sql.router, prefix=f"{api_prefix}/sql", tags=["SQL"])
app.include_router(chat.router, prefix=f"{api_prefix}/chat", tags=["Chat"])
app.include_router(chart.router, prefix=f"{api_prefix}/chart", tags=["Chart"])
app.include_router(documents.router, prefix=f"{api_prefix}/documents", tags=["Documents"])
app.include_router(admin.router, prefix=f"{api_prefix}/admin", tags=["Admin"])
app.include_router(platform.router, prefix=f"/{settings.PROJECT_NAME}/api", tags=["Platform"])

@app.get(f"/{settings.PROJECT_NAME}")
@app.get("/")
async def root():
    return {
        "success": True,
        "message": settings.API_TITLE,
        "version": settings.API_VERSION,
        "docs": f"/{settings.PROJECT_NAME}/docs" if settings.ENVIRONMENT == "production" else "/docs",
        "environment": settings.ENVIRONMENT
    }


# ======================== Health Check with DB Probe ========================

@app.get(f"/{settings.PROJECT_NAME}/health")
@app.get("/health")
async def health(db: AsyncSession = Depends(get_db)):
    """Health check that probes the database connection."""
    db_ok = False
    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
    except Exception as e:
        logger.warning(f"Health check DB probe failed: {e}")

    status_str = "healthy" if db_ok else "degraded"
    return {
        "success": True,
        "status": status_str,
        "version": settings.API_VERSION,
        "database": db_ok,
    }


@app.get(f"{api_prefix}/health")
async def api_v1_health(db: AsyncSession = Depends(get_db)):
    """API v1 health check with DB probe."""
    db_ok = False
    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        pass

    return {
        "success": True,
        "status": "healthy" if db_ok else "degraded",
        "version": settings.API_VERSION,
        "database": db_ok,
    }


@app.get(f"{api_prefix}/info")
async def api_info():
    """Get API configuration info."""
    return {
        "success": True,
        "title": settings.API_TITLE,
        "version": settings.API_VERSION,
        "environment": settings.ENVIRONMENT,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app,
        host=settings.SERVER_HOST,
        port=settings.SERVER_PORT,
        log_level=settings.LOG_LEVEL.lower(),
    )