"""Check written content against the source documents.

Contact details, figures and quotes that the documents don't contain are removed. Names and
numbers in the prose are kept but flagged, because a summary may state them in its own way.
"""

import re
from collections.abc import Iterator
from typing import Any

from app.schema import Link, Model, clean_url

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<![\w/.,-])\+?\(?\d(?:(?:[ .-]|\)[ -]?| ?\()?\d){8,14}(?![\w,])")
_YEARS = re.compile(r"\b(?:19|20)\d\d\D{1,3}(?:19|20)\d\d\b")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
# A number and the word or letter that scales it, such as "40 million" or "40M"
_FIGURE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)(?:\s?(k|mn?|bn?|cr|l|thousand|lakhs?|million|crores?|billion)\b)?", re.I
)
_NAMED = {  # list -> field that must be a name from the documents
    "experience": "organization", "projects": "name", "education": "institution",
    "work": "name", "team": "name",
}


# Words that carry no claim of their own, so finding them in the documents proves nothing.
_COMMON = set(
    "a about all also am an and any are as at be been being both but by can could did do does down each enjoy "
    "enjoys every for free from had has have he her here his how i if in include includes including into is it "
    "its like make makes me more most my no not of on one or our out over own play playing provide provides "
    "she so some such than that the their them then there these they this those through time to up us use "
    "used using very was we were what when where which while who will with work worked working would year "
    "years you your".split()
)
_ENDINGS = ("ments", "ment", "ings", "ing", "ions", "ion", "ers", "er", "ies", "ied", "ed", "es", "ly", "s", "y", "e")
# The start of an add-on such as ", ensuring that every customer is happy"
_ADD_ON = re.compile(r",\s+(?=(?:and\s+)?(?:\w+ly\s+)?(?:(?!during|including)\w+ing|known|which|where|who|as)\b)")

# Host -> (label, shape of the path of a person's or company's own page)
_PROFILES = {
    "github.com": ("GitHub", r"[^/]+"), "gitlab.com": ("GitLab", r"[^/]+"),
    "linkedin.com": ("LinkedIn", r"(in|company)/[^/]+"), "behance.net": ("Behance", r"[^/]+"),
    "dribbble.com": ("Dribbble", r"[^/]+"), "medium.com": ("Medium", r"@[^/]+"),
    "x.com": ("X", r"[^/]+"), "twitter.com": ("X", r"[^/]+"), "kaggle.com": ("Kaggle", r"[^/]+"),
    "leetcode.com": ("LeetCode", r"(u/)?[^/]+"), "instagram.com": ("Instagram", r"[^/]+"),
    "facebook.com": ("Facebook", r"[^/]+"), "youtube.com": ("YouTube", r"(@|c/|channel/)[^/]+"),
    "orcid.org": ("ORCID", r"[\dX-]+"),
}


def _split_url(url: str) -> tuple[str, str]:
    host, _, path = _url_key(url).partition("/")
    return host.removeprefix("in.").removeprefix("m."), path.split("?")[0]


def label_link(url: str, label: str = "") -> Link:
    host, _ = _split_url(url)
    known = _PROFILES.get(host)
    return Link(label=known[0] if known else label or host, url=url)


def profile_links(text: str) -> list[Link]:
    """Links in the text that are someone's own profile page, not a repository or a post."""
    found = []
    hosts = "|".join(map(re.escape, _PROFILES))
    for match in re.findall(rf"(?:https?://)?(?:[\w-]+\.)?(?:{hosts})/[^\s|,;)\]]+", text, re.I):
        host, path = _split_url(match)
        if host in _PROFILES and re.fullmatch(_PROFILES[host][1], path) and clean_url(match):
            found.append(label_link(match))
    return found


def merge_links(*groups: list[Link]) -> list[Link]:
    merged = {_url_key(link.url): link for group in reversed(groups) for link in reversed(group) if link.url}
    return list(reversed(merged.values()))[:6]


def emails(text: str) -> list[str]:
    return [match.rstrip(".") for match in _EMAIL.findall(text)]


def phones(text: str) -> list[str]:
    return [match for match in _PHONE.findall(text) if not _YEARS.search(match)]


def phone_key(value: str) -> str:
    """The last nine digits, so +91 and 0 prefixes don't matter."""
    return re.sub(r"\D", "", value)[-9:]


def hide_private_contacts(text: str, public: Model) -> str:
    """Remove email addresses and phone numbers that the site itself doesn't show."""
    email, phone = getattr(public, "email", "").lower(), phone_key(getattr(public, "phone", ""))
    text = _EMAIL.sub(lambda m: m[0] if m[0].lower().rstrip(".") == email else "[not public]", text)
    return _PHONE.sub(
        lambda m: m[0] if _YEARS.search(m[0]) or phone_key(m[0]) == phone else "[not public]", text
    )


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def _plain(number: str) -> str:
    """1,200 and 1200 are the same figure, and so are 10 and 10.0."""
    number = number.replace(",", "")
    return number.rstrip("0").rstrip(".") if "." in number else number


