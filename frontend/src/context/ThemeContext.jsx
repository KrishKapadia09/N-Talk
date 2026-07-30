import React, { createContext, useState, useContext, useEffect } from 'react'

const ThemeContext = createContext()

// Theme configurations with light and dark variants
export const THEME_CONFIG = {
  warm: {
    name: 'Warm',
    light: {
      // Was #de7f31 (2.92:1 against white) — --color-primary is used as
      // plain text/icon color across ~40 CSS rules (links, active states,
      // status pills), not just button backgrounds, so it needs real text
      // contrast, not just "looks fine as an accent". Darkened to clear
      // WCAG AA (4.5:1) while keeping the same hue.
      primary: '#b05f1c',
      primaryDark: '#bc641c',
      secondary: '#2b5b57',
      background: '#fffdf9',
      surfaceLight: '#f3f0eb',
      surfaceAlt: '#fdfaf5',
      surfacePanel: '#ffffff',
      border: 'rgba(93, 75, 55, 0.24)',
      text: '#1b1a17',
      textSecondary: '#6f665c',
      chatBubble: '#f0ede7',
      assistantPanel: '#ffffff',
      headerBg: '#f8f3eb',
    },
    dark: {
      primary: '#ff9d55',
      primaryDark: '#de7f31',
      secondary: '#4a9b96',
      background: '#0f0e0c',
      surfaceLight: '#1a1815',
      surfaceAlt: '#252220',
      surfacePanel: '#1a1815',
      border: 'rgba(255, 157, 85, 0.28)',
      text: '#f5f0e8',
      textSecondary: '#c9a572',
      chatBubble: '#2a2520',
      assistantPanel: '#1a1815',
      headerBg: '#151310',
    },
  },
  cool: {
    name: 'Cool',
    light: {
      primary: '#2563eb',
      primaryDark: '#1e40af',
      secondary: '#0891b2',
      background: '#f0f9ff',
      surfaceLight: '#e0f2fe',
      surfaceAlt: '#f8fbfe',
      surfacePanel: '#ffffff',
      border: 'rgba(37, 99, 235, 0.24)',
      text: '#001f3f',
      textSecondary: '#475569',
      chatBubble: '#dbeafe',
      assistantPanel: '#ffffff',
      headerBg: '#f0f9ff',
    },
    dark: {
      primary: '#60a5fa',
      primaryDark: '#3b82f6',
      secondary: '#06b6d4',
      background: '#0c1117',
      surfaceLight: '#1a2332',
      surfaceAlt: '#243447',
      surfacePanel: '#1a2332',
      border: 'rgba(96, 165, 250, 0.28)',
      text: '#e0e7ff',
      textSecondary: '#93c5fd',
      chatBubble: '#1e3a5f',
      assistantPanel: '#1a2332',
      headerBg: '#0f1419',
    },
  },
  emerald: {
    name: 'Emerald',
    light: {
      // Was #10b981 (2.54:1 against white) — see warm/light note above.
      // (#0c855d cleared surfacePanel but fell to 4.43 against the
      // slightly-tinted background token — nudged darker for margin.)
      primary: '#0c805a',
      primaryDark: '#059669',
      secondary: '#2563eb',
      background: '#f0fdf4',
      surfaceLight: '#dcfce7',
      surfaceAlt: '#f8fbfe',
      surfacePanel: '#ffffff',
      border: 'rgba(16, 185, 129, 0.24)',
      text: '#052e16',
      textSecondary: '#4b5563',
      chatBubble: '#d1fae5',
      assistantPanel: '#ffffff',
      headerBg: '#f0fdf4',
    },
    dark: {
      primary: '#34d399',
      primaryDark: '#10b981',
      secondary: '#60a5fa',
      background: '#0a2f1f',
      surfaceLight: '#1a3a2a',
      surfaceAlt: '#2d4d3d',
      surfacePanel: '#1a3a2a',
      border: 'rgba(52, 211, 153, 0.28)',
      text: '#d1fae5',
      textSecondary: '#6ee7b7',
      chatBubble: '#1f4d3b',
      assistantPanel: '#1a3a2a',
      headerBg: '#0a1f15',
    },
  },
  purple: {
    name: 'Purple',
    light: {
      // Was #a855f7 (3.96:1 against white — clears 3:1 for borders/icons
      // but not 4.5:1 for text). See warm/light note above. (#9e42f6
      // cleared surfacePanel but fell to 4.29 against background —
      // nudged darker for margin.)
      primary: '#9938f6',
      primaryDark: '#9333ea',
      secondary: '#d946ef',
      background: '#faf5ff',
      surfaceLight: '#f3e8ff',
      surfaceAlt: '#fefbff',
      surfacePanel: '#ffffff',
      border: 'rgba(168, 85, 247, 0.24)',
      text: '#3d0066',
      textSecondary: '#6b5b7e',
      chatBubble: '#ede9fe',
      assistantPanel: '#ffffff',
      headerBg: '#faf5ff',
    },
    dark: {
      primary: '#d8b4fe',
      primaryDark: '#c084fc',
      secondary: '#f472b6',
      background: '#2d1b4e',
      surfaceLight: '#441d67',
      surfaceAlt: '#5d3a7a',
      surfacePanel: '#441d67',
      border: 'rgba(216, 180, 254, 0.28)',
      text: '#f3e8ff',
      textSecondary: '#e9d5ff',
      chatBubble: '#5d3a7a',
      assistantPanel: '#441d67',
      headerBg: '#1f0f38',
    },
  },
  deepTeal: {
    name: 'Deep Teal',
    light: {
      primary: '#0f6e56',
      primaryDark: '#0b5240',
      secondary: '#2563eb',
      background: '#f0fdfa',
      surfaceLight: '#ccfbf1',
      surfaceAlt: '#f0fdfa',
      surfacePanel: '#ffffff',
      border: 'rgba(15, 110, 86, 0.24)',
      text: '#042f2e',
      textSecondary: '#0f766e',
      chatBubble: '#ccfbf1',
      assistantPanel: '#ffffff',
      headerBg: '#f0fdfa',
    },
    dark: {
      // Was #0f6e56 (2.71:1 against this theme's near-black surface) —
      // same issue as the light-theme fixes above, mirrored: dark-mode
      // primary needs to be LIGHTER, not darker, to clear 4.5:1.
      primary: '#159b79',
      primaryDark: '#0b5240',
      secondary: '#319a81',
      background: '#121414',
      surfaceLight: '#1a1e1e',
      surfaceAlt: '#232a2a',
      surfacePanel: '#1a1e1e',
      border: 'rgba(15, 110, 86, 0.28)',
      text: '#e6f3f0',
      textSecondary: '#8dbcb0',
      chatBubble: '#1d2725',
      assistantPanel: '#1a1e1e',
      headerBg: '#0f1111',
    },
  },
  burntCopper: {
    name: 'Burnt Copper',
    light: {
      primary: '#993c1d',
      primaryDark: '#7d2e14',
      secondary: '#d97706',
      background: '#fffaf8',
      surfaceLight: '#ffedd5',
      surfaceAlt: '#fffaf8',
      surfacePanel: '#ffffff',
      border: 'rgba(153, 60, 29, 0.24)',
      text: '#451a03',
      textSecondary: '#9a3412',
      chatBubble: '#ffedd5',
      assistantPanel: '#ffffff',
      headerBg: '#fffaf8',
    },
    dark: {
      // Was #993c1d (2.56:1). See deepTeal/dark note above.
      primary: '#d95d34',
      primaryDark: '#7d2e14',
      secondary: '#d36d4b',
      background: '#14100e',
      surfaceLight: '#1e1613',
      surfaceAlt: '#2a1e1a',
      surfacePanel: '#1e1613',
      border: 'rgba(153, 60, 29, 0.28)',
      text: '#fbf3f0',
      textSecondary: '#dca18b',
      chatBubble: '#2b1b16',
      assistantPanel: '#1e1613',
      headerBg: '#100d0b',
    },
  },
  warmGold: {
    name: 'Warm Gold',
    light: {
      primary: '#854f0b',
      primaryDark: '#6a3f08',
      secondary: '#b45309',
      background: '#fefcf8',
      surfaceLight: '#fef3c7',
      surfaceAlt: '#fefcf8',
      surfacePanel: '#ffffff',
      border: 'rgba(133, 79, 11, 0.24)',
      text: '#451a03',
      textSecondary: '#78350f',
      chatBubble: '#fef3c7',
      assistantPanel: '#ffffff',
      headerBg: '#fefcf8',
    },
    dark: {
      // Was #854f0b (2.57:1). See deepTeal/dark note above.
      primary: '#c27310',
      primaryDark: '#6a3f08',
      secondary: '#cfa46a',
      background: '#14120e',
      surfaceLight: '#1e1a13',
      surfaceAlt: '#2a241a',
      surfacePanel: '#1e1a13',
      border: 'rgba(133, 79, 11, 0.28)',
      text: '#fbf6f0',
      textSecondary: '#dcb98b',
      chatBubble: '#2b2316',
      assistantPanel: '#1e1a13',
      headerBg: '#100e0b',
    },
  },
}

