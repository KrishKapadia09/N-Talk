import { useEffect, useRef } from 'react'
import axios from 'axios'
import { API_BASE } from './deployment'

const ACTIVITY_EVENTS = ['mousedown', 'keydown', 'scroll', 'touchstart', 'wheel']

/**
 * 30-minute idle session timeout that resets on real user activity.
 *
 * Two things happen on activity, at different rates:
 *  - A local countdown (setTimeout) resets on every qualifying event —
 *    this is what actually fires `onTimeout` if nothing happens for
 *    `timeoutMinutes`, and it's instant/local, no network round trip.
 *  - A call to POST /auth/touch, which slides the *server-side* session
 *    cookie's own expiry forward — throttled to at most once per
 *    `touchThrottleMs`, since we don't want a network request on every
 *    single mousemove. Without this half, the frontend timer resetting
 *    would give a false sense of "still logged in" while the actual
 *    session_token cookie quietly expired on its original fixed schedule.
 *
 * `enabled` should be tied to "is there a logged-in user" — this hook
 * does nothing (no listeners, no timers) when false.
 */
export function useIdleSessionTimeout({
  enabled,
  onTimeout,
  timeoutMinutes = 30,
  touchThrottleMs = 60_000,
}) {
  const timeoutRef = useRef(null)
  const lastTouchRef = useRef(0)
  const onTimeoutRef = useRef(onTimeout)
  onTimeoutRef.current = onTimeout

  useEffect(() => {
    if (!enabled) return undefined

    const timeoutMs = timeoutMinutes * 60 * 1000

    const resetTimer = () => {
      if (timeoutRef.current) clearTimeout(timeoutRef.current)
      timeoutRef.current = setTimeout(() => {
        onTimeoutRef.current?.()
      }, timeoutMs)
    }

    const handleActivity = () => {
      resetTimer()

      const now = Date.now()
      if (now - lastTouchRef.current < touchThrottleMs) return
      lastTouchRef.current = now

      // Fire-and-forget — a failed touch call shouldn't interrupt what
      // the user was doing. If the session has genuinely expired
      // server-side, the next real API call will 401 and the app's
      // existing auth-check flow handles that already.
      axios.post(`${API_BASE}/auth/touch`).catch(() => {})
    }

    resetTimer()
    ACTIVITY_EVENTS.forEach((evt) => window.addEventListener(evt, handleActivity, { passive: true }))

    return () => {
      if (timeoutRef.current) clearTimeout(timeoutRef.current)
      ACTIVITY_EVENTS.forEach((evt) => window.removeEventListener(evt, handleActivity))
    }
  }, [enabled, timeoutMinutes, touchThrottleMs])
}
