-- Migration: Add version column to internal_users table
-- This column allows admins to set a version per-user for version-specific prompt generation
-- The user version overrides the database config version when passed to the LLM

-- Add version column (nullable, max 20 chars, matching the model)
ALTER TABLE internal_users
ADD COLUMN IF NOT EXISTS version VARCHAR(20) DEFAULT NULL;

-- Verify the column was added
SELECT column_name, data_type, is_nullable, character_maximum_length
FROM information_schema.columns
WHERE table_name = 'internal_users' AND column_name = 'version';
