"""Package a finished site as a zip file to host elsewhere."""

import io
import re
import zipfile

from app import catalog, config, render
from app.store import Project

_README = """{name}

This folder is the website and its chatbot. It needs Python 3.12 or newer.

Run it on your computer
  pip install -r requirements.txt
  python -m app
  Then open http://localhost:8000

Put it on the internet
  1. Upload this folder to any host that runs Python.
  2. Set the start command to: python -m app
  3. Add your Claude API key as a secret named ANTHROPIC_API_KEY.

The chatbot answers from the documents the site was made from, and will repeat anything in them.
It answers up to {per_day} questions a day. Change CHAT_PER_DAY in the .env file to raise or lower that.
Without Ollama on the host, it finds passages by matching words instead of meaning.
"""

_SETTINGS = """# Serve only this site, with the studio switched off.
SITE_ONLY={id}
HOST=0.0.0.0
# Hosts pass visitors through a proxy. This lets the chat limits tell visitors apart.
FORWARDED_ALLOW_IPS=*
CHAT_PER_DAY={per_day}
# Set ANTHROPIC_API_KEY in your host's settings rather than here.
"""


def file_name(project: Project) -> str:
    return re.sub(r"[^a-z0-9]+", "-", project.site.name.lower()).strip("-")[:50] or "site"


def page_only(project: Project) -> bytes:
    """One page and its pictures. Works on any host, without the chatbot."""
    template = catalog.get(project.template)
    page = render.render(
        template, project.palette, project.site, render.pictures(project, "images"), show_ask=False
    )
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("index.html", page)
        _add_pictures(archive, project, "images")
    return output.getvalue()


def with_chatbot(project: Project) -> bytes:
    """The app itself, set to serve this one site. The owner's files, notes and drafts stay behind."""
    public = project.model_copy(
        update={"notes": "", "links": "", "files": [], "doubts": [], "undo": [], "steps": [], "chatbot": True,
                "images": [image for image in project.images if image.use]}
    )
    folder = f"data/projects/{project.id}"
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(config.APP.rglob("*")):
            if path.is_file() and path.suffix != ".pyc":
                archive.write(path, path.relative_to(config.ROOT).as_posix())
        archive.write(config.ROOT / "requirements.txt", "requirements.txt")
        archive.writestr(".env", _SETTINGS.format(id=project.id, per_day=config.CHAT_PER_DAY))
        archive.writestr("README.txt", _README.format(name=project.site.name, per_day=config.CHAT_PER_DAY))
        archive.writestr(f"{folder}/project.json", public.model_dump_json(indent=1))
        archive.write(project.index, f"{folder}/index.sqlite")
        _add_pictures(archive, project, f"{folder}/images")
    return output.getvalue()


def _add_pictures(archive: zipfile.ZipFile, project: Project, folder: str) -> None:
    for image in project.images:
        if image.use:
            archive.write(project.folder / "images" / image.name, f"{folder}/{image.name}")
