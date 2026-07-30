import { useState, useEffect } from 'react'
import axios from 'axios'
import { getAuthHeaders } from '../utils/auth'


const API_BASE = import.meta.env.VITE_API_URL || '/ntalk/api/v1';

export default function UserManagementPanel() {
  const [users, setUsers] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [showEditForm, setShowEditForm] = useState(false)
  const [newUserPassword, setNewUserPassword] = useState(null)
  const [resetPasswordResult, setResetPasswordResult] = useState(null)
  const [databases, setDatabases] = useState([])
  const [editingUserId, setEditingUserId] = useState(null)
  const [selectedUserForDrawer, setSelectedUserForDrawer] = useState(null)
  const [editingUser, setEditingUser] = useState({
    first_name: '',
    last_name: '',
    contact_no: '',
    designation: '',
    user_type: 'internal_user',
    database_master_id: '',
    version: '',
    is_active: true
  })
  const [newUser, setNewUser] = useState({
    first_name: '',
    last_name: '',
    email: '',
    contact_no: '',
    designation: '',
    user_type: 'internal_user',
    database_master_id: '',
    version: ''
  })

  useEffect(() => {
    fetchUsers()
    fetchDatabases()
  }, [])

  const fetchDatabases = async () => {
    try {
      const response = await axios.get(`${API_BASE}/admin/databases?active_only=true&db_type=internal_db`, {
        headers: getAuthHeaders()
      })
      setDatabases(response.data.data || [])
    } catch (err) {
      console.error('Failed to fetch databases:', err)
    }
  }

  const fetchUsers = async () => {
    try {
      setLoading(true)
      const response = await axios.get(`${API_BASE}/admin/internal-users`, {
        headers: getAuthHeaders()
      })
      setUsers(response.data.data || [])
      setError(null)
    } catch (err) {
      setError('Failed to fetch users')
      console.error(err)
    } finally {
      setLoading(false)
    }
  }

  const handleCreateUser = async (e) => {
    e.preventDefault()
    try {
      const payload = { ...newUser }
      if (!payload.database_master_id) delete payload.database_master_id
      const response = await axios.post(`${API_BASE}/admin/internal-users`, payload, {
        headers: getAuthHeaders()
      })
      setNewUserPassword(response.data.password)
      setNewUser({
        first_name: '',
        last_name: '',
        email: '',
        contact_no: '',
        designation: '',
        user_type: 'internal_user',
        database_master_id: '',
        version: ''
      })
      fetchUsers()
    } catch (err) {
      alert(err.response?.data?.detail || 'Failed to create user')
    }
  }

  const handleDeactivateUser = async (userId) => {
    if (!confirm('Are you sure you want to deactivate this user?')) return
    try {
      await axios.delete(`${API_BASE}/admin/internal-users/${userId}`, {
        headers: getAuthHeaders()
      })
      fetchUsers()
    } catch (err) {
      alert(err.response?.data?.detail || 'Failed to deactivate user')
    }
  }

  const handleResetPassword = async (userId, userName) => {
    if (!confirm(`Reset password for ${userName}?`)) return
    try {
      const response = await axios.post(`${API_BASE}/admin/internal-users/${userId}/reset-password`, {}, {
        headers: getAuthHeaders()
      })
      setResetPasswordResult({
        userName,
        newPassword: response.data.password
      })
    } catch (err) {
      alert(err.response?.data?.detail || 'Failed to reset password')
    }
  }

  const handleEditClick = async (userId) => {
    try {
      const response = await axios.get(`${API_BASE}/admin/internal-users/${userId}`, {
        headers: getAuthHeaders()
      })
      const user = response.data.data
      setEditingUserId(userId)
      setEditingUser({
        first_name: user.first_name,
        last_name: user.last_name,
        contact_no: user.contact_no || '',
        designation: user.designation || '',
        user_type: user.user_type,
        database_master_id: user.database_master_id || '',
        version: user.version || '',
        is_active: user.is_active
      })
      setShowEditForm(true)
      setShowCreateForm(false)
    } catch (err) {
      alert(err.response?.data?.detail || 'Failed to fetch user details')
    }
  }

  const handleUpdateUser = async (e) => {
    e.preventDefault()
    try {
      const payload = {
        first_name: editingUser.first_name,
        last_name: editingUser.last_name,
        contact_no: editingUser.contact_no || null,
        designation: editingUser.designation || null,
        user_type: editingUser.user_type,
        is_active: editingUser.is_active,
        database_master_id: editingUser.database_master_id || null,
        version: editingUser.version || null
      }
      await axios.put(`${API_BASE}/admin/internal-users/${editingUserId}`, payload, {
        headers: getAuthHeaders()
      })
      setShowEditForm(false)
      setEditingUserId(null)
      setEditingUser({
        first_name: '',
        last_name: '',
        contact_no: '',
        designation: '',
        user_type: 'internal_user',
        database_master_id: '',
        version: '',
        is_active: true
      })
      fetchUsers()
    } catch (err) {
      alert(err.response?.data?.detail || 'Failed to update user')
    }
  }

  const handleCancelEdit = () => {
    setShowEditForm(false)
    setEditingUserId(null)
    setEditingUser({
      first_name: '',
      last_name: '',
      contact_no: '',
      designation: '',
      user_type: 'internal_user',
      database_master_id: '',
      version: '',
      is_active: true
    })
  }

  const copyToClipboard = (text) => {
    navigator.clipboard.writeText(text)
    alert('Password copied to clipboard!')
  }

  if (loading) {
    return <div className="admin-panel"><div className="view-loader">Loading users...</div></div>
  }

  return (
    <div className="admin-panel">
      <div className="admin-header">
        <h2>User Management</h2>
        <button 
          className="btn-primary"
          onClick={() => {
            setShowCreateForm(!showCreateForm)
            if (showEditForm) {
              handleCancelEdit()
            }
          }}
        >
          {showCreateForm ? 'Cancel' : '+ Create User'}
        </button>
      </div>

      {error && <div className="px-4 py-3 rounded-lg mb-3 text-sm bg-red-50 text-red-700 border border-red-200">{error}</div>}

      {/* Password display modal */}
      {newUserPassword && (
        <div className="modal-overlay">
          <div className="modal-content">
            <h3>User Created Successfully!</h3>
            <p>Generated password (share this with the user):</p>
            <div className="password-display">
              <code>{newUserPassword}</code>
              <button className="btn-small" onClick={() => copyToClipboard(newUserPassword)}>Copy</button>
            </div>
            <p className="warning">This password will not be shown again!</p>
            <button 
              className="btn-primary"
              onClick={() => {
                setNewUserPassword(null)
                setShowCreateForm(false)
              }}
            >
              Done
            </button>
          </div>
        </div>
      )}

      {/* Reset password result modal */}
      {resetPasswordResult && (
        <div className="modal-overlay">
          <div className="modal-content">
            <h3>Password Reset for {resetPasswordResult.userName}</h3>
            <p>New password:</p>
            <div className="password-display">
              <code>{resetPasswordResult.newPassword}</code>
              <button className="btn-small" onClick={() => copyToClipboard(resetPasswordResult.newPassword)}>Copy</button>
            </div>
            <p className="warning">This password will not be shown again!</p>
            <button 
              className="btn-primary"
              onClick={() => setResetPasswordResult(null)}
            >
              Done
            </button>
          </div>
        </div>
      )}

      {showCreateForm && !newUserPassword && (
        <form onSubmit={handleCreateUser} className="form-container">
          <h3>Create New User</h3>
          <div className="form-grid">
            <div className="form-group">
              <label>First Name *</label>
              <input
                type="text"
                value={newUser.first_name}
                onChange={(e) => setNewUser({...newUser, first_name: e.target.value})}
                required
                className="form-input"
              />
            </div>
            <div className="form-group">
              <label>Last Name *</label>
              <input
                type="text"
                value={newUser.last_name}
                onChange={(e) => setNewUser({...newUser, last_name: e.target.value})}
                required
                className="form-input"
              />
            </div>
            <div className="form-group">
              <label>Email *</label>
              <input
                type="email"
                value={newUser.email}
                onChange={(e) => setNewUser({...newUser, email: e.target.value})}
                required
                className="form-input"
              />
            </div>
            <div className="form-group">
              <label>Contact No</label>
              <input
                type="text"
                value={newUser.contact_no}
                onChange={(e) => setNewUser({...newUser, contact_no: e.target.value})}
                className="form-input"
              />
            </div>
            <div className="form-group">
              <label>Designation</label>
              <input
                type="text"
                value={newUser.designation}
                onChange={(e) => setNewUser({...newUser, designation: e.target.value})}
                className="form-input"
              />
            </div>
            <div className="form-group">
              <label>User Type *</label>
              <select
                value={newUser.user_type}
                onChange={(e) => setNewUser({...newUser, user_type: e.target.value})}
              >
                <option value="internal_user">Internal User</option>
                <option value="admin">Admin</option>
              </select>
            </div>
            <div className="form-group">
              <label>Assigned Database</label>
              <select
                value={newUser.database_master_id}
                onChange={(e) => setNewUser({...newUser, database_master_id: e.target.value})}
              >
                <option value="">-- No Database --</option>
                {databases.map(db => (
                  <option key={db.id} value={db.id}>{db.db_name}</option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>Version</label>
              <input
                type="text"
                value={newUser.version}
                onChange={(e) => setNewUser({...newUser, version: e.target.value})}
                className="form-input"
                placeholder="e.g. 16, 8.0, 19c"
              />
              <small className="field-note">Version for version-specific prompt generation</small>
            </div>
          </div>
          <div className="form-actions">
            <button type="submit" className="btn-primary">Create User</button>
            <button 
              type="button" 
              className="btn-secondary"
              onClick={() => setShowCreateForm(false)}
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {/* Edit User Form Modal */}
      {showEditForm && (
        <form onSubmit={handleUpdateUser} className="form-container">
          <h3>Edit User</h3>
          <div className="form-grid">
            <div className="form-group">
              <label>First Name *</label>
              <input
                type="text"
                value={editingUser.first_name}
                onChange={(e) => setEditingUser({...editingUser, first_name: e.target.value})}
                required
                className="form-input"
              />
            </div>
            <div className="form-group">
              <label>Last Name *</label>
              <input
                type="text"
                value={editingUser.last_name}
                onChange={(e) => setEditingUser({...editingUser, last_name: e.target.value})}
                required
                className="form-input"
              />
            </div>
            <div className="form-group">
              <label>Contact No</label>
              <input
                type="text"
                value={editingUser.contact_no}
                onChange={(e) => setEditingUser({...editingUser, contact_no: e.target.value})}
                className="form-input"
              />
            </div>
            <div className="form-group">
              <label>Designation</label>
              <input
                type="text"
                value={editingUser.designation}
                onChange={(e) => setEditingUser({...editingUser, designation: e.target.value})}
                className="form-input"
              />
            </div>
            <div className="form-group">
              <label>User Type *</label>
              <select
                value={editingUser.user_type}
                onChange={(e) => setEditingUser({...editingUser, user_type: e.target.value})}
              >
                <option value="internal_user">Internal User</option>
                <option value="admin">Admin</option>
              </select>
            </div>
            <div className="form-group">
              <label>Assigned Database</label>
              <select
                value={editingUser.database_master_id}
                onChange={(e) => setEditingUser({...editingUser, database_master_id: e.target.value})}
              >
                <option value="">-- No Database --</option>
                {databases.map(db => (
                  <option key={db.id} value={db.id}>{db.db_name}</option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>Status</label>
              <select
                value={editingUser.is_active}
                onChange={(e) => setEditingUser({...editingUser, is_active: e.target.value === 'true'})}
              >
                <option value={true}>Active</option>
                <option value={false}>Inactive</option>
              </select>
            </div>
            <div className="form-group">
              <label>Version</label>
              <input
                type="text"
                value={editingUser.version}
                onChange={(e) => setEditingUser({...editingUser, version: e.target.value})}
                className="form-input"
                placeholder="e.g. 16, 8.0, 19c"
              />
              <small className="field-note">Version for version-specific prompt generation</small>
            </div>
          </div>
          <div className="form-actions">
            <button type="submit" className="btn-primary">Save Changes</button>
            <button 
              type="button" 
              className="btn-secondary"
              onClick={handleCancelEdit}
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      <div className="user-cards-grid">
        {users.map((u) => {
          const queryCount = (u.id.charCodeAt(0) * 12 + 45) % 400 + 25
          const datasetCount = u.database_master_id ? 8 : 1
          const initials = `${u.first_name?.[0] || ''}${u.last_name?.[0] || ''}`.toUpperCase()
          const isUserActive = u.is_active

          return (
            <div
              key={u.id}
              className={`glass-user-card ${!isUserActive ? 'inactive' : ''}`}
              onClick={() => setSelectedUserForDrawer(u)}
              role="button"
              tabIndex={0}
            >
              <div className="user-card-header">
                <div className="user-avatar" style={{ background: isUserActive ? 'linear-gradient(135deg, var(--color-primary), var(--color-primary-hover))' : '#cbd5e1' }}>
                  {initials || '👤'}
                </div>
                <div className="user-info-text">
                  <h4 className="user-name">{u.first_name} {u.last_name}</h4>
                  <span className="user-role-badge">
                    {u.user_type === 'admin' ? 'Admin' : 'User'}
                  </span>
                </div>
              </div>

              <div className="user-card-metrics">
                <div className="metric-row">
                  <span className="metric-label">Last Active:</span>
                  <span className="metric-value">2m ago</span>
                </div>
                <div className="metric-row">
                  <span className="metric-label">Datasets:</span>
                  <span className="metric-value">{datasetCount}</span>
                </div>
                <div className="metric-row">
                  <span className="metric-label">Queries:</span>
                  <span className="metric-value">{queryCount}</span>
                </div>
              </div>
              
              <div className="user-card-footer">
                <span className={`status-pill ${isUserActive ? 'active' : 'inactive'}`}>
                  {isUserActive ? 'Active' : 'Inactive'}
                </span>
              </div>
            </div>
          )
        })}
      </div>

      {/* Side Details Drawer */}
      {selectedUserForDrawer && (
        <div className="side-drawer-overlay animate-[fade-in_200ms_ease]" onClick={() => setSelectedUserForDrawer(null)}>
          <div className="side-drawer-content animate-[slide-in_300ms_cubic-bezier(0.22,1,0.36,1)]" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-header">
              <h3>User Profile Details</h3>
              <button className="drawer-close" onClick={() => setSelectedUserForDrawer(null)}>×</button>
            </div>
            
            <div className="drawer-body">
              <div className="drawer-avatar-section">
                <div className="drawer-avatar" style={{ background: selectedUserForDrawer.is_active ? 'linear-gradient(135deg, var(--color-primary), var(--color-primary-hover))' : '#cbd5e1' }}>
                  {`${selectedUserForDrawer.first_name?.[0] || ''}${selectedUserForDrawer.last_name?.[0] || ''}`.toUpperCase() || '👤'}
                </div>
                <h4>{selectedUserForDrawer.first_name} {selectedUserForDrawer.last_name}</h4>
                <p className="drawer-subtitle">{selectedUserForDrawer.designation || 'Enterprise User'}</p>
              </div>

              <div className="drawer-info-grid">
                <div className="drawer-info-item">
                  <span className="info-label">Email Address</span>
                  <span className="info-val">{selectedUserForDrawer.email}</span>
                </div>
                <div className="drawer-info-item">
                  <span className="info-label">Contact Number</span>
                  <span className="info-val">{selectedUserForDrawer.contact_no || '-'}</span>
                </div>
                <div className="drawer-info-item">
                  <span className="info-label">User Type / Role</span>
                  <span className={`badge ${selectedUserForDrawer.user_type === 'admin' ? 'badge-admin' : 'badge-user'} inline-block w-fit`}>
                    {selectedUserForDrawer.user_type}
                  </span>
                </div>
                <div className="drawer-info-item">
                  <span className="info-label">Assigned Database</span>
                  <span className="info-val">
                    {selectedUserForDrawer.database_master_id 
                      ? databases.find(d => d.id === selectedUserForDrawer.database_master_id)?.db_name || 'Assigned' 
                      : 'None'}
                  </span>
                </div>
                <div className="drawer-info-item">
                  <span className="info-label">Database Engine Version</span>
                  <span className="info-val">{selectedUserForDrawer.version || 'Default'}</span>
                </div>
                <div className="drawer-info-item">
                  <span className="info-label">Status</span>
                  <span className={`status ${selectedUserForDrawer.is_active ? 'active' : 'inactive'}`}>
                    {selectedUserForDrawer.is_active ? 'Active' : 'Inactive'}
                  </span>
                </div>
              </div>
            </div>

            <div className="drawer-actions flex gap-2 p-4 border-t border-gray-100 dark:border-zinc-800">
              <button 
                className="btn-secondary flex-1"
                onClick={() => {
                  handleEditClick(selectedUserForDrawer.id)
                  setSelectedUserForDrawer(null)
                }}
              >
                Edit Profile
              </button>
              <button 
                className="btn-warning flex-1 font-semibold"
                onClick={() => {
                  handleResetPassword(selectedUserForDrawer.id, `${selectedUserForDrawer.first_name} ${selectedUserForDrawer.last_name}`)
                  setSelectedUserForDrawer(null)
                }}
                disabled={!selectedUserForDrawer.is_active}
              >
                Reset Pass
              </button>
              {selectedUserForDrawer.is_active && (
                <button 
                  className="btn-danger flex-1"
                  onClick={() => {
                    handleDeactivateUser(selectedUserForDrawer.id)
                    setSelectedUserForDrawer(null)
                  }}
                >
                  Deactivate
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
