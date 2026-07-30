import { useState, useEffect } from 'react'
import axios from 'axios'
import { API_BASE } from '../utils/deployment'

const SYSTEM_PROMPT_TYPES = ['CHAT', 'DOCUMENT_QA', 'CHART_CONFIG']

const SYSTEM_PROMPT_TYPE_LABELS = {
  CHAT: 'Chat Mode',
  DOCUMENT_QA: 'Document Q&A',
  CHART_CONFIG: 'Chart Config',
}

const defaultDBForm = {
  database_type: '',
  prompt_name: '',
  prompt_template: '',
  is_active: true,
}

const defaultSystemForm = {
  prompt_type: 'CHAT',
  prompt_name: '',
  prompt_template: '',
  is_active: true,
}

export default function PromptManagementPanel() {
  const [activeTab, setActiveTab] = useState('db')  // 'db' | 'system'

  // ── DB Prompts state ────────────────────────────────────────────────
  const [dbPrompts, setDbPrompts] = useState([])
  const [dbLoading, setDbLoading] = useState(true)
  const [dbShowForm, setDbShowForm] = useState(false)
  const [dbEditingId, setDbEditingId] = useState(null)
  const [dbForm, setDbForm] = useState(defaultDBForm)

  // ── System Prompts state ────────────────────────────────────────────
  const [sysPrompts, setSysPrompts] = useState([])
  const [sysLoading, setSysLoading] = useState(true)
  const [sysShowForm, setSysShowForm] = useState(false)
  const [sysEditingId, setSysEditingId] = useState(null)
  const [sysForm, setSysForm] = useState(defaultSystemForm)

  // ── Shared state ────────────────────────────────────────────────────
  const [error, setError] = useState(null)
  const [success, setSuccess] = useState(null)
  const [deleteConfirmId, setDeleteConfirmId] = useState(null)

  // ── Initial fetch ────────────────────────────────────────────────────
  useEffect(() => {
    fetchDBPrompts()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  useEffect(() => {
    fetchSystemPrompts()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const showMsg = (msg, isError = false) => {
    if (isError) setError(msg)
    else setSuccess(msg)
    setTimeout(() => { setError(null); setSuccess(null) }, 4000)
  }

  // ═══════════════════════════ DB PROMPTS ════════════════════════════

  const fetchDBPrompts = async () => {
    setDbLoading(true)
    try {
      const res = await axios.get(`${API_BASE}/admin/db-prompts`)
      setDbPrompts(res.data.data || [])
    } catch (e) {
      showMsg('Failed to load DB prompts: ' + (e.response?.data?.detail || e.message), true)
    } finally {
      setDbLoading(false)
    }
  }

  const handleDBEdit = async (prompt) => {
    setDbEditingId(prompt.id)
    setDbForm({
      database_type: prompt.database_type,
      prompt_name: prompt.prompt_name,
      prompt_template: prompt.prompt_template,
      is_active: prompt.is_active,
    })
    setDbShowForm(true)
  }

  const handleDBSubmit = async (e) => {
    e.preventDefault()
    setError(null)
    try {
      if (dbEditingId) {
        await axios.put(`${API_BASE}/admin/db-prompts/${dbEditingId}`, dbForm)
        showMsg('DB prompt updated successfully.')
      } else {
        await axios.post(`${API_BASE}/admin/db-prompts`, dbForm)
        showMsg('DB prompt created successfully.')
      }
      setDbShowForm(false)
      setDbEditingId(null)
      setDbForm(defaultDBForm)
      fetchDBPrompts()
    } catch (e) {
      showMsg((e.response?.data?.detail || e.message), true)
    }
  }

  const handleDBDelete = async (id) => {
    try {
      await axios.delete(`${API_BASE}/admin/db-prompts/${id}`)
      showMsg('DB prompt deleted.')
      setDeleteConfirmId(null)
      fetchDBPrompts()
    } catch (e) {
      showMsg('Delete failed: ' + (e.response?.data?.detail || e.message), true)
    }
  }

  // ══════════════════════════ SYSTEM PROMPTS ═════════════════════════

  const fetchSystemPrompts = async () => {
    setSysLoading(true)
    try {
      const res = await axios.get(`${API_BASE}/admin/system-prompts`)
      setSysPrompts(res.data.data || [])
    } catch (e) {
      showMsg('Failed to load system prompts: ' + (e.response?.data?.detail || e.message), true)
    } finally {
      setSysLoading(false)
    }
  }

  const handleSysEdit = (prompt) => {
    setSysEditingId(prompt.id)
    setSysForm({
      prompt_type: prompt.prompt_type,
      prompt_name: prompt.prompt_name,
      prompt_template: prompt.prompt_template,
      is_active: prompt.is_active,
    })
    setSysShowForm(true)
  }

  const handleSysSubmit = async (e) => {
    e.preventDefault()
    setError(null)
    try {
      if (sysEditingId) {
        await axios.put(`${API_BASE}/admin/system-prompts/${sysEditingId}`, sysForm)
        showMsg('System prompt updated successfully.')
      } else {
        await axios.post(`${API_BASE}/admin/system-prompts`, sysForm)
        showMsg('System prompt created successfully.')
      }
      setSysShowForm(false)
      setSysEditingId(null)
      setSysForm(defaultSystemForm)
      fetchSystemPrompts()
    } catch (e) {
      showMsg((e.response?.data?.detail || e.message), true)
    }
  }

  const handleSysDelete = async (id) => {
    try {
      await axios.delete(`${API_BASE}/admin/system-prompts/${id}`)
      showMsg('System prompt deleted.')
      setDeleteConfirmId(null)
      fetchSystemPrompts()
    } catch (e) {
      showMsg('Delete failed: ' + (e.response?.data?.detail || e.message), true)
    }
  }

  const copyPlaceholder = (text) => {
    navigator.clipboard.writeText(text)
    showMsg(`Copied ${text} to clipboard!`)
  }

  const renderPromptCard = (prompt, mode) => {
    const isDeleteConfirm = deleteConfirmId === prompt.id
    const typeLabel = mode === 'db'
      ? prompt.database_type
      : (SYSTEM_PROMPT_TYPE_LABELS[prompt.prompt_type] || prompt.prompt_type)

    const subtitle = prompt.prompt_name
    const versionMock = `v${(prompt.id.charCodeAt(0) % 5) + 8}`
    const updatedRelative = '2 days ago'

    return (
      <div key={prompt.id} className="developer-prompt-card">
        <div className="prompt-card-top">
          <div className="prompt-meta-left">
            <span className="prompt-tech-badge">{typeLabel}</span>
            <span className="prompt-version-badge">{versionMock}</span>
            <span className={`status-pill ${prompt.is_active ? 'active' : 'inactive'}`}>
              {prompt.is_active ? 'Active' : 'Inactive'}
            </span>
          </div>
          <span className="prompt-time">{updatedRelative}</span>
        </div>
        
        <div className="prompt-card-middle">
          <h4>{subtitle}</h4>
          <p className="prompt-preview-line">{prompt.prompt_template.substring(0, 80)}...</p>
        </div>

        <div className="prompt-card-bottom flex justify-between gap-2 mt-2">
          <button
            className="btn-secondary btn-small flex-1 font-semibold"
            onClick={() => {
              if (mode === 'db') {
                handleDBEdit(prompt)
              } else {
                handleSysEdit(prompt)
              }
            }}
          >
            Open in Editor
          </button>
          
          {isDeleteConfirm ? (
            <div className="flex gap-1">
              <button
                className="btn-danger btn-small"
                onClick={() => {
                  if (mode === 'db') {
                    handleDBDelete(prompt.id)
                  } else {
                    handleSysDelete(prompt.id)
                  }
                }}
              >
                Confirm
              </button>
              <button className="btn-secondary btn-small" onClick={() => setDeleteConfirmId(null)}>Cancel</button>
            </div>
          ) : (
            <button className="btn-danger btn-small px-3 text-xs" onClick={() => setDeleteConfirmId(prompt.id)}>Delete</button>
          )}
        </div>
      </div>
    )
  }

  // ═══════════════════════════════ RENDER ════════════════════════════

  const activePlaceholders = activeTab === 'db' 
    ? ['{database_type}', '{version}', '{database_name}', '{database_schema}', '{allowed_tables}', '{database_description}', '{instructions}', '{query}']
    : sysForm.prompt_type === 'CHART_CONFIG'
      ? ['{{user_query}}', '{{columns}}', '{{json_data}}']
      : sysForm.prompt_type === 'DOCUMENT_QA'
        ? ['{{question}}', '{{context}}']
        : ['{query}', '{user_email}', '{user_name}']

  return (
    <div className="admin-panel">
      <div className="admin-header">
        <h2>Prompt Management</h2>
        <div className="controls flex items-center gap-3">
          <div className="prompt-tabs">
            {[
              { key: 'db', label: 'DB Prompts' },
              { key: 'system', label: 'System Prompts' },
            ].map(tab => (
              <button
                key={tab.key}
                onClick={() => { setActiveTab(tab.key); setDbShowForm(false); setSysShowForm(false) }}
                className={`prompt-tab-btn ${activeTab === tab.key ? 'active' : ''}`}
              >
                {tab.label}
              </button>
            ))}
          </div>
          {activeTab === 'db' && !dbShowForm && (
            <button
              className="btn-primary"
              onClick={() => { setDbShowForm(true); setDbEditingId(null); setDbForm(defaultDBForm) }}
            >
              + New DB Prompt
            </button>
          )}
          {activeTab === 'system' && !sysShowForm && (
            <button
              className="btn-primary"
              onClick={() => { setSysShowForm(true); setSysEditingId(null); setSysForm(defaultSystemForm) }}
            >
              + New System Prompt
            </button>
          )}
        </div>
      </div>

      {error && <div className="px-4 py-3 rounded-lg mb-3 text-sm bg-red-50 text-red-700 border border-red-200">{error}</div>}
      {success && <div className="px-4 py-3 rounded-lg mb-3 text-sm bg-green-50 text-green-700 border border-green-200">{success}</div>}

      {/* ──────────────── DB PROMPTS TAB ──────────────── */}
      {activeTab === 'db' && (
        <div>
          {!dbShowForm && (
            <div className="text-gray-500 text-sm mb-4">
              <strong>Database-Type SQL Prompts</strong>
              <div>Override prompt parameters for PostgreSQL, MySQL, and other database targets.</div>
            </div>
          )}

          {/* DB Prompt Monaco Editor Form */}
          {dbShowForm && (
            <div className="monaco-editor-workspace mb-4">
              <div className="editor-window-header flex justify-between items-center px-4 py-2 text-xs">
                <div className="flex items-center gap-4">
                  <div className="window-controls flex gap-1.5">
                    <span className="dot dot-red w-3 h-3 rounded-full bg-red-500 opacity-80"></span>
                    <span className="dot dot-yellow w-3 h-3 rounded-full bg-yellow-500 opacity-80"></span>
                    <span className="dot dot-green w-3 h-3 rounded-full bg-green-500 opacity-80"></span>
                  </div>
                  <div className="editor-file-tab">
                    {dbEditingId ? 'edit_db_prompt.sql' : 'new_db_prompt.sql'} — v12
                  </div>
                </div>
                <div>SQL Engine Compiler</div>
              </div>
              
              <form onSubmit={handleDBSubmit}>
                <div className="editor-main-container flex flex-col md:flex-row">
                  
                  {/* Monaco Sidebar placeholders */}
                  <div className="editor-sidebar p-4 md:w-64 flex flex-shrink-0 flex-col gap-4">
                    <div>
                      <h5 className="text-xs font-bold uppercase tracking-wider text-zinc-500 mb-2">Editor Settings</h5>
                      <div className="flex flex-col gap-3">
                        <div className="flex flex-col gap-1">
                          <label className="text-[10px] text-zinc-400 font-bold uppercase">DB Type *</label>
                          <input
                            className="bg-zinc-900 border border-zinc-800 rounded px-2 py-1 text-xs text-zinc-100 focus:outline-none focus:border-[var(--color-primary)]"
                            value={dbForm.database_type}
                            onChange={e => setDbForm(f => ({ ...f, database_type: e.target.value }))}
                            placeholder="e.g. PostgreSQL, MySQL"
                            required
                            disabled={!!dbEditingId}
                          />
                        </div>
                        <div className="flex flex-col gap-1">
                          <label className="text-[10px] text-zinc-400 font-bold uppercase">Prompt Name *</label>
                          <input
                            className="bg-zinc-900 border border-zinc-800 rounded px-2 py-1 text-xs text-zinc-100 focus:outline-none focus:border-[var(--color-primary)]"
                            value={dbForm.prompt_name}
                            onChange={e => setDbForm(f => ({ ...f, prompt_name: e.target.value }))}
                            placeholder="e.g. Postgres Generator"
                            required
                          />
                        </div>
                        <div className="flex items-center gap-2 mt-1">
                          <input
                            type="checkbox"
                            id="db-active-check"
                            className="accent-[var(--color-primary)]"
                            checked={dbForm.is_active}
                            onChange={e => setDbForm(f => ({ ...f, is_active: e.target.checked }))}
                          />
                          <label htmlFor="db-active-check" className="text-xs text-zinc-300">Active</label>
                        </div>
                      </div>
                    </div>

                    <div className="border-t border-zinc-800 pt-3">
                      <h5 className="text-xs font-bold uppercase tracking-wider text-zinc-500 mb-2">Available Variables</h5>
                      <p className="text-[10px] text-zinc-400 mb-2">Click to copy placeholder:</p>
                      <div className="placeholders-list flex flex-wrap gap-1">
                        {activePlaceholders.map(p => (
                          <code key={p} className="placeholder-tag cursor-pointer font-mono text-[10px] bg-zinc-900 border border-zinc-800 rounded px-1.5 py-0.5 text-[var(--color-primary)] hover:border-[var(--color-primary-hover)] hover:text-[var(--color-primary-hover)]" onClick={() => copyPlaceholder(p)}>{p}</code>
                        ))}
                      </div>
                    </div>
                  </div>

                  {/* Monaco Textarea Core */}
                  <div className="editor-code-body flex-1">
                    <div className="editor-line-numbers">
                      {Array.from({ length: Math.max(1, (dbForm.prompt_template || '').split('\n').length) }).map((_, i) => (
                        <span key={i}>{i + 1}</span>
                      ))}
                    </div>
                    <textarea
                      className="monaco-textarea"
                      value={dbForm.prompt_template}
                      onChange={e => setDbForm(f => ({ ...f, prompt_template: e.target.value }))}
                      placeholder="Write SQL prompt template logic here..."
                      rows={Math.max(18, (dbForm.prompt_template || '').split('\n').length)}
                      wrap="off"
                      required
                    />
                  </div>

                </div>

                <div className="editor-window-footer flex justify-between items-center px-4 py-2 text-xs">
                  <div className="text-zinc-500">UTF-8 • SQL Template</div>
                  <div className="form-actions flex gap-2">
                    <button type="submit" className="btn-primary btn-small py-1 font-bold">
                      Save Changes
                    </button>
                    <button
                      type="button"
                      className="btn-secondary btn-small py-1"
                      onClick={() => { setDbShowForm(false); setDbEditingId(null); setDbForm(defaultDBForm) }}
                    >
                      Close Editor
                    </button>
                  </div>
                </div>
              </form>
            </div>
          )}

          {/* DB Prompts List Grid */}
          {!dbShowForm && (
            dbLoading ? (
              <div className="list-loading">Loading DB prompts...</div>
            ) : dbPrompts.length === 0 ? (
              <div className="empty-list-message">
                No DB prompts configured. Create one to override target sql compiler templates.
              </div>
            ) : (
              <div className="developer-prompts-grid">
                {dbPrompts.map((p) => renderPromptCard(p, 'db'))}
              </div>
            )
          )}
        </div>
      )}

      {/* ──────────────── SYSTEM PROMPTS TAB ──────────────── */}
      {activeTab === 'system' && (
        <div>
          {!sysShowForm && (
            <div className="text-gray-500 text-sm mb-4">
              <strong>System Mode Prompts</strong>
              <div>Override chat behavior, Document QA contexts, or Chart Generation criteria.</div>
            </div>
          )}

          {/* System Prompt Monaco Editor Form */}
          {sysShowForm && (
            <div className="monaco-editor-workspace mb-4">
              <div className="editor-window-header flex justify-between items-center px-4 py-2 text-xs">
                <div className="flex items-center gap-4">
                  <div className="window-controls flex gap-1.5">
                    <span className="dot dot-red w-3 h-3 rounded-full bg-red-500 opacity-80"></span>
                    <span className="dot dot-yellow w-3 h-3 rounded-full bg-yellow-500 opacity-80"></span>
                    <span className="dot dot-green w-3 h-3 rounded-full bg-green-500 opacity-80"></span>
                  </div>
                  <div className="editor-file-tab">
                    {sysEditingId ? 'edit_system_prompt.txt' : 'new_system_prompt.txt'} — v8
                  </div>
                </div>
                <div>System Engine Prompt Compiler</div>
              </div>
              
              <form onSubmit={handleSysSubmit}>
                <div className="editor-main-container flex flex-col md:flex-row">
                  
                  {/* Monaco Sidebar placeholders */}
                  <div className="editor-sidebar p-4 md:w-64 flex flex-shrink-0 flex-col gap-4">
                    <div>
                      <h5 className="text-xs font-bold uppercase tracking-wider text-zinc-500 mb-2">Editor Settings</h5>
                      <div className="flex flex-col gap-3">
                        <div className="flex flex-col gap-1">
                          <label className="text-[10px] text-zinc-400 font-bold uppercase">Prompt Type *</label>
                          <select
                            className="bg-zinc-900 border border-zinc-800 rounded px-2 py-1 text-xs text-zinc-100 focus:outline-none focus:border-[var(--color-primary)]"
                            value={sysForm.prompt_type}
                            onChange={e => setSysForm(f => ({ ...f, prompt_type: e.target.value }))}
                            disabled={!!sysEditingId}
                          >
                            {SYSTEM_PROMPT_TYPES.map(t => (
                              <option key={t} value={t}>{SYSTEM_PROMPT_TYPE_LABELS[t]} ({t})</option>
                            ))}
                          </select>
                        </div>
                        <div className="flex flex-col gap-1">
                          <label className="text-[10px] text-zinc-400 font-bold uppercase">Prompt Name *</label>
                          <input
                            className="bg-zinc-900 border border-zinc-800 rounded px-2 py-1 text-xs text-zinc-100 focus:outline-none focus:border-[var(--color-primary)]"
                            value={sysForm.prompt_name}
                            onChange={e => setSysForm(f => ({ ...f, prompt_name: e.target.value }))}
                            placeholder="e.g. Chat Behavior"
                            required
                          />
                        </div>
                        <div className="flex items-center gap-2 mt-1">
                          <input
                            type="checkbox"
                            id="sys-active-check"
                            className="accent-[var(--color-primary)]"
                            checked={sysForm.is_active}
                            onChange={e => setSysForm(f => ({ ...f, is_active: e.target.checked }))}
                          />
                          <label htmlFor="sys-active-check" className="text-xs text-zinc-300">Active</label>
                        </div>
                      </div>
                    </div>

                    <div className="border-t border-zinc-800 pt-3">
                      <h5 className="text-xs font-bold uppercase tracking-wider text-zinc-500 mb-2">Available Variables</h5>
                      <p className="text-[10px] text-zinc-400 mb-2">Click to copy placeholder:</p>
                      <div className="placeholders-list flex flex-wrap gap-1">
                        {activePlaceholders.map(p => (
                          <code key={p} className="placeholder-tag cursor-pointer font-mono text-[10px] bg-zinc-900 border border-zinc-800 rounded px-1.5 py-0.5 text-[var(--color-primary)] hover:border-[var(--color-primary-hover)] hover:text-[var(--color-primary-hover)]" onClick={() => copyPlaceholder(p)}>{p}</code>
                        ))}
                      </div>
                    </div>
                  </div>

                  {/* Monaco Textarea Core */}
                  <div className="editor-code-body flex-1">
                    <div className="editor-line-numbers">
                      {Array.from({ length: Math.max(1, (sysForm.prompt_template || '').split('\n').length) }).map((_, i) => (
                        <span key={i}>{i + 1}</span>
                      ))}
                    </div>
                    <textarea
                      className="monaco-textarea"
                      value={sysForm.prompt_template}
                      onChange={e => setSysForm(f => ({ ...f, prompt_template: e.target.value }))}
                      placeholder="Write system prompt template logic here..."
                      rows={Math.max(18, (sysForm.prompt_template || '').split('\n').length)}
                      wrap="off"
                      required
                    />
                  </div>

                </div>

                <div className="editor-window-footer flex justify-between items-center px-4 py-2 text-xs">
                  <div className="text-zinc-500">UTF-8 • System Prompt</div>
                  <div className="form-actions flex gap-2">
                    <button type="submit" className="btn-primary btn-small py-1 font-bold">
                      Save Changes
                    </button>
                    <button
                      type="button"
                      className="btn-secondary btn-small py-1"
                      onClick={() => { setSysShowForm(false); setSysEditingId(null); setSysForm(defaultSystemForm) }}
                    >
                      Close Editor
                    </button>
                  </div>
                </div>
              </form>
            </div>
          )}

          {/* System Prompts List Grid */}
          {!sysShowForm && (
            sysLoading ? (
              <div className="list-loading">Loading system prompts...</div>
            ) : sysPrompts.length === 0 ? (
              <div className="empty-list-message">
                No system prompts found. Create one to support CHAT or DOCUMENT_QA.
              </div>
            ) : (
              <div className="developer-prompts-grid">
                {sysPrompts.map((p) => renderPromptCard(p, 'system'))}
              </div>
            )
          )}
        </div>
      )}
    </div>
  )
}
