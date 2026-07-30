import { Suspense, lazy, memo, useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import axios from 'axios'
import {
  Copy, Check, Image as ImageIcon, Table2, Database, FileText, File,
  MessageSquare, ChevronLeft, ChevronRight, BarChart3, X,
  FolderOpen, Sparkles, CheckCircle2,
} from 'lucide-react'
import './App.css'
import { API_BASE, DECISION_API, FRONTEND_BASE_PATH } from './utils/deployment'
import { useAuth } from './hooks/useAuth'

import LoginPage from './components/LoginPage'
import SidebarUserProfile from './components/SidebarUserProfile'
import ThemeToggle from './components/ThemeToggle'
import MessageInputBar from './components/MessageInputBar'
import MessageActions from './components/MessageActions'
import SessionHistory from './components/SessionHistory'
import { exportSession } from './utils/exportSession'
import { useKeyboardShortcuts } from './utils/useKeyboardShortcuts'
import { Skeleton, SkeletonText, SkeletonMessage } from './components/ui/Skeleton'
import { VirtualMessageList } from './components/VirtualMessageList'
import { useFocusTrap } from './utils/useFocusTrap'
import { useIdleSessionTimeout } from './utils/useIdleSessionTimeout'


const ChartRenderer = lazy(() => import('./components/ChartRenderer'))
const DocumentUpload = lazy(() => import('./components/DocumentUpload'))
const ClientManagementPanel = lazy(() => import('./components/ClientManagementPanel'))
const ClientAccessPanel = lazy(() => import('./components/ClientAccessPanel'))
const AnalyticsDashboard = lazy(() => import('./components/AnalyticsDashboard'))
const PromptManagementPanel = lazy(() => import('./components/PromptManagementPanel'))
const UserManagementPanel = lazy(() => import('./components/UserManagementPanel'))
const DatabaseManagementPanel = lazy(() => import('./components/DatabaseManagementPanel'))
const MarkdownContent = lazy(() => import('./components/MarkdownContent'))

// Configure axios to send cookies with all requests
axios.defaults.withCredentials = true

// One retry with a short backoff for requests that fail on pure network
// error (no response at all — DNS hiccup, dropped wifi, etc.), not for
// actual server errors (4xx/5xx), which retrying won't fix and could
// duplicate a side-effecting request (e.g. sending a chat message twice).
axios.interceptors.response.use(
  (response) => response,
  async (error) => {
    const config = error.config
    const isNetworkError = !error.response
    if (isNetworkError && config && !config.__retried) {
      config.__retried = true
      await new Promise((resolve) => setTimeout(resolve, 800))
      return axios(config)
    }
    return Promise.reject(error)
  }
)

// Feeds the markdown renderer a throttled snapshot of streaming text
// instead of every single token. Re-parsing + re-rendering the full
// markdown tree (headings, tables, lists — everything, not just the new
// bit) on every token is what made the whole message visibly repaint
// during generation. A flush only happens once BOTH enough time has
// passed AND enough new text has actually arrived — time alone still
// fires on almost every word at normal token speed. Once streaming
// ends, the final text is applied immediately — no lag on the last chunk.
function useThrottledStreamingText(value, isStreaming, intervalMs = 400, minCharsDelta = 24) {
  const [displayValue, setDisplayValue] = useState(value)
  const lastFlushRef = useRef(0)
  const lastFlushedLenRef = useRef(value.length)
  const pendingRef = useRef(value)
  const timerRef = useRef(null)

  useEffect(() => {
    pendingRef.current = value

    if (!isStreaming) {
      if (timerRef.current) {
        clearTimeout(timerRef.current)
        timerRef.current = null
      }
      lastFlushedLenRef.current = value.length
      setDisplayValue(value)
      return
    }

    const now = Date.now()
    const elapsed = now - lastFlushRef.current
    const grown = value.length - lastFlushedLenRef.current
    const dueByTime = elapsed >= intervalMs
    const dueByContent = grown >= minCharsDelta

    if (dueByTime && dueByContent) {
      lastFlushRef.current = now
      lastFlushedLenRef.current = value.length
      setDisplayValue(value)
    } else if (!timerRef.current) {
      timerRef.current = setTimeout(() => {
        timerRef.current = null
        lastFlushRef.current = Date.now()
        lastFlushedLenRef.current = pendingRef.current.length
        setDisplayValue(pendingRef.current)
      }, Math.max(intervalMs - elapsed, 60))
    }
  }, [value, isStreaming, intervalMs, minCharsDelta])

  useEffect(() => () => {
    if (timerRef.current) clearTimeout(timerRef.current)
  }, [])

  return displayValue
}

function parseDecisionFromMessage(message) {
  const directDecision = message?.data?.decision
  if (directDecision && typeof directDecision === 'object') {
    return directDecision
  }

  // Decision payloads only ever come back from the non-streaming
  // /decision endpoint (see handleSubmit's isDecisionQuery branch) —
  // never from the token-by-token chat stream. Skip the JSON.parse
  // attempt (and its try/catch) entirely while a message is still
  // streaming, since it can only ever fail on partial/incomplete text
  // and this function otherwise runs on every render of a growing string.
  if (message?.data?.streaming) return null

  const sourceText = message?.data?.response || message?.content || ''
  if (!sourceText || typeof sourceText !== 'string') return null

  try {
    const parsed = JSON.parse(sourceText)
    if (
      parsed &&
      typeof parsed === 'object' &&
      Object.prototype.hasOwnProperty.call(parsed, 'insight') &&
      Object.prototype.hasOwnProperty.call(parsed, 'problem') &&
      Object.prototype.hasOwnProperty.call(parsed, 'recommendation') &&
      Object.prototype.hasOwnProperty.call(parsed, 'risk') &&
      Object.prototype.hasOwnProperty.call(parsed, 'impact') &&
      Object.prototype.hasOwnProperty.call(parsed, 'confidence')
    ) {
      return parsed
    }
  } catch {
    return null
  }

  return null
}

const DecisionCard = ({ title, value, colorClass }) => (
  <div className={`rounded-lg p-3 ${colorClass}`}>
    <div className="text-xs font-semibold uppercase tracking-wide mb-1">{title}</div>
    <div className="text-sm leading-relaxed whitespace-pre-wrap">{value || 'N/A'}</div>
  </div>
)

// Mirrors DecisionPanel's own grid (4 cards + wide impact card + confidence
// bar) so the swap from skeleton -> real content doesn't reflow the layout.
// `stage` comes straight from the backend's /decision/stream SSE events
// (sql -> rag -> generating) so this reflects what's actually happening,
// not a generic "loading" guess.
const DECISION_STAGE_LABELS = {
  sql: 'Gathering SQL evidence...',
  rag: 'Searching documents...',
  generating: 'Generating decision...',
}

const SkeletonDecisionPanel = ({ stage }) => (
  <div className="space-y-3">
    <div className="chat-section-header">
      {DECISION_STAGE_LABELS[stage] || 'Decision Intelligence'}
    </div>
    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
      {['insight', 'problem', 'recommendation', 'risk'].map((key) => (
        <div key={key} className="rounded-lg p-3 skeleton-decision-card">
          <Skeleton width="40%" height="10px" className="mb-2" />
          <SkeletonText lines={2} />
        </div>
      ))}
      <div className="rounded-lg p-3 skeleton-decision-card md:col-span-2">
        <Skeleton width="30%" height="10px" className="mb-2" />
        <SkeletonText lines={2} />
      </div>
    </div>
    <div className="chat-confidence-container">
      <Skeleton width="100%" height="10px" />
    </div>
  </div>
)

const DecisionPanel = ({ decision }) => {
  const rawConfidence = Number(decision?.confidence)
  const clampedConfidence = Number.isFinite(rawConfidence)
    ? Math.max(0, Math.min(1, rawConfidence))
    : 0
  const percentage = Math.round(clampedConfidence * 100)

  return (
    <div className="space-y-3">
      <div className="chat-section-header">Decision Intelligence</div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <DecisionCard title="Insight" value={decision?.insight} colorClass="chat-decision-card insight" />
        <DecisionCard title="Problem" value={decision?.problem} colorClass="chat-decision-card problem" />
        <DecisionCard title="Recommendation" value={decision?.recommendation} colorClass="chat-decision-card recommendation" />
        <DecisionCard title="Risk" value={decision?.risk} colorClass="chat-decision-card risk" />
        <DecisionCard title="Impact" value={decision?.impact} colorClass="chat-decision-card impact md:col-span-2" />
      </div>

      <div className="chat-confidence-container">
        <div className="flex justify-between text-xs font-semibold text-gray-500 mb-2">
          <span>Confidence</span>
          <span>{percentage}%</span>
        </div>
        <div className="chat-confidence-track">
          <div
            className="chat-confidence-fill"
            style={{ width: `${percentage}%` }}
          />
        </div>
      </div>
    </div>
  )
}

const UserMessageBase = ({ text }) => (
  <div className="flex w-full justify-end chat-row right">
    <div className="chat-bubble bubble-user">
      <div className="bubble-text">{text}</div>
    </div>
  </div>
)

export const UserMessage = memo(UserMessageBase)

const AssistantMessageBase = ({
  message,
  traceToggles,
  chartToggles,
  copiedMessageId,
  copiedType,
  streamingMessageId,
  isAdmin,
  handleRegenerate,
  handleCopyMessage,
  handleStopGeneration,
  handleContinueGeneration,
  toggleChart,
  toggleTrace,
  handleCopyChart,
  handleCopyTable,
}) => {
    const decision = parseDecisionFromMessage(message)
    const showTrace = !!traceToggles[message.id]
    const isSqlAdminView = message.mode === 'sql' && isAdmin()

    // Regenerated answers are stashed as versions on the same message
    // instead of stacking new message pairs — versionIndex picks which one
    // is on screen. Index === versions.length means "the live/latest one".
    const versions = message.versions || []
    const [versionIndex, setVersionIndex] = useState(versions.length)
    // Touch devices have no hover — tap the bubble to reveal msg-actions
    // instead of always showing them (see mobile-fixes.css rule 14).
    const [actionsRevealed, setActionsRevealed] = useState(false)
    useEffect(() => {
      setVersionIndex(versions.length)
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [versions.length])
    const isViewingOldVersion = versionIndex < versions.length
    const viewed = isViewingOldVersion
      ? { content: versions[versionIndex].content, data: versions[versionIndex].data }
      : { content: message.content, data: message.data }

    const sqlSummary = viewed.data?.summary || viewed.data?.message || viewed.content || ''
    // Copy text: only LLM-generated content (explanation/summary), no UI labels
    const copyText = message.mode === 'sql'
      ? (viewed.data?.explanation || viewed.data?.final_user_response || sqlSummary || '')
      : message.mode === 'document'
        ? (viewed.data?.answer || viewed.content || '')
        : (viewed.data?.response || viewed.content || '')
    const isCopied = copiedMessageId === message.id
    const isStreaming = !isViewingOldVersion && message.mode === 'chat' && message.data?.streaming && streamingMessageId === message.id
    const isCancelled = !isViewingOldVersion && message.mode === 'chat' && message.data?.status === 'cancelled'

    // Feed the markdown renderer even while streaming, but through a
    // throttled snapshot (see useThrottledStreamingText above) so React
    // isn't re-parsing the full markdown AST on every single token.
    // Fixes the "raw text -> full reformat snap" jump at end of stream:
    // formatting now builds up live as tokens arrive, a few times a
    // second instead of every token.
    const liveResponseText = viewed.data?.response || viewed.content
    const deferredResponseText = useThrottledStreamingText(liveResponseText, isStreaming)

     return (
      <div className="flex justify-center w-full assistant-row">
        <div
          className={`w-full max-w-5xl assistant-panel msg-bubble ${actionsRevealed ? 'actions-revealed' : ''}`}
          style={{ position: 'relative' }}
          onClick={() => setActionsRevealed((v) => !v)}
        >
          <MessageActions
            role="assistant"
            content={copyText}
            messageId={message.id}
            initialFeedback={message.feedback}
            onRegenerate={() => handleRegenerate(message)}
          />
          <button
            className="copy-msg-btn"
            onClick={() => handleCopyMessage(message.id, copyText)}
            title={isCopied ? 'Copied!' : 'Copy message'}
          >
            {isCopied ? <Check size={13} /> : <Copy size={13} />}
            {isCopied ? 'Copied' : 'Copy'}
          </button>
          {versions.length > 0 && !isStreaming && (
            <div className="version-nav" title="Regenerated answers">
              <button
                className="version-nav-btn"
                disabled={versionIndex <= 0}
                onClick={() => setVersionIndex((v) => Math.max(0, v - 1))}
                aria-label="Previous version"
              >
                <ChevronLeft size={13} />
              </button>
              <span className="version-nav-count">{versionIndex + 1}/{versions.length + 1}</span>
              <button
                className="version-nav-btn"
                disabled={versionIndex >= versions.length}
                onClick={() => setVersionIndex((v) => Math.min(versions.length, v + 1))}
                aria-label="Next version"
              >
                <ChevronRight size={13} />
              </button>
            </div>
          )}
          {isStreaming && (
            <button
              className="copy-msg-btn stop-btn"
              onClick={handleStopGeneration}
              title="Stop generation"
            >
              Stop
            </button>
          )}
          {isCancelled && (
            <button
              className="copy-msg-btn continue-btn"
              onClick={() => handleContinueGeneration(message)}
              title="Continue generation"
            >
              Continue
            </button>
          )}
          {viewed.data?.pending && viewed.data?.pendingKind === 'decision' ? (
            <SkeletonDecisionPanel stage={viewed.data?.stage} />
          ) : viewed.data?.pending ? (
            <>
              <div className="chat-section-header">
                {message.mode === 'sql' ? 'SQL Analysis' : message.mode === 'document' ? 'Document Response' : 'Response'}
              </div>
              <div className="chat-streaming-indicator">
                <span className="chat-streaming-dot" />
                {message.mode === 'sql' ? 'Analyzing your question and generating SQL...' : 'Searching your documents...'}
              </div>
            </>
          ) : viewed.data?.success === false ? (
            <div className="error-bubble" role="alert">
              <strong>Something went wrong.</strong>
              <span>{viewed.data?.error || 'The request failed. Try again.'}</span>
              <button className="ghost-btn error-retry-btn" onClick={() => handleRegenerate(message)}>
                Retry
              </button>
            </div>
          ) : decision ? (
            <div className="decision-cards-enter">
              <DecisionPanel decision={decision} />
            </div>
          ) : message.mode === 'document' ? (
            <>
              <div className="chat-section-header">Document Response</div>
              <div className="chat-response-fade-in">
                <Suspense fallback={<p className="text-gray-500 italic text-sm">Rendering response...</p>}>
                  <MarkdownContent text={viewed.data?.answer || viewed.content} />
                </Suspense>
              </div>
              {viewed.data?.sources && viewed.data.sources.length > 0 && (
                <div className="chat-sources-block">
                  <strong>Sources:</strong> {viewed.data.sources.join(', ')}
                </div>
              )}
              {viewed.data?.retrieved_chunks && (
                <div className="text-xs text-green-600 mt-1">
                  <small>Retrieved {viewed.data.retrieved_chunks} chunks</small>
                </div>
              )}
            </>
          ) : message.mode === 'sql' ? (
            <>
              <div className="chat-section-header">SQL Analysis</div>

              {viewed.data?.needs_clarification ? (
                <div className="chat-clarification-block">
                  <strong>Clarification needed:</strong> {viewed.data?.clarification_question || sqlSummary || 'Please clarify the request.'}
                </div>
              ) : (
                <div className="chat-response-fade-in">
                  <div className="chat-summary-block">
                    <Suspense fallback={<p className="text-gray-500 italic text-sm">Rendering response...</p>}>
                      <MarkdownContent text={sqlSummary || 'SQL query prepared.'} />
                    </Suspense>
                  </div>
                </div>
              )}

              {viewed.data?.execution && (
                <>
                  <div className="chat-section-header">
                    Results {viewed.data.execution.success === false ? '(Failed)' : `(${viewed.data.execution.row_count} rows)`}
                  </div>

                  {viewed.data.execution.success === false ? (
                    <div className="error execution-error">
                      <strong>Execution Error:</strong> {viewed.data.execution.error}
                    </div>
                  ) : (
                    <>
                      {viewed.data?.chart?.type === 'chart' && viewed.data?.chart?.chart ? (
                        <div className="chart-toolbar">
                          <button className="ghost-btn" onClick={() => toggleChart(message.id)}>
                            {chartToggles[message.id] ? 'Show Table' : 'Show Chart'}
                          </button>
                          {chartToggles[message.id] ? (
                            <button
                              className="ghost-btn"
                              onClick={() => handleCopyChart(message.id)}
                            >
                              {copiedMessageId === message.id && copiedType === 'chart' ? (<><Check size={13} /> Copied Image</>) : (<><ImageIcon size={13} /> Copy Chart</>)}
                            </button>
                          ) : (
                            <button
                              className="ghost-btn"
                              onClick={() => handleCopyTable(message.id, viewed.data.execution.columns, viewed.data.execution.data)}
                            >
                              {copiedMessageId === message.id && copiedType === 'table' ? (<><Check size={13} /> Copied Table</>) : (<><Table2 size={13} /> Copy Table</>)}
                            </button>
                          )}
                        </div>
                      ) : (
                        <div className="chart-toolbar">
                          <button
                            className="ghost-btn"
                            onClick={() => handleCopyTable(message.id, viewed.data.execution.columns, viewed.data.execution.data)}
                          >
                            {copiedMessageId === message.id && copiedType === 'table' ? (<><Check size={13} /> Copied Table</>) : (<><Table2 size={13} /> Copy Table</>)}
                          </button>
                        </div>
                      )}

                      {viewed.data?.chart?.type === 'chart' && chartToggles[message.id] && viewed.data?.chart?.chart ? (
                        <Suspense fallback={<p className="text-gray-500 italic text-sm">Rendering chart...</p>}>
                          <ChartRenderer
                            data={viewed.data.execution.data}
                            config={viewed.data.chart.chart}
                          />
                        </Suspense>
                      ) : (
                        <div className="chat-results-table-container">
                          <table>
                            <thead>
                              <tr>
                                {viewed.data.execution.columns?.map((col) => (
                                  <th key={col}>{col}</th>
                                ))}
                              </tr>
                            </thead>
                            <tbody>
                              {viewed.data.execution.data?.map((row, i) => (
                                <tr key={i}>
                                  {viewed.data.execution.columns?.map((col) => (
                                    <td key={col}>{row[col]}</td>
                                  ))}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}

                      {viewed.data?.chart?.description && (
                        <div className="chart-description">
                          <small>{viewed.data.chart.description}</small>
                        </div>
                      )}
                    </>
                  )}
                </>
              )}

              {isSqlAdminView && viewed.data && (
                <div className="chat-trace-container">
                  <button
                    className="text-sm font-semibold text-gray-700 hover:text-gray-900"
                    onClick={() => toggleTrace(message.id)}
                  >
                    {showTrace ? 'Hide SQL trace' : 'Show SQL trace'}
                  </button>

                  {showTrace && (
                    <div className="mt-3 space-y-3 text-xs text-gray-700">
                      {viewed.data?.sql && (
                        <div>
                          <div className="font-semibold uppercase tracking-wide text-gray-500 mb-1">Generated SQL</div>
                          <pre className="chat-trace-pre">{viewed.data.sql}</pre>
                        </div>
                      )}

                      {viewed.data?.validated_sql && (
                        <div>
                          <div className="font-semibold uppercase tracking-wide text-gray-500 mb-1">Validated SQL</div>
                          <pre className="chat-trace-pre">{viewed.data.validated_sql}</pre>
                        </div>
                      )}

                      {viewed.data?.query_plan && (
                        <div>
                          <div className="font-semibold uppercase tracking-wide text-gray-500 mb-1">Query Plan</div>
                          <pre className="chat-trace-pre">{JSON.stringify(viewed.data.query_plan, null, 2)}</pre>
                        </div>
                      )}

                      {viewed.data?.validation && (
                        <div>
                          <div className="font-semibold uppercase tracking-wide text-gray-500 mb-1">Validation</div>
                          <pre className="chat-trace-pre">{JSON.stringify(viewed.data.validation, null, 2)}</pre>
                        </div>
                      )}

                      {viewed.data?.repair_steps && viewed.data.repair_steps.length > 0 && (
                        <div>
                          <div className="font-semibold uppercase tracking-wide text-gray-500 mb-1">Repair Steps</div>
                          <pre className="chat-trace-pre">{JSON.stringify(viewed.data.repair_steps, null, 2)}</pre>
                        </div>
                      )}

                      {viewed.data?.execution_metadata && (
                        <div>
                          <div className="font-semibold uppercase tracking-wide text-gray-500 mb-1">Execution Metadata</div>
                          <pre className="chat-trace-pre">{JSON.stringify(viewed.data.execution_metadata, null, 2)}</pre>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </>
          ) : (
            <>
              <div className="chat-section-header">Response</div>
              {isStreaming && !deferredResponseText ? (
                // Gap between hitting send and the first chunk landing —
                // used to be dead silence with nothing on screen. A quick
                // shimmer here says "working on it", not "broken".
                <SkeletonMessage />
              ) : (
                <div className={`chat-response-fade-in${isStreaming ? ' streaming' : ''}`}>
                  <Suspense fallback={<p className="text-gray-500 italic text-sm">Rendering response...</p>}>
                    <MarkdownContent text={deferredResponseText} />
                  </Suspense>
                  {isStreaming && <span className="streaming-caret" />}
                </div>
              )}
              {/* Visually hidden — announces once when generation finishes,
                  not on every throttled flush while streaming (that would
                  spam a screen reader several times a second). */}
              <div className="sr-only" aria-live="polite" aria-atomic="true">
                {!isStreaming && deferredResponseText ? 'Response complete.' : ''}
              </div>
              {/* Only render if backend actually decided this is a chart —
                  viewed.data.chart can exist with type 'table' or no
                  chart config at all, and used to still show the button. */}
              {viewed.data?.chart?.type === 'chart' && viewed.data?.chart?.chart && (
                <>
                  <div className="chat-section-header">Chart</div>
                  <div className="chart-toolbar">
                    <button className="ghost-btn" onClick={() => toggleChart(message.id)}>
                      {chartToggles[message.id] ? 'Hide Chart' : 'Show Chart'}
                    </button>
                    {chartToggles[message.id] && (
                      <button className="ghost-btn" onClick={() => handleCopyChart(message.id)}>
                        {copiedMessageId === message.id && copiedType === 'chart' ? (<><Check size={13} /> Copied Image</>) : (<><ImageIcon size={13} /> Copy Chart</>)}
                      </button>
                    )}
                  </div>

                  {chartToggles[message.id] && (
                    <Suspense fallback={<p className="text-gray-500 italic text-sm">Rendering chart...</p>}>
                      <ChartRenderer
                        data={viewed.data?.chart?.rows || viewed.data?.chart?.data || []}
                        config={viewed.data?.chart?.chart}
                      />
                    </Suspense>
                  )}
                </>
              )}
              {isStreaming && (
                <button
                  type="button"
                  className="chat-streaming-indicator chat-streaming-indicator-btn"
                  onClick={(e) => { e.stopPropagation(); handleStopGeneration() }}
                  title="Click to stop generating"
                  aria-label="Stop generating response"
                >
                  <span className="chat-streaming-dot" />
                  <span className="chat-streaming-label">Generating response...</span>
                  <span className="chat-streaming-stop-label">Click to stop</span>
                </button>
              )}
            </>
          )}
        </div>
      </div>
    )
}

// Only re-render a message bubble when something that actually affects
// ITS OWN output changed — not on every keystroke/token that touches a
// sibling message. This is the fix: AssistantMessageBase now lives at
// module scope (stable identity across App() renders) and is wrapped in
// memo with a narrow comparator, instead of being redefined as a brand
// new component type inside App() on every render (which used to force
// React to unmount/remount every message bubble in the whole thread on
// every single streamed token).
export const AssistantMessage = memo(AssistantMessageBase, (prev, next) => {
  if (prev.message !== next.message) return false
  if (prev.copiedType !== next.copiedType) return false
  if (!!prev.traceToggles[prev.message.id] !== !!next.traceToggles[next.message.id]) return false
  if (!!prev.chartToggles[prev.message.id] !== !!next.chartToggles[next.message.id]) return false
  if ((prev.copiedMessageId === prev.message.id) !== (next.copiedMessageId === next.message.id)) return false
  if ((prev.streamingMessageId === prev.message.id) !== (next.streamingMessageId === next.message.id)) return false
  return true
})

const SystemMessageBase = ({ text }) => (
  <div className="system-message">
    {text}
  </div>
)

export const SystemMessage = memo(SystemMessageBase)

function App() {
  const location = useLocation()
  const navigate = useNavigate()

  const viewRoute = location.pathname.replace(/^\/+/, '').split('/')[0];
  const view = ['chatbot', 'admin', 'analytics', 'prompts', 'users', 'access', 'databases', 'login'].includes(viewRoute)
    ? viewRoute
    : 'chatbot';

  const setView = (newView) => {
    navigate(`/${newView}`);
  }
  const [mode, setMode] = useState('sql')
  const [isSidebarOpen, setIsSidebarOpen] = useState(false)
  const [isStatusMenuOpen, setIsStatusMenuOpen] = useState(false)
  // Only matters at tablet/mid-width (768–1024px), where the sidebar
  // collapses to an icon rail by default (see core-layout.css). Lets
  // someone temporarily expand it back to full width without switching
  // all the way to the mobile overlay behavior.
  const [isRailPinned, setIsRailPinned] = useState(false)
  // Composer used to just sit there and eventually time out with no
  // explanation when wifi dropped mid-type. A visible banner + disabled
  // send button says what's actually wrong instead of looking broken.
  const [isOffline, setIsOffline] = useState(
    typeof navigator !== 'undefined' ? !navigator.onLine : false
  )
  useEffect(() => {
    const goOnline = () => setIsOffline(false)
    const goOffline = () => setIsOffline(true)
    window.addEventListener('online', goOnline)
    window.addEventListener('offline', goOffline)
    return () => {
      window.removeEventListener('online', goOnline)
      window.removeEventListener('offline', goOffline)
    }
  }, [])
  const sidebarDrawerRef = useRef(null)
  // Only trap focus when the sidebar is acting as an overlay drawer
  // (mobile/narrow viewport) — on desktop it's just a permanent side
  // panel sitting next to the chat, trapping focus there would be wrong.
  useFocusTrap(sidebarDrawerRef, isSidebarOpen && typeof window !== 'undefined' && window.innerWidth <= 1024)

  // Swipe-to-close for the mobile sidebar drawer
  const touchStartX = useRef(null)
  const touchDeltaX = useRef(0)

  const handleSidebarTouchStart = (e) => {
    touchStartX.current = e.touches[0].clientX
    touchDeltaX.current = 0
  }

  const handleSidebarTouchMove = (e) => {
    if (touchStartX.current === null) return
    touchDeltaX.current = e.touches[0].clientX - touchStartX.current
  }

  const handleSidebarTouchEnd = () => {
    // swipe left more than 60px closes the drawer
    if (touchDeltaX.current < -60) {
      setIsSidebarOpen(false)
    }
    touchStartX.current = null
    touchDeltaX.current = 0
  }
  const messageBarRef = useRef(null)
  const [loading, setLoading] = useState(false)
  const [messages, setMessages] = useState([])

  // The composer's model badge used to just show the mode name (Chat/SQL/
  // Docs) because no API response ever actually said which model
  // answered. The backend now returns a `model` field (see chat.py,
  // sql.py, documents.py, platform.py) — read it off the most recent
  // assistant message instead of hardcoding or guessing it.
  // (This must sit AFTER `messages` above — it briefly lived before that
  // declaration and threw "Cannot access 'messages' before initialization"
  // on every render, which is what was actually causing the white screen.)
  const [currentModel, setCurrentModel] = useState(null)
  useEffect(() => {
    for (let i = messages.length - 1; i >= 0; i--) {
      const m = messages[i]
      if (m.role === 'assistant' && m.data?.model) {
        setCurrentModel(m.data.model)
        return
      }
    }
  }, [messages])

  const [chartToggles, setChartToggles] = useState({})
  const [traceToggles, setTraceToggles] = useState({})
  const [uploadedDocs, setUploadedDocs] = useState([])
  const [sessions, setSessions] = useState([])
  const [activeSessionId, setActiveSessionId] = useState(null)
  const [sessionLoading, setSessionLoading] = useState(false)
  const [documentLoading, setDocumentLoading] = useState(false)

  // Auth state
  const { user, setUser, authLoading, workspaceStats, fetchWorkspaceStats } = useAuth()
  const [isAdminDropdownOpen, setIsAdminDropdownOpen] = useState(false)

  useEffect(() => {
    if (!authLoading) {
      if (!user && view !== 'login') {
        navigate('/login', { replace: true });
      } else if (user && view === 'login') {
        navigate('/chatbot', { replace: true });
      }
    }
  }, [user, view, authLoading, navigate]);

  useEffect(() => {
    if (location.pathname === '/') {
      navigate('/chatbot', { replace: true });
    }
  }, [location.pathname, navigate]);

  const chatEndRef = useRef(null)
  const chatScrollRef = useRef(null)
  const isPinnedToBottomRef = useRef(true)
  const [isPinnedToBottom, setIsPinnedToBottom] = useState(true)
  const previousMessageCountRef = useRef(0)
  const streamAbortRef = useRef(null)
  const [newlyAnimatedMessageKeys, setNewlyAnimatedMessageKeys] = useState([])
  const [streamingMessageId, setStreamingMessageId] = useState(null)

  const NEAR_BOTTOM_PX = 80

  // "Are we near the bottom right now" — always measured live off the DOM,
  // never trusted from a cached flag. This matters: the auto-follow effect
  // below fires on every buffered flush (~every 80ms while streaming), and
  // a plain `scroll`-event-driven ref update is dispatched asynchronously
  // by the browser. If a flush lands in the gap between the user scrolling
  // up and that event actually firing, the ref would still say "pinned"
  // and the effect would yank the view straight back down — which is
  // exactly the symptom (scrolling up "still takes you to end"). Reading
  // el.scrollTop directly has no such lag: the browser updates that
  // property synchronously the instant the user (or we) scroll, so it's
  // always accurate at the moment we check it.
  const isNearBottom = (el) => el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM_PX

  // Claude/ChatGPT-style behavior: while the user is at (or near) the
  // bottom, keep following new content down as it streams in. The moment
  // they scroll up to read something earlier, stop auto-following until
  // they scroll back to the bottom themselves. This listener only drives
  // the "jump to latest" button's visibility (isPinnedToBottom state) —
  // the actual auto-scroll decision below re-measures live instead of
  // trusting this.
  useEffect(() => {
    const el = chatScrollRef.current
    if (!el) return
    const handleScroll = () => {
      const pinned = isNearBottom(el)
      isPinnedToBottomRef.current = pinned
      // Cheap functional update — bails out with no re-render when the
      // pinned/unpinned value hasn't actually flipped, so ordinary
      // scrolling-while-pinned-at-bottom doesn't spam setState.
      setIsPinnedToBottom((prev) => (prev === pinned ? prev : pinned))
    }
    el.addEventListener('scroll', handleScroll, { passive: true })
    return () => el.removeEventListener('scroll', handleScroll)
  }, [])

  // Follow the bottom while a response streams in, but only if the user
  // is actually still down there right now — measured fresh, not from the
  // ref (see isNearBottom comment above) — and instantly (no 'smooth'
  // animation fighting itself every flush), same as Claude/ChatGPT's UI.
  useEffect(() => {
    const el = chatScrollRef.current
    if (!el || !isNearBottom(el)) return
    el.scrollTop = el.scrollHeight
  }, [messages])

  const jumpToBottom = () => {
    isPinnedToBottomRef.current = true
    setIsPinnedToBottom(true)
    chatScrollRef.current?.scrollTo({ top: chatScrollRef.current.scrollHeight, behavior: 'smooth' })
  }


  useKeyboardShortcuts({
    onNewChat: () => goHome(),
    onEscape: () => setIsSidebarOpen(false),
    onToggleSidebar: () => setIsSidebarOpen((prev) => !prev),
  })

  const renderViewLoader = (label = 'Loading panel...') => (
    <div className="flex items-center justify-center h-full text-gray-500">{label}</div>
  )


  const previousScrollCountRef = useRef(0)

  useEffect(() => {
    // A genuinely new message (a fresh question, or the empty assistant
    // placeholder streaming is about to fill in) always re-pins to the
    // bottom and jumps there — same as Claude/ChatGPT snapping down when
    // you send something, even if you'd scrolled up to read history.
    // Growth of the message DURING streaming is handled separately by the
    // instant, no-animation pin-follow effect above; this one only fires
    // on message-count change, not on every token, so it never fights
    // that effect or re-triggers a smooth-scroll animation mid-stream.
    if (messages.length > previousScrollCountRef.current) {
      isPinnedToBottomRef.current = true
      if (chatEndRef.current) {
        chatEndRef.current.scrollIntoView({ behavior: 'smooth' })
      }
    }
    previousScrollCountRef.current = messages.length
  }, [messages])

  useEffect(() => {
    const previousCount = previousMessageCountRef.current

    if (messages.length > previousCount) {
      const appendedKeys = messages
        .slice(previousCount)
        .map((message, index) => message.id ?? `message-${previousCount + index}`)

      if (appendedKeys.length > 0) {
        setNewlyAnimatedMessageKeys((prev) => [...prev, ...appendedKeys])

        const timer = setTimeout(() => {
          setNewlyAnimatedMessageKeys((prev) => prev.filter((key) => !appendedKeys.includes(key)))
        }, 380)

        previousMessageCountRef.current = messages.length
        return () => clearTimeout(timer)
      }
    }

    previousMessageCountRef.current = messages.length
  }, [messages])

  useEffect(() => {
    const handleResize = () => {
      setIsSidebarOpen(window.innerWidth > 1024)
    }

    window.addEventListener('resize', handleResize)
    return () => window.removeEventListener('resize', handleResize)
  }, [])

  useEffect(() => {
    setIsSidebarOpen(window.innerWidth > 1024)
  }, [])

  // Load sessions and clients when user is authenticated
  useEffect(() => {
    if (!user) return

    const initialize = async () => {
      const startupMode = 'sql'
      try {
        setSessionLoading(true)
        const sessionsResponse = await axios.get(`${API_BASE}/chat/sessions`)
        setSessions(sessionsResponse.data || [])
        setMode(startupMode)
        setActiveSessionId(null)
        setMessages([])
        setUploadedDocs([])
        setChartToggles({})
        fetchWorkspaceStats()
      } catch {
        setMode(startupMode)
        setActiveSessionId(null)
        setMessages([])
        setUploadedDocs([])
        setChartToggles({})
      } finally {
        setSessionLoading(false)
      }
    }
    initialize()
  }, [user])

  const handleLogin = (userData) => {
    setUser(userData)
  }

  const handleLogout = async () => {
    try {
      await axios.post(`${API_BASE}/auth/logout`)
    } catch {
      // Ignore errors
    }
    setUser(null)
    setView('chatbot')
    setMessages([])
    setSessions([])
    setActiveSessionId(null)
    setTraceToggles({})
  }

  // Session cookie is a sliding 30-minute idle window server-side (see
  // /auth/touch in auth.py) — this is the client half: reset the window
  // on real activity, and actually log out (same path as the manual
  // logout button) once nothing happens for 30 minutes straight.
  useIdleSessionTimeout({
    enabled: !!user,
    onTimeout: handleLogout,
    timeoutMinutes: 30,
  })

  const isAdmin = () => user?.user_type === 'admin'

  const openSession = async (session) => {
    setMode(session.mode)
    setActiveSessionId(session.id)
    setChartToggles({})
    await Promise.all([loadMessages(session.id), loadDocuments(session.id)])
    if (window.innerWidth <= 1024) {
      setIsSidebarOpen(false)
    }
  }

  const loadMessages = async (sessionId) => {
    const response = await axios.get(`${API_BASE}/chat/sessions/${sessionId}/messages`)
    const parsed = (response.data || []).map((m) => ({
      id: m.id,
      role: m.role,
      mode: m.mode,
      content: m.content,
      feedback: m.feedback ?? null,
      data: m.metadata_json || (m.role === 'assistant' ? {} : undefined),
    }))
    setMessages(parsed)
  }

  const loadDocuments = async (sessionId) => {
    const response = await axios.get(`${API_BASE}/documents`, { params: { session_id: sessionId } })
    const docs = (response.data || []).map((d) => ({
      id: d.id,
      name: d.filename,
      chunks: d.chunk_count,
    }))
    setUploadedDocs(docs)
  }

  const handleModeChange = async (nextMode) => {
    if (loading || sessionLoading || nextMode === mode) return
    setMode(nextMode)
    setActiveSessionId(null)
    setMessages([])
    setUploadedDocs([])
    setChartToggles({})
    setTraceToggles({})
    if (window.innerWidth <= 1024) {
      setIsSidebarOpen(false)
    }
  }

  const goHome = () => {
    if (loading || sessionLoading) return
    setActiveSessionId(null)
    setMessages([])
    setUploadedDocs([])
    setChartToggles({})
    setTraceToggles({})
    if (window.innerWidth <= 1024) {
      setIsSidebarOpen(false)
    }
    setView('chatbot')
  }

  const createSessionForMode = async (targetMode) => {
    const title = 'New Conversation'
    const response = await axios.post(`${API_BASE}/chat/sessions`, {
      mode: targetMode,
      title,
    })
    const newSession = response.data
    setSessions((prev) => [newSession, ...prev])
    setActiveSessionId(newSession.id)
    fetchWorkspaceStats()
    return newSession.id
  }

  const handlePinChange = (sessionId, pinned) => {
    setSessions((prev) =>
      prev.map((s) => (s.id === sessionId ? { ...s, pinned } : s))
    )
  }

  const handleExportSession = async () => {
    if (!activeSessionId) return
    try {
      await exportSession(activeSessionId, 'markdown')
    } catch {
      // exportSession already throws on network failure; nothing else to do here
    }
  }

  const handleDeleteSession = async (sessionId) => {
    if (window.confirm('Are you sure you want to delete this session?')) {
      try {
        setSessionLoading(true)
        await axios.delete(`${API_BASE}/chat/sessions/${sessionId}`)
        setSessions((prev) => prev.filter((s) => s.id !== sessionId))
        if (activeSessionId === sessionId) {
          setActiveSessionId(null)
          setMessages([])
          setUploadedDocs([])
          setChartToggles({})
        }
        fetchWorkspaceStats()
      } catch (error) {
        alert('Failed to delete session: ' + (error.response?.data?.detail || error.message))
      } finally {
        setSessionLoading(false)
      }
    }
  }

  const handleDocumentUpload = async (file) => {
    let currentSessionId = activeSessionId

    // Create session if it doesn't exist
    if (!currentSessionId) {
      try {
        setSessionLoading(true)
        currentSessionId = await createSessionForMode('document')
      } catch (error) {
        alert('Failed to create session: ' + (error.response?.data?.detail || error.message))
        setSessionLoading(false)
        return
      } finally {
        setSessionLoading(false)
      }
    }

    try {
      setDocumentLoading(true)
      const formData = new FormData()
      formData.append('file', file)
      formData.append('session_id', currentSessionId)

      const response = await axios.post(`${API_BASE}/documents/upload`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })

      if (response.data.success) {
        await loadDocuments(currentSessionId)
        setMessages((prev) => [
          ...prev,
          {
            id: `local-${Date.now()}`,
            role: 'system',
            mode: 'document',
            content: `Uploaded "${file.name}" (${response.data.chunks_created} chunks)`,
          },
        ])
        fetchWorkspaceStats()
      } else {
        setMessages((prev) => [
          ...prev,
          {
            id: `local-${Date.now()}`,
            role: 'assistant',
            mode: 'document',
            data: { success: false, error: response.data.error },
          },
        ])
      }
    } catch (error) {
      setMessages((prev) => [
        ...prev,
        {
          id: `local-${Date.now()}`,
          role: 'assistant',
          mode: 'document',
          data: { success: false, error: error.response?.data?.detail || error.message },
        },
      ])
    } finally {
      setDocumentLoading(false)
    }
  }

  const handleDeleteDocument = async (docId) => {
    if (!activeSessionId) return
    try {
      setDocumentLoading(true)
      await axios.delete(`${API_BASE}/documents/${docId}`, {
        params: { session_id: activeSessionId },
      })
      await loadDocuments(activeSessionId)
      setMessages((prev) => [
        ...prev,
        {
          id: `local-${Date.now()}`,
          role: 'system',
          mode: 'document',
          content: 'Document deleted from session and database.',
        },
      ])
      fetchWorkspaceStats()
    } catch (error) {
      setMessages((prev) => [
        ...prev,
        {
          id: `local-${Date.now()}`,
          role: 'assistant',
          mode: 'document',
          data: { success: false, error: error.response?.data?.detail || error.message },
        },
      ])
    } finally {
      setDocumentLoading(false)
    }
  }

  const handleStopGeneration = () => {
    if (streamAbortRef.current) {
      streamAbortRef.current.abort()
    }
  }

  const handleContinueGeneration = (message) => {
    if (mode !== 'chat') return
    const continuationPrompt = `Continue the previous assistant response from where it stopped.\n\nPartial response:\n${message.content || ''}`
    handleSubmit(null, continuationPrompt)
  }

  const handleSubmit = async (e, directQuery = null, regenerateId = null) => {
    if (e) e.preventDefault()
    const queryText = directQuery || ''
    const trimmed = queryText.trim()
    if (!trimmed) return

    let currentSessionId = activeSessionId

    // Create session if it doesn't exist
    if (!currentSessionId) {
      try {
        currentSessionId = await createSessionForMode(mode)
      } catch (error) {
        setMessages((prev) => [
          ...prev,
          {
            id: `local-error-${Date.now()}`,
            role: 'assistant',
            mode,
            data: {
              success: false,
              error: error.response?.data?.detail || error.message,
            },
          },
        ])
        return
      }
    }

    const userMessage = {
      id: `local-user-${Date.now()}`,
      role: 'user',
      mode,
      content: trimmed,
    }
    if (!regenerateId) {
      setMessages((prev) => [...prev, userMessage])
    }
    setLoading(true)

    // Snapshot the message being regenerated into its version history so
    // the old answer isn't lost, then clear it to a pending/streaming state
    // reusing the SAME message id — this is what stacks answers as versions
    // on one message instead of appending a duplicate message pair.
    const stashVersion = (id, resetData) => {
      setMessages((prev) => prev.map((m) => (
        m.id === id
          ? { ...m, versions: [...(m.versions || []), { content: m.content, data: m.data }], content: '', data: resetData }
          : m
      )))
    }

    let streamingAssistantId = null
    let pendingAssistantId = null

    try {
      let result

      const isDecisionQuery = mode === 'chat' && trimmed.toLowerCase().startsWith('/decision ')

      if (mode === 'chat' && !isDecisionQuery) {
        const assistantMessageId = regenerateId || `local-assistant-${Date.now()}`
        streamingAssistantId = assistantMessageId
        setStreamingMessageId(assistantMessageId)

        if (regenerateId) {
          stashVersion(assistantMessageId, { streaming: true, status: 'streaming' })
        } else {
          setMessages((prev) => [...prev, {
            id: assistantMessageId,
            role: 'assistant',
            mode,
            content: '',
            data: {
              streaming: true,
              status: 'streaming',
            },
          }])
        }

        const controller = new AbortController()
        streamAbortRef.current = controller

        const response = await fetch(`${API_BASE}/chat/general/stream`, {
          method: 'POST',
          credentials: 'include',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            message: trimmed,
            session_id: currentSessionId,
          }),
          signal: controller.signal,
        })

        if (!response.ok) {
          const errorText = await response.text()
          throw new Error(errorText || 'Streaming request failed')
        }

        const reader = response.body?.getReader()
        if (!reader) {
          throw new Error('Streaming response is unavailable')
        }

        const decoder = new TextDecoder()
        let buffer = ''
        let currentEvent = 'message'
        let eventData = []

        const updateStreamMessage = (updater) => {
          setMessages((prev) => prev.map((message) => (
            message.id === assistantMessageId ? updater(message) : message
          )))
        }

        // ROOT CAUSE of the remaining per-word jank: the backend emits one
        // SSE 'token' event per model token — ~90/sec at normal speed (see
        // "chunk_count=901 ... stream end" over ~10s in the backend logs).
        // Calling setMessages() on every single one of those means the
        // `messages` state living in App() commits ~90 times a second,
        // and EVERY commit walks the whole App() render tree (Suspense
        // boundaries, sidebar, composer, all of it) to find what bailed
        // out via memo — even once bail-out is cheap, doing that 90x/sec
        // is real main-thread work and is what was still visibly
        // stuttering the page. The fix: accumulate chunks in a plain
        // variable and only commit to React state a few times a second,
        // not once per token. The visible text still streams smoothly
        // (buffered chunks catch up on each flush) but the number of
        // React commits — and therefore renders of anything, anywhere —
        // drops by ~8-10x.
        let pendingChunk = ''
        let flushTimer = null
        const FLUSH_INTERVAL_MS = 80

        const flushPendingChunk = () => {
          if (flushTimer) {
            clearTimeout(flushTimer)
            flushTimer = null
          }
          if (!pendingChunk) return
          const toApply = pendingChunk
          pendingChunk = ''
          updateStreamMessage((message) => ({
            ...message,
            content: `${message.content || ''}${toApply}`,
            data: {
              ...(message.data || {}),
              response: `${message.content || ''}${toApply}`,
              streaming: true,
              status: 'streaming',
            },
          }))
        }

        const scheduleFlush = () => {
          if (flushTimer) return
          flushTimer = setTimeout(() => {
            flushTimer = null
            flushPendingChunk()
          }, FLUSH_INTERVAL_MS)
        }

        const applyStreamEvent = (eventName, payload) => {
          if (eventName === 'session' && payload?.session_id) {
            setActiveSessionId(payload.session_id)
            return
          }

          if (eventName === 'token' && typeof payload?.chunk === 'string') {
            // Buffer instead of committing to state immediately.
            pendingChunk += payload.chunk
            scheduleFlush()
            return
          }

          if (eventName === 'done') {
            // Drop any buffered-but-not-yet-flushed chunk — the 'done'
            // payload carries the full final response text anyway, and
            // letting a stray scheduled flush fire after streaming=false
            // has been set would just append a stale duplicate.
            if (flushTimer) {
              clearTimeout(flushTimer)
              flushTimer = null
            }
            pendingChunk = ''
            updateStreamMessage((message) => ({
              ...message,
              content: payload?.response || message.content,
              data: {
                ...(message.data || {}),
                ...(payload || {}), // merge any chart or extra fields from the done payload
                response: payload?.response || message.content,
                streaming: false,
                status: 'complete',
              },
            }))
            // Auto-open chart if provided in payload
            try {
              if (payload?.chart) {
                setChartToggles((prev) => ({ ...prev, [assistantMessageId]: true }))
              }
            } catch (e) {
              // ignore
            }
            return
          }

          if (eventName === 'error') {
            if (flushTimer) {
              clearTimeout(flushTimer)
              flushTimer = null
            }
            pendingChunk = ''
            updateStreamMessage((message) => ({
              ...message,
              data: {
                ...(message.data || {}),
                success: false,
                error: payload?.error || 'Streaming chat failed',
                streaming: false,
                status: 'error',
              },
            }))
          }
        }

        let done = false
        try {
          while (!done) {
            const { value, done: readerDone } = await reader.read()
            if (readerDone) break

            buffer += decoder.decode(value, { stream: true })

            let boundaryIndex = buffer.indexOf('\n\n')
            while (boundaryIndex !== -1) {
              const rawEvent = buffer.slice(0, boundaryIndex)
              buffer = buffer.slice(boundaryIndex + 2)

              const lines = rawEvent.split('\n')
              currentEvent = 'message'
              eventData = []

              for (const line of lines) {
                if (line.startsWith('event:')) {
                  currentEvent = line.slice('event:'.length).trim()
                } else if (line.startsWith('data:')) {
                  eventData.push(line.slice('data:'.length).trim())
                }
              }

              let parsedPayload = null
              if (eventData.length > 0) {
                const payloadText = eventData.join('\n')
                try {
                  parsedPayload = JSON.parse(payloadText)
                } catch {
                  parsedPayload = { raw: payloadText }
                }
              }

              applyStreamEvent(currentEvent, parsedPayload)
              if (currentEvent === 'done' || currentEvent === 'error') {
                done = true
                break
              }

              boundaryIndex = buffer.indexOf('\n\n')
            }
          }
        } finally {
          // Runs on normal completion, on the reader throwing (e.g. Stop
          // button aborts the fetch), or on any other exception — either
          // way, whatever chunk was buffered but not yet committed to
          // state gets applied instead of silently disappearing.
          flushPendingChunk()
        }

        // Title is generated server-side (see backend _maybe_generate_session_title) —
        // just refetch sessions below so the sidebar picks up whatever it named this one.

        const refreshedSessions = await axios.get(`${API_BASE}/chat/sessions`)
        setSessions(refreshedSessions.data || [])
        fetchWorkspaceStats()

        return
      }

      if (mode === 'chat' && isDecisionQuery) {
        // Was a single axios.post that waited on the full JSON with no
        // progress signal. Backend now exposes /decision/stream, which
        // emits *stage* events (sql -> rag -> generating -> done) rather
        // than token-level chunks — the underlying generation still asks
        // the model for one strict JSON blob and retries wholesale on a
        // parse failure, so streaming individual tokens of it would mean
        // rendering half a JSON key and then possibly discarding it. What
        // IS real and streamable is which stage is currently running.
        const decisionQuery = trimmed.slice('/decision '.length).trim()

        if (regenerateId) {
          pendingAssistantId = regenerateId
          stashVersion(pendingAssistantId, { pending: true, pendingKind: 'decision', stage: 'sql' })
        } else {
          pendingAssistantId = `local-assistant-${Date.now()}`
          setMessages((prev) => [...prev, {
            id: pendingAssistantId,
            role: 'assistant',
            mode,
            content: '',
            data: { pending: true, pendingKind: 'decision', stage: 'sql' },
          }])
        }

        const updateDecisionMessage = (updater) => {
          setMessages((prev) => prev.map((message) => (
            message.id === pendingAssistantId ? updater(message) : message
          )))
        }

        const controller = new AbortController()
        streamAbortRef.current = controller

        const response = await fetch(`${DECISION_API}/stream`, {
          method: 'POST',
          credentials: 'include',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ query: decisionQuery, use_sql: true, use_rag: true }),
          signal: controller.signal,
        })

        if (!response.ok) {
          const errorText = await response.text()
          throw new Error(errorText || 'Decision stream request failed')
        }

        const reader = response.body?.getReader()
        if (!reader) {
          throw new Error('Decision stream response is unavailable')
        }

        const decoder = new TextDecoder()
        let buffer = ''
        let done = false

        while (!done) {
          const { value, done: readerDone } = await reader.read()
          if (readerDone) break

          buffer += decoder.decode(value, { stream: true })
          let boundaryIndex = buffer.indexOf('\n\n')

          while (boundaryIndex !== -1) {
            const rawEvent = buffer.slice(0, boundaryIndex)
            buffer = buffer.slice(boundaryIndex + 2)

            let currentEvent = 'message'
            const eventData = []
            for (const line of rawEvent.split('\n')) {
              if (line.startsWith('event:')) currentEvent = line.slice('event:'.length).trim()
              else if (line.startsWith('data:')) eventData.push(line.slice('data:'.length).trim())
            }

            let payload = null
            if (eventData.length > 0) {
              try { payload = JSON.parse(eventData.join('\n')) } catch { payload = null }
            }

            if (currentEvent === 'stage' && payload?.stage) {
              updateDecisionMessage((message) => ({
                ...message,
                data: { ...(message.data || {}), pending: true, pendingKind: 'decision', stage: payload.stage },
              }))
            } else if (currentEvent === 'done') {
              updateDecisionMessage((message) => ({
                ...message,
                content: JSON.stringify(payload?.decision || {}),
                data: { ...payload, pending: false },
              }))
              done = true
            } else if (currentEvent === 'error') {
              updateDecisionMessage((message) => ({
                ...message,
                data: { pending: false, success: false, error: payload?.error || 'Decision generation failed' },
              }))
              done = true
            }

            boundaryIndex = buffer.indexOf('\n\n')
          }
        }

        // Title is generated server-side (see backend _maybe_generate_session_title) —
        // just refetch sessions below so the sidebar picks up whatever it named this one.

        const refreshedSessions = await axios.get(`${API_BASE}/chat/sessions`)
        setSessions(refreshedSessions.data || [])
        fetchWorkspaceStats()

        return
      }

      if (mode === 'sql' || mode === 'document') {
        // SQL and document mode used to show nothing while waiting — no bubble,
        // no thinking indicator — unlike chat mode which shows one immediately.
        // Push the same kind of placeholder here so the UX is consistent.
        pendingAssistantId = regenerateId || `local-assistant-${Date.now()}`
        if (regenerateId) {
          stashVersion(pendingAssistantId, { pending: true })
        } else {
          setMessages((prev) => [...prev, {
            id: pendingAssistantId,
            role: 'assistant',
            mode,
            content: '',
            data: { pending: true },
          }])
        }
      }

      if (mode === 'sql') {
        result = await axios.post(`${API_BASE}/sql/generate`, {
          query: trimmed,
          session_id: currentSessionId,
          execute: true,
        })
      } else if (mode === 'document') {
        result = await axios.post(`${API_BASE}/documents/ask`, {
          question: trimmed,
          session_id: currentSessionId,
        })
      } else {
        result = await axios.post(`${API_BASE}/chat/general`, {
          message: trimmed,
          session_id: currentSessionId,
        })
      }

      // Title is generated server-side (see backend _maybe_generate_session_title) —
      // no client-side title logic needed for this non-streaming path either.

      const assistantMessage = {
        id: pendingAssistantId || `local-assistant-${Date.now()}`,
        role: 'assistant',
        mode,
        content: mode === 'sql'
          ? (result.data.sql || '')
          : (result.data.response || result.data.answer || ''),
        data: result.data,
      }
      if (pendingAssistantId) {
        setMessages((prev) => prev.map((m) => (m.id === pendingAssistantId ? assistantMessage : m)))
      } else {
        setMessages((prev) => [...prev, assistantMessage])
      }
      // Auto-open chart for non-streaming responses when chart config present
      try {
        if (assistantMessage.data?.chart) {
          setChartToggles((prev) => ({ ...prev, [assistantMessage.id]: true }))
        }
      } catch (e) {
        // ignore
      }
      const refreshedSessions = await axios.get(`${API_BASE}/chat/sessions`)
      setSessions(refreshedSessions.data || [])
      fetchWorkspaceStats()
    } catch (error) {
      if (error.name === 'AbortError') {
        if (streamingAssistantId) {
          setMessages((prev) => prev.map((message) => {
            if (message.id !== streamingAssistantId) return message
            return {
              ...message,
              data: {
                ...(message.data || {}),
                streaming: false,
                status: 'cancelled',
              },
            }
          }))
        }
        return
      }

      if (mode === 'chat' && streamingAssistantId) {
        setMessages((prev) => prev.map((message) => {
          if (message.id !== streamingAssistantId) return message
          return {
            ...message,
            data: {
              ...(message.data || {}),
              success: false,
              error: error.response?.data?.detail || error.message,
              streaming: false,
              status: 'error',
            },
          }
        }))
        return
      }

      const assistantMessage = {
        id: `local-error-${Date.now()}`,
        role: 'assistant',
        mode,
        data: {
          success: false,
          error: error.response?.data?.detail || error.message,
        },
      }
      if (pendingAssistantId) {
        setMessages((prev) => prev.map((m) => (m.id === pendingAssistantId ? { ...assistantMessage, id: pendingAssistantId } : m)))
      } else {
        setMessages((prev) => [...prev, assistantMessage])
      }
    } finally {
      streamAbortRef.current = null
      setStreamingMessageId(null)
      setLoading(false)
    }
  }

  const toggleChart = (messageId) => {
    setChartToggles((prev) => ({
      ...prev,
      [messageId]: !prev[messageId],
    }))
  }

  const toggleTrace = (messageId) => {
    setTraceToggles((prev) => ({
      ...prev,
      [messageId]: !prev[messageId],
    }))
  }

  const [copiedMessageId, setCopiedMessageId] = useState(null)
  const [copiedType, setCopiedType] = useState(null) // 'text' | 'table' | 'chart'

  const showCopyFeedback = (messageId, type) => {
    setCopiedMessageId(messageId)
    setCopiedType(type)
    setTimeout(() => { setCopiedMessageId(null); setCopiedType(null) }, 2000)
  }

  const handleCopyMessage = async (messageId, fallbackText) => {
    try {
      // Find the assistant panel for this message and grab the rendered content HTML
      // This preserves tables, bold, formatting, etc.
      const panels = document.querySelectorAll('.assistant-panel')
      let contentHtml = ''
      let contentText = fallbackText

      // Get the last panel's content (the one just rendered with this message)
      for (const panel of panels) {
        // Skip the copy button, grab the inner content
        const clone = panel.cloneNode(true)
        // Remove the copy button from the clone
        const copyBtn = clone.querySelector('.copy-msg-btn')
        if (copyBtn) copyBtn.remove()
        // Remove trace sections and toolbar buttons
        clone.querySelectorAll('.chart-toolbar, .ghost-btn, [class*="trace"]').forEach(el => el.remove())
        contentHtml = clone.innerHTML
        contentText = clone.innerText || clone.textContent || fallbackText
      }

      if (contentHtml) {
        await navigator.clipboard.write([
          new ClipboardItem({
            'text/html': new Blob([contentHtml], { type: 'text/html' }),
            'text/plain': new Blob([contentText], { type: 'text/plain' }),
          })
        ])
      } else {
        await navigator.clipboard.writeText(fallbackText)
      }
      showCopyFeedback(messageId, 'text')
    } catch {
      // Fallback: plain text only
      navigator.clipboard.writeText(fallbackText).then(() => showCopyFeedback(messageId, 'text'))
    }
  }

  // Copy table as both HTML (for Word/email/Slack) and TSV (for Excel/Sheets)
  const handleCopyTable = async (messageId, columns, rows) => {
    if (!columns || !rows) return

    // Build HTML table
    const htmlRows = rows.map(row =>
      '<tr>' + columns.map(col => `<td style="border:1px solid #ddd;padding:6px 10px">${row[col] ?? ''}</td>`).join('') + '</tr>'
    ).join('')
    const html = `<table style="border-collapse:collapse;font-family:sans-serif;font-size:13px"><thead><tr>${columns.map(col => `<th style="border:1px solid #ccc;padding:6px 10px;background:#f5f5f5;font-weight:bold;text-align:left">${col}</th>`).join('')
      }</tr></thead><tbody>${htmlRows}</tbody></table>`

    // Build TSV plain text fallback
    const tsv = columns.join('\t') + '\n' + rows.map(row => columns.map(col => row[col] ?? '').join('\t')).join('\n')

    try {
      // Write both HTML and plain text formats to clipboard
      await navigator.clipboard.write([
        new ClipboardItem({
          'text/html': new Blob([html], { type: 'text/html' }),
          'text/plain': new Blob([tsv], { type: 'text/plain' }),
        })
      ])
      showCopyFeedback(messageId, 'table')
    } catch {
      // Fallback: write TSV only
      navigator.clipboard.writeText(tsv).then(() => showCopyFeedback(messageId, 'table'))
    }
  }

  // Copy chart as PNG image to clipboard
  const handleCopyChart = async (messageId) => {
    try {
      const panels = document.querySelectorAll('.assistant-panel')
      let svgEl = null
      for (const panel of panels) {
        const svg = panel.querySelector('.mpl-chart-wrapper svg.recharts-surface')
        if (svg) { svgEl = svg; break }
      }
      if (!svgEl) return

      const svgData = new XMLSerializer().serializeToString(svgEl)
      const svgBlob = new Blob([svgData], { type: 'image/svg+xml;charset=utf-8' })
      const url = URL.createObjectURL(svgBlob)

      const img = new Image()
      img.onload = () => {
        const canvas = document.createElement('canvas')
        canvas.width = img.naturalWidth * 2
        canvas.height = img.naturalHeight * 2
        const ctx = canvas.getContext('2d')
        ctx.scale(2, 2)
        ctx.fillStyle = '#ffffff'
        ctx.fillRect(0, 0, img.naturalWidth, img.naturalHeight)
        ctx.drawImage(img, 0, 0)
        canvas.toBlob(async (blob) => {
          if (blob) {
            try {
              await navigator.clipboard.write([
                new ClipboardItem({ 'image/png': blob })
              ])
              showCopyFeedback(messageId, 'chart')
            } catch {
              const a = document.createElement('a')
              a.href = URL.createObjectURL(blob)
              a.download = 'chart.png'
              a.click()
              showCopyFeedback(messageId, 'chart')
            }
          }
          URL.revokeObjectURL(url)
        }, 'image/png')
      }
      img.src = url
    } catch (err) {
      console.error('Failed to copy chart:', err)
    }
  }

  const handleRegenerate = (assistantMessage) => {
    const idx = messages.findIndex((m) => m.id === assistantMessage.id)
    if (idx <= 0) return
    // walk back to the user message this reply answered
    for (let i = idx - 1; i >= 0; i--) {
      if (messages[i].role === 'user') {
        // Pass the message's own id through so handleSubmit regenerates it
        // in place (stacked as a version) instead of appending a whole new
        // duplicate Q&A pair to the bottom of the thread.
        handleSubmit(null, messages[i].content, assistantMessage.id)
        return
      }
    }
  }


  // NOTE: this used to be `const MessageList = () => (...)`, called as
  // <MessageList />. Same bug class as AssistantMessage/UserMessage/
  // SystemMessage before: a component defined fresh inside App() gets a
  // brand new function identity every time App() re-renders (every ~80ms
  // during streaming, after the token-buffering fix). React sees a "new
  // component type" at that JSX position and tears down + remounts the
  // ENTIRE chat pane — every message bubble, scroll position lost, the
  // .message-entry slideUp animation replaying on every message, all of
  // it — instead of just patching the one thing that changed. That's
  // what was still causing the whole screen to jump/re-render.
  // Fix: this is now a plain function that RETURNS jsx, called directly
  // as `{renderMessageList()}` below instead of `<MessageList />`. Same
  // markup, but there's no component boundary here to lose identity —
  // it's just part of App()'s own render output, so React diffs it
  // in place like any other JSX instead of remounting a subtree.
  const renderMessageList = () => (
    <div className={`chat-area flex-1 ${messages.length === 0 ? 'is-empty' : ''}`}>
      {messages.length === 0 ? (
        mode === 'document' && uploadedDocs.length > 0 ? (
          <div className="document-workspace-gallery">
            <div className="workspace-gallery-header">
              <h3>Document Repository</h3>
              <p>Select a document to ask questions, or preview its indexed contents.</p>
            </div>
            <div className="document-gallery-grid">
              {uploadedDocs.map((doc) => {
                const pagesCount = Math.max(1, Math.round(doc.chunks / 2.5))
                const isPdf = doc.name.toLowerCase().endsWith('.pdf')
                
                return (
                  <div key={doc.id} className="glass-document-card">
                    <div className="doc-card-thumbnail" style={{ background: isPdf ? 'rgba(239, 68, 68, 0.08)' : 'rgba(99, 102, 241, 0.08)' }}>
                      <span className="doc-type-icon">{isPdf ? <FileText size={26} /> : <File size={26} />}</span>
                      <span className="doc-type-badge" style={{ background: isPdf ? '#ef4444' : '#6366f1' }}>
                        {isPdf ? 'PDF' : 'TXT'}
                      </span>
                    </div>
                    <div className="doc-card-info">
                      <h4 className="doc-card-title" title={doc.name}>{doc.name}</h4>
                      <div className="doc-card-metadata">
                        <span className="doc-pages">{pagesCount} {pagesCount === 1 ? 'page' : 'pages'}</span>
                        <span className="doc-status-badge"><CheckCircle2 size={12} /> Indexed</span>
                      </div>
                    </div>
                    <div className="doc-card-actions flex gap-2 w-full mt-2">
                      <button 
                        className="btn-primary btn-small flex-1 text-xs font-semibold"
                        onClick={() => {
                          messageBarRef.current?.setText(`Summarize the document "${doc.name}"`)
                        }}
                      >
                        Ask AI
                      </button>
                      <button 
                        className="btn-danger btn-small text-xs px-2"
                        onClick={() => handleDeleteDocument(doc.id)}
                        disabled={loading}
                        title="Delete document"
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        ) : (
          mode === 'sql' ? (
            <div className="sql-empty-state sql-theme">
              <div className="sql-empty-header">
                <div className="sql-empty-icon"><BarChart3 size={32} /></div>
                <h2>SQL Analytics Workspace</h2>
                <p>Ask a question about your database in natural language to generate SQL, execute queries, and render visual charts.</p>
              </div>
            </div>
          ) : mode === 'document' ? (
            <div className="document-empty-state document-theme">
              <div className="document-empty-header">
                <div className="document-empty-icon"><FolderOpen size={32} /></div>
                <h2>RAG Document Workspace</h2>
                <p>Upload PDF, TXT, or DOCX documents to query them, extract details, and perform semantic Q&A.</p>
              </div>
            </div>
          ) : (
            <div className="chat-empty-state chat-theme">
              <div className="chat-empty-header">
                <div className="chat-empty-icon"><Sparkles size={32} /></div>
                <h2>General AI Assistant</h2>
                <p>Ask questions, optimize code structures, summarize reports, and interact with the AI assistant in general mode.</p>
              </div>
              <div className="chat-empty-suggestions" role="group" aria-label="Suggested prompts">
                {[
                  'Summarize this quarter\'s key metrics',
                  'Explain a complex topic simply',
                  'Draft an email to my team',
                  'Help me debug a piece of code',
                ].map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    className="chat-empty-suggestion-chip"
                    onClick={() => {
                      messageBarRef.current?.setText(suggestion)
                    }}
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          )
        )
      ) : (
        // Every message was a live DOM node forever, even 300 messages
        // deep into a long session — VirtualMessageList windows that down
        // to what's near the viewport once a thread crosses 50 messages
        // (below that it just renders everything, no windowing overhead).
        <VirtualMessageList
          messages={messages}
          containerRef={chatScrollRef}
          estimatedItemHeight={140}
          renderMessage={(message, index) => {
            const messageKey = message.id ?? `message-${index}`
            const shouldAnimate = newlyAnimatedMessageKeys.includes(messageKey)
            const messageBody =
              message.role === 'user'
                ? <UserMessage text={message.content || message.text} />
                : message.role === 'system'
                  ? <SystemMessage text={message.content} />
                  : (
                    <AssistantMessage
                      message={message}
                      traceToggles={traceToggles}
                      chartToggles={chartToggles}
                      copiedMessageId={copiedMessageId}
                      copiedType={copiedType}
                      streamingMessageId={streamingMessageId}
                      isAdmin={isAdmin}
                      handleRegenerate={handleRegenerate}
                      handleCopyMessage={handleCopyMessage}
                      handleStopGeneration={handleStopGeneration}
                      handleContinueGeneration={handleContinueGeneration}
                      toggleChart={toggleChart}
                      toggleTrace={toggleTrace}
                      handleCopyChart={handleCopyChart}
                      handleCopyTable={handleCopyTable}
                    />
                  )

            return (
              <div
                key={messageKey}
                className={`opacity-100 transition-all ${shouldAnimate ? 'animate-pulse' : ''}`}
                style={{ '--stagger': index }}
              >
                {messageBody}
              </div>
            )
          }}
        />
      )}
      <div ref={chatEndRef} />
    </div>
  )

  // Show loading while checking authentication
  if (authLoading) {
    return (
      <div className="flex justify-center items-center h-screen bg-gray-50 loading-screen">
        <div className="px-4 py-2 border border-gray-300 rounded-lg bg-white shadow-sm text-sm loading-spinner">Loading...</div>
      </div>
    )
  }

  // Show login page if not authenticated
  if (!user) {
    return <LoginPage onLogin={handleLogin} />
  }

  return (
    <div className="flex flex-col h-screen relative bg-gray-50 text-gray-900 app-shell">
      {/* View Header */}
      <header className="app-header">
        <div className="header-left">
          {view === 'chatbot' && (
            <button
              className="lg:hidden p-1 mr-1 text-gray-600 hover:text-gray-900 transition-colors"
              onClick={() => setIsSidebarOpen((prev) => !prev)}
              aria-label="Toggle sidebar"
            >
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <line x1="3" y1="12" x2="21" y2="12"></line>
                <line x1="3" y1="6" x2="21" y2="6"></line>
                <line x1="3" y1="18" x2="21" y2="18"></line>
              </svg>
            </button>
          )}
          <button
            className="brand-home-btn"
            onClick={goHome}
            aria-label="Go to home"
          >
            <h1>n-Talk</h1>
          </button>
          <p className="brand-subtitle hidden sm:block">Smart workspace for data, documents, and AI chat</p>
        </div>
        <div className="header-right flex-wrap">
          <button
            className={`nav-btn ${view === 'chatbot' ? 'active' : ''}`}
            onClick={() => setView('chatbot')}
          >
            Chat
          </button>
          {isAdmin() && (
            <>
              <button
                className={`nav-btn ${view === 'admin' ? 'active' : ''}`}
                onClick={() => setView('admin')}
              >
                Clients
              </button>
              <button
                className={`nav-btn ${view === 'access' ? 'active' : ''}`}
                onClick={() => setView('access')}
              >
                Access
              </button>
              <button
                className={`nav-btn ${view === 'users' ? 'active' : ''}`}
                onClick={() => setView('users')}
              >
                Users
              </button>
              <button
                className={`nav-btn ${view === 'analytics' ? 'active' : ''}`}
                onClick={() => setView('analytics')}
              >
                Analytics
              </button>
              <button
                className={`nav-btn ${view === 'databases' ? 'active' : ''}`}
                onClick={() => setView('databases')}
              >
                Databases
              </button>
              <button
                className={`nav-btn ${view === 'prompts' ? 'active' : ''}`}
                onClick={() => setView('prompts')}
              >
                Prompts
              </button>
            </>
          )}
        </div>
      </header>

      {/* Admin Panel View - Clients */}
      {view === 'admin' && isAdmin() && (
        <div className="admin-view-wrapper">
          <Suspense fallback={renderViewLoader('Loading client panel...')}>
            <ClientManagementPanel />
          </Suspense>
        </div>
      )}

      {view === 'access' && isAdmin() && (
        <div className="admin-view-wrapper">
          <Suspense fallback={renderViewLoader('Loading API access...')}>
            <ClientAccessPanel />
          </Suspense>
        </div>
      )}

      {/* Users Management View */}
      {view === 'users' && isAdmin() && (
        <div className="admin-view-wrapper">
          <Suspense fallback={renderViewLoader('Loading user panel...')}>
            <UserManagementPanel />
          </Suspense>
        </div>
      )}

      {/* Analytics View */}
      {view === 'analytics' && isAdmin() && (
        <div className="admin-view-wrapper">
          <Suspense fallback={renderViewLoader('Loading analytics...')}>
            <AnalyticsDashboard defaultViewType="clients" />
          </Suspense>
        </div>
      )}

      {/* Databases View */}
      {view === 'databases' && isAdmin() && (
        <div className="admin-view-wrapper">
          <Suspense fallback={renderViewLoader('Loading database panel...')}>
            <DatabaseManagementPanel />
          </Suspense>
        </div>
      )}

      {/* Prompts View */}
      {view === 'prompts' && isAdmin() && (
        <div className="admin-view-wrapper">
          <Suspense fallback={renderViewLoader('Loading prompts...')}>
            <PromptManagementPanel />
          </Suspense>
        </div>
      )}

      {/* Chat View */}
      {view === 'chatbot' && (
        <div className={`flex flex-1 min-h-0 overflow-hidden chat-view-container view-animate ${isSidebarOpen ? 'sidebar-open' : 'sidebar-closed'}`}>
          <aside
            ref={sidebarDrawerRef}
            className={`transition-transform duration-300 fixed lg:relative z-40 left-0 top-0 h-dvh lg:h-full sidebar ${isSidebarOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'} ${isRailPinned ? 'sidebar-pinned-open' : ''}`}
            onTouchStart={handleSidebarTouchStart}
            onTouchMove={handleSidebarTouchMove}
            onTouchEnd={handleSidebarTouchEnd}
          >
            {/* Mobile Close Header */}
            <div className="sidebar-mobile-header flex justify-between items-center lg:hidden mb-2">
              <span className="sidebar-mobile-title">Menu</span>
              <button
                className="sidebar-close-btn"
                onClick={() => setIsSidebarOpen(false)}
                aria-label="Close sidebar"
              >
                <X size={18} strokeWidth={2.5} />
              </button>
            </div>

            {/* Only rendered visually at 768–1024px (see .rail-expand-btn
                in core-layout.css) — expands the icon rail back to a full
                labeled sidebar without triggering the mobile overlay. */}
            <button
              type="button"
              className="rail-expand-btn"
              onClick={() => setIsRailPinned((v) => !v)}
              aria-label={isRailPinned ? 'Collapse sidebar' : 'Expand sidebar'}
              title={isRailPinned ? 'Collapse sidebar' : 'Expand sidebar'}
            >
              {isRailPinned ? <ChevronLeft size={16} /> : <ChevronRight size={16} />}
            </button>

            <div className="mode-switch mb-2">
              <button
                className={`mode-btn ${mode === 'sql' ? 'active' : ''}`}
                onClick={() => handleModeChange('sql')}
              >
                SQL Mode
              </button>
              <button
                className={`mode-btn ${mode === 'chat' ? 'active' : ''}`}
                onClick={() => handleModeChange('chat')}
              >
                Chat Mode
              </button>
              <button
                className={`mode-btn ${mode === 'document' ? 'active' : ''}`}
                onClick={() => handleModeChange('document')}
              >
                Document Mode
              </button>
            </div>

            {mode === 'document' && (
              <Suspense fallback={renderViewLoader('Preparing upload...')}>
                <DocumentUpload
                  onUpload={handleDocumentUpload}
                  isLoading={documentLoading}
                />
              </Suspense>
            )}

            {mode === 'document' && uploadedDocs.length > 0 && (
              <div className="documents-list">
                <div className="section-title">Documents ({uploadedDocs.length})</div>
                <div className="docs-items">
                  {uploadedDocs.map((doc) => (
                    <div key={doc.id} className="doc-item">
                      <div className="doc-header">
                        <div className="doc-name">{doc.name}</div>
                        <button
                          className="doc-delete-btn"
                          onClick={() => handleDeleteDocument(doc.id)}
                          disabled={loading}
                        >
                          Delete
                        </button>
                      </div>
                      <div className="doc-chunks">{doc.chunks} chunks</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="section-title" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              History
              {activeSessionId && (
                <button
                  className="history-delete-btn"
                  onClick={handleExportSession}
                  title="Export this conversation"
                  aria-label="Export this conversation"
                >
                  ⬇
                </button>
              )}
            </div>
            <SessionHistory
              sessions={sessions}
              activeSessionId={activeSessionId}
              onOpen={(s) => !loading && !sessionLoading && openSession(s)}
              onDelete={handleDeleteSession}
              onPinChange={handlePinChange}
              loading={loading || sessionLoading}
            />

            <ThemeToggle />

            <SidebarUserProfile user={user} onLogout={handleLogout} />
          </aside>

          {/* Hamburger menu button removed from here, now in header */}

          {/* Overlay for mobile w-72 h-full bg-white border-r border-gray-200 p-4 flex flex-col gap-4 overflow-y-auto shadow-sm shrink-0 */}
          {view === 'chatbot' && isSidebarOpen && (
            <button
              className="fixed inset-0 bg-black/50 z-30 lg:hidden"
              onClick={() => setIsSidebarOpen(false)}
              aria-label="Close sidebar"
            />
          )}

          <main className="main">
            {isOffline && (
              <div className="offline-banner" role="status">
                You're offline — messages won't send until connection is back.
              </div>
            )}

            <div className="chat-status-bar">
              <span className="status-pill">{mode.toUpperCase()} MODE</span>
              <span className="status-pill secondary">
                {activeSessionId ? 'Active Session' : 'New Session'}
              </span>
              <span className="status-pill secondary">{sessions.length} Total Sessions</span>
            </div>

            {/* Same info as the pills above, collapsed into one dropdown
                below ~900px so it stops eating a permanent row of vertical
                space on smaller viewports (see .status-pill-menu CSS). */}
            <div className="chat-status-menu">
              <button
                type="button"
                className="status-pill-menu-trigger"
                onClick={() => setIsStatusMenuOpen((v) => !v)}
                aria-expanded={isStatusMenuOpen}
                aria-label="Session status"
              >
                {mode.toUpperCase()} MODE
                <ChevronRight size={13} className={`status-pill-menu-chevron${isStatusMenuOpen ? ' open' : ''}`} />
              </button>
              {isStatusMenuOpen && (
                <div className="status-pill-menu-dropdown" role="menu">
                  <div className="status-pill-menu-item">{activeSessionId ? 'Active Session' : 'New Session'}</div>
                  <div className="status-pill-menu-item">{sessions.length} Total Sessions</div>
                </div>
              )}
            </div>

            <div style={{ position: 'relative', flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
              <div className="content" ref={chatScrollRef}>
                <div className="content-inner">
                  {renderMessageList()}
                </div>
              </div>

              {!isPinnedToBottom && streamingMessageId && (
                <button
                  type="button"
                  onClick={jumpToBottom}
                  title="Jump to latest"
                  style={{
                    position: 'absolute',
                    bottom: '16px',
                    left: '50%',
                    transform: 'translateX(-50%)',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                    padding: '8px 14px',
                    borderRadius: '999px',
                    border: '1px solid var(--color-border, #e5e7eb)',
                    background: 'var(--color-surface, #fff)',
                    boxShadow: '0 2px 10px rgba(0,0,0,0.12)',
                    fontSize: '13px',
                    fontWeight: 600,
                    cursor: 'pointer',
                    zIndex: 5,
                  }}
                >
                  <ChevronRight size={13} style={{ transform: 'rotate(90deg)' }} />
                  Generating — jump to latest
                </button>
              )}
            </div>

            <div className="msg-bar-wrapper">
              <MessageInputBar
                ref={messageBarRef}
                mode={mode}
                model={currentModel}
                loading={loading}
                sessionLoading={sessionLoading}
                disabled={isOffline}
                onSubmit={(text) => handleSubmit(null, text)}
                onStop={handleStopGeneration}
              />
            </div>
          </main>
        </div>
      )}
    </div>
  )
}

export default App