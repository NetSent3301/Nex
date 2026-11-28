"""Rutas de sistema: UI web, salud, métricas, Ollama, subida y limpieza."""
import base64
import logging
import os

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from api.schemas import MetricsResponse, OllamaModelsResponse
from storage.memory import (
    MAX_HISTORY_MESSAGES,
    _get_history_file,
    estimate_message_tokens,
    load_chat_history,
)
from storage.settings import get_settings

try:
    import psutil as _psutil
except ImportError:
    _psutil = None

router = APIRouter()
logger = logging.getLogger("nex.api.system")

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WEB_INDEX = os.path.join(_BACKEND_DIR, "web", "index.html")
STORAGE_DIR = os.path.join(_BACKEND_DIR, "storage")

MAX_IMAGE_SIZE = 20 * 1024 * 1024


@router.get("/")
async def web_ui() -> FileResponse:
    return FileResponse(WEB_INDEX)


@router.get("/api/v1/health")
async def health() -> dict[str, str]:
    return {"status": "healthy", "agent": "Nex"}


@router.get("/api/v1/auth/token")
async def auth_token() -> dict[str, str | bool]:
    from api.security import get_api_token, token_required

    return {"token": get_api_token(), "required": token_required()}


def _context_buffer_pct(session_id: str) -> float:
    budget = max(1, get_settings()["context_size"] * 1000)
    history = load_chat_history(session_id)[-MAX_HISTORY_MESSAGES:]
    used = sum(estimate_message_tokens(message) for message in history)
    return round(max(0, min(100, used / budget * 100)), 1)


@router.get("/api/v1/metrics", response_model=MetricsResponse)
def get_metrics(session_id: str = "default") -> MetricsResponse:
    """Sync: el muestreo de CPU no bloquea el event loop."""
    memory_pct = 0.0
    cpu_pct = 0.0

    if _psutil is not None:
        try:
            memory_pct = round(float(_psutil.virtual_memory().percent), 1)
            cpu_pct = round(float(_psutil.cpu_percent(interval=0.1)), 1)
        except Exception as e:
            logger.error(f"Failed to read process metrics: {e}")

    if _psutil is None or (memory_pct == 0.0 and cpu_pct == 0.0):
        try:
            with open("/proc/meminfo") as f:
                lines = f.readlines()
                mem_total = int(lines[0].split()[1])
                mem_avail = int(lines[2].split()[1])
                memory_pct = round((1 - mem_avail / mem_total) * 100, 1)
        except Exception:
            memory_pct = 0.0

        try:
            import time

            with open("/proc/stat") as f:
                fields = f.readline().split()
                prev_idle = int(fields[4])
                prev_total = sum(int(v) for v in fields[1:])
            time.sleep(0.1)
            with open("/proc/stat") as f:
                fields = f.readline().split()
                idle = int(fields[4])
                total = sum(int(v) for v in fields[1:])
            delta_idle = idle - prev_idle
            delta_total = total - prev_total
            cpu_pct = round((1 - delta_idle / delta_total) * 100, 1) if delta_total else 0.0
        except Exception:
            cpu_pct = 0.0

    return MetricsResponse(
        memory=memory_pct,
        context_buffer=_context_buffer_pct(session_id),
        agent_status="online",
        cpu=cpu_pct,
    )


@router.get("/api/v1/ollama/models", response_model=OllamaModelsResponse)
async def get_ollama_models() -> OllamaModelsResponse:
    from llm.ollama_provider import detect_ollama_models, is_ollama_running

    return OllamaModelsResponse(
        models=detect_ollama_models(),
        running=is_ollama_running(),
    )


@router.post("/api/v1/upload/image")
async def upload_image(file: UploadFile = File(...)):
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Only image files are supported")

    contents = await file.read()

    if len(contents) > MAX_IMAGE_SIZE:
        raise HTTPException(status_code=400, detail="Image too large (max 20 MB)")

    b64 = base64.b64encode(contents).decode("utf-8")

    return {
        "success": True,
        "filename": file.filename,
        "mime_type": file.content_type,
        "size_kb": round(len(contents) / 1024, 1),
        "image_data": b64,
    }


@router.post("/api/v1/clear-history")
async def clear_all_history() -> dict:
    import glob as g

    deleted = 0
    for history_file in g.glob(os.path.join(STORAGE_DIR, ".nex_history*.json")):
        try:
            os.remove(history_file)
            deleted += 1
        except OSError:
            continue
    return {"success": True, "deleted": deleted}


@router.delete("/api/v1/history/{session_id}")
async def delete_session_history(session_id: str) -> dict:
    """Borra únicamente el historial de una sesión (id saneado por `memory`)."""
    from storage.memory import clear_history

    safe_id = (session_id or "default").strip()[:128]
    history_file = _get_history_file(safe_id)
    deleted = os.path.exists(history_file)
    clear_history(safe_id)
    return {"success": True, "deleted": 1 if deleted else 0, "session_id": safe_id}


@router.delete("/api/v1/sessions/{session_id}")
async def delete_session(session_id: str) -> dict:
    return await delete_session_history(session_id)
