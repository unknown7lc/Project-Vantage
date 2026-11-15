"""FastAPI entrypoint. Run locally: uv run uvicorn app.main:app --reload"""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import router
from app.settings import get_settings
from app.spike_api import router as spike_router  # TEMPORARY: WP-01 spike
from app.tick_api import router as tick_router

# Prevent sensitive Telegram bot token URLs from leaking into INFO logs in production
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Project Vantage API",
        version="0.9.0",
        docs_url="/api/docs" if settings.bot_env != "prod" else None,
        openapi_url="/api/openapi.json" if settings.bot_env != "prod" else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins,
        allow_methods=["GET", "PUT", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.include_router(router)
    app.include_router(tick_router)
    app.include_router(spike_router)  # TEMPORARY: WP-01 spike, remove after the checks
    return app


app = create_app()

