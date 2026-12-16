"""Async SQLAlchemy engine and session factory for BRPH."""

from __future__ import annotations

from collections.abc import AsyncIterator
import os

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool


def get_database_url() -> str:
    """Return PostgreSQL asyncpg connection URL from environment."""
    return os.getenv(
        "BRPH_DATABASE_URL",
        "postgresql+asyncpg://localhost:5432/brickrunner_brph",
    )


def build_engine(database_url: str | None = None) -> AsyncEngine:
    """Create async SQLAlchemy engine."""
    use_null_pool = os.getenv("BRPH_DB_NULLPOOL", "").lower() in {"1", "true", "yes"}
    kwargs: dict[str, object] = {"pool_pre_ping": True}
    if use_null_pool:
        kwargs["poolclass"] = NullPool
    return create_async_engine(
        database_url or get_database_url(),
        **kwargs,
    )


engine = build_engine()
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an async DB session."""
    async with AsyncSessionLocal() as session:
        yield session
