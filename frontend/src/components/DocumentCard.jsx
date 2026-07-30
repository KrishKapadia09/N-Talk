import { FileText, Trash2, MessageSquare, ExternalLink } from 'lucide-react'
import Card from './ui/Card'
import './DocumentCard.css'

function timeAgo(dateStr) {
  const diff = Date.now() - new Date(dateStr).getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins}m ago`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  return `${days}d ago`
}

export default function DocumentCard({ doc, onAsk, onOpen, onDelete }) {
  return (
    <Card hoverable padding="none" className="doc-card">
      <div className="doc-card-body">
        <div className="doc-card-icon"><FileText size={20} /></div>
        <div className="doc-card-info">
          <div className="doc-card-name" title={doc.name}>{doc.name}</div>
          <div className="doc-card-meta">
            {timeAgo(doc.uploaded_at || doc.created_at)} · {doc.pages ? `${doc.pages} pages` : `${doc.chunks} chunks`}
          </div>
        </div>
      </div>
      <div className="doc-card-actions">
        {onAsk && (
          <button className="doc-card-action" onClick={() => onAsk(doc)} title="Ask about this document">
            <MessageSquare size={14} /> Ask
          </button>
        )}
        {onOpen && (
          <button className="doc-card-action" onClick={() => onOpen(doc)} title="Open">
            <ExternalLink size={14} /> Open
          </button>
        )}
        {onDelete && (
          <button className="doc-card-action doc-card-action-danger" onClick={() => onDelete(doc.id)} title="Delete">
            <Trash2 size={14} />
          </button>
        )}
      </div>
    </Card>
  )
}
