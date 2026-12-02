import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api, ApiError, useApi } from '../api'
import { DocumentSource } from '../components/DocumentHits'
import { NewsCard } from '../components/NewsCard'
import { ResultTable } from '../components/ResultTable'
import type { AskResponse, DocumentHit, NewsCard as NewsCardData } from '../types'

const SUGGESTIONS = [
  'How many sport stories are there?',
  'What did Emily Clarke write?',
  'Which stories are breaking news?',
  'Who are the newsmakers?',
  'What happened in Greater Manchester?',
  'Why are energy bills still so high?',
  'Is there any good news about batteries?',
  'How much did Northbridge Rovers pay for Callum Price?',
  'What happened after the Leeds signal failure?',
]

const METHOD_TEXT: Record<AskResponse['method'], string> = {
  hybrid: 'Gemini translated the question into a SPARQL query, which ran on the knowledge graph including the '
    + 'facts inferred by the reasoner. The website stories and PDF passages closest in meaning to the question '
    + 'were also found with Gemini embeddings. Gemini wrote the answer from the rows below and those passages only.',
  vector: 'No SPARQL query gave an answer, so only the website stories and PDF passages closest in meaning to '
    + 'the question were used (Gemini embeddings, cosine similarity). Gemini wrote the answer from them only.',
  none: 'Nothing relevant was found in the ontology or the PDFs, so the assistant did not guess.',
}

interface Turn {
  question: string
  response?: AskResponse
  error?: ApiError
}

const BRACKETS = /\[([^\]]+)\]/
const NEWS_ID = /news_\d{3}/g
const PDF_PAGE = /([a-z0-9][a-z0-9_-]*),?\s+p(?:age|\.)?\s?(\d+)/gi

const pageKey = (doc: string, page: number | string) => `${doc.toLowerCase()} p.${Number(page)}`

/** Answer text with [news_001] and [weekly_03 p.2] markers turned into numbered links to the sources. */
function AnswerText({ text, sources, documents }: {
  text: string
  sources: NewsCardData[]
  documents: DocumentHit[]
}) {
  const numbers = new Map<string, number>(sources.map((s, i) => [s.id, i + 1]))
  documents.forEach((d, i) => numbers.set(pageKey(d.document, d.page), sources.length + i + 1))

  function citation(inner: string, key: number) {
    const stories = [...inner.matchAll(NEWS_ID)].map(m => {
      const source = sources.find(s => s.id === m[0])
      return (
        <Link key={m[0]} to={`/news/${m[0]}`} title={source?.title ?? m[0]}>
          [{numbers.get(m[0]) ?? m[0]}]
        </Link>
      )
    })
    const pages = [...inner.matchAll(PDF_PAGE)].flatMap(m => {
      const doc = documents.find(d => pageKey(d.document, d.page) === pageKey(m[1], m[2]))
      if (!doc) return []
      return [
        <a key={doc.id} href={doc.url} target="_blank" rel="noreferrer" title={`${doc.title}, page ${doc.page}`}>
          [{numbers.get(pageKey(doc.document, doc.page))}]
        </a>,
      ]
    })
    if (stories.length + pages.length === 0) return <span key={key} className="muted">[{inner}]</span>
    return <sup key={key} className="cite">{stories}{pages}</sup>
  }

  return (
    <div className="answer-text">
      {text.split(/\n+/).filter(Boolean).map((para, i) => (
        <p key={i}>
          {para.split(BRACKETS).map((part, j) => (j % 2 === 0 ? <span key={j}>{part}</span> : citation(part, j)))}
        </p>
      ))}
    </div>
  )
}

