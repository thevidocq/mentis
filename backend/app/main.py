"""FastAPI application factory."""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app import __version__
from app.api import errors
from app.api.routes import (
    api_keys,
    auth,
    chat_shares,
    chats,
    documents,
    health,
    integrations,
    invitations,
    llm_providers,
    logs,
    operations,
    password_reset,
    platform,
    setup,
    tenants,
    users,
    v1,
)
from app.core import log_filter
from app.core.config import get_settings
from app.core.ratelimit import RateLimiter

# State-changing requests must carry this header. Browsers do not send it cross-site
# without a CORS preflight, which this API never allows, so it blocks CSRF.
CSRF_HEADER = "x-mentis-request"
_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
API_V1 = "/api/v1/"


def create_app() -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    log_filter.install()  # invitation, reset and share tokens never reach the access log
    # The interactive API docs reveal every endpoint: off unless MENTIS_API_DOCS=true (development).
    docs = get_settings().api_docs
    app = FastAPI(title="Mentis API", version=__version__, docs_url="/api/docs" if docs else None,
                  redoc_url=None, openapi_url="/api/openapi.json" if docs else None)
    s = get_settings()
    app.state.auth_limiter = RateLimiter(s.auth_rate_per_minute)
    app.state.user_limits = {"chat": RateLimiter(s.chat_rate_per_minute), "lookup": RateLimiter(s.lookup_rate_per_minute),
                             "export": RateLimiter(s.export_rate_per_minute), "api": RateLimiter(s.api_rate_per_minute)}
    errors.install(app)

    @app.middleware("http")
    async def csrf_guard(request: Request, call_next):
        # /api/v1 takes API keys only (Authorization: Bearer), never the session cookie: nothing to forge.
        if request.method in _UNSAFE_METHODS and request.url.path.startswith("/api/") \
                and not request.url.path.startswith(API_V1):
            if request.headers.get(CSRF_HEADER) != "1":
                return JSONResponse(status_code=403, content={"detail": "Missing request header."})
        return await call_next(request)

    @app.middleware("http")
    async def no_store(request: Request, call_next):
        # API answers carry tenant data (documents, page images, chats, logs): never let the browser
        # or a proxy keep them, so a shared PC shows nothing to the next user after sign-out.
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers.setdefault("Pragma", "no-cache")
        return response

    for module in (health, setup, auth, password_reset, chat_shares, tenants, users, invitations, platform, documents, integrations, llm_providers, chats, logs, operations, api_keys, v1):
        app.include_router(module.router, prefix="/api")
    return app


app = create_app()
