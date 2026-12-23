"""Turn site content into a page with one of the templates."""

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app import config
from app.catalog import Template
from app.schema import CONTENT, Kind, Model
from app.store import Project


@dataclass
class Pictures:
    photo: str = ""
    logo: str = ""
    gallery: list[str] = field(default_factory=list)


def pictures(project: Project, base: str) -> Pictures:
    """Addresses of the project's pictures, where `base` is the folder they are served from."""
    by_use: dict[str, list[str]] = {}
    for image in project.images:
        by_use.setdefault(image.use, []).append(f"{base}/{image.name}")
    first = {use: (by_use.get(use) or [""])[0] for use in ("photo", "logo")}
    return Pictures(first["photo"], first["logo"], by_use.get("gallery", []))


def render(
    template: Template,
    palette: str,
    site: Model,
    images: Pictures | None = None,
    chat_url: str = "",
    show_ask: bool = True,
) -> str:
    """`chat_url` turns the chatbot on. `show_ask` draws its section even without it, for previews."""
    colors = template.palette(palette).colors
    return _environment().get_template(f"{template.kind}/{template.id}.html").render(
        site=site,
        colors=colors,
        dark=is_dark(colors["bg"]),
        reachable=any(getattr(site, key, "") for key in ("email", "phone", "links", "location")),
        images=images or Pictures(),
        questions=suggested_questions(template.kind, site),
        chat_url=chat_url,
        show_ask=show_ask,
    )


@lru_cache
def sample(kind: Kind) -> Model:
    """The fictional site shown in the gallery before there is anything of the user's to show."""
    path = config.APP / "samples" / f"{kind}.json"
    return CONTENT[kind].model_validate_json(path.read_text(encoding="utf-8"))


def suggested_questions(kind: Kind, site: Model) -> list[str]:
    """Starter questions the chatbot is certain to have an answer for."""
    questions = []
    if kind == "portfolio":
        name = first_name(site.name)
        if job := next((job for job in site.experience if job.organization), None):
            questions.append(f"What did {name} do at {job.organization}?")
        if site.projects:
            questions.append(f"Tell me about {site.projects[0].name}")
        used = " ".join(h for job in site.experience for h in job.highlights).lower()
        skills = [skill for group in site.skills for skill in group.items]
        if skill := next((s for s in skills if re.search(rf"\b{re.escape(s.lower())}\b", used)), None):
            questions.append(f"Where has {name} used {skill}?")
        elif site.education:
            questions.append(f"What did {name} study?")
    else:
        if site.services:
            questions.append(f"Tell me about {_lower_first(site.services[0].name)}")
        if site.work:
            questions.append(f"What did you do for {site.work[0].name}?")
        if site.hours:
            questions.append("When are you open?")
    if len(questions) < 3 and (site.email or site.phone):
        questions.append(f"How can I contact {first_name(site.name)}?" if kind == "portfolio" else "How do I get in touch?")
    return questions[:3]


def is_dark(color: str) -> bool:
    red, green, blue = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return 0.299 * red + 0.587 * green + 0.114 * blue < 128


# Filters -------------------------------------------------------------------


def first_name(name: str) -> str:
    words = [word for word in name.split() if not re.fullmatch(r"(mr|mrs|ms|dr|prof|er)\.?", word, re.I)]
    return words[0] if words else name


def initials(name: str) -> str:
    words = [word for word in re.findall(r"\w+", name) if not re.fullmatch(r"(mr|mrs|ms|dr|prof)", word, re.I)]
    return "".join(word[0] for word in (words[:1] + words[-1:] if len(words) > 1 else words)).upper()


def paragraphs(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]


def host(url: str) -> str:
    return re.sub(r"^https?://(www\.)?|/$", "", url)


def tel(number: str) -> str:
    return re.sub(r"[^\d+]", "", number)


def year(date: str) -> str:
    """The year in a date such as "Mar 2023", or the text itself for "Present"."""
    match = re.search(r"\b(19|20)\d\d\b", date)
    return match[0] if match else date


def dates(item: Model) -> str:
    return " to ".join(filter(None, (item.start, item.end)))


def _lower_first(text: str) -> str:
    """Lower-case the first letter unless the word is an abbreviation such as SEO."""
    return text if text[:2].isupper() else text[:1].lower() + text[1:]


@lru_cache(maxsize=1)
def _environment() -> Environment:
    environment = Environment(
        loader=FileSystemLoader(Path(config.APP / "templates")),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    environment.filters |= {
        "first_name": first_name, "initials": initials, "paragraphs": paragraphs, "host": host,
        "tel": tel, "year": year, "dates": dates,
    }
    return environment
