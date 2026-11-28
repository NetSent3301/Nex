import json
import os
import tempfile
from typing import Any

from dotenv import load_dotenv, set_key, unset_key
from pydantic import ValidationError

from config.settings import NexSettings

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETTINGS_FILE = os.path.join(_BACKEND_DIR, ".nex_settings.json")
ENV_FILE = os.path.join(_BACKEND_DIR, ".env")

load_dotenv(ENV_FILE)

ENV_PROVIDERS = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "freellm": "FREELM_API_KEY",
}

MANAGED_KEY_PREFIXES = (
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "DEEPSEEK_API_KEY",
    "FREELM_API_KEY",
)


def _settings_path() -> str:
    return os.environ.get("NEX_SETTINGS_FILE") or SETTINGS_FILE


def _env_path() -> str:
    return os.environ.get("NEX_ENV_FILE") or ENV_FILE


def invalidate_settings_cache() -> None:
    return None


def _load_raw() -> dict[str, Any]:
    path = _settings_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError) as exc:
        raise RuntimeError(f"No se pudo leer {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"Formato inválido en {path}: se esperaba un objeto JSON")
    return data


def _validate_update(key: str, value: Any) -> None:
    if key not in NexSettings.model_fields:
        raise ValueError(f"Setting desconocido: {key}")
    if key == "custom_api_urls" and isinstance(value, dict):
        cleaned = {name: url for name, url in value.items() if url is not None and url != ""}
        NexSettings.model_validate({"custom_api_urls": cleaned})
        return
    NexSettings.model_validate({key: value})


def _parse_settings(raw: dict[str, Any]) -> NexSettings:
    try:
        return NexSettings.model_validate(raw)
    except ValidationError:
        valid: dict[str, Any] = {}
        for name in NexSettings.model_fields:
            if name not in raw:
                continue
            try:
                parsed = NexSettings.model_validate({name: raw[name]})
                valid[name] = getattr(parsed, name)
            except ValidationError:
                continue
        return NexSettings.model_validate(valid)


def _save_raw(data: dict[str, Any]) -> None:
    path = _settings_path()
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=directory, prefix=".nex_settings-", delete=False
        ) as handle:
            json.dump(data, handle, indent=4, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
            tmp_path = handle.name
        os.replace(tmp_path, path)
    except OSError as exc:
        raise RuntimeError(f"No se pudo escribir {path}: {exc}") from exc


def get_settings() -> dict[str, Any]:
    return _parse_settings(_load_raw()).model_dump()


def update_settings(updates: dict[str, Any]) -> dict[str, Any]:
    merged = _load_raw()
    for key, value in updates.items():
        if key not in NexSettings.model_fields or value is None:
            continue
        _validate_update(key, value)
        if key == "custom_api_urls" and isinstance(value, dict):
            current = dict(merged.get("custom_api_urls") or {})
            for name, url in value.items():
                if url is None or url == "":
                    current.pop(name, None)
                else:
                    current[name] = url
            merged[key] = current
        else:
            merged[key] = value
    parsed = _parse_settings(merged)
    _save_raw(parsed.model_dump())
    return parsed.model_dump()


def reset_settings() -> dict[str, Any]:
    _save_raw({})
    return get_settings()


def save_workspace_path(path: str) -> str:
    if not os.path.isdir(path):
        raise ValueError(f"La ruta no es un directorio: {path}")
    absolute_path = os.path.abspath(path)
    update_settings({"workspace_path": absolute_path})
    return absolute_path


def get_workspace_path() -> str | None:
    env_path = os.environ.get("NEX_WORKSPACE")
    if env_path:
        return os.path.abspath(env_path)
    path = get_settings().get("workspace_path")
    return str(path) if path else None


def _normalize_env_key(key: str) -> str | None:
    if key in ENV_PROVIDERS:
        return ENV_PROVIDERS[key]
    if key in MANAGED_KEY_PREFIXES or key.startswith("GEMINI_API_KEY_"):
        return key
    if any(key.startswith(prefix + "_") for prefix in MANAGED_KEY_PREFIXES):
        return key
    return None


def save_env_var(key: str, value: str) -> str:
    env_key = _normalize_env_key(key) or key
    path = _env_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if value == "":
        unset_key(path, env_key)
        os.environ.pop(env_key, None)
        return value
    set_key(path, env_key, value, quote_mode="never")
    os.environ[env_key] = value
    return value


def save_api_keys(keys: dict[str, str | None]) -> dict[str, bool]:
    results: dict[str, bool] = {}
    path = _env_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    for provider, key in keys.items():
        env_key = _normalize_env_key(provider)
        if not env_key:
            results[provider] = False
            continue
        if not key:
            unset_key(path, env_key)
            os.environ.pop(env_key, None)
            results[provider] = True
            continue
        set_key(path, env_key, key, quote_mode="never")
        os.environ[env_key] = key
        results[provider] = True
    return results


def get_provider_api_key(provider: str) -> str:
    env_var = ENV_PROVIDERS.get(provider, "")
    return os.getenv(env_var, "") if env_var else ""


def get_provider_api_keys(provider: str) -> list[str]:
    env_var = ENV_PROVIDERS.get(provider)
    if not env_var:
        return []
    keys = [os.getenv(env_var, "")]
    if provider == "gemini":
        keys.extend(os.getenv(f"{env_var}_{suffix}", "") for suffix in ("1", "2", "BACKUP"))
    return [key for key in keys if key]
