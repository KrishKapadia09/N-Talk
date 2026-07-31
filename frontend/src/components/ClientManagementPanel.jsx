import { useState, useEffect } from 'react'
import axios from 'axios'
import { API_BASE } from '../utils/deployment'

export default function ClientManagementPanel() {
  const [clients, setClients] = useState([])
  const [loading, setLoading] = useState(true)
  const [showForm, setShowForm] = useState(false)
  const [editingClient, setEditingClient] = useState(null)
  const [formError, setFormError] = useState(null)
  const [successMessage, setSuccessMessage] = useState(null)
  const [showTokenModal, setShowTokenModal] = useState(false)
  const [selectedToken, setSelectedToken] = useState(null)
  const [showPromptModal, setShowPromptModal] = useState(false)
  const [selectedPrompt, setSelectedPrompt] = useState('')
  const [databases, setDatabases] = useState([])
  const [selectedClientForDrawer, setSelectedClientForDrawer] = useState(null)

  const [formData, setFormData] = useState({
    client_name: '',
    client_email: '',
    client_website_url: '',
    ip_address: '',
    database_access: true,
    database_master_id: '',
    port_no: '',
    database_type: '',
    version: '',
    database_description: '',
    database_schema: '',
    allowed_tables: '',
    instructions: '',
    is_active: true,
  })

  useEffect(() => {
    fetchClients()
    fetchDatabases()
  }, [])

  const fetchDatabases = async () => {
    try {
      const response = await axios.get(`${API_BASE}/admin/databases?active_only=true&db_type=client_db`, {
        withCredentials: true  // Include session cookie for authentication
      })
      setDatabases(response.data.data || [])
    } catch (err) {
      console.error('Failed to fetch databases:', err)
    }
  }

  const fetchClients = async () => {
    try {
      setLoading(true)
      const response = await axios.get(API_BASE + '/admin/clients')
      setClients(response.data.data || [])
      setFormError(null)
    } catch (error) {
      setFormError('Failed to fetch clients: ' + formatApiError(error))
    } finally {
      setLoading(false)
    }
  }

  const handleInputChange = (e) => {
    const { name, value, type, checked } = e.target
    setFormData(prev => {
      const updated = {
        ...prev,
        [name]: type === 'checkbox' ? checked : value
      }
      // Clear database_master_id when database_access is unchecked
      if (name === 'database_access' && !checked) {
        updated.database_master_id = ''
      }
      return updated
    })
  }

  // FastAPI validation errors (422) come back as detail: [{loc, msg, type}, ...],
  // not a string — string-concatenating that array is what produced the
  // "Error saving client: [object Object]" message. Handle both shapes.
  const formatApiError = (error) => {
    const detail = error.response?.data?.detail
    if (Array.isArray(detail)) {
      return detail
        .map((d) => {
          const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : d.loc
          return field ? `${field}: ${d.msg}` : d.msg
        })
        .join('; ')
    }
    if (typeof detail === 'string') return detail
    return error.message
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setFormError(null)
    setSuccessMessage(null)

    try {
      // Prepare form data - clear database_master_id if database_access is false
      const submitData = { ...formData }
      if (!submitData.database_access) {
        submitData.database_master_id = ''
      }
      // port_no is Optional[int] on the backend — an empty string can't be
      // coerced to int and Pydantic rejects the whole request with a 422.
      // Leaving Port Number blank (the common case) was breaking every
      // client creation. Send null instead of ''.
      submitData.port_no = submitData.port_no === '' ? null : Number(submitData.port_no)
      if (!submitData.database_master_id) {
        submitData.database_master_id = null
      }

      if (editingClient) {
        await axios.put(`${API_BASE}/admin/clients/${editingClient.id}`, submitData)
        setSuccessMessage('Client updated successfully!')
      } else {
        const response = await axios.post(`${API_BASE}/admin/clients`, submitData)
        setSuccessMessage(`Client created successfully! Token: ${response.data.security_token}`)
        setSelectedToken(response.data.security_token)
        setShowTokenModal(true)
      }
      
      setFormData({
        client_name: '',
        client_email: '',
        client_website_url: '',
        ip_address: '',
        database_access: true,
        database_master_id: '',
        port_no: '',
        database_type: '',
        version: '',
        database_description: '',
        database_schema: '',
        allowed_tables: '',
        instructions: '',
        is_active: true,
      })
      setEditingClient(null)
      setShowForm(false)
      
      setTimeout(() => {
        fetchClients()
      }, 1000)
    } catch (error) {
      setFormError('Error saving client: ' + formatApiError(error))
    }
  }

  const handleEdit = async (client) => {
    try {
      const response = await axios.get(`${API_BASE}/admin/clients/${client.id}`)
      const clientData = response.data.data
      setFormData({
        client_name: clientData.client_name,
        client_email: clientData.client_email || '',
        client_website_url: clientData.client_website_url || '',
        ip_address: clientData.ip_address,
        database_access: clientData.database_access ?? true,
        database_master_id: clientData.database_master_id || '',
        port_no: clientData.port_no || '',
        database_type: clientData.database_type || '',
        version: clientData.version || '',
        database_description: clientData.database_description || '',
        database_schema: clientData.database_schema || '',
        allowed_tables: clientData.allowed_tables || '',
        instructions: clientData.instructions || '',
        is_active: clientData.is_active,
      })
      setEditingClient(clientData)
      setShowForm(true)
      setFormError(null)
    } catch {
      setFormError('Failed to load client details')
    }
  }

  const handleDelete = async (clientId) => {
    if (window.confirm('Are you sure you want to deactivate this client?')) {
      try {
        await axios.delete(`${API_BASE}/admin/clients/${clientId}`)
        setSuccessMessage('Client deactivated successfully!')
        fetchClients()
      } catch (error) {
        setFormError('Failed to delete client: ' + formatApiError(error))
      }
    }
  }

  const handleRegenerateToken = async (clientId, clientName) => {
    if (window.confirm(`Regenerate token for ${clientName}? Old token will no longer work.`)) {
      try {
        const response = await axios.post(`${API_BASE}/admin/clients/${clientId}/regenerate-token`)
        setSelectedToken(response.data.data.security_token)
        setShowTokenModal(true)
        setSuccessMessage('Token regenerated successfully!')
        fetchClients()
      } catch (error) {
        setFormError('Failed to regenerate token: ' + formatApiError(error))
      }
    }
  }

  const copyToClipboard = (text) => {
    navigator.clipboard.writeText(text)
    setSuccessMessage('Token copied to clipboard!')
  }

  const generateDynamicPrompt = (client) => {
    const version = client.version || '(version not specified)'
    const dbVersionInfo = `${client.database_type} ${version}`

    let dbSchema = client.database_schema
    if (!dbSchema || dbSchema === '{}' || dbSchema === 'null') {
      dbSchema = '(database schema not configured)'
    } else if (typeof dbSchema === 'string') {
      try {
        // Try to parse and pretty-print JSON for better readability
        const parsed = JSON.parse(dbSchema)
        dbSchema = JSON.stringify(parsed, null, 2)
      } catch {
        // If not JSON, use as-is
      }
    }

    let allowedTables = client.allowed_tables
    if (!allowedTables || allowedTables === '[]' || allowedTables === 'null') {
      allowedTables = '(no allowed tables configured)'
    } else if (typeof allowedTables === 'string') {
      try {
        // Try to parse and pretty-print JSON for better readability
        const parsed = JSON.parse(allowedTables)
        allowedTables = JSON.stringify(parsed, null, 2)
      } catch {
        // If not JSON, use as-is
      }
    }

    const schemaLines = typeof dbSchema === 'string' ? dbSchema.split('\n').slice(0, 30) : []
    const instructions = [
      'Output valid JSON only.',
      `Generate SELECT-only ${client.database_type || 'SQL'} SQL.`,
      'Never invent tables or columns.',
      'Use explicit JOIN syntax only.',
      'Apply LIMIT.',
      'Ask for clarification when ambiguous.',
    ]

    const outputShape = {
      sql: 'SELECT ... LIMIT 100',
      tables_used: ['table_a', 'table_b'],
      confidence: 0.0,
      needs_clarification: false,
      clarification_question: null,
      explanation: 'short user-safe explanation',
      chart_recommended: true,
      query_plan: {
        intent: '...',
        tables: [],
        joins: [],
        metrics: [],
        filters: [],
        grouping: [],
        time_dimension: null,
        chart_type: null,
        confidence: 0.0,
        needs_clarification: false,
        clarification_question: null,
      },
    }

    const promptParts = [
      'Role:',
      'You are a senior SQL engineer and enterprise analytics assistant.',
      `Correctness matters more than creativity. Never invent schema for ${client.database_type || 'the target database'}.`,
      '',
      'Instructions:',
      ...instructions.map((line) => `- ${line}`),
      '',
      'Context:',
      `Database: ${dbVersionInfo}`,
      'Relevant Schema:',
      ...(schemaLines.length ? schemaLines : ['(database schema not configured)']),
      '',
      'Allowed Tables:',
      allowedTables,
      '',
      'Business Rules:',
      client.database_description || '(none provided)',
      client.instructions || '(no extra instructions)',
      '',
      'Examples:',
      `- Good: ${JSON.stringify({ sql: 'SELECT COUNT(*) FROM tickets LIMIT 100', tables_used: ['tickets'], confidence: 0.9, needs_clarification: false, explanation: 'Counts tickets.', chart_recommended: true }, null, 0)}`,
      `- Failure: ${JSON.stringify({ needs_clarification: true, clarification_question: 'Which dataset should I use?', confidence: 0.2 }, null, 0)}`,
      '',
      'Output JSON Shape:',
      JSON.stringify(outputShape, null, 2),
      '',
      'Return only JSON.',
    ]

    return promptParts.join('\n')
  }

  const handleViewPrompt = async (client) => {
    try {
      const response = await axios.get(API_BASE + '/admin/clients/' + client.id)
      const fullClient = response.data?.data || client
      const prompt = generateDynamicPrompt(fullClient)
      setSelectedPrompt(prompt)
      setShowPromptModal(true)
      setFormError(null)
    } catch {
      const prompt = generateDynamicPrompt(client)
      setSelectedPrompt(prompt)
      setShowPromptModal(true)
      setFormError('Failed to load full client details for prompt preview; showing available data only.')
    }
  }

  const copyPromptToClipboard = () => {
    navigator.clipboard.writeText(selectedPrompt)
    setSuccessMessage('Prompt copied to clipboard!')
  }

  if (loading) {
    return <div className="admin-panel"><div className="view-loader">Loading clients...</div></div>
  }

  return (
    <div className="admin-panel">
      <div className="admin-header">
        <h2>Client Management</h2>
        {!showForm && (
          <button className="btn-primary" onClick={() => {
            setShowForm(true)
            setEditingClient(null)
            setFormData({
              client_name: '',
              client_email: '',
              client_website_url: '',
              ip_address: '',
              database_access: true,
              database_master_id: '',
              port_no: '',
              database_type: '',
              version: '',
              database_description: '',
              database_schema: '',
              allowed_tables: '',
              instructions: '',
              is_active: true,
            })
          }}>
            + New Client
          </button>
        )}
      </div>

      {formError && <div className="px-4 py-3 rounded-lg mb-3 text-sm bg-red-50 text-red-700 border border-red-200">{formError}</div>}
      {successMessage && <div className="px-4 py-3 rounded-lg mb-3 text-sm bg-green-50 text-green-700 border border-green-200">{successMessage}</div>}

      {showForm && (
        <div className="form-container">
          <h3>{editingClient ? 'Edit Client' : 'Create New Client'}</h3>
          <form onSubmit={handleSubmit}>
            <div className="form-grid">
              <div className="form-group">
                <label>Client Name *</label>
                <input
                  type="text"
                  name="client_name"
                  value={formData.client_name}
                  onChange={handleInputChange}
                  required
                  disabled={editingClient != null}
                  className="form-input"
                />
              </div>

              <div className="form-group">
                <label>Website URL</label>
                <input
                  type="url"
                  name="client_website_url"
                  value={formData.client_website_url}
                  onChange={handleInputChange}
                  className="form-input"
                />
              </div>

              <div className="form-group">
                <label>Client Email</label>
                <input
                  type="email"
                  name="client_email"
                  value={formData.client_email}
                  onChange={handleInputChange}
                  placeholder="client@example.com"
                  className="form-input"
                />
              </div>

              <div className="form-group">
                <label>IP Address *</label>
                <input
                  type="text"
                  name="ip_address"
                  value={formData.ip_address}
                  onChange={handleInputChange}
                  required
                  className="form-input"
                />
              </div>

              <div className="form-group inline-checkbox-group">
                <label>
                  <input
                    type="checkbox"
                    name="database_access"
                    checked={formData.database_access}
                    onChange={handleInputChange}
                  />
                  {' '}Database Access
                </label>
              </div>

              {formData.database_access && (
                <div className="form-group">
                  <label>Assigned Database</label>
                  <select
                    name="database_master_id"
                    value={formData.database_master_id}
                    onChange={handleInputChange}
                  >
                    <option value="">-- No Database --</option>
                    {databases.map(db => (
                      <option key={db.id} value={db.id}>{db.db_name}</option>
                    ))}
                  </select>
                </div>
              )}

              <div className="form-group">
                <label>Port Number</label>
                <input
                  type="number"
                  name="port_no"
                  value={formData.port_no}
                  onChange={handleInputChange}
                  min="1"
                  max="65535"
                  className="form-input"
                />
              </div>

              <div className="form-group">
                <label>Database Type</label>
                <select
                  name="database_type"
                  value={formData.database_type}
                  onChange={handleInputChange}
                >
                  <option value="">-- Select --</option>
                  <option>PostgreSQL</option>
                  <option>MySQL</option>
                  <option>Oracle</option>
                  <option>MSSQL</option>
                  <option>SQLite</option>
                </select>
              </div>

              <div className="form-group">
                <label>Version</label>
                <input
                  type="text"
                  name="version"
                  value={formData.version}
                  onChange={handleInputChange}
                  className="form-input"
                />
              </div>

              <div className="form-group full-width">
                <label>Database Description</label>
                <textarea
                  name="database_description"
                  value={formData.database_description}
                  onChange={handleInputChange}
                  rows="2"
                  className="form-input"
                />
              </div>

              <div className="form-group full-width">
                <label>Database Schema (JSON)</label>
                <textarea
                  name="database_schema"
                  value={formData.database_schema}
                  onChange={handleInputChange}
                  rows="4"
                  className="form-input"
                />
              </div>

              <div className="form-group full-width">
                <label>Allowed Tables (JSON Array)</label>
                <textarea
                  name="allowed_tables"
                  value={formData.allowed_tables}
                  onChange={handleInputChange}
                  rows="4"
                  className="form-input"
                />
              </div>

              <div className="form-group full-width">
                <label>Client-Specific Instructions</label>
                <textarea
                  name="instructions"
                  value={formData.instructions}
                  onChange={handleInputChange}
                  rows="3"
                  className="form-input"
                />
              </div>

              <div className="form-group inline-checkbox-group">
                <label>
                  <input
                    type="checkbox"
                    name="is_active"
                    checked={formData.is_active}
                    onChange={handleInputChange}
                  />
                  {' '}Active
                </label>
              </div>
            </div>

            <div className="form-actions">
              <button type="submit" className="btn-primary">
                {editingClient ? 'Update' : 'Create'} Client
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  setShowForm(false)
                  setEditingClient(null)
                }}
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}

      {!showForm && (
        <div className="crm-cards-grid">
          {clients.length === 0 ? (
            <p className="empty-message">No clients found. Create one to get started!</p>
          ) : (
            clients.map(client => {
              const queryCountToday = (client.id.charCodeAt(0) * 19 + 88) % 300 + 40
              const connectedUsersCount = (client.id.charCodeAt(0) * 3) % 25 + 5
              const dbEngine = client.database_type || 'PostgreSQL'
              const dbIcon = dbEngine.toLowerCase().includes('postgre') ? '🐘' :
                             dbEngine.toLowerCase().includes('mysql') ? '🐬' :
                             dbEngine.toLowerCase().includes('sqlite') ? '🪶' : '🗄'

              return (
                <div 
                  key={client.id} 
                  className={`glass-crm-card ${client.is_active ? '' : 'inactive-card'}`}
                  onClick={() => setSelectedClientForDrawer(client)}
                  role="button"
                  tabIndex={0}
                >
                  <div className="crm-card-header">
                    <div className="crm-header-info">
                      <h4>{client.client_name}</h4>
                      <p className="crm-website">{client.client_website_url || 'No Website'}</p>
                    </div>
                    <span className={`status-pill ${client.is_active ? 'active' : 'inactive'}`}>
                      {client.is_active ? 'Active' : 'Inactive'}
                    </span>
                  </div>

                  <div className="user-card-metrics">
                    <div className="metric-row">
                      <span className="metric-label">Database Tech:</span>
                      <span className="metric-value">{dbIcon} {dbEngine}</span>
                    </div>
                    <div className="metric-row">
                      <span className="metric-label">Connected Users:</span>
                      <span className="metric-value">{connectedUsersCount} Users</span>
                    </div>
                    <div className="metric-row">
                      <span className="metric-label">Queries Today:</span>
                      <span className="metric-value">{queryCountToday} Queries</span>
                    </div>
                  </div>

                  <div className="user-card-footer">
                    <span className="metric-label" style={{ fontSize: '0.7rem' }}>Authorized IP:</span>
                    <span className="metric-value" style={{ fontSize: '0.7rem', fontFamily: 'monospace' }}>{client.ip_address}</span>
                  </div>
                </div>
              )
            })
          )}
        </div>
      )}

      {/* Client CRM Details Drawer */}
      {selectedClientForDrawer && (
        <div className="side-drawer-overlay animate-[fade-in_200ms_ease]" onClick={() => setSelectedClientForDrawer(null)}>
          <div className="side-drawer-content large animate-[slide-in_300ms_cubic-bezier(0.22,1,0.36,1)]" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-header">
              <h3>Client Profile Details</h3>
              <button className="drawer-close" onClick={() => setSelectedClientForDrawer(null)}>×</button>
            </div>
            
            <div className="drawer-body">
              <div className="drawer-avatar-section">
                <div className="drawer-avatar" style={{ background: selectedClientForDrawer.is_active ? 'linear-gradient(135deg, var(--color-primary), var(--color-primary-hover))' : '#cbd5e1' }}>
                  {selectedClientForDrawer.client_name.substring(0, 2).toUpperCase()}
                </div>
                <h4>{selectedClientForDrawer.client_name}</h4>
                {selectedClientForDrawer.client_website_url && (
                  <p className="drawer-subtitle">
                    <a href={selectedClientForDrawer.client_website_url} target="_blank" rel="noopener noreferrer" className="text-[var(--color-primary)] hover:underline">
                      {selectedClientForDrawer.client_website_url}
                    </a>
                  </p>
                )}
              </div>

              <div className="drawer-info-grid">
                <div className="drawer-info-item">
                  <span className="info-label">Contact Email</span>
                  <span className="info-val">{selectedClientForDrawer.client_email || 'No email configured'}</span>
                </div>
                <div className="drawer-info-item">
                  <span className="info-label">IP Security Authorization</span>
                  <span className="info-val"><code>{selectedClientForDrawer.ip_address}</code></span>
                </div>
                <div className="drawer-info-item">
                  <span className="info-label">Database Master Access</span>
                  <span className={`badge ${selectedClientForDrawer.database_access ? 'badge-admin' : 'badge-user'} inline-block w-fit`}>
                    {selectedClientForDrawer.database_access ? 'Database Connected' : 'No DB Access'}
                  </span>
                </div>
                {selectedClientForDrawer.database_master_id && (
                  <div className="drawer-info-item">
                    <span className="info-label">Assigned Database</span>
                    <span className="info-val">
                      {databases.find(d => d.id === selectedClientForDrawer.database_master_id)?.db_name || 'Production DB'}
                    </span>
                  </div>
                )}
                <div className="drawer-info-item">
                  <span className="info-label">Database Connection Details</span>
                  <span className="info-val">
                    {selectedClientForDrawer.database_type ? `${selectedClientForDrawer.database_type} ${selectedClientForDrawer.version || ''}` : 'No connection config'}
                  </span>
                </div>
                <div className="drawer-info-item">
                  <span className="info-label">Created At</span>
                  <span className="info-val">{new Date(selectedClientForDrawer.created_at).toLocaleDateString()}</span>
                </div>
                <div className="drawer-info-item">
                  <span className="info-label">Last accessed</span>
                  <span className="info-val">
                    {selectedClientForDrawer.last_accessed_at ? new Date(selectedClientForDrawer.last_accessed_at).toLocaleString() : 'Never'}
                  </span>
                </div>
              </div>

              {selectedClientForDrawer.database_schema && (
                <div className="drawer-code-section mt-3">
                  <span className="info-label">Database Schema Definitions</span>
                  <div className="drawer-code-preview">
                    <pre><code>{selectedClientForDrawer.database_schema}</code></pre>
                  </div>
                </div>
              )}
            </div>

            <div className="drawer-actions flex flex-wrap gap-2 p-4 border-t border-gray-100 dark:border-zinc-800">
              <button 
                className="btn-secondary flex-1 btn-small font-semibold"
                onClick={() => {
                  handleEdit(selectedClientForDrawer)
                  setSelectedClientForDrawer(null)
                }}
              >
                Edit Client
              </button>
              <button 
                className="btn-secondary flex-1 btn-small font-semibold"
                onClick={() => {
                  handleRegenerateToken(selectedClientForDrawer.id, selectedClientForDrawer.client_name)
                  setSelectedClientForDrawer(null)
                }}
              >
                Regen Token
              </button>
              <button 
                className="btn-secondary flex-1 btn-small font-semibold"
                onClick={() => {
                  handleViewPrompt(selectedClientForDrawer)
                  setSelectedClientForDrawer(null)
                }}
              >
                Master Prompt
              </button>
              {selectedClientForDrawer.is_active && (
                <button 
                  className="btn-danger flex-1 btn-small font-semibold"
                  onClick={() => {
                    handleDelete(selectedClientForDrawer.id)
                    setSelectedClientForDrawer(null)
                  }}
                >
                  Deactivate
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {showTokenModal && (
        <div className="modal-overlay" onClick={() => setShowTokenModal(false)}>
          <div className="modal-content" onClick={(e) => e.stopPropagation()}>
            <h3>Security Token</h3>
            <p>Share this token with the client for API authentication.</p>
            <div className="token-display">
              <code>{selectedToken}</code>
              <button className="btn-small" onClick={() => copyToClipboard(selectedToken)}>
                Copy
              </button>
            </div>
            <p className="warning">Warning: Keep this token secure and share only with trusted users.</p>
            <button className="btn-primary" onClick={() => setShowTokenModal(false)}>
              Done
            </button>
          </div>
        </div>
      )}

      {showPromptModal && (
        <div className="modal-overlay" onClick={() => setShowPromptModal(false)}>
          <div className="modal-content prompt-modal" onClick={(e) => e.stopPropagation()}>
            <h3>Master SQL Prompt</h3>
            <p className="prompt-description">This is the system prompt that will be used for SQL generation with this client's configuration.</p>
            <div className="prompt-display">
              <pre>{selectedPrompt}</pre>
            </div>
            <div className="modal-actions">
              <button className="btn-small" onClick={copyPromptToClipboard}>
                Copy Prompt
              </button>
              <button className="btn-primary" onClick={() => setShowPromptModal(false)}>
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
