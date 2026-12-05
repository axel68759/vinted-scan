"""API FastAPI : REST + SSE pour le dashboard, et service du build web."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from vscan.api.events import Broadcaster
from vscan.api.routes import router
from vscan.config import Settings, get_settings
from vscan.db import connect_pool
from vscan.logs import get_logger, setup_logging

log = get_logger("api")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = settings
        app.state.pool = await connect_pool(settings.dsn(), max_size=10)
        app.state.broadcaster = Broadcaster(settings.dsn())
        await app.state.broadcaster.start()
        try:
            yield
        finally:
            await app.state.broadcaster.stop()
            await app.state.pool.close()

    app = FastAPI(
        title="vinted-scan",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )

    @app.get("/healthz")
    @app.get("/api/health")
    async def health() -> dict[str, str]:
        await app.state.pool.fetchval("SELECT 1")
        return {"status": "ok"}

    app.include_router(router, prefix="/api")

    dist = Path(settings.web_dist).resolve()
    if (dist / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            # Le routeur du dashboard est côté client : toute URL inconnue rend index.html,
            # sauf sous /api où une route inconnue doit rester un 404.
            if path == "api" or path.startswith("api/"):
                raise HTTPException(status_code=404)
            target = (dist / path).resolve()
            if path and target.is_file() and target.is_relative_to(dist):
                return FileResponse(target)
            return FileResponse(dist / "index.html")

    return app


def run() -> None:
    s = get_settings()
    setup_logging(s.log_level, persist=False)
    uvicorn.run(create_app(s), host=s.api_host, port=s.api_port, log_level=s.log_level.lower())
