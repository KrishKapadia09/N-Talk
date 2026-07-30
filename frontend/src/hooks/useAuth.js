import { useEffect, useState, useCallback } from 'react'
import axios from 'axios'
import { API_BASE } from '../utils/deployment'

/**
 * Owns authentication + workspace-stats state that used to live directly
 * inline in App.jsx. Behavior is unchanged from the original inline code —
 * this is a pure extraction, not a rewrite of the auth logic itself.
 *
 * Usage in App.jsx:
 *   const { user, setUser, authLoading, workspaceStats, fetchWorkspaceStats } = useAuth()
 */
export function useAuth() {
  const [user, setUser] = useState(null)
  const [authLoading, setAuthLoading] = useState(true)
  const [workspaceStats, setWorkspaceStats] = useState({
    sessions: 0,
    documents: 0,
    databases: 0,
    queries: 0,
  })

  const fetchWorkspaceStats = useCallback(async () => {
    try {
      const response = await axios.get(`${API_BASE}/auth/workspace-stats`)
      if (response.data.success) {
        setWorkspaceStats({
          sessions: response.data.sessions,
          documents: response.data.documents,
          databases: response.data.databases,
          queries: response.data.queries,
        })
      }
    } catch (err) {
      console.error('Failed to fetch workspace stats:', err)
    }
  }, [])

  // Check authentication on app load
  useEffect(() => {
    const checkAuth = async () => {
      try {
        const response = await axios.get(`${API_BASE}/auth/me`)
        if (response.data.success && response.data.user) {
          setUser(response.data.user)
        }
      } catch {
        setUser(null)
      } finally {
        setAuthLoading(false)
      }
    }
    checkAuth()
  }, [])

  return {
    user,
    setUser,
    authLoading,
    workspaceStats,
    fetchWorkspaceStats,
  }
}
