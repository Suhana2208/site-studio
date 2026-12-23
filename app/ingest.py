"""Read uploaded documents into text, links and pictures."""

import hashlib
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import pypdf
from docx import Document as WordDocument
from docx.oxml.ns import qn
from docx.table import Table
from lxml import etree
from PIL import Image, ImageOps

SUPPORTED = (".pdf", ".docx", ".pptx", ".txt", ".md")
_MAX_UNZIPPED = 300 * 1024 * 1024
_DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_LIGATURES = str.maketrans({
    "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl",
    "\u00a0": " ", "\u200b": "", "\u00ad": "", "\ufeff": "",
})


class UnreadableFile(Exception):
    """The message is shown to the user."""


@dataclass
class Page:
    source: str
    number: int | None
    text: str


@dataclass
class Picture:
    data: bytes
    width: int
    height: int
    extension: str

    @property
    def name(self) -> str:
        return hashlib.sha1(self.data).hexdigest()[:16] + self.extension


@dataclass
class ReadResult:
    pages: list[Page] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    pictures: list[Picture] = field(default_factory=list)


def read_file(path: Path, name: str) -> ReadResult:
    """Read one document. `name` is the file's original name, used in messages and citations."""
    extension = Path(name).suffix.lower()
    readers = {".pdf": _read_pdf, ".docx": _read_word, ".pptx": _read_slides}
    if extension not in SUPPORTED:
        raise UnreadableFile(f"{name} isn't a supported type. Use PDF, Word, PowerPoint or text files.")
    try:
        result = readers.get(extension, _read_text)(path, name)
    except UnreadableFile:
        raise
    except Exception as error:
        raise UnreadableFile(f"{name} couldn't be opened. The file may be damaged.") from error

    for page in result.pages:
        page.text = tidy(page.text)
    result.pages = [page for page in result.pages if page.text]
    if sum(len(page.text) for page in result.pages) < 40:
        raise UnreadableFile(
            f"{name} has no readable text. It may be a scan or a picture. "
            "Upload a version with selectable text, or paste the text into the notes."
        )
    result.links = list(dict.fromkeys(result.links))
    if result.links:
        # Résumés often hide the address behind a word like "GitHub"; keep it with the text.
        result.pages[-1].text += "\n\nLinks in this document:\n" + "\n".join(result.links)
    result.pictures = list({picture.name: picture for picture in result.pictures}.values())
    return result


# Large figures in a PDF often arrive joined to their captions: "420systems", "38 millionlitres".
_GLUED = re.compile(
    r"(?<!\S)(\d[\d,.]*(?:%(?=[^\W\d_])|(?=[^\W\d_]{4})))|\b(thousand|lakh|million|crore|billion)(?!aire)(?=[a-z]{4})"
)


def tidy(text: str) -> str:
    """Undo the usual damage of text extraction without touching the wording."""
    text = text.translate(_LIGATURES).replace("\r\n", "\n").replace("\r", "\n")
    lines = []
    for line in text.split("\n"):
        line = re.sub(r"[ \t]+", " ", line).strip()
        # PDFs often map the bullet to a control character.
        line = re.sub(r"^[•●▪■◦‣·–\uf0b7*\x7f\x95]\s*(?=\S)", "- ", line)
        line = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", line)
        line = _GLUED.sub(r"\g<0> ", line)
        # Letter-spaced headings: "E X P E R I E N C E"
        if re.fullmatch(r"(?:[A-Z&] ){3,}[A-Z]", line):
            line = line.replace(" ", "")
        lines.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def prepare_picture(data: bytes, max_side: int = 1600) -> Picture | None:
    """Re-encode a picture for the web, or return None if it isn't one we can read."""
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except Exception:
        return None
    image = ImageOps.exif_transpose(image)  # phone photos are often stored sideways
    image.thumbnail((max_side, max_side))
    output = io.BytesIO()
    transparent = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
    if transparent:
        image.convert("RGBA").save(output, "PNG", optimize=True)
    else:
        image.convert("RGB").save(output, "JPEG", quality=84, optimize=True)
    return Picture(output.getvalue(), image.width, image.height, ".png" if transparent else ".jpg")


