
from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text as sql_text
from sqlalchemy.exc import SQLAlchemyError

from paycore.auth.router import router as auth_router
from paycore.core.config import get_settings
from paycore.customers.router import router as customers_router
from paycore.db.session import engine
from paycore.ledger.router import router as ledger_router
from paycore.observability.logging import configure_logging
from paycore.observability.metrics import (
    request_finished,
    request_started,
    render_metrics,
)
from paycore.observability.rate_limit import RateLimiter
from paycore.payments.router import router as payments_router
from paycore.reconciliation.router import router as reconciliation_router
from paycore.security.router import router as security_router
from paycore.settlements.router import router as payouts_router
from paycore.webhooks.router import router as webhooks_router

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger("paycore.http")

_rate_limiter = RateLimiter(
    settings.redis_url,
    settings.rate_limit_per_minute,
    enabled=settings.redis_rate_limit_enabled,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        _rate_limiter.close()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Payment processing and double-entry ledger simulation",
    lifespan=lifespan,
)

app.include_router(auth_router)
app.include_router(payments_router)
app.include_router(webhooks_router)
app.include_router(reconciliation_router)
app.include_router(security_router)
app.include_router(ledger_router)
app.include_router(payouts_router)
app.include_router(customers_router)


@app.get("/health", tags=["operations"])
def health():
    return {"status": "ok", "service": "paycore"}


@app.get("/ready", tags=["operations"])
def readiness():
    try:
        with engine.connect() as connection:
            connection.execute(sql_text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "database": "unavailable",
            },
        )

    return {"status": "ready", "database": "ok"}


@app.get("/metrics", tags=["operations"], response_class=PlainTextResponse)
def metrics():
    if not settings.metrics_enabled:
        return PlainTextResponse("metrics disabled\n", status_code=404)

    return PlainTextResponse(
        render_metrics(),
        media_type="text/plain; version=0.0.4",
    )


@app.middleware("http")
async def request_context_and_rate_limit(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    request.state.request_id = request_id

    client = request.client.host if request.client else "unknown"
    path = request.url.path
    started = time.perf_counter()

    if path not in {"/health", "/metrics"}:
        if not _rate_limiter.allow(client):
            logger.warning(
                "rate_limit_exceeded",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": path,
                },
            )
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded"},
                headers={
                    "X-Request-ID": request_id,
                    "Retry-After": "60",
                },
            )

    request_started()
    status_code = 500

    try:
        response = await call_next(request)
        status_code = response.status_code

    except Exception:
        logger.exception(
            "unhandled_request_error",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": path,
            },
        )
        response = JSONResponse(
            status_code=500,
            content={
                "detail": "Internal server error",
                "request_id": request_id,
            },
        )

    elapsed = time.perf_counter() - started

    request_finished(
        request.method,
        path,
        status_code,
        elapsed,
    )

    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=()"
    )

    if settings.environment.lower() in {"production", "prod"}:
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )

    logger.info(
        "request_complete",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": path,
            "status_code": status_code,
            "duration_ms": round(elapsed * 1000, 2),
        },
    )

    return response
