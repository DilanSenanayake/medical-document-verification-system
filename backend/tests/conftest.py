"""
Shared pytest fixtures.
Uses an in-memory SQLite database (via aiosqlite) for fast unit tests.
For integration tests that require pgvector, spin up the full docker-compose stack.
"""
import asyncio
import uuid
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.user import User
from app.core.security import hash_password, create_access_token

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="session")
async def engine():
    eng = create_async_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
    async with eng.begin() as conn:
        # SQLite doesn't support pgvector; skip Vector columns gracefully
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db(engine) -> AsyncGenerator[AsyncSession, None]:
    Session = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as session:
        yield session


@pytest_asyncio.fixture
async def client(db: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    async def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def user_a(db: AsyncSession) -> User:
    u = User(email=f"user_a_{uuid.uuid4().hex[:6]}@test.com", hashed_password=hash_password("password"))
    db.add(u)
    await db.commit()
    await db.refresh(u)
    return u


@pytest_asyncio.fixture
async def user_b(db: AsyncSession) -> User:
    u = User(email=f"user_b_{uuid.uuid4().hex[:6]}@test.com", hashed_password=hash_password("password"))
    db.add(u)
    await db.commit()
    await db.refresh(u)
    return u


def make_token(user: User) -> str:
    return create_access_token(str(user.id))
