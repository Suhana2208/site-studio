"""The web server: the studio, the finished sites and their chatbots."""

import json
import logging
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, ValidationError

from app import agent, catalog, config, export, llm, rag, render, store
from app.ingest import SUPPORTED, Picture, prepare_picture
from app.schema import CONTENT, Kind, form_spec
from app.store import Project

log = logging.getLogger(__name__)
STATIC = config.APP / "static"
SAMPLES = config.ROOT / "samples"
Use = Literal["photo", "logo", "gallery", ""]


@asynccontextmanager
async def _lifespan(_: FastAPI):
    def interrupted(project: Project) -> None:
        project.status, project.error = "failed", "The app was closed while this site was being made."

    for project in store.everything():
        if project.status == "working":
            store.update(project.id, interrupted)
    yield


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=_lifespan)


@app.exception_handler(KeyError)
def _not_found(_: Request, __: KeyError) -> JSONResponse:
    return JSONResponse({"detail": "That doesn't exist."}, status_code=404)


@app.exception_handler(llm.LLMError)
def _model_trouble(_: Request, error: llm.LLMError) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=503)


# Finished sites, open to visitors ------------------------------------------

_SITE_POLICY = (
    "default-src 'none'; img-src 'self' data:; script-src 'self'; connect-src 'self'; "
    "style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
)


def _page(html: str) -> HTMLResponse:
    return HTMLResponse(html, headers={"Content-Security-Policy": _SITE_POLICY, "Cache-Control": "no-store"})


# Windows can have the wrong type registered for scripts, which browsers then refuse to run.
_TYPES = {".js": "text/javascript", ".css": "text/css", ".html": "text/html"}


def _static(path: Path, **headers: str) -> FileResponse:
    headers = {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"} | headers
    return FileResponse(path, headers=headers, media_type=_TYPES.get(path.suffix))


def _finished(project_id: str) -> Project:
    if config.SITE_ONLY and project_id != config.SITE_ONLY:
        raise KeyError(project_id)
    project = store.load(project_id)
    if not project.content:
        raise KeyError(project_id)
    return project


def _render(project: Project, template: str, palette: str, chat: bool, show_ask: bool) -> HTMLResponse:
    base = f"/s/{project.id}"
    return _page(render.render(
        catalog.get(template), palette, project.site, render.pictures(project, f"{base}/images"),
        chat_url=f"{base}/chat" if chat else "", show_ask=show_ask,
    ))


@app.get("/s/{project_id}")
def site(project_id: str) -> HTMLResponse:
    project = _finished(project_id)
    if project.chatbot:
        threading.Thread(target=llm.warm_up, daemon=True).start()
    return _render(project, project.template, project.palette, chat=project.chatbot, show_ask=project.chatbot)


@app.get("/s/{project_id}/images/{name}")
def site_image(project_id: str, name: str) -> FileResponse:
    project = _finished(project_id)
    if all(image.name != name for image in project.images):
        raise KeyError(name)
    return _static(project.folder / "images" / name)


@app.get("/chat.js")
def chat_script() -> FileResponse:
    return _static(STATIC / "chat.js")


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=400)
    history: list[Turn] = Field(default_factory=list, max_length=40)


