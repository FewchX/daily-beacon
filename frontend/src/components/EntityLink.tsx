import type { ReactNode } from 'react'
import { Link } from 'react-router'
import type { Ref } from '../types'

/** Where an entity of the ontology is shown on the site (null: it has no page). */
export function entityPath(entity: Pick<Ref, 'id' | 'kind'>): string | null {
  switch (entity.kind) {
    case 'news':
      return `/news/${entity.id}`
    case 'section':
      return `/section/${entity.id}`
    case 'media':
    case 'comment':
      return null
    default:
      return `/entity/${entity.id}`
  }
}

/** Path for a bare ontology id, e.g. from a SPARQL result. */
export function idPath(id: string): string {
  return id.startsWith('news_') ? `/news/${id}` : `/entity/${id}`
}

export function EntityLink({ entity, children }: { entity: Ref | null | undefined; children?: ReactNode }) {
  if (!entity) return null
  const path = entityPath(entity)
  const content = children ?? entity.label
  return path ? <Link to={path}>{content}</Link> : <span>{content}</span>
}

/** "Emily Clarke, Oliver Bennett and Lucy Moore" with links. */
export function EntityList({ items }: { items: Ref[] }) {
  return (
    <>
      {items.map((item, i) => (
        <span key={item.id}>
          {i > 0 && (i === items.length - 1 ? ' and ' : ', ')}
          <EntityLink entity={item} />
        </span>
      ))}
    </>
  )
}
