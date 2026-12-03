"""API v1 router (§9)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import clock, merchant

router = APIRouter()
router.include_router(clock.router)
router.include_router(merchant.router)
try:  # the buyer router lives in its own module
    import importlib

    router.include_router(importlib.import_module("app.api.v1.buyer").router)
except ModuleNotFoundError:  # pragma: no cover - during development only
    pass
