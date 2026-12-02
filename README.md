# The Daily Beacon: a news website built on an OWL ontology

A fictional British news site whose content lives in an OWL ontology. The HermiT reasoner
infers which stories are breaking, popular or long reads, who the newsmakers are, and which
places lie inside which. A React site shows the stories, a SPARQL sandbox queries the ontology,
and "Ask the Beacon" answers questions with Gemini (retrieval-augmented generation). It
searches both the ontology and ten PDF issues of The Beacon Weekly, a digest of shorter news.

Live: https://beacon.vkolesnikov.work. The site is open; the chat asks for a password, because it
spends a free Gemini quota.

How it all works, part by part, with diagrams and code excerpts (38 pages):
[How_The_Daily_Beacon_works.pdf](How_The_Daily_Beacon_works.pdf).

![Home page: the "Breaking" and "Popular" labels are inferred by the reasoner](docs/screenshots/home.png)

![Ask the Beacon: the answer links every claim to a website story or to a page of a PDF issue](docs/screenshots/ask.png)

![SPARQL sandbox: BreakingNews is not written on any story, HermiT infers it](docs/screenshots/sparql.png)

```
ontology/   news-ontology.owl (open it in Protégé), sparql-queries.txt,
            src/*.ttl (sources the .owl is built from), tools/ (build and requirement checks)
weekly/     pdf/weekly_01.pdf ... weekly_10.pdf (the PDF issues the RAG searches),
            src/issue-NN.txt (their text), build_pdfs.py (makes the PDFs again)
backend/    FastAPI: REST API, SPARQL sandbox, RAG (Python)
frontend/   React + TypeScript + Vite
deploy/     systemd service, nginx site and scripts for a Linux server
docs/       screenshots/ for this README
Schema.tldraw   a board with the architecture and the RAG pipeline (open it in tldraw)
How_The_Daily_Beacon_works.pdf   the explainer: ontology, reasoner, backend, website, PDFs, RAG
```

## What you need

- Python 3.11 or newer
- Node.js 20 or newer
- Java 8 or newer. It is needed only when the ontology changes, because then HermiT runs again.
  The inferred facts are cached in `backend/data/inferred.ttl`.
- A Gemini API key, needed only for "Ask the Beacon". The free tier is enough:
  https://aistudio.google.com/apikey

## Install (once)

Run these commands in PowerShell, from the project folder.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r backend\requirements.txt
cd frontend
npm install
cd ..
```

### Gemini key

```powershell
Copy-Item backend\.env.example backend\.env
notepad backend\.env
```

Put the key after `GEMINI_API_KEY=` and save. The key stays on the server and is never sent to
the browser. Leave `GEMINI_MODEL` empty: the backend asks the models listed in `MODELS` in
`backend/app/llm.py` in turn. When one is overloaded, out of free quota or not allowed for the
key, the same request goes to the next one, and the failed model is skipped for five minutes.

## Run

### Development: two terminals, the page reloads when you edit the code

```powershell
# terminal 1: API on http://localhost:8000
cd backend
..\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

```powershell
# terminal 2: website on http://localhost:5173
cd frontend
npm run dev
```

### One process: for a demonstration

```powershell
cd frontend
npm run build
cd ..\backend
..\.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000. FastAPI serves the built site from `frontend/dist` as well as the API.

### On a server

`deploy/` puts the same single process on a Linux server behind nginx and Cloudflare (https://beacon.vkolesnikov.work):

- `deploy.sh` runs in Git Bash: `BEACON_HOST=root@<server> bash deploy/deploy.sh`. It builds the site, uploads the files git tracks plus `frontend/dist` to `/opt/daily-beacon`, and runs `install.sh` there.
- `install.sh` creates the `beacon` user and the virtualenv, installs the systemd service `daily-beacon` (uvicorn on 127.0.0.1:8095) and the nginx site.
- The website is open to everyone. Only the chat (`/api/ask`) asks for a password, because it spends the Gemini quota. `install.sh` makes that password once and keeps it in `/root/daily-beacon-chat-password.txt`.
- `backend/.env` with the key is never uploaded by the script: copy it to the server once by hand.
- Logs: `journalctl -u daily-beacon -n 50`.

## Check

```powershell
# requirements of assignment 1, reasoner, negative tests, SPARQL
.venv\Scripts\python ontology\tools\check_requirements.py

