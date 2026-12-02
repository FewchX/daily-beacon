import { Link } from 'react-router'
import { formatDate, formatNumber } from '../format'
import type { NewsCard as NewsCardData } from '../types'
import { Badges } from './Badges'
import { EntityLink } from './EntityLink'

type Variant = 'lead' | 'standard' | 'compact'

export function Kicker({ news }: { news: NewsCardData }) {
  return (
    <div className="kicker">
      <EntityLink entity={news.section} />
      {news.kind !== 'NewsArticle' && <span className="kicker-kind"> · {news.kindLabel}</span>}
    </div>
  )
}

export function NewsCard({ news, variant = 'standard' }: { news: NewsCardData; variant?: Variant }) {
  return (
    <article className={`card card-${variant}`}>
      {variant !== 'compact' && <Kicker news={news} />}
      <h3 className="card-title">
        <Link to={`/news/${news.id}`}>{news.title}</Link>
      </h3>
      {variant !== 'compact' && news.summary && <p className="card-summary">{news.summary}</p>}
      <div className="card-meta">
        <Badges flags={news.flags} />
        {variant !== 'compact' && news.author && <span>{news.author.label}</span>}
        <span>{formatDate(news.date)}</span>
        {variant === 'lead' && news.readingTime !== null && <span>{news.readingTime} min read</span>}
        {variant === 'compact' && news.views !== null && <span>{formatNumber(news.views)} views</span>}
      </div>
    </article>
  )
}

export function NewsGrid({ news, empty = 'No stories here yet.' }: { news: NewsCardData[]; empty?: string }) {
  if (news.length === 0) return <p className="muted">{empty}</p>
  return (
    <div className="news-grid">
      {news.map(n => <NewsCard key={n.id} news={n} />)}
    </div>
  )
}
