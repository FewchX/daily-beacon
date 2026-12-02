import { Link } from 'react-router'
import { api, useApi } from '../api'
import { ErrorMessage, Loading } from '../components/Status'
import type { DocumentInfo } from '../types'

// headings of the issue's masthead and boxes, which are not stories
const NOT_STORIES = new Set(['The Beacon Weekly.', 'Numbers of the week', 'Coming up'])

function Issue({ doc, index }: { doc: DocumentInfo; index: number }) {
  // "The Beacon Weekly No. 3: 24–30 August 2026"; any other PDF just shows its title
  const match = doc.title.match(/No\. (\d+):\s*(.+)$/)
  const number = (match ? match[1] : String(index + 1)).padStart(2, '0')
  const stories = doc.headings.filter(h => !NOT_STORIES.has(h))
  return (
    <article className="issue">
      <div className="issue-no" aria-hidden="true">{number}</div>
      <p className="kicker"><span className="kicker-kind">{match ? `The Beacon Weekly No. ${match[1]}` : doc.file}</span></p>
      <h3 className="card-title">
        <a href={doc.url} target="_blank" rel="noreferrer">{match ? match[2] : doc.title}</a>
      </h3>
      <ul className="issue-headlines">
        {stories.slice(0, 4).map(h => <li key={h}>{h}</li>)}
        {stories.length > 4 && <li className="muted">and {stories.length - 4} more</li>}
      </ul>
      <div className="card-meta">
        <span className="badge badge-pdf">PDF</span>
        <span>{doc.pages} pages</span>
        <span>{doc.passages} passages</span>
        <a href={doc.url} target="_blank" rel="noreferrer">Open the PDF</a>
      </div>
    </article>
  )
}

export function WeeklyPage() {
  const docs = useApi(() => api.documents(), [])

  return (
    <>
      <header className="page-header">
        <p className="kicker">PDF archive</p>
        <h1 className="page-title">The Beacon Weekly</h1>
        <p className="standfirst">
          Our free weekly digest of shorter news, one PDF issue per week from August to October 2026. These stories
          are not in the ontology: <Link to="/ask">Ask the Beacon</Link> reads the PDFs, cuts them into passages at
          their headlines and cites the page it used.
        </p>
      </header>
      {docs.loading && <Loading what="Loading the issues" />}
      {docs.error && <ErrorMessage error={docs.error} />}
      {docs.data && docs.data.length === 0 && <p className="muted">No PDF files in weekly/pdf yet.</p>}
      {docs.data && docs.data.length > 0 && (
        <div className="weekly-grid">
          {docs.data.map((d, i) => <Issue key={d.id} doc={d} index={i} />)}
        </div>
      )}
    </>
  )
}