class _Limits:
    """How many questions the chatbot takes. Kept in memory, so a restart clears it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._recent: dict[str, deque[float]] = {}
        self._day, self._today = "", 0

    def refusal(self, visitor: str) -> str:
        now, day = time.monotonic(), time.strftime("%Y-%m-%d")
        with self._lock:
            if day != self._day:
                self._day, self._today = day, 0
                self._recent.clear()
            recent = self._recent.setdefault(visitor, deque())
            while recent and now - recent[0] > 60:
                recent.popleft()
            if len(recent) >= config.CHAT_PER_MINUTE:
                return "That's a lot of questions at once. Wait a minute, then ask again."
            if self._today >= config.CHAT_PER_DAY:
                return "The assistant has reached its limit for today. Try again tomorrow."
            recent.append(now)
            self._today += 1
            return ""


limits = _Limits()


def _recent_turns(history: list[Turn]) -> list[dict[str, str]]:
    """The last three questions that were answered, as the strict user/assistant pairs models expect."""
    pairs = [
        (asked, replied) for asked, replied in zip(history, history[1:])
        if asked.role == "user" and replied.role == "assistant" and asked.content.strip() and replied.content.strip()
    ]
    return [{"role": turn.role, "content": turn.content} for pair in pairs[-3:] for turn in pair]


@app.post("/s/{project_id}/chat")
def chat(project_id: str, body: Question, request: Request) -> StreamingResponse:
    project = _finished(project_id)
    if not project.chatbot:
        raise KeyError(project_id)
    question = body.question.strip()
    if not question:
        raise HTTPException(422, "Type a question first.")
    if refusal := limits.refusal(request.client.host if request.client else ""):
        raise HTTPException(429, refusal)

    def lines() -> Iterator[str]:
        try:
            pieces, passages = rag.answer(
                llm.get_llm(), project.index, project.site, question, _recent_turns(body.history)
            )
            reply = ""
            for piece in pieces:
                reply += piece
                yield _line("text", text=piece)
            sources = rag.supporting(passages, reply, project.site.name)
            yield _line("sources", sources=[{"label": p.label, "text": p.text} for p in sources])
        except llm.LLMError as error:
            log.warning("Chat failed: %s", error)
            yield _line("error", text="The assistant isn't available right now. Try again in a little while.")
        except Exception:
            log.exception("Chat failed")
            yield _line("error", text="Something went wrong. Try asking again.")

    return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})


def _line(kind: str, **data: object) -> str:
    return json.dumps({"type": kind, **data}, ensure_ascii=False) + "\n"


# The studio, for this computer only ----------------------------------------


def _studio_access(request: Request) -> None:
    """The studio has no sign-in, so only this computer may use it, and only from its own page."""
    if config.SITE_ONLY:
        raise HTTPException(404)
    here = {"127.0.0.1", "::1", "localhost"}
    if not request.client or request.client.host not in here or request.url.hostname not in here:
        raise HTTPException(403, "The studio only opens on the computer it runs on.")
    origin = request.headers.get("origin")
    if request.method != "GET" and origin and urlsplit(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, "That request came from another website.")


studio = APIRouter(dependencies=[Depends(_studio_access)])


@app.get("/")
def home(request: Request) -> Response:
    if config.SITE_ONLY:
        return site(config.SITE_ONLY)
    _studio_access(request)
    policy = (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )
    return _static(STATIC / "studio.html", **{"Content-Security-Policy": policy})


@studio.get("/studio.{extension}")
def studio_file(extension: Literal["css", "js"]) -> FileResponse:
    return _static(STATIC / f"studio.{extension}")


@studio.get("/api/status")
def status() -> dict:
    return llm.status() | {"accepts": SUPPORTED, "max_files": config.MAX_FILES, "max_mb": config.MAX_FILE_MB}


@studio.get("/api/templates")
def templates(kind: Kind) -> list[dict]:
    shown = ("bg", "accent", "soft", "ink")
    return [
        {
            "id": template.id, "name": template.name, "best_for": template.best_for,
            "palettes": [{"name": p.name, "colors": [p.colors[key] for key in shown]} for p in template.palettes],
        }
        for template in catalog.for_kind(kind)
    ]


@studio.get("/api/samples/{kind}")
def sample_document(kind: Kind) -> FileResponse:
    name = {"portfolio": "sample-resume.pdf", "company": "sample-brochure.pdf"}[kind]
    return FileResponse(SAMPLES / name, filename=name)


@studio.get("/api/templates/{template}/sample")
def sample_page(template: str, palette: str = "") -> HTMLResponse:
    chosen = catalog.get(template)
    return _page(render.render(chosen, palette, render.sample(chosen.kind)))


def _summary(project: Project) -> dict:
    name = project.content.get("name") or project.name or (project.files[0] if project.files else "Untitled")
    return {
        "id": project.id, "kind": project.kind, "name": name, "status": project.status,
        "created": project.created, "template": project.template, "palette": project.palette,
    }


def _details(project: Project) -> dict:
    return _summary(project) | {
        "error": project.error,
        "steps": [step.model_dump() for step in project.steps],
        "files": project.files,
        "content": project.content,
        "form": form_spec(CONTENT[project.kind]),
        "doubts": project.doubts,
        "picks": [pick.model_dump() for pick in project.picks],
        "images": [image.model_dump() for image in project.images],
        "chatbot": project.chatbot,
        "passages": project.passages,
        "can_undo": bool(project.undo),
    }


@studio.get("/api/projects")
def list_projects() -> list[dict]:
    return [_summary(project) for project in store.everything()]


def _read_upload(file: UploadFile) -> bytes:
    data = file.file.read(config.MAX_FILE_MB * 1024 * 1024 + 1)
    if len(data) > config.MAX_FILE_MB * 1024 * 1024:
        raise HTTPException(413, f"{file.filename} is larger than {config.MAX_FILE_MB} MB.")
    return data


def _read_picture(file: UploadFile) -> Picture:
    picture = prepare_picture(_read_upload(file))
    if not picture:
        raise HTTPException(422, f"{file.filename} isn't a picture the studio can read. Use JPG, PNG or WebP.")
    return picture


Uploads = Annotated[list[UploadFile], File(default_factory=list)]


@studio.post("/api/projects", status_code=201)
def create_project(
    kind: Annotated[Kind, Form()],
    files: Uploads,
    photo: Uploads,
    logo: Uploads,
    gallery: Uploads,
    name: Annotated[str, Form(max_length=120)] = "",
    links: Annotated[str, Form(max_length=2000)] = "",
    notes: Annotated[str, Form(max_length=20_000)] = "",
) -> dict:
    llm.get_llm()  # Say so now if there is no model, rather than after the upload.
    if not files and not notes.strip():
        raise HTTPException(422, "Add a file, or type something about yourself." if kind == "portfolio"
                            else "Add a brochure, or type something about the company.")
    if len(files) > config.MAX_FILES:
        raise HTTPException(422, f"Add at most {config.MAX_FILES} files.")
    names = [Path(file.filename or "file").name for file in files]
    for file_name in names:
        if not file_name.lower().endswith(SUPPORTED):
            raise HTTPException(422, f"{file_name} isn't a supported type. Use PDF, Word, PowerPoint or text files.")
    documents = [_read_upload(file) for file in files]
    pictures = [
        (_read_picture(file), use)
        for use, uploads in (("photo", photo[:1]), ("logo", logo[:1]), ("gallery", gallery[:8])) for file in uploads
    ]

    project = store.create(kind, name=name.strip(), links=links.strip(), notes=notes.strip(), files=names)
    for number, data in enumerate(documents):
        (project.folder / "uploads" / str(number)).write_bytes(data)
    for picture, use in pictures:
        store.add_picture(project, picture, "", use)
    store.save(project)
    agent.start(project.id)
    return _details(store.load(project.id))


@studio.get("/api/projects/{project_id}")
def get_project(project_id: str) -> dict:
    return _details(store.load(project_id))


@studio.post("/api/projects/{project_id}/build")
def rebuild(project_id: str) -> dict:
    if store.load(project_id).status != "failed":
        raise HTTPException(409, "This site is already made or being made.")
    llm.get_llm()
    agent.start(project_id)
    return _details(store.load(project_id))


class Settings(BaseModel):
    template: str | None = None
    palette: str | None = None
    chatbot: bool | None = None
    images: dict[str, Use] | None = None
    settled: str | None = None  # the path of a doubt the owner says is right


@studio.patch("/api/projects/{project_id}")
def change_settings(project_id: str, body: Settings) -> dict:
    def change(project: Project) -> None:
        if body.template:
            template = catalog.get(body.template)
            if template.kind != project.kind:
                raise KeyError(body.template)
            if template.id != project.template:
                project.template, project.palette = template.id, template.palettes[0].name
        if body.palette:
            project.palette = catalog.get(project.template).palette(body.palette).name
        if body.chatbot is not None:
            project.chatbot = body.chatbot
        project.doubts = [doubt for doubt in project.doubts if doubt["path"] != body.settled]
        for name, use in (body.images or {}).items():
            for image in project.images:
                if image.name == name:
                    image.use = use
                elif use in ("photo", "logo") and image.use == use:  # There is only one of each.
                    image.use = ""

    return _details(store.update(project_id, change))


@studio.post("/api/projects/{project_id}/images")
def add_images(project_id: str, files: Uploads, use: Annotated[Use, Form()] = "gallery") -> dict:
    pictures = [_read_picture(file) for file in files[:8]]

    def change(project: Project) -> None:
        for picture in pictures:
            if use in ("photo", "logo"):
                for image in project.images:
                    image.use = "" if image.use == use else image.use
            store.add_picture(project, picture, "", use)

    return _details(store.update(project_id, change))


@studio.put("/api/projects/{project_id}/content")
def edit_content(project_id: str, body: Annotated[dict, Body()]) -> dict:
    project = _finished(project_id)
    try:
        content = CONTENT[project.kind].model_validate(body)
    except ValidationError as error:
        raise HTTPException(422, "Some of that text couldn't be saved.") from error
    if not content.name:
        raise HTTPException(422, "The site needs a name.")
    return _details(agent.edit(project_id, content))


@studio.post("/api/projects/{project_id}/undo")
def undo(project_id: str) -> dict:
    _finished(project_id)
    return _details(agent.undo(project_id))


class Revision(BaseModel):
    request: str = Field(min_length=3, max_length=1000)


@studio.post("/api/projects/{project_id}/revise")
def revise(project_id: str, body: Revision) -> dict:
    _finished(project_id)
    message = agent.revise(project_id, body.request)
    return _details(store.load(project_id)) | {"message": message}


@studio.get("/api/projects/{project_id}/preview")
def preview(project_id: str, template: str = "", palette: str = "") -> HTMLResponse:
    """The site in any template, without a working chatbot. For the template thumbnails."""
    project = _finished(project_id)
    return _render(project, template or project.template, palette or project.palette,
                   chat=False, show_ask=project.chatbot)


@studio.get("/api/projects/{project_id}/download")
def download(project_id: str, chatbot: bool = False) -> Response:
    project = _finished(project_id)
    data = export.with_chatbot(project) if chatbot else export.page_only(project)
    name = export.file_name(project) + ("-with-chatbot" if chatbot else "") + ".zip"
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@studio.delete("/api/projects/{project_id}", status_code=204)
def delete_project(project_id: str) -> None:
    if store.load(project_id).status == "working":
        raise HTTPException(409, "Wait until this site is made, then delete it.")
    store.delete(project_id)


app.include_router(studio)
