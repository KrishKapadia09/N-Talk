"""Admin panel API endpoints for client management, analytics, database management, and prompt management."""
import logging
import secrets
from typing import Optional, List
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.client import ClientMaster
from app.models.internal_user import InternalUser
from app.models.dataset_access import Dataset, InternalUserDatasetAccess
from app.services.client_service import ClientService
from app.services.analytics_service import AnalyticsService
from app.services.db_prompt_service import DBPromptService
from app.services.system_prompt_service import SystemPromptService
from app.services.internal_user_service import InternalUserService
from app.services.database_service import DatabaseService
from app.api.v1.auth import require_admin_user
from app.utils.errors import ValidationError, ResourceNotFoundError, DatabaseError

logger = logging.getLogger(__name__)
router = APIRouter()


# ======================== Request/Response Models ========================

class ClientCreateRequest(BaseModel):
    client_name: str = Field(..., min_length=2, max_length=255)
    client_email: Optional[str] = Field(None, max_length=255)
    client_website_url: Optional[str] = Field(None, max_length=500)
    ip_address: str = Field(..., min_length=7, max_length=45)
    port_no: Optional[int] = Field(None, ge=1, le=65535)
    database_access: bool = Field(True)
    database_master_id: Optional[str] = Field(None, description="Assigned database from database_master (client_db type)")
    database_type: Optional[str] = Field(None, max_length=50)
    version: Optional[str] = Field(None, max_length=20)
    database_description: Optional[str] = None
    database_schema: Optional[str] = Field(None, description="Database schema (JSON format)")
    allowed_tables: Optional[str] = Field(None, description="Allowed tables (JSON array)")
    instructions: Optional[str] = None
    is_active: bool = Field(True)


class ClientUpdateRequest(BaseModel):
    client_name: Optional[str] = Field(None, min_length=2, max_length=255)
    client_email: Optional[str] = Field(None, max_length=255)
    client_website_url: Optional[str] = Field(None, max_length=500)
    ip_address: Optional[str] = Field(None, min_length=7, max_length=45)
    port_no: Optional[int] = Field(None, ge=1, le=65535)
    database_access: Optional[bool] = None
    database_master_id: Optional[str] = None
    database_type: Optional[str] = Field(None, min_length=1, max_length=50)
    version: Optional[str] = Field(None, min_length=1, max_length=20)
    database_description: Optional[str] = None
    database_schema: Optional[str] = None
    allowed_tables: Optional[str] = None
    instructions: Optional[str] = None
    is_active: Optional[bool] = None


class ClientResponse(BaseModel):
    id: str
    client_name: str
    client_email: Optional[str]
    client_website_url: Optional[str]
    ip_address: str
    port_no: Optional[int]
    database_access: bool
    database_master_id: Optional[str]
    database_type: Optional[str]
    version: Optional[str]
    database_description: Optional[str]
    database_schema: Optional[str]
    allowed_tables: Optional[str]
    security_token: str
    is_active: bool
    instructions: Optional[str]
    created_at: datetime
    updated_at: datetime
    last_accessed_at: Optional[datetime]


class ClientTokenResponse(BaseModel):
    """Response when generating client token."""
    client_id: str
    client_name: str
    security_token: str
    message: str


class ClientListResponse(BaseModel):
    """Response for client list."""
    id: str
    client_name: str
    client_email: Optional[str]
    client_website_url: Optional[str]
    database_access: bool
    database_type: Optional[str]
    database_master_id: Optional[str]
    is_active: bool
    created_at: datetime
    last_accessed_at: Optional[datetime]


class AnalyticsResponse(BaseModel):
    """Response for analytics data."""
    client_id: Optional[str] = None
    total_requests: int
    successful_requests: int
    failed_requests: int
    error_rate: float
    avg_response_time_ms: float
    total_data_processed_bytes: int
    requests_by_type: dict
    requests_by_endpoint: dict
    status_codes: dict
    period_days: int


# ======================== Helper Functions ========================

def generate_security_token(length: int = 64) -> str:
    """Generate a secure random token."""
    return secrets.token_urlsafe(length)


