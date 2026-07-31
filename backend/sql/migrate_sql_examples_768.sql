CREATE EXTENSION IF NOT EXISTS vector;

-- if table not exist yet, create fresh:
CREATE TABLE IF NOT EXISTS sql_examples (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    question TEXT NOT NULL,
    sql TEXT NOT NULL,
    tables_used TEXT[],
    embedding vector(768) NOT NULL,
    had_repair INTEGER NOT NULL DEFAULT 0,
    feedback VARCHAR(10),
    usage_count INTEGER NOT NULL DEFAULT 0,
    dataset_id UUID REFERENCES datasets(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- if table exist with wrong dim (384), no safe cast possible, must rebuild:
-- TRUNCATE TABLE sql_examples;
-- ALTER TABLE sql_examples ALTER COLUMN embedding TYPE vector(768);

CREATE INDEX IF NOT EXISTS sql_examples_embedding_idx
    ON sql_examples USING ivfflat (embedding vector_cosine_ops);