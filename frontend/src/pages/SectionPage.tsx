import { Link, useParams } from 'react-router'
import { api, useApi } from '../api'
import { NewsCard, NewsGrid } from '../components/NewsCard'
import { ErrorMessage, Loading } from '../components/Status'

// Each section has a defined class, e.g. SportNews ≡ Publication and hasCategory value Sport.
const SECTION_CLASS: Record<string, string> = {
  Politics: 'PoliticsNews', Business: 'BusinessNews', Sport: 'SportNews', Technology: 'TechNews',
  Culture: 'CultureNews', Science: 'ScienceNews', Society: 'SocietyNews',
}

export function SectionPage() {
  const { id = '' } = useParams()
  const section = useApi(() => api.entity(id), [id])

  if (section.loading) return <Loading />
  if (section.error) return <ErrorMessage error={section.error} />
  const data = section.data!
  const news = data.news ?? []
  const [lead, ...rest] = news
  const cls = SECTION_CLASS[data.id]

  return (
    <>
      <header className="page-header">
        <h1 className="page-title">{data.label}</h1>
        <p className="muted">
          {news.length} {news.length === 1 ? 'story' : 'stories'}
          {cls && (
            <> · every story here is also a{' '}
              <Link to={`/ontology?class=${cls}`}>{cls}</Link>, a class the reasoner fills in by itself</>
          )}
        </p>
      </header>
      {lead && (
        <div className="section-lead">
          <NewsCard news={lead} variant="lead" />
        </div>
      )}
      <NewsGrid news={rest} empty="" />
    </>
  )
}
