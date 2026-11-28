import os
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


@pytest.fixture
def fake_chat_provider(isolated_api, tmp_path, monkeypatch):
    import api.routes.chat as chat

    client, _ = isolated_api

    call = types.Part(
        function_call=types.FunctionCall(name="dns_lookup", args={"domain": "example.com"})
    )
    explanation = "consultar el DNS.\n\n"
    first_stream = [
        SimpleNamespace(
            text="Voy a ",
            candidates=[
                SimpleNamespace(
                    content=types.Content(
                        role="model", parts=[types.Part.from_text(text="Voy a ")]
                    )
                )
            ],
        ),
        SimpleNamespace(
            text=explanation,
            candidates=[
                SimpleNamespace(
                    content=types.Content(
                        role="model",
                        parts=[call, types.Part.from_text(text=explanation)],
                    )
                )
            ],
        ),
    ]
    final_stream = [
        SimpleNamespace(
            text="Listo.",
            candidates=[
                SimpleNamespace(
                    content=types.Content(role="model", parts=[types.Part.from_text(text="Listo.")])
                )
            ],
        )
    ]

    class FakeStreamProvider:
        def __init__(self):
            self.calls = 0

        def generate_content_stream(self, contents=None, config=None):
            response = first_stream if self.calls == 0 else final_stream
            self.calls += 1
            return iter(response)

    class FakeTool:
        description = "Consulta DNS"

        def execute(self, **kwargs):
            return {"success": True, "ip": "93.184.216.34"}

    class FakeRegistry:
        def get_all_tools_metadata(self):
            return []

        def get(self, name):
            return FakeTool()

    provider = FakeStreamProvider()
    monkeypatch.setattr(chat, "_require_workspace", lambda: str(tmp_path))
    monkeypatch.setattr(chat, "_load_system_instruction", lambda root, lang: "sys")
    monkeypatch.setattr(chat, "_get_provider", lambda *a, **k: provider)
    monkeypatch.setattr(chat, "create_default_registry", FakeRegistry)
    monkeypatch.setattr(chat, "save_chat_history", lambda *a, **k: None)
    return client


