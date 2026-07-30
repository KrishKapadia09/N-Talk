import { useEffect } from 'react'

/**
 * Traps Tab/Shift+Tab focus inside a container while `active` is true, and
 * restores focus to whatever was focused before on deactivation.
 *
 * Needed for the mobile sidebar drawer: it renders as a fixed overlay on
 * top of the chat, but nothing stopped Tab from walking focus straight
 * through it into the chat area behind — a sighted keyboard user or
 * screen-reader user could tab "into" content that's visually hidden
 * under the drawer, with no way to tell where focus went.
 *
 * Usage:
 *   const sidebarRef = useRef(null)
 *   useFocusTrap(sidebarRef, isSidebarOpen && isMobileViewport)
 */
export function useFocusTrap(containerRef, active) {
  useEffect(() => {
    if (!active) return
    const container = containerRef.current
    if (!container) return

    const previouslyFocused = document.activeElement

    const getFocusable = () =>
      Array.from(
        container.querySelectorAll(
          'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'
        )
      ).filter((el) => el.offsetParent !== null)

    // Move focus into the drawer immediately so a keyboard user isn't
    // left with focus still sitting on the hamburger button behind it.
    const focusable = getFocusable()
    if (focusable.length && !container.contains(document.activeElement)) {
      focusable[0].focus()
    }

    const handleKeyDown = (e) => {
      if (e.key !== 'Tab') return
      const items = getFocusable()
      if (!items.length) return
      const first = items[0]
      const last = items[items.length - 1]

      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault()
        last.focus()
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault()
        first.focus()
      }
    }

    container.addEventListener('keydown', handleKeyDown)
    return () => {
      container.removeEventListener('keydown', handleKeyDown)
      // Give focus back to whatever opened the drawer (the hamburger
      // button), not the browser default of resetting to <body>.
      if (previouslyFocused instanceof HTMLElement) {
        previouslyFocused.focus()
      }
    }
  }, [active, containerRef])
}
