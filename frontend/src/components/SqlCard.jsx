import { useState } from 'react'
import { Copy, Download, Play, BarChart3, ChevronDown, ChevronUp } from 'lucide-react'
import Card from './ui/Card'
import Button from './ui/Button'
import { useToast } from './ui/Toast'
import './SqlCard.css'

export default function SqlCard({
  sql,
  rows = [],
  columns = [],
  executionTimeMs,
  onRun,
  onGenerateChart,
  running = false,
}) {
  const [expanded, setExpanded] = useState(true)
  const toast = useToast()

  const copySql = async () => {
    await navigator.clipboard.writeText(sql)
    toast.success('SQL copied')
  }

  const downloadCsv = () => {
    if (!rows.length) return
    const header = columns.join(',')
    const body = rows.map(r => columns.map(c => JSON.stringify(r[c] ?? '')).join(',')).join('\n')
    const blob = new Blob([`${header}\n${body}`], { type: 'text/csv' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'query_results.csv'
    a.click()
    URL.revokeObjectURL(url)
    toast.success('CSV downloaded')
  }

  return (
    <Card className="sql-card" padding="none">
      <div className="sql-card-header">
        <span className="sql-card-label">SQL Query</span>
        <div className="sql-card-header-actions">
          <button className="sql-icon-btn" onClick={copySql} title="Copy SQL">
            <Copy size={14} />
          </button>
          <button className="sql-icon-btn" onClick={() => setExpanded(e => !e)} title="Toggle">
            {expanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
        </div>
      </div>

      {expanded && (
        <pre className="sql-card-code"><code>{sql}</code></pre>
      )}

      {rows.length > 0 && (
        <>
          <div className="sql-card-meta">
            <span>{rows.length} rows</span>
            {executionTimeMs != null && <span>{executionTimeMs}ms</span>}
          </div>
          <div className="sql-card-table-wrap">
            <table className="sql-card-table">
              <thead>
                <tr>{columns.map(c => <th key={c}>{c}</th>)}</tr>
              </thead>
              <tbody>
                {rows.slice(0, 50).map((r, i) => (
                  <tr key={i}>{columns.map(c => <td key={c}>{String(r[c] ?? '')}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      <div className="sql-card-footer">
        {onRun && (
          <Button size="sm" variant="secondary" icon={Play} onClick={onRun} loading={running}>
            Run Again
          </Button>
        )}
        {rows.length > 0 && (
          <Button size="sm" variant="secondary" icon={Download} onClick={downloadCsv}>
            Download CSV
          </Button>
        )}
        {onGenerateChart && rows.length > 0 && (
          <Button size="sm" variant="secondary" icon={BarChart3} onClick={onGenerateChart}>
            Generate Chart
          </Button>
        )}
      </div>
    </Card>
  )
}
