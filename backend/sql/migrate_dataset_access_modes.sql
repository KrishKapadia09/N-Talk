-- Adds dataset ownership, internal-user access control, and external default dataset support
-- Run with: psql -U postgres -d Chatbot -f backend/sql/migrate_dataset_access_modes.sql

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

ALTER TABLE datasets ADD COLUMN IF NOT EXISTS description TEXT NULL;
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS owner_type VARCHAR(50);
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS owner_user_id UUID NULL REFERENCES internal_users(id) ON DELETE SET NULL;
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS owner_client_id UUID NULL REFERENCES client_masters(id) ON DELETE SET NULL;
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS created_at TIMESTAMP NOT NULL DEFAULT NOW();
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP NOT NULL DEFAULT NOW();

UPDATE datasets SET owner_type = COALESCE(owner_type, 'internal');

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

ALTER TABLE client_masters ADD COLUMN IF NOT EXISTS default_dataset_id UUID NULL REFERENCES datasets(id) ON DELETE SET NULL;

ALTER TABLE documents ADD COLUMN IF NOT EXISTS dataset_id UUID NULL REFERENCES datasets(id) ON DELETE SET NULL;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS uploaded_by_user_id UUID NULL REFERENCES internal_users(id) ON DELETE SET NULL;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS uploaded_by_client_id UUID NULL REFERENCES client_masters(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_chat_sessions_client_id ON chat_sessions(client_id);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_dataset_id ON chat_sessions(dataset_id);
CREATE INDEX IF NOT EXISTS idx_documents_dataset_id ON documents(dataset_id);
CREATE INDEX IF NOT EXISTS idx_datasets_owner_user ON datasets(owner_user_id);
CREATE INDEX IF NOT EXISTS idx_datasets_owner_client ON datasets(owner_client_id);
CREATE INDEX IF NOT EXISTS idx_internal_user_dataset_access_user ON internal_user_dataset_access(user_id);
CREATE INDEX IF NOT EXISTS idx_internal_user_dataset_access_dataset ON internal_user_dataset_access(dataset_id);
