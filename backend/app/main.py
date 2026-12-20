import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse

from app.config import get_settings
from app.database import init_db
from app.api import api_router
from app.core.llm_client import OllamaClient
from app.core.security import (
    is_host_allowed,
    is_origin_allowed,
    verify_token,
    get_or_create_token
)
from app.core.structured_logger import setup_structured_logging
from app.services.git_observer import git_observer
from app.services.job_worker import job_worker
from app.services.event_bus import event_bus

settings = get_settings()


def _close_streams_on_exit() -> None:
    """Uvicorn waits for open connections before it runs lifespan shutdown, and live-event (SSE) streams never
    finish on their own, so Ctrl+C hung on "Waiting for connections to close". Wrap the exit-signal handlers
    the server installed so the streams end the moment Ctrl+C arrives, however the server was started
    (wipit up, wipit server, uvicorn --reload). Called during startup, after the server installed them."""
    import signal
    import threading
    if threading.current_thread() is not threading.main_thread():
        return
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        original = signal.getsignal(sig)
        if not callable(original) or getattr(original, "_wipit_wrapped", False):
            continue

        def handler(signum, frame, _original=original):
            event_bus.close()
            return _original(signum, frame)

        handler._wipit_wrapped = True
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError):
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Setup structured JSON file logging
    setup_structured_logging()

    # Startup: Ensure per-install token exists
    get_or_create_token()

    # Initialize database tables (skip in test mode to avoid locking production DB)
    if os.environ.get("WIPIT_TESTING") != "1":
        init_db()

    # Start background job worker if not in test mode
    if os.environ.get("WIPIT_TESTING") != "1":
        await job_worker.start()

    # Start background repository polling daemon if configured and not running in test mode
    active_settings = get_settings()
    if os.environ.get("WIPIT_TESTING") != "1" and active_settings.git_observer.mode in ("poll", "watch", "both"):
        await git_observer.start()

    event_bus.reopen()  # an app reloaded in the same process starts with streams open
    if os.environ.get("WIPIT_TESTING") != "1":
        _close_streams_on_exit()
    yield
    event_bus.close()

    # Shutdown: Stop job worker and background daemon
    await job_worker.stop()
    if git_observer.is_running:
        await git_observer.stop()


app = FastAPI(
    title="WIPIT Engine API",
    description="Autonomous Semantic Development Coordination & Reconciliation Platform",
    version="0.1.0",
    lifespan=lifespan
)

# DNS rebinding and per-install token security middleware
@app.middleware("http")
async def security_middleware(request: Request, call_next):
    # 1. DNS rebinding protection: validate Host header
    host_header = request.headers.get("host")
    # The health check stays reachable whatever the Host header, so platform probes (Render, Docker) work.
    # It returns no data worth rebinding for.
    if request.url.path != "/api/v1/health" and not is_host_allowed(host_header):
        return JSONResponse(
            status_code=403,
            content={"detail": "Forbidden: Invalid Host header (DNS rebinding protection)"}
        )

    # 2. CORS preflight (OPTIONS) requests pass through to CORSMiddleware
    if request.method == "OPTIONS":
        return await call_next(request)

    path = request.url.path

    # 3. Exempt public routes: health, session, auth, docs, openapi, assets, spa
    exempt_paths = {"/api/v1/health", "/api/v1/session", "/api/v1/contact", "/docs", "/redoc", "/openapi.json"}
    if (
        not path.startswith("/api/v1/")
        or path in exempt_paths
        or path.startswith("/api/v1/auth/")
        or path.startswith("/api/auth/")
        or path.startswith("/auth/")
    ):
        return await call_next(request)

    # In testing mode, unless WIPIT_TEST_SECURITY is explicitly set to "1", allow bypass for route unit tests
    if os.environ.get("WIPIT_TESTING") == "1" and os.environ.get("WIPIT_TEST_SECURITY") != "1":
        return await call_next(request)

    # 4. The live stream (EventSource can't send headers) proves itself with its one-time ticket instead, which
    #    api/authz.py redeems and requires: a ticket is only issued (POST /events/ticket) to a request that carried
    #    both this installation token and the sign-in token in headers, so it vouches for both. That keeps every
    #    token out of URLs, which end up in access logs, proxies and browser history.
    if path == "/api/v1/events/stream" and request.method == "GET" and request.query_params.get("ticket"):
        return await call_next(request)

    # 5. Token verification: the X-WIPIT-Token header only, never the URL.
    token = request.headers.get("x-wipit-token")
    if not verify_token(token):
        return JSONResponse(
            status_code=401,
            # `code` lets the web app tell this apart from an ended sign-in: it fetches the current token from
            # /session and retries once, instead of signing the person out.
            content={"detail": "Unauthorized: Missing or invalid X-WIPIT-Token", "code": "INSTALL_TOKEN_INVALID"}
        )

    return await call_next(request)


