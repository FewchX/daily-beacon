"""Ask the RAG the questions in eval_questions.json and check the answers.

Needs GEMINI_API_KEY in backend/.env. Run from the backend folder:
    ../.venv/Scripts/python eval_rag.py            # all questions
    ../.venv/Scripts/python eval_rag.py 3 5        # only questions 3 and 5

Each question costs 3-4 Gemini requests. A pause between questions keeps the
free-tier per-minute limit happy.
"""
import json
import re
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")

from app import config  # noqa: E402
from app.documents import DocumentStore  # noqa: E402
from app.knowledge import NewsGraph  # noqa: E402
from app.llm import GeminiLLM, LLMRateLimit  # noqa: E402
from app.rag import RagService  # noqa: E402
from app.reasoning import load_graphs  # noqa: E402
from app.sparql import SparqlRunner, load_examples  # noqa: E402

PAUSE_SECONDS = 8

# "Five stories" and "пять новостей" count as "5"
NUMBER_WORDS = {w: str(n) for n, words in enumerate([
    (), ("one", "один", "одна", "одну"), ("two", "два", "две"), ("three", "три"), ("four", "четыре"),
    ("five", "пять"), ("six", "шесть"), ("seven", "семь"), ("eight", "восемь"), ("nine", "девять"),
    ("ten", "десять"), ("eleven", "одиннадцать"), ("twelve", "двенадцать")]) for w in words}


def digits(text: str) -> str:
    return re.sub(r"\w+", lambda m: NUMBER_WORDS.get(m.group(0), m.group(0)), text.lower())


def check(case: dict, result: dict) -> list[str]:
    problems = []
    cited = {s["id"] for s in result["sources"]}
    docs = {d["document"] for d in result["documents"]}
    answer = result["answer"].lower()
    if case.get("route") and result["method"] != case["route"]:
        problems.append(f"route {result['method']}, expected {case['route']}")
    for text in case.get("contains", []):
        if text.lower() not in answer and text.lower() not in digits(answer):
            problems.append(f"answer lacks '{text}'")
    expected = set(case.get("ids", []))
    hits = len(cited & expected)
    if hits < case.get("min_ids", 0):
        problems.append(f"cites {hits} of the expected stories, needs {case['min_ids']}")
    for doc in case.get("docs", []):
        if doc not in docs:
            problems.append(f"does not cite the PDF {doc}")
    if case.get("no_sources") and (cited or docs):
        problems.append(f"should cite nothing, cites {sorted(cited | docs)}")
    return problems


def main() -> None:
    if not config.GEMINI_API_KEY:
        sys.exit("Put GEMINI_API_KEY in backend/.env first (see backend/.env.example).")
    cases = json.loads(Path(__file__).with_name("eval_questions.json").read_text(encoding="utf-8"))
    chosen = {int(a) for a in sys.argv[1:]} or set(range(1, len(cases) + 1))

    kg = NewsGraph(*load_graphs())
    runner = SparqlRunner(kg.g, config.SPARQL_MAX_ROWS, config.SPARQL_TIMEOUT_SECONDS)
    runner.start()
    rag = RagService(kg, runner, load_examples(config.SPARQL_EXAMPLES_FILE), GeminiLLM.from_config(),
                     documents=DocumentStore.from_folder(config.DOCUMENTS_DIR))
    print(f"models: {rag.models}\n")

    passed = 0
    try:
        for n, case in enumerate(cases, 1):
            if n not in chosen:
                continue
            for attempt in range(3):
                try:
                    result = rag.ask(case["question"])
                    break
                except LLMRateLimit:
                    print("  (rate limit, waiting 60 s)")
                    time.sleep(60)
            else:
                print(f"{n}. {case['question']}\n   SKIPPED: rate limit\n")
                continue
            problems = check(case, result)
            passed += not problems
            print(f"{n}. {case['question']}")
            print(f"   [{result['method']}] {result['answer']}")
            if result["sparql"]:
                print("   SPARQL: " + " ".join(result["sparql"].split()))
            print(f"   sources: {[s['id'] for s in result['sources']]}, "
                  f"PDF: {[d['document'] + ' p.' + str(d['page']) for d in result['documents']]}")
            print("   OK\n" if not problems else "   PROBLEMS: " + "; ".join(problems) + "\n")
            time.sleep(PAUSE_SECONDS)
    finally:
        runner.stop()
    print(f"{passed} of {len(chosen)} questions passed")


if __name__ == "__main__":
    main()
