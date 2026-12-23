"""The content every template reads, split into the parts the agent writes.

Field descriptions double as the writing instructions given to the model.
"""

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

Kind = Literal["portfolio", "company"]

_PLACEHOLDERS = {
    "n/a", "na", "none", "null", "unknown", "not specified", "not stated", "not provided",
    "not mentioned", "not available", "not applicable", "string", "-", "--",
}
_URL = re.compile(r"^https?://[\w-]+(\.[\w-]+)+(:\d+)?([/?#]\S*)?$", re.I)
LONG_FIELDS = {"intro", "about", "summary", "description", "bio", "quote", "detail"}


def count(number: int, noun: str) -> str:
    return f"{number:,} {noun}{'' if number == 1 else 's'}"


def clean_url(value: str) -> str:
    """Return a web address, or "" for anything a visitor's browser shouldn't open."""
    value = value.strip().rstrip(".,;")
    if value and "://" not in value:
        value = "https://" + value
    return value if _URL.match(value) else ""


class Model(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    @field_validator("*", mode="before")
    @classmethod
    def _tidy(cls, value: Any, info: ValidationInfo) -> Any:
        """Models sometimes write "N/A" or null where they were asked for nothing."""
        if value is None:
            return cls.model_fields[info.field_name].get_default(call_default_factory=True)
        if isinstance(value, str) and value.strip().strip(".").lower() in _PLACEHOLDERS:
            return ""
        if isinstance(value, list):
            kept = [v for v in value if not (isinstance(v, str) and not v.strip())]
            if all(isinstance(v, str) for v in kept):
                return list(dict.fromkeys(kept))
            return kept
        return value


def _filled(items: list, *keys: str) -> list:
    """Drop entries where every one of the named fields is blank."""
    return [item for item in items if any(getattr(item, key) for key in keys)]


class Link(Model):
    label: str = Field("", description="Name of the site, such as LinkedIn or GitHub")
    url: str = Field("", description="The address exactly as the documents give it")

    @field_validator("url")
    @classmethod
    def _web_only(cls, value: str) -> str:
        return clean_url(value)


class Stat(Model):
    value: str = Field("", description="The figure and its unit only, as short as possible")
    label: str = Field("", description="What the figure measures, in 2 to 6 words")


# Portfolio parts -----------------------------------------------------------


class Profile(Model):
    name: str = Field("", description="The person's full name")
    headline: str = Field(
        "", description="Their job or field as the documents put it, in 2 to 8 words, not a sentence"
    )
    intro: str = Field(
        "",
        description="One or two sentences introducing them, in the first person starting with I: "
        "what they do and the main thing they have worked on. No contact details",
    )
    about: str = Field(
        "",
        description="Two to four sentences in the first person on how they work, what they like and what "
        "they studied, as far as the documents say. The site lists their jobs and projects separately, "
        "so don't go through them here. Prose only: no lists, headings or contact details",
    )


class Contact(Model):
    email: str = Field("", description="Their email address")
    phone: str = Field("", description="Their phone number")
    location: str = Field("", description="City and country, or the full address for a business")
    links: list[Link] = Field(
        default_factory=list,
        description="Their own profiles or sites, such as LinkedIn, GitHub or a blog. "
        "Not links to single projects",
    )

    @field_validator("links")
    @classmethod
    def _usable_links(cls, value: list[Link]) -> list[Link]:
        return _filled(value, "url")


class Job(Model):
    role: str = Field("", description="Job title")
    organization: str = Field("", description="Employer")
    location: str = Field("", description="City")
    start: str = Field("", description="Start date as written")
    end: str = Field("", description="End date as written, or Present")
    highlights: list[str] = Field(
        default_factory=list,
        description="Every point the documents list under this job, one item for each, in full",
    )


class Experience(Model):
    experience: list[Job] = Field(
        default_factory=list, description="Every job and internship, newest first"
    )

    @field_validator("experience")
    @classmethod
    def _real_jobs(cls, value: list[Job]) -> list[Job]:
        return _filled(value, "role", "organization")


class Project(Model):
    name: str = Field("", description="Project name")
    summary: str = Field("", description="What it does and what came of it, in one or two sentences")
    tech: list[str] = Field(default_factory=list, description="Tools or methods used")
    url: str = Field("", description="Link to the project, if the documents give one")

    @field_validator("url")
    @classmethod
    def _web_only(cls, value: str) -> str:
        return clean_url(value)


class Projects(Model):
    projects: list[Project] = Field(
        default_factory=list, description="Every named project outside the job descriptions"
    )

    @field_validator("projects")
    @classmethod
    def _real_projects(cls, value: list[Project]) -> list[Project]:
        return _filled(value, "name")


class Study(Model):
    degree: str = Field("", description="Degree or course")
    institution: str = Field("", description="School, college or university")
    start: str = Field("", description="Start year")
    end: str = Field("", description="End year")
    detail: str = Field("", description="Grade, thesis or honours")


class Achievement(Model):
    title: str = Field("", description="Name of the certificate, award, publication or talk")
    issuer: str = Field("", description="Who gave or published it")
    year: str = Field("", description="Year")


class Learning(Model):
    education: list[Study] = Field(default_factory=list, description="Degrees and courses, newest first")
    achievements: list[Achievement] = Field(
        default_factory=list,
        description="Certifications, awards, publications and talks. Not degrees and not projects",
    )

    @field_validator("education")
    @classmethod
    def _real_studies(cls, value: list[Study]) -> list[Study]:
        return _filled(value, "degree", "institution")

    @field_validator("achievements")
    @classmethod
    def _real_achievements(cls, value: list[Achievement]) -> list[Achievement]:
        return _filled(value, "title")


class SkillGroup(Model):
    group: str = Field("", description="Name of the group")
    items: list[str] = Field(default_factory=list, description="Skills in the group")


class Skills(Model):
    skills: list[SkillGroup] = Field(
        default_factory=list,
        description="The skills listed in the documents, in 2 to 5 groups. Each skill appears once",
    )

    @field_validator("skills")
    @classmethod
    def _real_groups(cls, value: list[SkillGroup]) -> list[SkillGroup]:
        return _filled(value, "items")


class Results(Model):
    stats: list[Stat] = Field(
        default_factory=list,
        description="Up to 4 of the most impressive figures stated in the documents. "
        "Not dates, phone numbers or grades",
    )

    @field_validator("stats")
    @classmethod
    def _real_stats(cls, value: list[Stat]) -> list[Stat]:
        return [s for s in value if s.value and s.label][:4]


# Company parts -------------------------------------------------------------


class CompanyProfile(Model):
    name: str = Field("", description="The company's name, without a tagline or description")
    headline: str = Field(
        "",
        description="What the company does for customers, in 4 to 10 words. "
        "Reuse the documents' own line if they have one",
    )
    intro: str = Field(
        "", description="One or two sentences starting with We: what the company does and who it does it for"
    )
    about: str = Field(
        "",
        description="Three to five sentences using we and our, on the company's history and way of working "
        "as the documents tell them. The site lists services, projects and people separately, so don't go "
        "through them here. Prose only: no lists, opening hours or contact details",
    )


class CompanyContact(Contact):
    hours: str = Field("", description="Opening hours")


class Service(Model):
    name: str = Field("", description="Name of the product or service")
    description: str = Field("", description="What the customer gets, in one or two sentences")


class Strength(Model):
    title: str = Field("", description="The reason, in 2 to 5 words")
    description: str = Field("", description="One sentence of detail from the documents")


class Offer(Model):
    services: list[Service] = Field(
        default_factory=list, description="Every product or service the documents describe"
    )
    strengths: list[Strength] = Field(
        default_factory=list,
        description="Up to 4 reasons the documents give for choosing the company. "
        "Not figures, prices or a repeat of the services",
    )

    @field_validator("services")
    @classmethod
    def _real_services(cls, value: list[Service]) -> list[Service]:
        return _filled(value, "name")

    @field_validator("strengths")
    @classmethod
    def _real_strengths(cls, value: list[Strength]) -> list[Strength]:
        return _filled(value, "title")[:4]


class CaseStudy(Model):
    name: str = Field("", description="Name of the project or client")
    summary: str = Field("", description="What was done and the result, in one or two sentences")


class CompanyResults(Results):
    stats: list[Stat] = Field(
        default_factory=list,
        description="Up to 4 figures for the company as a whole, such as customers served or years in "
        "business. Not figures for a single project, and not dates, prices or phone numbers",
    )


class Work(Model):
    work: list[CaseStudy] = Field(
        default_factory=list, description="Named past projects, clients or case studies"
    )

    @field_validator("work")
    @classmethod
    def _real_work(cls, value: list[CaseStudy]) -> list[CaseStudy]:
        return _filled(value, "name")


class Member(Model):
    name: str = Field("", description="Person's name")
    role: str = Field("", description="Their role in the company")
    bio: str = Field("", description="One sentence about them, if the documents give one")


class Testimonial(Model):
    quote: str = Field("", description="The customer's words, copied exactly")
    name: str = Field("", description="Who said it")
    role: str = Field("", description="Their role or company")


class People(Model):
    team: list[Member] = Field(default_factory=list, description="Named people who work there")
    testimonials: list[Testimonial] = Field(
        default_factory=list,
        description="Quotes from customers that appear in the documents. Never write your own",
    )

    @field_validator("team")
    @classmethod
    def _real_members(cls, value: list[Member]) -> list[Member]:
        return _filled(value, "name")

    @field_validator("testimonials")
    @classmethod
    def _real_quotes(cls, value: list[Testimonial]) -> list[Testimonial]:
        return _filled(value, "quote")


class Portfolio(Results, Skills, Learning, Projects, Experience, Contact, Profile):
    """Everything a portfolio template can show."""


class Company(People, CompanyResults, Work, Offer, CompanyContact, CompanyProfile):
    """Everything a company template can show."""


CONTENT: dict[str, type[Model]] = {"portfolio": Portfolio, "company": Company}

# Part name -> model. The name is what progress messages and change requests use.
PARTS: dict[str, dict[str, type[Model]]] = {
    "portfolio": {
        "profile": Profile,
        "contact": Contact,
        "experience": Experience,
        "projects": Projects,
        "education": Learning,
        "skills": Skills,
        "results": Results,
    },
    "company": {
        "profile": CompanyProfile,
        "contact": CompanyContact,
        "services": Offer,
        "work": Work,
        "results": CompanyResults,
        "people": People,
    },
}


# Views of the models -------------------------------------------------------


def strict_schema(model: type[BaseModel]) -> dict:
    """JSON schema with every field required, so the model fills in the whole form."""

    def visit(node: dict) -> dict:
        node = {k: v for k, v in node.items() if k not in ("title", "default")}
        for key in ("properties", "$defs"):
            if key in node:
                node[key] = {name: visit(child) for name, child in node[key].items()}
        if isinstance(node.get("items"), dict):
            node["items"] = visit(node["items"])
        if node.get("type") == "object":
            node["required"] = list(node.get("properties", {}))
            node["additionalProperties"] = False
        return node

    return visit(model.model_json_schema())


def _item_model(annotation: Any) -> type[Model] | None:
    args = getattr(annotation, "__args__", ())
    if args and isinstance(args[0], type) and issubclass(args[0], Model):
        return args[0]
    return None


def describe(model: type[Model], indent: str = "") -> str:
    """The field instructions as text. Small models ignore descriptions inside a schema."""
    lines = []
    for name, field in model.model_fields.items():
        lines.append(f"{indent}- {name}: {field.description}")
        if item := _item_model(field.annotation):
            lines.append(describe(item, indent + "    "))
    return "\n".join(lines)


def form_spec(model: type[Model]) -> list[dict]:
    """What the studio needs to draw an editing form for this model."""
    fields = []
    for name, field in model.model_fields.items():
        spec: dict[str, Any] = {"key": name, "label": name.replace("_", " ").capitalize()}
        if item := _item_model(field.annotation):
            spec |= {"type": "items", "fields": form_spec(item)}
        elif field.annotation == list[str]:
            spec["type"] = "lines"
        else:
            spec["type"] = "long" if name in LONG_FIELDS else "text"
        fields.append(spec)
    return fields
