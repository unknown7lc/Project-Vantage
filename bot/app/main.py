"""FastAPI entrypoint. Run locally: uv run uvicorn app.main:app --reload"""

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import router
from app.rate_limit import SlidingWindowLimiter, get_client_ip
from app.settings import get_settings
from app.tick_api import router as tick_router

# Prevent sensitive Telegram bot token URLs from leaking into INFO logs in production
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Project Vantage API",
        version="0.10.15",
        docs_url="/api/docs" if settings.bot_env != "prod" else None,
        openapi_url="/api/openapi.json" if settings.bot_env != "prod" else None,
    )
    http_limiter = SlidingWindowLimiter(max_requests=300, window_seconds=60.0)

    def _apply_security_headers(response, path: str) -> None:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if path.startswith("/api/v1/"):
            response.headers.setdefault("Cache-Control", "no-store")

    @app.middleware("http")
    async def rate_limit_middleware(request: Request, call_next):
        if request.url.path != "/api/v1/tick" and request.method != "OPTIONS":
            client_ip = get_client_ip(request)
            if not http_limiter.allow(client_ip):
                resp = JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Try again shortly."},
                    headers={"Retry-After": "60"},
                )
                _apply_security_headers(resp, request.url.path)
                return resp
        resp = await call_next(request)
        _apply_security_headers(resp, request.url.path)
        return resp

    # Added last so CORSMiddleware is outermost and decorates 429/error responses too
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins,
        allow_methods=["GET", "PUT", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

    app.include_router(router)
    app.include_router(tick_router)
    return app


app = create_app()

