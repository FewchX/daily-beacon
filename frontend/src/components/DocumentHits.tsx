import type { DocumentHit } from '../types'

/** One PDF passage cited by the assistant: opens the PDF on that page. */
export function DocumentSource({ doc }: { doc: DocumentHit }) {
  return (
    <article className="card card-compact">
      <h3 className="card-title">
        <a href={doc.url} target="_blank" rel="noreferrer">{(doc.headings ?? [doc.heading]).join(' · ')}</a>
      </h3>
      <div className="card-meta">
        <span className="badge badge-pdf">PDF</span>
        <span>{doc.title}</span>
        <span>page {doc.page}</span>
      </div>
    </article>
  )
}

/** Search hits in the PDF passages. */
export function DocumentHits({ hits, empty }: { hits: DocumentHit[]; empty: string }) {
  if (hits.length === 0) return <p className="muted">{empty}</p>
  return (
    <div className="news-grid">
      {hits.map(h => (
        <article key={h.id} className="card">
          <p className="kicker">
            <span className="kicker-kind">{h.title} · page {h.page}</span>
          </p>
          <h3 className="card-title">
            <a href={h.url} target="_blank" rel="noreferrer">{h.heading}</a>
          </h3>
          {h.snippet && <p className="card-summary">{h.snippet}</p>}
          <div className="card-meta"><span className="badge badge-pdf">PDF</span></div>
        </article>
      ))}
    </div>
  )
}
