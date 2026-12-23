"""The whole journey through the web API, with a stand-in for the model."""

import io
import json
import zipfile

from PIL import Image

from app import agent, config, main, store
from app.llm import LLMError


def picture(color="red", size=(800, 600)):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


def ask(client, id, question="Where has Meera used Go?", **more):
    return client.post(f"/s/{id}/chat", json={"question": question, "history": [], **more})


def test_portfolio_from_start_to_chat(client, made):
    site = made(links="github.com/example-meera")
    assert site["content"]["name"] == "Meera Krishnan" and len(site["picks"]) == 3 and site["passages"] > 10
    page = client.get(f"/s/{site['id']}")
    assert page.status_code == 200 and "Meera Krishnan" in page.text
    assert "script-src 'self'" in page.headers["content-security-policy"]
    lines = [json.loads(line) for line in ask(client, site["id"]).text.splitlines()]
    assert "".join(line.get("text", "") for line in lines) == "Meera used Go at Parcelwise Logistics."
    assert lines[-1]["type"] == "sources" and lines[-1]["sources"]


def test_company_keeps_brochure_pictures_and_notes_come_last(client, made, model):
    site = made("company", notes="We run workshops for schools.")
    assert sum(image["use"] == "gallery" for image in site["images"]) == 3
    assert model.prompts[0].index("sample-brochure.pdf") < model.prompts[0].index("We run workshops")


def test_edit_undo_and_chatbot_follow(client, made):
    site = made()
    path = f"/api/projects/{site['id']}"
    changed = client.put(f"{path}/content", json=site["content"] | {"intro": "I juggle.", "phone": ""}).json()
    assert changed["content"]["intro"] == "I juggle." and changed["can_undo"]
    assert "55500" not in client.get(f"/s/{site['id']}").text
    assert b"55500" not in store.load(site["id"]).index.read_bytes()
    assert client.post(f"{path}/undo").json()["content"] == site["content"]
    assert client.put(f"{path}/content", json={"name": ""}).status_code == 422


def test_a_change_request_does_not_bring_back_a_removed_phone(client, made, model, monkeypatch):
    site = made()
    path = f"/api/projects/{site['id']}"
    client.put(f"{path}/content", json=site["content"] | {"phone": ""})
    monkeypatch.setattr(model, "structured", lambda system, prompt, schema: schema(part="profile") if "part" in schema.model_fields
                        else schema.model_validate(site["content"] | {"intro": "I build parcel routes."}))
    changed = client.post(f"{path}/revise", json={"request": "Shorten the intro"}).json()
    assert changed["content"]["intro"] == "I build parcel routes." and changed["content"]["phone"] == ""


def test_look_pictures_and_chat_switch(client, made):
    site = made()
    path = f"/api/projects/{site['id']}"
    assert client.patch(path, json={"template": "poster"}).json()["palette"] == "Tomato"
    assert client.patch(path, json={"palette": "Marigold"}).json()["palette"] == "Marigold"
    assert client.patch(path, json={"template": "awning"}).status_code == 404
    for color in ("red", "blue", "red"):  # Adding the first picture again puts it back in use.
        images = client.post(f"{path}/images", data={"use": "photo"}, files={"files": ("a.png", picture(color))}).json()["images"]
        assert [image["use"] for image in images].count("photo") == 1
    assert len(images) == 2 and images[0]["use"] == "photo"
    client.patch(path, json={"chatbot": False})
    assert ask(client, site["id"]).status_code == 404 and "chat.js" not in client.get(f"/s/{site['id']}").text


def test_downloads(client, made):
    site = made(notes="private note about salary")
    path = f"/api/projects/{site['id']}"
    client.post(f"{path}/images", data={"use": "photo"}, files={"files": ("a.png", picture())})
    page = zipfile.ZipFile(io.BytesIO(client.get(f"{path}/download").content))
    html = page.read("index.html").decode()
    assert len(page.namelist()) == 2 and "chat.js" not in html and "/s/" not in html
    full = zipfile.ZipFile(io.BytesIO(client.get(f"{path}/download?chatbot=true").content))
    names = full.namelist()
    assert "app/main.py" in names and "README.txt" in names and not [n for n in names if "uploads" in n or "pages.json" in n]
    saved = json.loads(full.read(f"data/projects/{site['id']}/project.json"))
    assert not saved["notes"] and not saved["undo"]


def test_downloaded_site_shows_only_itself(client, made, monkeypatch):
    first, second = made(), made()
    monkeypatch.setattr(config, "SITE_ONLY", first["id"])
    assert "Meera Krishnan" in client.get("/").text
    assert [client.get(p).status_code for p in (f"/s/{second['id']}", "/api/projects", "/studio.js")] == [404] * 3


def test_the_studio_is_private(client, made):
    from fastapi.testclient import TestClient

    made()
    stranger = TestClient(main.app, base_url="http://127.0.0.1:8000", client=("192.168.1.20", 50000))
    assert stranger.get("/api/projects").status_code == 403
    assert client.get("/api/projects", headers={"host": "evil.example"}).status_code == 403
    assert client.post("/api/projects", headers={"origin": "https://evil.example"}).status_code == 403


def test_chat_limits(client, made, monkeypatch):
    site = made()
    monkeypatch.setattr(config, "CHAT_PER_MINUTE", 2)
    assert [ask(client, site["id"]).status_code for _ in range(3)] == [200, 200, 429]
    assert ask(client, site["id"], "x" * 401).status_code == 422


def test_bad_uploads_are_explained(client, model):
    for name, data in (("cv.exe", {"kind": "portfolio"}), ("cv.pdf", {"kind": "zoo"})):
        assert client.post("/api/projects", data=data, files={"files": (name, b"x")}).status_code == 422
    assert client.post("/api/projects", data={"kind": "portfolio"}).status_code == 422


def test_failed_builds_can_be_retried(client, model, monkeypatch):
    monkeypatch.setattr(agent._workers, "submit", lambda run, id: run(id))
    work = model.structured

    def fail(*_):
        raise LLMError("The model stopped.")

    model.structured = fail
    site = client.post("/api/projects", data={"kind": "portfolio", "notes": "I am Asha, a nurse."}).json()
    assert (site["status"], site["error"]) == ("failed", "The model stopped.")
    model.structured = work
    assert client.post(f"/api/projects/{site['id']}/build").json()["status"] == "ready"


def test_interrupted_builds_are_marked_on_restart(client, model):
    project = store.create("portfolio")
    with client:
        assert client.get(f"/api/projects/{project.id}").json()["status"] == "failed"
