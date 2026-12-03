"""Shared test fixtures: in-memory database, encryption key, seeded plans."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
import pytest_asyncio

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("BOT_TOKEN", "123456:test-token-for-tests")
os.environ.setdefault("ADMIN_IDS", "111111111")
os.environ.setdefault("ENCRYPTION_KEY", "test-encryption-key-32-chars-long!!")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite://")


@pytest_asyncio.fixture
async def db_session():
    """Provide a fresh in-memory database session for each test."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from database import models as db_models
    from database import repositories as repo

    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(db_models.Base.metadata.create_all)

    factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    async with factory() as session:
        await repo.seed_default_plans(session)
        await session.commit()
        yield session

    await engine.dispose()


@pytest.fixture
def encryption_service():
    from services.encryption import EncryptionService

    return EncryptionService("test-encryption-key-32-chars-long!!")