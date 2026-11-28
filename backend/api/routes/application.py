"""Fábrica de la aplicación FastAPI de Nex.

Monta los routers por dominio (chat, settings, system), configura CORS.
"""
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes.chat import router as chat_router
from api.routes.providers import router as providers_router
from api.routes.settings import router as settings_router
from api.routes.system import router as system_router
from api.security import NexTokenMiddleware

logger = logging.getLogger("nex.api")


def create_app() -> FastAPI:
    app = FastAPI(title="Nex", version="0.1.0-dev")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://127.0.0.1:8765",
            "http://localhost:5173",
            "http://localhost:8765",
            "file://",
            "null",
        ],
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Nex-Token"],
    )
    app.add_middleware(NexTokenMiddleware)

    app.include_router(system_router)
    app.include_router(settings_router)
    app.include_router(providers_router)
    app.include_router(chat_router)
    return app


app = create_app()
