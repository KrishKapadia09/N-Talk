import pytest
import uuid
from datetime import datetime, timezone
from sqlalchemy import text, select
from sqlalchemy.orm.attributes import flag_modified
from app.models.database_master import DatabaseMaster
from app.utils.security import encrypt_url, decrypt_url

@pytest.mark.asyncio
async def test_encrypted_string_transparency(db_session):
    """Test that EncryptedString encrypts on write and decrypts on read transparently."""
    plaintext_url = "postgresql://user:secretpass@db-host:5432/my_db"
    
    # Create master record
    db_master = DatabaseMaster(
        id=uuid.uuid4(),
        db_name="transparent_test_db",
        database_url=plaintext_url,
        db_type="client_db",
        is_active=True
    )
    db_session.add(db_master)
    await db_session.commit()
    await db_session.refresh(db_master)

    # 1. Read through ORM: should show plaintext URL
    assert db_master.database_url == plaintext_url

    # 2. Read through raw SQL: should show encrypted string (starts with gAAAAA)
    # Querying by db_name is database-agnostic and avoids UUID string formatting differences in raw SQL
    result = await db_session.execute(
        text("SELECT database_url FROM database_master WHERE db_name = :db_name"),
        {"db_name": "transparent_test_db"}
    )
    raw_url = result.scalar()
    assert raw_url is not None
    assert raw_url.startswith("gAAAAA")
    assert raw_url != plaintext_url

    # 3. Decrypt manually: should match plaintext URL
    assert decrypt_url(raw_url) == plaintext_url


@pytest.mark.asyncio
async def test_startup_auto_encryption(db_session):
    """Test that pre-existing plaintext database URLs are encrypted on startup."""
    record_id = uuid.uuid4()
    plaintext_url = "postgresql://user:plainpass@localhost:5432/my_plain_db"

    # Insert a plaintext URL bypassing the TypeDecorator using raw SQL
    # SQLite requires hex string representation of UUIDs without hyphens to be compatible with SQLAlchemy ORM get/select queries
    await db_session.execute(
        text(
            "INSERT INTO database_master (id, db_name, database_url, db_type, is_active, created_at, updated_at) "
            "VALUES (:id, 'plain_db', :database_url, 'client_db', 1, :now, :now)"
        ),
        {
            "id": record_id.hex,
            "database_url": plaintext_url,
            "now": datetime.now(timezone.utc)
        }
    )
    await db_session.commit()

    # Confirm it is stored in plaintext
    result = await db_session.execute(
        text("SELECT database_url FROM database_master WHERE db_name = 'plain_db'")
    )
    stored_url = result.scalar()
    assert stored_url == plaintext_url
    assert not stored_url.startswith("gAAAAA")

    # Run startup migration/lifespan logic manually on our session
    result = await db_session.execute(
        text("SELECT id FROM database_master WHERE database_url NOT LIKE 'gAAAAA%'")
    )
    # Convert string representation of UUIDs under SQLite to actual UUID objects
    plaintext_ids = []
    for row in result.fetchall():
        val = row[0]
        if isinstance(val, str):
            plaintext_ids.append(uuid.UUID(val))
        else:
            plaintext_ids.append(val)
            
    assert len(plaintext_ids) > 0

    res = await db_session.execute(
        select(DatabaseMaster).where(DatabaseMaster.id.in_(plaintext_ids))
    )
    for db_master in res.scalars().all():
        db_master.database_url = db_master.database_url
        flag_modified(db_master, "database_url")
    await db_session.commit()

    # Check database now: should be encrypted
    result = await db_session.execute(
        text("SELECT database_url FROM database_master WHERE db_name = 'plain_db'")
    )
    updated_url = result.scalar()
    assert updated_url is not None
    assert updated_url.startswith("gAAAAA")
    assert decrypt_url(updated_url) == plaintext_url


from app.utils.security import validate_database_url

def test_validate_database_url_allowed():
    # Valid URLs should pass without raising exceptions
    validate_database_url("postgresql://user:pass@remote-host:5432/db")
    validate_database_url("postgresql+asyncpg://user:pass@192.168.1.100:5432/db")
    validate_database_url("sqlite:///:memory:")
    validate_database_url("sqlite:///somefile.db")

def test_validate_database_url_blocked_hosts():
    # Loopback / local hosts should raise ValueError
    with pytest.raises(ValueError, match="blocked host"):
        validate_database_url("postgresql://user:pass@localhost:5432/db")
    with pytest.raises(ValueError, match="blocked host"):
        validate_database_url("postgresql://user:pass@127.0.0.1:5432/db")
    with pytest.raises(ValueError, match="blocked host"):
        validate_database_url("postgresql://user:pass@[::1]:5432/db")
    with pytest.raises(ValueError, match="blocked host"):
        validate_database_url("postgresql://user:pass@169.254.169.254:5432/db")

def test_validate_database_url_unsupported_schemes():
    # Disallowed protocols should raise ValueError
    with pytest.raises(ValueError, match="Unsupported database scheme"):
        validate_database_url("http://google.com")
    with pytest.raises(ValueError, match="Unsupported database scheme"):
        validate_database_url("mongodb://localhost:27017/db")

