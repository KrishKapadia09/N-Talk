import { useEffect, useMemo, useState } from 'react'
import { Search, Pin, PinOff, Trash2 } from 'lucide-react'
import axios from 'axios'
import { API_BASE } from '../utils/deployment'
import { useToast } from './ui/Toast'
import './SessionHistory.css'

async function togglePinOnServer(id, pinned) {
  await axios.put(`${API_BASE}/chat/sessions/${id}/pin`, { pinned }, { withCredentials: true })
}

function bucketFor(dateStr) {
  const date = new Date(dateStr)
  const now = new Date()
  const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate())
  const today = startOfDay(now)
  const target = startOfDay(date)
  const diffDays = Math.round((today - target) / 86400000)

  if (diffDays <= 0) return 'Today'
  if (diffDays === 1) return 'Yesterday'
  if (diffDays <= 7) return 'Last Week'
  if (diffDays <= 30) return 'Last Month'
  return 'Older'
}

const BUCKET_ORDER = ['Today', 'Yesterday', 'Last Week', 'Last Month', 'Older']

const MODE_LABEL = { sql: 'SQL', document: 'Document', chat: 'Chat' }

export default function SessionHistory({
  sessions,
  activeSessionId,
  onOpen,
  onDelete,
  onPinChange,
  loading,
}) {
  const [query, setQuery] = useState('')
  // "Older" is the one bucket with no natural cap — a year of daily use
  // dumps hundreds of rows in there at once. Page it instead of rendering
  // all of them; other buckets (Today/Last Week/etc.) stay naturally small.
  const OLDER_PAGE_SIZE = 20
  const [olderVisibleCount, setOlderVisibleCount] = useState(OLDER_PAGE_SIZE)
  const toast = useToast()

  const togglePin = async (session, e) => {
    e.stopPropagation()
    const nextPinned = !session.pinned
    try {
      await togglePinOnServer(session.id, nextPinned)
      onPinChange?.(session.id, nextPinned)
    } catch {
      toast.error('Could not update pin')
    }
  }

  const filtered = useMemo(() => {
    if (!query.trim()) return sessions
    const q = query.toLowerCase()
    return sessions.filter(s => s.title.toLowerCase().includes(q))
  }, [sessions, query])

  useEffect(() => {
    setOlderVisibleCount(OLDER_PAGE_SIZE)
  }, [query])

  const pinnedSessions = filtered.filter(s => s.pinned)
  const unpinnedSessions = filtered.filter(s => !s.pinned)

  const grouped = useMemo(() => {
    const groups = {}
    for (const s of unpinnedSessions) {
      const bucket = bucketFor(s.updated_at || s.created_at)
      if (!groups[bucket]) groups[bucket] = []
      groups[bucket].push(s)
    }
    return groups
  }, [unpinnedSessions])

  const handleItemKeyDown = (e, s) => {
    // A div with role="button" doesn't get native keyboard activation —
    // only a real <button> does. Without this, keyboard/screen-reader
    // users can Tab onto a session row but Enter/Space silently does
    // nothing, even though it's clickable and focusable.
    if ((e.key === 'Enter' || e.key === ' ') && !loading) {
      e.preventDefault()
      onOpen(s)
    }
  }

  const renderItem = (s, isPinned) => (
    <div
      key={s.id}
      className={`history-item ${s.id === activeSessionId ? 'active' : ''}`}
      onClick={() => !loading && onOpen(s)}
      onKeyDown={(e) => handleItemKeyDown(e, s)}
      role="button"
      tabIndex={0}
      aria-current={s.id === activeSessionId ? 'true' : undefined}
      aria-label={`${MODE_LABEL[s.mode] || 'Chat'} session: ${s.title}`}
    >
      <div className="history-title">
        {s.title}
      </div>
      <div className="history-meta">{s.mode.toUpperCase()}</div>
      <div className="history-actions">
        <button
          className="history-pin-btn"
          onClick={(e) => togglePin(s, e)}
          title={isPinned ? 'Unpin' : 'Pin'}
          aria-label={isPinned ? `Unpin session: ${s.title}` : `Pin session: ${s.title}`}
        >
          {isPinned ? <PinOff size={13} aria-hidden="true" /> : <Pin size={13} aria-hidden="true" />}
        </button>
        <button
          className="history-delete-btn"
          onClick={(e) => { e.stopPropagation(); onDelete(s.id) }}
          disabled={loading}
          title="Delete session"
          aria-label={`Delete session: ${s.title}`}
        >
          <Trash2 size={13} aria-hidden="true" />
        </button>
      </div>
    </div>
  )

  return (
    <div className="history">
      <div className="history-search">
        <Search size={14} className="history-search-icon" aria-hidden="true" />
        <input
          type="text"
          placeholder="Search chats..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="history-search-input"
          aria-label="Search chat history"
        />
      </div>

      <div className="history-list">
        {sessions.length === 0 && (
          <div className="history-empty">No sessions yet</div>
        )}

        {sessions.length > 0 && filtered.length === 0 && (
          <div className="history-empty">No matches</div>
        )}

        {pinnedSessions.length > 0 && (
          <div className="history-group">
            <div className="history-group-label">Pinned</div>
            {pinnedSessions.map(s => renderItem(s, true))}
          </div>
        )}

        {BUCKET_ORDER.map(bucket => (
          grouped[bucket] && grouped[bucket].length > 0 && (
            <div className="history-group" key={bucket}>
              <div className="history-group-label">{bucket}</div>
              {(bucket === 'Older'
                ? grouped[bucket].slice(0, olderVisibleCount)
                : grouped[bucket]
              ).map(s => renderItem(s, false))}
              {bucket === 'Older' && grouped[bucket].length > olderVisibleCount && (
                <button
                  type="button"
                  className="history-show-more-btn"
                  onClick={() => setOlderVisibleCount((n) => n + OLDER_PAGE_SIZE)}
                >
                  Show {Math.min(OLDER_PAGE_SIZE, grouped[bucket].length - olderVisibleCount)} more
                </button>
              )}
            </div>
          )
        ))}
      </div>
    </div>
  )
}
