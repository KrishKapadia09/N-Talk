"""Service for system_prompts CRUD operations."""
import logging
from typing import List, Optional
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.system_prompt import SystemPrompt, VALID_PROMPT_TYPES

logger = logging.getLogger(__name__)


class SystemPromptService:
    """CRUD service for the system_prompts table."""

    def __init__(self, db: AsyncSession):
        self.db = db

    # ── Read ──────────────────────────────────────────────────────────────

    async def get_by_type(self, prompt_type: str) -> Optional[SystemPrompt]:
        """Return the active prompt for a given type (CHAT / DOCUMENT_QA / CHART_CONFIG)."""
        query = select(SystemPrompt).where(
            SystemPrompt.prompt_type == prompt_type.upper(),
            SystemPrompt.is_active == True,
        )
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def get_by_id(self, prompt_id: str) -> Optional[SystemPrompt]:
        """Return any system prompt by primary key."""
        query = select(SystemPrompt).where(SystemPrompt.id == prompt_id)
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def list_all(self) -> List[SystemPrompt]:
        """Return all system prompts ordered by prompt_type."""
        query = select(SystemPrompt).order_by(SystemPrompt.prompt_type)
        result = await self.db.execute(query)
        return result.scalars().all()

    # ── Write ─────────────────────────────────────────────────────────────

    async def create(self, prompt_type: str, prompt_name: str, prompt_template: str, is_active: bool = True) -> SystemPrompt:
        """Create a new system prompt. prompt_type must be one of VALID_PROMPT_TYPES."""
        prompt_type = prompt_type.upper()
        if prompt_type not in VALID_PROMPT_TYPES:
            raise ValueError(f"Invalid prompt_type '{prompt_type}'. Allowed: {VALID_PROMPT_TYPES}")

        query = select(SystemPrompt).where(SystemPrompt.prompt_type == prompt_type)
        result = await self.db.execute(query)
        existing = result.scalar_one_or_none()
        
        if existing:
            raise ValueError(f"A system_prompt of type '{prompt_type}' already exists (id={existing.id}).")

        prompt = SystemPrompt(
            prompt_type=prompt_type,
            prompt_name=prompt_name,
            prompt_template=prompt_template,
            is_active=is_active,
        )
        self.db.add(prompt)
        await self.db.commit()
        await self.db.refresh(prompt)
        logger.info(f"Created system_prompt type='{prompt_type}'")
        return prompt

    async def update(self, prompt_id: str, **kwargs) -> SystemPrompt:
        """Update any fields of an existing system prompt."""
        prompt = await self.get_by_id(prompt_id)
        if not prompt:
            raise ValueError(f"SystemPrompt with id='{prompt_id}' not found.")

        allowed = {"prompt_type", "prompt_name", "prompt_template", "is_active"}
        for key, value in kwargs.items():
            if key in allowed and value is not None:
                if key == "prompt_type":
                    value = value.upper()
                    if value not in VALID_PROMPT_TYPES:
                        raise ValueError(f"Invalid prompt_type '{value}'. Allowed: {VALID_PROMPT_TYPES}")
                setattr(prompt, key, value)
        prompt.updated_at = datetime.now(timezone.utc)

        await self.db.commit()
        await self.db.refresh(prompt)
        logger.info(f"Updated system_prompt id='{prompt_id}'")
        return prompt

    async def delete(self, prompt_id: str) -> bool:
        """Hard-delete a system prompt. Returns True if deleted, False if not found."""
        prompt = await self.get_by_id(prompt_id)
        if not prompt:
            return False
        self.db.delete(prompt)
        await self.db.commit()
        logger.info(f"Deleted system_prompt id='{prompt_id}'")
        return True
