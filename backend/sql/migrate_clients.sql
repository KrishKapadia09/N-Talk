-- Client Master Database Migration
-- Run with: psql -U postgres -d postgres -f backend/sql/migrate_clients.sql

CREATE TABLE IF NOT EXISTS client_masters (
    id UUID PRIMARY KEY,
    
    -- Client Information
    client_name VARCHAR(255) NOT NULL UNIQUE,
    client_email VARCHAR(255) NULL,
    client_website_url VARCHAR(500) NULL,
    
    -- Connection Details
    ip_address VARCHAR(45) NOT NULL,
    port_no INTEGER NULL,
    
    -- Database Access Control
    database_access BOOLEAN NOT NULL DEFAULT TRUE,
    database_master_id UUID REFERENCES database_master(id) ON DELETE SET NULL,
    
    -- Database Configuration (nullable for database_access=false)
    database_type VARCHAR(50) NULL,
    version VARCHAR(20) NULL,
    database_description TEXT NULL,
    database_schema TEXT NULL,
    allowed_tables TEXT NULL,
    
    -- Security
    security_token VARCHAR(500) NOT NULL UNIQUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    
    -- Documentation
    instructions TEXT NULL,
    
    -- Metadata
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
    last_accessed_at TIMESTAMP NULL
);

-- Create indexes for performance
CREATE INDEX IF NOT EXISTS idx_client_masters_client_name ON client_masters(client_name);
CREATE INDEX IF NOT EXISTS idx_client_masters_client_email ON client_masters(client_email);
CREATE INDEX IF NOT EXISTS idx_client_masters_security_token ON client_masters(security_token);
CREATE INDEX IF NOT EXISTS idx_client_masters_is_active ON client_masters(is_active);
CREATE INDEX IF NOT EXISTS idx_client_masters_database_type ON client_masters(database_type);
CREATE INDEX IF NOT EXISTS idx_client_masters_ip_address ON client_masters(ip_address);

-- Create trigger to auto-update updated_at timestamp
CREATE OR REPLACE FUNCTION update_client_masters_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trigger_client_masters_updated_at
BEFORE UPDATE ON client_masters
FOR EACH ROW
EXECUTE FUNCTION update_client_masters_updated_at();

-- Add comment to table
COMMENT ON TABLE client_masters IS 'Master database for storing client API access configurations and authentication tokens';
COMMENT ON COLUMN client_masters.client_email IS 'Optional client login/contact email used for portal access and communication';
COMMENT ON COLUMN client_masters.security_token IS 'Unique token used for client authentication via API';
COMMENT ON COLUMN client_masters.database_schema IS 'JSON formatted database schema for the client database';
COMMENT ON COLUMN client_masters.allowed_tables IS 'JSON array of allowed tables for SQL generation';
