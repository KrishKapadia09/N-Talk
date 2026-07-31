-- Migration: add pin support for sessions, feedback support for messages
-- Run after migrate_to_sessions.sql

ALTER TABLE chat_sessions
    ADD COLUMN IF NOT EXISTS pinned BOOLEAN NOT NULL DEFAULT FALSE;

CREATE INDEX IF NOT EXISTS idx_chat_sessions_pinned ON chat_sessions (pinned);

-- feedback stored as its own column rather than buried in metadata_json —
-- makes it queryable for analytics (e.g. "which responses get thumbs down")
ALTER TABLE chat_messages
    ADD COLUMN IF NOT EXISTS feedback VARCHAR(10);
    -- values: 'up', 'down', NULL (no feedback given)

CREATE INDEX IF NOT EXISTS idx_chat_messages_feedback ON chat_messages (feedback)
    WHERE feedback IS NOT NULL;