def _numbers(text: str) -> set[str]:
    return {_plain(match) for match in _NUMBER.findall(text)}


def _scale(word: str | None) -> str:
    short = {"k": "t", "m": "m", "b": "b", "c": "c", "l": "l", "t": "t"}
    return short[word[0].lower()] if word else ""


def _as_written(value: str, source: str) -> str:
    """A figure the way the documents write it ("40 million" for "40M"), or "" if they don't."""
    written = list(_FIGURE.finditer(source))
    result, last = "", 0
    for match in _FIGURE.finditer(value):
        same = [m for m in written if _plain(m[1]) == _plain(match[1])]
        exact = [m for m in same if _scale(m[2]) == _scale(match[2])]
        if not (exact or same and not match[2]):
            return ""
        result += value[last : match.start()] + (exact or same)[0][0].rstrip(",")
        last = match.end()
    return result + value[last:] if last else ""


def _tidy_stat(value: str, label: str, source: str) -> dict[str, str]:
    """"420 systems" and "systems installed" -> "420" and "systems installed"."""
    match = re.fullmatch(
        r"(.*\d\S*(?:\s(?:thousand|lakhs?|million|crores?|billion))?)"
        r"\s+((?!thousand|lakh|million|crore|billion)[a-z]{4,}.*)", value, re.I
    )
    if match:
        value, noun = match[1], match[2]
        if noun.lower() not in label.lower():
            whole = f"{noun} {label}"
            label = whole if _words(whole) in _words(source) else noun
    return {"value": value, "label": lower_case(label, source)}


def lower_case(label: str, source: str) -> str:
    """Undo Title Case, but keep a capital on words the documents never write without one."""
    written = set(re.findall(r"\w+", source))

    def fix(match: re.Match) -> str:
        word = match[0]
        name = word in written and word.lower() not in written
        return word if name or not word.istitle() else word.lower()

    return re.sub(r"\w+", fix, label)


def _url_key(url: str) -> str:
    return re.sub(r"^https?://(www\.)?|/+$", "", url.lower())


