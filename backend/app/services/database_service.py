"""Service for managing database_master and internal_db_config operations."""
import logging
from typing import Optional, List
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import desc, select
from sqlalchemy.orm import selectinload

from app.models.database_master import DatabaseMaster
from app.models.internal_db_config import InternalDBConfig
from app.utils.errors import ResourceNotFoundError, ValidationError, DatabaseError
from app.utils.security import validate_database_url
from app.utils.schema_introspection import get_live_schema, invalidate_cache, SchemaIntrospectionError

logger = logging.getLogger(__name__)


class DatabaseService:
    """Service for database management operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    # ===================== DatabaseMaster CRUD =====================

    async def get_all_databases(self, active_only: bool = True, db_type: Optional[str] = None) -> List[DatabaseMaster]:
        query = select(DatabaseMaster).options(selectinload(DatabaseMaster.internal_config))
        if active_only:
            query = query.where(DatabaseMaster.is_active == True)
        if db_type:
            query = query.where(DatabaseMaster.db_type == db_type)
        query = query.order_by(desc(DatabaseMaster.created_at))
        
        result = await self.db.execute(query)
        return result.scalars().all()

    async def get_database_by_id(self, database_id: str) -> Optional[DatabaseMaster]:
        try:
            query = select(DatabaseMaster).options(
                selectinload(DatabaseMaster.internal_config)
            ).where(
                DatabaseMaster.id == UUID(database_id)
            )
            result = await self.db.execute(query)
            return result.scalar_one_or_none()
        except Exception as e:
            logger.error(f"Error fetching database by ID: {str(e)}")
            return None

    async def create_database(
        self,
        db_name: str,
        database_url: str,
        db_type: str,
        is_active: bool = True,
        # Internal DB config fields (only for internal_db)
        database_name: Optional[str] = None,
        database_type: Optional[str] = None,
        version: Optional[str] = None,
        description: Optional[str] = None,
        database_schema: Optional[str] = None,
        allowed_tables: Optional[str] = None,
    ) -> DatabaseMaster:
        if db_type not in ('client_db', 'internal_db'):
            raise ValidationError("db_type must be 'client_db' or 'internal_db'")

        try:
            validate_database_url(database_url)
        except ValueError as e:
            raise ValidationError(str(e))

        db_master = DatabaseMaster(
            db_name=db_name,
            database_url=database_url,
            db_type=db_type,
            is_active=is_active,
        )
        self.db.add(db_master)
        await self.db.flush()  # Get the ID

        # Create internal_db_config if internal_db
        if db_type == 'internal_db':
            if not all([database_name, database_type, version, database_schema, allowed_tables]):
                await self.db.rollback()
                raise ValidationError(
                    "database_name, database_type, version, database_schema, and allowed_tables are required for internal_db"
                )

            config = InternalDBConfig(
                database_master_id=db_master.id,
                database_name=database_name,
                database_type=database_type,
                version=version,
                description=description,
                database_schema=database_schema,
                allowed_tables=allowed_tables,
            )
            self.db.add(config)

        await self.db.commit()
        # Re-fetch with eager loading to include internal_config
        return await self.get_database_by_id(str(db_master.id))

    async def update_database(
        self,
        database_id: str,
        **kwargs
    ) -> DatabaseMaster:
        db_master = await self.get_database_by_id(database_id)
        if not db_master:
            raise ResourceNotFoundError("Database", database_id)

        # Separate internal_config fields from master fields
        config_fields = {'database_name', 'database_type', 'version', 'description',
                         'database_schema', 'allowed_tables'}
        master_updates = {k: v for k, v in kwargs.items() if k not in config_fields}
        config_updates = {k: v for k, v in kwargs.items() if k in config_fields}

        # Update master fields
        for key, value in master_updates.items():
            if key == "database_url" and value:
                try:
                    validate_database_url(value)
                except ValueError as e:
                    raise ValidationError(str(e))
            if hasattr(db_master, key):
                setattr(db_master, key, value)

        # Update internal_db_config if applicable
        if config_updates and db_master.db_type == 'internal_db':
            query = select(InternalDBConfig).where(
                InternalDBConfig.database_master_id == db_master.id
            )
            result = await self.db.execute(query)
            config = result.scalar_one_or_none()
            
            if config:
                for key, value in config_updates.items():
                    if hasattr(config, key):
                        setattr(config, key, value)
            else:
                # Create config if it doesn't exist yet
                if all(k in config_updates for k in ['database_name', 'database_type', 'version',
                                                      'database_schema', 'allowed_tables']):
                    config = InternalDBConfig(
                        database_master_id=db_master.id,
                        **config_updates,
                    )
                    self.db.add(config)

        await self.db.commit()
        invalidate_cache()
        # Re-fetch with eager loading to include internal_config
        logger.info(f"Database updated: {db_master.db_name}")
        return await self.get_database_by_id(database_id)

    async def delete_database(self, database_id: str) -> bool:
        db_master = await self.get_database_by_id(database_id)
        if not db_master:
            raise ResourceNotFoundError("Database", database_id)
        db_master.is_active = False
        await self.db.commit()
        logger.info(f"Database deactivated: {db_master.db_name}")
        return True

    # ===================== InternalDBConfig queries =====================

    async def get_internal_config_by_master_id(self, database_master_id: str) -> Optional[InternalDBConfig]:
        try:
            query = select(InternalDBConfig).where(
                InternalDBConfig.database_master_id == UUID(database_master_id)
            )
            result = await self.db.execute(query)
            return result.scalar_one_or_none()
        except Exception as e:
            logger.error(f"Error fetching internal config: {str(e)}")
            return None

    # ===================== Live schema sync =====================

    async def refresh_schema_from_source(self, database_id: str) -> InternalDBConfig:
        """
        Connect to the real database behind this database_master entry and
        overwrite the stored `database_schema` / `allowed_tables` text with
        what's actually there.

        This does NOT need to run before every query — SQLService already
        introspects live at query time and only falls back to this stored
        copy if the live database is unreachable. This method exists so:
          1. Admins have a "Sync Schema" action that makes the stored text
             (visible in the UI, used as the offline fallback) match reality.
          2. The stored allowed_tables allowlist gets corrected automatically
             instead of admins hand-editing a JSON array from memory.
        """
        db_master = await self.get_database_by_id(database_id)
        if not db_master:
            raise ResourceNotFoundError("Database", database_id)
        if db_master.db_type != "internal_db":
            raise ValidationError("Schema sync is only available for internal_db entries")

        config = await self.get_internal_config_by_master_id(str(db_master.id))
        if not config:
            raise ResourceNotFoundError("InternalDBConfig", database_id)

        try:
            schema_text, table_names = await get_live_schema(
                db_master.database_url,
                allowed_tables=None,  # full introspection on manual refresh, not filtered
                force_refresh=True,
            )
        except SchemaIntrospectionError as exc:
            raise DatabaseError(f"Could not connect to database to read its schema: {exc}")

        import json
        config.database_schema = schema_text
        config.allowed_tables = json.dumps(table_names)
        await self.db.commit()
        invalidate_cache()  # next query-time introspection re-reads fresh too

        logger.info(
            f"Refreshed live schema for database {db_master.db_name}: {len(table_names)} tables"
        )
        return await self.get_internal_config_by_master_id(str(db_master.id))