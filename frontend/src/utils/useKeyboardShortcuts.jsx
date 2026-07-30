import { useEffect } from 'react'

/**
 * Wire app-wide keyboard shortcuts.
 *
 * Usage in App.jsx:
 *   useKeyboardShortcuts({
 *     onNewChat: handleNewChat,
 *     onSearchFocus: () => searchInputRef.current?.focus(),
 *     onEscape: () => closeAnyOpenModal(),
 *     onToggleSidebar: () => setIsSidebarOpen(v => !v),
 *   })
 */
export function useKeyboardShortcuts({
  onNewChat,
  onSearchFocus,
  onEscape,
  onToggleSidebar,
} = {}) {
  useEffect(() => {
    const handler = (e) => {
      const isMod = e.metaKey || e.ctrlKey
      const tag = document.activeElement?.tagName
      const inField = tag === 'INPUT' || tag === 'TEXTAREA'

      // Cmd/Ctrl+K -> focus search
      if (isMod && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        onSearchFocus?.()
        return
      }

      // Cmd/Ctrl+N -> new chat (blocked while typing to avoid hijacking real text input)
      if (isMod && e.key.toLowerCase() === 'n' && !inField) {
        e.preventDefault()
        onNewChat?.()
        return
      }

      // Cmd/Ctrl+B -> toggle sidebar
      if (isMod && e.key.toLowerCase() === 'b') {
        e.preventDefault()
        onToggleSidebar?.()
        return
      }

      // Escape -> close modal/menu
      if (e.key === 'Escape') {
        onEscape?.()
      }
    }

    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [onNewChat, onSearchFocus, onEscape, onToggleSidebar])
}

/** Small visual hint component, e.g. inside empty states or tooltips */
export function Kbd({ children }) {
  return <kbd className="kbd">{children}</kbd>
}
