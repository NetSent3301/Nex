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
