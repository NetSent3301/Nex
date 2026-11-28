"""Rutas de configuración: workspace, ajustes y claves de Nex."""

import os
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

from api.schemas import (
    ProviderInfo,
    SettingsResponse,
    SettingsUpdateRequest,
    WorkspaceResponse,
    WorkspaceUpdateRequest,
)
from config.settings import NexSettings
from llm.connect import PROVIDERS
from llm.manager import create_default_manager
from storage.settings import (
    get_provider_api_key,
    get_settings,
    get_workspace_path,
    reset_settings,
    save_api_keys,
    update_settings,
)

router = APIRouter()

_PROVIDER_INFO_TTL = 5.0
_provider_info_cache: tuple[float, list[dict]] | None = None

_SETTINGS_FIELDS = list(NexSettings.model_fields)
_IMPORT_ALLOWED_KEYS = set(NexSettings.model_fields)


def _get_provider_info() -> list[dict]:
    """Compatible con CLI/tests antiguos; GET /settings ya no hace sondeos."""
    global _provider_info_cache
    now = time.monotonic()
    if _provider_info_cache and now - _provider_info_cache[0] < _PROVIDER_INFO_TTL:
        return [dict(p) for p in _provider_info_cache[1]]

    from llm.ollama_provider import detect_ollama_models, is_ollama_running

    manager = create_default_manager()
    providers = manager.get_provider_info()
    ollama_models = detect_ollama_models()
    ollama_entry = next((p for p in providers if p["name"] == "ollama"), None)
    if ollama_entry is not None:
        ollama_entry["models"] = ollama_models
    elif ollama_models or is_ollama_running():
        providers.append({"name": "ollama", "models": ollama_models, "configured": True})

    _provider_info_cache = (now, [dict(p) for p in providers])
    return [dict(p) for p in providers]


def _invalidate_provider_cache() -> None:
    from api.routes.providers import invalidate_provider_cache

    invalidate_provider_cache()


def _provider_configured(name: str) -> bool:
    info = PROVIDERS.get(name)
    if not info:
        return False
    if info.get("kind") == "local":
        return True
    env_var = info.get("env_var")
    return bool(os.getenv(env_var, "")) if env_var else False


def _settings_summary() -> SettingsResponse:
    settings = get_settings()
    providers = [
        ProviderInfo(
            name=name,
            models=[],
            configured=_provider_configured(name),
        )
        for name in PROVIDERS
    ]
    return SettingsResponse(**settings, providers=providers)


@router.get("/api/v1/workspace", response_model=WorkspaceResponse)
async def get_workspace() -> WorkspaceResponse:
    path = get_workspace_path()
    return WorkspaceResponse(path=path or "")


@router.post("/api/v1/workspace", response_model=WorkspaceResponse)
async def set_workspace(request: WorkspaceUpdateRequest) -> WorkspaceResponse:
    try:
        resolved = Path(request.path).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=f"Ruta de workspace inválida: {exc}") from exc
    if not resolved.is_dir():
        raise HTTPException(status_code=400, detail="El workspace debe ser un directorio")
    from storage.settings import save_workspace_path

    return WorkspaceResponse(path=save_workspace_path(str(resolved)))


@router.get("/api/v1/settings", response_model=SettingsResponse)
async def get_settings_endpoint() -> SettingsResponse:
    return _settings_summary()


@router.post("/api/v1/settings", response_model=SettingsResponse)
async def update_settings_endpoint(req: SettingsUpdateRequest) -> SettingsResponse:
    updates = {
        field: getattr(req, field)
        for field in _SETTINGS_FIELDS
        if getattr(req, field, None) is not None
    }
    api_keys = req.api_keys or {}
    try:
        update_settings(updates)
        if api_keys:
            save_api_keys(api_keys)
    except (ValidationError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _invalidate_provider_cache()
    return _settings_summary()


@router.get("/api/v1/settings/export")
async def export_settings() -> dict:
    return get_settings()


@router.post("/api/v1/settings/import", response_model=SettingsResponse)
async def import_settings(data: dict) -> SettingsResponse:
    sanitized = {key: value for key, value in data.items() if key in _IMPORT_ALLOWED_KEYS}
    if not sanitized:
        raise HTTPException(status_code=400, detail="No valid settings keys found")
    try:
        update_settings(sanitized)
    except (ValidationError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _invalidate_provider_cache()
    return _settings_summary()


@router.post("/api/v1/settings/reset", response_model=SettingsResponse)
async def reset_settings_endpoint() -> SettingsResponse:
    reset_settings()
    _invalidate_provider_cache()
    return _settings_summary()


@router.get("/api/v1/env/key/{provider}")
async def get_key_status(provider: str) -> dict:
    key = get_provider_api_key(provider)
    return {"provider": provider, "configured": bool(key)}
