import { useState, type FormEvent } from 'react'
import { Link, NavLink, Outlet, useNavigate } from 'react-router'
import { api, useApi } from '../api'
import { formatToday } from '../format'

function SearchBox() {
  const navigate = useNavigate()
  const [text, setText] = useState('')

  function submit(e: FormEvent) {
    e.preventDefault()
    const q = text.trim()
    if (q) navigate(`/search?q=${encodeURIComponent(q)}`)
  }

  return (
    <form className="search-box" onSubmit={submit} role="search">
      <input
        type="search"
        placeholder="Search stories"
        aria-label="Search stories"
        value={text}
        onChange={e => setText(e.target.value)}
        maxLength={100}
      />
    </form>
  )
}

export function Layout() {
  const sections = useApi(() => api.sections(), [])

  return (
    <div className="page">
      <header className="masthead">
        <div className="masthead-top">
          <span className="masthead-date">{formatToday()}</span>
          <span className="masthead-motto">Fictional news from around Britain, told by an ontology</span>
          <SearchBox />
        </div>
        <Link to="/" className="masthead-title">The Daily Beacon</Link>
      </header>

      <nav className="nav" aria-label="Sections">
        <NavLink to="/" end>Home</NavLink>
        {sections.data?.map(s => (
          <NavLink key={s.id} to={`/section/${s.id}`}>{s.label}</NavLink>
        ))}
        <NavLink to="/weekly">Weekly</NavLink>
        <span className="nav-spacer" />
        <NavLink to="/ask" className="nav-feature">Ask the Beacon</NavLink>
        <NavLink to="/ontology" className="nav-feature">Ontology</NavLink>
      </nav>

      <main className="content">
        <Outlet />
      </main>

      <footer className="footer">
        <p>
          The Daily Beacon is a student project. Every story, person and organisation is fictional.
          The stories come from the OWL ontology <code>news-ontology.owl</code>, and labels such as
          “Breaking” and “Long read” are inferred by the HermiT reasoner. The shorter news of
          The Beacon Weekly come from ten PDF issues.
        </p>
      </footer>
    </div>
  )
}
