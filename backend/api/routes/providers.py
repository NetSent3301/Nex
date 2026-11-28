"""Endpoints de proveedores LLM: estado, conexión y prueba real."""

import time
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException

from api.schemas import (
    ProviderConnectRequest,
    ProviderStatus,
    ProviderTestResponse,
)
from llm.connect import (
    all_providers_status,
    connect_provider,
    list_providers,
    provider_status,
    start_freellm,
    test_provider_connection,
)

router = APIRouter()

_TTL_SECONDS = 5.0
_cache: tuple[float, list[dict]] | None = None


def invalidate_provider_cache() -> None:
    global _cache
    _cache = None


def _status_cached() -> list[dict]:
    global _cache
    now = time.monotonic()
    if _cache is not None and now - _cache[0] < _TTL_SECONDS:
        return [dict(item) for item in _cache[1]]
    try:
        statuses = all_providers_status()
    except (OSError, ValueError) as exc:
        detail = f"No se pudo consultar proveedores: {exc}"
        raise HTTPException(status_code=502, detail=detail) from exc
    _cache = (now, [dict(item) for item in statuses])
    return statuses


def _validate_name(name: str) -> None:
    if name not in list_providers():
        raise HTTPException(status_code=404, detail=f"Proveedor desconocido: {name}")


@router.get("/api/v1/providers", response_model=list[ProviderStatus])
async def get_providers() -> list[dict]:
    return _status_cached()


@router.post("/api/v1/providers/{name}/connect")
async def connect(name: str, request: ProviderConnectRequest) -> dict:
    _validate_name(name)
    if request.start and name == "freellm":
        port = 3000
        if request.base_url:
            parsed = urlparse(request.base_url)
            if parsed.port:
                port = parsed.port
        proc, message = start_freellm(port)
        if proc is None:
            raise HTTPException(status_code=502, detail=message)
    try:
        result = connect_provider(
            name,
            api_key=request.api_key,
            base_url=request.base_url,
            model=request.model,
        )
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    invalidate_provider_cache()
    return result


@router.post("/api/v1/providers/{name}/test", response_model=ProviderTestResponse)
async def test_provider(name: str) -> dict:
    _validate_name(name)
    try:
        return test_provider_connection(name)
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/api/v1/providers/{name}")
async def get_provider(name: str) -> dict:
    _validate_name(name)
    return provider_status(name)
