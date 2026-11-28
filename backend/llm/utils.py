import itertools
import json
import logging
from types import SimpleNamespace
from typing import Any

import httpx
from google.genai import types as genai_types

logger = logging.getLogger("nex.llm")

_call_ids = itertools.count(1)


def build_genai_response(text: str, tool_calls: list[tuple[str, dict]]) -> Any:
    """Envuelve texto y tool-calls en tipos reales de google-genai.

    `save_chat_history` sólo conserva instancias de `types.Content`; los wrappers
    falsos hacían que se perdieran las respuestas de providers no-Gemini.
    """
    parts: list[genai_types.Part] = []
    if text:
        parts.append(genai_types.Part.from_text(text=text))
    function_calls: list[genai_types.FunctionCall] = []
    for name, args in tool_calls:
        fc = genai_types.FunctionCall(name=name, args=args or {})
        function_calls.append(fc)
        parts.append(genai_types.Part(function_call=fc))
    content = genai_types.Content(role="model", parts=parts)
    return SimpleNamespace(
        text=text or "",
        function_calls=function_calls,
        candidates=[SimpleNamespace(content=content)],
    )


def _image_url_part(part: Any) -> dict | None:
    inline = getattr(part, "inline_data", None)
    if inline is None:
        return None
    import base64

    data = getattr(inline, "data", b"") or b""
    mime = getattr(inline, "mime_type", "") or "image/png"
    return {
        "type": "image_url",
        "image_url": {"url": f"data:{mime};base64,{base64.b64encode(data).decode()}"},
    }


def convert_content_to_openai_messages(
    contents: list | None,
    system_instruction: str | None = None,
) -> list[dict]:
    messages: list[dict] = []
    if system_instruction:
        messages.append({"role": "system", "content": system_instruction})
    pending_ids: dict[str, list[str]] = {}

    for content in (contents or []):
        if content is None:
            continue
        role = getattr(content, "role", "user")
        role = "assistant" if role == "model" else role
        text_parts: list[str] = []
        image_parts: list[dict] = []
        tool_calls: list[dict] = []
        responses: list[tuple[str, str]] = []

        for part in (getattr(content, "parts", None) or []):
            if part is None:
                continue
            try:
                if hasattr(part, "text") and part.text is not None:
                    text_parts.append(str(part.text))
            except Exception:
                pass
            image = _image_url_part(part)
            if image:
                image_parts.append(image)
            try:
                fc = getattr(part, "function_call", None)
                if fc is not None:
                    args = dict(fc.args) if hasattr(fc, "args") and fc.args else {}
                    name = str(fc.name) if hasattr(fc, "name") else ""
                    call_id = f"call_{name}_{next(_call_ids)}"
                    pending_ids.setdefault(name, []).append(call_id)
                    tool_calls.append({
                        "id": call_id,
                        "type": "function",
                        "function": {
                            "name": name,
                            "arguments": json.dumps(args, ensure_ascii=False),
                        },
                    })
            except Exception:
                pass
            try:
                fr = getattr(part, "function_response", None)
                if fr is not None:
                    name = str(fr.name) if hasattr(fr, "name") else ""
                    queue = pending_ids.setdefault(name, [])
                    call_id = queue.pop(0) if queue else f"call_{name}_orphan_{next(_call_ids)}"
                    resp = dict(fr.response) if hasattr(fr, "response") and fr.response else {}
                    responses.append((call_id, json.dumps(resp, ensure_ascii=False)))
            except Exception:
                pass

        if responses:
            for call_id, payload in responses:
                messages.append({"role": "tool", "tool_call_id": call_id, "content": payload})
        elif tool_calls:
            messages.append({
                "role": "assistant",
                "content": "\n".join(text_parts) if text_parts else "",
                "tool_calls": tool_calls,
            })
        else:
            text = "\n".join(text_parts)
            content_value: str | list[dict] = text
            if image_parts:
                content_value = ([{"type": "text", "text": text}] if text else []) + image_parts
            messages.append({"role": role, "content": content_value})

    def _empty(m: dict) -> bool:
        value = m.get("content")
        return not (value.strip() if isinstance(value, str) else bool(value)) and "tool_calls" not in m

    if not messages or all(_empty(m) for m in messages):
        messages = [{"role": "user", "content": "Hello"}]

    return messages


