"""Retrieval-augmented answers over the news ontology and the PDF documents.

POST /api/ask runs four steps (RagService.ask):
  1. Gemini turns the question into a SPARQL query. It gets a description of the
     ontology generated from the .owl file, plus example queries.
  2. The query is checked and run on the knowledge graph, which includes the
     reasoner's inferences. If it fails, Gemini sees the error and tries once more.
  3. In any case, the texts closest in meaning to the question are found with
     Gemini embeddings: the 40 stories of the website and the passages of the
     PDFs in weekly/pdf (documents.py), so facts that are only in the PDFs are found too.
  4. Gemini writes the answer from the found data only and cites it: stories as
     [news_014], PDF pages as [weekly_03 p.2].
"""
import hashlib
import json
import logging
import re
import threading

import numpy as np

from . import config
from .documents import DocumentStore
from .knowledge import NewsGraph, local
from .sparql import SparqlError, SparqlRunner, SparqlTimeout

log = logging.getLogger(__name__)

MAX_ROWS_FOR_LLM = 50       # rows of the SPARQL result shown to Gemini
MAX_STORIES_FROM_ROWS = 10  # stories named in the SPARQL result whose text is shown to Gemini
EMBED_BATCH = 25            # texts per embedding request
NEWS_ID = re.compile(r"news_\d{3}")
CODE_BLOCK = re.compile(r"```(?:sparql)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)

SPARQL_SYSTEM = """You translate questions about The Daily Beacon, a fictional British news website, into SPARQL 1.1 \
SELECT queries over its OWL ontology, stored as an RDF graph.

Rules:
- Reply with one query inside a ```sparql code block, or with the single word NONE when a structured query cannot \
answer the question: for example "why" or "how" questions that need the article text, requests for opinions or \
summaries, or questions unrelated to the site.
- SELECT queries only. The prefixes :, rdf:, rdfs:, owl: and xsd: are predefined, so PREFIX lines are optional.
- The graph already contains the reasoner's inferences: every individual has rdf:type for all of its classes, \
including the defined classes (BreakingNews, PopularPublication, LongRead, SportNews, Author, Newsmaker and so on); \
inverse properties are stated in both directions; locatedIn is transitively closed. So "?news a :BreakingNews" works.
- When the question is about stories, always select ?news (the publication) and ?title so the answer can cite them.
- Select readable values (rdfs:label, :fullName, :title), not only IRIs.
- Refer to sections, tags, people, places and organisations by their IRI from the list of individuals below \
(:Science, :Northbridge_Rovers), not by their label. Labels and titles are language-tagged ("Science"@en), \
so ?x rdfs:label "Science" never matches. If you are not sure about an exact name, match it with \
FILTER(CONTAINS(LCASE(STR(?label)), "word")).
- Questions can be in any language; the data is in English.
- Add LIMIT 50 unless the query counts something.
- The site also has PDF issues with shorter news (The Beacon Weekly). They are not in the graph and are \
searched separately, so reply NONE when the ontology clearly has nothing on the question's topic.

ONTOLOGY
{schema}

EXAMPLES
{examples}"""

ANSWER_SYSTEM = """You are the assistant of The Daily Beacon, a fictional British news website. Answer the reader's \
question using ONLY the data below. The data can contain the result of a SPARQL query on the site's knowledge \
graph, stories from the website, and passages from PDF documents such as The Beacon Weekly, the site's weekly \
digest of shorter news.
- Cite every source straight after the claim it supports: website stories by their id, e.g. [news_014], and PDF \
passages by document id and page exactly as given, e.g. [weekly_03 p.2]. Cite only ids that appear in the data.
- Use only the parts of the data that answer the question and ignore the rest.
- If the data does not answer the question, say briefly that the Daily Beacon has nothing about it. \
Never use outside knowledge.
- Answer in the language of the question. Be concise: at most three short paragraphs. Plain text, no Markdown.
- For counts of website stories, trust the numbers in the query results; the PDF issues are counted separately."""

EXTRA_EXAMPLES = [
    ("What did Emily Clarke write?",
     "SELECT ?news ?title ?date WHERE {\n  ?news :hasAuthor :Emily_Clarke ;\n        :title ?title ;\n"
     "        :publicationDate ?date .\n}\nORDER BY DESC(?date)"),
    ("Which stories are breaking news?",
     "SELECT ?news ?title WHERE {\n  ?news a :BreakingNews ;\n        :title ?title .\n}"),
    ("How many stories are in the Science section?",
     "SELECT (COUNT(DISTINCT ?news) AS ?stories) WHERE {\n  ?news :hasCategory :Science .\n}"),
    ("Who are the newsmakers?",
     "SELECT ?person ?name (COUNT(?news) AS ?stories) WHERE {\n  ?person a :Newsmaker ;\n          :fullName ?name ;\n"
     "          :mentionedIn ?news .\n}\nGROUP BY ?person ?name\nORDER BY DESC(?stories)"),
    ("Which events took place in Bristol and which stories covered them?",
     "SELECT ?event ?eventLabel ?news ?title WHERE {\n  ?event :tookPlaceIn :Bristol ;\n         rdfs:label ?eventLabel .\n"
     "  OPTIONAL { ?event :coveredIn ?news . ?news :title ?title }\n}"),
]


def describe_ontology(kg: NewsGraph) -> str:
    """A compact text description of the ontology for the LLM, built from the .owl file."""
    onto = kg.ontology()
    lines = [f"PREFIX : <{config.NS}>", "", "Classes (⊑ = subclass of; (defined) = membership is inferred by the reasoner):"]
    for c in onto["classes"]:
        parents = ", ".join(":" + p["id"] for p in c["parents"])
        comment = (c["comment"] or "").split(". ")[0][:140]
        mark = " (defined)" if c["defined"] else ""
        lines.append(f"- :{c['id']}{mark}" + (f" ⊑ {parents}" if parents else "") + (f" — {comment}" if comment else ""))
    lines += ["", "Properties (domain -> range):"]
    for p in onto["properties"]:
        extras = []
        if p["characteristics"]:
            extras.append(", ".join(p["characteristics"]))
        if p["inverseOf"]:
            extras.append(f"inverse of :{p['inverseOf']}")
        if p["subPropertyOf"]:
            extras.append("sub-property of " + ", ".join(":" + s for s in p["subPropertyOf"]))
        extra = f" [{'; '.join(extras)}]" if extras else ""
        lines.append(f"- :{p['id']} ({' or '.join(p['domain'])} -> {' or '.join(p['range'])}){extra}")

    lines += ["", "Named individuals (id = label, class). Publications are :news_001 ... :news_040; "
                  "media files and comments are left out here:"]
    skip = {"news", "media", "comment"}
    individuals = sorted({s for s in kg.asserted.subjects(None, None) if str(s).startswith(str(config.NS))
                          and kg.kind(s) not in skip and kg.asserted_types(s)}, key=str)
    for x in individuals:
        lines.append(f"- :{local(x)} = {kg.label(x)} ({kg.type_label(x)})")
    return "\n".join(lines)


def format_examples(examples: list[dict]) -> str:
    pairs = [(ex["title"], ex["query"]) for ex in examples] + EXTRA_EXAMPLES
    return "\n\n".join(f"Question: {q}\n```sparql\n{sparql}\n```" for q, sparql in pairs)


def extract_sparql(reply: str) -> str | None:
    if reply.strip().upper().rstrip(".") == "NONE":
        return None
    match = CODE_BLOCK.search(reply)
    text = (match.group(1) if match else reply).strip()
    return text if re.search(r"\bSELECT\b", text, re.IGNORECASE) else None


class RagService:
    def __init__(self, kg: NewsGraph, runner: SparqlRunner, examples: list[dict], llm,
                 documents: DocumentStore | None = None,
                 embeddings_file=config.EMBEDDINGS_FILE, top_k: int = config.RAG_TOP_K):
        self.kg = kg
        self.runner = runner
        self.llm = llm
        self.docs = documents or DocumentStore([])
        self.embeddings_file = embeddings_file
        self.top_k = top_k
        self.sparql_system = SPARQL_SYSTEM.format(schema=describe_ontology(kg), examples=format_examples(examples))
        self._answers: dict[str, dict] = {}  # the same question again costs no Gemini requests
        self._index: tuple[list[str], np.ndarray] | None = None  # embeddings, loaded on the first question
        self._index_lock = threading.Lock()

    @property
    def models(self) -> dict:
        return {"answers": self.llm.model, "embeddings": self.llm.embedding_model}

    def ask(self, question: str) -> dict:
        question = question.strip()
        key = " ".join(question.lower().split())
        if key in self._answers:
            return {**self._answers[key], "cached": True}

        steps: list[str] = []
        sparql, columns, rows = self._sparql(question, steps)  # steps 1 and 2
        found = self._search(question, steps)                  # step 3

        # step 4: the answer. Stories named in the SPARQL result come first, then the ones found by meaning.
        passages = [i for i in found if i in self.docs.chunks]
        in_rows = [c["id"] for row in rows for c in row if c and c["id"] and NEWS_ID.fullmatch(c["id"])]
        stories = list(dict.fromkeys(in_rows[:MAX_STORIES_FROM_ROWS] + [i for i in found if i not in passages]))
        context = []
        if rows:
            context.append("Result of the SPARQL query on the knowledge graph (including facts inferred by the "
                           "reasoner):\n" + " | ".join(columns) + "\n"
                           + "\n".join(" | ".join(c["value"] if c else "-" for c in row) for row in rows))
        if stories:
            context.append("Website stories:\n\n" + "\n\n".join(f"[{i}] {self.story_text(i)}" for i in stories))
        if passages:
            context.append("Passages from PDF documents:\n\n" + "\n\n".join(
                f"[{self.docs.chunks[i].document} p.{self.docs.chunks[i].page}] {self.passage_text(i)}"
                for i in passages))
        answer = self.llm.generate(ANSWER_SYSTEM, f"Question: {question}\n\n" + "\n\n".join(context), temperature=0.2)
        answer = answer.replace("**", "").strip()  # plain text: no Markdown bold
        steps.append("Gemini wrote the answer from this data only.")

        result = {
            "question": question,
            "answer": answer,
            "method": "hybrid" if rows else "vector",  # hybrid: the SPARQL query found something too
            "sparql": sparql,
            "columns": columns,
            "rows": rows,
            "sources": self._cited_stories(answer),
            "documents": self.docs.cited(answer, passages),
            "steps": steps,
            "cached": False,
        }
        self._answers[key] = result
        return result

    # ---------------------------------------------------------- steps 1 and 2

    def _sparql(self, question: str, steps: list[str]) -> tuple[str | None, list[str], list]:
        """Gemini writes a query and the graph answers it: (query, columns, rows)."""
        prompt = f"Question: {question}"
        for attempt in (1, 2):
            sparql = extract_sparql(self.llm.generate(self.sparql_system, prompt))
            if sparql is None:
                steps.append("Gemini decided that a SPARQL query cannot answer this question.")
                return None, [], []
            try:
                result = self.runner.run(sparql)
            except (SparqlError, SparqlTimeout) as exc:
                steps.append(f"The SPARQL query failed ({' '.join(str(exc).split())[:120]}).")
                if attempt == 2:
                    return sparql, [], []
                steps.append("Gemini got the error message and wrote the query again.")
                prompt = (f"Question: {question}\n\nYour previous query:\n```sparql\n{sparql}\n```\n"
                          f"failed with this error: {exc}\nWrite a corrected query, or reply NONE.")
                continue
            n = len(result.rows)
            steps.append(f"Gemini wrote a SPARQL query; it returned {n} row{'s' if n != 1 else ''}.")
            return sparql, result.columns, result.rows[:MAX_ROWS_FOR_LLM]

    # ------------------------------------------------------------------ step 3

    def _search(self, question: str, steps: list[str]) -> list[str]:
        """The top_k stories and PDF passages closest in meaning to the question (cosine similarity)."""
        ids, matrix = self._embeddings()
        query = np.array(self.llm.embed([question], "RETRIEVAL_QUERY")[0], dtype=np.float32)
        scores = matrix @ (query / np.linalg.norm(query))
        best = np.argsort(-scores)[:self.top_k]

        def name(i: str) -> str:
            c = self.docs.chunks.get(i)
            return f"{c.document} p.{c.page}" if c else i

        steps.append(f"Searched {len(ids) - len(self.docs.chunks)} stories and {len(self.docs.chunks)} passages "
                     f"from {len(self.docs)} PDF documents by meaning with Gemini embeddings; closest: "
                     + ", ".join(f"{name(ids[i])} ({scores[i]:.2f})" for i in best) + ".")
        return [ids[i] for i in best]

    def _embeddings(self) -> tuple[list[str], np.ndarray]:
        """(ids, matrix): one vector of length 1 per story and PDF passage, so a dot product is the cosine."""
        with self._index_lock:  # two first questions at once must not compute everything twice
            if self._index is None:
                self._index = self._build_index()
            return self._index

    def _build_index(self) -> tuple[list[str], np.ndarray]:
        texts = {local(p): self.story_text(local(p)) for p in self.kg.publications()}
        texts |= {i: self.passage_text(i) for i in self.docs.chunks}
        ids = list(texts)
        model = self.llm.embedding_model
        # embeddings.json keeps each vector with the SHA-256 of its text: only new or changed texts go to Gemini
        saved = {}
        try:
            data = json.loads(self.embeddings_file.read_text(encoding="utf-8"))
            saved = data["items"] if data.get("model") == model else {}
        except (OSError, ValueError, KeyError):
            pass
        sha = {i: hashlib.sha256(texts[i].encode("utf-8")).hexdigest() for i in ids}
        missing = [i for i in ids if saved.get(i, {}).get("sha") != sha[i]]
        if missing:
            log.info("computing embeddings for %d stories and passages with %s", len(missing), model)
        for start in range(0, len(missing), EMBED_BATCH):
            batch = missing[start:start + EMBED_BATCH]
            for i, vector in zip(batch, self.llm.embed([texts[i] for i in batch], "RETRIEVAL_DOCUMENT"), strict=True):
                saved[i] = {"sha": sha[i], "vector": vector}
            # saved after every batch: when the free-tier limit stops us, the next question goes on from here
            self.embeddings_file.parent.mkdir(parents=True, exist_ok=True)
            self.embeddings_file.write_text(
                json.dumps({"model": model, "items": {i: saved[i] for i in ids if i in saved}}), encoding="utf-8")
        matrix = np.array([saved[i]["vector"] for i in ids], dtype=np.float32)
        return ids, matrix / np.linalg.norm(matrix, axis=1, keepdims=True)

    # ------------------------------------------------- texts and cited sources

    def story_text(self, news_id: str) -> str:
        """A story as plain text, for its embedding and for Gemini."""
        d = self.kg.news_detail(self.kg.uri(news_id))
        parts = [d["title"], f"{d['kindLabel']} in {d['section']['label'] if d['section'] else ''}"
                             f" by {d['author']['label'] if d['author'] else 'unknown'}, {d['date'][:10]}."]
        if d["event"]:
            places = ", ".join(p["label"] for p in d["event"]["place"])
            parts.append(f"Event: {d['event']['label']} ({places}).")
        people = [r["label"] for r in d["interviewees"] + d["mentions"]]
        if people:
            parts.append("Mentions: " + ", ".join(people) + ".")
        if d["tags"]:
            parts.append("Tags: " + ", ".join(t["label"] for t in d["tags"]) + ".")
        parts += [d["summary"] or "", d["body"] or ""]
        return "\n".join(p for p in parts if p)

    def passage_text(self, chunk_id: str) -> str:
        """A PDF passage with the title and page of its document."""
        c = self.docs.chunks[chunk_id]
        return f"{self.docs.by_id[c.document].title}, page {c.page}.\n{c.text}"

    def _cited_stories(self, answer: str) -> list[dict]:
        """Cards of the stories the answer cites as [news_014]; invented ids are dropped."""
        cards = []
        for news_id in dict.fromkeys(NEWS_ID.findall(answer)):
            uri = self.kg.uri(news_id)
            if uri is not None and self.kg.kind(uri) == "news":
                cards.append(self.kg.card(uri))
        return cards