# Enable CORS with strict allowed origins
# Production origins (https://wipit.dev, https://app.wipit.dev) come from WIPIT_ALLOWED_ORIGINS, and preview
# subdomains from WIPIT_ALLOWED_ORIGIN_REGEX; see app/config.py apply_env_overrides. localhost stays allowed
# for local development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.security.allowed_origins,
    allow_origin_regex=settings.security.allowed_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API Router
app.include_router(api_router)


def _database_reachable() -> bool:
    from sqlalchemy import text
    from app.database import engine
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


@app.get("/api/v1/health")
def health_check():
    """Health check: the database, and the AI that serves this server.

    A cloud-only server (DEFAULT_AI_PROVIDER) reports its cloud provider and never contacts a local model; it is
    healthy when that provider has a model and an API key. The key is never returned, and no model is called.
    A laptop install reports local Ollama as before.
    """
    database_ok = _database_reachable()
    default_provider = settings.ai.default_provider
    if default_provider:
        from app.core.ai.router import get_router
        provider = get_router().providers.get(default_provider)
        caps = provider.caps() if provider else None
        ai_ok = bool(provider and provider.is_available())
        ai = {"mode": "cloud", "provider": default_provider, "model": caps.model if caps else None, "connected": ai_ok,
              "cloud_by_default": True}
        ollama = {"connected": False, "enabled": False, "base_url": None, "chat_model": None, "embed_model": None}
    else:
        ai_ok = OllamaClient().is_alive()
        ai = {"mode": "local", "provider": "local", "model": settings.ollama.chat_model, "connected": ai_ok,
              "cloud_by_default": False}
        ollama = {
            "connected": ai_ok,
            "enabled": True,
            "base_url": settings.ollama.base_url,
            "chat_model": settings.ollama.chat_model,
            "embed_model": settings.ollama.embed_model,
        }
    return {
        "status": "healthy" if (database_ok and ai_ok) else "degraded",
        "database": "connected" if database_ok else "unreachable",
        "ai": ai,
        "ollama": ollama,
    }


@app.get("/api/v1/session")
def get_session_token(request: Request):
    """Deliver installation token to allowed local SPA origins."""
    origin = request.headers.get("origin")
    sec_fetch_site = request.headers.get("sec-fetch-site")

    if origin and not is_origin_allowed(origin):
        return JSONResponse(
            status_code=403,
            content={"detail": "Cross-origin session request forbidden"}
        )

    if sec_fetch_site and sec_fetch_site == "cross-site":
        return JSONResponse(
            status_code=403,
            content={"detail": "Cross-site session request forbidden"}
        )

    token = get_or_create_token()
    return {"token": token}


@app.get("/api/v1/settings")
def get_current_settings():
    """Return active non-sensitive configuration settings."""
    return {
        "host": settings.general.host,
        "port": settings.general.port,
        "chat_model": settings.ollama.chat_model,
        "embed_model": settings.ollama.embed_model,
        "auto_transition_threshold": settings.reconciliation.auto_transition_threshold,
        "review_flag_threshold": settings.reconciliation.review_flag_threshold,
        "author_affinity_boost": settings.reconciliation.author_affinity_boost,
        "git_observer_mode": settings.git_observer.mode,
        "poll_interval_seconds": settings.git_observer.poll_interval_seconds
    }


# Static frontend mounting (production single-page application)
frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if (frontend_dist / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(frontend_dist / "assets")), name="assets")


@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    """Serve frontend SPA or fallback to index.html for client-side routing."""
    if full_path.startswith("api/") or full_path == "api":
        return {"detail": "Not Found"}
    
    file_path = frontend_dist / full_path
    if file_path.exists() and file_path.is_file():
        return FileResponse(file_path)
    
    index_file = frontend_dist / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    
    return {
        "name": "WIPIT Engine API",
        "version": "0.1.0",
        "status": "online",
        "docs_url": "/docs",
        "frontend": "Frontend dist not built. Run 'npm run build' inside frontend/ or use Vite dev server on port 3000."
    }
