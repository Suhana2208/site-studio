"""The ready-made templates. Each entry has a file of the same id in templates/<kind>/.

To add a template, write the HTML file and add an entry here. A reason names something the
owner's content has, so that it is always true. Every palette must define
bg, ink, muted, soft, accent and on_accent, plus on_soft where ink is unreadable on soft.
A template may use extra colours of its own.
"""

from dataclasses import dataclass, field

from app.schema import Kind, Model, count


@dataclass(frozen=True)
class Palette:
    name: str
    colors: dict[str, str]


@dataclass(frozen=True)
class Template:
    id: str
    kind: Kind
    name: str
    best_for: str
    look: str  # one sentence on the layout, shown when a reason can't point at the content
    palettes: tuple[Palette, ...]
    reasons: tuple[tuple[str, str, str], ...] = field(default=())  # (content, noun, sentence)
    needs: tuple[str, ...] = field(default=())  # content the layout is built around
    versatile: bool = False  # suits nearly anyone, so it fills in when there are too few matches

    def suits(self, site: Model) -> bool:
        return all(getattr(site, name) for name in self.needs)

    def reason(self, site: Model) -> str:
        """What this layout does with the owner's content."""
        for key, noun, sentence in self.reasons:
            value = getattr(site, key)
            if isinstance(value, list) and len(value) > 1:
                return sentence.format(count(len(value), noun))
            if isinstance(value, str) and value:
                return sentence
        return self.look

    def palette(self, name: str) -> Palette:
        return next((palette for palette in self.palettes if palette.name == name), self.palettes[0])


def _palettes(**named: str) -> tuple[Palette, ...]:
    """Red="bg:#fff ink:#111 ..." -> palettes, to keep the table below readable."""
    return tuple(
        Palette(name.replace("_", " "), dict(pair.split(":") for pair in colors.split()))
        for name, colors in named.items()
    )