def test_cors_rejects_file_origin(isolated_api):
    client, _ = isolated_api
    res = client.options(
        "/api/v1/settings",
        headers={
            "Origin": "file://",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert res.status_code == 400
    assert res.headers.get("access-control-allow-origin") != "file://"


def test_stream_emits_ids_real_chunks_and_tools(fake_chat_provider):
    res = fake_chat_provider.post(
        "/api/chat/stream", json={"message": "¿DNS?", "session_id": "s"}
    )
    assert res.status_code == 200
    body = res.text

    assert "id: 1\nevent: text" in body
    assert 'data: "Voy a "' in body
    assert 'data: "consultar el DNS.\\n\\n"' in body
    assert body.index("Voy a ") < body.index("event: tool_start")
    assert "event: tool_start" in body
    assert "event: tool_end" in body
    assert 'data: "Listo."' in body
    assert "event: done" in body


def test_cancel_stream_sets_registered_event(isolated_api):
    import api.routes.chat as chat

    client, _ = isolated_api
    event = chat._register_cancel("cancelable")
    try:
        res = client.delete("/api/v1/chat/stream/cancelable")
        assert res.status_code == 200
        assert res.json() == {"success": True, "session_id": "cancelable"}
        assert event.is_set()
    finally:
        chat._unregister_cancel("cancelable", event)


def test_stream_emits_error_event(isolated_api, monkeypatch):
    import api.routes.chat as chat

    client, _ = isolated_api

    class BrokenProvider:
        def generate_content(self, contents=None, config=None):
            raise RuntimeError("falló el proveedor")

    monkeypatch.setattr(chat, "_require_workspace", lambda: "/tmp")
    monkeypatch.setattr(chat, "_load_system_instruction", lambda root, lang: "sys")
    monkeypatch.setattr(chat, "_get_provider", lambda *a, **k: BrokenProvider())
    monkeypatch.setattr(chat, "create_default_registry", lambda: SimpleNamespace(
        get_all_tools_metadata=lambda: []
    ))

    body = client.post(
        "/api/chat/stream", json={"message": "hola", "session_id": "s"}
    ).text
    assert "event: error" in body
    assert "falló el proveedor" in body
    assert "event: done" in body


def test_metrics_context_buffer_uses_history(isolated_api, monkeypatch):
    import api.routes.system as system

    client, _ = isolated_api
    monkeypatch.setattr(system, "load_chat_history", lambda session_id: ["a" * 4000])
    monkeypatch.setattr(system, "get_settings", lambda: {"context_size": 8})

    data = client.get("/api/v1/metrics", params={"session_id": "s"}).json()
    assert data["context_buffer"] == 12.5


def test_validate_path_safety_blocks_symlinks_and_allows_workspace(tmp_path):
    from tools.errors import PathTraversalError, validate_path_safety

    workspace = tmp_path / "workspace"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    secret = outside / "secret.txt"
    secret.write_text("secreto")
    (workspace / "link.txt").symlink_to(secret)

    with pytest.raises(PathTraversalError):
        validate_path_safety("link.txt", str(workspace))

    inside = workspace / "inside.txt"
    inside.write_text("ok")
    assert validate_path_safety("inside.txt", str(workspace)) == str(inside.resolve())
    assert validate_path_safety(str(inside), str(workspace)) == str(inside.resolve())


def test_file_metadata_respects_workspace(tmp_path):
    from tools.recon import FileMetadataTool

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"secreto")

    result = FileMetadataTool().execute(
        path="../outside.bin", workspace_root=str(workspace)
    )
    assert result["success"] is False
    assert "Path traversal blocked" in result["error"]


def test_command_validation_checks_all_tokens():
    from tools.security import is_command_allowed

    assert is_command_allowed("git status")[0] is True
    assert is_command_allowed("python script.py")[0] is True
    assert is_command_allowed("python -m http.server 8000")[0] is False
    assert is_command_allowed("git status && sudo rm -rf /")[0] is False


def test_git_tool_uses_argv_without_shell(monkeypatch):
    import tools.git as git_tool

    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        return SimpleNamespace(stdout="ok\n", stderr="", returncode=0)

    monkeypatch.setattr(git_tool.subprocess, "run", fake_run)
    result = git_tool.GitTool().execute(args="status --short", timeout=5)

    assert result["success"] is True
    assert calls[0][0] == ["git", "status", "--short"]
    assert "shell" not in calls[0][1]


def test_web_fetch_blocks_private_addresses(monkeypatch):
    from tools.errors import ToolError
    from tools.web import WebFetchTool

    monkeypatch.setattr(
        "tools.web.socket.getaddrinfo",
        lambda *a, **k: [(2, 1, 6, "", ("127.0.0.1", 443))],
    )
    with pytest.raises(ToolError):
        WebFetchTool().execute(url="https://example.com")


def test_web_fetch_allows_public_addresses(monkeypatch):
    from tools.web import WebFetchTool

    class FakeResponse:
        status = 200
        headers = {"Content-Type": "text/plain"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b"publico"

    class FakeOpener:
        def open(self, req, timeout=None):
            return FakeResponse()

    monkeypatch.setattr(
        "tools.web.socket.getaddrinfo",
        lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))],
    )
    monkeypatch.setattr("tools.web.urllib.request.build_opener", lambda *a: FakeOpener())

    result = WebFetchTool().execute(url="https://example.com")
    assert result["success"] is True
    assert result["content"] == "publico"


def test_web_search_uses_serpapi_key(monkeypatch):
    from tools.web import WebSearchTool

    seen = []

    def fake_search(self, query, max_results, api_key):
        seen.append(api_key)
        return {"success": True, "results": [], "query": query}

    monkeypatch.setenv("SERPAPI_KEY", "clave-serp")
    monkeypatch.setenv("SEARCHAPI_KEY", "clave-search")
    monkeypatch.setenv("GOOGLE_API_KEY", "clave-google")
    monkeypatch.setattr(WebSearchTool, "_search_with_api", fake_search)

    result = WebSearchTool().execute(query="nex")
    assert result["success"] is True
    assert seen == ["clave-serp"]


def test_git_ignore_includes_traces():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(os.path.join(root, ".gitignore"), encoding="utf-8") as f:
        content = f.read()
    assert "backend/storage/.nex_traces.jsonl" in content
    assert "backend/storage/.nex_alerts.json" in content
