"""
Seed script — creates a demo user with known credentials.

Usage (inside container or with DATABASE_URL set):
    python scripts/seed.py

Demo credentials (also listed in README):
    email: demo@medverify.com
    password: Demo1234!
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy import select

from app.core.config import settings
from app.core.security import hash_password
from app.models.user import User

DEMO_EMAIL = "demo@medverify.com"
DEMO_PASSWORD = "Demo1234!"
LEGACY_DEMO_EMAIL = "demo@medverify.local"


async def seed() -> None:
    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    Session = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    hashed = hash_password(DEMO_PASSWORD)

    async with Session() as db:
        result = await db.execute(select(User).where(User.email == DEMO_EMAIL))
        existing = result.scalar_one_or_none()

        if existing:
            existing.hashed_password = hashed
            await db.commit()
            print(f"Demo user already exists (password reset): {DEMO_EMAIL}")
        else:
            legacy = await db.execute(select(User).where(User.email == LEGACY_DEMO_EMAIL))
            legacy_user = legacy.scalar_one_or_none()
            if legacy_user:
                legacy_user.email = DEMO_EMAIL
                legacy_user.hashed_password = hashed
                await db.commit()
                print(f"Migrated demo user to: {DEMO_EMAIL} / {DEMO_PASSWORD}")
            else:
                user = User(email=DEMO_EMAIL, hashed_password=hashed)
                db.add(user)
                await db.commit()
                print(f"Created demo user: {DEMO_EMAIL} / {DEMO_PASSWORD}")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
