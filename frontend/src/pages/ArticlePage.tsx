import { Link, useParams } from 'react-router'
import { api, useApi } from '../api'
import { Badges } from '../components/Badges'
import { ClassChips } from '../components/ClassChips'
import { EntityLink } from '../components/EntityLink'
import { Kicker, NewsCard } from '../components/NewsCard'
import { PlaceChain } from '../components/PlaceChain'
import { ErrorMessage, Loading } from '../components/Status'
import { formatDate, formatDuration, formatNumber, paragraphs } from '../format'
import type { Media, Ref } from '../types'

function MediaFigure({ media }: { media: Media }) {
  const caption = media.label.replace(/^(Photo|Video|Audio):\s*/, '')
  const tag = media.kind === 'Audio' ? 'Podcast' : media.kind
  return (
    <figure className={`media media-${media.kind.toLowerCase()}`}>
      <div className="media-frame" aria-hidden="true">
        <span className="media-tag">{tag}</span>
        {media.durationSeconds !== null && <span className="media-duration">{formatDuration(media.durationSeconds)}</span>}
      </div>
      <figcaption>{caption}</figcaption>
    </figure>
  )
}

function PeopleBox({ title, items }: { title: string; items: Ref[] }) {
  if (items.length === 0) return null
  return (
    <div className="side-box">
      <h4>{title}</h4>
      <ul className="plain-list">
        {items.map(r => (
          <li key={r.id}>
            <EntityLink entity={r} /> <span className="muted small">{r.type}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function ArticlePage() {
  const { id = '' } = useParams()
  const article = useApi(() => api.newsItem(id), [id])

  if (article.loading) return <Loading what="Loading the story" />
  if (article.error) return <ErrorMessage error={article.error} />
  const a = article.data!

  return (
    <article className="article">
      <Kicker news={a} />
      <h1 className="article-title">{a.title}</h1>
      {a.summary && <p className="standfirst">{a.summary}</p>}
      <div className="byline">
        <span>By <EntityLink entity={a.author} /></span>
        {a.editor && <span>Edited by <EntityLink entity={a.editor} /></span>}
        <span>{formatDate(a.date, true)}</span>
        {a.readingTime !== null && <span>{a.readingTime} min read</span>}
        {a.views !== null && <span>{formatNumber(a.views)} views</span>}
        <Badges flags={a.flags} />
      </div>

      <div className="article-layout">
        <div className="article-main">
          {a.media.map(m => <MediaFigure key={m.id} media={m} />)}
          <div className="article-body">
            {paragraphs(a.body).map((p, i) => <p key={i}>{p}</p>)}
          </div>
          {a.source && (
            <p className="source-note">Additional reporting by <EntityLink entity={a.source} />.</p>
          )}
          {a.tags.length > 0 && (
            <p className="tag-list">
              {a.tags.map(t => <Link key={t.id} to={`/entity/${t.id}`} className="tag">{t.label}</Link>)}
            </p>
          )}

          <section className="comments">
            <h2 className="section-heading">Comments ({a.comments.length})</h2>
            {a.comments.length === 0
              ? <p className="muted">No comments yet.</p>
              : a.comments.map(c => (
                <blockquote key={c.id} className="comment">
                  <p>{c.text}</p>
                  <footer><EntityLink entity={c.author} /></footer>
                </blockquote>
              ))}
          </section>
        </div>

        <aside className="article-aside">
          {a.event && (
            <div className="side-box">
              <h4>Event</h4>
              <p><EntityLink entity={a.event} /> <span className="muted small">{a.event.type}</span></p>
              {a.event.place.length > 0 && <p className="small"><PlaceChain places={a.event.place} /></p>}
            </div>
          )}
          <PeopleBox title="Interview with" items={a.interviewees} />
          <PeopleBox title="In this story" items={a.mentions} />
          <ClassChips types={a.reasoner} title="How the reasoner classified this story" />
          {a.related.length > 0 && (
            <div className="side-box">
              <h4>Read more</h4>
              {a.related.map(r => <NewsCard key={r.id} news={r} variant="compact" />)}
            </div>
          )}
        </aside>
      </div>
    </article>
  )
}
