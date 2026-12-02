"""Paths and settings. Secrets come from backend/.env (see backend/.env.example)."""
import os
from pathlib import Path

from dotenv import load_dotenv
from rdflib import Namespace

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

ONTOLOGY_FILE = PROJECT_DIR / "ontology" / "news-ontology.owl"
SPARQL_EXAMPLES_FILE = PROJECT_DIR / "ontology" / "sparql-queries.txt"
DATA_DIR = BACKEND_DIR / "data"
INFERRED_FILE = DATA_DIR / "inferred.ttl"
EMBEDDINGS_FILE = DATA_DIR / "embeddings.json"
FRONTEND_DIST = PROJECT_DIR / "frontend" / "dist"

NS = Namespace("http://www.semanticweb.org/student/ontologies/2026/9/news-ontology#")

load_dotenv(BACKEND_DIR / ".env")

# PDF documents searched by the RAG (weekly/build_pdfs.py makes The Beacon Weekly issues there)
DOCUMENTS_DIR = Path(os.getenv("DOCUMENTS_DIR", "") or PROJECT_DIR / "weekly" / "pdf")

# SPARQL sandbox limits
SPARQL_MAX_ROWS = int(os.getenv("SPARQL_MAX_ROWS", "200"))
SPARQL_TIMEOUT_SECONDS = float(os.getenv("SPARQL_TIMEOUT_SECONDS", "10"))

# Gemini. The key is read only on the server and never sent to the browser.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip()  # empty: pick automatically (see app/llm.py)
GEMINI_EMBEDDING_MODEL = os.getenv("GEMINI_EMBEDDING_MODEL", "").strip()
RAG_TOP_K = int(os.getenv("RAG_TOP_K", "6"))  # stories and PDF passages found by meaning for each question
