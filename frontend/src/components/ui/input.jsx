import { useState } from 'react'
import { Eye, EyeOff } from 'lucide-react'
import './Input.css'

export default function Input({
  label,
  type = 'text',
  error,
  icon: Icon,
  className = '',
  id,
  ...rest
}) {
  const [showPassword, setShowPassword] = useState(false)
  const isPassword = type === 'password'
  const inputType = isPassword && showPassword ? 'text' : type
  const inputId = id || label?.toLowerCase().replace(/\s+/g, '-')

  return (
    <div className={`input-group ${className}`}>
      {label && <label htmlFor={inputId} className="input-label">{label}</label>}
      <div className={`input-wrapper ${error ? 'input-error' : ''}`}>
        {Icon && <Icon size={16} className="input-icon" />}
        <input id={inputId} type={inputType} className="input-field" {...rest} />
        {isPassword && (
          <button
            type="button"
            className="input-toggle"
            onClick={() => setShowPassword(s => !s)}
            tabIndex={-1}
            aria-label={showPassword ? 'Hide password' : 'Show password'}
          >
            {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
          </button>
        )}
      </div>
      {error && <span className="input-error-text">{error}</span>}
    </div>
  )
}
