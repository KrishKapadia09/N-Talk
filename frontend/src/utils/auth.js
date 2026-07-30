/**
 * Authentication utilities for session-based cookie authentication
 */
import { API_BASE } from './deployment'

// Storage keys
const USER_KEY = 'auth_user'

/**
 * Save user data to localStorage
 */
export function saveUser(user) {
  localStorage.setItem(USER_KEY, JSON.stringify(user))
}

/**
 * Get user data from localStorage
 */
export function getUser() {
  const user = localStorage.getItem(USER_KEY)
  return user ? JSON.parse(user) : null
}

/**
 * Clear all authentication data
 */
export function clearAuth() {
  localStorage.removeItem(USER_KEY)
}

/**
 * Check if user is authenticated
 */
export function isAuthenticated() {
  return !!getUser()
}

/**
 * Check if user is admin
 */
export function isAdmin() {
  const user = getUser()
  return user && user.user_type === 'admin'
}

/**
 * Get headers for API requests (content-type only since credentials are sent via httpOnly cookies)
 */
export function getAuthHeaders() {
  return {
    'Content-Type': 'application/json'
  }
}

/**
 * Login user with email and password
 */
export async function login(email, password) {
  const response = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    credentials: 'include',
    body: JSON.stringify({ email, password })
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Login failed')
  }

  const data = await response.json()

  if (data.success) {
    saveUser(data.user)
    return data.user
  }

  throw new Error(data.error || 'Login failed')
}

/**
 * Logout user
 */
export async function logout() {
  try {
    await fetch(`${API_BASE}/auth/logout`, {
      method: 'POST',
      headers: getAuthHeaders(),
      credentials: 'include'
    })
  } catch (error) {
    console.error('Logout error:', error)
  } finally {
    clearAuth()
  }
}

/**
 * Change user password
 */
export async function changePassword(oldPassword, newPassword) {
  const response = await fetch(`${API_BASE}/auth/change-password`, {
    method: 'POST',
    headers: getAuthHeaders(),
    credentials: 'include',
    body: JSON.stringify({
      old_password: oldPassword,
      new_password: newPassword
    })
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'Failed to change password')
  }

  const data = await response.json()
  return data
}

/**
 * Verify authentication with backend
 */
export async function verifyAuth() {
  try {
    const response = await fetch(`${API_BASE}/auth/me`, {
      headers: getAuthHeaders(),
      credentials: 'include'
    })

    if (response.ok) {
      const data = await response.json()
      if (data.success && data.user) {
        saveUser(data.user)
        return data.user
      }
    }
    clearAuth()
    return null
  } catch (error) {
    console.error('Auth verification failed:', error)
    clearAuth()
    return null
  }
}


