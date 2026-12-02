import { useEffect, useState } from 'react'
import type {
  AskResponse, CountedRef, DocumentHit, DocumentInfo, Entity, FlagName, Health, NewsCard, NewsDetail,
  OntologyData, SparqlExample, SparqlResult,
} from './types'

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...init?.headers },
    })
  } catch {
    throw new ApiError(0, 'Cannot reach the backend. Is it running on port 8000?')
  }
  if (response.status === 401) {
    // on the hosted site nginx asks for a password before the chat (the browser shows its own login window)
    throw new ApiError(401, 'The chat needs a password. Ask again and enter it when the browser asks for it.')
  }
  if (!response.ok) {
    let detail: string | null = null
    try {
      const body = await response.json()
      detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
      // not a FastAPI error: usually the Vite proxy could not reach the backend
    }
    throw new ApiError(response.status, detail ?? 'The backend did not answer. Is it running on port 8000?')
  }
  return response.json() as Promise<T>
}

export interface NewsFilter {
  section?: string
  tag?: string
  author?: string
  q?: string
  flag?: FlagName
  limit?: number
}

function query(params: object): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export const api = {
  health: () => request<Health>('/api/health'),
  news: (filter: NewsFilter = {}) => request<NewsCard[]>(`/api/news${query(filter)}`),
  newsItem: (id: string) => request<NewsDetail>(`/api/news/${encodeURIComponent(id)}`),
  sections: () => request<CountedRef[]>('/api/sections'),
  tags: () => request<CountedRef[]>('/api/tags'),
  entity: (id: string) => request<Entity>(`/api/entities/${encodeURIComponent(id)}`),
  ontology: () => request<OntologyData>('/api/ontology'),
  documents: () => request<DocumentInfo[]>('/api/documents'),
  searchDocuments: (q: string) => request<DocumentHit[]>(`/api/documents/search${query({ q })}`),
  sparqlExamples: () => request<SparqlExample[]>('/api/sparql/examples'),
  sparql: (queryText: string) =>
    request<SparqlResult>('/api/sparql', { method: 'POST', body: JSON.stringify({ query: queryText }) }),
  ask: (question: string) =>
    request<AskResponse>('/api/ask', { method: 'POST', body: JSON.stringify({ question }) }),
}

export interface Loadable<T> {
  data: T | null
  error: ApiError | null
  loading: boolean
}

/** Load data when the component mounts and whenever `deps` change. */
export function useApi<T>(load: () => Promise<T>, deps: unknown[]): Loadable<T> {
  const [state, setState] = useState<Loadable<T>>({ data: null, error: null, loading: true })

  useEffect(() => {
    let active = true
    setState(s => ({ ...s, loading: true, error: null }))
    load()
      .then(data => active && setState({ data, error: null, loading: false }))
      .catch((error: unknown) => {
        if (!active) return
        const err = error instanceof ApiError ? error : new ApiError(0, String(error))
        setState({ data: null, error: err, loading: false })
      })
    return () => {
      active = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)

  return state
}
