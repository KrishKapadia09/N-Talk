"""Utility functions for integrating client configuration with SQL generation."""
import logging
import json
from typing import Optional, Tuple
from sqlalchemy.orm import Session

from app.services.client_service import ClientService
from app.utils.prompts import generate_dynamic_sql_prompt
from app.utils.errors import ResourceNotFoundError, ValidationError

logger = logging.getLogger(__name__)


def get_client_config_and_prompt(
    db: Session,
    client_token: str,
) -> Tuple[Optional[dict], Optional[str]]:
    """
    Fetch client configuration and generate dynamic SQL prompt.
    
    This function retrieves the client's database configuration from the
    client_masters table and generates a customized SQL prompt based on
    that configuration.
    
    Args:
        db: Database session
        client_token: Client's security token
        
    Returns:
        Tuple of (client_config_dict, dynamic_sql_prompt)
        Returns (None, None) if client not found or error occurs
    """
    try:
        client_service = ClientService(db)
        client = client_service.get_client_by_token(client_token)
        
        if not client:
            logger.warning(f"Client not found for token: {client_token[:10]}...")
            return None, None
        
        # Convert client to dict for easier access
        client_config = client.to_dict()
        
        # Generate dynamic prompt based on client configuration
        try:
            dynamic_prompt = generate_dynamic_sql_prompt(
                database_type=client.database_type,
                version=client.version,
                database_schema=client.database_schema,
                allowed_tables=client.allowed_tables,
                database_description=client.database_description,
                instructions=client.instructions,
            )
            
            logger.info(f"Generated dynamic prompt for client: {client.client_name}")
            return client_config, dynamic_prompt
        
        except Exception as e:
            logger.error(f"Error generating dynamic prompt for client {client.client_name}: {str(e)}")
            return client_config, None
    
    except Exception as e:
        logger.error(f"Error fetching client configuration: {str(e)}")
        return None, None


def validate_allowed_tables(sql_query: str, allowed_tables_json: str) -> Tuple[bool, Optional[str]]:
    """
    Validate that SQL query only uses allowed tables.
    
    Args:
        sql_query: SQL query to validate
        allowed_tables_json: JSON string containing allowed table names
        
    Returns:
        Tuple of (is_valid, error_message)
    """
    try:
        # Parse allowed tables from JSON
        allowed_tables = json.loads(allowed_tables_json)
        
        if not isinstance(allowed_tables, list):
            allowed_tables = [allowed_tables]
        
        # Convert to lowercase for case-insensitive comparison
        allowed_tables_lower = [t.lower().strip() for t in allowed_tables]
        
        # Simple table extraction from SQL (case-insensitive)
        # This is a basic check - more sophisticated parsing can be added later
        sql_upper = sql_query.upper()
        
        # Common SQL keywords to exclude
        keywords = [
            "SELECT", "FROM", "WHERE", "JOIN", "LEFT", "RIGHT", "INNER", "OUTER",
            "ON", "AND", "OR", "NOT", "INSERT", "UPDATE", "DELETE", "CREATE", "DROP",
            "ALTER", "TABLE", "AS", "WITH", "CASE", "WHEN", "THEN", "ELSE", "END",
            "ORDER", "GROUP", "BY", "HAVING", "LIMIT", "OFFSET", "DISTINCT", "ALL",
            "UNION", "INTERSECT", "EXCEPT", "VALUES", "IN", "EXISTS", "BETWEEN",
            "LIKE", "ISNULL", "COALESCE", "CAST", "CONVERT", "CROSS", "NATURAL",
        ]
        
        # Extract potential table names (simplified approach)
        import re
        # Look for table names after FROM and JOIN keywords
        from_pattern = r'\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)'
        matches = re.findall(from_pattern, sql_upper)
        
        if not matches:
            # Query might be invalid but let validator handle it
            return True, None
        
        # Check if all found tables are in allowed list
        for table in matches:
            table_lower = table.lower().strip()
            if table_lower not in allowed_tables_lower:
                error_msg = f"Table '{table}' is not in the allowed tables list: {allowed_tables}"
                logger.warning(error_msg)
                return False, error_msg
        
        return True, None
    
    except json.JSONDecodeError as e:
        logger.error(f"Error parsing allowed_tables JSON: {str(e)}")
        return False, f"Invalid allowed_tables configuration: {str(e)}"
    except Exception as e:
        logger.error(f"Error validating allowed tables: {str(e)}")
        return False, f"Error validating tables: {str(e)}"
