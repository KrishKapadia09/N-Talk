import { memo, useCallback, useLayoutEffect, useMemo, useRef, useState } from 'react'

/**
 * Memoized single message — only re-renders when its own content/role
 * changes, not when sibling messages update (fixes re-render storms on
 * long chats with streaming).
 */
export const MessageBubble = memo(function MessageBubble({ message, renderContent }) {
  return renderContent(message)
}, (prev, next) => {
  return (
    prev.message.id === next.message.id &&
    prev.message.content === next.message.content &&
    prev.message.streaming === next.message.streaming
  )
})

/**
 * Wraps a rendered message and reports its real rendered height via
 * ResizeObserver. Message rows here are wildly non-uniform — a one-line
 * "ok" vs. a full SQL trace + chart + decision panel can differ by 10x —
 * so a single estimatedItemHeight guess (the old approach) drifted the
 * scrollbar and jumped content as soon as windowing kicked in past 50
 * messages. This measures the actual height once rendered and reports it
 * back so spacer sizing reflects reality, not a guess.
 */
function MeasuredItem({ id, onMeasure, children }) {
  const elRef = useRef(null)

  useLayoutEffect(() => {
    const el = elRef.current
    if (!el) return
    // Report initial size immediately (ResizeObserver's first callback is
    // async and would otherwise leave a one-frame gap using the fallback
    // estimate).
    onMeasure(id, el.getBoundingClientRect().height)

    const observer = new ResizeObserver((entries) => {
      const entry = entries[0]
      if (!entry) return
      const height = entry.borderBoxSize?.[0]?.blockSize ?? entry.contentRect.height
      onMeasure(id, height)
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [id, onMeasure])

  return <div ref={elRef}>{children}</div>
}

/**
 * Lightweight windowing for long chat histories. Renders only messages
 * near the viewport, padding with spacer divs to preserve scroll height.
 * Simpler than react-window — no extra dependency, good enough for
 * chat-length lists (hundreds, not tens of thousands, of messages).
 *
 * Usage:
 *   <VirtualMessageList
 *     messages={messages}
 *     estimatedItemHeight={90}
 *     renderMessage={(msg) => <MessageBubble key={msg.id} message={msg} renderContent={renderFn} />}
 *   />
 */
export function VirtualMessageList({ messages, estimatedItemHeight = 90, overscan = 6, renderMessage, containerRef }) {
  const [range, setRange] = useState({ start: 0, end: messages.length })
  const localRef = useRef(null)
  const scrollEl = containerRef?.current ? containerRef : localRef

  // id -> measured height. A ref, not state — updated on every
  // ResizeObserver tick, which would be far too often to push through
  // React state directly; recompute() below is what actually triggers a
  // re-render, batched via rAF.
  const heightsRef = useRef(new Map())
  const rafRef = useRef(null)

  const getMessageKey = useCallback((index) => messages[index]?.id ?? `idx-${index}`, [messages])

  // Prefix-sum offsets built from real measured heights where we have
  // them, falling back to the estimate for anything not yet rendered.
  // This is what makes spacer height (and therefore scrollbar size/
  // position) reflect the actual content instead of drifting.
  const offsets = useMemo(() => {
    const arr = new Array(messages.length + 1)
    arr[0] = 0
    for (let i = 0; i < messages.length; i++) {
      const measured = heightsRef.current.get(getMessageKey(i))
      arr[i + 1] = arr[i] + (measured ?? estimatedItemHeight)
    }
    return arr
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [messages.length, estimatedItemHeight, getMessageKey, messages])

  const findIndexForOffset = useCallback((target) => {
    // Binary search over the (monotonic) offsets array.
    let lo = 0
    let hi = messages.length
    while (lo < hi) {
      const mid = (lo + hi) >> 1
      if (offsets[mid + 1] <= target) lo = mid + 1
      else hi = mid
    }
    return lo
  }, [offsets, messages.length])

  const recompute = useCallback(() => {
    const el = scrollEl.current
    if (!el) return
    const scrollTop = el.scrollTop
    const viewportH = el.clientHeight
    const rawStart = findIndexForOffset(scrollTop)
    const rawEnd = findIndexForOffset(scrollTop + viewportH)
    const start = Math.max(0, rawStart - overscan)
    const end = Math.min(messages.length, rawEnd + overscan)
    setRange((prev) => (prev.start === start && prev.end === end ? prev : { start, end }))
  }, [scrollEl, findIndexForOffset, overscan, messages.length])

  useLayoutEffect(() => {
    const el = scrollEl.current
    if (!el) return
    recompute()
    el.addEventListener('scroll', recompute, { passive: true })
    window.addEventListener('resize', recompute)
    return () => {
      el.removeEventListener('scroll', recompute)
      window.removeEventListener('resize', recompute)
    }
  }, [scrollEl, recompute])

  const handleMeasure = useCallback((key, height) => {
    const prevHeight = heightsRef.current.get(key)
    if (prevHeight !== undefined && Math.abs(prevHeight - height) < 1) return

    const el = scrollEl.current
    // If something above the visible window changes height (e.g. a
    // streaming message finishes and its bubble grows), the top spacer
    // would otherwise resize and yank the scroll position with it. Find
    // its index and, if it's above range.start, compensate scrollTop by
    // the same delta so the viewport doesn't visibly jump.
    const index = messages.findIndex((m, i) => getMessageKey(i) === key)
    const isAboveViewport = index !== -1 && index < range.start
    const delta = prevHeight !== undefined ? height - prevHeight : 0

    heightsRef.current.set(key, height)

    if (isAboveViewport && el && delta !== 0) {
      el.scrollTop += delta
    }

    if (rafRef.current) cancelAnimationFrame(rafRef.current)
    rafRef.current = requestAnimationFrame(() => {
      rafRef.current = null
      recompute()
    })
  }, [messages, getMessageKey, range.start, scrollEl, recompute])

  // Below ~50 messages, windowing overhead isn't worth it — just render
  // all, still wrapped in MeasuredItem so heights are warm if the thread
  // later crosses the threshold.
  if (messages.length < 50) {
    return (
      <>
        {messages.map((msg, i) => (
          <MeasuredItem key={getMessageKey(i)} id={getMessageKey(i)} onMeasure={handleMeasure}>
            {renderMessage(msg, i)}
          </MeasuredItem>
        ))}
      </>
    )
  }

  const topSpacerHeight = offsets[range.start]
  const bottomSpacerHeight = offsets[messages.length] - offsets[range.end]

  return (
    <>
      {range.start > 0 && <div style={{ height: topSpacerHeight }} aria-hidden="true" />}
      {messages.slice(range.start, range.end).map((msg, i) => {
        const realIndex = range.start + i
        const key = getMessageKey(realIndex)
        return (
          <MeasuredItem key={key} id={key} onMeasure={handleMeasure}>
            {renderMessage(msg, realIndex)}
          </MeasuredItem>
        )
      })}
      {range.end < messages.length && <div style={{ height: bottomSpacerHeight }} aria-hidden="true" />}
    </>
  )
}
