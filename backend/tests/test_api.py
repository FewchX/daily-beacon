"""API tests. Run from the backend folder:  ../.venv/Scripts/python -m pytest"""
import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.sparql import SparqlRunner, SparqlTimeout


@pytest.fixture(scope="module")
def client():
    config.GEMINI_API_KEY = ""  # never call the real Gemini from tests
    with TestClient(app) as c:
        yield c


def ids(items):
    return sorted(item["id"] for item in items)


# ------------------------------------------------------------------ news

def test_health(client):
    data = client.get("/api/health").json()
    assert data["status"] == "ok"
    assert data["publications"] == 40
    assert data["inferredTriples"] > 0


def test_news_list_is_newest_first(client):
    news = client.get("/api/news").json()
    assert len(news) == 40
    dates = [n["date"] for n in news]
    assert dates == sorted(dates, reverse=True)
    assert {"id", "title", "summary", "section", "author", "tags", "flags"} <= news[0].keys()


@pytest.mark.parametrize("params, expected", [
    ({"section": "Sport"}, 6),
    ({"author": "Emily_Clarke"}, 7),
    ({"tag": "tag_AI"}, 6),
    ({"flag": "longRead"}, 9),
    ({"section": "Society", "flag": "breaking"}, 2),
    ({"limit": 5}, 5),
])
def test_news_filters(client, params, expected):
    assert len(client.get("/api/news", params=params).json()) == expected


def test_breaking_news_come_from_the_reasoner(client):
    news = client.get("/api/news", params={"flag": "breaking"}).json()
    assert ids(news) == ["news_001", "news_005", "news_036", "news_037"]


def test_text_search(client):
    found = ids(client.get("/api/news", params={"q": "battery"}).json())
    assert "news_031" in found and "news_014" in found


def test_news_detail(client):
    n = client.get("/api/news/news_001").json()
    assert n["title"] == "Northbridge Rovers win County Cup final 2-1"
    assert n["flags"] == {"breaking": True, "popular": True, "longRead": False, "multimedia": False}
    assert n["author"]["id"] == "Emily_Clarke" and n["editor"]["id"] == "Richard_Hale"
    assert [p["id"] for p in n["event"]["place"]] == ["Manchester", "Greater_Manchester", "United_Kingdom"]
    assert {"news_007", "news_022"} <= set(ids(n["related"]))  # relatedTo is symmetric
    assert n["comments"][0]["author"]["id"] == "Jack_Wilson"
    assert n["media"][0]["kind"] == "Photo"
    inferred = {c["id"] for c in n["reasoner"]["inferred"]}
    assert {"BreakingNews", "PopularPublication", "SportNews"} <= inferred
    assert len(n["body"].split()) > 50


def test_interview_lists_interviewee_separately(client):
    n = client.get("/api/news/news_002").json()
    assert ids(n["interviewees"]) == ["Helen_Carter"]
    assert "Helen_Carter" not in ids(n["mentions"])


@pytest.mark.parametrize("bad_id", ["news_999", "Emily_Clarke", "x y", "news_001;DROP"])
def test_news_not_found(client, bad_id):
    assert client.get(f"/api/news/{bad_id}").status_code == 404


# ------------------------------------------------------ sections and pages

def test_sections(client):
    sections = client.get("/api/sections").json()
    assert [s["id"] for s in sections] == ["Politics", "Business", "Sport", "Technology", "Culture", "Science", "Society"]
    assert sum(s["count"] for s in sections) == 40


def test_section_page(client):
    page = client.get("/api/entities/Science").json()
    assert page["kind"] == "section" and len(page["news"]) == 5


def test_tags(client):
    tags = client.get("/api/tags").json()
    assert all(t["count"] >= 1 for t in tags)


def test_journalist_page(client):
    p = client.get("/api/entities/Emily_Clarke").json()
    assert p["kind"] == "person" and p["type"] == "Journalist"
    assert "Author" in {t["id"] for t in p["types"]["inferred"]}
    assert len(p["wrote"]) == 7
    assert p["organisation"]["id"] == "DailyBeacon"


def test_expert_is_inferred_author_and_newsmaker(client):
    p = client.get("/api/entities/Helen_Carter").json()
    assert {"Author", "Newsmaker"} <= {t["id"] for t in p["types"]["inferred"]}
    assert ids(p["interviewedIn"]) == ["news_002"]
    assert ids(p["wrote"]) == ["news_026"]


def test_event_page(client):
    e = client.get("/api/entities/CountyCupFinal2026").json()
    assert e["kind"] == "event"
    assert ids(e["coverage"]) == ["news_001", "news_007"]
    assert "Tom_Hargreaves" in ids(e["participants"])


