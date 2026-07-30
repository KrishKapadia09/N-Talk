import { useState } from 'react'
import {
  Settings2, Palette, Bot, Shield, Bell, FileText, Database, Download, SlidersHorizontal
} from 'lucide-react'
import Card from './ui/Card'
import './SettingsPage.css'

const SECTIONS = [
  { id: 'general', label: 'General', icon: Settings2 },
  { id: 'appearance', label: 'Appearance', icon: Palette },
  { id: 'ai', label: 'AI', icon: Bot },
  { id: 'security', label: 'Security', icon: Shield },
  { id: 'notifications', label: 'Notifications', icon: Bell },
  { id: 'documents', label: 'Documents', icon: FileText },
  { id: 'sql', label: 'SQL', icon: Database },
  { id: 'export', label: 'Export', icon: Download },
  { id: 'advanced', label: 'Advanced', icon: SlidersHorizontal },
]

export default function SettingsPage({ children, activeSection, onSectionChange }) {
  const [internalActive, setInternalActive] = useState('general')
  const active = activeSection ?? internalActive
  const setActive = onSectionChange ?? setInternalActive

  return (
    <div className="settings-page">
      <nav className="settings-nav">
        <h2 className="settings-nav-title">Settings</h2>
        {SECTIONS.map(s => {
          const Icon = s.icon
          return (
            <button
              key={s.id}
              className={`settings-nav-item ${active === s.id ? 'active' : ''}`}
              onClick={() => setActive(s.id)}
            >
              <Icon size={16} />
              {s.label}
            </button>
          )
        })}
      </nav>

      <div className="settings-content">
        <Card padding="lg">
          {children ?? (
            <div className="settings-placeholder">
              {SECTIONS.find(s => s.id === active)?.label} settings go here.
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
