import { Link } from 'react-router'
import type { ApiError } from '../api'

export function Loading({ what = 'Loading' }: { what?: string }) {
  return <p className="status muted" role="status">{what}…</p>
}

export function ErrorMessage({ error }: { error: ApiError }) {
  if (error.status === 404) {
    return (
      <div className="status error">
        <h2>Not found</h2>
        <p>{error.message}</p>
        <p><Link to="/">Back to the front page</Link></p>
      </div>
    )
  }
  return (
    <div className="status error" role="alert">
      <strong>Something went wrong.</strong> {error.message}
    </div>
  )
}