def test_place_page_uses_transitive_locatedIn(client):
    p = client.get("/api/entities/Greater_Manchester").json()
    assert p["kind"] == "place"
    assert len(p["news"]) == 7  # same as SPARQL query 4
    uk = client.get("/api/entities/United_Kingdom").json()
    assert len(uk["news"]) == len({n["id"] for n in uk["news"]}) > 7


def test_organisation_page(client):
    o = client.get("/api/entities/PressLine").json()
    assert o["kind"] == "organisation"
    assert ids(o["sourceOf"]) == ["news_003", "news_005", "news_009", "news_012", "news_016"]


def test_entity_not_found(client):
    assert client.get("/api/entities/Nobody").status_code == 404


def test_ontology(client):
    o = client.get("/api/ontology").json()
    assert o["stats"]["classes"] >= 30 and o["stats"]["individuals"] >= 20
    classes = {c["id"]: c for c in o["classes"]}
    assert {"id": "Author", "inferred": True} in classes["Journalist"]["parents"]
    assert {"id": "LongRead", "inferred": True} in classes["Analysis"]["parents"]
    assert classes["BreakingNews"]["defined"] and classes["BreakingNews"]["instances"] == 4
    props = {p["id"]: p for p in o["properties"]}
    assert "transitive" in props["locatedIn"]["characteristics"]
    assert props["hasAuthor"]["inverseOf"] == "isAuthorOf"


# ------------------------------------------------------------------ SPARQL

def test_sparql_examples_all_run(client):
    examples = client.get("/api/sparql/examples").json()
    assert len(examples) == 5
    counts = []
    for ex in examples:
        r = client.post("/api/sparql", json={"query": ex["query"]})
        assert r.status_code == 200, r.text
        counts.append(len(r.json()["rows"]))
    assert counts == [40, 7, 9, 7, 11]


def test_sparql_sees_inferred_facts(client):
    r = client.post("/api/sparql", json={"query": "SELECT ?n WHERE { ?n a :BreakingNews } ORDER BY ?n"}).json()
    assert [row[0]["id"] for row in r["rows"]] == ["news_001", "news_005", "news_036", "news_037"]


def test_sparql_adds_limit(client):
    r = client.post("/api/sparql", json={"query": "SELECT * WHERE { ?s ?p ?o }"}).json()
    assert len(r["rows"]) == 200 and r["truncated"] is True


@pytest.mark.parametrize("query", [
    "ASK { ?s ?p ?o }",
    "CONSTRUCT { ?s ?p ?o } WHERE { ?s ?p ?o }",
    "DESCRIBE :news_001",
    "INSERT DATA { :a :b :c }",
    "SELECT * WHERE { SERVICE <http://example.org/sparql> { ?s ?p ?o } }",
    "SELECT * FROM <http://example.org/data.ttl> WHERE { ?s ?p ?o }",
    "SELECT ?x WHERE { ?x :title }",
    "",
])
def test_sparql_rejects_unsafe_or_invalid(client, query):
    assert client.post("/api/sparql", json={"query": query}).status_code == 400


def test_sparql_parallel_requests(client):
    """The browser may send the same query twice at once (React StrictMode in development)."""
    from concurrent.futures import ThreadPoolExecutor

    query = "SELECT ?x ?label WHERE { ?x a :Newsmaker . OPTIONAL { ?x rdfs:label ?label } } ORDER BY ?x"
    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda _: client.post("/api/sparql", json={"query": query}), range(16)))
    assert [r.status_code for r in responses] == [200] * 16
    assert all(len(r.json()["rows"]) == 11 for r in responses)


def test_sparql_timeout_and_recovery(client):
    runner = SparqlRunner(client.app.state.kg.g, max_rows=10, timeout=1)
    runner.start()
    try:
        runner.run("SELECT * WHERE { ?s ?p ?o }")  # warm-up
        with pytest.raises(SparqlTimeout):
            runner.run("SELECT (COUNT(*) AS ?n) WHERE { ?a ?b ?c . ?d ?e ?f . ?g ?h ?i }")
        assert len(runner.run("SELECT ?s WHERE { ?s a :Category }").rows) == 7
    finally:
        runner.stop()


# --------------------------------------------------------------------- RAG

def test_ask_without_key_returns_503(client):
    saved, client.app.state.rag = client.app.state.rag, None
    try:
        r = client.post("/api/ask", json={"question": "Who won the County Cup?"})
        assert r.status_code == 503
    finally:
        client.app.state.rag = saved
