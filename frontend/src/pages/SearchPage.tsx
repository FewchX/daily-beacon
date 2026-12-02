import { Link, useSearchParams } from 'react-router'
import { api, useApi } from '../api'
import { DocumentHits } from '../components/DocumentHits'
import { NewsGrid } from '../components/NewsCard'
import { ErrorMessage, Loading } from '../components/Status'

export function SearchPage() {
  const [params] = useSearchParams()
  const q = params.get('q') ?? ''
  const results = useApi(() => api.news({ q }), [q])
  const passages = useApi(() => (q.trim().length >= 2 ? api.searchDocuments(q) : Promise.resolve([])), [q])

  return (
    <>
      <header className="page-header">
        <h1 className="page-title">Search: “{q}”</h1>
        <p className="muted">
          Plain text search in the website's stories and in the PDF issues of{' '}
          <Link to="/weekly">The Beacon Weekly</Link>. For questions, try <Link to="/ask">Ask the Beacon</Link>.
        </p>
      </header>
      <section className="entity-block">
        <h2 className="section-heading">Stories{results.data && ` (${results.data.length})`}</h2>
        {results.loading && <Loading what="Searching" />}
        {results.error && <ErrorMessage error={results.error} />}
        {results.data && <NewsGrid news={results.data} empty="No stories match your search." />}
      </section>
      <section className="entity-block">
        <h2 className="section-heading">In The Beacon Weekly{passages.data && ` (${passages.data.length})`}</h2>
        {passages.error && <ErrorMessage error={passages.error} />}
        {passages.data && <DocumentHits hits={passages.data} empty="Nothing in the PDF issues matches your search." />}
      </section>
    </>
  )
}