def _client_to_response(client: ClientMaster) -> ClientResponse:
    """Convert ClientMaster to ClientResponse."""
    return ClientResponse(
        id=str(client.id),
        client_name=client.client_name,
        client_email=client.client_email,
        client_website_url=client.client_website_url,
        ip_address=client.ip_address,
        port_no=client.port_no,
        database_access=client.database_access,
        database_master_id=str(client.database_master_id) if client.database_master_id else None,
        database_type=client.database_type,
        version=client.version,
        database_description=client.database_description,
        database_schema=client.database_schema,
        allowed_tables=client.allowed_tables,
        security_token=client.security_token,
        is_active=client.is_active,
        instructions=client.instructions,
        created_at=client.created_at,
        updated_at=client.updated_at,
        last_accessed_at=client.last_accessed_at,
    )


# ======================== Client Management Endpoints ========================

@router.post("/clients", response_model=ClientResponse)
async def create_client(
    request: ClientCreateRequest,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    Create a new client.
    
    Admin endpoint to register a new client with API access.
    Generates a security token automatically.
    """
    try:
        service = ClientService(db)
        
        # Generate security token
        security_token = generate_security_token()
        
        # Create client
        client = await service.create_client(
            client_name=request.client_name,
            client_email=request.client_email,
            ip_address=request.ip_address,
            security_token=security_token,
            database_access=request.database_access,
            database_master_id=request.database_master_id,
            port_no=request.port_no,
            database_type=request.database_type,
            version=request.version,
            database_schema=request.database_schema,
            allowed_tables=request.allowed_tables,
            client_website_url=request.client_website_url,
            database_description=request.database_description,
            instructions=request.instructions,
            is_active=request.is_active,
        )
        
        logger.info(f"Created client: {client.client_name}")
        
        return _client_to_response(client)
    except ValidationError as e:
        logger.error(f"Validation error creating client: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Error creating client: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to create client")


@router.get("/clients")
async def list_clients(
    active_only: bool = True,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    List all clients.
    
    - active_only: Filter to show only active clients (default True)
    """
    try:
        service = ClientService(db)
        clients = await service.get_all_clients(active_only=active_only)
        
        return {
            "success": True,
            "count": len(clients),
            "data": [
                ClientListResponse(
                    id=str(client.id),
                    client_name=client.client_name,
                    client_email=client.client_email,
                    client_website_url=client.client_website_url,
                    database_access=client.database_access,
                    database_type=client.database_type,
                    database_master_id=str(client.database_master_id) if client.database_master_id else None,
                    is_active=client.is_active,
                    created_at=client.created_at,
                    last_accessed_at=client.last_accessed_at,
                ).model_dump()
                for client in clients
            ]
        }
    except Exception as e:
        logger.error(f"Error listing clients: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to list clients")


@router.get("/clients/{client_id}")
async def get_client(
    client_id: str,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    Get a specific client by ID.
    """
    try:
        service = ClientService(db)
        client = await service.get_client_by_id(client_id)
        
        if not client:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
        
        return {
            "success": True,
            "data": _client_to_response(client).model_dump()
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching client: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch client")


@router.put("/clients/{client_id}")
async def update_client(
    client_id: str,
    request: ClientUpdateRequest,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    Update a specific client.
    """
    try:
        service = ClientService(db)
        client = await service.update_client(client_id, **request.model_dump(exclude_none=True))
        
        logger.info(f"Updated client: {client.client_name}")
        
        return {
            "success": True,
            "data": _client_to_response(client).model_dump()
        }
    except ResourceNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Error updating client: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to update client")


@router.delete("/clients/{client_id}")
async def delete_client(
    client_id: str,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    Delete (deactivate) a client.
    
    Soft-deletes by setting is_active to False.
    """
    try:
        service = ClientService(db)
        await service.deactivate_client(client_id)
        
        logger.info(f"Deactivated client: {client_id}")
        
        return {
            "success": True,
            "message": f"Client {client_id} has been deactivated"
        }
    except ResourceNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    except Exception as e:
        logger.error(f"Error deleting client: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to delete client")


@router.post("/clients/{client_id}/regenerate-token")
async def regenerate_client_token(
    client_id: str,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    Regenerate security token for a client.
    
    The old token will no longer work for API authentication.
    """
    try:
        service = ClientService(db)
        new_token = generate_security_token()
        client = await service.regenerate_security_token(client_id, new_token)
        
        logger.info(f"Regenerated token for client: {client.client_name}")
        
        return {
            "success": True,
            "data": ClientTokenResponse(
                client_id=str(client.id),
                client_name=client.client_name,
                security_token=client.security_token,
                message="Token regenerated successfully. Old token is no longer valid."
            ).model_dump()
        }
    except ResourceNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    except Exception as e:
        logger.error(f"Error regenerating token: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to regenerate token")


# ======================== Analytics Endpoints ========================

@router.get("/analytics/clients/{client_id}/dashboard")
async def get_client_analytics_dashboard(
    client_id: str,
    days: int = 30,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    Get analytics dashboard for a specific client.
    
    - days: Number of days to analyze (default 30)
    """
    try:
        # Verify client exists
        client_service = ClientService(db)
        client = await client_service.get_client_by_id(client_id)
        if not client:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
        
        # Get analytics
        analytics_service = AnalyticsService(db)
        stats = await analytics_service.get_client_dashboard_stats(client_id, days)
        
        return {
            "success": True,
            "client_id": client_id,
            "client_name": client.client_name,
            "data": stats
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching client analytics: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch analytics")


@router.get("/analytics/dashboard")
async def get_global_analytics_dashboard(
    days: int = 30,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    Get global analytics dashboard for all clients.
    
    - days: Number of days to analyze (default 30)
    """
    try:
        analytics_service = AnalyticsService(db)
        stats = await analytics_service.get_all_clients_stats(days)
        
        return {
            "success": True,
            "data": stats
        }
    except Exception as e:
        logger.error(f"Error fetching global analytics: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch analytics")


@router.get("/analytics/clients/{client_id}/usage")
async def get_client_usage_logs(
    client_id: str,
    days: int = 30,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    Get detailed usage logs for a specific client.
    
    - days: Number of days to look back
    - limit: Maximum records to return
    """
    try:
        # Verify client exists
        client_service = ClientService(db)
        client = await client_service.get_client_by_id(client_id)
        if not client:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
        
        # Get usage logs
        analytics_service = AnalyticsService(db)
        logs = await analytics_service.get_client_analytics(client_id, days, limit)
        
        return {
            "success": True,
            "client_id": client_id,
            "count": len(logs),
            "data": [log.to_dict() for log in logs]
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching usage logs: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch usage logs")


# ======================== User Analytics Endpoints ========================

@router.get("/analytics/users")
async def get_all_users_analytics(days: int = 30, db: AsyncSession = Depends(get_db), admin: InternalUser = Depends(require_admin_user)):
    """
    Get analytics dashboard for all internal users.
    
    - days: Number of days to analyze (default 30)
    """
    try:
        analytics_service = AnalyticsService(db)
        stats = await analytics_service.get_all_users_stats(days)
        
        return {
            "success": True,
            "data": stats
        }
    except Exception as e:
        logger.error(f"Error fetching users analytics: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch user analytics")


@router.get("/analytics/users/{user_id}/dashboard")
async def get_user_analytics_dashboard(user_id: str, days: int = 30, db: AsyncSession = Depends(get_db), admin: InternalUser = Depends(require_admin_user)):
    """
    Get analytics dashboard for a specific internal user.
    
    - user_id: Internal user UUID
    - days: Number of days to analyze (default 30)
    """
    try:
        # Verify user exists
        from app.services.internal_user_service import InternalUserService
        user_service = InternalUserService(db)
        user = await user_service.get_user_by_id(user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        
        # Get analytics
        analytics_service = AnalyticsService(db)
        stats = await analytics_service.get_user_dashboard_stats(user_id, days)
        
        return {
            "success": True,
            "user_id": user_id,
            "user_name": f"{user.first_name} {user.last_name}",
            "user_email": user.email,
            "data": stats
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching user analytics: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch analytics")


@router.get("/analytics/error-logs")
async def get_error_logs(client_id: Optional[str] = None, days: int = 7, limit: int = 50, db: AsyncSession = Depends(get_db), admin: InternalUser = Depends(require_admin_user)):
    """
    Get error logs.
    
    - client_id: Optional specific client ID
    - days: Number of days to look back
    - limit: Maximum records to return
    """
    try:
        analytics_service = AnalyticsService(db)
        logs = await analytics_service.get_error_logs(client_id, days, limit)
        
        return {
            "success": True,
            "count": len(logs),
            "data": [log.to_dict() for log in logs]
        }
    except Exception as e:
        logger.error(f"Error fetching error logs: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch error logs")


# ======================== DB Prompts Request/Response Models ========================

class DBPromptCreateRequest(BaseModel):
    database_type: str = Field(..., min_length=1, max_length=50)
    prompt_name: str = Field(..., min_length=1, max_length=255)
    prompt_template: str = Field(..., min_length=1)
    is_active: bool = Field(True)


class DBPromptUpdateRequest(BaseModel):
    database_type: Optional[str] = Field(None, min_length=1, max_length=50)
    prompt_name: Optional[str] = Field(None, min_length=1, max_length=255)
    prompt_template: Optional[str] = Field(None, min_length=1)
    is_active: Optional[bool] = None


class DBPromptResponse(BaseModel):
    id: str
    database_type: str
    prompt_name: str
    prompt_template: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ======================== DB Prompts Endpoints ========================

@router.get("/db-prompts")
async def list_db_prompts(db: AsyncSession = Depends(get_db)):
    """List all database-type-specific SQL generation prompts."""
    try:
        svc = DBPromptService(db)
        prompts = await svc.list_all()
        return {"success": True, "count": len(prompts), "data": [p.to_dict() for p in prompts]}
    except Exception as e:
        logger.error(f"Error listing db_prompts: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to list db prompts")


@router.get("/db-prompts/{prompt_id}")
async def get_db_prompt(prompt_id: str, db: AsyncSession = Depends(get_db)):
    """Get a single db_prompt by ID."""
    try:
        svc = DBPromptService(db)
        prompt = await svc.get_by_id(prompt_id)
        if not prompt:
            raise HTTPException(status_code=404, detail="DB prompt not found")
        return {"success": True, "data": prompt.to_dict()}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching db_prompt: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to fetch db prompt")


@router.post("/db-prompts", response_model=DBPromptResponse)
async def create_db_prompt(request: DBPromptCreateRequest, db: AsyncSession = Depends(get_db)):
    """Create a new db_prompt for a database type."""
    try:
        svc = DBPromptService(db)
        prompt = await svc.create(
            database_type=request.database_type,
            prompt_name=request.prompt_name,
            prompt_template=request.prompt_template,
            is_active=request.is_active,
        )
        return DBPromptResponse(**prompt.to_dict())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error creating db_prompt: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to create db prompt")


@router.put("/db-prompts/{prompt_id}")
async def update_db_prompt(prompt_id: str, request: DBPromptUpdateRequest, db: AsyncSession = Depends(get_db)):
    """Update a db_prompt."""
    try:
        svc = DBPromptService(db)
        prompt = await svc.update(prompt_id, **request.model_dump(exclude_none=True))
        return {"success": True, "data": prompt.to_dict()}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error updating db_prompt: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to update db prompt")


@router.delete("/db-prompts/{prompt_id}")
async def delete_db_prompt(prompt_id: str, db: AsyncSession = Depends(get_db)):
    """Delete a db_prompt."""
    try:
        svc = DBPromptService(db)
        deleted = await svc.delete(prompt_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="DB prompt not found")
        return {"success": True, "message": f"DB prompt {prompt_id} deleted"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting db_prompt: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to delete db prompt")


# ======================== System Prompts Request/Response Models ========================

class SystemPromptCreateRequest(BaseModel):
    prompt_type: str = Field(..., description="CHAT | DOCUMENT_QA | CHART_CONFIG")
    prompt_name: str = Field(..., min_length=1, max_length=255)
    prompt_template: str = Field(..., min_length=1)
    is_active: bool = Field(True)


class SystemPromptUpdateRequest(BaseModel):
    prompt_name: Optional[str] = Field(None, min_length=1, max_length=255)
    prompt_template: Optional[str] = Field(None, min_length=1)
    is_active: Optional[bool] = None


class SystemPromptResponse(BaseModel):
    id: str
    prompt_type: str
    prompt_name: str
    prompt_template: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ======================== System Prompts Endpoints ========================

@router.get("/system-prompts")
async def list_system_prompts(db: AsyncSession = Depends(get_db)):
    """List all system prompts (CHAT, DOCUMENT_QA, CHART_CONFIG)."""
    try:
        svc = SystemPromptService(db)
        prompts = await svc.list_all()
        return {"success": True, "count": len(prompts), "data": [p.to_dict() for p in prompts]}
    except Exception as e:
        logger.error(f"Error listing system_prompts: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to list system prompts")


@router.get("/system-prompts/{prompt_id}")
async def get_system_prompt(prompt_id: str, db: AsyncSession = Depends(get_db)):
    """Get a single system_prompt by ID."""
    try:
        svc = SystemPromptService(db)
        prompt = await svc.get_by_id(prompt_id)
        if not prompt:
            raise HTTPException(status_code=404, detail="System prompt not found")
        return {"success": True, "data": prompt.to_dict()}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching system_prompt: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to fetch system prompt")


@router.post("/system-prompts", response_model=SystemPromptResponse)
async def create_system_prompt(request: SystemPromptCreateRequest, db: AsyncSession = Depends(get_db)):
    """Create a new system prompt."""
    try:
        svc = SystemPromptService(db)
        prompt = await svc.create(
            prompt_type=request.prompt_type,
            prompt_name=request.prompt_name,
            prompt_template=request.prompt_template,
            is_active=request.is_active,
        )
        return SystemPromptResponse(**prompt.to_dict())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error creating system_prompt: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to create system prompt")


@router.put("/system-prompts/{prompt_id}")
async def update_system_prompt(prompt_id: str, request: SystemPromptUpdateRequest, db: AsyncSession = Depends(get_db)):
    """Update a system prompt's name, template, or active status."""
    try:
        svc = SystemPromptService(db)
        prompt = await svc.update(prompt_id, **request.model_dump(exclude_none=True))
        return {"success": True, "data": prompt.to_dict()}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error updating system_prompt: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to update system prompt")


@router.delete("/system-prompts/{prompt_id}")
async def delete_system_prompt(prompt_id: str, db: AsyncSession = Depends(get_db)):
    """Delete a system prompt."""
    try:
        svc = SystemPromptService(db)
        deleted = await svc.delete(prompt_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="System prompt not found")
        return {"success": True, "message": f"System prompt {prompt_id} deleted"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting system_prompt: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to delete system prompt")


# ======================== Internal User Request/Response Models ========================

class InternalUserCreateRequest(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=255)
    last_name: str = Field(..., min_length=1, max_length=255)
    email: str = Field(..., min_length=5, max_length=255)
    contact_no: Optional[str] = Field(None, max_length=20)
    designation: Optional[str] = Field(None, max_length=100)
    user_type: str = Field('internal_user', description="'internal_user' or 'admin'")
    database_master_id: Optional[str] = Field(None, description="Assigned database from database_master")
    version: Optional[str] = Field(None, max_length=20, description="Version for version-specific prompt generation")


class InternalUserUpdateRequest(BaseModel):
    first_name: Optional[str] = Field(None, min_length=1, max_length=255)
    last_name: Optional[str] = Field(None, min_length=1, max_length=255)
    contact_no: Optional[str] = Field(None, max_length=20)
    designation: Optional[str] = Field(None, max_length=100)
    user_type: Optional[str] = Field(None, description="'internal_user' or 'admin'")
    database_master_id: Optional[str] = None
    is_active: Optional[bool] = None
    version: Optional[str] = Field(None, max_length=20, description="Version for version-specific prompt generation")


class InternalUserResponse(BaseModel):
    id: str
    first_name: str
    last_name: str
    name: str
    email: str
    contact_no: Optional[str]
    designation: Optional[str]
    user_type: str
    database_master_id: Optional[str]
    version: Optional[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime
    last_login_at: Optional[datetime]


class InternalUserCreateResponse(BaseModel):
    """Response when creating user - includes generated password."""
    success: bool
    user: dict
    password: str
    message: str


# ======================== Internal User Management Endpoints ========================

@router.post("/internal-users", response_model=InternalUserCreateResponse)
async def create_internal_user(
    request: InternalUserCreateRequest,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    Create a new internal user (admin only).
    
    - Generates a random password
    - Returns the generated password (admin should give this to the user)
    """
    try:
        service = InternalUserService(db)
        user, generated_password = await service.create_user(
            first_name=request.first_name,
            last_name=request.last_name,
            email=request.email,
            contact_no=request.contact_no,
            designation=request.designation,
            user_type=request.user_type,
            database_master_id=request.database_master_id,
            version=request.version,
        )
        
        logger.info(f"Admin {admin.email} created internal user: {user.email}")
        
        return InternalUserCreateResponse(
            success=True,
            user=user.to_dict(),
            password=generated_password,
            message="User created successfully. Please provide the password to the user."
        )
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Error creating internal user: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to create user")


@router.get("/internal-users")
async def list_internal_users(
    active_only: bool = True,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    List all internal users (admin only).
    
    - active_only: Filter to show only active users (default True)
    """
    try:
        service = InternalUserService(db)
        users = await service.get_all_users(active_only=active_only)
        
        return {
            "success": True,
            "count": len(users),
            "data": [user.to_dict() for user in users]
        }
    except Exception as e:
        logger.error(f"Error listing internal users: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to list users")


@router.get("/internal-users/{user_id}")
async def get_internal_user(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """Get a specific internal user by ID (admin only)."""
    try:
        service = InternalUserService(db)
        user = await service.get_user_by_id(user_id)
        
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        
        return {
            "success": True,
            "data": user.to_dict()
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching internal user: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch user")


@router.put("/internal-users/{user_id}")
async def update_internal_user(
    user_id: str,
    request: InternalUserUpdateRequest,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """Update an internal user (admin only)."""
    try:
        service = InternalUserService(db)
        user = await service.update_user(
            user_id=user_id,
            first_name=request.first_name,
            last_name=request.last_name,
            contact_no=request.contact_no,
            designation=request.designation,
            user_type=request.user_type,
            is_active=request.is_active,
            database_master_id=request.database_master_id,
            version=request.version,
        )
        
        logger.info(f"Admin {admin.email} updated internal user: {user.email}")
        
        return {
            "success": True,
            "data": user.to_dict()
        }
    except ResourceNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Error updating internal user: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to update user")


@router.post("/internal-users/{user_id}/reset-password")
async def reset_internal_user_password(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    Reset password for an internal user (admin only).
    
    - Generates a new random password
    - Returns the new password (admin should give this to the user)
    """
    try:
        service = InternalUserService(db)
        user, new_password = await service.reset_password(user_id)
        
        logger.info(f"Admin {admin.email} reset password for user: {user.email}")
        
        return {
            "success": True,
            "user_id": str(user.id),
            "email": user.email,
            "password": new_password,
            "message": "Password reset successfully. Please provide the new password to the user."
        }
    except ResourceNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    except Exception as e:
        logger.error(f"Error resetting password: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to reset password")


@router.delete("/internal-users/{user_id}")
async def delete_internal_user(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    Deactivate an internal user (admin only).
    
    Soft-deletes by setting is_active to False.
    """
    try:
        service = InternalUserService(db)
        user = await service.deactivate_user(user_id)
        
        logger.info(f"Admin {admin.email} deactivated internal user: {user.email}")
        
        return {
            "success": True,
            "message": f"User {user.email} has been deactivated"
        }
    except ResourceNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    except Exception as e:
        logger.error(f"Error deactivating internal user: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to deactivate user")


# ======================== Database Management Request/Response Models ========================

class DatabaseCreateRequest(BaseModel):
    db_name: str = Field(..., min_length=1, max_length=255)
    database_url: str = Field(..., min_length=10, max_length=1000)
    db_type: str = Field(..., description="'client_db' or 'internal_db'")
    is_active: bool = Field(True)
    # Internal DB config fields (only for internal_db type)
    database_name: Optional[str] = Field(None, max_length=255)
    database_type: Optional[str] = Field(None, max_length=50)
    version: Optional[str] = Field(None, max_length=20)
    description: Optional[str] = None
    database_schema: Optional[str] = None
    allowed_tables: Optional[str] = None


class DatabaseUpdateRequest(BaseModel):
    db_name: Optional[str] = Field(None, min_length=1, max_length=255)
    database_url: Optional[str] = Field(None, min_length=10, max_length=1000)
    db_type: Optional[str] = Field(None, description="'client_db' or 'internal_db'")
    is_active: Optional[bool] = None
    # Internal DB config fields
    database_name: Optional[str] = Field(None, max_length=255)
    database_type: Optional[str] = Field(None, max_length=50)
    version: Optional[str] = Field(None, max_length=20)
    description: Optional[str] = None
    database_schema: Optional[str] = None
    allowed_tables: Optional[str] = None


class DatasetCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    description: Optional[str] = None


class UserDatasetAccessRequest(BaseModel):
    can_read: bool = True
    can_write: bool = False
    is_allowed: bool = True


# ======================== Database Management Endpoints ========================

@router.post("/databases")
async def create_database(
    request: DatabaseCreateRequest,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """Create a new database entry in database_master."""
    try:
        service = DatabaseService(db)
        database = await service.create_database(
            db_name=request.db_name,
            database_url=request.database_url,
            db_type=request.db_type,
            is_active=request.is_active,
            database_name=request.database_name,
            database_type=request.database_type,
            version=request.version,
            description=request.description,
            database_schema=request.database_schema,
            allowed_tables=request.allowed_tables,
        )
        
        logger.info(f"Admin {admin.email} created database: {database.db_name}")
        
        return {
            "success": True,
            "data": database.to_dict()
        }
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Error creating database: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to create database")


@router.get("/databases")
async def list_databases(
    active_only: bool = True,
    db_type: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """List all databases from database_master."""
    try:
        service = DatabaseService(db)
        databases = await service.get_all_databases(active_only=active_only, db_type=db_type)
        
        return {
            "success": True,
            "count": len(databases),
            "data": [d.to_dict() for d in databases]
        }
    except Exception as e:
        logger.error(f"Error listing databases: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to list databases")


@router.get("/databases/{database_id}")
async def get_database(
    database_id: str,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """Get a specific database by ID."""
    try:
        service = DatabaseService(db)
        database = await service.get_database_by_id(database_id)
        
        if not database:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database not found")
        
        return {
            "success": True,
            "data": database.to_dict()
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching database: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch database")


@router.put("/databases/{database_id}")
async def update_database(
    database_id: str,
    request: DatabaseUpdateRequest,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """Update a database entry."""
    try:
        service = DatabaseService(db)
        database = await service.update_database(database_id, **request.model_dump(exclude_none=True))
        
        logger.info(f"Admin {admin.email} updated database: {database.db_name}")
        
        return {
            "success": True,
            "data": database.to_dict()
        }
    except ResourceNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database not found")
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Error updating database: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to update database")


@router.delete("/databases/{database_id}")
async def delete_database(
    database_id: str,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """Delete (deactivate) a database entry."""
    try:
        service = DatabaseService(db)
        await service.delete_database(database_id)
        
        logger.info(f"Admin {admin.email} deleted database: {database_id}")
        
        return {
            "success": True,
            "message": f"Database {database_id} has been deactivated"
        }
    except ResourceNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database not found")
    except Exception as e:
        logger.error(f"Error deleting database: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to delete database")


@router.post("/databases/{database_id}/refresh-schema")
async def refresh_database_schema(
    database_id: str,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user)
):
    """
    Connect to the real database and re-read its actual schema, overwriting
    the stored (hand-typed) database_schema / allowed_tables text.

    Note: SQL generation already reads the live schema at query time on its
    own and only falls back to the stored text if the database can't be
    reached — this endpoint exists to keep that stored fallback copy (and
    what's shown in the admin UI) in sync with reality too.
    """
    try:
        service = DatabaseService(db)
        config = await service.refresh_schema_from_source(database_id)

        logger.info(f"Admin {admin.email} refreshed live schema for database: {database_id}")

        return {
            "success": True,
            "data": config.to_dict(),
            "message": "Schema refreshed from the live database.",
        }
    except ResourceNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Database not found")
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except DatabaseError as e:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))
    except Exception as e:
        logger.error(f"Error refreshing database schema: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to refresh schema")


# ======================== Dataset Access Control Endpoints ========================

@router.post("/datasets")
async def create_dataset(
    request: DatasetCreateRequest,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user),
):
    """Create a dataset for internal company usage."""
    try:
        dataset = Dataset(
            name=request.name,
            description=request.description,
            owner_type="internal",
            owner_user_id=admin.id,
            is_active=True,
        )
        db.add(dataset)
        await db.commit()
        await db.refresh(dataset)
        return {
            "success": True,
            "data": {
                "id": str(dataset.id),
                "name": dataset.name,
                "description": dataset.description,
                "owner_type": dataset.owner_type,
                "is_active": dataset.is_active,
            },
        }
    except Exception as e:
        await db.rollback()
        logger.error(f"Error creating dataset: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to create dataset")


@router.get("/datasets")
async def list_datasets(
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user),
):
    """List all active datasets."""
    try:
        result = await db.execute(select(Dataset).where(Dataset.is_active == True).order_by(Dataset.created_at.desc()))
        datasets = result.scalars().all()
        return {
            "success": True,
            "count": len(datasets),
            "data": [
                {
                    "id": str(d.id),
                    "name": d.name,
                    "description": d.description,
                    "owner_type": d.owner_type,
                    "owner_user_id": str(d.owner_user_id) if d.owner_user_id else None,
                    "owner_client_id": str(d.owner_client_id) if d.owner_client_id else None,
                    "is_active": d.is_active,
                }
                for d in datasets
            ],
        }
    except Exception as e:
        logger.error(f"Error listing datasets: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to list datasets")


@router.post("/internal-users/{user_id}/dataset-access/{dataset_id}")
async def grant_or_update_internal_user_dataset_access(
    user_id: str,
    dataset_id: str,
    request: UserDatasetAccessRequest,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user),
):
    """Grant/update internal user access to a dataset."""
    try:
        user_uuid = UUID(user_id)
        dataset_uuid = UUID(dataset_id)

        user_result = await db.execute(select(InternalUser).where(InternalUser.id == user_uuid, InternalUser.is_active == True))
        user = user_result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=404, detail="Internal user not found")

        dataset_result = await db.execute(select(Dataset).where(Dataset.id == dataset_uuid, Dataset.is_active == True))
        dataset = dataset_result.scalar_one_or_none()
        if not dataset:
            raise HTTPException(status_code=404, detail="Dataset not found")

        access_result = await db.execute(
            select(InternalUserDatasetAccess).where(
                InternalUserDatasetAccess.user_id == user_uuid,
                InternalUserDatasetAccess.dataset_id == dataset_uuid,
            )
        )
        access = access_result.scalar_one_or_none()

        if access is None:
            access = InternalUserDatasetAccess(
                user_id=user_uuid,
                dataset_id=dataset_uuid,
                can_read=request.can_read,
                can_write=request.can_write,
                is_allowed=request.is_allowed,
                created_by=admin.id,
            )
            db.add(access)
        else:
            access.can_read = request.can_read
            access.can_write = request.can_write
            access.is_allowed = request.is_allowed
            access.created_by = admin.id

        await db.commit()
        await db.refresh(access)

        return {
            "success": True,
            "data": {
                "id": str(access.id),
                "user_id": str(access.user_id),
                "dataset_id": str(access.dataset_id),
                "can_read": access.can_read,
                "can_write": access.can_write,
                "is_allowed": access.is_allowed,
            },
        }
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        logger.error(f"Error granting dataset access: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to grant dataset access")


@router.delete("/internal-users/{user_id}/dataset-access/{dataset_id}")
async def revoke_internal_user_dataset_access(
    user_id: str,
    dataset_id: str,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user),
):
    """Revoke internal user access to a dataset."""
    try:
        user_uuid = UUID(user_id)
        dataset_uuid = UUID(dataset_id)

        result = await db.execute(
            select(InternalUserDatasetAccess).where(
                InternalUserDatasetAccess.user_id == user_uuid,
                InternalUserDatasetAccess.dataset_id == dataset_uuid,
            )
        )
        access = result.scalar_one_or_none()
        if not access:
            raise HTTPException(status_code=404, detail="Access mapping not found")

        await db.delete(access)
        await db.commit()

        return {"success": True, "message": "Dataset access revoked"}
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        logger.error(f"Error revoking dataset access: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to revoke dataset access")


@router.get("/internal-users/{user_id}/dataset-access")
async def list_internal_user_dataset_access(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    admin: InternalUser = Depends(require_admin_user),
):
    """List dataset permissions for an internal user."""
    try:
        user_uuid = UUID(user_id)

        result = await db.execute(
            select(InternalUserDatasetAccess, Dataset)
            .join(Dataset, InternalUserDatasetAccess.dataset_id == Dataset.id)
            .where(InternalUserDatasetAccess.user_id == user_uuid)
            .order_by(InternalUserDatasetAccess.created_at.desc())
        )
        rows = result.all()
        return {
            "success": True,
            "count": len(rows),
            "data": [
                {
                    "dataset_id": str(access.dataset_id),
                    "dataset_name": dataset.name,
                    "can_read": access.can_read,
                    "can_write": access.can_write,
                    "is_allowed": access.is_allowed,
                    "updated_at": access.updated_at.isoformat() if access.updated_at else None,
                }
                for access, dataset in rows
            ],
        }
    except Exception as e:
        logger.error(f"Error listing dataset access: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to list dataset access")