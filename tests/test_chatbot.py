"""Splitting documents, finding passages and building the answer."""

from app import rag, render
from app.ingest import Page, read_file
from tests.conftest import SAMPLES


def test_each_job_gets_its_own_passage():
    pages = read_file(SAMPLES / "sample-resume.pdf", "cv.pdf").pages
    assert not [p for p in rag.chunk_pages(pages) if "Parcelwise" in p.text and "Tarang" in p.text]


def test_a_long_entry_keeps_its_title():
    points = "\n".join(f"- Did important thing number {n} on the ward, with\nplanning and patience over months." for n in range(12))
    chunks = rag.chunk_pages([Page("cv", None, f"Asha\nEXPERIENCE\nHead Nurse, City Hospital, 2015\n{points}\nStaff Nurse, Lake Clinic, 2010\n- Beds.")])
    ward = [c.text for c in chunks if "important thing" in c.text]
    assert len(ward) > 1 and all(text.startswith("Head Nurse") and "Lake Clinic" not in text for text in ward)


def index(tmp_path, site=None):
    pages = read_file(SAMPLES / "sample-resume.pdf", "cv.pdf").pages
    rag.index_site(tmp_path / "i.sqlite", pages, site or render.sample("portfolio"))
    return tmp_path / "i.sqlite"


def test_finds_passages_by_words_alone(tmp_path):
    assert "Kafka" in rag.search(index(tmp_path), ["Kafka pipeline"], 5)[0].text


def test_finds_passages_by_meaning(tmp_path, monkeypatch):
    # A stand-in embedder that knows only that college and university are about studying.
    def embed(texts, purpose):
        return [[1.0, 0.0] if any(w in t.lower() for w in ("college", "b.tech")) else [0.0, 1.0] for t in texts]

    monkeypatch.setattr(rag, "embed", embed)
    assert "B.Tech" in rag.search(index(tmp_path), ["college"], 5)[0].text


def test_removed_contacts_never_reach_the_index(tmp_path):
    site = render.sample("portfolio").model_copy(update={"email": "", "phone": ""})
    text = "\n".join(p.text for p in rag.search(index(tmp_path, site), ["contact email phone Bengaluru"], 50))
    assert "55500" not in text and "meera.krishnan@" not in text and "[not public]" in text


def test_best_passage_sits_next_to_the_question(tmp_path, model):
    pieces, passages = rag.answer(model, index(tmp_path), render.sample("portfolio"), "Where did she use Kafka?", [])
    "".join(pieces)
    places = [model.prompts[-1].rindex(p.text) for p in passages]
    assert places == sorted(places, reverse=True)


def test_follow_ups_are_searched_with_the_question_before(tmp_path, model):
    history = [{"role": "user", "content": "Tell me about the kolam project"}, {"role": "assistant", "content": "It draws."}]
    _, passages = rag.answer(model, index(tmp_path), render.sample("portfolio"), "What was it built with?", history)
    assert any("kolam" in p.text.lower() for p in passages)


def test_the_model_is_told_when_there_are_no_prices(tmp_path, model):
    for question, warned in (("How much does it cost?", True), ("Does she know Go?", False)):
        list(rag.answer(model, index(tmp_path), render.sample("portfolio"), question, [])[0])
        assert ("no prices" in model.prompts[-1]) == warned


def test_greetings_need_no_model(tmp_path):
    pieces, passages = rag.answer(None, tmp_path / "none", render.sample("portfolio"), "Hello!", [])
    assert "Meera Krishnan" in "".join(pieces) and passages == []