def _anthropic_image_part(part: Any) -> dict | None:
    inline = getattr(part, "inline_data", None)
    if inline is None:
        return None
    import base64

    data = getattr(inline, "data", b"") or b""
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": getattr(inline, "mime_type", "") or "image/png",
            "data": base64.b64encode(data).decode(),
        },
    }


def convert_content_to_anthropic_messages(
    contents: list | None,
    system_instruction: str | None = None,
) -> tuple[str | None, list[dict]]:
    system = system_instruction
    messages: list[dict] = []
    pending_ids: dict[str, list[str]] = {}
    pending_results: list[dict] = []

    def flush_results() -> None:
        if pending_results:
            messages.append({"role": "user", "content": list(pending_results)})
            pending_results.clear()

    for content in (contents or []):
        if content is None:
            continue
        role = getattr(content, "role", "user")
        role = "assistant" if role == "model" else role
        text_parts: list[str] = []
        blocks: list[dict] = []
        tool_uses: list[dict] = []
        has_response = False

        for part in (getattr(content, "parts", None) or []):
            if part is None:
                continue
            try:
                if hasattr(part, "text") and part.text is not None:
                    text_parts.append(str(part.text))
            except Exception:
                pass
            image = _anthropic_image_part(part)
            if image:
                blocks.append(image)
            try:
                fc = getattr(part, "function_call", None)
                if fc is not None:
                    args = dict(fc.args) if hasattr(fc, "args") and fc.args else {}
                    name = str(fc.name) if hasattr(fc, "name") else ""
                    call_id = f"toolu_{name}_{next(_call_ids)}"
                    pending_ids.setdefault(name, []).append(call_id)
                    tool_uses.append({
                        "type": "tool_use",
                        "id": call_id,
                        "name": name,
                        "input": args,
                    })
            except Exception:
                pass
            try:
                fr = getattr(part, "function_response", None)
                if fr is not None:
                    has_response = True
                    name = str(fr.name) if hasattr(fr, "name") else ""
                    queue = pending_ids.setdefault(name, [])
                    call_id = queue.pop(0) if queue else f"toolu_{name}_orphan_{next(_call_ids)}"
                    resp = dict(fr.response) if hasattr(fr, "response") and fr.response else {}
                    pending_results.append({
                        "type": "tool_result",
                        "tool_use_id": call_id,
                        "content": json.dumps(resp, ensure_ascii=False),
                    })
            except Exception:
                pass

        if has_response:
            continue
        flush_results()
        if text_parts:
            blocks.insert(0, {"type": "text", "text": "\n".join(text_parts)})
        blocks.extend(tool_uses)
        if blocks:
            value = blocks[0]["text"] if len(blocks) == 1 and blocks[0]["type"] == "text" else blocks
            messages.append({"role": role, "content": value})
        else:
            messages.append({"role": role, "content": ""})

    flush_results()

    def _empty(m: dict) -> bool:
        value = m.get("content")
        return not (value.strip() if isinstance(value, str) else bool(value))

    if not messages or all(_empty(m) for m in messages):
        messages = [{"role": "user", "content": "Hello"}]

    return system, messages


def _stored_generation_values() -> dict[str, float | int | str]:
    from storage.settings import get_settings

    settings = get_settings()
    return {
        "temperature": settings["temperature"],
        "top_p": settings["top_p"],
        "max_tokens": settings["max_tokens"],
        "timeout": settings["timeout"],
    }


def _config_value(config: Any, name: str) -> Any:
    if config is None:
        return None
    value = getattr(config, name, None)
    return value


def get_temperature(config=None) -> float:
    configured = _config_value(config, "temperature")
    if configured is not None:
        return float(configured)
    return float(_stored_generation_values()["temperature"])


def get_top_p(config=None) -> float:
    configured = _config_value(config, "top_p")
    if configured is not None:
        return float(configured)
    return float(_stored_generation_values()["top_p"])


