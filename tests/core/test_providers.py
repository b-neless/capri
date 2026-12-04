import json

import pytest

from capri.core.models.anthropic import AnthropicProvider
from capri.core.models.base import ChatMessage, ProviderError, ToolCall
from capri.core.models.http import error_for_status
from capri.core.models.ollama import OllamaProvider
from capri.core.models.openai_compat import OpenAICompatibleProvider

TOOLS = [{"name": "counter_adjust", "description": "Adjust", "parameters": {"type": "object", "properties": {}}}]
CONVO = [
    ChatMessage("system", "policy"),
    ChatMessage("user", "add one death"),
    ChatMessage("assistant", "", tool_calls=[ToolCall("c1", "counter_adjust", {"counter": "deaths", "amount": 1})]),
    ChatMessage("tool", '{"ok": true}', tool_call_id="c1", name="counter_adjust"),
]


class FakeTransport:
    def __init__(self, json_response=None, lines=None):
        self.json_response = json_response or {}
        self.lines = lines or []
        self.requests = []

    def get_json(self, url, *, headers, timeout):
        self.requests.append(("GET", url, None, headers))
        return self.json_response

    def post_json(self, url, body, *, headers, timeout):
        self.requests.append(("POST", url, body, headers))
        return self.json_response

    def post_lines(self, url, body, *, headers, timeout, cancel=None):
        self.requests.append(("STREAM", url, body, headers))
        yield from self.lines


def test_ollama_request_and_tool_call_parsing():
    transport = FakeTransport({
        "message": {"role": "assistant", "content": "",
                    "tool_calls": [{"function": {"name": "counter_adjust", "arguments": {"counter": "deaths"}}}]},
        "done": True, "prompt_eval_count": 10, "eval_count": 5,
    })
    provider = OllamaProvider("http://localhost:11434/", transport=transport)
    response = provider.chat(CONVO, model="qwen3", tools=TOOLS)
    _, url, body, _ = transport.requests[0]
    assert url == "http://localhost:11434/api/chat"
    assert body["tools"][0] == {"type": "function", "function": TOOLS[0]}
    assert body["messages"][2]["tool_calls"][0]["function"]["arguments"] == {"counter": "deaths", "amount": 1}
    assert body["messages"][3] == {"role": "tool", "content": '{"ok": true}', "tool_name": "counter_adjust"}
    assert response.tool_calls[0].name == "counter_adjust"
    assert response.usage.input_tokens == 10 and response.stop_reason == "tool_use"


def test_ollama_streaming_collects_text():
    lines = [json.dumps({"message": {"content": "Hel"}, "done": False}),
             json.dumps({"message": {"content": "lo"}, "done": True, "eval_count": 2})]
    pieces = []
    response = OllamaProvider(transport=FakeTransport(lines=lines)).chat(
        [ChatMessage("user", "hi")], model="m", on_text=pieces.append)
    assert response.content == "Hello" and pieces == ["Hel", "lo"]


def test_openai_compatible_formats_and_streams_tool_calls():
    lines = [
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1","function":{"name":"counter_adjust",'
        '"arguments":"{\\"coun"}}]}}]}',
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"ter\\": \\"deaths\\"}"}}]},'
        '"finish_reason":"tool_calls"}]}',
        'data: {"choices":[],"usage":{"prompt_tokens":7,"completion_tokens":3}}',
        "data: [DONE]",
    ]
    transport = FakeTransport(lines=lines)
    provider = OpenAICompatibleProvider("http://localhost:1234/v1", transport=transport, api_key="k")
    response = provider.chat(CONVO, model="local", tools=TOOLS, on_text=lambda _t: None)
    _, url, body, headers = transport.requests[0]
    assert url == "http://localhost:1234/v1/chat/completions"
    assert headers["Authorization"] == "Bearer k"
    assert body["max_tokens"] == 1024 and body["stream"] is True
    assert body["messages"][2]["tool_calls"][0]["function"]["arguments"] == '{"counter": "deaths", "amount": 1}'
    assert body["messages"][3] == {"role": "tool", "tool_call_id": "c1", "content": '{"ok": true}'}
    assert response.tool_calls[0].arguments == {"counter": "deaths"}
    assert response.usage.output_tokens == 3


def test_official_openai_uses_max_completion_tokens():
    transport = FakeTransport({"choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}]})
    OpenAICompatibleProvider("https://api.openai.com/v1", transport=transport, api_key="k").chat(
        [ChatMessage("user", "hi")], model="m")
    body = transport.requests[0][2]
    assert "max_completion_tokens" in body and "max_tokens" not in body and "temperature" not in body


def test_anthropic_merges_tool_results_and_parses():
    transport = FakeTransport({
        "content": [{"type": "text", "text": "Done."},
                    {"type": "tool_use", "id": "tu_1", "name": "counter_get", "input": {"counter": "deaths"}}],
        "stop_reason": "tool_use", "usage": {"input_tokens": 4, "output_tokens": 2},
    })
    convo = [*CONVO, ChatMessage("tool", "second", tool_call_id="c2", name="x")]
    response = AnthropicProvider(transport=transport, api_key="key").chat(convo, model="claude", tools=TOOLS)
    _, url, body, headers = transport.requests[0]
    assert url == "https://api.anthropic.com/v1/messages"
    assert headers == {"x-api-key": "key", "anthropic-version": "2023-06-01"}
    assert body["system"] == "policy"
    assert body["tools"][0]["input_schema"] == TOOLS[0]["parameters"]
    assert body["messages"][1]["content"][0]["type"] == "tool_use"
    assert [b["tool_use_id"] for b in body["messages"][2]["content"]] == ["c1", "c2"]
    assert response.content == "Done." and response.tool_calls[0].id == "tu_1"


def test_anthropic_stream():
    events = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 5}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "On it"}},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "t1",
                                                                       "name": "counter_get", "input": {}}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta",
                                                               "partial_json": '{"counter": "de'}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": 'aths"}'}},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 9}},
    ]
    lines = ["event: x"] + [f"data: {json.dumps(e)}" for e in events]
    response = AnthropicProvider(transport=FakeTransport(lines=lines), api_key="k").chat(
        [ChatMessage("user", "hi")], model="m", on_text=lambda _t: None)
    assert response.content == "On it"
    assert response.tool_calls[0].arguments == {"counter": "deaths"}
    assert response.usage.output_tokens == 9 and response.stop_reason == "tool_use"


def test_anthropic_without_key_fails_cleanly():
    with pytest.raises(ProviderError) as info:
        AnthropicProvider(transport=FakeTransport(), api_key=None).chat([ChatMessage("user", "x")], model="m")
    assert info.value.kind == "auth"


@pytest.mark.parametrize(("status", "kind"), [(401, "auth"), (404, "not_found"), (429, "rate_limit"),
                                              (400, "bad_request"), (503, "server")])
def test_error_mapping(status, kind):
    assert error_for_status(status, '{"error": {"message": "nope"}}', "http://x/y").kind == kind
