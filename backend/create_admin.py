import asyncio
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.internal_user import InternalUser
from app.services.internal_user_service import pwd_context


async def main():
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(InternalUser).where(
                InternalUser.email == "admin@example.com"
            )
        )
        user = result.scalar_one_or_none()

        hashed_password = pwd_context.hash("admin123")

        if user:
            user.password = hashed_password
            user.user_type = "admin"
            user.is_active = True
            user.first_name = "Admin"
            user.last_name = "User"
            user.designation = "System Administrator"
            print("Existing admin updated.")
        else:
            user = InternalUser(
                first_name="Admin",
                last_name="User",
                email="admin@example.com",
                contact_no=None,
                designation="System Administrator",
                user_type="admin",
                password=hashed_password,
                is_active=True,
            )
            db.add(user)
            print("Admin user created.")

        await db.commit()
        print("\nLogin Credentials")
        print("-----------------")
        print("Email    : admin@example.com")
        print("Password : admin123")


if __name__ == "__main__":
    asyncio.run(main())