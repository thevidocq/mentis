"""The public API, /api/v1 (since 0.11.0): what other products (SOAR, ticketing, document sync) call
with an API key. Each route checks the key's permission and customers, then does what the app does
for the key's creator. See Help › API for the reference."""

from fastapi import APIRouter

from app.api.routes.v1 import chats, documents, me, platform

router = APIRouter(prefix="/v1")
for module in (me, chats, documents, platform):
    router.include_router(module.router)
