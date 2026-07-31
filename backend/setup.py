"""Setup script for database and storage initialization."""

import os
import sys
import traceback

from sqlalchemy import create_engine, text

from app.core.config import settings
from app.db.base import Base

# Import the whole models package so EVERY table gets registered on
# Base.metadata — old version only imported document + session, so
# create_all() silently skipped client_masters, internal_users,
# db_prompts, system_prompts, sql_examples, and everything else.
import app.models  # noqa: F401


def setup() -> bool:
    print("Initializing chatbot backend setup...\n")

    print("Creating data directories...")
    os.makedirs("./data/documents", exist_ok=True)
    os.makedirs("./data/vector_store", exist_ok=True)
    print("  - data/documents/")
    print("  - data/vector_store/")

    print("\nConnecting to database...")

    try:
        db_url = settings.DATABASE_URL

        if db_url.startswith("postgresql+asyncpg://"):
            db_url = db_url.replace(
                "postgresql+asyncpg://",
                "postgresql+psycopg2://",
                1,
            )

        print(f"Using database URL: {db_url}")

        engine = create_engine(
            db_url,
            echo=True,
            future=True,
        )

        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))

        # checkfirst=True (default) — skips any table run_migrations.py
        # already created, only adds what's missing (e.g. sql_examples).
        Base.metadata.create_all(bind=engine, checkfirst=True)

        print("\n✓ Database extension verified.")
        print("✓ Tables created successfully.")

    except Exception:
        print("\nDatabase setup failed!\n")
        traceback.print_exc()
        return False

    print("\nConfiguration summary:")
    print(f"  API: {settings.API_TITLE} v{settings.API_VERSION}")
    print(f"  LLM model: {settings.OLLAMA_MODEL_NAME}")
    print(f"  Embedding model: {settings.EMBEDDING_MODEL_NAME}")
    print(f"  Max upload size: {settings.MAX_UPLOAD_SIZE / 1024 / 1024:.0f} MB")

    print("\nSetup complete.")
    print("Next steps:")
    print("  1. Start backend:  cd backend && uvicorn app.main:app --reload")
    print("  2. Start frontend: cd frontend && npm run dev")
    print("  3. Open http://localhost:5173")

    return True


if __name__ == "__main__":
    success = setup()
    sys.exit(0 if success else 1)