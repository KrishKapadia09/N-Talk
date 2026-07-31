from app.models.document import Document, DocumentChunk
from app.models.session import ChatMessage, ChatSession
from app.models.client import ClientMaster
from app.models.analytics import APIUsageAnalytics
from app.models.db_prompt import DBPrompt
from app.models.system_prompt import SystemPrompt
from app.models.internal_user import InternalUser
from app.models.database_master import DatabaseMaster
from app.models.internal_db_config import InternalDBConfig
from app.models.dataset_access import Dataset, InternalUserDatasetAccess
from app.models.sql_example import SQLExample  # was missing — blank DB never got this table

__all__ = [
    "Document", "DocumentChunk",
    "ChatMessage", "ChatSession",
    "ClientMaster",
    "APIUsageAnalytics",
    "DBPrompt",
    "SystemPrompt",
    "InternalUser",
    "DatabaseMaster",
    "InternalDBConfig",
    "Dataset",
    "InternalUserDatasetAccess",
    "SQLExample",
]