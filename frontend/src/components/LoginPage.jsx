import { useState, useEffect } from 'react'
import axios from 'axios'
import { API_BASE } from '../utils/deployment'
import HeroOrb from './HeroOrb'
import Input from './ui/Input'
import Button from './ui/Button'
import { useToast } from './ui/Toast'
import { Mail, Lock } from 'lucide-react'
import './LoginPage.css'

const REMEMBER_KEY = 'ntalk_remember_email'

function LoginPage({ onLogin, onForgotPassword }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [remember, setRemember] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const toast = useToast()

  const accentColor = '#ff7a00'

  useEffect(() => {
    const saved = localStorage.getItem(REMEMBER_KEY)
    if (saved) {
      setEmail(saved)
      setRemember(true)
    }
  }, [])

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')

    if (!email || !password) {
      setError('Please enter email and password')
      return
    }

    setLoading(true)

    try {
      const response = await axios.post(
        `${API_BASE}/auth/login`,
        { email, password },
        { withCredentials: true }
      )

      if (response.data.success) {
        if (remember) {
          localStorage.setItem(REMEMBER_KEY, email)
        } else {
          localStorage.removeItem(REMEMBER_KEY)
        }
        toast.success('Signed in successfully')
        onLogin(response.data.user)
      } else {
        const msg = response.data.message || 'Login failed'
        setError(msg)
        toast.error(msg)
      }
    } catch (err) {
      const msg = err.response?.data?.detail || 'Invalid email or password'
      setError(msg)
      toast.error(msg)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-page">
      <div className="login-orb-backdrop">
        <HeroOrb accentColor={accentColor} />
      </div>

      <div className="login-bg-decor">
        <div className="login-blur-sphere login-blur-1" />
        <div className="login-blur-sphere login-blur-2" />
        <div className="login-blur-sphere login-blur-3" />
      </div>

      <div className="login-panels-wrapper">
        <div className="login-feature-panel">
          <div className="login-feature-content">
            <div className="login-badge">n-Talk</div>
            <h1 className="login-hero-title">
              Data, documents, and decisions.
            </h1>
            <p className="login-hero-subtitle">
              Your unified workspace for SQL generation, document Q&A, and full database control.
            </p>
          </div>

          <div className="login-feature-cards">
            <div className="login-feature-card">
              <div className="login-feature-card-title">SQL Pipeline</div>
              <div className="login-feature-card-desc">Natural language to active database query</div>
            </div>
            <div className="login-feature-card">
              <div className="login-feature-card-title">RAG Ask</div>
              <div className="login-feature-card-desc">Instant queries across uploaded documents</div>
            </div>
            <div className="login-feature-card">
              <div className="login-feature-card-title">Client Control</div>
              <div className="login-feature-card-desc">Manage databases, clients, and API usage</div>
            </div>
          </div>

        </div>

        <div className="login-form-panel">
          <div className="login-form-inner">
            <div className="login-brand">
              <div className="login-brand-icon">
                <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 2L2 7l10 5 10-5-10-5z" />
                  <path d="M2 17l10 5 10-5" />
                  <path d="M2 12l10 5 10-5" />
                </svg>
              </div>
              <h2 className="login-brand-title">n-Talk</h2>
              <p className="login-brand-subtitle">Sign in to access your dashboard</p>
            </div>

            <form onSubmit={handleSubmit} className="login-form">
              {error && (
                <div className="login-error" role="alert">{error}</div>
              )}

              <Input
                label="Email Address"
                type="email"
                icon={Mail}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@company.com"
                disabled={loading}
                autoComplete="email"
                autoFocus
              />

              <Input
                label="Password"
                type="password"
                icon={Lock}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                disabled={loading}
                autoComplete="current-password"
              />

              <div className="login-row">
                <label className="login-checkbox">
                  <input
                    type="checkbox"
                    checked={remember}
                    onChange={(e) => setRemember(e.target.checked)}
                    disabled={loading}
                  />
                  <span>Remember me</span>
                </label>
                <button
                  type="button"
                  className="login-forgot-link"
                  onClick={() => onForgotPassword?.()}
                >
                  Forgot password?
                </button>
              </div>

              <Button type="submit" size="lg" fullWidth loading={loading}>
                Sign In
              </Button>
            </form>
          </div>
        </div>
      </div>
    </div>
  )
}

export default LoginPage
