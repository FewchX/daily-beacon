"""Tests for the PDF documents (weekly/pdf) and their API. No Gemini key needed."""
import sys

import pytest
from fastapi.testclient import TestClient

from app import config
from app.documents import DocumentStore, _Line, split_into_chunks
from app.main import app

sys.path.insert(0, str(config.PROJECT_DIR / "weekly"))
from build_pdfs import SRC, parse  # noqa: E402


@pytest.fixture(scope="module")
def store():
    return DocumentStore.from_folder(config.DOCUMENTS_DIR)


@pytest.fixture(scope="module")
def client():
    config.GEMINI_API_KEY = ""
    with TestClient(app) as c:
        yield c


def plain(text: str) -> str:
    return text.replace("’", "'").replace("‘", "'")


def test_ten_weekly_issues(store):
    assert [d.id for d in store.documents] == [f"weekly_{n:02d}" for n in range(1, 11)]
    for d in store.documents:
        assert d.title.startswith("The Beacon Weekly No. ") and d.pages >= 2
        assert d.subject.startswith("Weekly digest")


def test_every_story_is_one_passage(store):
    """Each headline in weekly/src becomes the heading of exactly one passage of its PDF."""
    for path in sorted(SRC.glob("issue-*.txt")):
        issue = parse(path)
        doc = store.by_id[f"weekly_{issue.number:02d}"]
        headings = [plain(c.heading) for c in doc.chunks]
        for story in issue.stories:
            assert headings.count(plain(story.headline)) == 1, (doc.id, story.headline)
        assert {"The Beacon Weekly.", "Numbers of the week", "Coming up"} <= set(headings)
        assert len(doc.chunks) == len(issue.stories) + 3


def test_passages_hold_the_story_text_without_page_footers(store):
    chunk = next(c for c in store.chunks.values() if "Callum Price for a club record" in c.heading)
    assert chunk.document == "weekly_01" and chunk.page == 1
    assert "Emily Clarke" in chunk.text and "youth academy" in chunk.text
    assert all("Page 1 of" not in c.text and "Page 2 of" not in c.text for c in store.chunks.values())
    assert all(25 <= c.words <= 350 for c in store.chunks.values())


def test_long_text_without_headings_is_split_with_overlap():
    words = [f"w{i}" for i in range(800)]
    lines = [_Line(1, 1, " ".join(words[i:i + 10]), 10.0) for i in range(0, 800, 10)]
    chunks = split_into_chunks("doc", lines)
    assert len(chunks) == 3
    assert all(c.words <= 350 + 13 for c in chunks)  # window + heading taken from the first words
    assert "w300" in chunks[0].text and "w300" in chunks[1].text  # 50-word overlap


def test_heading_without_text_joins_the_next_section():
    lines = [_Line(1, 1, "Big Title Here", 20.0), _Line(1, 2, "Sub heading line", 16.0),
             *[_Line(1, 3, "body text " * 8, 10.0) for _ in range(4)]]
    chunks = split_into_chunks("doc", lines)
    assert len(chunks) == 1 and chunks[0].heading == "Big Title Here"
    assert "Sub heading line" in chunks[0].text


def test_search(store):
    hits = store.search("hamstring")
    assert [(h["document"], h["page"]) for h in hits] == [("weekly_10", 1)]
    assert "Price" in hits[0]["heading"] and hits[0]["url"] == "/api/documents/weekly_10/pdf#page=1"
    assert {h["document"] for h in store.search("Megan Ross")} >= {"weekly_03", "weekly_05", "weekly_09"}
    assert store.search("x") == []


@pytest.mark.parametrize("answer, expected", [
    ("Rovers paid £250,000 [weekly_01 p.1].", [("weekly_01", 1)]),
    ("See [weekly_01, page 2] and [WEEKLY_03 p1].", [("weekly_01", 2), ("weekly_03", 1)]),
    ("Twice [weekly_01 p.1] [weekly_01 p.1].", [("weekly_01", 1)]),
    ("Unknown [weekly_99 p.1], no such page [weekly_01 p.7], on page 2.", []),
])
def test_citations(store, answer, expected):
    assert [(d["document"], d["page"]) for d in store.cited(answer, [])] == expected


# ------------------------------------------------------------------ API

def test_documents_api(client):
    docs = client.get("/api/documents").json()
    assert len(docs) == 10
    assert docs[0]["url"] == "/api/documents/weekly_01/pdf" and docs[0]["passages"] == 10
    health = client.get("/api/health").json()
    assert health["documents"] == 10 and health["passages"] == 101


def test_pdf_download(client):
    r = client.get("/api/documents/weekly_03/pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and "inline" in r.headers["content-disposition"]


@pytest.mark.parametrize("doc_id", ["weekly_99", "..%2Fbackend%2F.env.example", "weekly_01.pdf"])
def test_unknown_pdf_is_404(client, doc_id):
    assert client.get(f"/api/documents/{doc_id}/pdf").status_code == 404


def test_search_api(client):
    hits = client.get("/api/documents/search", params={"q": "seahorse"}).json()
    assert {h["document"] for h in hits} == {"weekly_05"}  # the story and the numbers of the week
    assert "seahorse" in hits[0]["heading"]
    assert client.get("/api/documents/search", params={"q": "a"}).status_code == 422
