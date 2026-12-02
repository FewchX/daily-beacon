import { useEffect, useState, type KeyboardEvent } from 'react'
import { api, ApiError, useApi } from '../api'
import type { SparqlResult } from '../types'
import { ResultTable } from './ResultTable'

export function SparqlSandbox({ initialQuery }: { initialQuery?: string }) {
  const examples = useApi(() => api.sparqlExamples(), [])
  const [query, setQuery] = useState(initialQuery ?? '')
  const [result, setResult] = useState<SparqlResult | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  const [running, setRunning] = useState(false)

  useEffect(() => {
    if (initialQuery) run(initialQuery)
    // a query passed in a link is run straight away
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (!query && examples.data?.length) setQuery(examples.data[0].query)
    // fill the editor once, when the examples arrive
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [examples.data])

  function run(text = query) {
    if (running || !text.trim()) return
    setRunning(true)
    setError(null)
    api.sparql(text)
      .then(r => setResult(r))
      .catch((e: unknown) => {
        setResult(null)
        setError(e instanceof ApiError ? e : new ApiError(0, String(e)))
      })
      .finally(() => setRunning(false))
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
      e.preventDefault()
      run()
    }
  }

  return (
    <div className="sandbox">
      <p className="muted">
        Queries run on the stated facts <em>and</em> the facts inferred by the reasoner, so
        <code> ?x a :BreakingNews</code> works. The prefixes <code>:</code>, <code>rdf:</code>, <code>rdfs:</code>,
        <code> owl:</code> and <code>xsd:</code> are predefined. Only SELECT queries are allowed.
      </p>
      {examples.data && (
        <div className="filter-chips">
          {examples.data.map((ex, i) => (
            <button
              key={i}
              type="button"
              className="filter-chip"
              title={ex.note || ex.title}
              onClick={() => { setQuery(ex.query); run(ex.query) }}
            >
              {i + 1}. {ex.title}
            </button>
          ))}
        </div>
      )}
      <textarea
        className="code-editor"
        value={query}
        onChange={e => setQuery(e.target.value)}
        onKeyDown={onKeyDown}
        spellCheck={false}
        aria-label="SPARQL query"
        rows={12}
      />
      <div className="sandbox-bar">
        <button type="button" className="button" onClick={() => run()} disabled={running}>
          {running ? 'Running…' : 'Run query'}
        </button>
        <span className="muted small">Ctrl + Enter</span>
        {result && (
          <span className="muted small">
            {result.rows.length} rows in {result.elapsedMs} ms
            {result.truncated && ' (cut to the row limit)'}
          </span>
        )}
      </div>
      {error && <div className="status error" role="alert">{error.message}</div>}
      {result && <ResultTable columns={result.columns} rows={result.rows} />}
    </div>
  )
}
