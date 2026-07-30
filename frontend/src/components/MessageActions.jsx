import { useState } from 'react'
import { Pencil, RefreshCw, Trash2, ThumbsUp, ThumbsDown, Share2 } from 'lucide-react'
import axios from 'axios'
import { API_BASE } from '../utils/deployment'
import { useToast } from './ui/Toast'
import './MessageActions.css'

export default function MessageActions({
  role,
  content,
  messageId,
  initialFeedback = null,
  onEdit,
  onRegenerate,
  onDelete,
  onShare,
}) {
  const toast = useToast()
  const [feedback, setFeedback] = useState(initialFeedback)

  const sendFeedback = async (value) => {
    const next = feedback === value ? null : value // click again to clear
    setFeedback(next)
    try {
      await axios.put(`${API_BASE}/chat/messages/${messageId}/feedback`, { feedback: next }, { withCredentials: true })
    } catch {
      setFeedback(feedback) // revert on failure
      toast.error('Could not save feedback')
    }
  }

  return (
    <div className="msg-actions">
      {role === 'user' && onEdit && (
        <button className="msg-action-btn" onClick={onEdit} title="Edit" aria-label="Edit message">
          <Pencil size={14} />
        </button>
      )}

      {role === 'assistant' && onRegenerate && (
        <button className="msg-action-btn" onClick={onRegenerate} title="Regenerate" aria-label="Regenerate response">
          <RefreshCw size={14} />
        </button>
      )}

      {role === 'assistant' && messageId && (
        <>
          <button
            className={`msg-action-btn ${feedback === 'up' ? 'msg-action-active-up' : ''}`}
            onClick={() => sendFeedback('up')}
            title="Good response" aria-label="Mark response as good"
          >
            <ThumbsUp size={14} />
          </button>
          <button
            className={`msg-action-btn ${feedback === 'down' ? 'msg-action-active-down' : ''}`}
            onClick={() => sendFeedback('down')}
            title="Bad response" aria-label="Mark response as bad"
          >
            <ThumbsDown size={14} />
          </button>
        </>
      )}

      {onShare && (
        <button className="msg-action-btn" onClick={onShare} title="Share" aria-label="Share message">
          <Share2 size={14} />
        </button>
      )}

      {role === 'user' && onDelete && (
        <button className="msg-action-btn msg-action-danger" onClick={onDelete} title="Delete" aria-label="Delete message">
          <Trash2 size={14} />
        </button>
      )}
    </div>
  )
}
