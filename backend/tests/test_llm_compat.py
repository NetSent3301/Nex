import pytest
from google.genai import types


def _user(text):
    return types.Content(role="user", parts=[types.Part.from_text(text=text)])


def _model_call(name, args):
    return types.Content(role="model", parts=[types.Part.from_function_call(name=name, args=args)])


def _tool_response(name, response):
    return types.Content(role="user", parts=[types.Part.from_function_response(
        name=name, response=response
    )])


def test_trim_messages_starts_at_user_turn_and_keeps_pairs():
    from storage.memory import trim_messages

    history = [_user("inicio")]
    for i in range(12):
        history += [
            _user(f"pregunta {i}"),
            _model_call("read_file", {"path": str(i)}),
            _tool_response("read_file", {"success": True, "i": i}),
        ]
    trimmed = trim_messages(history)
    assert trimmed[0].role == "user"
    assert any(p.text and "pregunta" in p.text for p in trimmed[0].parts)
    flat = [p for m in trimmed for p in (m.parts or [])]
    calls = [p.function_call.name for p in flat if p.function_call]
    responses = [p.function_response.name for p in flat if p.function_response]
    assert calls == responses
    assert "inicio" not in " ".join(str(p.text or "") for p in flat)


def test_parse_responses_build_real_genai_content(tmp_path, monkeypatch):
    import storage.memory as memory
    from llm.anthropic_provider import AnthropicProvider
    from llm.deepseek_provider import DeepSeekProvider
    from llm.freellm_provider import FreeLLMProvider
    from llm.ollama_provider import OllamaProvider
    from llm.openai_provider import OpenAIProvider

    monkeypatch.setattr(memory, "HISTORY_FILE", str(tmp_path / "history.json"))
    sample = {
        "choices": [{"message": {
            "content": "voy a leer",
            "tool_calls": [{"function": {"name": "read_file", "arguments": '{"path": "a.txt"}'}}],
        }}],
        "content": [
            {"type": "text", "text": "voy a leer"},
            {"type": "tool_use", "name": "read_file", "input": {"path": "a.txt"}},
        ],
        "message": {
            "content": "voy a leer",
            "tool_calls": [{"function": {"name": "read_file", "arguments": {"path": "a.txt"}}}],
        },
        "tool_calls": [{"function": {"name": "read_file", "arguments": {"path": "a.txt"}}}],
    }
    for factory in (
        lambda: OpenAIProvider(api_key="x")._parse_response(sample),
        lambda: DeepSeekProvider(api_key="x")._parse_response(sample),
        lambda: FreeLLMProvider(api_key="x", base_url="http://localhost:1/v1")._parse_response(sample),
        lambda: AnthropicProvider(api_key="x")._parse_response(sample),
        lambda: OllamaProvider(model="m", base_url="http://localhost:1")._parse_response(sample),
    ):
        response = factory()
        content = response.candidates[0].content
        assert isinstance(content, types.Content), type(content)
        assert all(isinstance(p, types.Part) for p in content.parts)
        assert [fc.name for fc in response.function_calls] == ["read_file"]
        memory.save_chat_history([content], "default")
        loaded = memory.load_chat_history("default")
        assert isinstance(loaded[0], types.Content)
        assert loaded[0].parts[-1].function_call.name == "read_file"


def test_openai_tool_ids_unique_and_paired():
    from llm.utils import convert_content_to_openai_messages

    contents = [
        _user("lee dos veces"),
        _model_call("read_file", {"path": "a"}),
        types.Content(
            role="model",
            parts=[types.Part.from_function_call(name="read_file", args={"path": "b"})],
        ),
        _tool_response("read_file", {"n": 1}),
        _tool_response("read_file", {"n": 2}),
    ]
    result = convert_content_to_openai_messages(contents)
    ids = [
        tc["id"] for m in result if m["role"] == "assistant"
        for tc in m.get("tool_calls", [])
    ]
    assert len(ids) == 2 and len(set(ids)) == 2
    tools = [m for m in result if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tools] == ids
    assert all("tool_call_id" in m for m in tools)


def test_anthropic_tool_results_grouped_with_ids():
    from llm.utils import convert_content_to_anthropic_messages

    contents = [
        _user("lee dos veces"),
        _model_call("read_file", {"path": "a"}),
        _model_call("read_file", {"path": "b"}),
        _tool_response("read_file", {"n": 1}),
        _tool_response("read_file", {"n": 2}),
    ]
    _, result = convert_content_to_anthropic_messages(contents)
    use_ids = [
        b["id"] for m in result if m["role"] == "assistant"
        for b in (m["content"] if isinstance(m["content"], list) else [])
        if b["type"] == "tool_use"
    ]
    assert len(use_ids) == 2 and len(set(use_ids)) == 2
    tool_messages = [
        m for m in result
        if isinstance(m["content"], list)
        and any(b["type"] == "tool_result" for b in m["content"])
    ]
    assert len(tool_messages) == 1
    assert [b["tool_use_id"] for b in tool_messages[0]["content"]] == use_ids


def test_images_converted_for_both_apis():
    from llm.utils import (
        convert_content_to_anthropic_messages,
        convert_content_to_openai_messages,
    )

    content = types.Content(role="user", parts=[
        types.Part.from_text(text="qué ves"),
        types.Part.from_bytes(data=b"abc", mime_type="image/png"),
    ])
    openai = convert_content_to_openai_messages([content])[0]
    assert any(b.get("type") == "image_url" for b in openai["content"] if isinstance(b, dict))
    _, anthropic = convert_content_to_anthropic_messages([content])
    assert any(
        b.get("type") == "image" and b["source"]["media_type"] == "image/png"
        for b in anthropic[0]["content"]
    )


@pytest.mark.asyncio
async def test_generate_converts_tools(monkeypatch):
    from llm.deepseek_provider import DeepSeekProvider
    from llm.openai_provider import OpenAIProvider

    captured = {}

    async def fake_post(self, body):
        captured["body"] = body
        return {"choices": [{"message": {"content": "ok", "tool_calls": []}}]}

    monkeypatch.setattr(OpenAIProvider, "_post", fake_post)
    monkeypatch.setattr(DeepSeekProvider, "_post", fake_post)
    tools = [
        {"function_declarations": [{"name": "read_file", "description": "lee", "parameters": {}}]}
    ]
    for cls in (OpenAIProvider, DeepSeekProvider):
        provider = cls(api_key="x")
        await provider.generate("hola", tools=tools)
        assert captured["body"]["tools"][0]["type"] == "function"
        assert captured["body"]["tools"][0]["function"]["name"] == "read_file"
