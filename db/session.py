"""Async SQLAlchemy engine / session factory and FastAPI dependencies."""

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from core.config import settings


def build_engine(url: str | None = None, *, echo: bool = False) -> AsyncEngine:
    resolved_url = url or settings.database_url
    kwargs: dict = {"echo": echo, "future": True}
    if not resolved_url.startswith("sqlite"):
        kwargs["pool_pre_ping"] = True
    return create_async_engine(resolved_url, **kwargs)


engine: AsyncEngine = build_engine()

SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request.

    The transaction is committed only if the request finished without raising,
    so a route that flushed partial state and then failed never persists it.
    """
    async with SessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        else:
            await session.commit()


__all__ = ["engine", "SessionLocal", "get_session", "build_engine"]
