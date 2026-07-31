-- Migration script for internal users and hybrid authentication
-- Run this against your PostgreSQL database

-- 1. Create internal_users table
CREATE TABLE IF NOT EXISTS internal_users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    first_name VARCHAR(255) NOT NULL,
    last_name VARCHAR(255) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    contact_no VARCHAR(20),
    designation VARCHAR(100),
    user_type VARCHAR(50) NOT NULL DEFAULT 'internal_user',
    password VARCHAR(255) NOT NULL,
    database_master_id UUID REFERENCES database_master(id) ON DELETE SET NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    last_login_at TIMESTAMP WITH TIME ZONE
);

-- Create index on email for faster lookups
CREATE INDEX IF NOT EXISTS idx_internal_users_email ON internal_users(email);
-- Create index on user_type for filtering
CREATE INDEX IF NOT EXISTS idx_internal_users_user_type ON internal_users(user_type);
-- Create index on database_master_id
CREATE INDEX IF NOT EXISTS idx_internal_users_database_master_id ON internal_users(database_master_id);

-- 2. Add user_id column to chat_sessions table
ALTER TABLE chat_sessions 
ADD COLUMN IF NOT EXISTS user_id UUID REFERENCES internal_users(id) ON DELETE CASCADE;

-- Create index on user_id for faster session lookups
CREATE INDEX IF NOT EXISTS idx_chat_sessions_user_id ON chat_sessions(user_id);

-- 3. Create or update the default admin user (password: admin123)
-- SECURITY: the password column stores a bcrypt hash, never plaintext.
-- Storing plaintext here would defeat hashing entirely — the app's
-- pwd_context.verify() checks bcrypt.checkpw() first, and a raw
-- plaintext value in this column previously fell through to an
-- (unsafe) plaintext-comparison fallback, meaning the default admin
-- account was effectively unhashed. The value below is a real bcrypt
-- hash (cost factor 12) of "admin123" — regenerate your own with:
--   python -c "import bcrypt; print(bcrypt.hashpw(b'admin123', bcrypt.gensalt(rounds=12)).decode())"
-- Note: In production, replace this with a secure, unique password before deployment.
INSERT INTO internal_users (first_name, last_name, email, contact_no, designation, user_type, password, is_active)
VALUES (
    'Admin',
    'User',
    'admin@example.com',
    NULL,
    'System Administrator',
    'admin',
    '$2b$12$iuh2FHQ4I/SW65F3o1utl.eoH6SjZN2a8cldmcg2nNl5VEhUZ0Wn2',
    TRUE
) ON CONFLICT (email) DO UPDATE SET
    first_name = EXCLUDED.first_name,
    last_name = EXCLUDED.last_name,
    contact_no = EXCLUDED.contact_no,
    designation = EXCLUDED.designation,
    user_type = EXCLUDED.user_type,
    password = EXCLUDED.password,
    is_active = EXCLUDED.is_active,
    updated_at = NOW();

-- 4. Print confirmation
DO $$
BEGIN
    RAISE NOTICE 'Migration completed successfully!';
    RAISE NOTICE 'Default admin user ready: admin@example.com (password: admin123)';
    RAISE NOTICE 'IMPORTANT: Change the admin password immediately after first login!';
END $$;