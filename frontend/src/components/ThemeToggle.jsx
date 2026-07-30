import React, { useState } from 'react'
import { useTheme, THEME_CONFIG } from '../context/ThemeContext'


export default function ThemeToggle() {
  const { themeMode, themePalette, toggleThemeMode, setTheme, availablePalettes } = useTheme()
  const [isOpen, setIsOpen] = useState(false)

  return (
    <div className="theme-toggle-container">
      <button 
        className="theme-toggle-btn"
        onClick={() => setIsOpen(!isOpen)}
        title="Click to see more theme options"
        aria-label={`Theme options, currently ${themeMode} mode`}
        aria-haspopup="true"
        aria-expanded={isOpen}
      >
        {themeMode === 'light' ? (
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <circle cx="12" cy="12" r="5" />
            <line x1="12" y1="1" x2="12" y2="3" />
            <line x1="12" y1="21" x2="12" y2="23" />
            <line x1="4.22" y1="4.22" x2="5.64" y2="5.64" />
            <line x1="18.36" y1="18.36" x2="19.78" y2="19.78" />
            <line x1="1" y1="12" x2="3" y2="12" />
            <line x1="21" y1="12" x2="23" y2="12" />
            <line x1="4.22" y1="19.78" x2="5.64" y2="18.36" />
            <line x1="18.36" y1="5.64" x2="19.78" y2="4.22" />
          </svg>
        ) : (
          <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
            <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
          </svg>
        )}
        <span className="mode-label">{themeMode === 'light' ? 'Light' : 'Dark'}</span>
      </button>

      <div className={`theme-dropdown ${isOpen ? 'open' : ''}`} role="menu" aria-label="Theme settings">
        <div className="theme-section">
          <h4 className="section-title">Mode</h4>
          <div className="mode-toggle" role="group" aria-label="Light or dark mode">
            <button
              className={`mode-btn ${themeMode === 'light' ? 'active' : ''}`}
              onClick={() => {
                if (themeMode === 'dark') {
                  toggleThemeMode()
                }
                setIsOpen(false)
              }}
              aria-pressed={themeMode === 'light'}
            >
              Light
            </button>
            <button
              className={`mode-btn ${themeMode === 'dark' ? 'active' : ''}`}
              onClick={() => {
                if (themeMode === 'light') {
                  toggleThemeMode()
                }
                setIsOpen(false)
              }}
              aria-pressed={themeMode === 'dark'}
            >
              Dark
            </button>
          </div>
        </div>

        <div className="theme-section">
          <h4 className="section-title">Color</h4>
          <div className="color-grid" role="group" aria-label="Color palette">
            {availablePalettes.map((palette) => (
              <button
                key={palette}
                className={`color-option ${themePalette === palette ? 'active' : ''}`}
                onClick={() => {
                  setTheme(palette)
                  setIsOpen(false)
                }}
                title={THEME_CONFIG[palette].name}
                aria-label={`${THEME_CONFIG[palette].name} palette`}
                aria-pressed={themePalette === palette}
              >
                <div className="color-preview" aria-hidden="true">
                  <div
                    className="color-dot primary"
                    style={{
                      backgroundColor: THEME_CONFIG[palette][themeMode].primary,
                    }}
                  />
                  <div
                    className="color-dot secondary"
                    style={{
                      backgroundColor: THEME_CONFIG[palette][themeMode].secondary,
                    }}
                  />
                </div>
                <span className="color-name">{THEME_CONFIG[palette].name}</span>
              </button>
            ))}
          </div>
        </div>

        <div className="theme-preview">
          <div className="preview-chip">
            {themePalette} × {themeMode}
          </div>
        </div>
      </div>
    </div>
  )
}
