"""Service for managing client master database operations."""
import logging
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import desc, select

from app.models.client import ClientMaster
from app.utils.errors import ResourceNotFoundError, ValidationError

logger = logging.getLogger(__name__)


class ClientService:
    """Service for client operations."""
    
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def get_client_by_token(self, security_token: str) -> Optional[ClientMaster]:
        """
        Fetch client by security token.
        
        Args:
            security_token: Client's security token
            
        Returns:
            ClientMaster object or None if not found
        """
        try:
            query = select(ClientMaster).where(
                ClientMaster.security_token == security_token,
                ClientMaster.is_active == True
            )
            result = await self.db.execute(query)
            client = result.scalar_one_or_none()
            
            if client:
                # Update last_accessed_at
                client.last_accessed_at = datetime.now(timezone.utc)
                await self.db.commit()
                logger.info(f"Client accessed: {client.client_name}")
            
            return client
        except Exception as e:
            logger.error(f"Error fetching client by token: {str(e)}")
            return None
    
    async def get_client_by_name(self, client_name: str) -> Optional[ClientMaster]:
        """
        Fetch client by name.
        
        Args:
            client_name: Client name
            
        Returns:
            ClientMaster object or None if not found
        """
        try:
            query = select(ClientMaster).where(
                ClientMaster.client_name == client_name,
                ClientMaster.is_active == True
            )
            result = await self.db.execute(query)
            return result.scalar_one_or_none()
        except Exception as e:
            logger.error(f"Error fetching client by name: {str(e)}")
            return None
    
    async def get_client_by_id(self, client_id: str) -> Optional[ClientMaster]:
        """
        Fetch client by ID.
        
        Args:
            client_id: Client UUID
            
        Returns:
            ClientMaster object or None if not found
        """
        try:
            query = select(ClientMaster).where(
                ClientMaster.id == UUID(client_id),
                ClientMaster.is_active == True
            )
            result = await self.db.execute(query)
            return result.scalar_one_or_none()
        except Exception as e:
            logger.error(f"Error fetching client by ID: {str(e)}")
            return None
    
    async def get_all_clients(self, active_only: bool = True) -> List[ClientMaster]:
        """
        Fetch all clients.
        
        Args:
            active_only: If True, return only active clients
            
        Returns:
            List of ClientMaster objects
        """
        try:
            query = select(ClientMaster)
            if active_only:
                query = query.where(ClientMaster.is_active == True)
            query = query.order_by(desc(ClientMaster.created_at))
            result = await self.db.execute(query)
            return result.scalars().all()
        except Exception as e:
            logger.error(f"Error fetching all clients: {str(e)}")
            return []
    
    async def create_client(
        self,
        client_name: str,
        client_email: Optional[str],
        ip_address: str,
        security_token: str,
        database_access: bool = True,
        database_master_id: Optional[str] = None,
        port_no: Optional[int] = None,
        database_type: Optional[str] = None,
        version: Optional[str] = None,
        database_schema: Optional[str] = None,
        allowed_tables: Optional[str] = None,
        client_website_url: Optional[str] = None,
        database_description: Optional[str] = None,
        instructions: Optional[str] = None,
        is_active: bool = True,
    ) -> ClientMaster:
        """
        Create a new client.
        
        Args:
            client_name: Name of the client
            ip_address: Database IP address
            port_no: Database port number
            database_type: Type of database (PostgreSQL, MySQL, etc.)
            version: Database version
            database_schema: Database schema definition (JSON)
            allowed_tables: Allowed tables (JSON array)
            security_token: Authentication token
            client_website_url: Optional client website URL
            database_description: Optional database description
            instructions: Optional instructions for the client
            
        Returns:
            Created ClientMaster object
        """
        try:
            # Check if client already exists
            query = select(ClientMaster).where(
                ClientMaster.client_name == client_name
            )
            result = await self.db.execute(query)
            existing = result.scalar_one_or_none()
            if existing:
                raise ValidationError(f"Client with name '{client_name}' already exists")
            
            # Check if token already exists
            query = select(ClientMaster).where(
                ClientMaster.security_token == security_token
            )
            result = await self.db.execute(query)
            existing_token = result.scalar_one_or_none()
            if existing_token:
                raise ValidationError(f"Security token already in use")
            
            client = ClientMaster(
                client_name=client_name,
                client_email=client_email,
                ip_address=ip_address,
                port_no=port_no,
                database_access=database_access,
                database_master_id=UUID(database_master_id) if database_master_id else None,
                database_type=database_type,
                version=version,
                database_schema=database_schema,
                allowed_tables=allowed_tables,
                security_token=security_token,
                client_website_url=client_website_url,
                database_description=database_description,
                instructions=instructions,
                is_active=is_active,
            )
            
            self.db.add(client)
            await self.db.commit()
            await self.db.refresh(client)
            
            logger.info(f"Client created: {client_name} (ID: {client.id})")
            return client
        except Exception as e:
            await self.db.rollback()
            logger.error(f"Error creating client: {str(e)}")
            raise
    
    async def update_client(
        self,
        client_id: str,
        **kwargs
    ) -> Optional[ClientMaster]:
        """
        Update a client.
        
        Args:
            client_id: Client UUID
            **kwargs: Fields to update
            
        Returns:
            Updated ClientMaster object or None if not found
        """
        try:
            query = select(ClientMaster).where(
                ClientMaster.id == UUID(client_id)
            )
            result = await self.db.execute(query)
            client = result.scalar_one_or_none()
            
            if not client:
                raise ResourceNotFoundError("Client", client_id)
            
            # Check if changing client_name to duplicate
            if 'client_name' in kwargs:
                query = select(ClientMaster).where(
                    ClientMaster.client_name == kwargs['client_name'],
                    ClientMaster.id != UUID(client_id)
                )
                result = await self.db.execute(query)
                existing = result.scalar_one_or_none()
                if existing:
                    raise ValidationError(f"Client name already in use")

            if 'client_email' in kwargs and kwargs['client_email']:
                query = select(ClientMaster).where(
                    ClientMaster.client_email == kwargs['client_email'],
                    ClientMaster.id != UUID(client_id)
                )
                result = await self.db.execute(query)
                existing_email = result.scalar_one_or_none()
                if existing_email:
                    raise ValidationError(f"Client email already in use")
            
            # Check if changing security_token to duplicate
            if 'security_token' in kwargs:
                query = select(ClientMaster).where(
                    ClientMaster.security_token == kwargs['security_token'],
                    ClientMaster.id != UUID(client_id)
                )
                result = await self.db.execute(query)
                existing_token = result.scalar_one_or_none()
                if existing_token:
                    raise ValidationError(f"Security token already in use")
            
            for key, value in kwargs.items():
                if hasattr(client, key):
                    # Handle UUID fields: convert empty strings to None
                    if key == 'database_master_id' and value == '':
                        value = None
                    elif key == 'database_master_id' and value:
                        # Convert non-empty string to UUID
                        value = UUID(value) if not isinstance(value, UUID) else value
                    setattr(client, key, value)
            
            await self.db.commit()
            await self.db.refresh(client)
            
            logger.info(f"Client updated: {client.client_name}")
            return client
        except Exception as e:
            await self.db.rollback()
            logger.error(f"Error updating client: {str(e)}")
            raise
    
    async def delete_client(self, client_id: str) -> bool:
        """
        Soft delete a client by marking as inactive.
        
        Args:
            client_id: Client UUID
            
        Returns:
            True if deleted, False if not found
        """
        try:
            query = select(ClientMaster).where(
                ClientMaster.id == UUID(client_id)
            )
            result = await self.db.execute(query)
            client = result.scalar_one_or_none()
            
            if not client:
                return False
            
            client.is_active = False
            await self.db.commit()
            
            logger.info(f"Client deleted (soft): {client.client_name}")
            return True
        except Exception as e:
            await self.db.rollback()
            logger.error(f"Error deleting client: {str(e)}")
            return False
    
    async def deactivate_client(self, client_id: str) -> bool:
        """
        Deactivate a client (same as soft delete).
        
        Args:
            client_id: Client UUID
            
        Returns:
            True if deactivated, raises exception if not found
        """
        query = select(ClientMaster).where(
            ClientMaster.id == UUID(client_id)
        )
        result = await self.db.execute(query)
        client = result.scalar_one_or_none()
        
        if not client:
            raise ResourceNotFoundError("Client", client_id)
        
        client.is_active = False
        await self.db.commit()
        
        logger.info(f"Client deactivated: {client.client_name}")
        return True
    
    async def regenerate_security_token(self, client_id: str, new_token: str) -> ClientMaster:
        """
        Regenerate security token for a client.
        
        Args:
            client_id: Client UUID
            new_token: New security token
            
        Returns:
            Updated ClientMaster object
        """
        query = select(ClientMaster).where(
            ClientMaster.id == UUID(client_id)
        )
        result = await self.db.execute(query)
        client = result.scalar_one_or_none()
        
        if not client:
            raise ResourceNotFoundError("Client", client_id)
        
        # Check if token already exists
        query = select(ClientMaster).where(
            ClientMaster.security_token == new_token
        )
        result = await self.db.execute(query)
        existing_token = result.scalar_one_or_none()
        if existing_token:
            raise ValidationError("Security token already in use")
        
        client.security_token = new_token
        await self.db.commit()
        await self.db.refresh(client)
        
        logger.info(f"Security token regenerated for client: {client.client_name}")
        return client
    
    async def toggle_client_status(self, client_id: str) -> Optional[ClientMaster]:
        """
        Toggle client active status.
        
        Args:
            client_id: Client UUID
            
        Returns:
            Updated ClientMaster object or None if not found
        """
        try:
            query = select(ClientMaster).where(
                ClientMaster.id == UUID(client_id)
            )
            result = await self.db.execute(query)
            client = result.scalar_one_or_none()
            
            if not client:
                return None
            
            client.is_active = not client.is_active
            await self.db.commit()
            await self.db.refresh(client)
            
            status = "activated" if client.is_active else "deactivated"
            logger.info(f"Client {status}: {client.client_name}")
            return client
        except Exception as e:
            await self.db.rollback()
            logger.error(f"Error toggling client status: {str(e)}")
            return None