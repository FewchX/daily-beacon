import { useMemo, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api, useApi } from '../api'
import { SparqlSandbox } from '../components/SparqlSandbox'
import { ErrorMessage, Loading } from '../components/Status'
import { formatNumber } from '../format'
import type { OntologyClass, OntologyData } from '../types'

type Tab = 'classes' | 'properties' | 'sparql'
const TABS: { id: Tab; label: string }[] = [
  { id: 'classes', label: 'Classes' },
  { id: 'properties', label: 'Properties' },
  { id: 'sparql', label: 'SPARQL sandbox' },
]

interface Edge {
  id: string
  inferred: boolean
}

function instancesQuery(classId: string): string {
  return `SELECT ?individual ?label
WHERE {
  ?individual a :${classId} .
  OPTIONAL { ?individual rdfs:label ?label }
}
ORDER BY ?individual`
}

function ClassTree({ classes, selected, showInferred, onSelect }: {
  classes: OntologyClass[]
  selected: string | null
  showInferred: boolean
  onSelect: (id: string) => void
}) {
  const byId = useMemo(() => new Map(classes.map(c => [c.id, c])), [classes])
  const children = useMemo(() => {
    const map = new Map<string, Edge[]>()
    for (const c of classes) {
      for (const p of c.parents) {
        if (p.inferred && !showInferred) continue
        map.set(p.id, [...(map.get(p.id) ?? []), { id: c.id, inferred: p.inferred }])
      }
    }
    for (const list of map.values()) list.sort((a, b) => a.id.localeCompare(b.id))
    return map
  }, [classes, showInferred])
  const roots = classes.filter(c => c.parents.every(p => p.inferred)).map(c => c.id).sort()

  function renderNode(edge: Edge, depth: number): ReactNode {
    const c = byId.get(edge.id)
    if (!c) return null
    const kids = depth < 8 ? children.get(c.id) ?? [] : []
    return (
      <li key={edge.id} className={edge.inferred ? 'tree-inferred' : ''}>
        <button
          type="button"
          className={`tree-node ${selected === c.id ? 'selected' : ''}`}
          onClick={() => onSelect(c.id)}
        >
          {c.label}
        </button>
        {c.defined && <span className="defined-mark" title="Defined class: the reasoner decides who belongs here">≡</span>}
        {edge.inferred && <span className="chip chip-inferred small">inferred</span>}
        <span className="tree-count" title="individuals, including inferred ones">{c.instances || ''}</span>
        {kids.length > 0 && (
          <ul>{kids.map(k => renderNode(k, depth + 1))}</ul>
        )}
      </li>
    )
  }

  return (
    <ul className="tree">
      {roots.map(id => renderNode({ id, inferred: false }, 0))}
    </ul>
  )
}

function ClassDetails({ cls, all }: { cls: OntologyClass; all: OntologyClass[] }) {
  const label = (id: string) => all.find(c => c.id === id)?.label ?? id
  const subclasses = all.filter(c => c.parents.some(p => p.id === cls.id))
  const inferredCount = cls.instances - cls.assertedInstances
  return (
    <div className="side-box class-details">
      <p className="kicker">{cls.defined ? 'Defined class' : 'Class'}</p>
      <h3>{cls.label}</h3>
      {cls.comment && <p>{cls.comment}</p>}
      {cls.parents.length > 0 && (
        <p>
          <strong>Subclass of:</strong>{' '}
          {cls.parents.map(p => (
            <Link key={p.id} to={`/ontology?class=${p.id}`} className={`chip ${p.inferred ? 'chip-inferred' : 'chip-asserted'}`}>
              {label(p.id)}{p.inferred && ' (inferred)'}
            </Link>
          ))}
        </p>
      )}
      {subclasses.length > 0 && (
        <p>
          <strong>Subclasses:</strong>{' '}
          {subclasses.map(c => {
            const inferred = c.parents.find(p => p.id === cls.id)?.inferred
            return (
              <Link key={c.id} to={`/ontology?class=${c.id}`} className={`chip ${inferred ? 'chip-inferred' : 'chip-asserted'}`}>
                {c.label}{inferred && ' (inferred)'}
              </Link>
            )
          })}
        </p>
      )}
      <p>
        <strong>Individuals:</strong> {cls.instances}
        {inferredCount > 0 && <> ({cls.assertedInstances} stated, {inferredCount} inferred)</>}
      </p>
      {cls.instances > 0 && (
        <Link className="button button-small" to={`/ontology?tab=sparql&q=${encodeURIComponent(instancesQuery(cls.id))}`}>
          List them with SPARQL
        </Link>
      )}
    </div>
  )
}

