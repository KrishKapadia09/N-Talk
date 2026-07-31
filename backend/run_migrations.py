"""
Run every backend/sql/*.sql file, in dependency order, against
whatever DATABASE_URL points to. Safe on a blank DB (fresh install)
AND safe to re-run on an existing one — every script uses
CREATE TABLE IF NOT EXISTS / ADD COLUMN IF NOT EXISTS / ON CONFLICT
DO NOTHING, so nothing double-creates or double-inserts.

Order matters because of foreign keys:
  1. init_database.sql          - chat_sessions, chat_messages, vector ext
  2. migrate_clients.sql        - client_masters
  3. migrate_dynamic_databases.sql - database_master, internal_db_config
  4. migrate_internal_users.sql - internal_users (FK -> database_master)
  5. migrate_analytics.sql      - api_usage_analytics (FK -> clients/users)
  6. migrate_dataset_access_modes.sql - datasets (FK -> users/clients)
  7. migrate_db_prompts_ENHANCED.sql  - db_prompts + seed prompts
     (migrate_db_prompts.sql, the non-enhanced version, is intentionally
     skipped — superseded, would just lose the ON CONFLICT race)
  8. migrate_system_prompts.sql - system_prompts + seed prompts
  9. migrate_join_cardinality_rule.sql - patches db_prompts rows from #7
  10. migrate_session_pin_feedback.sql - alter chat_sessions/messages
  11. migrate_user_version.sql  - alter internal_users
  12. migrate_session_title_lock.sql - alter chat_sessions (title_locked)

sql_examples table is NOT here (no .sql file for it) — backend/setup.py
creates it via SQLAlchemy create_all instead. Run this script BEFORE
setup.py.
"""
import sys
from pathlib import Path

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.core.config import settings  # noqa: E402

SQL_DIR = Path(__file__).resolve().parent / "sql"

MIGRATION_ORDER = [
    "init_database.sql",
    "migrate_clients.sql",
    "migrate_dynamic_databases.sql",
    "migrate_internal_users.sql",
    "migrate_analytics.sql",
    "migrate_dataset_access_modes.sql",
    "migrate_db_prompts_ENHANCED.sql",
    "migrate_system_prompts.sql",
    "migrate_join_cardinality_rule.sql",
    "migrate_session_pin_feedback.sql",
    "migrate_user_version.sql",
    "migrate_session_title_lock.sql",
]


def get_sync_url() -> str:
    url = settings.DATABASE_URL
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


def main():
    conn = psycopg2.connect(get_sync_url())
    conn.autocommit = True
    cur = conn.cursor()

    try:
        for filename in MIGRATION_ORDER:
            path = SQL_DIR / filename
            if not path.exists():
                print(f"skip (not found): {filename}")
                continue
            sql_text = path.read_text(encoding="utf-8")
            print(f"running: {filename}")
            cur.execute(sql_text)
            print(f"  ok")
    finally:
        cur.close()
        conn.close()

    print("\nall migrations applied.")


if __name__ == "__main__":
    main()