def _read_pdf(path: Path, name: str) -> ReadResult:
    reader = pypdf.PdfReader(path)
    if reader.is_encrypted and not reader.decrypt(""):
        raise UnreadableFile(f"{name} is password-protected. Remove the password and upload it again.")
    result = ReadResult()
    for number, page in enumerate(reader.pages, 1):
        result.pages.append(Page(name, number, page.extract_text() or ""))
        for annotation in page.get("/Annots") or []:
            action = annotation.get_object().get("/A")
            uri = action and action.get_object().get("/URI")
            if uri and str(uri).lower().startswith("http"):
                result.links.append(str(uri))
        try:
            for image in page.images:
                if picture := prepare_picture(image.data):
                    result.pictures.append(picture)
        except Exception:
            continue  # An unusual image encoding shouldn't lose the page's text.
    return result


def _open_zip(path: Path, name: str) -> zipfile.ZipFile:
    archive = zipfile.ZipFile(path)
    if sum(item.file_size for item in archive.infolist()) > _MAX_UNZIPPED:
        raise UnreadableFile(f"{name} is too large once unpacked.")
    return archive


def _zip_pictures(archive: zipfile.ZipFile, folder: str) -> list[Picture]:
    pictures = (
        prepare_picture(archive.read(item))
        for item in archive.namelist()
        if item.startswith(folder) and item.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
    )
    return [picture for picture in pictures if picture]


def _read_word(path: Path, name: str) -> ReadResult:
    with _open_zip(path, name) as archive:
        pictures = _zip_pictures(archive, "word/media/")
    document = WordDocument(str(path))
    lines = [p.text for section in document.sections for p in section.header.paragraphs if p.text.strip()]
    for block in document.iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                cells = dict.fromkeys(cell.text.strip() for cell in row.cells)
                lines.append(" | ".join(cell for cell in cells if cell))
        elif block.style is not None and block.style.name.startswith(("Heading", "Title")):
            lines += ["", f"# {block.text}"]
        elif block.style is not None and block.style.name.startswith("List"):
            lines.append(f"- {block.text}")
        else:
            lines.append(block.text)
    # Designed templates put columns in text boxes, which the paragraphs above leave out.
    boxes = dict.fromkeys(
        "\n".join(
            "".join(run.text or "" for run in paragraph.iter(qn("w:t")))
            for paragraph in box.iter(qn("w:p"))
        )
        for box in document.element.body.iter(qn("w:txbxContent"))
    )
    lines += [text for box in boxes if box.strip() for text in ("", box)]
    links = [
        rel.target_ref for rel in document.part.rels.values()
        if rel.reltype.endswith("/hyperlink") and rel.target_ref.lower().startswith("http")
    ]
    return ReadResult([Page(name, None, "\n".join(lines))], links, pictures)


def _read_slides(path: Path, name: str) -> ReadResult:
    result = ReadResult()
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    with _open_zip(path, name) as archive:
        slides = sorted(
            (int(match[1]), match[0])
            for item in archive.namelist()
            if (match := re.fullmatch(r"ppt/slides/slide(\d+)\.xml", item))
        )
        for number, item in slides:
            root = etree.fromstring(archive.read(item), parser)
            paragraphs = (
                "".join(run.text or "" for run in paragraph.iter(f"{_DRAWING}t"))
                for paragraph in root.iter(f"{_DRAWING}p")
            )
            result.pages.append(Page(name, number, "\n".join(paragraphs)))
        result.pictures = _zip_pictures(archive, "ppt/media/")
    return result


def _read_text(path: Path, name: str) -> ReadResult:
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    return ReadResult([Page(name, None, text)])