TEMPLATES: tuple[Template, ...] = (
    # Portfolios
    Template(
        "ledger", "portfolio", "Ledger",
        "Experienced professionals with a solid job history, in any field",
        "Your name across the page, then plain columns that are quick to scan.",
        _palettes(
            Signal="bg:#ffffff ink:#111111 muted:#5d5d5d soft:#f1f1f1 accent:#d90429 on_accent:#ffffff",
            Cobalt="bg:#ffffff ink:#0b1020 muted:#565d70 soft:#eef0f6 accent:#1739e0 on_accent:#ffffff",
            Late_shift="bg:#121212 ink:#f3f3f3 muted:#a6a6a6 soft:#1f1f1f accent:#ff6b57 on_accent:#1a0502",
        ),
        reasons=(
            ("experience", "job", "Puts your {} first, with what you achieved in each."),
        ),
        versatile=True,
    ),
    Template(
        "manual", "portfolio", "Manual",
        "Developers, engineers and technical people with projects to document",
        "Laid out like a handbook, with a menu that stays in view.",
        _palettes(
            Service_yellow="bg:#ffffff ink:#161616 muted:#595959 soft:#ffdd33 accent:#161616 on_accent:#ffdd33",
            Sky="bg:#ffffff ink:#0a2233 muted:#4c6170 soft:#bfe4fa accent:#0a4a73 on_accent:#ffffff",
            Workshop="bg:#10201c ink:#e9f3ee muted:#9fb8ae soft:#17332b accent:#8be0b4 on_accent:#0b1f18",
        ),
        reasons=(
            ("projects", "project", "Gives each of your {} an entry of its own, like a handbook."),
            ("skills", "skill group", "Sets your {} out like a handbook."),
        ),
    ),
    Template(
        "poster", "portfolio", "Poster",
        "Designers, performers, students and anyone who wants to be remembered",
        "Your name fills the screen, and the details follow.",
        _palettes(
            Tomato="bg:#ff5533 ink:#210801 muted:#3d150a soft:#ffd3e2 on_soft:#210801 accent:#210801 on_accent:#ffd3e2",
            Ultramarine="bg:#2430e8 ink:#ffffff muted:#dfe2ff soft:#ffc6dd on_soft:#1b0a3a accent:#ffffff on_accent:#1a22a8 "
                        "disc:#c9104f",
            Marigold="bg:#ffb600 ink:#251500 muted:#4a2f05 soft:#cfe6ff on_soft:#0b1c33 accent:#251500 on_accent:#ffcf52",
        ),
    ),
    Template(
        "mosaic", "portfolio", "Mosaic",
        "People with a mix of work, study and projects, shown at a glance",
        "Everything about you in coloured tiles, on one screen.",
        _palettes(
            Citrus="bg:#fff7d6 ink:#1d1a10 muted:#5c5641 soft:#ffffff accent:#c42f1c on_accent:#ffffff "
                   "two:#ffc933 three:#9ed8d0 four:#ffb3a0",
            Lagoon="bg:#dff3f4 ink:#07272d muted:#3f5f64 soft:#ffffff accent:#07525e on_accent:#ffffff "
                   "two:#ffd166 three:#8fd3e8 four:#f7a8b8",
            Night_market="bg:#1c1430 ink:#fbf5ff muted:#c3b6d6 soft:#2b2046 accent:#ff8fab on_accent:#2a0714 "
                         "two:#5b3fa8 three:#1f6f78 four:#8c2f5b",
        ),
        reasons=(
            ("projects", "project", "Shows your work, studies and {} side by side in coloured tiles."),
        ),
        versatile=True,
    ),
    Template(
        "journal", "portfolio", "Journal",
        "Writers, researchers, teachers and academics",
        "Reads like an article, with room for longer writing.",
        _palettes(
            Raspberry="bg:#fde8ee ink:#2c0716 muted:#6b4051 soft:#f8d3de accent:#a50f45 on_accent:#ffffff",
            Mint="bg:#dff1e6 ink:#0c2a1d muted:#456355 soft:#c7e5d3 accent:#0b6b45 on_accent:#ffffff",
            Evening="bg:#1d1524 ink:#f4eaf3 muted:#b9a8bd soft:#2b2035 accent:#ffa3c4 on_accent:#33071b",
        ),
        reasons=(
            ("achievements", "award and talk", "Reads like an article, with your awards and talks listed at the end."),
        ),
    ),
    Template(
        "route", "portfolio", "Route map",
        "People whose career moved through clear stops: jobs, degrees, cities",
        "Draws your career as stops on a transit map.",
        _palettes(
            Central="bg:#ffffff ink:#14171c muted:#5a616b soft:#f0f2f4 accent:#d8232a on_accent:#ffffff "
                    "study:#0061a8 build:#00843d",
            Harbour="bg:#ffffff ink:#0c1f24 muted:#54666b soft:#eaf4f3 accent:#00757a on_accent:#ffffff "
                    "study:#c2410c build:#7a3fa0",
            Last_train="bg:#10151f ink:#eef2f8 muted:#a3adbd soft:#1b2331 accent:#ff7a66 on_accent:#2a0703 "
                       "study:#6cb8ff build:#6fd195",
        ),
        reasons=(
            ("experience", "job", "Draws your {} as stops on a transit map."),
        ),
        needs=("experience",),
    ),
    # Companies
    Template(
        "awning", "company", "Awning",
        "Shops, cafes, restaurants, salons and other local businesses",
        "Dressed as a shopfront, with a striped awning over your name.",
        _palettes(
            Tomato="bg:#ffeadf ink:#2b0f0a muted:#6d463d soft:#ffffff accent:#c42a1c on_accent:#ffffff",
            Mint="bg:#e2f4ea ink:#08291e muted:#456458 soft:#ffffff accent:#0b6e4f on_accent:#ffffff",
            Grape="bg:#f1e6f7 ink:#230b30 muted:#5f4a6b soft:#ffffff accent:#6d2a8c on_accent:#ffffff",
        ),
        reasons=(
            ("hours", "", "A shopfront with your opening hours on the door."),
        ),
    ),
    Template(
        "sitework", "company", "Sitework",
        "Construction, engineering, manufacturing, architecture and trades",
        "Set out like a drawing sheet, with your work as the plan.",
        _palettes(
            Blueprint="bg:#0c3c96 ink:#ffffff muted:#cbdaf7 soft:#0a3280 accent:#ffffff on_accent:#0c3c96",
            Tracing_paper="bg:#ffffff ink:#15202b muted:#53606d soft:#eef2f5 accent:#cf3d0c on_accent:#ffffff",
            Concrete="bg:#2c3033 ink:#f5f5f2 muted:#bfc3c5 soft:#383d41 accent:#ff8a3d on_accent:#241002",
        ),
        reasons=(
            ("work", "past project", "Sets your {} out like a drawing sheet."),
        ),
    ),
    Template(
        "index", "company", "Index",
        "Agencies, studios, consultancies and IT services with several offerings",
        "A large list of what you offer.",
        _palettes(
            Cobalt="bg:#ffffff ink:#0d0f1a muted:#5b5f6e soft:#eceefb accent:#2337ff on_accent:#ffffff",
            Moss="bg:#eef6dc ink:#14260f muted:#4d5f45 soft:#dcebc0 accent:#1f4a2b on_accent:#e5f7bd",
            Ember="bg:#ffffff ink:#1c0c05 muted:#6a5850 soft:#ffeae1 accent:#c23a0a on_accent:#ffffff",
        ),
        reasons=(
            ("services", "service", "Lists your {} in large type, so visitors find theirs at once."),
        ),
        needs=("services",),
        versatile=True,
    ),
    Template(
        "prospectus", "company", "Prospectus",
        "Law, finance, healthcare, education and other firms that trade on trust",
        "Calm and formal, with room to explain how you work.",
        _palettes(
            Bottle="bg:#ffffff ink:#0b2620 muted:#4f655f soft:#e6f0ec accent:#0e4b3f on_accent:#ffffff",
            Oxblood="bg:#ffffff ink:#2a0a12 muted:#6a4f55 soft:#f7e9ec accent:#6f1428 on_accent:#ffffff",
            Admiral="bg:#ffffff ink:#0c1830 muted:#525d73 soft:#e8edf7 accent:#1a3266 on_accent:#ffffff",
        ),
        reasons=(
            ("team", "person", "Calm and formal, with the people behind the firm introduced by name."),
            ("strengths", "reason", "Calm and formal, with your {} to choose the firm set out clearly."),
        ),
        versatile=True,
    ),
    Template(
        "launchpad", "company", "Launchpad",
        "Startups, software and apps, and companies with one clear promise",
        "Leads with one promise and a clear next step.",
        _palettes(
            Ice="bg:#dff1f7 ink:#06222e muted:#3d5a66 soft:#ffffff accent:#c4005a on_accent:#ffffff",
            Peach="bg:#ffe3d3 ink:#2a1108 muted:#6a4a3d soft:#ffffff accent:#4422c9 on_accent:#ffffff",
            Orbit="bg:#0d1b2a ink:#eef6ff muted:#a9bccf soft:#16293d accent:#ffd166 on_accent:#241a00",
        ),
        reasons=(
            ("stats", "figure", "Leads with your promise and backs it with {}."),
        ),
    ),
    Template(
        "landscape", "company", "Landscape",
        "Farms, travel, hospitality, wellness, charities and anything outdoors",
        "Opens on a wide landscape, with your story below.",
        _palettes(
            Morning="bg:#fff3e2 ink:#1d2a17 muted:#52604a soft:#dcebc8 accent:#2f6b2a on_accent:#ffffff "
                    "sky:#ffd9b0 sky2:#fff0d6 sun:#ff8a4c far:#a9c99a mid:#6fa365 near:#3f7a3c deep:#1f4a25",
            Coast="bg:#eef9fb ink:#062a38 muted:#40606c soft:#cfebf0 accent:#0a6178 on_accent:#ffffff "
                  "sky:#bfe6f2 sky2:#fff1dc sun:#ffb44c far:#8fcbd8 mid:#4a9fb5 near:#1f748c deep:#0a4457",
            Dusk="bg:#f8eaf3 ink:#2a1433 muted:#664f6e soft:#ecd3e6 accent:#7a2f7f on_accent:#ffffff "
                 "sky:#f7b5a8 sky2:#ffe0c2 sun:#fff1c9 far:#c792b8 mid:#93609a near:#5e3a75 deep:#35204f",
        ),
    ),
)


def for_kind(kind: Kind) -> list[Template]:
    return [template for template in TEMPLATES if template.kind == kind]


def get(template_id: str) -> Template:
    """Raises KeyError when there is no such template."""
    for template in TEMPLATES:
        if template.id == template_id:
            return template
    raise KeyError(template_id)
