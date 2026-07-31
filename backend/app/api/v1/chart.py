"""Chart generation API endpoint for external clients."""
import logging
import time
from typing import Optional, List, Dict, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, BackgroundTasks
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.client import ClientMaster
from app.services.analytics_service import AnalyticsService, track_api_usage_background
from app.services.session_service import SessionService
from app.services.sql_service import SQLService
from app.utils.client_auth import get_authenticated_client

logger = logging.getLogger(__name__)
router = APIRouter()


class ChartGenerateRequest(BaseModel):
    """Request model for chart generation."""
    user_query: str = Field(..., min_length=1, max_length=5000, description="Original user query")
    columns: List[str] = Field(..., min_items=1, description="Column names from the data")
    sample_data: List[Dict[str, Any]] = Field(..., min_items=1, description="Sample data rows")
    session_id: Optional[str] = Field(None, description="Session ID from SQL generation for conversation continuity")


class ChartGenerateResponse(BaseModel):
    """Response model for chart generation - minimal format for clients."""
    chart: Optional[Dict[str, Any]] = None
    session_id: Optional[str] = None
    error: Optional[str] = None


@router.post("/generate", response_model=ChartGenerateResponse)
async def generate_chart(
    http_request: Request,
    request: ChartGenerateRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    client: ClientMaster = Depends(get_authenticated_client),
):
    """
    Generate chart configuration from user query and data.
    
    **Authentication Required**: X-Client-Token header
    
    This endpoint is designed for clients who:
    1. Used the SQL generation API to get SQL query
    2. Executed the SQL on their own database
    3. Want to generate chart configuration for visualization
    
    By providing the same session_id from SQL generation, the conversation context is maintained.
    
    **Request Parameters:**
    - user_query: The original natural language query
    - columns: List of column names in the result data
    - sample_data: Sample rows from the query result (first few rows recommended)
    - session_id: Optional session ID from SQL generation for continuity
    
    **Response:**
    - success: Whether chart generation was successful
    - chart: Chart configuration (type, chart details, description)
    - session_id: The session ID used/created
    - error: Error message if generation failed
    """
    start_time = time.time()
    result = {"success": False}
    session_id = None
    status_code = 200
    error_message = None
    response_data_size = 0
    
    try:
        # Validate session if provided
        session_service = SessionService(db)
        
        if request.session_id:
            try:
                UUID(request.session_id)
                session = await session_service.get_session(request.session_id)
                if session:
                    session_id = request.session_id
                else:
                    logger.warning(f"Session not found: {request.session_id}, auto-creating new one")
            except (ValueError, Exception) as e:
                logger.warning(f"Invalid session_id format: {request.session_id}: {str(e)}")
        
        # Auto-create session if not provided or invalid
        if not session_id:
            session = await session_service.create_session(mode="sql", title="Chart Generation Session")
            session_id = str(session.id)
            logger.info(f"Auto-created session for chart generation: {session_id}")
        
        # Save user query to session
        await session_service.save_message(
            session_id=session_id,
            role="user",
            mode="sql",
            content=f"[Chart Request] {request.user_query}",
            metadata_json={
                "type": "chart_request",
                "columns": request.columns,
                "row_count": len(request.sample_data)
            }
        )
        
        # Generate chart configuration using SQLService
        sql_service = SQLService(db_session=db)
        chart_config = await sql_service.generate_chart_config(
            user_query=request.user_query,
            columns=request.columns,
            rows=request.sample_data
        )
        
        if chart_config:
            result = {
                "chart": chart_config,
                "session_id": session_id
            }
            response_data_size = len(jsonable_encoder(result))
            
            # Save assistant response to session
            await session_service.save_message(
                session_id=session_id,
                role="assistant",
                mode="sql",
                content="Chart configuration generated successfully",
                metadata_json=jsonable_encoder(result)
            )
            
            logger.info(f"Chart generated for client:{client.client_name}")
            return result
        else:
            error_msg = "Failed to generate chart configuration"
            result = {
                "error": error_msg,
                "session_id": session_id
            }
            response_data_size = len(jsonable_encoder(result))
            
            # Save error response to session
            await session_service.save_message(
                session_id=session_id,
                role="assistant",
                mode="sql",
                content=error_msg,
                metadata_json=result
            )
            
            logger.warning(f"Chart generation failed for client:{client.client_name}")
            status_code = 400
            error_message = error_msg
            raise HTTPException(status_code=400, detail=error_msg)
    
    except HTTPException:
        raise
    except Exception as e:
        status_code = 500
        error_message = str(e)
        logger.error(f"Chart generation endpoint error: {str(e)}")
        error_msg = "Internal server error during chart generation"
        
        # Try to save error to session if we have one
        if session_id:
            try:
                await session_service.save_message(
                    session_id=session_id,
                    role="assistant",
                    mode="sql",
                    content=error_msg,
                    metadata_json={"error": str(e)}
                )
            except Exception:
                pass
        
        raise HTTPException(status_code=500, detail=error_msg)
    finally:
        # Track analytics
        try:
            response_time_ms = (time.time() - start_time) * 1000
            background_tasks.add_task(
                track_api_usage_background,
                endpoint="/api/v1/chart/generate",
                method=http_request.method,
                query_type="chart_generation",
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=0,
                data_size_bytes=response_data_size,
                error_message=error_message,
                user_agent=http_request.headers.get("user-agent"),
                ip_address=http_request.client.host if http_request.client else None,
                client_id=str(client.id) if client else None,
                request_id=getattr(http_request.state, "request_id", None),
            )
        except Exception as e:
            logger.error(f"Failed to schedule analytics for chart generation: {str(e)}")
