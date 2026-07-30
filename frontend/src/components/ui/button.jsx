import './Button.css'

const VARIANTS = ['primary', 'secondary', 'ghost', 'danger']
const SIZES = ['sm', 'md', 'lg']

export default function Button({
  children,
  variant = 'primary',
  size = 'md',
  icon: Icon,
  iconPosition = 'left',
  loading = false,
  disabled = false,
  fullWidth = false,
  onClick,
  type = 'button',
  className = '',
  ...rest
}) {
  const v = VARIANTS.includes(variant) ? variant : 'primary'
  const s = SIZES.includes(size) ? size : 'md'

  return (
    <button
      type={type}
      className={`btn btn-${v} btn-${s} ${fullWidth ? 'btn-full' : ''} ${loading ? 'btn-loading' : ''} ${className}`}
      disabled={disabled || loading}
      onClick={onClick}
      {...rest}
    >
      {loading && <span className="btn-spinner" aria-hidden="true" />}
      {!loading && Icon && iconPosition === 'left' && <Icon size={16} className="btn-icon" />}
      <span className="btn-label">{children}</span>
      {!loading && Icon && iconPosition === 'right' && <Icon size={16} className="btn-icon" />}
    </button>
  )
}
