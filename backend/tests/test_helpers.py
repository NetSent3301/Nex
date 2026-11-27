def test_get_system_info_without_tty(monkeypatch):
    import utils.helpers as helpers

    def boom():
        raise OSError("no tty")

    monkeypatch.setattr(helpers.getpass, "getuser", boom)
    monkeypatch.setenv("USER", "ci-user")
    info = helpers.get_system_info()
    assert "ci-user" in info
    assert "Sistema:" in info


def test_gemini_system_prompt_is_built_on_demand(monkeypatch):
    import llm.gemini as gemini

    calls = []

    def fake_build():
        calls.append(1)
        return f"prompt-{len(calls)}"

    monkeypatch.setattr(gemini, "build_system_prompt", fake_build)
    assert gemini.get_system_prompt() == "prompt-1"
    assert gemini.get_system_prompt() == "prompt-2"
    assert len(calls) == 2
