import './Card.css'

export default function Card({
  children,
  hoverable = false,
  padding = 'md',
  className = '',
  ...rest
}) {
  return (
    <div
      className={`card card-pad-${padding} ${hoverable ? 'card-hoverable' : ''} ${className}`}
      {...rest}
    >
      {children}
    </div>
  )
}

Card.Header = function CardHeader({ children, className = '' }) {
  return <div className={`card-header ${className}`}>{children}</div>
}

Card.Body = function CardBody({ children, className = '' }) {
  return <div className={`card-body ${className}`}>{children}</div>
}

Card.Footer = function CardFooter({ children, className = '' }) {
  return <div className={`card-footer ${className}`}>{children}</div>
}
