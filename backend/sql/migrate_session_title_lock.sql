-- Add title_locked flag to chat_sessions so generated titles stop
-- changing once a proper one has been picked (or 3 user turns pass).
ALTER TABLE chat_sessions
ADD COLUMN IF NOT EXISTS title_locked BOOLEAN NOT NULL DEFAULT FALSE;