import { useEffect } from 'react'
import { BrowserRouter, Route, Routes, useLocation } from 'react-router'
import { Layout } from './components/Layout'
import { ArticlePage } from './pages/ArticlePage'
import { AskPage } from './pages/AskPage'
import { EntityPage } from './pages/EntityPage'
import { HomePage } from './pages/HomePage'
import { NotFoundPage } from './pages/NotFoundPage'
import { OntologyPage } from './pages/OntologyPage'
import { SearchPage } from './pages/SearchPage'
import { SectionPage } from './pages/SectionPage'
import { WeeklyPage } from './pages/WeeklyPage'

function ScrollToTop() {
  const { pathname } = useLocation()
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])
  return null
}

export function App() {
  return (
    <BrowserRouter>
      <ScrollToTop />
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<HomePage />} />
          <Route path="section/:id" element={<SectionPage />} />
          <Route path="news/:id" element={<ArticlePage />} />
          <Route path="entity/:id" element={<EntityPage />} />
          <Route path="search" element={<SearchPage />} />
          <Route path="weekly" element={<WeeklyPage />} />
          <Route path="ask" element={<AskPage />} />
          <Route path="ontology" element={<OntologyPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
