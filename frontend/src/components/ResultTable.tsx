import { Link } from 'react-router'
import type { Cell } from '../types'
import { idPath } from './EntityLink'

function CellView({ cell }: { cell: Cell | null }) {
  if (!cell) return <span className="muted">—</span>
  if (cell.id) return <Link to={idPath(cell.id)}>{cell.value}</Link>
  return <>{cell.value}</>
}

export function ResultTable({ columns, rows }: { columns: string[]; rows: (Cell | null)[][] }) {
  if (rows.length === 0) return <p className="muted">No rows.</p>
  return (
    <div className="table-scroll">
      <table className="result-table">
        <thead>
          <tr>{columns.map(c => <th key={c}>?{c}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {row.map((cell, j) => <td key={j}><CellView cell={cell} /></td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