def _texts(value: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _texts(child, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _texts(child, f"{path}.{index}")
    elif isinstance(value, str) and value:
        yield path, value


def unsupported_numbers(text: str, source: str) -> list[str]:
    known = _numbers(source)
    found = dict.fromkeys(match.rstrip(",") for match in _NUMBER.findall(text))
    return [number for number in found if _plain(number) not in known]


def sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.!?])\s+(?=[A-Z\"'“‘(])", text.strip())


def _stem(word: str) -> str:
    for ending in _ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            word = word.removesuffix(ending)
            break
    return word[:-1] if len(word) > 3 and word[-1] == word[-2] else word


def _claims(text: str) -> list[str]:
    return [_stem(word) for word in re.findall(r"[^\W_]+", text.lower()) if word not in _COMMON]


def drop_filler(text: str, source: str, name: str = "") -> str:
    """Remove sentences the documents don't back up, such as "We are committed to excellence".

    A sentence stays when nearly half of its meaningful words are in the documents, in any form.
    That lets rewording through. A sentence made of praise shares almost no words with them.
    The owner's own name is in every document, so it doesn't count. Contact details go too: the
    site shows them in one place, where the owner can take them off.
    """
    known, own = set(_claims(source)), set(_claims(name))

    def backed(part: str) -> bool:
        claims = [claim for claim in _claims(part) if claim not in own]
        return not claims or sum(claim in known for claim in claims) >= 0.45 * len(claims)

    paragraphs = []
    for paragraph in re.split(r"\n\s*\n", text):
        kept = []
        for sentence in sentences(paragraph):
            if emails(sentence) or phones(sentence):
                continue
            parts = _ADD_ON.split(sentence)
            while len(parts) > 1 and not backed(parts[-1]):
                parts.pop()
            shorter = ", ".join(parts)
            if backed(parts[0]):
                kept.append(shorter if shorter == sentence else shorter.rstrip(".") + ".")
        paragraphs.append(" ".join(kept))
    return "\n\n".join(filter(None, paragraphs))


def _quoted(quote: str, source_words: str) -> bool:
    """True when nearly all of the quote's four-word runs are in the source."""
    words = _words(quote).split()
    runs = [" ".join(words[i : i + 4]) for i in range(max(1, len(words) - 3))]
    return sum(run in source_words for run in runs) >= 0.8 * len(runs)


def remove_unsupported(content: Model, source: str, fill_contacts: bool = True) -> Model:
    """Drop invented contact details, figures and quotes.

    `fill_contacts` reads a missing email or phone from the documents. Leave it off once the site
    exists: the owner may have taken them down on purpose.
    """
    data = content.model_dump()
    squeezed = re.sub(r"\s+", "", source.lower())

    if "email" in data:
        known = emails(source)
        if data["email"].lower() not in (email.lower() for email in known):
            data["email"] = known[0] if known and fill_contacts else ""
        numbers = phones(source)
        if phone_key(data["phone"]) not in map(phone_key, numbers):
            data["phone"] = numbers[0] if numbers and fill_contacts else ""
        data["links"] = [link for link in data["links"] if _url_key(link["url"]) in squeezed]
    for project in data.get("projects", []):
        if project["url"] and _url_key(project["url"]) not in squeezed:
            project["url"] = ""
    if "stats" in data:
        data["stats"] = [
            _tidy_stat(value, stat["label"], source)
            for stat in data["stats"] if (value := _as_written(stat["value"], source))
        ]
    if "testimonials" in data:
        words = _words(source)
        data["testimonials"] = [t for t in data["testimonials"] if _quoted(t["quote"], words)]
    return type(content).model_validate(data)


_CAPITALS = {"LLP", "LLC", "PLC", "IT", "AI", "UK", "US", "USA", "UAE", "II", "III", "IV", "R&D", "HR"}
_SHORT_FORMS = {"LTD": "Ltd", "PVT": "Pvt", "INC": "Inc", "CO": "Co", "MR": "Mr", "MS": "Ms", "MRS": "Mrs", "DR": "Dr"}


def _bulleted_lists(source: str) -> list[tuple[str, list[str]]]:
    """(the lines just above it, its points) for every bulleted list in the documents."""
    lists: list[tuple[str, list[str]]] = []
    above: list[str] = []
    points: list[str] = []
    for line in [*source.split("\n"), "End"]:
        if line.startswith("- "):
            points.append(line[2:])
        elif points and line[:1].islower():  # the rest of a point that wrapped onto a second line
            points[-1] += " " + line
        elif line:
            if points:
                lists.append((f" {_words(' '.join(above[-3:]))} ", points))
                above, points = [], []
            above.append(line)
    return lists


def restore_points(content: Model, source: str) -> Model:
    """Give a job back the points a model left out, in the owner's own words."""
    data = content.model_dump()
    lists = _bulleted_lists(source)
    for job in data.get("experience", []):
        role, organization = _words(job["role"]), _words(job["organization"])
        listed = [points for above, points in lists if f" {role} " in above and f" {organization} " in above]
        if len(listed) == 1 and len(listed[0]) > len(job["highlights"]):
            job["highlights"] = listed[0]
    return type(content).model_validate(data)


def readable_name(name: str, source: str) -> str:
    """MEERA KRISHNAN -> Meera Krishnan, but VERMA LLP -> Verma LLP."""
    shouted = name.isupper() and " " in name
    written = set(re.findall(r"\w+", source))

    def fix(match: re.Match) -> str:
        word = match[0]
        if not word.isupper() or len(word) < 2 or not (shouted or word.capitalize() in written):
            return word
        if word in _SHORT_FORMS:
            return _SHORT_FORMS[word]
        initials = word in _CAPITALS or not re.search("[AEIOUY]", word)
        return word if initials else word.capitalize()

    return re.sub(r"[^\W\d_]+", fix, name)


# Words a customer could hold the owner to
_PROMISE = re.compile(r"\b(free|guarantee[ds]?|refunds?|discounts?|cheapest|24/7|lifetime)\b", re.I)


def _unbacked_promise(text: str, source: str) -> str:
    """A promise in the text that no sentence of the documents makes about the same thing, or ""."""
    said = sentences(source.replace("\n", " "))
    for sentence in sentences(text):
        for promise in {match.lower() for match in _PROMISE.findall(sentence)}:
            claims = set(_claims(sentence)) - {_stem(promise)}
            backing = [set(_claims(s)) for s in said if re.search(rf"\b{re.escape(promise)}\b", s, re.I)]
            if not any(len(claims & words) >= min(2, len(claims)) for words in backing):
                return promise
    return ""


def find_doubts(content: dict, source: str) -> list[dict[str, str]]:
    """Names and numbers the owner should look at, with the path of the field they are in."""
    words = _words(source)
    doubts = []
    for path, text in _texts(content):
        parts = path.split(".")
        if parts[0] in ("email", "phone", "links") or parts[-1] == "url":
            continue
        if _NAMED.get(parts[0]) == parts[-1] and _words(text) not in words:
            doubts.append({"path": path, "text": text, "reason": "This name isn't in your files."})
        if promise := _unbacked_promise(text, source):
            doubts.append({"path": path, "text": text, "reason": f'Your files don\'t say "{promise}" about this.'})
        for number in unsupported_numbers(text, source):
            doubts.append({"path": path, "text": text, "reason": f"{number} isn't in your files."})
    return doubts
