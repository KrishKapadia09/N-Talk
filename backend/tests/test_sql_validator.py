import pytest
from app.utils.sql_validator import SQLValidator

def test_sql_validator_valid_select():
    """Test standard SELECT queries are valid."""
    query = "SELECT id, name FROM users"
    is_valid, error = SQLValidator.validate(query)
    assert is_valid is True
    assert error is None

def test_sql_validator_with_clause():
    """Test queries starting with WITH are valid."""
    query = "WITH temp AS (SELECT id FROM users) SELECT * FROM temp"
    is_valid, error = SQLValidator.validate(query)
    assert is_valid is True
    assert error is None

def test_sql_validator_forbidden_keywords():
    """Test updates/deletes/drops are rejected."""
    queries = [
        "DELETE FROM users",
        "UPDATE users SET name = 'bad'",
        "DROP TABLE users",
        "INSERT INTO users (name) VALUES ('bad')",
        "ALTER TABLE users ADD COLUMN age INT",
    ]
    for q in queries:
        is_valid, error = SQLValidator.validate(q)
        assert is_valid is False
        assert "Forbidden keyword" in error or "SELECT and WITH" in error

def test_sql_validator_dangerous_patterns():
    """Test dangerous patterns are rejected."""
    queries = [
        "SELECT * FROM users INTO OUTFILE 'file.txt'",
        "SELECT * FROM users; DROP TABLE clients",
    ]
    for q in queries:
        is_valid, error = SQLValidator.validate(q)
        assert is_valid is False
        assert "Dangerous pattern" in error or "Multiple statements" in error

def test_sql_validator_allowlisted_tables():
    """Test table allowlist restriction."""
    query = "SELECT * FROM users"
    # Allowlist includes 'users' -> valid
    is_valid, error = SQLValidator.validate(query, allowed_tables=["users", "documents"])
    assert is_valid is True

    # Allowlist does not include 'users' -> invalid
    is_valid, error = SQLValidator.validate(query, allowed_tables=["documents"])
    assert is_valid is False
    assert "Tables not in allowlist" in error

def test_sql_validator_allowlisted_columns():
    """Test column allowlist restriction."""
    query = "SELECT secret_key FROM users"
    # Allowlist does not include 'secret_key' -> invalid
    is_valid, error = SQLValidator.validate(
        query, 
        allowed_tables=["users"], 
        allowed_columns=["id", "name"]
    )
    assert is_valid is False
    assert "Columns not in allowlist" in error

def test_sql_validator_add_limit():
    """Test that limits are appended or clamped."""
    # Append LIMIT
    q1 = "SELECT * FROM users"
    assert SQLValidator.add_limit(q1, max_rows=100) == "SELECT * FROM users LIMIT 100"

    # Clamp high LIMIT
    q2 = "SELECT * FROM users LIMIT 500"
    assert SQLValidator.add_limit(q2, max_rows=100) == "SELECT * FROM users LIMIT 100"

    # Keep low LIMIT
    q3 = "SELECT * FROM users LIMIT 50"
    assert SQLValidator.add_limit(q3, max_rows=100) == "SELECT * FROM users LIMIT 50"
