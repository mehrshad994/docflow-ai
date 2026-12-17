"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy import text

from api.routes import approvals, auth, dashboard, documents, extraction, organizations, validation
from core.config import settings
from core.exceptions import AppError
from core.logging import configure_logging, get_logger

logger = get_logger(__name__)

_API_PREFIX = "/api/v1"


def _error_response(status_code: int, code: str, message: str, details=None) -> JSONResponse:
    payload: dict = {"error": {"code": code, "message": message}}
    if details is not None:
        payload["error"]["details"] = details
    return JSONResponse(status_code=status_code, content=payload)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    from db.session import engine

    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - reported, not fatal at import time
        logger.warning("Database is not reachable yet: %s", exc)
    logger.info("%s started (env=%s, provider=%s)", settings.app_name, settings.environment, settings.ai_provider)
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="AI-powered document intelligence and financial workflow automation.",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AppError)
    async def _app_error(_request: Request, exc: AppError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _request_validation(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error_response(
            422,
            "request_validation_failed",
            "The request body or query parameters are invalid.",
            details=[{"loc": list(e.get("loc", [])), "msg": e.get("msg")} for e in exc.errors()],
        )

    @app.exception_handler(Exception)
    async def _unhandled(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error: %s", exc)
        # The internal message is intentionally not leaked to the client.
        return _error_response(500, "internal_error", "An unexpected error occurred.")

    @app.get("/health", tags=["Health"])
    async def health() -> dict:
        return {"status": "ok", "app": settings.app_name, "environment": settings.environment}

    for router in (
        auth.router,
        organizations.router,
        documents.router,
        extraction.router,
        validation.router,
        approvals.router,
        dashboard.router,
    ):
        app.include_router(router, prefix=_API_PREFIX)

    _mount_frontend(app)

    return app


# Prefixes that must never be answered with the SPA shell.
_SPA_EXCLUDED = ("api/", "docs", "openapi.json", "redoc", "health")


def _mount_frontend(app: FastAPI) -> None:
    """Serve the built single-page app from ``frontend/dist`` when present.

    Registered last so it only ever sees paths the API did not claim. Unknown
    routes fall back to ``index.html`` (client-side routing); real files are
    served directly with a path-traversal guard.
    """
    dist = (Path(__file__).resolve().parent.parent / "frontend" / "dist").resolve()
    index = dist / "index.html"
    if not index.is_file():
        logger.info("frontend build not found at %s — API-only mode", dist)
        return

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str) -> Response:
        if full_path.startswith(_SPA_EXCLUDED):
            return JSONResponse(
                status_code=404,
                content={"error": {"code": "not_found", "message": "Not found."}},
            )
        candidate = (dist / full_path).resolve() if full_path else index
        if candidate.is_file() and candidate.is_relative_to(dist):
            return FileResponse(candidate)
        return FileResponse(index)

    logger.info("serving frontend build from %s", dist)


app = create_app()

__all__ = ["app", "create_app"]
