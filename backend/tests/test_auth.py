import pytest
import pytest_asyncio
from sqlalchemy import delete
from app.models.internal_user import InternalUser
from app.services.internal_user_service import pwd_context

@pytest_asyncio.fixture
async def auth_user(db_session):
    """Seed a test admin user directly in the database."""
    # Delete any existing users to prevent UNIQUE constraint failures due to persistent test database connections
    await db_session.execute(delete(InternalUser))
    await db_session.commit()
    
    hashed_pwd = pwd_context.hash("SecurePass1")
    user = InternalUser(
        first_name="Admin",
        last_name="Test",
        email="admin@example.com",
        user_type="admin",
        password=hashed_pwd,
        is_active=True
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user

@pytest.mark.asyncio
async def test_login_success(client, auth_user):
    """Test successful user login."""
    response = await client.post(
        "/ntalk/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "SecurePass1"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["user"]["email"] == "admin@example.com"
    assert "session_token" in client.cookies

@pytest.mark.asyncio
async def test_login_failure(client, auth_user):
    """Test login failure with wrong credentials."""
    response = await client.post(
        "/ntalk/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "WrongPassword"}
    )
    assert response.status_code == 401
    assert "session_token" not in client.cookies

@pytest.mark.asyncio
async def test_me_authenticated(client, auth_user):
    """Test /me endpoint when user is authenticated."""
    # Login first to set the cookie
    login_resp = await client.post(
        "/ntalk/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "SecurePass1"}
    )
    assert login_resp.status_code == 200

    response = await client.get("/ntalk/api/v1/auth/me")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["user"]["email"] == "admin@example.com"

@pytest.mark.asyncio
async def test_me_unauthenticated(client):
    """Test /me endpoint when user is not authenticated."""
    client.cookies.clear()
    response = await client.get("/ntalk/api/v1/auth/me")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert data["user"] is None

@pytest.mark.asyncio
async def test_change_password_success(client, auth_user):
    """Test successful password change."""
    # Login first
    await client.post(
        "/ntalk/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "SecurePass1"}
    )

    response = await client.post(
        "/ntalk/api/v1/auth/change-password",
        json={"new_password": "NewSecurePass2"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True

    # Test login with new password
    client.cookies.clear()
    login_resp = await client.post(
        "/ntalk/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "NewSecurePass2"}
    )
    assert login_resp.status_code == 200

@pytest.mark.asyncio
async def test_change_password_validation(client, auth_user):
    """Test password strength validation errors."""
    await client.post(
        "/ntalk/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "SecurePass1"}
    )

    # Missing uppercase/digit
    response = await client.post(
        "/ntalk/api/v1/auth/change-password",
        json={"new_password": "simplepassword"}
    )
    assert response.status_code == 422  # validation error from pydantic

@pytest.mark.asyncio
async def test_logout(client, auth_user):
    """Test logout clears the cookie."""
    await client.post(
        "/ntalk/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "SecurePass1"}
    )
    assert "session_token" in client.cookies

    response = await client.post("/ntalk/api/v1/auth/logout")
    assert response.status_code == 200
    # Cookie should be removed or deleted
    assert client.cookies.get("session_token") is None
