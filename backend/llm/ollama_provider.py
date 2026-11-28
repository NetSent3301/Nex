import json
import os
import urllib.error
import urllib.request
from typing import Any

from llm.provider import LLMProvider
from llm.utils import (
    build_genai_response,
    get_max_tokens,
    get_temperature,
    get_timeout,
    get_top_p,
)

OLLAMA_DEFAULT_BASE_URL = "http://127.0.0.1:11434"


def get_ollama_base_url() -> str:
    """URL de Ollama: entorno > custom_api_urls > default (misma resolución que `connect`)."""
    from storage.settings import get_settings

    custom = get_settings().get("custom_api_urls", {}).get("ollama", "")
    base = os.environ.get("OLLAMA_BASE_URL", "").strip() or custom or OLLAMA_DEFAULT_BASE_URL
    return base.rstrip("/")


def _fetch_ollama_tags(base_url: str | None = None, timeout: float = 3.0) -> dict | None:
    url = f"{base_url or get_ollama_base_url()}/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", "replace"))
    except Exception:
        return None


def detect_ollama_models() -> list[str]:
    """Modelos instalados vía API HTTP `/api/tags` (sin depender del binario `ollama`)."""
    data = _fetch_ollama_tags()
    if not data:
        return []
    return sorted(
        m.get("name", "") for m in data.get("models", []) if m.get("name")
    )


def is_ollama_running() -> bool:
    return _fetch_ollama_tags(timeout=2.0) is not None


