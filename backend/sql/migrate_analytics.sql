-- API Usage Analytics Migration
-- Run with: psql -U postgres -d postgres -f backend/sql/migrate_analytics.sql

CREATE TABLE IF NOT EXISTS api_usage_analytics (
    id UUID PRIMARY KEY,
    
    -- Foreign key relationships (at least one should be set)
    client_id UUID NULL,
    CONSTRAINT fk_analytics_client FOREIGN KEY (client_id) REFERENCES client_masters(id) ON DELETE CASCADE,
    user_id UUID NULL,
    CONSTRAINT fk_analytics_user FOREIGN KEY (user_id) REFERENCES internal_users(id) ON DELETE CASCADE,
    
    -- Request Information
    endpoint VARCHAR(255) NOT NULL,
    method VARCHAR(10) NOT NULL,
    
    -- Query/Request Details
    query_type VARCHAR(50) NOT NULL,
    
    -- Response Information
    status_code INTEGER NOT NULL,
    response_time_ms FLOAT NOT NULL,
    
    -- Resource Usage
    rows_affected INTEGER DEFAULT 0,
    data_size_bytes INTEGER DEFAULT 0,
    
    -- Error Information
    error_message TEXT NULL,
    
    -- Request Headers (for debugging)
    user_agent VARCHAR(500) NULL,
    ip_address VARCHAR(45) NULL,
    
    -- Metadata
    request_id VARCHAR(100) NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Create indexes for performance
CREATE INDEX IF NOT EXISTS idx_api_usage_client_id ON api_usage_analytics(client_id);
CREATE INDEX IF NOT EXISTS idx_api_usage_user_id ON api_usage_analytics(user_id);
CREATE INDEX IF NOT EXISTS idx_api_usage_endpoint ON api_usage_analytics(endpoint);
CREATE INDEX IF NOT EXISTS idx_api_usage_query_type ON api_usage_analytics(query_type);
CREATE INDEX IF NOT EXISTS idx_api_usage_status_code ON api_usage_analytics(status_code);
CREATE INDEX IF NOT EXISTS idx_api_usage_created_at ON api_usage_analytics(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_api_usage_request_id ON api_usage_analytics(request_id);
CREATE INDEX IF NOT EXISTS idx_api_usage_client_created ON api_usage_analytics(client_id, created_at DESC);

-- Create index for error filtering
CREATE INDEX IF NOT EXISTS idx_api_usage_errors ON api_usage_analytics(error_message, created_at DESC) 
WHERE error_message IS NOT NULL;

-- Add comments
COMMENT ON TABLE api_usage_analytics IS 'Analytics table for tracking client API usage and performance metrics';
COMMENT ON COLUMN api_usage_analytics.client_id IS 'Foreign key reference to client_masters table';
COMMENT ON COLUMN api_usage_analytics.response_time_ms IS 'Response time in milliseconds';
COMMENT ON COLUMN api_usage_analytics.data_size_bytes IS 'Size of response data in bytes';
COMMENT ON COLUMN api_usage_analytics.query_type IS 'Type of query: sql, chat, document_qa, document_upload';

