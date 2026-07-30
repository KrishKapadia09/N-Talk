import { WifiOff, Lock, ServerCrash, FileQuestion, Clock, Home } from 'lucide-react'
import Button from './ui/Button'
import './ErrorPage.css'

const VARIANTS = {
  404: { icon: FileQuestion, title: 'Page not found', desc: "The page you're looking for doesn't exist or was moved." },
  403: { icon: Lock, title: 'Access denied', desc: "You don't have permission to view this page." },
  500: { icon: ServerCrash, title: 'Something went wrong', desc: 'An unexpected error occurred on our end. Try again in a moment.' },
  offline: { icon: WifiOff, title: "You're offline", desc: 'Check your internet connection and try again.' },
  sessionExpired: { icon: Clock, title: 'Session expired', desc: 'Please sign in again to continue.' },
}

export default function ErrorPage({ variant = '500', onAction, actionLabel }) {
  const config = VARIANTS[variant] || VARIANTS['500']
  const Icon = config.icon

  return (
    <div className="error-page">
      <div className="error-page-icon"><Icon size={40} strokeWidth={1.5} /></div>
      <h1 className="error-page-title">{config.title}</h1>
      <p className="error-page-desc">{config.desc}</p>
      <Button
        icon={Home}
        onClick={onAction || (() => window.location.assign('/'))}
      >
        {actionLabel || (variant === 'sessionExpired' ? 'Sign in again' : 'Back to home')}
      </Button>
    </div>
  )
}
