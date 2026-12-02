import { Link } from 'react-router'

export function NotFoundPage() {
  return (
    <div className="status">
      <h1 className="page-title">Page not found</h1>
      <p><Link to="/">Back to the front page</Link></p>
    </div>
  )
}
