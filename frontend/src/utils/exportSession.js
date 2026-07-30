import axios from 'axios'
import { API_BASE } from './deployment'

/**
 * Downloads a session export from the backend.
 * Usage: exportSession(sessionId, 'markdown')
 */
export async function exportSession(sessionId, format = 'json') {
  const response = await axios.get(
    `${API_BASE}/chat/sessions/${sessionId}/export`,
    { params: { format }, withCredentials: true, responseType: 'blob' }
  )

  const disposition = response.headers['content-disposition'] || ''
  const match = disposition.match(/filename="(.+)"/)
  const filename = match?.[1] || `session.${format === 'markdown' ? 'md' : format}`

  const url = URL.createObjectURL(response.data)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}
