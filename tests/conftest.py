import json
from pathlib import Path

import pytest

from app import agent, config, llm, main, rag, render, store


class FakeLLM:
    """Answers every request from the sample site, so tests need no model."""

    label, whole_site, source_chars, passages = "fake", False, 15_000, 5

    def __init__(self):
        self.prompts: list[str] = []

    def structured(self, system, prompt, schema):
        self.prompts.append(prompt)
        kind = "company" if "company website" in system or "business" in system else "portfolio"
        if "part" in schema.model_fields:
            return schema(part="profile")
        return schema.model_validate(render.sample(kind).model_dump())

    def stream(self, system, messages):
        self.prompts.append(messages[-1]["content"])
        yield "Meera used Go "
        yield "at Parcelwise Logistics."


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """No test touches the real data folder, a model or the network."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "SITE_ONLY", "")
    monkeypatch.setattr(rag, "embed", lambda texts, purpose: None)
    monkeypatch.setattr(llm, "warm_up", lambda: None)
    monkeypatch.setattr(main, "limits", main._Limits())


@pytest.fixture
def model(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(llm, "get_llm", lambda: fake)
    monkeypatch.setattr(agent, "get_llm", lambda: fake)
    return fake


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    return TestClient(main.app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))


SAMPLES = Path(__file__).parent.parent / "samples"


@pytest.fixture
def made(client, model, monkeypatch):
    """Make a site through the API, waiting for the agent, and return its details."""

    def make(kind="portfolio", **form):
        name = {"portfolio": "sample-resume.pdf", "company": "sample-brochure.pdf"}[kind]
        monkeypatch.setattr(agent._workers, "submit", lambda run, id: run(id))
        reply = client.post("/api/projects", data={"kind": kind, **form},
                            files={"files": (name, (SAMPLES / name).read_bytes())})
        assert reply.status_code == 201, reply.text
        assert reply.json()["status"] == "ready", reply.json()["error"]
        return reply.json()

    return make
