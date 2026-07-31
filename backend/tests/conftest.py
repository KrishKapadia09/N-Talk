import asyncio
import os
import sys

# Insert backend directory to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
import pytest_asyncio
from httpx import AsyncClient

# 1. Override settings before importing anything else
from app.core.config import settings
settings.DATABASE_URL = "sqlite:///:memory:"
settings.ENVIRONMENT = "testing"
settings.JWT_SECRET = "test-secret-key-1234567890-test-secret-key-1234567890"
settings.ENABLE_OCR = False
settings.STRUCTURED_LOGGING = False

# 2. Setup SQLAlchemy for testing with SQLite static pool
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import StaticPool

test_engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

TestingSessionLocal = async_sessionmaker(
    bind=test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)

# 3. Monkeypatch session module-level variables
import app.db.session
app.db.session.engine = test_engine
app.db.session.AsyncSessionLocal = TestingSessionLocal

from app.db.base import Base
import app.models  # register all models

# 4. Import the app
from app.main import app

@pytest.fixture(scope="session")
def event_loop():
    """Create a session-scoped event loop."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
    yield loop
    loop.close()

@pytest_asyncio.fixture(scope="session", autouse=True)
async def init_db():
    """Initialize test database tables."""
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

@pytest_asyncio.fixture
async def db_session():
    """Provide a clean database session per test with rollback."""
    async with TestingSessionLocal() as session:
        try:
            yield session
        finally:
            await session.rollback()
            await session.close()

@pytest_asyncio.fixture
async def client():
    """Provide an AsyncClient for testing the app endpoints."""
    from httpx import ASGITransport
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
