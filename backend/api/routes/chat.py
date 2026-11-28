"""Rutas de chat: chat autónomo multi-paso (POST /api/chat) y streaming SSE.

Ambos comparten el mismo bucle: historial persistente + tools + llamadas al
proveedor LLM configurado hasta obtener una respuesta final.
"""
import base64
import json
import logging
import threading
from typing import Any, Iterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from google.genai import types

from api.schemas import ChatRequest, ChatResponse
from config.loader import build_system_prompt
from storage.memory import (
    MAX_HISTORY_MESSAGES,
    load_chat_history,
    save_chat_history,
    trim_messages,
)
from storage.settings import get_settings, get_workspace_path
from tools.registry import create_default_registry

logger = logging.getLogger("nex.api.chat")

router = APIRouter()

KNOWN_PROVIDERS = {"gemini", "openai", "anthropic", "deepseek", "freellm", "ollama"}

_cancel_lock = threading.Lock()
_cancel_events: dict[str, threading.Event] = {}


def _get_provider(provider_name: str | None = None, model_name: str | None = None):
    from llm.factory import build_provider

    try:
        if provider_name and provider_name.split("/", 1)[0] not in KNOWN_PROVIDERS:
            raise ValueError(f"Proveedor desconocido: {provider_name}")
        return build_provider(provider_name, model_name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


def _validate_request(request: ChatRequest) -> None:
    if len(request.message) > 50000:
        raise HTTPException(status_code=400, detail="Message too long (max 50,000 characters)")
    if request.image_data and len(request.image_data) > 20 * 1024 * 1024 * 4 // 3:
        raise HTTPException(status_code=400, detail="Image data too large (max 20 MB)")


def _build_history(request: ChatRequest) -> list[Any]:
    settings = get_settings()
    historial_previo = trim_messages(
        load_chat_history(request.session_id),
        MAX_HISTORY_MESSAGES,
        max_tokens=settings["context_size"] * 1000,
    )

    user_parts = [types.Part.from_text(text=request.message)]
    if request.image_data and request.image_mime:
        try:
            img_bytes = base64.b64decode(request.image_data)
            user_parts.append(
                types.Part.from_bytes(data=img_bytes, mime_type=request.image_mime)
            )
        except Exception as e:
            logger.error(f"Failed to decode image: {e}")

    return historial_previo + [types.Content(role="user", parts=user_parts)]


def _build_config(system_instruction: str, tools_metadata: list[dict]) -> Any:
    settings = get_settings()
    custom_url = settings.get("custom_api_urls", {}).get("gemini", "")
    http_options = types.HttpOptions(
        base_url=custom_url or None, timeout=settings["timeout"]
    )
    return types.GenerateContentConfig(
        system_instruction=system_instruction,
        tools=tools_metadata,
        temperature=settings["temperature"],
        top_p=settings["top_p"],
        max_output_tokens=settings["max_tokens"],
        http_options=http_options,
    )


def _execute_tool(registry, tool_name: str, tool_args: dict) -> dict:
    try:
        tool = registry.get(tool_name)
        return tool.execute(**tool_args)
    except Exception as e:
        return {"success": False, "error": str(e)}


def _load_system_instruction(workspace_root: str, lang: str) -> str:
    try:
        return build_system_prompt(workspace_root=workspace_root, language=lang)
    except Exception as e:
        logger.error(f"Failed to load system prompt: {e}")
        from llm.gemini import get_system_prompt

        return get_system_prompt()


def _require_workspace() -> str:
    workspace_root = get_workspace_path()
    if not workspace_root:
        raise HTTPException(
            status_code=400,
            detail="No hay un Workspace activo. Configúralo con: set-workspace <ruta>",
        )
    return workspace_root


def _sse(event: str, data: Any, event_id: int) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    return f"id: {event_id}\nevent: {event}\ndata: {payload}\n\n"


def _register_cancel(session_id: str) -> threading.Event:
    event = threading.Event()
    with _cancel_lock:
        _cancel_events[session_id] = event
    return event


def _unregister_cancel(session_id: str, event: threading.Event) -> None:
    with _cancel_lock:
        if _cancel_events.get(session_id) is event:
            _cancel_events.pop(session_id, None)


def _request_cancel(session_id: str) -> None:
    with _cancel_lock:
        event = _cancel_events.get(session_id)
    if event is not None:
        event.set()


def _iter_chunks(provider: Any, contents: list[Any], config: Any) -> Iterator[Any]:
    stream = getattr(provider, "generate_content_stream", None)
    if stream is not None:
        for chunk in stream(contents=contents, config=config):
            yield chunk
        return
    yield provider.generate_content(contents=contents, config=config)


def _chunk_parts(chunk: Any) -> list[Any]:
    parts: list[Any] = []
    for candidate in getattr(chunk, "candidates", None) or []:
        content = getattr(candidate, "content", None)
        if content is not None:
            parts.extend(getattr(content, "parts", None) or [])
    return parts


def _collect_chunk(
    chunk: Any,
    texts: list[str],
    parts: list[Any],
    calls: list[Any],
) -> str:
    text = getattr(chunk, "text", None)
    if text:
        texts.append(str(text))
    chunk_parts = _chunk_parts(chunk)
    for part in chunk_parts:
        parts.append(part)
        call = getattr(part, "function_call", None)
        if call is not None:
            calls.append(call)
    if not chunk_parts:
        for call in getattr(chunk, "function_calls", None) or []:
            calls.append(call)
    return str(text) if text else ""


def _assistant_content(texts: list[str], parts: list[Any]) -> Any | None:
    if parts:
        return types.Content(role="model", parts=parts)
    text = "".join(texts)
    if text:
        return types.Content(role="model", parts=[types.Part.from_text(text=text)])
    return None


@router.post("/api/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    """Sync: FastAPI lo ejecuta en threadpool y no bloquea el event loop."""
    _validate_request(request)

    workspace_root = _require_workspace()
    lang = request.language or get_settings().get("language", "es")
    system_instruction = _load_system_instruction(workspace_root, lang)

    provider = _get_provider(request.provider, request.model)
    registry = create_default_registry()
    tools_metadata = registry.get_all_tools_metadata()

    chat_history = _build_history(request)
    config = _build_config(system_instruction, tools_metadata)

    try:
        response = provider.generate_content(contents=chat_history, config=config)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error del proveedor LLM: {e}")

    explanations: list[str] = []
    for iteration in range(get_settings()["max_tool_calls"]):
        if not response.function_calls:
            try:
                chat_history.append(response.candidates[0].content)
            except Exception as e:
                logger.error(f"Failed to append assistant response to history: {e}")
            final_reply = "\n\n".join(
                part for part in [*explanations, response.text or ""] if part
            )
            save_chat_history(chat_history, request.session_id)
            return ChatResponse(response=final_reply)

        if response.text:
            explanations.append(response.text.strip())
        try:
            chat_history.append(response.candidates[0].content)
        except Exception as e:
            logger.error(f"Failed to append function call response to history: {e}")

        for call in response.function_calls:
            tool_args = dict(call.args)
            tool_args["workspace_root"] = workspace_root
            tool_result = _execute_tool(registry, call.name, tool_args)

            chat_history.append(
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_function_response(
                            name=call.name, response=tool_result
                        )
                    ],
                )
            )

        try:
            response = provider.generate_content(contents=chat_history, config=config)
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Error del proveedor LLM en iteración {iteration + 1}: {e}",
            )

    final_reply = "\n\n".join([
        "Lo siento, la operación tomó demasiadas iteraciones. "
        "Intenta de nuevo con una instrucción más simple.",
        *explanations,
    ])
    save_chat_history(chat_history, request.session_id)
    return ChatResponse(response=final_reply)


@router.post("/api/chat/stream")
async def chat_stream(request: ChatRequest):
    _validate_request(request)
    workspace_root = _require_workspace()
    lang = request.language or get_settings().get("language", "es")
    explain_hint = ""
    if get_settings().get("explain_mode", True):
        explain_hint = (
            "\n\n[MODO EXPLICADOR ACTIVADO]\n"
            "Antes de ejecutar cada herramienta, escribe UNA frase breve (1 línea) "
            "en el idioma del usuario explicando POR QUÉ la usas, por ejemplo: "
            "'Voy a consultar el DNS para ver dónde apunta el dominio.' "
            "Después ejecuta la herramienta y continúa normalmente."
        )
    system_instruction = (
        _load_system_instruction(workspace_root, lang) + f"\n\n{explain_hint}"
    )

    provider = _get_provider(request.provider, request.model)
    registry = create_default_registry()
    tools_metadata = registry.get_all_tools_metadata()

    chat_history = _build_history(request)
    config = _build_config(system_instruction, tools_metadata)

    def event_stream():
        nonlocal chat_history
        cancel_event = _register_cancel(request.session_id)
        seq = 0

        def emit(event: str, data: Any) -> str:
            nonlocal seq
            seq += 1
            return _sse(event, data, seq)

        def cancelled() -> bool:
            return cancel_event.is_set()

        try:
            for iteration in range(get_settings()["max_tool_calls"]):
                if cancelled():
                    yield emit("cancelled", {"session_id": request.session_id})
                    yield emit("done", {})
                    return

                texts: list[str] = []
                parts: list[Any] = []
                calls: list[Any] = []
                try:
                    for chunk in _iter_chunks(provider, chat_history, config):
                        if cancelled():
                            yield emit("cancelled", {"session_id": request.session_id})
                            yield emit("done", {})
                            return
                        chunk_text = _collect_chunk(chunk, texts, parts, calls)
                        if chunk_text:
                            yield emit("text", chunk_text)
                except Exception as e:
                    message = (
                        f"⚠️ Error del proveedor"
                        f"{f' en iteración {iteration + 1}' if iteration else ''}: {e}"
                    )
                    yield emit("error", {"message": message})
                    yield emit("text", message)
                    yield emit("done", {})
                    return

                assistant = _assistant_content(texts, parts)
                if assistant is not None:
                    chat_history.append(assistant)

                if not calls:
                    try:
                        save_chat_history(chat_history, request.session_id)
                    except Exception as e:
                        logger.error(f"Failed to save stream chat history: {e}")
                    yield emit("done", {})
                    return

                for call in calls:
                    if cancelled():
                        yield emit("cancelled", {"session_id": request.session_id})
                        yield emit("done", {})
                        return

                    tool_name = str(getattr(call, "name", ""))
                    tool_args = dict(getattr(call, "args", None) or {})
                    tool_args["workspace_root"] = workspace_root

                    tool = None
                    tool_description = ""
                    try:
                        tool = registry.get(tool_name)
                        tool_description = tool.description
                    except Exception as e:
                        logger.error(f"Failed to resolve tool {tool_name}: {e}")

                    yield emit(
                        "tool_start",
                        {
                            "tool": tool_name,
                            "args": tool_args,
                            "description": tool_description,
                        },
                    )

                    if tool is None:
                        tool_result = {
                            "success": False,
                            "error": f"Herramienta desconocida: {tool_name}",
                        }
                    else:
                        try:
                            tool_result = tool.execute(**tool_args)
                        except Exception as e:
                            tool_result = {"success": False, "error": str(e)}

                    yield emit("tool_end", {"tool": tool_name, "result": tool_result})

                    chat_history.append(
                        types.Content(
                            role="user",
                            parts=[
                                types.Part.from_function_response(
                                    name=tool_name, response=tool_result
                                )
                            ],
                        )
                    )

            message = "⚠️ La operación tomó demasiadas iteraciones."
            yield emit("text", message)
            try:
                save_chat_history(chat_history, request.session_id)
            except Exception as e:
                logger.error(f"Failed to save final stream chat history: {e}")
            yield emit("done", {})
        finally:
            _unregister_cancel(request.session_id, cancel_event)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete("/api/v1/chat/stream/{session_id}")
async def cancel_chat_stream(session_id: str) -> dict[str, Any]:
    _request_cancel(session_id)
    return {"success": True, "session_id": session_id}
