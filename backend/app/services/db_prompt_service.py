"""Service for db_prompts CRUD operations."""
import logging
from typing import List, Optional
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.db_prompt import DBPrompt

logger = logging.getLogger(__name__)


class DBPromptService:
    """CRUD service for the db_prompts table."""

    def __init__(self, db: AsyncSession):
        self.db = db

    # ── Read ──────────────────────────────────────────────────────────────

    async def get_by_database_type(self, database_type: str) -> Optional[DBPrompt]:
        """Return the active prompt for a given database type (case-insensitive)."""
        query = select(DBPrompt).where(
            DBPrompt.database_type.ilike(database_type),
            DBPrompt.is_active == True,
        )
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def get_by_id(self, prompt_id: str) -> Optional[DBPrompt]:
        """Return any prompt by primary key."""
        query = select(DBPrompt).where(DBPrompt.id == prompt_id)
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def list_all(self) -> List[DBPrompt]:
        """Return all db prompts ordered by database_type."""
        query = select(DBPrompt).order_by(DBPrompt.database_type)
        result = await self.db.execute(query)
        return result.scalars().all()

    # ── Write ─────────────────────────────────────────────────────────────

    async def create(self, database_type: str, prompt_name: str, prompt_template: str, is_active: bool = True) -> DBPrompt:
        """Create a new db prompt. Raises ValueError if that database_type already exists."""
        query = select(DBPrompt).where(DBPrompt.database_type.ilike(database_type))
        result = await self.db.execute(query)
        existing = result.scalar_one_or_none()
        
        if existing:
            raise ValueError(f"A prompt for database_type '{database_type}' already exists (id={existing.id}).")

        prompt = DBPrompt(
            database_type=database_type,
            prompt_name=prompt_name,
            prompt_template=prompt_template,
            is_active=is_active,
        )
        self.db.add(prompt)
        await self.db.commit()
        await self.db.refresh(prompt)
        logger.info(f"Created db_prompt for database_type='{database_type}'")
        return prompt

    async def update(self, prompt_id: str, **kwargs) -> DBPrompt:
        """Update any fields of an existing db prompt."""
        prompt = await self.get_by_id(prompt_id)
        if not prompt:
            raise ValueError(f"DBPrompt with id='{prompt_id}' not found.")

        allowed = {"database_type", "prompt_name", "prompt_template", "is_active"}
        for key, value in kwargs.items():
            if key in allowed and value is not None:
                setattr(prompt, key, value)
        prompt.updated_at = datetime.now(timezone.utc)

        await self.db.commit()
        await self.db.refresh(prompt)
        logger.info(f"Updated db_prompt id='{prompt_id}'")
        return prompt

    async def delete(self, prompt_id: str) -> bool:
        """Hard-delete a db prompt. Returns True if deleted, False if not found."""
        prompt = await self.get_by_id(prompt_id)
        if not prompt:
            return False
        self.db.delete(prompt)
        await self.db.commit()
        logger.info(f"Deleted db_prompt id='{prompt_id}'")
        return True
