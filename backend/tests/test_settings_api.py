import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def isolated_settings(tmp_path, monkeypatch):
    import storage.settings as s

    monkeypatch.setattr(s, "SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(s, "ENV_FILE", str(tmp_path / ".env"))
    return s


def test_explain_mode_and_allowlist_roundtrip(isolated_settings):
    s = isolated_settings
    assert s.get_settings()["explain_mode"] is True
    assert s.get_settings()["scan_allowlist"] == "127.0.0.1"

    s.update_settings({"explain_mode": False, "scan_allowlist": "10.0.0.0/8"})
    assert s.get_settings()["explain_mode"] is False
    assert s.get_settings()["scan_allowlist"] == "10.0.0.0/8"


def test_custom_api_urls_merge(isolated_settings):
    s = isolated_settings
    s.update_settings({"custom_api_urls": {"openai": "http://one"}})
    s.update_settings({"custom_api_urls": {"ollama": "http://two"}})
    assert s.get_settings()["custom_api_urls"] == {
        "openai": "http://one",
        "ollama": "http://two",
    }


def test_settings_endpoint_returns_visual_and_security_fields(isolated_settings, monkeypatch):
    import api.routes.settings as routes

    monkeypatch.setattr(routes, "_get_provider_info", lambda: [])
    s = isolated_settings
    s.update_settings({
        "sidebar_width": 330,
        "accent_color": "#ff0000",
        "font_family": "monospace",
        "sidebar_visible": False,
        "auto_title": False,
        "confirm_delete": False,
        "explain_mode": False,
        "scan_allowlist": "192.168.1.0/24",
    })

    from api.routes.application import create_app

    client = TestClient(create_app())
    data = client.get("/api/v1/settings").json()
    assert data["sidebar_width"] == 330
    assert data["accent_color"] == "#ff0000"
    assert data["font_family"] == "monospace"
    assert data["sidebar_visible"] is False
    assert data["auto_title"] is False
    assert data["confirm_delete"] is False
    assert data["explain_mode"] is False
    assert data["scan_allowlist"] == "192.168.1.0/24"


def test_settings_post_persists_explain_mode(isolated_settings, monkeypatch):
    import api.routes.settings as routes

    monkeypatch.setattr(routes, "_get_provider_info", lambda: [])
    from api.routes.application import create_app

    client = TestClient(create_app())
    res = client.post("/api/v1/settings", json={"explain_mode": False})
    assert res.status_code == 200
    assert isolated_settings.get_settings()["explain_mode"] is False


def test_settings_post_validates_ranges(isolated_settings):
    from api.routes.application import create_app

    client = TestClient(create_app())
    res = client.post("/api/v1/settings", json={"temperature": 4})
    assert res.status_code == 400
    assert isolated_settings.get_settings()["temperature"] == 0.7


def test_custom_api_urls_null_deletes_entry(isolated_settings):
    isolated_settings.update_settings({"custom_api_urls": {"openai": "http://one"}})
    isolated_settings.update_settings({"custom_api_urls": {"openai": None}})
    assert isolated_settings.get_settings()["custom_api_urls"] == {}


def test_save_env_var_preserves_comments(isolated_settings):
    env_file = isolated_settings._env_path()
    with open(env_file, "w", encoding="utf-8") as handle:
        handle.write("# comentario importante\nOTRA=1\n")

    isolated_settings.save_env_var("openai", "sk-test")

    with open(env_file, "r", encoding="utf-8") as handle:
        content = handle.read()
    assert "# comentario importante" in content
    assert "OTRA=1" in content
    assert "OPENAI_API_KEY=sk-test" in content


def test_workspace_endpoint_rejects_files_and_accepts_dirs(isolated_settings, tmp_path):
    from api.routes.application import create_app

    client = TestClient(create_app())
    file_path = tmp_path / "archivo.txt"
    file_path.write_text("x", encoding="utf-8")
    assert client.post("/api/v1/workspace", json={"path": str(file_path)}).status_code == 400

    res = client.post("/api/v1/workspace", json={"path": str(tmp_path)})
    assert res.status_code == 200
    assert res.json()["path"] == str(tmp_path.resolve())
    assert client.get("/api/v1/workspace").json()["path"] == str(tmp_path.resolve())


def test_providers_endpoint_uses_cached_status(monkeypatch):
    import api.routes.providers as routes
    from api.routes.application import create_app

    routes.invalidate_provider_cache()
    calls = []

    def fake_status():
        calls.append(1)
        return [{
            "name": "openai",
            "label": "OpenAI",
            "kind": "cloud",
            "configured": True,
            "key_masked": "configurada ✓ …xy",
            "base_url": "https://api.openai.com/v1",
            "reachable": None,
            "models": ["gpt-4o"],
            "default_model": "gpt-4o",
            "active": True,
        }]

    monkeypatch.setattr(routes, "all_providers_status", fake_status)
    client = TestClient(create_app())
    first = client.get("/api/v1/providers").json()
    second = client.get("/api/v1/providers").json()
    assert first == second
    assert len(calls) == 1
    assert first[0]["key_masked"].endswith("xy")


def test_provider_connect_and_test_endpoints(monkeypatch):
    import api.routes.providers as routes
    from api.routes.application import create_app

    connect_calls = []
    monkeypatch.setattr(
        routes,
        "connect_provider",
        lambda name, **kwargs: connect_calls.append((name, kwargs)) or {
            "provider": name,
            "ok": True,
            "steps": ["conectado"],
        },
    )
    monkeypatch.setattr(
        routes,
        "test_provider_connection",
        lambda name: {"ok": True, "message": "ok", "models": ["m"], "latency_ms": 1},
    )

    client = TestClient(create_app())
    connected = client.post(
        "/api/v1/providers/openai/connect",
        json={"api_key": "sk-x", "base_url": "http://local/v1"},
    )
    tested = client.post("/api/v1/providers/openai/test")
    missing = client.post("/api/v1/providers/nope/test")

    assert connected.status_code == 200
    assert connected.json()["ok"] is True
    assert connect_calls[0][1]["api_key"] == "sk-x"
    assert tested.json()["models"] == ["m"]
    assert missing.status_code == 404


def test_build_provider_uses_custom_url(isolated_settings, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    isolated_settings.update_settings({"custom_api_urls": {"openai": "http://local/v1"}})

    from llm.factory import build_provider
    from llm.openai_provider import OpenAIProvider

    provider = build_provider("openai")
    assert isinstance(provider, OpenAIProvider)
    assert provider.endpoint == "http://local/v1"


def test_system_prompt_setting_is_injected(isolated_settings):
    from config.loader import build_system_prompt

    isolated_settings.update_settings({"system_prompt": "REGLAS_PROPIAS_DE_NEX"})
    assert "REGLAS_PROPIAS_DE_NEX" in build_system_prompt()


def test_chat_config_and_context_size_are_applied(isolated_settings):
    from google.genai import types

    from api.routes import chat
    from storage.memory import trim_messages

    isolated_settings.update_settings({
        "temperature": 0.33,
        "top_p": 0.66,
        "max_tokens": 1234,
        "context_size": 1,
    })
    config = chat._build_config("sistema", [])
    assert config.temperature == 0.33
    assert config.top_p == 0.66
    assert config.max_output_tokens == 1234

    history = [
        types.Content(role="user", parts=[types.Part.from_text(text="a" * 1000)])
        for _ in range(4)
    ]
    max_tokens = isolated_settings.get_settings()["context_size"] * 1000
    trimmed = trim_messages(history, 20, max_tokens=max_tokens)
    assert len(trimmed) < len(history)


def test_images_are_not_persisted_in_history(tmp_path, monkeypatch):
    from google.genai import types

    import storage.memory as memory

    monkeypatch.setattr(memory, "HISTORY_FILE", str(tmp_path / "history.json"))
    content = types.Content(role="user", parts=[types.Part.from_bytes(
        data=b"abc", mime_type="image/png"
    )])

    memory.save_chat_history([content], "default")
    loaded = memory.load_chat_history("default")
    texts = " ".join(str(part.text or "") for message in loaded for part in message.parts)
    assert "abc" not in texts
    assert "no persistida" in texts
