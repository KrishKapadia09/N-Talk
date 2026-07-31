"""Centralized dataset access-control policy checks."""
import logging
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset_access import InternalUserDatasetAccess

logger = logging.getLogger(__name__)


class AccessPolicyService:
    """Performs allow/disallow checks for dataset operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def can_read_dataset(self, user_id: str, dataset_id: Optional[str]) -> bool:
        if not dataset_id:
            return True
        query = select(InternalUserDatasetAccess).where(
            InternalUserDatasetAccess.user_id == user_id,
            InternalUserDatasetAccess.dataset_id == dataset_id,
            InternalUserDatasetAccess.is_allowed == True,
            InternalUserDatasetAccess.can_read == True,
        )
        result = await self.db.execute(query)
        return result.scalar_one_or_none() is not None

    async def can_write_dataset(self, user_id: str, dataset_id: Optional[str]) -> bool:
        if not dataset_id:
            return True
        query = select(InternalUserDatasetAccess).where(
            InternalUserDatasetAccess.user_id == user_id,
            InternalUserDatasetAccess.dataset_id == dataset_id,
            InternalUserDatasetAccess.is_allowed == True,
            InternalUserDatasetAccess.can_write == True,
        )
        result = await self.db.execute(query)
        return result.scalar_one_or_none() is not None

    async def list_user_dataset_ids(self, user_id: str) -> List[str]:
        query = select(InternalUserDatasetAccess.dataset_id).where(
            InternalUserDatasetAccess.user_id == user_id,
            InternalUserDatasetAccess.is_allowed == True,
            InternalUserDatasetAccess.can_read == True,
        )
        result = await self.db.execute(query)
        return [str(row[0]) for row in result.fetchall()]

    async def list_user_writable_dataset_ids(self, user_id: str) -> List[str]:
        query = select(InternalUserDatasetAccess.dataset_id).where(
            InternalUserDatasetAccess.user_id == user_id,
            InternalUserDatasetAccess.is_allowed == True,
            InternalUserDatasetAccess.can_write == True,
        )
        result = await self.db.execute(query)
        return [str(row[0]) for row in result.fetchall()]
