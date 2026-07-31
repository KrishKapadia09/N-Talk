"""Custom exceptions and error handlers."""
from typing import Optional, Dict, Any
from fastapi import HTTPException, status


class APIException(HTTPException):
    """Base API exception."""
    
    def __init__(
        self,
        detail: str,
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        error_code: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(status_code=status_code, detail=detail)
        self.error_code = error_code or "INTERNAL_ERROR"
        self.data = data or {}


class ValidationError(APIException):
    """Validation error."""
    
    def __init__(self, detail: str, data: Optional[Dict[str, Any]] = None):
        super().__init__(
            detail=detail,
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            error_code="VALIDATION_ERROR",
            data=data,
        )


class ResourceNotFoundError(APIException):
    """Resource not found error."""
    
    def __init__(self, resource: str, resource_id: str):
        super().__init__(
            detail=f"{resource} with id {resource_id} not found",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="RESOURCE_NOT_FOUND",
        )


class RateLimitError(APIException):
    """Rate limit exceeded error."""
    
    def __init__(self, detail: str = "Rate limit exceeded"):
        super().__init__(
            detail=detail,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            error_code="RATE_LIMIT_EXCEEDED",
        )


class ServiceUnavailableError(APIException):
    """Service unavailable error."""
    
    def __init__(self, service: str, detail: Optional[str] = None):
        msg = f"{service} service is temporarily unavailable"
        if detail:
            msg += f": {detail}"
        super().__init__(
            detail=msg,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="SERVICE_UNAVAILABLE",
        )


class InvalidSQLError(ValidationError):
    """Invalid SQL error."""
    
    def __init__(self, detail: str):
        super().__init__(
            detail=f"Invalid SQL query: {detail}",
            data={"error_type": "sql_validation"},
        )


class DatabaseError(APIException):
    """Database operation error."""
    
    def __init__(self, detail: str):
        super().__init__(
            detail=f"Database error: {detail}",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code="DATABASE_ERROR",
        )


class EmbeddingError(APIException):
    """Embedding generation error."""
    
    def __init__(self, detail: str):
        super().__init__(
            detail=f"Embedding error: {detail}",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="EMBEDDING_ERROR",
        )


class LLMError(APIException):
    """LLM (Ollama) error."""
    
    def __init__(self, detail: str):
        super().__init__(
            detail=f"LLM service error: {detail}",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="LLM_ERROR",
        )
