-- Migration for existing installs to add session/history support.
-- Run with: psql -U postgres -d postgres -f backend/sql/migrate_to_sessions.sql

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

ALTER TABLE documents ADD COLUMN IF NOT EXISTS session_id UUID;

INSERT INTO chat_sessions (id, mode, title, created_at, updated_at)
VALUES (
    '00000000-0000-0000-0000-000000000001',
    'document',
    'Migrated Documents',
    NOW(),
    NOW()
)
ON CONFLICT (id) DO NOTHING;

UPDATE documents
SET session_id = '00000000-0000-0000-0000-000000000001'
WHERE session_id IS NULL;

ALTER TABLE documents ALTER COLUMN session_id SET NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'fk_documents_session_id'
    ) THEN
        ALTER TABLE documents
        ADD CONSTRAINT fk_documents_session_id
        FOREIGN KEY (session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE;
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'fk_document_chunks_document_id'
    ) THEN
        ALTER TABLE document_chunks
        ADD CONSTRAINT fk_document_chunks_document_id
        FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_chat_sessions_mode ON chat_sessions(mode);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_parent_session_id ON chat_sessions(parent_session_id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_session_id ON chat_messages(session_id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_mode ON chat_messages(mode);
CREATE INDEX IF NOT EXISTS idx_documents_session_id ON documents(session_id);
CREATE INDEX IF NOT EXISTS idx_document_chunks_document_id ON document_chunks(document_id);

ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS parent_session_id UUID NULL REFERENCES chat_sessions(id) ON DELETE SET NULL;
ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS branched_from_message_id UUID NULL;

CREATE INDEX IF NOT EXISTS idx_chat_sessions_parent_session_id ON chat_sessions(parent_session_id);
