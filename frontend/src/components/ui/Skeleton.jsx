import './Skeleton.css'

export function Skeleton({ width = '100%', height = '14px', radius = 'var(--radius-sm)', className = '' }) {
  return (
    <div
      className={`skeleton ${className}`}
      style={{ width, height, borderRadius: radius }}
    />
  )
}

export function SkeletonText({ lines = 3 }) {
  return (
    <div className="skeleton-text-block">
      {Array.from({ length: lines }).map((_, i) => (
        <Skeleton key={i} width={i === lines - 1 ? '60%' : '100%'} height="12px" />
      ))}
    </div>
  )
}

export function SkeletonCard() {
  return (
    <div className="skeleton-card">
      <Skeleton width="40px" height="40px" radius="var(--radius-md)" />
      <div className="skeleton-card-lines">
        <Skeleton width="70%" height="12px" />
        <Skeleton width="40%" height="10px" />
      </div>
    </div>
  )
}

export function SkeletonMessage() {
  return (
    <div className="skeleton-message">
      <Skeleton width="32px" height="32px" radius="var(--radius-full)" />
      <div className="skeleton-message-lines">
        <Skeleton width="90%" height="12px" />
        <Skeleton width="75%" height="12px" />
        <Skeleton width="50%" height="12px" />
      </div>
    </div>
  )
}

export function SkeletonHistoryItem() {
  return (
    <div className="skeleton-history-item">
      <Skeleton width="80%" height="12px" />
      <Skeleton width="40%" height="9px" />
    </div>
  )
}
