"""Projects on disk: one folder each, with the content, the pictures and the search index."""

import json
import logging
import os
import re
import secrets
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Any, Literal

from pydantic import BaseModel, Field

from app import config
from app.ingest import Page, Picture
from app.schema import CONTENT, Kind, Model

log = logging.getLogger(__name__)
_lock = RLock()
_MAX_UNDO = 20


class Step(BaseModel):
    key: str
    label: str
    state: Literal["waiting", "working", "done"] = "waiting"
    detail: str = ""


class Image(BaseModel):
    name: str
    width: int
    height: int
    source: str = ""  # the document it came from, or "" when uploaded on its own
    use: Literal["photo", "logo", "gallery", ""] = ""


class Pick(BaseModel):
    template: str
    reason: str = ""


class Project(BaseModel):
    id: str
    kind: Kind
    created: str
    status: Literal["working", "ready", "failed"] = "working"
    error: str = ""
    steps: list[Step] = Field(default_factory=list)
    name: str = ""  # what the owner typed; the site's own name is in `content`
    notes: str = ""
    links: str = ""
    files: list[str] = Field(default_factory=list)
    images: list[Image] = Field(default_factory=list)
    content: dict[str, Any] = Field(default_factory=dict)
    doubts: list[dict[str, str]] = Field(default_factory=list)
    picks: list[Pick] = Field(default_factory=list)
    template: str = ""
    palette: str = ""
    chatbot: bool = True
    passages: int = 0
    undo: list[dict[str, Any]] = Field(default_factory=list)

    @property
    def folder(self) -> Path:
        return folder(self.id)

    @property
    def index(self) -> Path:
        return self.folder / "index.sqlite"

    @property
    def site(self) -> Model:
        return CONTENT[self.kind].model_validate(self.content)

    def set_content(self, content: Model) -> None:
        """Replace the content, keeping the version before it for undo."""
        if self.content:
            self.undo = [*self.undo, self.content][-_MAX_UNDO:]
        self.content = content.model_dump()


def folder(project_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9]{10}", project_id):
        raise KeyError(project_id)
    return config.DATA_DIR / "projects" / project_id


def create(kind: Kind, **details: Any) -> Project:
    project_id = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(10))
    project = Project(
        id=project_id, kind=kind, created=datetime.now(UTC).isoformat(timespec="seconds"), **details
    )
    for name in ("uploads", "images"):
        (project.folder / name).mkdir(parents=True)
    save(project)
    return project


def load(project_id: str) -> Project:
    """Raises KeyError when there is no such project."""
    path = folder(project_id) / "project.json"
    with _lock:
        if not path.exists():
            raise KeyError(project_id)
        return Project.model_validate_json(path.read_text(encoding="utf-8"))


def save(project: Project) -> None:
    path = project.folder / "project.json"
    with _lock:
        temporary = path.with_suffix(".tmp")
        temporary.write_text(project.model_dump_json(indent=1), encoding="utf-8")
        os.replace(temporary, path)


def update(project_id: str, change: Callable[[Project], None]) -> Project:
    """Load, change and save in one step, so two requests can't undo each other's work."""
    with _lock:
        project = load(project_id)
        change(project)
        save(project)
        return project


def everything() -> list[Project]:
    projects = []
    for path in (config.DATA_DIR / "projects").glob("*/project.json"):
        try:
            projects.append(load(path.parent.name))
        except (KeyError, ValueError):
            log.warning("Skipped a damaged project: %s", path)
    return sorted(projects, key=lambda project: project.created, reverse=True)


def delete(project_id: str) -> None:
    load(project_id)
    shutil.rmtree(folder(project_id))


def add_picture(project: Project, picture: Picture, source: str, use: str) -> None:
    known = next((image for image in project.images if image.name == picture.name), None)
    if known:
        known.use = use if use and not source else known.use  # What the owner chose wins.
    else:
        (project.folder / "images" / picture.name).write_bytes(picture.data)
        project.images.append(
            Image(name=picture.name, width=picture.width, height=picture.height, source=source, use=use)
        )


def save_pages(project: Project, pages: list[Page]) -> None:
    data = [{"source": p.source, "number": p.number, "text": p.text} for p in pages]
    (project.folder / "pages.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def load_pages(project: Project) -> list[Page]:
    path = project.folder / "pages.json"
    return [Page(**page) for page in json.loads(path.read_text(encoding="utf-8"))] if path.exists() else []
