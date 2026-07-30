import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'

const DRAFT_KEY = 'ntalk-composer-draft'

/**
 * The chat message textarea + send button, isolated into its own component.
 *
 * WHY THIS EXISTS:
 * Previously the textarea's value lived in App's top-level `input` state
 * (`useState` + `setInput` on every keystroke). Every single character typed
 * re-rendered the entire App component — including the full chat message
 * list, every ChartRenderer, every results table. Worse, the message list
 * was rendered via a component (`MessageList`) that was *defined inside*
 * App's function body, so its identity changed on every App render too,
 * which made React unmount and remount the whole chat subtree per
 * keystroke instead of just re-rendering it. That's what caused the visible
 * flicker/reset on every character.
 *
 * Typing now only touches this component's own local state. App (and the
 * message list it renders) is completely untouched while the user types —
 * it only re-renders when a message is actually sent or received.
 *
 * App can still programmatically fill the box (e.g. the "Ask AI" quick
 * action on a document card) via the imperative `ref.setText(...)` method,
 * without needing to lift keystroke state back up.
 */
const MessageInputBar = forwardRef(function MessageInputBar(
  { mode, model, loading, sessionLoading, disabled = false, onSubmit, onStop, maxLength = 8000 },
  ref
) {
  // Restore an in-progress draft on mount — losing typed-but-unsent text
  // to an accidental refresh is a common, avoidable annoyance. Session-
  // scoped (not localStorage): this is a live draft, not something that
  // should survive across browser sessions or leak across tabs.
  const [text, setText] = useState(() => {
    try {
      return sessionStorage.getItem(DRAFT_KEY) || ''
    } catch {
      return ''
    }
  })
  const textareaRef = useRef(null)

  useEffect(() => {
    try {
      if (text) sessionStorage.setItem(DRAFT_KEY, text)
      else sessionStorage.removeItem(DRAFT_KEY)
    } catch {
      // Storage can throw in private-browsing/quota-exceeded contexts —
      // losing draft persistence isn't worth crashing the composer over.
    }
  }, [text])

  const resize = (el) => {
    if (!el) return
    el.style.height = 'auto'
    el.style.height = Math.min(el.scrollHeight, 120) + 'px'
  }

  useImperativeHandle(ref, () => ({
    setText: (value) => {
      setText(value)
      requestAnimationFrame(() => {
        resize(textareaRef.current)
        textareaRef.current?.focus()
      })
    },
    focus: () => textareaRef.current?.focus(),
  }), [])

  const isBlocked = loading || sessionLoading || disabled

  const submit = (e) => {
    if (e) e.preventDefault()
    if (isBlocked) return
    const trimmed = text.trim()
    if (!trimmed) return
    onSubmit(trimmed)
    setText('')
    try { sessionStorage.removeItem(DRAFT_KEY) } catch { /* see note above */ }
    requestAnimationFrame(() => resize(textareaRef.current))
  }

  const modeLabel = mode === 'sql' ? 'SQL' : mode === 'document' ? 'Docs' : 'Chat'
  // No visible sign of what mode you're actually talking to, or how much
  // room is left in a long prompt — nearMax only lights up once it's
  // actually worth noticing, not from the first keystroke.
  const nearMax = text.length > maxLength * 0.8

  return (
    <form className="msg-bar" onSubmit={submit}>
      <div className="msg-bar-meta">
        <span
          className="msg-bar-mode-badge"
          title={model ? `${modeLabel} — ${model}` : `Currently in ${modeLabel} mode`}
        >
          {modeLabel}
          {/* Only known once at least one response has come back with a
              model field (see App.jsx's currentModel) — nothing to show
              before that, so don't fake a value. */}
          {model && <span className="msg-bar-model-name"> · {model}</span>}
        </span>
        {text.length > 0 && (
          <span className={`msg-bar-char-count${nearMax ? ' near-max' : ''}`}>
            {text.length}/{maxLength}
          </span>
        )}
      </div>
      <div className="msg-bar-inner">
        <div className="msg-bar-icon">
          {mode === 'sql' ? '📊' : mode === 'document' ? '📄' : '💬'}
        </div>
        <textarea
          ref={textareaRef}
          className="msg-bar-input"
          value={text}
          aria-label="Message"
          maxLength={maxLength}
          disabled={disabled}
          onChange={(e) => {
            setText(e.target.value)
            resize(e.target)
          }}
          placeholder={
            disabled
              ? 'Offline — reconnect to send messages'
              : mode === 'sql'
                ? 'Ask a question about your data...'
                : mode === 'document'
                  ? 'Ask a question about uploaded documents in this session...'
                  : 'Ask me anything...'
          }
          rows={1}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              if (!isBlocked) submit()
            }
          }}
        />
        <button
          type="submit"
          className={`msg-bar-send ${loading || sessionLoading ? 'sending' : ''}`}
          disabled={isBlocked}
          title={disabled ? 'Offline' : loading ? 'Processing...' : 'Send message'}
        >
          {loading ? (
            <span className="send-spinner" />
          ) : (
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <line x1="22" y1="2" x2="11" y2="13" />
              <polygon points="22 2 15 22 11 13 2 9 22 2" />
            </svg>
          )}
        </button>
        {mode === 'chat' && loading && (
          <button
            type="button"
            className="msg-bar-stop"
            onClick={onStop}
            title="Stop generation"
          >
            Stop
          </button>
        )}
      </div>
    </form>
  )
})

export default MessageInputBar
