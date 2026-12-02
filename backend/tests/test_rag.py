"""RAG tests with a fake LLM, so they need no Gemini key and no internet."""
import json
import re
import zlib

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import config
from app.documents import DocumentStore
from app.knowledge import NewsGraph
from app.llm import LLMRateLimit
from app.main import app
from app.rag import EMBED_BATCH, RagService, describe_ontology, extract_sparql
from app.reasoning import load_graphs
from app.sparql import SparqlRunner, load_examples

BREAKING = "```sparql\nSELECT ?news ?title WHERE { ?news a :BreakingNews ; :title ?title }\n```"


def bag_of_words(text: str) -> list[float]:
    vec = np.zeros(512)
    for word in re.findall(r"[a-z]+", text.lower()):
        if len(word) > 3:
            vec[zlib.crc32(word.encode()) % 512] += 1
    return vec.tolist()


class FakeLLM:
    model = "fake-model"
    embedding_model = "fake-embedding"

    def __init__(self, sparql_replies=(), error=None):
        self.sparql_replies = list(sparql_replies)
        self.error = error
        self.generated = 0
        self.embedded: list[tuple[str, int]] = []

    def generate(self, system, prompt, temperature=0.0):
        if self.error:
            raise self.error
        self.generated += 1
        if system.startswith("You translate"):
            return self.sparql_replies.pop(0) if self.sparql_replies else "NONE"
        self.last_prompt = prompt
        ids = list(dict.fromkeys(re.findall(r"news_\d{3}", prompt)))[:3]
        pages = list(dict.fromkeys(re.findall(r"\[(weekly_\d{2} p\.\d+)\]", prompt)))[:1]
        return ("**Answer** from " + " ".join(f"[{i}]" for i in ids + pages)
                + " and an invented [news_999] [weekly_99 p.1].")

    def embed(self, texts, task):
        self.embedded.append((task, len(texts)))
        return [bag_of_words(t) for t in texts]

    def embedded_totals(self) -> list[tuple[str, int]]:
        """[(task, texts)] with the batches of one task added up."""
        tasks = list(dict.fromkeys(t for t, _ in self.embedded))
        return [(t, sum(n for task, n in self.embedded if task == t)) for t in tasks]


@pytest.fixture(scope="module")
def parts():
    kg = NewsGraph(*load_graphs())
    runner = SparqlRunner(kg.g, max_rows=200, timeout=10)
    runner.start()
    yield kg, runner, load_examples(config.SPARQL_EXAMPLES_FILE), DocumentStore.from_folder(config.DOCUMENTS_DIR)
    runner.stop()


DOCUMENTS = 40 + 101  # stories + PDF passages in the embedding index


@pytest.fixture
def make_rag(parts, tmp_path):
    kg, runner, examples, docs = parts

    def make(llm):
        return RagService(kg, runner, examples, llm, documents=docs,
                          embeddings_file=tmp_path / "embeddings.json", top_k=6)
    return make


def test_schema_description_comes_from_the_ontology(parts):
    text = describe_ontology(parts[0])
    assert ":BreakingNews (defined) ⊑ :Publication" in text
    assert ":Journalist ⊑ :MediaStaff, :Author" in text  # inferred parent included
    assert ":Emily_Clarke = Emily Clarke (Journalist)" in text
    assert re.search(r":locatedIn \(.*\) \[transitive", text)
    assert ":news_001 =" not in text and ":photo_001 =" not in text


@pytest.mark.parametrize("reply, expected", [
    ("NONE", None),
    ("none.", None),
    ("```sparql\nSELECT ?x WHERE { ?x a :Tag }\n```", "SELECT ?x WHERE { ?x a :Tag }"),
    ("Here you go:\n```\nSELECT * WHERE { ?s ?p ?o }\n```", "SELECT * WHERE { ?s ?p ?o }"),
    ("I am not sure.", None),
])
def test_extract_sparql(reply, expected):
    assert extract_sparql(reply) == expected


def test_sparql_rows_and_passages_together(make_rag):
    llm = FakeLLM([BREAKING])
    r = make_rag(llm).ask("Which stories are breaking news?")
    assert r["method"] == "hybrid"
    assert len(r["rows"]) == 4 and r["columns"] == ["news", "title"]
    cited = [s["id"] for s in r["sources"]]
    assert cited and set(cited) <= {"news_001", "news_005", "news_036", "news_037"}  # news_999 dropped
    assert "**" not in r["answer"]
    assert llm.generated == 2 and llm.embedded_totals() == [("RETRIEVAL_DOCUMENT", DOCUMENTS), ("RETRIEVAL_QUERY", 1)]
    assert max(n for _, n in llm.embedded) <= EMBED_BATCH
    assert "Result of the SPARQL query" in llm.last_prompt
    assert "Passages from PDF documents" in llm.last_prompt


