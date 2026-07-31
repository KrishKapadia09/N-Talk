"""Dataset management service for internal and external modes."""
import logging
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.client import ClientMaster
from app.models.dataset_access import Dataset

logger = logging.getLogger(__name__)


class DatasetService:
    """Creates and resolves dataset ownership for access modes."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_dataset(self, dataset_id: str) -> Optional[Dataset]:
        result = await self.db.execute(select(Dataset).where(Dataset.id == dataset_id, Dataset.is_active == True))
        return result.scalar_one_or_none()

    async def ensure_client_default_dataset(self, client: ClientMaster) -> Dataset:
        """Create a default dataset for external API client if not present."""
        if client.default_dataset_id:
            dataset = await self.get_dataset(str(client.default_dataset_id))
            if dataset:
                return dataset

        dataset = Dataset(
            name=f"{client.client_name} default dataset",
            description="Auto-created default knowledge base for API client",
            owner_type="client",
            owner_client_id=client.id,
            is_active=True,
        )
        self.db.add(dataset)
        await self.db.flush()

        client.default_dataset_id = dataset.id
        await self.db.commit()
        await self.db.refresh(dataset)
        await self.db.refresh(client)

        logger.info("Created default dataset %s for client %s", dataset.id, client.client_name)
        return dataset
