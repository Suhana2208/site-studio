"""Every template, in every colour set, with full, minimal and hostile content."""

import re

import pytest

from app import catalog, render
from app.schema import CONTENT

LOOKS = [pytest.param(t, p.name, id=f"{t.id}-{p.name}") for t in catalog.TEMPLATES for p in t.palettes]
ATTACK = '"><script>alert(1)</script>'


def test_there_are_six_of_each():
    assert [len(catalog.for_kind(kind)) for kind in ("portfolio", "company")] == [6, 6]


def poisoned(value):
    if isinstance(value, dict):
        return {key: poisoned(child) for key, child in value.items()}
    if isinstance(value, list):
        return [poisoned(child) for child in value]
    return value if str(value).startswith("https://") else ATTACK


@pytest.mark.parametrize("template, palette", LOOKS)
def test_renders(template, palette):
    site = render.sample(template.kind)
    pictures = render.Pictures("face.jpg", "logo.png", ["a.jpg", "b.jpg"])
    page = render.render(template, palette, site, pictures, chat_url="/s/x/chat")
    assert site.name in page and 'src="/chat.js"' in page
    assert "chat.js" not in render.render(template, palette, site)

    bare = CONTENT[template.kind](name="Jo")
    page = render.render(template, palette, bare, show_ask=False)
    assert "Jo" in page and "data-ask" not in re.sub(r"<style>.*?</style>", "", page, flags=re.S)

    hostile = CONTENT[template.kind].model_validate(poisoned(site.model_dump()))
    page = render.render(template, palette, hostile, pictures, chat_url="/s/x/chat")
    assert "<script>alert" not in page and page.count("<script") == 1


def luminance(color):
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


@pytest.mark.parametrize("template, palette", LOOKS)
def test_colours_are_readable(template, palette):
    c = template.palette(palette).colors
    pairs = [(c["ink"], c["bg"]), (c["muted"], c["bg"]), (c["on_accent"], c["accent"]), (c.get("on_soft", c["ink"]), c["soft"])]
    if "disc" in c:
        pairs.append((c["ink"], c["disc"]))
    for text, back in pairs:
        high, low = sorted((luminance(text), luminance(back)), reverse=True)
        assert (high + 0.05) / (low + 0.05) >= 4.5, (text, back)


def test_templates_do_not_override_palettes():
    names = "|".join(("bg", "ink", "muted", "soft", "on-soft", "accent", "on-accent"))
    for path in (render.config.APP / "templates").glob("*/*.html"):
        assert not re.search(rf":root\s*{{[^}}]*--(?:{names}):", path.read_text(encoding="utf-8")), path.name
