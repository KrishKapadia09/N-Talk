"""Database engine and session factory with async support."""
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import sessionmaker

from app.core.config import settings

# Convert DATABASE_URL to async driver if needed
def get_async_database_url(url: str) -> str:
    """Convert sync database URL to async variant."""
    if "sqlite" in url:
        return url.replace("sqlite://", "sqlite+aiosqlite://")
    elif "postgresql" in url:
        # Handle both postgresql:// and postgresql+psycopg2://
        url = url.replace("postgresql+psycopg2://", "postgresql+asyncpg://")
        url = url.replace("postgresql://", "postgresql+asyncpg://")
        return url
    elif "mysql" in url:
        url = url.replace("mysql+pymysql://", "mysql+aiomysql://")
        url = url.replace("mysql://", "mysql+aiomysql://")
        return url
    return url

async_database_url = get_async_database_url(settings.DATABASE_URL)

# Create async engine kwargs
engine_kwargs = {
    "echo": settings.DEBUG,
}

if "sqlite" in async_database_url:
    connect_args = {
        "check_same_thread": False,
        "timeout": settings.CONNECTION_TIMEOUT_SQLITE
    }
    engine_kwargs["connect_args"] = connect_args
    # In-memory SQLite needs StaticPool to keep connection/tables alive across sessions
    if ":memory:" in async_database_url:
        from sqlalchemy.pool import StaticPool
        engine_kwargs["poolclass"] = StaticPool
    else:
        engine_kwargs["pool_recycle"] = settings.DATABASE_POOL_RECYCLE
else:
    # PostgreSQL with asyncpg
    connect_args = {
        "timeout": settings.CONNECTION_TIMEOUT_POSTGRES,
        "command_timeout": settings.COMMAND_TIMEOUT_POSTGRES
    }
    engine_kwargs["connect_args"] = connect_args
    engine_kwargs["pool_pre_ping"] = True
    engine_kwargs["pool_size"] = settings.DATABASE_POOL_SIZE
    engine_kwargs["max_overflow"] = settings.DATABASE_MAX_OVERFLOW
    engine_kwargs["pool_timeout"] = settings.DATABASE_POOL_TIMEOUT
    engine_kwargs["pool_recycle"] = settings.DATABASE_POOL_RECYCLE

engine = create_async_engine(
    async_database_url,
    **engine_kwargs
)

# Configure async session factory
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


async def get_db():
    """Dependency for async database sessions."""
    async with AsyncSessionLocal() as db:
        try:
            yield db
        except Exception:
            await db.rollback()
            raise
        finally:
            await db.close()
