"""Regresiones de FASE 1: rutas, seguridad y proveedores."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from google.genai import types


@pytest.fixture
def isolated_api(tmp_path, monkeypatch):
    import api.routes.system as system
    import storage.memory as memory
    import storage.settings as settings

    monkeypatch.setattr(settings, "SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(settings, "ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.setattr(memory, "HISTORY_FILE", str(tmp_path / ".nex_history.json"))
    monkeypatch.setattr(system, "STORAGE_DIR", str(tmp_path))

    from api.routes.application import create_app

    return TestClient(create_app()), tmp_path


def test_clear_history_only_removes_history(isolated_api):
    client, tmp_path = isolated_api
    (tmp_path / ".nex_history.json").write_text("[]")
    (tmp_path / ".nex_history_abc.json").write_text("[]")
    (tmp_path / ".nex_settings.json").write_text("{}")

    res = client.post("/api/v1/clear-history")

    assert res.status_code == 200
    assert res.json()["deleted"] == 2
    assert not (tmp_path / ".nex_history.json").exists()
    assert not (tmp_path / ".nex_history_abc.json").exists()
    assert (tmp_path / ".nex_settings.json").exists()


def test_delete_single_session_history(isolated_api):
    client, tmp_path = isolated_api
    (tmp_path / ".nex_history_abc.json").write_text("[]")

    res = client.delete("/api/v1/history/abc")

    assert res.status_code == 200
    assert res.json() == {"success": True, "deleted": 1, "session_id": "abc"}
    assert not (tmp_path / ".nex_history_abc.json").exists()


def test_cors_allows_electron_null_origin_and_delete(isolated_api):
    client, _ = isolated_api
    res = client.options(
        "/api/v1/settings",
        headers={
            "Origin": "null",
            "Access-Control-Request-Method": "DELETE",
            "Access-Control-Request-Headers": "x-nex-token",
        },
    )
    assert res.status_code == 200
    assert res.headers["access-control-allow-origin"] == "null"
    assert "DELETE" in res.headers["access-control-allow-methods"]
    assert "x-nex-token" in res.headers["access-control-allow-headers"].lower()


def test_token_is_required_when_configured(isolated_api, monkeypatch):
    import api.routes.settings as routes

    client, _ = isolated_api
    monkeypatch.setattr(routes, "_get_provider_info", lambda: [])
    monkeypatch.setenv("NEX_REQUIRE_TOKEN", "1")

    token = client.get("/api/v1/auth/token").json()["token"]
    assert client.get("/api/v1/settings").status_code == 401
    ok = client.get("/api/v1/settings", headers={"X-Nex-Token": token})
    assert ok.status_code == 200


def test_invalid_provider_is_400():
    from fastapi import HTTPException

    from api.routes.chat import _get_provider

    with pytest.raises(HTTPException) as exc:
        _get_provider("no-existe", "modelo")
    assert exc.value.status_code == 400


def test_chat_request_validation(isolated_api):
    client, _ = isolated_api
    long_message = client.post(
        "/api/chat",
        json={"message": "x" * 50001, "session_id": "s"},
    )
    assert long_message.status_code == 400
    big_image = client.post(
        "/api/chat",
        json={"message": "hola", "session_id": "s", "image_data": "x" * (20 * 1024 * 1024)},
    )
    assert big_image.status_code == 400


def _fake_responses():
    call_part = types.Part(
        function_call=types.FunctionCall(name="dns_lookup", args={"domain": "example.com"})
    )
    first = SimpleNamespace(
        text="Voy a consultar el DNS.",
        function_calls=[call_part.function_call],
        candidates=[SimpleNamespace(content=types.Content(role="model", parts=[call_part]))],
    )
    final_part = types.Part.from_text(text="Listo.")
    second = SimpleNamespace(
        text="Listo.",
        function_calls=[],
        candidates=[SimpleNamespace(content=types.Content(role="model", parts=[final_part]))],
    )
    return first, second


@pytest.fixture
def fake_chat_provider(isolated_api, tmp_path, monkeypatch):
    import api.routes.chat as chat

    client, _ = isolated_api
    first, second = _fake_responses()

    class FakeProvider:
        def __init__(self):
            self.calls = 0

        def generate_content(self, contents=None, config=None):
            self.calls += 1
            return first if self.calls == 1 else second

    class FakeTool:
        description = "Consulta DNS"

        def execute(self, **kwargs):
            return {"success": True, "ip": "93.184.216.34"}

    class FakeRegistry:
        def get_all_tools_metadata(self):
            return []

        def get(self, name):
            return FakeTool()

    provider = FakeProvider()
    monkeypatch.setattr(chat, "_require_workspace", lambda: str(tmp_path))
    monkeypatch.setattr(chat, "_load_system_instruction", lambda root, lang: "sys")
    monkeypatch.setattr(chat, "_get_provider", lambda *a, **k: provider)
    monkeypatch.setattr(chat, "create_default_registry", FakeRegistry)
    monkeypatch.setattr(chat, "save_chat_history", lambda *a, **k: None)
    return client


def test_non_streaming_chat_keeps_explanation(fake_chat_provider):
    res = fake_chat_provider.post(
        "/api/chat", json={"message": "¿DNS?", "session_id": "s"}
    )
    assert res.status_code == 200
    assert res.json()["response"] == "Voy a consultar el DNS.\n\nListo."


def test_streaming_chat_emits_explanation_before_tool(fake_chat_provider):
    res = fake_chat_provider.post(
        "/api/chat/stream", json={"message": "¿DNS?", "session_id": "s"}
    )
    assert res.status_code == 200
    body = res.text
    assert "Voy a consultar el DNS." in body
    assert body.index("Voy a consultar el DNS.") < body.index("event: tool_start")
    assert "event: done" in body


def test_provider_info_dedupes_ollama(monkeypatch):
    import api.routes.settings as routes

    class FakeManager:
        def get_provider_info(self):
            return [{"name": "ollama", "models": [], "configured": False}]

    monkeypatch.setattr(routes, "create_default_manager", FakeManager)
    monkeypatch.setattr("llm.ollama_provider.detect_ollama_models", lambda: ["qwen2.5:7b"])
    monkeypatch.setattr("llm.ollama_provider.is_ollama_running", lambda: True)
    monkeypatch.setattr(routes, "_provider_info_cache", None)

    infos = routes._get_provider_info()
    assert [p["name"] for p in infos].count("ollama") == 1
    assert infos[0]["models"] == ["qwen2.5:7b"]


def test_ollama_base_url_priority(isolated_api, monkeypatch):
    from llm.ollama_provider import get_ollama_base_url
    from storage.settings import update_settings

    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    update_settings({"custom_api_urls": {"ollama": "http://settings.local:1234"}})
    assert get_ollama_base_url() == "http://settings.local:1234"

    monkeypatch.setenv("OLLAMA_BASE_URL", "http://env.local:5678/")
    assert get_ollama_base_url() == "http://env.local:5678"


def test_ollama_models_use_http_tags(isolated_api, monkeypatch):
    import llm.ollama_provider as ollama

    class FakeResponse:
        def read(self):
            return json.dumps({"models": [{"name": "qwen2.5:7b"}, {"name": "llama3:8b"}]}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    seen = []

    def fake_urlopen(url, timeout=None):
        seen.append(url)
        return FakeResponse()

    monkeypatch.setattr(ollama.urllib.request, "urlopen", fake_urlopen)
    assert ollama.detect_ollama_models() == ["llama3:8b", "qwen2.5:7b"]
    assert seen[0].endswith("/api/tags")
    assert ollama.is_ollama_running() is True


def test_connect_ollama_keeps_empty_model_when_none(isolated_api, monkeypatch):
    import llm.connect as connect

    _, tmp_path = isolated_api
    monkeypatch.setattr(connect, "_resolve_base_url", lambda name: "http://ollama.local")
    monkeypatch.setattr(connect, "_reachable", lambda url, timeout=3: True)
    monkeypatch.setattr(connect, "_ollama_models", lambda base: [])
    monkeypatch.setattr(connect, "provider_status", lambda name: {"configured": True})

    import storage.settings as settings

    captured = {}
    monkeypatch.setattr(settings, "update_settings", lambda data: captured.update(data))

    connect.connect_provider("ollama", set_active=True)
    assert captured["model"] == ""
