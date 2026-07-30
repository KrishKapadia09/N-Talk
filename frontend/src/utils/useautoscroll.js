import { useRef, useState, useEffect, useCallback } from 'react'

const NEAR_BOTTOM_PX = 80

/**
 * Handles: auto-scroll-to-bottom on new message (only if user was already
 * near bottom), "jump to latest" pill when scrolled up with new messages,
 * and unread count while scrolled away.
 *
 * Usage:
 *   const { containerRef, bottomRef, showJumpToLatest, unreadCount, scrollToBottom } =
 *     useAutoScroll([messages.length])
 *
 *   <div ref={containerRef} className="chat-scroll">
 *     {messages.map(...)}
 *     <div ref={bottomRef} />
 *   </div>
 *   {showJumpToLatest && (
 *     <button className="jump-to-latest" onClick={scrollToBottom}>
 *       {unreadCount} new message{unreadCount > 1 ? 's' : ''} ↓
 *     </button>
 *   )}
 */
export function useAutoScroll(deps = []) {
  const containerRef = useRef(null)
  const bottomRef = useRef(null)
  const [showJumpToLatest, setShowJumpToLatest] = useState(false)
  const [unreadCount, setUnreadCount] = useState(0)
  const wasNearBottom = useRef(true)

  const isNearBottom = () => {
    const el = containerRef.current
    if (!el) return true
    return el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM_PX
  }

  const scrollToBottom = useCallback((behavior = 'smooth') => {
    bottomRef.current?.scrollIntoView({ behavior })
    setShowJumpToLatest(false)
    setUnreadCount(0)
  }, [])

  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const onScroll = () => {
      const near = isNearBottom()
      wasNearBottom.current = near
      if (near) {
        setShowJumpToLatest(false)
        setUnreadCount(0)
      }
    }
    el.addEventListener('scroll', onScroll)
    return () => el.removeEventListener('scroll', onScroll)
  }, [])

  useEffect(() => {
    if (wasNearBottom.current) {
      scrollToBottom('auto')
    } else {
      setShowJumpToLatest(true)
      setUnreadCount(c => c + 1)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)

  return { containerRef, bottomRef, showJumpToLatest, unreadCount, scrollToBottom }
}
