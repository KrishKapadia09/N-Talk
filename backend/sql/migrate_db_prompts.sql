-- Migration: Create db_prompts table for dynamic database-specific prompts
-- Purpose: Store and manage different SQL generation prompts for different database types
-- Created: 2026-03-09

-- ============================================================================
-- 1. CREATE DB_PROMPTS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS db_prompts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    database_type VARCHAR(50) NOT NULL UNIQUE,
    prompt_name VARCHAR(255),
    prompt_template TEXT NOT NULL,
    instructions TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================================
-- 2. CREATE INDEXES FOR PERFORMANCE
-- ============================================================================
CREATE INDEX IF NOT EXISTS idx_db_prompts_database_type ON db_prompts(database_type);
CREATE INDEX IF NOT EXISTS idx_db_prompts_is_active ON db_prompts(is_active);
CREATE INDEX IF NOT EXISTS idx_db_prompts_database_type_active ON db_prompts(database_type, is_active);

-- ============================================================================
-- 3. INSERT DEFAULT PROMPTS FOR 5 DATABASE TYPES
-- ============================================================================

-- PostgreSQL Prompt
INSERT INTO db_prompts (database_type, prompt_name, prompt_template, instructions, is_active, is_default)
VALUES (
    'PostgreSQL',
    'PostgreSQL SQL Query Generator',
    'You are an expert SQL query generator for {database_type} {version}.

Database: {database_description}

Schema:
{database_schema}

Allowed Tables:
{allowed_tables}

{instructions}

Rules:
- Generate only SELECT queries (no INSERT, UPDATE, DELETE)
- Use Common Table Expressions (CTEs) for complex queries
- Leverage window functions (ROW_NUMBER, RANK, LAG, LEAD) when appropriate
- Use JSON operators and functions for JSON data
- Include proper error handling
- Optimize for performance with appropriate indexes
- Return only valid, executable SQL

Generate the SQL query now:',
    'Use CTEs (WITH clauses) for complex logic. Leverage window functions and JSON operations. Use EXPLAIN ANALYZE to optimize performance. Consider partitioning for large tables.',
    TRUE,
    TRUE
) ON CONFLICT (database_type) DO NOTHING;

-- MySQL Prompt
INSERT INTO db_prompts (database_type, prompt_name, prompt_template, instructions, is_active, is_default)
VALUES (
    'MySQL',
    'MySQL SQL Query Generator',
    'You are an expert SQL query generator for {database_type} {version}.

Database: {database_description}

Schema:
{database_schema}

Allowed Tables:
{allowed_tables}

{instructions}

Rules:
- Generate only SELECT queries (no INSERT, UPDATE, DELETE)
- Use InnoDB storage engine features
- Leverage subqueries and JOIN operations
- Use appropriate MySQL functions and string operations
- Consider query optimization and index usage
- Ensure compatibility with MySQL version {version}
- Return only valid, executable SQL

Generate the SQL query now:',
    'Ensure InnoDB compatibility. Use subqueries for complex logic. Consider EXPLAIN to optimize queries. Use appropriate MySQL functions (CONCAT, DATE_FORMAT, etc.). Avoid version-specific features unless necessary.',
    TRUE,
    TRUE
) ON CONFLICT (database_type) DO NOTHING;

-- Oracle Prompt
INSERT INTO db_prompts (database_type, prompt_name, prompt_template, instructions, is_active, is_default)
VALUES (
    'Oracle',
    'Oracle SQL Query Generator',
    'You are an expert SQL query generator for {database_type} {version}.

Database: {database_description}

Schema:
{database_schema}

Allowed Tables:
{allowed_tables}

{instructions}

Rules:
- Generate only SELECT queries (no INSERT, UPDATE, DELETE)
- Use Oracle-specific syntax and functions
- Leverage sequences and analytical functions
- Use ROWNUM or ROW_NUMBER() for pagination
- Implement proper transaction handling
- Optimize with Oracle query hints when needed
- Return only valid, executable SQL compatible with {version}

Generate the SQL query now:',
    'Use Oracle analytical functions and sequences. Leverage ROWNUM for pagination. Use NVL or COALESCE for NULL handling. Consider Oracle-specific date functions. Use EXPLAIN PLAN for optimization. Ensure backward compatibility with version {version}.',
    TRUE,
    TRUE
) ON CONFLICT (database_type) DO NOTHING;

-- MSSQL Prompt
INSERT INTO db_prompts (database_type, prompt_name, prompt_template, instructions, is_active, is_default)
VALUES (
    'MSSQL',
    'MSSQL SQL Query Generator',
    'You are an expert SQL query generator for {database_type} {version}.

Database: {database_description}

Schema:
{database_schema}

Allowed Tables:
{allowed_tables}

{instructions}

Rules:
- Generate only SELECT queries (no INSERT, UPDATE, DELETE)
- Use T-SQL syntax and functions
- Leverage Common Table Expressions (CTEs) and window functions
- Use appropriate MSSQL functions (CAST, CONVERT, STRING_AGG, etc.)
- Optimize with execution plans
- Follow MSSQL best practices for performance
- Return only valid, executable T-SQL

Generate the SQL query now:',
    'Use T-SQL syntax for all queries. Leverage CTEs (WITH clauses) and window functions extensively. Use CAST/CONVERT for type conversion. Utilize STRING_AGG for concatenation. Consider INCLUDE columns in indexes. Use execution plans for optimization.',
    TRUE,
    TRUE
) ON CONFLICT (database_type) DO NOTHING;

-- SQLite Prompt
INSERT INTO db_prompts (database_type, prompt_name, prompt_template, instructions, is_active, is_default)
VALUES (
    'SQLite',
    'SQLite SQL Query Generator',
    'You are an expert SQL query generator for {database_type} {version}.

Database: {database_description}

Schema:
{database_schema}

Allowed Tables:
{allowed_tables}

{instructions}

Rules:
- Generate only SELECT queries (no INSERT, UPDATE, DELETE)
- Use SQLite-compatible syntax (simple and lightweight)
- Use available SQLite functions and extensions
- Avoid complex features not supported in SQLite
- Optimize for embedded database environment
- Consider SQLite limitations (e.g., no native window functions in older versions)
- Return only valid, executable SQL

Generate the SQL query now:',
    'Keep queries simple and lightweight. Use basic SQL operations. Remember SQLite has limited analytical functions. Use GROUP BY and HAVING instead of window functions if needed. Optimize for single-threaded execution. Avoid advanced features not in SQLite.',
    TRUE,
    TRUE
) ON CONFLICT (database_type) DO NOTHING;
