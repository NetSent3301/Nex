"""Token opcional para la API local de Nex.

Con `NEX_API_TOKEN` (o `NEX_REQUIRE_TOKEN=1`) todas las rutas `/api/` exigen
la cabecera `X-Nex-Token`. Sin esa variable el token se genera al arrancar y
no se fuerza, para no romper CLI/tests; el frontend lo consulta igualmente.
"""
import os
import secrets

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

TOKEN_HEADER = "X-Nex-Token"
_PUBLIC_PATHS = {"/api/v1/auth/token", "/api/v1/health"}

_configured_token = os.environ.get("NEX_API_TOKEN", "").strip()
_runtime_token = _configured_token or secrets.token_urlsafe(32)


def get_api_token() -> str:
    return _runtime_token


def token_required() -> bool:
    return bool(_configured_token) or os.environ.get("NEX_REQUIRE_TOKEN") == "1"


class NexTokenMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if (
            token_required()
            and path.startswith("/api/")
            and path not in _PUBLIC_PATHS
            and request.method != "OPTIONS"
        ):
            if request.headers.get(TOKEN_HEADER) != _runtime_token:
                return JSONResponse(
                    {"detail": f"Missing or invalid {TOKEN_HEADER}"}, status_code=401
                )
        return await call_next(request)
