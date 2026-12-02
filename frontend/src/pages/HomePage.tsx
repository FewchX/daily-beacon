import { useState } from 'react'
import { Link } from 'react-router'
import { api, useApi } from '../api'
import { FLAG_INFO } from '../components/Badges'
import { NewsCard, NewsGrid } from '../components/NewsCard'
import { ErrorMessage, Loading } from '../components/Status'
import type { FlagName, NewsCard as NewsCardData } from '../types'

type Filter = FlagName | 'all'
const FILTERS: Filter[] = ['all', 'breaking', 'popular', 'longRead', 'multimedia']

function BreakingStrip({ items }: { items: NewsCardData[] }) {
  return (
    <div className="breaking-strip" title={FLAG_INFO.breaking.explain}>
      <span className="breaking-label">Breaking</span>
      <ul>
        {items.slice(0, 3).map(n => (
          <li key={n.id}><Link to={`/news/${n.id}`}>{n.title}</Link></li>
        ))}
      </ul>
    </div>
  )
}

export function HomePage() {
  const news = useApi(() => api.news(), [])
  const [filter, setFilter] = useState<Filter>('all')

  if (news.loading) return <Loading what="Loading the front page" />
  if (news.error) return <ErrorMessage error={news.error} />
  const all = news.data ?? []
  if (all.length === 0) return <p className="muted">No stories yet.</p>

  // the lead is the newest breaking story; opinion pieces never lead the front page
  const lead = all.find(n => n.flags.breaking) ?? all.find(n => n.kind !== 'OpinionColumn') ?? all[0]
  const secondary = all.filter(n => n.id !== lead.id).slice(0, 2)
  const mostRead = [...all].sort((a, b) => (b.views ?? 0) - (a.views ?? 0)).slice(0, 5)
  const breaking = all.filter(n => n.flags.breaking)
  const filtered = filter === 'all' ? all : all.filter(n => n.flags[filter])
  const count = (f: Filter) => (f === 'all' ? all.length : all.filter(n => n.flags[f]).length)

  return (
    <>
      {breaking.length > 0 && <BreakingStrip items={breaking} />}

      <section className="front">
        <div className="front-lead">
          <NewsCard news={lead} variant="lead" />
        </div>
        <div className="front-secondary">
          {secondary.map(n => <NewsCard key={n.id} news={n} />)}
        </div>
        <aside className="front-aside">
          <h2 className="section-heading">Most read</h2>
          <ol className="most-read">
            {mostRead.map(n => (
              <li key={n.id}><NewsCard news={n} variant="compact" /></li>
            ))}
          </ol>
        </aside>
      </section>

      <section>
        <div className="section-bar">
          <h2 className="section-heading">All stories</h2>
          <div className="filter-chips" role="group" aria-label="Filter stories">
            {FILTERS.map(f => (
              <button
                key={f}
                type="button"
                className={`filter-chip ${filter === f ? 'active' : ''}`}
                aria-pressed={filter === f}
                title={f === 'all' ? 'Every publication' : FLAG_INFO[f].explain}
                onClick={() => setFilter(f)}
              >
                {f === 'all' ? 'All' : FLAG_INFO[f].label} <span className="count">{count(f)}</span>
              </button>
            ))}
          </div>
        </div>
        {filter !== 'all' && (
          <p className="hint">
            These stories were picked by the reasoner, not by an editor: {FLAG_INFO[filter].explain}.
          </p>
        )}
        <NewsGrid news={filtered} />
      </section>
    </>
  )
}
