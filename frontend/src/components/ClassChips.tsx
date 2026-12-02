import { Link } from 'react-router'
import type { Classification } from '../types'

/** Shows which classes are written in the ontology and which the reasoner added. */
export function ClassChips({ types, title = 'How the ontology sees this' }: { types: Classification; title?: string }) {
  return (
    <aside className="reasoner-box">
      <h4>{title}</h4>
      <p>
        <span className="chip-caption">Stated in the ontology:</span>{' '}
        {types.asserted.map(c => (
          <Link key={c.id} to={`/ontology?class=${c.id}`} className="chip chip-asserted">{c.label}</Link>
        ))}
      </p>
      <p>
        <span className="chip-caption">Inferred by the reasoner:</span>{' '}
        {types.inferred.length === 0
          ? <span className="muted">nothing extra</span>
          : types.inferred.map(c => (
            <Link key={c.id} to={`/ontology?class=${c.id}`} className="chip chip-inferred">{c.label}</Link>
          ))}
      </p>
    </aside>
  )
}