def test_broken_query_is_retried_once(make_rag):
    llm = FakeLLM(["```sparql\nSELECT ?x WHERE { ?x :title }\n```", BREAKING])
    r = make_rag(llm).ask("Breaking stories?")
    assert r["method"] == "hybrid"
    assert any("failed" in s for s in r["steps"]) and any("again" in s for s in r["steps"])


def test_vector_route_when_no_query_fits(make_rag, tmp_path):
    llm = FakeLLM(["NONE"])
    rag = make_rag(llm)
    r = rag.ask("Is there a battery that charges in five minutes?")
    assert r["method"] == "vector" and r["sparql"] is None
    assert "news_031" in [s["id"] for s in r["sources"]]
    assert llm.embedded_totals() == [("RETRIEVAL_DOCUMENT", DOCUMENTS), ("RETRIEVAL_QUERY", 1)]
    saved = json.loads((tmp_path / "embeddings.json").read_text(encoding="utf-8"))
    assert saved["model"] == "fake-embedding" and len(saved["items"]) == DOCUMENTS

    # a new service reuses the saved document embeddings
    llm2 = FakeLLM(["NONE"])
    make_rag(llm2).ask("Food bank demand in Birmingham")
    assert llm2.embedded == [("RETRIEVAL_QUERY", 1)]


class LimitedLLM(FakeLLM):
    """Hits the free-tier limit after a few embedding batches, like Gemini does."""

    def __init__(self, batches_allowed):
        super().__init__(["NONE"])
        self.batches_allowed = batches_allowed

    def embed(self, texts, task):
        if task == "RETRIEVAL_DOCUMENT":
            if self.batches_allowed == 0:
                raise LLMRateLimit("limit")
            self.batches_allowed -= 1
        return super().embed(texts, task)


def test_embeddings_are_saved_batch_by_batch(make_rag, tmp_path):
    with pytest.raises(LLMRateLimit):
        make_rag(LimitedLLM(batches_allowed=2)).ask("Batteries")
    saved = json.loads((tmp_path / "embeddings.json").read_text(encoding="utf-8"))
    assert len(saved["items"]) == 2 * EMBED_BATCH          # the work done before the limit is kept

    llm = LimitedLLM(batches_allowed=99)
    make_rag(llm).ask("Batteries")
    assert llm.embedded_totals()[0] == ("RETRIEVAL_DOCUMENT", DOCUMENTS - 2 * EMBED_BATCH)


def test_facts_only_in_the_pdfs_are_found_and_cited(make_rag):
    llm = FakeLLM(["NONE"])
    r = make_rag(llm).ask("How much did Northbridge Rovers pay Harbour Town for striker Callum Price?")
    assert r["method"] == "vector"
    assert "weekly_01 p.1" in r["steps"][-2]  # the closest passages are listed
    assert [(d["document"], d["page"]) for d in r["documents"]] == [("weekly_01", 1)]  # weekly_99 dropped
    doc = r["documents"][0]
    assert doc["url"] == "/api/documents/weekly_01/pdf#page=1"
    assert any("Callum Price" in h for h in doc["headings"])
    assert "£250,000" in llm.last_prompt


def test_empty_result_falls_back_to_embeddings(make_rag):
    llm = FakeLLM(['```sparql\nSELECT ?news WHERE { ?news :title "No such headline" }\n```'])
    r = make_rag(llm).ask("Burst water main in Birmingham")
    assert r["method"] == "vector"
    assert r["sparql"] and r["rows"] == []
    assert any("0 rows" in s for s in r["steps"])


def test_answers_are_cached(make_rag):
    llm = FakeLLM([BREAKING])
    rag = make_rag(llm)
    first = rag.ask("Which stories are breaking news?")
    second = rag.ask("  which stories are   BREAKING news? ")
    assert llm.generated == 2
    assert second["cached"] and second["answer"] == first["answer"]


@pytest.fixture
def client():
    config.GEMINI_API_KEY = ""
    with TestClient(app) as c:
        yield c


def test_ask_endpoint(client, make_rag):
    client.app.state.rag = make_rag(FakeLLM([BREAKING]))
    r = client.post("/api/ask", json={"question": "Which stories are breaking news?"})
    assert r.status_code == 200
    body = r.json()
    assert {"answer", "method", "sparql", "columns", "rows", "sources", "documents", "steps"} <= body.keys()


def test_ask_rate_limit_is_429(client, make_rag):
    client.app.state.rag = make_rag(FakeLLM(error=LLMRateLimit("limit reached")))
    r = client.post("/api/ask", json={"question": "Anything?"})
    assert r.status_code == 429 and "limit" in r.json()["detail"]


def test_ask_rejects_too_long_questions(client):
    assert client.post("/api/ask", json={"question": "x" * 501}).status_code == 422