export const useTheme = () => {
  const context = useContext(ThemeContext)
  if (!context) {
    throw new Error('useTheme must be used within a ThemeProvider')
  }
  return context
}

export const ThemeProvider = ({ children }) => {
  const [themeMode, setThemeMode] = useState('light') // 'light' or 'dark'
  const [themePalette, setThemePalette] = useState('warm') // 'warm', 'cool', etc.

  function applyTheme(mode, palette) {
    const colors = THEME_CONFIG[palette][mode]
    const root = document.documentElement

    // Apply all CSS variables
    Object.entries(colors).forEach(([key, value]) => {
      const varName = `--color-${key.replace(/([A-Z])/g, '-$1').toLowerCase()}`
      root.style.setProperty(varName, value)
    })

    // Apply theme class to detect dark mode in CSS if needed
    if (mode === 'dark') {
      root.classList.add('dark-theme')
    } else {
      root.classList.remove('dark-theme')
    }
  }

  // Load theme from localStorage on mount
  useEffect(() => {
    const savedThemeMode = localStorage.getItem('themeMode') || 'light'
    let savedThemePalette = localStorage.getItem('themePalette') || 'warm'
    
    // Safety check if loaded palette is dark-only and mode is light
    if (savedThemeMode === 'light' && ['deepTeal', 'burntCopper', 'warmGold'].includes(savedThemePalette)) {
      savedThemePalette = 'warm'
    }

    setThemeMode(savedThemeMode)
    setThemePalette(savedThemePalette)
    applyTheme(savedThemeMode, savedThemePalette)
  }, [])

  const toggleThemeMode = () => {
    const newMode = themeMode === 'light' ? 'dark' : 'light'
    setThemeMode(newMode)
    localStorage.setItem('themeMode', newMode)
    
    let newPalette = themePalette
    // Fallback if switching to light mode from a dark-only theme palette
    if (newMode === 'light' && ['deepTeal', 'burntCopper', 'warmGold'].includes(themePalette)) {
      newPalette = 'warm'
      setThemePalette('warm')
      localStorage.setItem('themePalette', 'warm')
    }
    applyTheme(newMode, newPalette)
  }

  const setTheme = (palette) => {
    setThemePalette(palette)
    localStorage.setItem('themePalette', palette)
    applyTheme(themeMode, palette)
  }

  const availablePalettes = themeMode === 'light' 
    ? ['warm', 'cool', 'emerald', 'purple'] 
    : ['warm', 'cool', 'emerald', 'purple', 'deepTeal', 'burntCopper', 'warmGold']

  const value = {
    themeMode,
    themePalette,
    toggleThemeMode,
    setTheme,
    colors: THEME_CONFIG[themePalette][themeMode],
    availablePalettes,
    availableModes: ['light', 'dark'],
  }

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

