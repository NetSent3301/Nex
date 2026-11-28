import json
import os
from typing import Any

import httpx

from llm.provider import LLMProvider
from llm.utils import (
    async_post_json,
    build_genai_response,
    convert_content_to_anthropic_messages,
    convert_tools_to_anthropic,
    get_max_tokens,
    get_temperature,
    get_timeout,
    get_top_p,
)


class AnthropicProvider(LLMProvider):
    BASE_URL = "https://api.anthropic.com/v1/messages"

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "claude-sonnet-4-20250514",
        base_url: str | None = None,
    ) -> None:
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY", "")
        if not self.api_key:
            raise ValueError(
                "No Anthropic API key found. Set ANTHROPIC_API_KEY in .env"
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
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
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
            "max_tokens": get_max_tokens(),
            "temperature": get_temperature(),
            "top_p": get_top_p(),
            "messages": messages,
        }

        if tools:
            anthropic_tools = convert_tools_to_anthropic(tools)
            if anthropic_tools:
                body["tools"] = anthropic_tools

        result = await self._post(body)
        return self._parse_response(result)

    def generate_sync(self, message: str) -> str:
        import urllib.request
        import urllib.error

        body = {
            "model": self.model,
            "max_tokens": get_max_tokens(),
            "temperature": get_temperature(),
            "top_p": get_top_p(),
            "messages": [{"role": "user", "content": message}],
        }

        payload = json.dumps(body).encode()
        req = urllib.request.Request(
            self.endpoint,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=get_timeout()) as response:
                result = json.loads(response.read().decode())
                content = result.get("content", [])
                text_parts = [c["text"] for c in content if c["type"] == "text"]
                return " ".join(text_parts) if text_parts else ""
        except urllib.error.HTTPError as e:
            error_body = e.read().decode()
            raise RuntimeError(f"Anthropic API error {e.code}: {error_body}")
        except Exception as e:
            raise RuntimeError(f"Anthropic request failed: {e}")

    def _parse_response(self, result: dict) -> Any:
        content_blocks = result.get("content", [])
        text_parts = [c["text"] for c in content_blocks if c.get("type") == "text"]
        text = " ".join(text_parts)
        calls = [
            (c.get("name", ""), c.get("input", {}))
            for c in content_blocks
            if c.get("type") == "tool_use"
        ]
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

        system, messages = convert_content_to_anthropic_messages(
            contents, system_instruction
        )

        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": get_max_tokens(config),
            "temperature": temperature,
            "top_p": get_top_p(config),
            "messages": messages,
        }
        if system:
            body["system"] = system
        if tools:
            anthropic_tools = convert_tools_to_anthropic(tools)
            if anthropic_tools:
                body["tools"] = anthropic_tools

        try:
            resp = httpx.post(
                self.endpoint,
                json=body,
                headers={
                    "Content-Type": "application/json",
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                },
                timeout=get_timeout(config),
            )
            resp.raise_for_status()
            result = resp.json()
            return self._parse_response(result)
        except httpx.HTTPStatusError as e:
            raise RuntimeError(
                f"Anthropic API error {e.response.status_code}: {e.response.text}"
            )
        except Exception as e:
            raise RuntimeError(f"Anthropic request failed: {e}")

    def list_models(self) -> list[str]:
        return [
            "claude-sonnet-4-20250514",
            "claude-3-5-sonnet-20241022",
            "claude-3-5-haiku-20241022",
            "claude-3-opus-20240229",
            "claude-3-sonnet-20240229",
            "claude-3-haiku-20240307",
        ]

    def supports_tools(self) -> bool:
        return True
