"""The requests sent to Claude, and what happens with each kind of reply. Nothing is sent to Anthropic."""

import json
import os

import anthropic
import httpx2
import pytest

from app import render
from app.llm import ClaudeLLM, LLMError
from app.schema import Portfolio


def reply(text, stop="end_turn"):
    events = [
        {"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
         "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 5}},
        {"type": "message_stop"},
    ]
    body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
    return httpx2.Response(200, headers={"content-type": "text/event-stream"}, text=body)


def claude(*replies):
    sent, waiting = [], list(replies)

    def handle(request):
        sent.append((request, json.loads(request.content)))
        return waiting.pop(0)

    http = httpx2.Client(transport=httpx2.MockTransport(handle))
    return ClaudeLLM(anthropic.Anthropic(api_key="test", http_client=http, max_retries=0)), sent


GOOD = render.sample("portfolio").model_dump_json()


def test_writing_request():
    model, sent = claude(reply(GOOD))
    assert model.structured("Rules", "Documents", Portfolio).name == "Meera Krishnan"
    request, body = sent[0]
    assert body["model"] == "claude-opus-5-6" and body["stream"] and body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in request.headers["anthropic-beta"]
    assert body["output_config"]["effort"] == "medium" and body["output_config"]["format"]["type"] == "json_schema"
    assert not {"temperature", "top_p", "top_k", "thinking"} & body.keys()


def test_schema_miss_is_sent_again():
    model, sent = claude(reply("{", "schema_enforcement_failed"), reply(GOOD))
    assert model.structured("r", "d", Portfolio).name and len(sent) == 2


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_unfinished_replies_are_explained(stop):
    with pytest.raises(LLMError, match="Claude"):
        claude(reply("", stop))[0].structured("r", "d", Portfolio)


@pytest.mark.parametrize("status, words", [(401, "credentials"), (404, "available"), (429, "rate limit"), (500, "error")])
def test_errors_are_explained(status, words):
    error = httpx2.Response(status, json={"type": "error", "error": {"type": "x", "message": "m"}})
    with pytest.raises(LLMError, match=words):
        list(claude(error)[0].stream("r", [{"role": "user", "content": "hi"}]))


def test_chat_streams():
    model, sent = claude(reply("Yes, she does."))
    assert "".join(model.stream("r", [{"role": "user", "content": "Tamil?"}])) == "Yes, she does."
    assert sent[0][1]["output_config"] == {"effort": "low"}


@pytest.mark.skipif(not os.environ.get("RUN_LIVE"), reason="set RUN_LIVE=1 to call Claude, which costs a little")
def test_live():
    assert ClaudeLLM().structured("Copy facts only.", "Asha Rao, nurse, Pune. asha@example.com", Portfolio).name == "Asha Rao"