function ClassesTab({ data, selected }: { data: OntologyData; selected: string | null }) {
  const [, setParams] = useSearchParams()
  const [showInferred, setShowInferred] = useState(true)
  const current = data.classes.find(c => c.id === selected) ?? null
  return (
    <div className="ontology-layout">
      <div>
        <label className="toggle">
          <input type="checkbox" checked={showInferred} onChange={e => setShowInferred(e.target.checked)} />
          Show subclass links inferred by the reasoner
        </label>
        <ClassTree
          classes={data.classes}
          selected={selected}
          showInferred={showInferred}
          onSelect={id => setParams({ class: id })}
        />
      </div>
      <aside>
        {current
          ? <ClassDetails cls={current} all={data.classes} />
          : <p className="muted">Pick a class to see its details. ≡ marks a defined class: membership in it is worked out by the reasoner.</p>}
      </aside>
    </div>
  )
}

function PropertiesTab({ data }: { data: OntologyData }) {
  return (
    <div className="table-scroll">
      <table className="result-table props-table">
        <thead>
          <tr><th>Property</th><th>Domain</th><th>Range</th><th>Characteristics</th><th>Inverse / parent</th></tr>
        </thead>
        <tbody>
          {data.properties.map(p => (
            <tr key={p.id} title={p.comment ?? ''}>
              <td><span className="mono">{p.id}</span> <span className="muted small">{p.kind}</span></td>
              <td>{p.domain.join(', ')}</td>
              <td>{p.range.join(', ')}</td>
              <td>{p.characteristics.join(', ')}</td>
              <td>
                {p.inverseOf && <>inverse of <span className="mono">{p.inverseOf}</span></>}
                {p.subPropertyOf.length > 0 && <>sub-property of <span className="mono">{p.subPropertyOf.join(', ')}</span></>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function OntologyPage() {
  const [params] = useSearchParams()
  const ontology = useApi(() => api.ontology(), [])
  const selected = params.get('class')
  const q = params.get('q')
  const tab: Tab = (params.get('tab') as Tab | null) ?? (q ? 'sparql' : 'classes')

  if (ontology.loading) return <Loading what="Loading the ontology" />
  if (ontology.error) return <ErrorMessage error={ontology.error} />
  const data = ontology.data!
  const s = data.stats

  return (
    <div>
      <header className="page-header">
        <h1 className="page-title">The ontology behind the site</h1>
        <p className="standfirst">
          Every page on this site is read from <code>news-ontology.owl</code>. The HermiT reasoner adds facts that
          are not written down, for example that a story is “breaking news” or that Manchester is in the United Kingdom.
        </p>
      </header>

      <div className="stats">
        {[
          ['Classes', s.classes], ['Object properties', s.objectProperties], ['Datatype properties', s.datatypeProperties],
          ['Individuals', s.individuals], ['Stated facts', s.assertedTriples], ['Inferred facts', s.inferredTriples],
        ].map(([label, value]) => (
          <div key={label} className="stat">
            <span className="stat-value">{formatNumber(value as number)}</span>
            <span className="stat-label">{label}</span>
          </div>
        ))}
      </div>

      <nav className="tabs">
        {TABS.map(t => (
          <Link key={t.id} to={`/ontology?tab=${t.id}`} className={`tab ${tab === t.id ? 'active' : ''}`}>{t.label}</Link>
        ))}
      </nav>

      {tab === 'classes' && <ClassesTab data={data} selected={selected} />}
      {tab === 'properties' && <PropertiesTab data={data} />}
      {tab === 'sparql' && <SparqlSandbox key={q ?? ''} initialQuery={q ?? undefined} />}
    </div>
  )
}
