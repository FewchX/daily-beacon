"""FastAPI application: REST API for the Daily Beacon website, SPARQL sandbox and RAG.

Run from the backend folder:
    ../.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import config
from .documents import DocumentStore
from .knowledge import NewsGraph
from .llm import LLMError, LLMRateLimit
from .reasoning import load_graphs
from .sparql import SparqlError, SparqlRunner, SparqlTimeout, load_examples

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("beacon")
NO_KEY = "No GEMINI_API_KEY in backend/.env."


@asynccontextmanager
async def lifespan(app: FastAPI):
    asserted, inferred = load_graphs()
    kg = NewsGraph(asserted, inferred)
    runner = SparqlRunner(kg.g, config.SPARQL_MAX_ROWS, config.SPARQL_TIMEOUT_SECONDS)
    runner.start()
    app.state.kg = kg
    app.state.sparql = runner
    app.state.examples = load_examples(config.SPARQL_EXAMPLES_FILE)
    app.state.docs = DocumentStore.from_folder(config.DOCUMENTS_DIR)
    app.state.rag = None  # the assistant needs a Gemini key; everything else works without one
    if config.GEMINI_API_KEY:
        from .llm import GeminiLLM
        from .rag import RagService
        app.state.rag = RagService(kg, runner, app.state.examples, GeminiLLM.from_config(), documents=app.state.docs)
    log.info("ready: %d publications, %d asserted + %d inferred triples, %d PDF documents, RAG %s",
             len(kg.publications()), len(asserted), len(inferred), len(app.state.docs),
             "on" if app.state.rag else "off (no GEMINI_API_KEY)")
    yield
    runner.stop()


app = FastAPI(title="The Daily Beacon API", version="1.0", lifespan=lifespan)


def kg_of(request: Request) -> NewsGraph:
    return request.app.state.kg


def find(kg: NewsGraph, entity_id: str):
    uri = kg.uri(entity_id)
    if uri is None:
        raise HTTPException(404, f"Nothing called '{entity_id}' in the ontology.")
    return uri


# ---------------------------------------------------------------- website API

@app.get("/api/health")
def health(request: Request):
    kg = kg_of(request)
    rag = request.app.state.rag
    docs: DocumentStore = request.app.state.docs
    return {"status": "ok", "publications": len(kg.publications()),
            "assertedTriples": len(kg.asserted), "inferredTriples": len(kg.inferred),
            "documents": len(docs), "passages": len(docs.chunks),
            "rag": rag is not None, "ragError": None if rag else NO_KEY,
            "models": rag.models if rag else None}


@app.get("/api/news")
def news(request: Request,
         section: str | None = None, tag: str | None = None, author: str | None = None,
         q: str | None = Query(None, max_length=100),
         flag: str | None = Query(None, pattern="^(breaking|popular|longRead|multimedia)$"),
         limit: int | None = Query(None, ge=1, le=100)):
    return kg_of(request).list_news(section=section, tag=tag, author=author, q=q, flag=flag, limit=limit)


@app.get("/api/news/{news_id}")
def news_item(news_id: str, request: Request):
    kg = kg_of(request)
    uri = find(kg, news_id)
    if kg.kind(uri) != "news":
        raise HTTPException(404, f"'{news_id}' is not a publication.")
    return kg.news_detail(uri)


@app.get("/api/sections")
def sections(request: Request):
    return kg_of(request).sections()


@app.get("/api/tags")
def tags(request: Request):
    return kg_of(request).tags()


@app.get("/api/entities/{entity_id}")
def entity(entity_id: str, request: Request):
    """A person, organisation, event, place, section or tag, with everything linked to it."""
    kg = kg_of(request)
    return kg.entity(find(kg, entity_id))


@app.get("/api/ontology")
def ontology(request: Request):
    return kg_of(request).ontology()


# ------------------------------------------------------------- PDF documents

@app.get("/api/documents")
def documents(request: Request):
    """The PDF files the assistant searches (The Beacon Weekly issues)."""
    return [d.summary() for d in request.app.state.docs.documents]


@app.get("/api/documents/search")
def documents_search(request: Request, q: str = Query(..., min_length=2, max_length=100)):
    """Plain text search in the PDF passages; works without a Gemini key."""
    return request.app.state.docs.search(q)


@app.get("/api/documents/{doc_id}/pdf")
def document_pdf(doc_id: str, request: Request):
    doc = request.app.state.docs.by_id.get(doc_id)
    if doc is None:
        raise HTTPException(404, f"No PDF document called '{doc_id}'.")
    return FileResponse(doc.file, media_type="application/pdf", filename=doc.file.name,
                        content_disposition_type="inline")


# -------------------------------------------------------------- SPARQL sandbox

class SparqlRequest(BaseModel):
    query: str = Field(..., max_length=10_000)


@app.get("/api/sparql/examples")
def sparql_examples(request: Request):
    return request.app.state.examples


@app.post("/api/sparql")
async def sparql(body: SparqlRequest, request: Request):
    runner: SparqlRunner = request.app.state.sparql
    try:
        result = await run_in_threadpool(runner.run, body.query)
    except SparqlError as exc:
        raise HTTPException(400, str(exc))
    except SparqlTimeout as exc:
        raise HTTPException(504, str(exc))
    return {"columns": result.columns, "rows": result.rows,
            "truncated": result.truncated, "elapsedMs": result.elapsed_ms}


# ------------------------------------------------------------------------ RAG

class AskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=500)


@app.post("/api/ask")
async def ask(body: AskRequest, request: Request):
    rag = request.app.state.rag
    if rag is None:
        raise HTTPException(503, f"The assistant is switched off. {NO_KEY} "
                                 "Add a Gemini API key to backend/.env and restart the backend.")
    try:
        return await run_in_threadpool(rag.ask, body.question)
    except LLMRateLimit as exc:
        raise HTTPException(429, str(exc))
    except LLMError as exc:
        raise HTTPException(502, str(exc))


# ------------------------------------------- built frontend (npm run build)

if config.FRONTEND_DIST.is_dir():
    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Unknown API endpoint.")
        file = (config.FRONTEND_DIST / path).resolve()
        if path and file.is_file() and Path(config.FRONTEND_DIST.resolve()) in file.parents:
            return FileResponse(file)
        return FileResponse(config.FRONTEND_DIST / "index.html")
