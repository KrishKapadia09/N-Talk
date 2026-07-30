import Card from './ui/Card'
import { TrendingUp, TrendingDown } from 'lucide-react'
import './StatCard.css'

export default function StatCard({ icon: Icon, label, value, delta, deltaLabel }) {
  const isUp = typeof delta === 'number' && delta >= 0
  return (
    <Card hoverable padding="none" className="stat-card">
      <div className="stat-card-top">
        {Icon && <div className="stat-card-icon"><Icon size={18} /></div>}
        <span className="stat-card-label">{label}</span>
      </div>
      <div className="stat-card-value">{value}</div>
      {typeof delta === 'number' && (
        <div className={`stat-card-delta ${isUp ? 'up' : 'down'}`}>
          {isUp ? <TrendingUp size={13} /> : <TrendingDown size={13} />}
          {Math.abs(delta)}% {deltaLabel || ''}
        </div>
      )}
    </Card>
  )
}

/* Usage:
<div className="stat-grid">
  <StatCard icon={MessageSquare} label="Total Chats" value={workspaceStats.sessions} delta={12} deltaLabel="vs last week" />
  <StatCard icon={Users} label="Active Users" value={workspaceStats.activeUsers} />
  <StatCard icon={Clock} label="Avg Response" value="1.4s" delta={-8} deltaLabel="faster" />
  <StatCard icon={FileText} label="Top Documents" value={workspaceStats.documents} />
</div>
*/