class OllamaProvider(LLMProvider):
    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
    ) -> None:
        self.base_url = (base_url or get_ollama_base_url()).rstrip("/")
        self.model = model or self._get_default_model()

    def _generation_options(self) -> dict[str, Any]:
        return {
            "temperature": get_temperature(),
            "top_p": get_top_p(),
            "num_predict": get_max_tokens(),
        }

    def _get_default_model(self) -> str:
        models = detect_ollama_models()
        if models:
            return models[0]
        return "llama3.2:latest"

    def list_models(self) -> list[str]:
        return detect_ollama_models()

    async def generate(
        self, messages: list[dict] | str, tools: list[dict] | None = None
    ) -> Any:
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]

        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": self._generation_options(),
        }

        if tools:
            body["tools"] = tools

        try:
            result = self._call_ollama(body)
            return self._parse_response(result)
        except urllib.error.HTTPError as e:
            error_body = e.read().decode()
            raise RuntimeError(f"Ollama API error {e.code}: {error_body}")
        except Exception as e:
            raise RuntimeError(f"Ollama request failed: {e}")

    def generate_sync(self, message: str) -> str:
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": message}],
            "stream": False,
            "options": self._generation_options(),
        }

        payload = json.dumps(body).encode()
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
        )

        try:
            with urllib.request.urlopen(req, timeout=get_timeout()) as response:
                result = json.loads(response.read().decode())
                return result.get("message", {}).get("content", "")
        except urllib.error.HTTPError as e:
            error_body = e.read().decode()
            raise RuntimeError(f"Ollama API error {e.code}: {error_body}")
        except Exception as e:
            raise RuntimeError(f"Ollama request failed: {e}")

    def generate_with_image(self, prompt: str, image_base64: str, mime_type: str = "image/png") -> str:
        body = {
            "model": self.model,
            "messages": [{
                "role": "user",
                "content": prompt,
                "images": [image_base64],
            }],
            "stream": False,
            "options": self._generation_options(),
        }

        payload = json.dumps(body).encode()
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
        )

        try:
            with urllib.request.urlopen(req, timeout=get_timeout()) as response:
                result = json.loads(response.read().decode())
                return result.get("message", {}).get("content", "")
        except urllib.error.HTTPError as e:
            error_body = e.read().decode()
            raise RuntimeError(f"Ollama API error {e.code}: {error_body}")
        except Exception as e:
            raise RuntimeError(f"Ollama request failed: {e}")

    def _history_to_messages(self, contents: list, system_instruction: str | None = None) -> list[dict]:
        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        for content in contents:
            if content is None:
                continue
            role = getattr(content, "role", "user")
            role = "assistant" if role == "model" else role

            text_parts: list[str] = []
            image_parts: list[str] = []
            tool_calls: list[dict] = []
            is_function_response = False

            parts = getattr(content, "parts", None) or []
            for part in parts:
                if part is None:
                    continue
                try:
                    if hasattr(part, "text") and part.text is not None:
                        text_parts.append(str(part.text))
                except Exception:
                    pass
                try:
                    if hasattr(part, "inline_data") and part.inline_data is not None:
                        import base64
                        b64 = base64.b64encode(part.inline_data.data).decode()
                        image_parts.append(b64)
                except Exception:
                    pass
                try:
                    fc = getattr(part, "function_call", None)
                    if fc is not None:
                        try:
                            args = dict(fc.args) if hasattr(fc, 'args') and fc.args else {}
                        except Exception:
                            args = {}
                        tool_calls.append({
                            "function": {
                                "name": str(fc.name) if hasattr(fc, 'name') else "",
                                "arguments": args,
                            }
                        })
                except Exception:
                    pass
                try:
                    fr = getattr(part, "function_response", None)
                    if fr is not None:
                        is_function_response = True
                        try:
                            resp = dict(fr.response) if hasattr(fr, 'response') and fr.response else {}
                        except Exception:
                            resp = {}
                        text_parts.append(json.dumps(resp, ensure_ascii=False))
                except Exception:
                    pass

            if is_function_response:
                messages.append({
                    "role": "tool",
                    "content": "\n".join(text_parts) if text_parts else "",
                })
            elif tool_calls:
                messages.append({
                    "role": "assistant",
                    "content": "\n".join(text_parts) if text_parts else "",
                    "tool_calls": tool_calls,
                })
            else:
                msg: dict = {"role": role, "content": "\n".join(text_parts) if text_parts else ""}
                if image_parts:
                    msg["images"] = image_parts
                messages.append(msg)
        return messages

    def _tools_to_ollama(self, tools: list) -> list[dict]:
        result = []
        if not tools:
            return result
        for tool in tools:
            if tool is None:
                continue
            # Support both dict format (from registry) and object format (from genai SDK)
            if isinstance(tool, dict):
                fds = tool.get("function_declarations") or []
            else:
                fds = list(getattr(tool, 'function_declarations', []) or [])
            for fd in fds:
                if fd is None:
                    continue
                if isinstance(fd, dict):
                    params = fd.get("parameters") or {}
                    result.append({
                        "type": "function",
                        "function": {
                            "name": fd.get("name", ""),
                            "description": fd.get("description", ""),
                            "parameters": self._schema_to_dict(params),
                        },
                    })
                else:
                    params = getattr(fd, 'parameters', None) or {}
                    result.append({
                        "type": "function",
                        "function": {
                            "name": getattr(fd, 'name', ''),
                            "description": getattr(fd, 'description', ''),
                            "parameters": self._schema_to_dict(params),
                        },
                    })
        return result

    def _schema_to_dict(self, schema) -> dict:
        if schema is None:
            return {}
        # Handle plain dict
        if isinstance(schema, dict):
            result: dict = {}
            for k, v in schema.items():
                if k == "properties" and isinstance(v, dict):
                    result[k] = {sk: self._schema_to_dict(sv) for sk, sv in v.items()}
                elif k == "items" and v is not None:
                    result[k] = self._schema_to_dict(v)
                elif k == "required" and isinstance(v, list):
                    result[k] = list(v)
                elif k == "enum" and isinstance(v, list):
                    result[k] = list(v)
                elif k == "type":
                    result[k] = str(v).lower() if isinstance(v, str) else str(v)
                else:
                    result[k] = v
            return result
        # Handle Gemini SDK Schema object
        result = {}
        try:
            if hasattr(schema, 'type') and schema.type is not None:
                result["type"] = schema.type.name.lower() if hasattr(schema.type, 'name') else str(schema.type)
            elif hasattr(schema, 'type_') and schema.type_ is not None:
                result["type"] = schema.type_.name.lower() if hasattr(schema.type_, 'name') else str(schema.type_)
        except Exception:
            result["type"] = "object"
        try:
            if hasattr(schema, 'properties') and schema.properties:
                result["properties"] = {
                    k: self._schema_to_dict(v) for k, v in schema.properties.items()
                }
                if hasattr(schema, 'required') and schema.required:
                    result["required"] = list(schema.required)
        except Exception:
            pass
        try:
            if hasattr(schema, 'items') and schema.items:
                result["items"] = self._schema_to_dict(schema.items)
        except Exception:
            pass
        try:
            if hasattr(schema, 'description') and schema.description:
                result["description"] = schema.description
        except Exception:
            pass
        try:
            if hasattr(schema, 'enum') and schema.enum:
                result["enum"] = list(schema.enum)
        except Exception:
            pass
        return result

    def _call_ollama(self, body: dict) -> dict:
        payload = json.dumps(body).encode()
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=get_timeout()) as response:
            return json.loads(response.read().decode())

    def generate_content(
        self,
        model: str | None = None,
        contents=None,
        config=None,
        max_retries: int = 3,
    ):
        model_name = model or self.model
        system_instruction = None
        tools = None
        temperature = None
        options = self._generation_options()

        if config:
            try:
                if hasattr(config, "system_instruction") and config.system_instruction:
                    system_instruction = config.system_instruction
            except Exception:
                pass
            try:
                if hasattr(config, "tools") and config.tools:
                    tools = config.tools
            except Exception:
                pass
            try:
                if hasattr(config, "temperature") and config.temperature is not None:
                    temperature = config.temperature
            except Exception:
                pass

        if temperature is not None:
            options["temperature"] = temperature

        messages = self._history_to_messages(contents or [], system_instruction)
        ollama_tools = self._tools_to_ollama(tools) if tools else None

        body: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "stream": False,
        }
        body["options"] = options

        # Validate messages
        if not messages or all(
            not m.get("content", "").strip() and "tool_calls" not in m
            for m in messages
        ):
            body["messages"] = [{"role": "user", "content": "Hello"}]

        # First attempt: with tools
        if ollama_tools:
            body["tools"] = ollama_tools
            try:
                result = self._call_ollama(body)
                return self._parse_response(result)
            except urllib.error.HTTPError as e:
                error_body = e.read().decode()
                if e.code == 400:
                    body.pop("tools", None)
                else:
                    raise RuntimeError(f"Ollama API error {e.code}: {error_body}")
            except Exception as e:
                raise RuntimeError(f"Ollama request failed: {e}")

        # Second attempt (or first if no tools): without tools
        try:
            result = self._call_ollama(body)
            return self._parse_response(result)
        except urllib.error.HTTPError as e:
            error_body = e.read().decode()
            raise RuntimeError(f"Ollama API error {e.code}: {error_body}")
        except Exception as e:
            raise RuntimeError(f"Ollama request failed: {e}")

    def _parse_response(self, result: dict) -> Any:
        message = result.get("message") or {}
        text = message.get("content") or ""
        tool_calls_raw = result.get("tool_calls") or message.get("tool_calls") or []
        if isinstance(tool_calls_raw, dict):
            tool_calls_raw = [tool_calls_raw]

        calls: list[tuple[str, dict]] = []
        for tc in tool_calls_raw:
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            if not fn:
                continue
            raw_args = fn.get("arguments", {})
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args)
                except Exception:
                    raw_args = {}
            if not isinstance(raw_args, dict):
                raw_args = {}
            calls.append((fn.get("name", ""), raw_args))

        return build_genai_response(text, calls)

    def supports_tools(self) -> bool:
        return True

    def supports_images(self) -> bool:
        vision_keywords = ["vision", "llava", "moondream", "gemma3", "llama3.2-vision"]
        model_lower = self.model.lower()
        return any(kw in model_lower for kw in vision_keywords)
