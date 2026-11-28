import os
import random
import time
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

from config.loader import build_system_prompt
from llm.key_manager import APIKeyManager
from llm.provider import LLMProvider
from llm.utils import get_max_tokens, get_temperature, get_timeout, get_top_p

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))


def get_system_prompt() -> str:
    """Construye el prompt bajo demanda para que la fecha nunca quede congelada."""
    return build_system_prompt()


class GeminiProvider(LLMProvider):
    def __init__(
        self,
        api_key: str | None = None,
        model: str = "gemini-2.5-flash",
        key_manager: APIKeyManager | None = None,
        base_url: str | None = None,
    ) -> None:
        self._key_manager = key_manager
        if not self._key_manager:
            if api_key:
                self._key_manager = APIKeyManager(keys=[api_key])
            else:
                self._key_manager = APIKeyManager()
        self._client: genai.Client | None = None
        self._client_key: str | None = None
        self.model = model
        self.base_url = base_url or ""

    def _config_kwargs(self, system_instruction: str | None = None) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "temperature": get_temperature(),
            "top_p": get_top_p(),
            "max_output_tokens": get_max_tokens(),
        }
        if system_instruction is not None:
            kwargs["system_instruction"] = system_instruction
        kwargs["http_options"] = types.HttpOptions(
            base_url=self.base_url or None, timeout=get_timeout()
        )
        return kwargs

    @property
    def client(self) -> genai.Client:
        key = self._key_manager.current_key
        if self._client is None or self._client_key != key:
            self._client = genai.Client(api_key=key)
            self._client_key = key
        return self._client

    def _rebuild_client(self) -> genai.Client:
        key = self._key_manager.current_key
        self._client = genai.Client(api_key=key)
        self._client_key = key
        return self._client

    def _call_with_retry(self, func, max_retries: int = 5, cooldown: int = 120):
        last_error = None
        for attempt in range(max_retries):
            self._key_manager.select_available()
            try:
                return func()
            except Exception as e:
                last_error = e
                if not self._key_manager.is_exhausted_error(e):
                    raise
                if attempt >= max_retries - 1:
                    break

                suggested = self._key_manager.get_retry_delay(e)
                key_cooldown = suggested + 0.5 if suggested is not None else cooldown
                available = self._key_manager.blacklist_current(key_cooldown)
                self._rebuild_client()

                if available is None:
                    wait = self._key_manager.time_until_available(
                        cap=key_cooldown
                    ) + random.uniform(0, 0.5)
                else:
                    wait = random.uniform(0.3, 0.8)
                time.sleep(wait)
        raise last_error  # type: ignore

    def generate_content(
        self,
        model: str | None = None,
        contents=None,
        config=None,
        max_retries: int = 3,
    ):
        def call():
            return self.client.models.generate_content(
                model=model or self.model,
                contents=contents,
                config=config,
            )
        return self._call_with_retry(call, max_retries=max_retries)

    def generate_content_stream(
        self,
        model: str | None = None,
        contents=None,
        config=None,
        max_retries: int = 3,
    ):
        """Stream a generation response chunk by chunk."""
        def call():
            return self.client.models.generate_content_stream(
                model=model or self.model,
                contents=contents,
                config=config,
            )
        return self._call_with_retry(call, max_retries=max_retries)

    async def generate(self, messages: list[dict] | str, tools: list[dict] | None = None):
        config_args = self._config_kwargs(get_system_prompt())
        if tools:
            config_args["tools"] = tools

        config = types.GenerateContentConfig(**config_args)

        def call():
            return self.client.models.generate_content(
                model=self.model,
                contents=messages,
                config=config,
            )

        return self._call_with_retry(call)

    def generate_sync(self, message: str) -> str:
        config = types.GenerateContentConfig(**self._config_kwargs(get_system_prompt()))

        def call():
            return self.client.models.generate_content(
                model=self.model,
                contents=message,
                config=config,
            )

        response = self._call_with_retry(call)
        return response.text

    def generate_with_image(self, prompt: str, image_base64: str, mime_type: str = "image/png") -> str:
        import base64
        img_bytes = base64.b64decode(image_base64)
        config = types.GenerateContentConfig(**self._config_kwargs(get_system_prompt()))

        def call():
            return self.client.models.generate_content(
                model=self.model,
                contents=[
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_text(text=prompt),
                            types.Part.from_bytes(data=img_bytes, mime_type=mime_type),
                        ],
                    )
                ],
                config=config,
            )

        response = self._call_with_retry(call)
        return response.text

    def list_models(self) -> list[str]:
        return [
            "gemini-2.5-flash",
            "gemini-2.5-flash-8b",
            "gemini-2.5-pro",
            "gemini-2.0-flash",
            "gemini-2.0-flash-lite",
            "gemini-1.5-flash",
            "gemini-1.5-pro",
            "gemma-3-27b-it",
        ]

    def supports_images(self) -> bool:
        return True

    def supports_tools(self) -> bool:
        return True
