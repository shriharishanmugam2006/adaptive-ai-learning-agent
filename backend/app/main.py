"""FastAPI entry point for LUMINA AI backend."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.config import get_settings
from backend.app.routes import (
    analytics,
    auth,
    chat,
    documents,
    history,
    quizzes,
    settings as settings_route,
    spark,
    support,
    trivia,
)
from backend.app.routes.studio import (
    flashcards_router,
    infographics_router,
    mindmaps_router,
    presentations_router,
    study_guides_router,
)

logger = logging.getLogger(__name__)
cfg = get_settings()

app = FastAPI(
    title=cfg.app_name,
    version=cfg.app_version,
    description="FastAPI + Supabase PostgreSQL backend preserving existing AI provider logic.",
)


@app.middleware("http")
async def catch_unhandled_exceptions(request: Request, call_next):
    """Convert unhandled errors into JSON inside CORSMiddleware so CORS headers are preserved."""
    try:
        return await call_next(request)
    except Exception:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})


app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Origin", "X-Requested-With"],
)


@app.on_event("startup")
def start_ai_monitor() -> None:
    """Watch FreeLLMAPI in a background thread; never blocks or breaks startup."""
    try:
        from src.freellmapi_ai import start_freellmapi_monitor

        start_freellmapi_monitor()
    except Exception:
        logger.exception("FreeLLMAPI monitor could not start")


@app.on_event("shutdown")
def stop_ai_monitor() -> None:
    try:
        from src.freellmapi_ai import stop_freellmapi_monitor

        stop_freellmapi_monitor()
    except Exception:
        logger.exception("FreeLLMAPI monitor could not stop")


@app.get("/health/freellmapi", tags=["Health"])
def freellmapi_health() -> dict:
    from src.freellmapi_ai import get_freellmapi_health

    return {"freellmapi": get_freellmapi_health()}


@app.get("/health", tags=["Health"])
def health_check() -> dict:
    return {"status": "ok", "service": cfg.app_name, "version": cfg.app_version}


@app.get("/health/ready", tags=["Health"])
def readiness_check() -> dict:
    return {
        "status": "ready" if (cfg.supabase_configured and cfg.jwt_configured) else "degraded",
        "supabase_configured": cfg.supabase_configured,
        "jwt_configured": cfg.jwt_configured,
        "jwt_mode": cfg.jwt_mode,
        "jwks_configured": cfg.jwks_configured,
        "hs256_configured": cfg.hs256_configured,
    }


API_PREFIX = "/api/v1"
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(documents.router, prefix=API_PREFIX)
app.include_router(chat.router, prefix=API_PREFIX)
app.include_router(quizzes.router, prefix=API_PREFIX)
app.include_router(trivia.router, prefix=API_PREFIX)
app.include_router(spark.router, prefix=API_PREFIX)
app.include_router(history.router, prefix=API_PREFIX)
app.include_router(flashcards_router, prefix=API_PREFIX)
app.include_router(study_guides_router, prefix=API_PREFIX)
app.include_router(infographics_router, prefix=API_PREFIX)
app.include_router(mindmaps_router, prefix=API_PREFIX)
app.include_router(presentations_router, prefix=API_PREFIX)
app.include_router(analytics.router, prefix=API_PREFIX)
app.include_router(settings_route.router, prefix=API_PREFIX)
app.include_router(support.router, prefix=API_PREFIX)
