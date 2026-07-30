import { useEffect, useRef } from 'react'
import './a11y.css'

/**
 * Trap keyboard focus inside a modal/dialog while open.
 * Usage: const trapRef = useFocusTrap(isOpen); <div ref={trapRef}>...</div>
 */
export function useFocusTrap(active) {
  const ref = useRef(null)

  useEffect(() => {
    if (!active || !ref.current) return
    const container = ref.current
    const focusables = container.querySelectorAll(
      'a[href], button:not([disabled]), textarea, input, select, [tabindex]:not([tabindex="-1"])'
    )
    const first = focusables[0]
    const last = focusables[focusables.length - 1]
    first?.focus()

    const handleTab = (e) => {
      if (e.key !== 'Tab') return
      if (focusables.length === 0) return
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault()
        last.focus()
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault()
        first.focus()
      }
    }

    container.addEventListener('keydown', handleTab)
    return () => container.removeEventListener('keydown', handleTab)
  }, [active])

  return ref
}

/** Visually hidden but screen-reader accessible text */
export function VisuallyHidden({ children }) {
  return <span className="sr-only">{children}</span>
}

/** Skip-to-content link — first focusable element in the app */
export function SkipLink({ targetId = 'main-content' }) {
  return (
    <a href={`#${targetId}`} className="skip-link">
      Skip to main content
    </a>
  )
}

/** Announces dynamic content changes to screen readers (e.g. "3 new messages") */
export function LiveRegion({ message, politeness = 'polite' }) {
  return (
    <div aria-live={politeness} aria-atomic="true" className="sr-only">
      {message}
    </div>
  )
}
