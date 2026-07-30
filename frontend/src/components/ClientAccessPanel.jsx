import { useEffect, useMemo, useState } from 'react'
import axios from 'axios'

const API_BASE = import.meta.env.VITE_API_URL || '/ntalk/api/v1'

export default function ClientAccessPanel() {
  const [clients, setClients] = useState([])
  const [loading, setLoading] = useState(true)
  const [status, setStatus] = useState('')

  const deploymentBaseUrl = useMemo(() => window.location.origin, [])
  // Was hardcoded to `${origin}/Ai-Chatbot/api/v1` — a stale path that never
  // matched the app's actual route (`/ntalk/api/v1`, same as API_BASE used
  // for every real request above). Derive it from API_BASE instead, so it's
  // always right and picks up VITE_API_URL overrides automatically.
  const apiBaseUrl = useMemo(
    () => (/^https?:\/\//i.test(API_BASE) ? API_BASE : `${window.location.origin}${API_BASE}`),
    []
  )

  useEffect(() => {
    const load = async () => {
      try {
        const response = await axios.get(`${API_BASE}/admin/clients`)
        setClients(response.data.data || [])
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [])

  const copyText = async (text, label) => {
    await navigator.clipboard.writeText(text)
    setStatus(`${label} copied to clipboard`)
    setTimeout(() => setStatus(''), 2500)
  }

  if (loading) {
    return <div className="admin-panel"><div className="view-loader">Loading access keys...</div></div>
  }

  return (
    <div className="admin-panel">
      <div className="admin-header">
        <h2>API Access</h2>
      </div>

      {status && <div className="px-4 py-3 rounded-lg mb-3 text-sm bg-green-50 text-green-700 border border-green-200">{status}</div>}

      <div className="form-container mb-4">
        <h3>Project Deployment URL</h3>
        <p className="mb-3 text-sm text-gray-600">Use these values in client integrations and deployment notes.</p>
        <div className="token-display mb-3">
          <code>{deploymentBaseUrl}</code>
          <button className="btn-small" onClick={() => copyText(deploymentBaseUrl, 'Deployment base URL')}>
            Copy
          </button>
        </div>
        <div className="token-display">
          <code>{apiBaseUrl}</code>
          <button className="btn-small" onClick={() => copyText(apiBaseUrl, 'API base URL')}>
            Copy
          </button>
        </div>
      </div>

      <div className="clients-grid">
        {clients.length === 0 ? (
          <p className="empty-message">No clients available.</p>
        ) : (
          clients.map((client) => (
            <div key={client.id} className={`client-card ${client.is_active ? '' : 'inactive-card'}`}>
              <div className="client-header">
                <h4>{client.client_name}</h4>
                <span className={`status ${client.is_active ? 'active' : 'inactive'}`}>
                  {client.is_active ? 'Active' : 'Inactive'}
                </span>
              </div>

              <div className="client-details">
                {client.client_email && <p><strong>Email:</strong> {client.client_email}</p>}
                <p><strong>API Key:</strong> {client.security_token || 'Use the client token from the Clients page'}</p>
              </div>

              <div className="client-actions">
                <button className="btn-small" onClick={() => copyText(client.security_token, `${client.client_name} API key`)}>
                  Copy API Key
                </button>
                <button className="btn-small" onClick={() => copyText(apiBaseUrl, 'API base URL')}>
                  Copy API Base URL
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}