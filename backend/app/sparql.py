"""Safe execution of user-written (or LLM-written) SPARQL queries.

* Only SELECT queries are accepted; SERVICE and FROM clauses are rejected,
  so a query can never make the server fetch anything from the internet.
* A LIMIT is added when the query has none.
* Queries run in a separate worker process. If one takes too long the worker
  is killed and restarted, so a runaway query cannot freeze the API.
"""
import multiprocessing as mp
import re
import threading
import time
from dataclasses import dataclass

from rdflib import OWL, RDF, RDFS, XSD, Graph, Literal, URIRef
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.parserutils import CompValue

from .config import NS

PREFIXES = {"": NS, "rdf": RDF, "rdfs": RDFS, "owl": OWL, "xsd": XSD}

# rdflib's SPARQL parser (pyparsing) is not thread-safe: parse one query at a time
_PARSE_LOCK = threading.Lock()


class SparqlError(ValueError):
    """The query is invalid or not allowed (HTTP 400)."""


class SparqlTimeout(RuntimeError):
    """The query ran longer than allowed (HTTP 504)."""


@dataclass
class SparqlResult:
    columns: list[str]
    rows: list[list[dict]]
    truncated: bool
    elapsed_ms: int


def validate(query: str, max_rows: int) -> str:
    """Check the query and return the text to run (with a LIMIT if it had none)."""
    if not query or not query.strip():
        raise SparqlError("The query is empty.")
    try:
        with _PARSE_LOCK:
            parsed = prepareQuery(query, initNs=PREFIXES)
    except Exception as exc:
        raise SparqlError(f"Syntax error: {exc}") from None
    algebra = parsed.algebra
    if algebra.name != "SelectQuery":
        raise SparqlError("Only SELECT queries are allowed.")
    if algebra.get("datasetClause"):
        raise SparqlError("FROM / FROM NAMED clauses are not allowed.")
    if _contains(algebra, "ServiceGraphPattern"):
        raise SparqlError("SERVICE clauses are not allowed.")
    if not _contains(algebra, "Slice"):
        # one extra row tells the worker that the result was cut
        query = query.rstrip() + f"\nLIMIT {max_rows + 1}"
    return query


def _contains(node, name: str) -> bool:
    if isinstance(node, CompValue):
        return node.name == name or any(_contains(v, name) for v in node.values())
    if isinstance(node, (list, tuple)):
        return any(_contains(v, name) for v in node)
    return False


def cell(value) -> dict | None:
    """JSON form of one result value; `id` is set for entities of this ontology."""
    if value is None:
        return None
    if isinstance(value, URIRef):
        text = str(value)
        if text.startswith(str(NS)):
            return {"value": text[len(str(NS)):], "id": text[len(str(NS)):], "type": "uri"}
        return {"value": text, "id": None, "type": "uri"}
    if isinstance(value, Literal):
        return {"value": str(value), "id": None, "type": "literal",
                "datatype": str(value.datatype).replace(str(XSD), "xsd:") if value.datatype else None}
    return {"value": str(value), "id": None, "type": "bnode"}


def _worker(conn, ntriples: str, max_rows: int) -> None:
    import rdflib.plugins.sparql as sparql_settings

    sparql_settings.SPARQL_LOAD_GRAPHS = False
    sparql_settings.SPARQL_DEFAULT_GRAPH_UNION = True
    graph = Graph().parse(data=ntriples, format="nt")
    while True:
        query = conn.recv()
        if query is None:
            return
        try:
            start = time.perf_counter()
            result = graph.query(query, initNs=PREFIXES)
            columns = [str(v) for v in result.vars]
            rows, truncated = [], False
            for row in result:
                if len(rows) >= max_rows:
                    truncated = True
                    break
                rows.append([cell(v) for v in row])
            elapsed = int((time.perf_counter() - start) * 1000)
            conn.send(("ok", SparqlResult(columns, rows, truncated, elapsed)))
        except Exception as exc:
            conn.send(("error", f"{type(exc).__name__}: {exc}"))


class SparqlRunner:
    """Runs queries in a background process that holds its own copy of the graph."""

    def __init__(self, graph: Graph, max_rows: int, timeout: float):
        self._ntriples = graph.serialize(format="nt")
        self.max_rows = max_rows
        self.timeout = timeout
        self._lock = threading.Lock()
        self._ctx = mp.get_context("spawn")
        self._proc = None
        self._conn = None
        self._warm = False

    def start(self) -> None:
        parent, child = self._ctx.Pipe()
        self._proc = self._ctx.Process(target=_worker, args=(child, self._ntriples, self.max_rows), daemon=True)
        self._proc.start()
        self._conn = parent
        self._warm = False

    def stop(self) -> None:
        if self._proc is not None:
            try:
                self._conn.send(None)
            except (OSError, BrokenPipeError):
                pass
            self._proc.join(timeout=2)
            if self._proc.is_alive():
                self._proc.kill()
            self._proc = None

    def run(self, query: str) -> SparqlResult:
        text = validate(query, self.max_rows)
        with self._lock:
            if self._proc is None or not self._proc.is_alive():
                self.start()
            self._conn.send(text)
            # the first query after a (re)start also waits for the worker to load the graph
            wait = self.timeout if self._warm else self.timeout + 30
            if not self._conn.poll(wait):
                self._proc.kill()
                self._proc = None
                raise SparqlTimeout(f"The query took longer than {self.timeout:g} seconds and was stopped.")
            self._warm = True
            status, payload = self._conn.recv()
        if status == "error":
            raise SparqlError(payload)
        return payload


def load_examples(path) -> list[dict]:
    """Read the numbered queries from ontology/sparql-queries.txt."""
    raw = path.read_text(encoding="utf-8")
    examples = []
    for chunk in re.split(r"\n# -{20,}\n(?=# Query)", raw)[1:]:
        lines = chunk.strip().splitlines()
        title = re.sub(r"^# Query \d+\.\s*", "", lines[0]).strip()
        notes = [l.lstrip("# ").strip() for l in lines[1:]
                 if l.startswith("#") and not re.fullmatch(r"#\s*-+", l)]
        query = "\n".join(l for l in lines[1:] if not l.lstrip().startswith("#")).strip()
        examples.append({"title": title, "note": " ".join(notes), "query": query})
    return examples
