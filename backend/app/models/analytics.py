"""API usage analytics model for tracking client API requests."""
from datetime import datetime, timezone
import uuid

from sqlalchemy import Column, DateTime, String, Integer, Text, Float, ForeignKey, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class APIUsageAnalytics(Base):
    """Analytics model for tracking client API usage."""
    __tablename__ = "api_usage_analytics"
    __table_args__ = (
        Index("idx_analytics_client_created", "client_id", "created_at"),
        Index("idx_analytics_user_created", "user_id", "created_at"),
    )
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    # Foreign key relationships (at least one should be set)
    client_id = Column(UUID(as_uuid=True), ForeignKey('client_masters.id'), nullable=True, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey('internal_users.id'), nullable=True, index=True)
    
    # Request Information
    endpoint = Column(String(255), nullable=False, index=True)  # e.g., "/api/v1/sql/generate"
    method = Column(String(10), nullable=False)  # GET, POST, PUT, DELETE, etc.
    
    # Query/Request Details
    query_type = Column(String(50), nullable=False, index=True)  # 'sql', 'chat', 'document_qa', 'document_upload'
    
    # Response Information
    status_code = Column(Integer, nullable=False, index=True)
    response_time_ms = Column(Float, nullable=False)  # Response time in milliseconds
    
    # Resource Usage
    rows_affected = Column(Integer, default=0)
    data_size_bytes = Column(Integer, default=0)
    
    # Error Information
    error_message = Column(Text, nullable=True)
    
    # Request Headers (for debugging)
    user_agent = Column(String(500), nullable=True)
    ip_address = Column(String(45), nullable=True)
    
    # Metadata
    request_id = Column(String(100), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    
    def __repr__(self):
        return f"<APIUsageAnalytics(id={self.id}, client_id={self.client_id}, endpoint={self.endpoint}, status={self.status_code})>"
    
    def to_dict(self):
        """Convert model to dictionary."""
        return {
            "id": str(self.id),
            "client_id": str(self.client_id) if self.client_id else None,
            "user_id": str(self.user_id) if self.user_id else None,
            "endpoint": self.endpoint,
            "method": self.method,
            "query_type": self.query_type,
            "status_code": self.status_code,
            "response_time_ms": self.response_time_ms,
            "rows_affected": self.rows_affected,
            "data_size_bytes": self.data_size_bytes,
            "error_message": self.error_message,
            "user_agent": self.user_agent,
            "ip_address": self.ip_address,
            "request_id": self.request_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
