"""FastAPI application: API v1, health/readiness, static frontend (single origin)."""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from app.api import deps
from app.api.v1 import router as v1_router
from app.config import Settings, get_settings
from app.db.base import Base
from app.db.engine import make_engine, make_sessionmaker
from app.seed.loader import load_reference
from app.services.clock_service import ClockConfig
from app.services.errors import DomainError
from app.services.refdata import load_refdata

log = logging.getLogger("smartmarket")


def _warm_up(state: deps.AppState) -> None:
    """Load models in the background so /health answers at once and /ready flips when done."""
    try:
        from app.ai.forecast import get_forecast_model

        get_forecast_model(state.settings.models_dir)
        try:
            import importlib

            warm = getattr(importlib.import_module("app.services.buyer_service"), "warm_up", None)
            if callable(warm):
                warm()
        except Exception:  # pragma: no cover - retrieval falls back without embeddings
            log.exception("E5 warm-up failed; semantic search disabled")
    finally:
        state.ready = True


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    load_reference(engine, settings.data_dir)
    factory = make_sessionmaker(engine)
    with Session(engine) as db:
        ref = load_refdata(db, settings.data_dir)
    state = deps.AppState(settings, factory, ref, ClockConfig(settings.data_dir, settings.models_dir))
    deps.set_state(state)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        threading.Thread(target=_warm_up, args=(state,), daemon=True).start()
        yield

    app = FastAPI(
        title="SmartMarket AI", version="1.0.0", lifespan=lifespan, docs_url="/api/docs", redoc_url=None
    )

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, err: DomainError) -> JSONResponse:
        return JSONResponse(deps.error_body(err), status_code=err.http_status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, err: RequestValidationError) -> JSONResponse:
        details = {
            "violations": [
                {"code": "VALIDATION_ERROR", "message": e["msg"], "ref": ".".join(str(x) for x in e["loc"])}
                for e in err.errors()
            ]
        }
        return JSONResponse(
            {
                "status": 422,
                "code": "VALIDATION_ERROR",
                "message": "Dữ liệu không hợp lệ",
                "details": details,
            },
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def unexpected(_: Request, err: Exception) -> JSONResponse:  # pragma: no cover - last resort
        log.exception("unhandled error", exc_info=err)
        return JSONResponse(
            {"status": 500, "code": "INTERNAL_INVARIANT", "message": "Lỗi hệ thống", "details": {}},
            status_code=500,
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> JSONResponse:
        if not state.ready:
            return JSONResponse(
                {"status": 503, "code": "SERVICE_STARTING", "message": "Đang nạp mô hình", "details": {}},
                status_code=503,
            )
        return JSONResponse({"status": "ready"})

    app.include_router(v1_router, prefix="/api/v1")
    _mount_frontend(app, settings.frontend_dist)
    return app


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    index = dist / "index.html"
    if not index.exists():
        return
    if (dist / "assets").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        target = (dist / path).resolve()
        if path and target.is_file() and dist.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(index)