function Answer({ turn }: { turn: Turn }) {
  if (turn.error) {
    return <div className="answer answer-error">{turn.error.message}</div>
  }
  if (!turn.response) {
    return <div className="answer muted" role="status">Searching the ontology and the PDFs…</div>
  }
  const r = turn.response
  return (
    <div className="answer">
      <AnswerText text={r.answer} sources={r.sources} documents={r.documents} />
      {r.sources.length + r.documents.length > 0 && (
        <div className="answer-sources">
          <h4>Sources</h4>
          <ol>
            {r.sources.map(s => <li key={s.id}><NewsCard news={s} variant="compact" /></li>)}
            {r.documents.map(d => <li key={d.id}><DocumentSource doc={d} /></li>)}
          </ol>
        </div>
      )}
      <details className="how-found">
        <summary>How this answer was found</summary>
        <p>{METHOD_TEXT[r.method]}</p>
        {r.steps.length > 0 && (
          <ol className="steps">
            {r.steps.map((s, i) => <li key={i}>{s}</li>)}
          </ol>
        )}
        {r.cached && <p className="muted small">This question was asked before, so the saved answer was reused.</p>}
        {r.sparql && (
          <>
            <h4>SPARQL query</h4>
            <pre className="code">{r.sparql}</pre>
            <p>
              <Link to={`/ontology?tab=sparql&q=${encodeURIComponent(r.sparql)}`}>Open in the SPARQL sandbox</Link>
            </p>
          </>
        )}
        {r.columns.length > 0 && (
          <>
            <h4>Rows returned ({r.rows.length})</h4>
            <ResultTable columns={r.columns} rows={r.rows} />
          </>
        )}
      </details>
    </div>
  )
}

export function AskPage() {
  const health = useApi(() => api.health(), [])
  const [turns, setTurns] = useState<Turn[]>([])
  const [text, setText] = useState('')
  const busy = turns.some(t => !t.response && !t.error)
  const bottom = useRef<HTMLDivElement>(null)

  function ask(question: string) {
    const q = question.trim()
    if (!q || busy) return
    setText('')
    const index = turns.length
    setTurns(t => [...t, { question: q }])
    const update = (patch: Partial<Turn>) => {
      setTurns(t => t.map((turn, i) => (i === index ? { ...turn, ...patch } : turn)))
      setTimeout(() => bottom.current?.scrollIntoView({ behavior: 'smooth' }), 50)
    }
    api.ask(q)
      .then(response => update({ response }))
      .catch((error: unknown) => update({ error: error instanceof ApiError ? error : new ApiError(0, String(error)) }))
  }

  // /ask?q=... asks that question as soon as the page opens, so a question can be shared as a link
  const [params] = useSearchParams()
  const askedFromLink = useRef(false)
  useEffect(() => {
    const q = params.get('q')
    if (q && !askedFromLink.current) {
      askedFromLink.current = true
      ask(q)
    }
  }, [params])

  function submit(e: FormEvent) {
    e.preventDefault()
    ask(text)
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      ask(text)
    }
  }

  return (
    <div className="ask">
      <header className="page-header">
        <h1 className="page-title">Ask the Beacon</h1>
        <p className="standfirst">
          Ask about the stories, people, places and events on this site, or about the shorter news in the PDF
          issues of <Link to="/weekly">The Beacon Weekly</Link>. The assistant answers only from the ontology and
          the PDFs, and links every claim to the story or PDF page it came from.
        </p>
      </header>

      {health.data && !health.data.rag && (
        <div className="notice">
          <strong>The assistant is switched off.</strong> {health.data.ragError} To turn it on, create{' '}
          <code>backend/.env</code> from <code>backend/.env.example</code>, put your Gemini API key in it and restart
          the backend. Everything else on the site works without the key.
        </div>
      )}
      {health.data?.models && (
        <p className="muted small">Model: {health.data.models.answers}; embeddings: {health.data.models.embeddings}.</p>
      )}

      <div className="chat">
        {turns.map((turn, i) => (
          <div key={i} className="turn">
            <div className="question">{turn.question}</div>
            <Answer turn={turn} />
          </div>
        ))}
        <div ref={bottom} />
      </div>

      {turns.length === 0 && (
        <div className="suggestions">
          <p className="muted">Try one of these:</p>
          {SUGGESTIONS.map(s => (
            <button key={s} type="button" className="filter-chip" onClick={() => ask(s)} disabled={busy}>{s}</button>
          ))}
        </div>
      )}

      <form className="ask-form" onSubmit={submit}>
        <textarea
          value={text}
          onChange={e => setText(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Ask a question, e.g. Who was interviewed about AI?"
          aria-label="Your question"
          maxLength={500}
          rows={2}
        />
        <button type="submit" className="button" disabled={busy || text.trim().length < 2}>
          {busy ? 'Thinking…' : 'Ask'}
        </button>
      </form>
    </div>
  )
}
