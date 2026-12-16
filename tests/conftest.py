"""Shared fixtures: in-memory database, ASGI client, auth helpers, PDF builder."""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

# Must be set before the application reads its configuration.
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("AI_PROVIDER", "mock")
os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")
os.environ.setdefault("STORAGE_ROOT", tempfile.mkdtemp(prefix="docflow-test-"))

from api.app import create_app  # noqa: E402
from core.config import settings  # noqa: E402
from db.session import get_session  # noqa: E402
from models import Base  # noqa: E402

TEST_DATABASE_DIR = Path(tempfile.mkdtemp(prefix="docflow-db-"))
TEST_DATABASE_URL = f"sqlite+aiosqlite:///{TEST_DATABASE_DIR / 'test.db'}"


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    # NullPool gives every checkout a brand-new aiosqlite connection created on
    # the calling event loop. TestClient runs each request on its own loop, so a
    # shared pooled connection would be used across loops and blow up inside the
    # driver ("greenlet_spawn has not been called").
    engine = create_async_engine(
        TEST_DATABASE_URL,
        poolclass=NullPool,
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record):  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)

    yield engine
    await engine.dispose()


@pytest.fixture
async def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


@pytest.fixture
async def db_session(session_factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        yield session


@pytest.fixture
async def client(session_factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[TestClient]:
    app = create_app()

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise
            else:
                await session.commit()

    app.dependency_overrides[get_session] = _override_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path: Path) -> Iterator[Path]:
    previous = settings.storage_root
    settings.storage_root = tmp_path / "storage"
    settings.storage_root.mkdir(parents=True, exist_ok=True)
    yield settings.storage_root
    settings.storage_root = previous


@pytest.fixture
def pdf_bytes():
    """Build a real, parseable PDF from plain text lines."""
    from tests.pdf_builder import build_pdf

    return build_pdf


# --------------------------------------------------------------------- helpers
def register(client: TestClient, *, email: str = "owner@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "supersecret1",
            "full_name": "Test Owner",
            "organization_name": "Acme Trading",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def auth_headers(token: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {token['access_token']}"}


def login(client: TestClient, email: str, password: str = "supersecret1") -> dict:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def upload_invoice(client: TestClient, token: dict, content: bytes, filename: str = "inv.pdf"):
    response = client.post(
        "/api/v1/documents/upload",
        headers=auth_headers(token),
        files={"file": (filename, content, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    return response.json()


__all__ = [
    "auth_headers",
    "client",
    "db_session",
    "engine",
    "login",
    "register",
    "session_factory",
    "upload_invoice",
]
