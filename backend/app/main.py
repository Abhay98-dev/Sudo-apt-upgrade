import asyncio
import time
from collections import Counter
from threading import Lock
from uuid import uuid4

import redis
import structlog
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.exceptions import HTTPException as StarletteError

from app.ai.intake import router as intake
from app.core.config import settings
from app.core.database import engine, reads
from app.core.metrics import begin, spent
from app.modules.api import router
from app.modules.dispatch import router as dispatch
from app.modules.live_policy import router as policy
from app.modules.media import router as media
from app.modules.operations import router as operations
from app.modules.privacy import router as privacy
from app.modules.proof import router as proof
from app.modules.reviews import router as reviews
from app.modules.task_api import router as tasks
from app.modules.whatsapp_twilio import router as whatsapp_twilio

structlog.configure(
    processors=[structlog.processors.TimeStamper(fmt="iso"), structlog.processors.JSONRenderer()]
)
log = structlog.get_logger()
app = FastAPI(title="CivicAI", version="1.0")
broker = redis.Redis.from_url(
    settings.redis_url, socket_timeout=0.3, socket_connect_timeout=0.25, retry=Retry(NoBackoff(), 0)
)
counts = Counter()
guard = Lock()
slots = asyncio.Semaphore(16)
ai_slots = asyncio.Semaphore(4)


def limit(key, maximum):
    minute = int(time.time() / 60)
    try:
        with spent("redis"):
            count = (
                broker.pipeline()
                .incr(f"rate:{minute}:{key}")
                .expire(f"rate:{minute}:{key}", 70)
                .execute()[0]
            )
    except redis.RedisError:
        with guard:
            if counts.get("minute") != minute:
                counts.clear()
                counts["minute"] = minute
            counts[key] += 1
            count = counts[key]
    if count > maximum:
        raise HTTPException(429, "Too many requests")


def error(request, status, message):
    return JSONResponse(
        {"error": {"message": message, "status": status, "request_id": request.state.id}},
        status_code=status,
    )


@app.exception_handler(StarletteError)
async def http_error(request, exc):
    return error(request, exc.status_code, exc.detail)


@app.exception_handler(PoolTimeout)
async def database_busy(request, exc):
    log.warning(
        "database_pool_timeout",
        route=getattr(request.scope.get("route"), "path", "unknown"),
        checked_out=engine.pool.checkedout(),
        request_id=request.state.id,
    )
    response = error(request, 503, "Database busy. Please try again shortly.")
    response.headers["Retry-After"] = "2"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return error(
        request, 422, "Invalid " + ", ".join(str(e["loc"][-1])[:40] for e in exc.errors()[:4])
    )


@app.middleware("http")
async def track(request: Request, call_next):
    from starlette.concurrency import run_in_threadpool

    request.state.id = str(uuid4())
    work = begin()
    try:
        path = request.url.path.rstrip("/")
        health = path in {"/health", "/health/live", "/health/ready"}
        ai_request = False
        if path.startswith(("/api/", "/mock-api/")):
            length = request.headers.get("content-length", "0")
            if not length.isdecimal() or len(length) > 10:
                raise HTTPException(400, "Invalid length")
            if (
                int(length) > (8_500_000 if request.method == "PUT" else 64_000)
                or "transfer-encoding" in request.headers
            ):
                raise HTTPException(413, "Send a bounded request")
            if request.method in ("POST", "PATCH", "PUT") and len(await request.body()) > (
                8500000 if request.method == "PUT" else 64000
            ):
                raise HTTPException(413, "Request too large")
            if request.method == "POST" and path in {"/api/v1/drafts", "/api/v1/uploads/sign"}:
                try:
                    payload = await request.json()
                except (ValueError, UnicodeError):
                    raise HTTPException(400, "Invalid JSON") from None
                if isinstance(payload, dict):
                    ai_request = bool(
                        payload.get("allow_ai" if path.endswith("drafts") else "consent")
                    )
            host = request.client.host if request.client else "local"
            await run_in_threadpool(
                limit,
                f"ai:{host}" if ai_request else host,
                settings.ai_request_rpm if ai_request else 600,
            )
        if health:
            response = await call_next(request)
        else:
            async with ai_slots if ai_request else slots:
                response = await call_next(request)
    except HTTPException as exc:
        response = error(request, exc.status_code, exc.detail)
    except Exception as exc:  # noqa: BLE001 - final failure boundary records a safe error code
        log.error("failure", kind=type(exc).__name__, request_id=request.state.id)
        response = error(
            request, 503 if isinstance(exc, SQLAlchemyError) else 500, "Service unavailable"
        )
    response.headers.update(
        {
            "X-Request-ID": request.state.id,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
        }
    )
    fields = {
        "request_id": request.state.id,
        "method": request.method,
        # The template, such as /grievances/{gid}: a real path or query can hold case details.
        "route": getattr(request.scope.get("route"), "path", "unknown"),
        "status": response.status_code,
        "bytes": int(response.headers.get("content-length", 0)),
        **work.fields(),
    }
    log.info("request", **fields)
    if fields["ms"] >= settings.slow_request_ms:
        log.warning("slow_request", **fields)
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["GET", "POST", "PATCH", "PUT"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)


@app.get("/health")
@app.get("/health/live")
def live():
    return {"status": "live"}


@app.get("/health/ready")
def ready():
    with reads() as s:
        s.run("select id from organizations limit 1")
    try:
        broker.ping()
        queue = "ready"
    except redis.RedisError:
        queue = "degraded"
    return {"database": "ready", "queue": queue}


app.include_router(router)
app.include_router(policy)
app.include_router(intake)
app.include_router(dispatch)
app.include_router(reviews)

app.include_router(proof)
app.include_router(media)
app.include_router(operations)
app.include_router(privacy)
app.include_router(tasks)
app.include_router(whatsapp_twilio)