# backend tests (82, no Gemini key needed: Gemini is replaced by a fake)
cd backend
..\.venv\Scripts\python -m pytest

# live RAG check with 24 questions (needs the key, uses about 60 Gemini requests;
# the free tier allows only about 20 a day for some models, the others take over then)
..\.venv\Scripts\python eval_rag.py
```

## Changing the ontology

The sources are `ontology/src/01-schema.ttl` (classes, properties, axioms),
`02-entities.ttl` (people, places, organisations, events, media) and `03-publications.ttl`
(the 40 stories and the comments). After an edit:

```powershell
.venv\Scripts\python ontology\tools\check_requirements.py
```

This rebuilds `news-ontology.owl` and checks it. If you edit the `.owl` file in Protégé
instead, the build stops rather than overwriting your changes (`--force` overwrites them).
The backend always reads the `.owl` file. When the file changes, the backend runs HermiT
again on its next start.

## API

| Method | Path | Returns |
|---|---|---|
| GET | `/api/health` | status, triple counts, whether RAG is on and with which models |
| GET | `/api/news?section=&tag=&author=&q=&flag=&limit=` | story cards with the reasoner's flags |
| GET | `/api/news/{id}` | a full story with its links and the reasoner's classes |
| GET | `/api/sections`, `/api/tags` | sections and tags with story counts |
| GET | `/api/entities/{id}` | a person, organisation, event, place, section or tag page |
| GET | `/api/ontology` | classes (stated and inferred parents), properties, statistics |
| GET | `/api/documents` | the PDF files in `weekly/pdf`, with their passages' headings |
| GET | `/api/documents/search?q=` | plain text search in the PDF passages (works without a key) |
| GET | `/api/documents/{id}/pdf` | the PDF file itself; add `#page=2` to open a page |
| GET | `/api/sparql/examples` | the queries from `ontology/sparql-queries.txt` |
| POST | `/api/sparql` `{query}` | SELECT only, no SERVICE or FROM, row limit, 10 s timeout |
| POST | `/api/ask` `{question}` | `{answer, method, sparql, columns, rows, sources, documents, steps}` |

Interactive API documentation: http://localhost:8000/docs

## The PDF issues

`weekly/pdf` holds ten issues of The Beacon Weekly, one per week from 10 August to 18 October
2026, with 71 short news stories, "Numbers of the week" and "Coming up". The stories use the
people, places and organisations of the ontology, but most of their facts are not in the
ontology (Callum Price's £250,000 transfer, the 3,400 compensation claims after the Leeds signal
failure and so on), so only the RAG's PDF search can find them. The site lists the issues at
`/weekly`.

At start-up the backend reads every `*.pdf` in `weekly/pdf` with PyMuPDF and cuts it into
passages at its headings (lines in a clearly larger font). Page footers are left out. In these
issues every story becomes one passage, 101 passages in all. Nothing is specific to the Beacon
Weekly: any PDF copied into the folder is searched too.

To change the issues, edit `weekly/src/issue-NN.txt` and build the PDFs again. This needs
Playwright with Chromium, the backend itself does not:

```powershell
.venv\Scripts\python -m pip install -r weekly\requirements.txt
.venv\Scripts\python -m playwright install chromium
.venv\Scripts\python weekly\build_pdfs.py
```

## How "Ask the Beacon" works

1. Gemini gets a description of the ontology that is generated from the `.owl` file, plus
   example queries, and writes a SPARQL query for the question (or decides that none fits).
2. The backend checks the query and runs it on the knowledge graph, including the inferred
   facts. If the query fails, Gemini sees the error and gets one more try.
3. In any case, the six pieces of text closest in meaning to the question are found with Gemini
   embeddings: from the 40 stories of the site and the 101 passages of the PDF issues. The
   embeddings are cached in `backend/data/embeddings.json`.
4. Gemini answers from the retrieved data only and cites stories as `[news_014]` and PDF pages
   as `[weekly_03 p.2]`. The site turns them into links (a PDF opens on the cited page) and
   shows how the answer was found.

Every person, organisation and story is fictional.
