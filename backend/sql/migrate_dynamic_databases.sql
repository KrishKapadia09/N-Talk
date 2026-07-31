-- Dynamic Database Migration
-- Creates database_master and internal_db_config tables
-- Run with: psql -U postgres -d postgres -f backend/sql/migrate_dynamic_databases.sql

-- 1. Create database_master table
CREATE TABLE IF NOT EXISTS database_master (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    -- Database Information
    db_name VARCHAR(255) NOT NULL,
    database_url VARCHAR(500) NOT NULL,
    db_type VARCHAR(50) NOT NULL CHECK (db_type IN ('client_db', 'internal_db')),
    
    -- Status
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    
    -- Metadata
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_database_master_db_name ON database_master(db_name);
CREATE INDEX IF NOT EXISTS idx_database_master_db_type ON database_master(db_type);
CREATE INDEX IF NOT EXISTS idx_database_master_is_active ON database_master(is_active);

-- Auto-update trigger
CREATE OR REPLACE FUNCTION update_database_master_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trigger_database_master_updated_at ON database_master;
CREATE TRIGGER trigger_database_master_updated_at
BEFORE UPDATE ON database_master
FOR EACH ROW
EXECUTE FUNCTION update_database_master_updated_at();

-- 2. Create internal_db_config table
CREATE TABLE IF NOT EXISTS internal_db_config (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    -- Foreign key to database_master
    database_master_id UUID NOT NULL REFERENCES database_master(id) ON DELETE CASCADE,
    
    -- Database Configuration (used for dynamic prompt generation)
    database_name VARCHAR(255) NOT NULL,
    database_type VARCHAR(50) NOT NULL,  -- PostgreSQL, MySQL, Oracle, MSSQL, SQLite
    version VARCHAR(20) NOT NULL,
    description TEXT,
    database_schema TEXT NOT NULL,       -- JSON or formatted schema definition
    allowed_tables TEXT NOT NULL,        -- JSON array of allowed table names
    
    -- Metadata
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_internal_db_config_master_id ON internal_db_config(database_master_id);

-- Auto-update trigger
CREATE OR REPLACE FUNCTION update_internal_db_config_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trigger_internal_db_config_updated_at ON internal_db_config;
CREATE TRIGGER trigger_internal_db_config_updated_at
BEFORE UPDATE ON internal_db_config
FOR EACH ROW
EXECUTE FUNCTION update_internal_db_config_updated_at();

-- Comments
COMMENT ON TABLE database_master IS 'Master table for managing all database connections (client and internal)';
COMMENT ON TABLE internal_db_config IS 'Configuration for internal databases used by internal users for SQL generation';
COMMENT ON COLUMN database_master.db_type IS 'Type of database: client_db (for API clients) or internal_db (for internal users)';
COMMENT ON COLUMN internal_db_config.database_schema IS 'JSON formatted database schema for dynamic prompt generation';
COMMENT ON COLUMN internal_db_config.allowed_tables IS 'JSON array of allowed tables for SQL generation';
