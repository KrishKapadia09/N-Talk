import { useState } from 'react'
import axios from 'axios'
import ChangePasswordModal from './ChangePasswordModal'
import { API_BASE } from '../utils/deployment'
import { useFocusTrap } from '../utils/a11y'

function SidebarUserProfile({ user, onLogout }) {
  const [isOpen, setIsOpen] = useState(false)
  const [showPasswordModal, setShowPasswordModal] = useState(false)
  const modalTrapRef = useFocusTrap(showPasswordModal)

  const getInitials = (name) => {
    if (!name) return 'U'
    return name
      .split(' ')
      .map((word) => word[0])
      .join('')
      .toUpperCase()
      .substring(0, 2)
  }

  const handleLogout = async () => {
    try {
      await axios.post(`${API_BASE}/auth/logout`)
    } catch {
      // Ignore errors
    }
    onLogout()
  }

  if (!user) return null

  return (
    <>
      <div className="sidebar-user-profile">
        <button
          className="profile-button"
          onClick={() => setIsOpen(!isOpen)}
          aria-expanded={isOpen}
          title={user.name}
        >
          <div className="profile-avatar">{getInitials(user.name)}</div>
          <div className="profile-content">
            <div className="profile-name">{user.name}</div>
            <div className="profile-type">{user.user_type}</div>
          </div>
          <div className={`profile-chevron ${isOpen ? 'open' : ''}`}>⋯</div>
        </button>

        {isOpen && (
          <div className="profile-menu">
            <div className="profile-menu-header">
              <div className="menu-user-avatar">{getInitials(user.name)}</div>
              <div className="menu-user-info">
                <div className="menu-user-name">{user.name}</div>
                <div className="menu-user-email">{user.email}</div>
              </div>
            </div>

            <div className="profile-menu-divider"></div>

            <button
              className="profile-menu-item"
              onClick={() => {
                setShowPasswordModal(true)
                setIsOpen(false)
              }}
            >
              <span className="menu-icon">🔐</span>
              <span>Change Password</span>
            </button>

            <div className="profile-menu-divider"></div>

            <button className="profile-menu-item logout-item" onClick={handleLogout}>
              <span className="menu-icon">↪️</span>
              <span>Logout</span>
            </button>
          </div>
        )}
      </div>

      {showPasswordModal && (
        <div ref={modalTrapRef}>
          <ChangePasswordModal
            onClose={() => setShowPasswordModal(false)}
            onSuccess={() => {
              setShowPasswordModal(false)
              setIsOpen(false)
            }}
          />
        </div>
      )}
    </>
  )
}

export default SidebarUserProfile
