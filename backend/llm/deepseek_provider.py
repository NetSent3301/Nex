import json
import os
from typing import Any

import httpx

from llm.provider import LLMProvider
from llm.utils import (
    async_post_json,
    build_genai_response,
    convert_content_to_openai_messages,
    convert_tools_to_openai,
    get_max_tokens,
    get_temperature,
    get_timeout,
    get_top_p,
)


class DeepSeekProvider(LLMProvider):
    BASE_URL = "https://api.deepseek.com/v1/chat/completions"

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "deepseek-chat",
        base_url: str | None = None,
    ) -> None:
        self.api_key = api_key or os.getenv("DEEPSEEK_API_KEY", "")
        if not self.api_key:
            raise ValueError(
                "No DeepSeek API key found. Set DEEPSEEK_API_KEY in .env"
            )
        self.model = model
        self.endpoint = (base_url or self.BASE_URL).rstrip("/")

    async def _post(
        self, body: dict[str, Any], timeout: int | None = None
    ) -> dict[str, Any]:
        return await async_post_json(
            self.endpoint,
            {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            body,
            timeout=timeout or get_timeout(),
        )

    async def generate(
        self, messages: list[dict] | str, tools: list[dict] | None = None
    ) -> Any:
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]

        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": get_temperature(),
            "top_p": get_top_p(),
            "max_tokens": get_max_tokens(),
        }

        if tools:
            converted = convert_tools_to_openai(tools)
            if converted:
                body["tools"] = converted
                body["tool_choice"] = "auto"

        result = await self._post(body)
        return self._parse_response(result)

    def generate_sync(self, message: str) -> str:
        import urllib.request
        import urllib.error

        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": message}],
            "temperature": get_temperature(),
            "top_p": get_top_p(),
            "max_tokens": get_max_tokens(),
        }

        payload = json.dumps(body).encode()
        req = urllib.request.Request(
            self.endpoint,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=get_timeout()) as response:
                result = json.loads(response.read().decode())
                return result["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            error_body = e.read().decode()
            raise RuntimeError(f"DeepSeek API error {e.code}: {error_body}")
        except Exception as e:
            raise RuntimeError(f"DeepSeek request failed: {e}")

    def _parse_response(self, result: dict) -> Any:
        message = result["choices"][0]["message"]
        text = message.get("content") or ""
        calls = []
        for tc in message.get("tool_calls", []) or []:
            fn = tc.get("function", {})
            raw = fn.get("arguments", "{}")
            try:
                args = json.loads(raw) if isinstance(raw, str) else (raw or {})
            except (ValueError, TypeError):
                args = {}
            calls.append((fn.get("name", ""), args))
        return build_genai_response(text, calls)

    def generate_content(self, contents: list = None, config=None):
        system_instruction = None
        if (
            config
            and hasattr(config, "system_instruction")
            and config.system_instruction
        ):
            system_instruction = config.system_instruction
        temperature = get_temperature(config)
        tools = None
        if config and hasattr(config, "tools") and config.tools:
            tools = config.tools

        messages = convert_content_to_openai_messages(contents, system_instruction)

        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "top_p": get_top_p(config),
            "max_tokens": get_max_tokens(config),
        }
        if tools:
            body["tools"] = convert_tools_to_openai(tools)
            body["tool_choice"] = "auto"

        try:
            resp = httpx.post(
                self.endpoint,
                json=body,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.api_key}",
                },
                timeout=get_timeout(config),
            )
            resp.raise_for_status()
            result = resp.json()
            return self._parse_response(result)
        except httpx.HTTPStatusError as e:
            raise RuntimeError(
                f"DeepSeek API error {e.response.status_code}: {e.response.text}"
            )
        except Exception as e:
            raise RuntimeError(f"DeepSeek request failed: {e}")

    def list_models(self) -> list[str]:
        return [
            "deepseek-chat",
            "deepseek-coder",
            "deepseek-reasoner",
        ]

    def supports_tools(self) -> bool:
        return True
