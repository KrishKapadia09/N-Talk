import { useState } from 'react'
import axios from 'axios'
import ChangePasswordModal from './ChangePasswordModal'
import { API_BASE } from '../utils/deployment'

function UserProfile({ user, onLogout }) {
  const [isOpen, setIsOpen] = useState(false)
  const [showPasswordModal, setShowPasswordModal] = useState(false)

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
      <div className="relative inline-block">
        <button
          className="flex items-center gap-2 border-0 bg-transparent cursor-pointer p-1.5 rounded-full transition hover:bg-gray-100"
          onClick={() => setIsOpen(!isOpen)}
          aria-expanded={isOpen}
        >
          <div className="w-8 h-8 rounded-full bg-blue-600 text-white flex justify-center items-center font-bold text-sm shadow-sm">{getInitials(user.name)}</div>
          <div className="hidden sm:flex flex-col text-left">
            <div className="text-xs font-bold text-gray-800">{user.name}</div>
            <div className="text-[10px] text-gray-500 leading-tight capitalize">{user.user_type}</div>
          </div>
          <div className={`chevron ${isOpen ? 'rotate-180' : ''}`}>⋯</div>
        </button>

        {isOpen && (
          <div className="absolute top-[120%] right-0 min-w-[220px] bg-white border border-gray-200 rounded-xl p-2 shadow-lg z-50 animate-[fade-in_200ms_ease]">
            <div className="p-3 border-b border-gray-100 mb-1">
              <div className="text-sm font-bold text-gray-900 truncate">{user.name}</div>
              <div className="text-xs text-gray-500 truncate">{user.email}</div>
            </div>

            <div className="h-px bg-gray-100 my-1"></div>

            <button
              className="flex items-center w-full gap-2 px-3 py-2 text-sm text-gray-700 hover:bg-gray-50 rounded-lg cursor-pointer bg-transparent border-0 font-medium transition"
              onClick={() => {
                setShowPasswordModal(true)
                setIsOpen(false)
              }}
            >
              <span className="text-lg opacity-80">🔐</span>
              <span>Change Password</span>
            </button>

            <div className="h-px bg-gray-100 my-1"></div>

            <button className="flex items-center w-full gap-2 px-3 py-2 text-sm text-red-600 hover:bg-red-50 rounded-lg cursor-pointer bg-transparent border-0 font-medium transition" onClick={handleLogout}>
              <span className="text-lg opacity-80">↪️</span>
              <span>Logout</span>
            </button>
          </div>
        )}
      </div>

      {showPasswordModal && (
        <ChangePasswordModal
          onClose={() => setShowPasswordModal(false)}
          onSuccess={() => {
            setShowPasswordModal(false)
            setIsOpen(false)
          }}
        />
      )}
    </>
  )
}

export default UserProfile

