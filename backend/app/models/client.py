"""Client master model for API access management."""
from datetime import datetime, timezone
import uuid

from sqlalchemy import Column, DateTime, String, Integer, Text, Boolean, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class ClientMaster(Base):
    """Client master database for API access and authentication."""
    __tablename__ = "client_masters"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    # Client Information
    client_name = Column(String(255), nullable=False, unique=True, index=True)
    client_email = Column(String(255), nullable=True, index=True)
    client_website_url = Column(String(500), nullable=True)
    
    # Connection Details
    ip_address = Column(String(45), nullable=False)
    port_no = Column(Integer, nullable=True)
    
    # Database Access Control
    database_access = Column(Boolean, default=True, nullable=False)
    database_master_id = Column(UUID(as_uuid=True), ForeignKey("database_master.id", ondelete="SET NULL"), nullable=True, index=True)
    default_dataset_id = Column(UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True, index=True)
    assigned_database = relationship("DatabaseMaster", foreign_keys=[database_master_id])
    
    # Database Configuration (nullable when database_access=false)
    database_type = Column(String(50), nullable=True)
    version = Column(String(20), nullable=True)
    database_description = Column(Text, nullable=True)
    database_schema = Column(Text, nullable=True)
    allowed_tables = Column(Text, nullable=True)
    
    # Security
    security_token = Column(String(500), nullable=False, unique=True, index=True)
    is_active = Column(Boolean, default=True, nullable=False)
    
    # Documentation
    instructions = Column(Text, nullable=True)
    
    # Metadata
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)
    last_accessed_at = Column(DateTime(timezone=True), nullable=True)
    
    def __repr__(self):
        return f"<ClientMaster(id={self.id}, client_name={self.client_name}, database_type={self.database_type})>"
    
    def to_dict(self):
        """Convert model to dictionary."""
        return {
            "id": str(self.id),
            "client_name": self.client_name,
            "client_email": self.client_email,
            "client_website_url": self.client_website_url,
            "ip_address": self.ip_address,
            "port_no": self.port_no,
            "database_access": self.database_access,
            "database_master_id": str(self.database_master_id) if self.database_master_id else None,
            "default_dataset_id": str(self.default_dataset_id) if self.default_dataset_id else None,
            "database_type": self.database_type,
            "version": self.version,
            "database_description": self.database_description,
            "database_schema": self.database_schema,
            "allowed_tables": self.allowed_tables,
            "is_active": self.is_active,
            "instructions": self.instructions,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "last_accessed_at": self.last_accessed_at.isoformat() if self.last_accessed_at else None,
        }
