-- Chatbot database bootstrap
-- Run with: psql -U postgres -d postgres -f backend/sql/init_database.sql

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS chat_sessions (
    id UUID PRIMARY KEY,
    mode VARCHAR(20) NOT NULL,
    title VARCHAR(255) NOT NULL,
    parent_session_id UUID NULL REFERENCES chat_sessions(id) ON DELETE SET NULL,
    branched_from_message_id UUID NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id UUID PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL,
    mode VARCHAR(20) NOT NULL,
    content TEXT NOT NULL,
    metadata_json JSONB NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS documents (
    id UUID PRIMARY KEY,
    filename VARCHAR(255) NOT NULL,
    file_type VARCHAR(50) NOT NULL,
    file_path VARCHAR(500) NOT NULL,
    file_size INTEGER NOT NULL,
    session_id UUID NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    dataset_id UUID NULL,
    uploaded_by_user_id UUID NULL,
    uploaded_by_client_id UUID NULL,
    chunk_count INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS document_chunks (
    id UUID PRIMARY KEY,
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding VECTOR(768),
    chunk_length INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_sessions_mode ON chat_sessions(mode);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_parent_session_id ON chat_sessions(parent_session_id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_session_id ON chat_messages(session_id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_mode ON chat_messages(mode);
CREATE INDEX IF NOT EXISTS idx_documents_session_id ON documents(session_id);
CREATE INDEX IF NOT EXISTS idx_document_chunks_document_id ON document_chunks(document_id);

CREATE TABLE IF NOT EXISTS datasets (
    id UUID PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    description TEXT NULL,
    owner_type VARCHAR(50) NOT NULL,
    owner_user_id UUID NULL REFERENCES internal_users(id) ON DELETE SET NULL,
    owner_client_id UUID NULL REFERENCES client_masters(id) ON DELETE SET NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS internal_user_dataset_access (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES internal_users(id) ON DELETE CASCADE,
    dataset_id UUID NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    can_read BOOLEAN NOT NULL DEFAULT TRUE,
    can_write BOOLEAN NOT NULL DEFAULT FALSE,
    is_allowed BOOLEAN NOT NULL DEFAULT TRUE,
    created_by UUID NULL REFERENCES internal_users(id) ON DELETE SET NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_internal_user_dataset_access UNIQUE (user_id, dataset_id)
);

ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS client_id UUID NULL REFERENCES client_masters(id) ON DELETE CASCADE;
ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS dataset_id UUID NULL REFERENCES datasets(id) ON DELETE SET NULL;
ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS parent_session_id UUID NULL REFERENCES chat_sessions(id) ON DELETE SET NULL;
ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS branched_from_message_id UUID NULL;

ALTER TABLE client_masters ADD COLUMN IF NOT EXISTS default_dataset_id UUID NULL REFERENCES datasets(id) ON DELETE SET NULL;

ALTER TABLE documents ADD COLUMN IF NOT EXISTS dataset_id UUID NULL REFERENCES datasets(id) ON DELETE SET NULL;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS uploaded_by_user_id UUID NULL REFERENCES internal_users(id) ON DELETE SET NULL;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS uploaded_by_client_id UUID NULL REFERENCES client_masters(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_chat_sessions_client_id ON chat_sessions(client_id);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_dataset_id ON chat_sessions(dataset_id);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_parent_session_id ON chat_sessions(parent_session_id);
CREATE INDEX IF NOT EXISTS idx_documents_dataset_id ON documents(dataset_id);
CREATE INDEX IF NOT EXISTS idx_datasets_owner_user ON datasets(owner_user_id);
CREATE INDEX IF NOT EXISTS idx_datasets_owner_client ON datasets(owner_client_id);
CREATE INDEX IF NOT EXISTS idx_internal_user_dataset_access_user ON internal_user_dataset_access(user_id);
CREATE INDEX IF NOT EXISTS idx_internal_user_dataset_access_dataset ON internal_user_dataset_access(dataset_id);

-- Optional: improves vector search on larger datasets
CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding_ivfflat
ON document_chunks USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
