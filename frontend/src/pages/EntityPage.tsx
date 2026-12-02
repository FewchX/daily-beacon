import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import { api, useApi } from '../api'
import { ClassChips } from '../components/ClassChips'
import { EntityLink, EntityList } from '../components/EntityLink'
import { NewsGrid } from '../components/NewsCard'
import { PlaceChain } from '../components/PlaceChain'
import { ErrorMessage, Loading } from '../components/Status'
import type { Entity, NewsCard, ReaderComment, Ref } from '../types'

const KIND_NAMES: Record<string, string> = {
  person: 'Person', organisation: 'Organisation', event: 'Event', place: 'Place',
  section: 'Section', tag: 'Tag', other: 'Ontology entity',
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="entity-block">
      <h2 className="section-heading">{title}</h2>
      {children}
    </section>
  )
}

function Stories({ title, news }: { title: string; news?: NewsCard[] }) {
  if (!news || news.length === 0) return null
  return <Block title={`${title} (${news.length})`}><NewsGrid news={news} /></Block>
}

function Refs({ title, items }: { title: string; items?: Ref[] }) {
  if (!items || items.length === 0) return null
  return <Block title={title}><p><EntityList items={items} /></p></Block>
}

function Comments({ comments }: { comments?: ReaderComment[] }) {
  if (!comments || comments.length === 0) return null
  return (
    <Block title="Comments">
      {comments.map(c => (
        <blockquote key={c.id} className="comment">
          <p>{c.text}</p>
          <footer>on <EntityLink entity={c.on} /></footer>
        </blockquote>
      ))}
    </Block>
  )
}

function Facts({ e }: { e: Entity }) {
  const rows: [string, ReactNode][] = []
  if (e.organisation) rows.push(['Works for', <EntityLink entity={e.organisation} />])
  if (e.place && e.place.length > 0) {
    const label = e.kind === 'place' ? 'Located in' : e.kind === 'event' ? 'Took place in' : 'Based in'
    const chain = e.kind === 'place' ? e.place.slice(1) : e.place
    if (chain.length > 0) rows.push([label, <PlaceChain places={chain} />])
  }
  if (e.capital) rows.push(['Capital', <EntityLink entity={e.capital} />])
  if (e.founded) rows.push(['Founded', String(e.founded)])
  if (e.url) rows.push(['Website', <span className="mono">{e.url}</span>])
  if (e.publishedCount) rows.push(['Publishes', `${e.publishedCount} stories on this site`])
  if (rows.length === 0) return null
  return (
    <dl className="facts">
      {rows.map(([k, v]) => (
        <div key={k}><dt>{k}</dt><dd>{v}</dd></div>
      ))}
    </dl>
  )
}

export function EntityPage() {
  const { id = '' } = useParams()
  const entity = useApi(() => api.entity(id), [id])

  if (entity.loading) return <Loading />
  if (entity.error) return <ErrorMessage error={entity.error} />
  const e = entity.data!

  return (
    <div className="entity">
      <header className="page-header">
        <p className="kicker">{KIND_NAMES[e.kind] ?? 'Entity'}{e.type && ` · ${e.type}`}</p>
        <h1 className="page-title">{e.label}</h1>
        {e.description && <p className="standfirst">{e.description}</p>}
      </header>

      <div className="entity-layout">
        <div>
          <Facts e={e} />
          <Stories title="Written by" news={e.wrote} />
          <Stories title="Interviewed in" news={e.interviewedIn} />
          <Stories title="Mentioned in" news={e.mentionedIn} />
          <Stories title="Edited by" news={e.edited} />
          <Stories title="Coverage" news={e.coverage} />
          <Stories title="Source for" news={e.sourceOf} />
          <Stories title={e.kind === 'place' ? 'Stories about events here' : 'Stories'} news={e.news} />
          <Comments comments={e.comments} />
          {e.kind === 'other' && (
            <p>This is part of the ontology’s vocabulary. See it on the <Link to={`/ontology?class=${e.id}`}>Ontology page</Link>.</p>
          )}
        </div>
        <aside>
          <ClassChips types={e.types} />
          <Refs title="Takes part in" items={e.kind === 'person' ? e.events : undefined} />
          <Refs title="Participants" items={e.participants} />
          <Refs title="People" items={e.people} />
          <Refs title="Places inside" items={e.contains} />
          <Refs title="Organisations here" items={e.organisations} />
          <Refs title="Events here" items={e.kind === 'place' ? e.events : undefined} />
        </aside>
      </div>
    </div>
  )
}
