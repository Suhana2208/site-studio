"""Reading files, and checking what was written against them."""

import zipfile

import docx
import pytest

from app import facts
from app.ingest import UnreadableFile, prepare_picture, read_file, tidy
from app.schema import Company, Portfolio, clean_url
from tests.conftest import SAMPLES


def text_of(path, name):
    return "\n".join(page.text for page in read_file(path, name).pages)


def test_reads_pdf_with_hidden_links():
    text = text_of(SAMPLES / "sample-resume.pdf", "cv.pdf")
    assert "Parcelwise Logistics" in text and "https://github.com/example-meera" in text


def test_reads_word_with_tables(tmp_path):
    document = docx.Document()
    document.add_heading("Asha Rao")
    table = document.add_table(1, 2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Nurse", "City Hospital"
    document.add_paragraph("Ten years on busy surgical wards in Pune.")
    document.save(tmp_path / "0")
    text = text_of(tmp_path / "0", "cv.docx")
    assert "Asha Rao" in text and "Nurse | City Hospital" in text


def test_reads_powerpoint(tmp_path):
    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    with zipfile.ZipFile(tmp_path / "0", "w") as archive:
        for number, words in ((1, "The first slide is about us"), (2, "The second slide is about prices")):
            archive.writestr(f"ppt/slides/slide{number}.xml", f'<x xmlns:a="{a}"><a:p><a:r><a:t>{words}</a:t></a:r></a:p></x>')
    assert [page.text for page in read_file(tmp_path / "0", "d.pptx").pages] == [
        "The first slide is about us", "The second slide is about prices"]


@pytest.mark.parametrize("name", ["broken.pdf", "broken.docx", "broken.pptx"])
def test_broken_files_are_explained(tmp_path, name):
    (tmp_path / "0").write_bytes(b"not really a document")
    with pytest.raises(UnreadableFile):
        read_file(tmp_path / "0", name)


def test_separates_figures_from_captions():
    assert tidy("420systems 38 millionlitres 91%of us") == "420 systems 38 million litres 91% of us"
    assert tidy("p95 10am 24x7 millionaire example.com/2019project") == "p95 10am 24x7 millionaire example.com/2019project"


def test_rejects_what_is_not_a_picture():
    assert prepare_picture(b"<svg onload=alert(1)>") is None


def test_unsafe_links_are_dropped():
    assert clean_url("javascript:alert(1)") == "" and clean_url("github.com/me") == "https://github.com/me"


SOURCE = """Asha Rao. asha@example.com, +91 98765 43210
EXPERIENCE
Head Nurse, City Hospital, 2015 - 2020
- Ran a ward of 40 beds with a team of 12 nurses who
worked in three shifts.
- Cut waiting time from 90 to 35 minutes.
Clinics handled 40 million records. We replace a failed joint free within five years."""


def test_invented_contacts_and_figures_are_removed():
    site = Portfolio(name="Asha", email="fake@example.com", phone="+1 555 000 9999", links=[{"label": "X", "url": "https://x.com/fake"}],
                     stats=[{"value": "40M", "label": "Records Handled"}, {"value": "99%", "label": "happy"}, {"value": "40K", "label": "x"}])
    checked = facts.remove_unsupported(site, SOURCE)
    assert (checked.email, checked.phone, checked.links) == ("asha@example.com", "+91 98765 43210", [])
    assert [(s.value, s.label) for s in checked.stats] == [("40 million", "records handled")]


def test_contacts_the_owner_removed_stay_removed():
    checked = facts.remove_unsupported(Portfolio(name="Asha"), SOURCE, fill_contacts=False)
    assert (checked.email, checked.phone) == ("", "")


def test_invented_quotes_are_removed():
    site = Company(testimonials=[{"quote": "Best company ever, truly wonderful people.", "name": "Nobody"}])
    assert facts.remove_unsupported(site, SOURCE).testimonials == []


def test_missing_points_are_restored():
    site = Portfolio(experience=[{"role": "Head Nurse", "organization": "City Hospital", "highlights": ["Ran a ward."]}])
    assert facts.restore_points(site, SOURCE).experience[0].highlights == [
        "Ran a ward of 40 beds with a team of 12 nurses who worked in three shifts.",
        "Cut waiting time from 90 to 35 minutes.",
    ]


def test_filler_goes_and_facts_stay():
    text = "I ran a ward of 40 beds. I am committed to delivering excellence for every client. I cut waiting time, ensuring total satisfaction."
    assert facts.drop_filler(text, SOURCE) == "I ran a ward of 40 beds. I cut waiting time."


def test_doubtful_numbers_names_and_promises_are_flagged():
    site = {"about": "I led 77 people.", "experience": [{"organization": "Lake Clinic"}],
            "services": [{"description": "We offer a free ward visit."}, {"description": "We replace any failed joint free."}]}
    assert {doubt["path"] for doubt in facts.find_doubts(site, SOURCE)} == {"about", "experience.0.organization", "services.0.description"}


@pytest.mark.parametrize("name, expected", [
    ("MEERA KRISHNAN", "Meera Krishnan"), ("VERMA LLP", "Verma LLP"), ("BRIGHT IT PVT LTD", "Bright IT Pvt Ltd"), ("NASA", "NASA"),
])
def test_shouted_names_are_calmed(name, expected):
    assert facts.readable_name(name, "") == expected