def get_max_tokens(config=None) -> int:
    configured = _config_value(config, "max_tokens") or _config_value(config, "max_output_tokens")
    if configured is not None:
        return int(configured)
    return int(_stored_generation_values()["max_tokens"])


def get_timeout(config=None) -> int:
    configured = _config_value(config, "timeout")
    if configured is not None:
        return int(configured)
    return int(_stored_generation_values()["timeout"])


def resolve_provider_base_url(provider: str, explicit: str | None = None) -> str:
    if explicit:
        return explicit.rstrip("/")
    from storage.settings import get_settings

    custom = get_settings().get("custom_api_urls", {}).get(provider, "")
    return custom.rstrip("/") if custom else ""


async def async_post_json(
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout: int = 120,
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=httpx.Timeout(timeout)) as client:
        response = await client.post(url, json=body, headers=headers)
        response.raise_for_status()
        return response.json()


def convert_tools_to_openai(tools: list) -> list[dict]:
    def _fn(fd) -> dict:
        return {
            "type": "function",
            "function": {
                "name": fd.get("name", ""),
                "description": fd.get("description", ""),
                "parameters": schema_to_dict(fd.get("parameters", {})),
            },
        }

    result = []
    for tool in tools:
        if isinstance(tool, dict):
            for fd in tool.get("function_declarations", []):
                result.append(_fn(fd))
        else:
            try:
                fds = getattr(tool, "function_declarations", None) or []
                for fd in fds:
                    name = getattr(fd, "name", "") or ""
                    description = getattr(fd, "description", "") or ""
                    params = getattr(fd, "parameters", None)
                    result.append({
                        "type": "function",
                        "function": {
                            "name": name,
                            "description": description,
                            "parameters": schema_to_dict(params),
                        },
                    })
            except Exception:
                pass
    return result


def convert_tools_to_anthropic(tools: list) -> list[dict]:
    anthropic_tools = []
    for t in tools:
        if isinstance(t, dict):
            fds = t.get("function_declarations", [{}])
            for fd in fds:
                anthropic_tools.append({
                    "name": fd.get("name", ""),
                    "description": fd.get("description", ""),
                    "input_schema": schema_to_dict(fd.get("parameters", {})),
                })
            continue
        for fd in getattr(t, "function_declarations", None) or [{}]:
            anthropic_tools.append({
                "name": getattr(fd, "name", "") or "",
                "description": getattr(fd, "description", "") or "",
                "input_schema": schema_to_dict(getattr(fd, "parameters", None)),
            })
    return anthropic_tools


def schema_to_dict(schema) -> dict:
    """Normaliza un esquema de parámetros (dict o Schema de google.genai.types)
    a JSON puro, para poder serializarlo en requests a OpenAI/Anthropic/FreeLLM."""
    if schema is None:
        return {}
    if isinstance(schema, dict):
        result: dict = {}
        for k, v in schema.items():
            if k == "properties" and isinstance(v, dict):
                result[k] = {sk: schema_to_dict(sv) for sk, sv in v.items()}
            elif k == "items":
                result[k] = schema_to_dict(v)
            elif k in ("required", "enum") and isinstance(v, (list, tuple)):
                result[k] = list(v)
            elif k == "type" and isinstance(v, str):
                result[k] = v
            else:
                result[k] = v
        return result

    result: dict = {}
    try:
        t = getattr(schema, "type", None)
        if t is not None:
            result["type"] = t.name.lower() if hasattr(t, "name") else str(t)
    except Exception:
        result["type"] = "object"
    try:
        props = getattr(schema, "properties", None)
        if props:
            result["properties"] = {k: schema_to_dict(v) for k, v in props.items()}
            reqs = getattr(schema, "required", None)
            if reqs:
                result["required"] = list(reqs)
    except Exception:
        pass
    try:
        items = getattr(schema, "items", None)
        if items is not None:
            result["items"] = schema_to_dict(items)
    except Exception:
        pass
    try:
        description = getattr(schema, "description", None)
        if description:
            result["description"] = description
    except Exception:
        pass
    try:
        enum = getattr(schema, "enum", None)
        if enum:
            result["enum"] = list(enum)
    except Exception:
        pass
    return result
