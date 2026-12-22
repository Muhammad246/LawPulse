import json
import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pymongo.errors import PyMongoError
from starlette.concurrency import run_in_threadpool

from app import auth, config, database, demo
from app.routes.analysis import router as analysis_router
from app.routes.contracts import router as contracts_router
from app.service.gemini_analyse import close_client

logger = logging.getLogger("lexpulse")
logger.setLevel(logging.INFO)
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())
logger.propagate = False
for name in (
    "uvicorn.access",
    "google_genai",
    "groq",
    "httpx",
    "httpcore",
    "pymongo",
    "python_multipart",
):
    logging.getLogger(name).setLevel(logging.CRITICAL)


@asynccontextmanager
async def lifespan(app):
    try:
        config.validate()
        if config.DEMO:
            demo.samples()
        await run_in_threadpool(database.init_db)
        yield
    except PyMongoError:
        raise RuntimeError(
            "MongoDB unavailable. Check connectivity, credentials and indexes."
        ) from None
    finally:
        try:
            await close_client()
        finally:
            database.client.close()


app = FastAPI(
    title="LawPulse",
    description="Legal Intelligence Platform",
    debug=False,
    lifespan=lifespan,
    docs_url=None if config.PRODUCTION else "/docs",
    redoc_url=None,
    openapi_url=None if config.PRODUCTION else "/openapi.json",
)


def error(status, detail):
    return JSONResponse({"detail": detail}, status_code=status)


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    if request.url.path.rstrip("/") == "/contracts/upload":
        return error(422, "Select a valid PDF or UTF-8 TXT document.")
    if not request.url.path.startswith("/auth/"):
        return error(422, "Invalid request. Check required fields.")
    return error(
        422,
        "Invalid request. Check required fields, email and password length (7–128 characters).",
    )


async def secure(request: Request, call_next):
    start = time.monotonic()
    request.state.started = start
    identifier = uuid4().hex
    request.state.review_id = identifier
    try:
        origin = request.headers.get("origin")
        # Render may probe the private listener directly over HTTP. Only the
        # anonymous database readiness response is eligible for this exception.
        readiness_probe = (
            config.ON_RENDER and request.method == "GET" and request.url.path == "/ready"
            and not request.url.query and "cookie" not in request.headers
            and "authorization" not in request.headers
        )
        if config.PRODUCTION and request.url.scheme != "https" and not readiness_probe:
            response = error(400, "HTTPS is required.")
        elif request.method not in ("GET", "HEAD", "OPTIONS") and (
            request.headers.get("x-lexpulse") != "1"
            or (origin and origin not in config.ORIGINS)
        ):
            response = error(403, "Request origin or anti-forgery header rejected.")
        elif (
            request.url.path.rstrip("/") == "/contracts/upload"
            and request.method == "POST"
        ):
            # Refuse anonymous requests before buffering multipart data.
            try:
                await run_in_threadpool(auth.current_user, request)
            except HTTPException:
                response = error(401, "Please sign in to continue.")
            else:
                response = await call_next(request)
        else:
            response = await call_next(request)
    except PyMongoError:
        response = error(503, "Database unavailable. Check saved records before retrying.")
    except Exception:  # noqa: BLE001 - final redaction boundary
        response = error(500, "Request failed. Please retry with the request ID.")
    response.headers.update(
        {
            "X-Request-ID": identifier,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        }
    )
    if config.PRODUCTION:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'"
        )
    route = request.scope.get("route")
    logger.info(
        json.dumps(
            {
                "request_id": identifier,
                "route": getattr(route, "path", "unmatched"),
                "status": response.status_code,
                **getattr(request.state, "review", {}),
                "ms": round((time.monotonic() - start) * 1000),
            }
        )
    )
    return response


class BodyLimit:
    """Bound bytes before multipart parsing, including requests without Content-Length."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cap = (
            config.MAX_BYTES + 65536
            if scope["path"].rstrip("/") == "/contracts/upload"
            else 16384
        )
        length = dict(scope["headers"]).get(b"content-length", b"0")
        if not length.isdigit() or len(length) > 12 or int(length) > cap:
            return await error(413, "Request too large.")(scope, receive, send)
        body = bytearray()
        while True:
            part = await receive()
            if part["type"] == "http.disconnect":
                return
            body.extend(part.get("body", b""))
            if len(body) > cap:
                return await error(413, "Request too large.")(scope, receive, send)
            if not part.get("more_body"):
                break
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)


app.add_middleware(BodyLimit)
app.middleware("http")(secure)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    expose_headers=["X-Request-ID"],
    allow_headers=["Content-Type", "X-LexPulse", "X-AI-Consent"],
)


@app.get("/")
def root():
    return {
        "App": "LawPulse",
        "llm_provider": config.LLM_PROVIDER,
        "analysis_timeout_seconds": config.ANALYSIS_SECONDS,
        "document_mode": "synthetic" if config.DEMO else "reviewed",
        "version": "1.0.0",
        "max_file_size_mb": config.MAX_FILE_SIZE_MB,
        "demo_samples": [
            {"name": name, "text": text} for text, name in demo.samples().items()
        ]
        if config.DEMO
        else None,
        "end-points": {
            f"{method} {r.path}": r.name
            for router in (contracts_router, analysis_router)
            for r in router.routes
            if isinstance(r, APIRoute)
            for method in r.methods or ()
            if r.path.startswith(("/contracts", "/analysis"))
        },
    }


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    try:
        database.check_connection()
        return {"status": "ready"}
    except (PyMongoError, RuntimeError):
        return error(503, "Database unavailable.")


app.include_router(auth.router)
app.include_router(contracts_router)
app.include_router(analysis_router)
