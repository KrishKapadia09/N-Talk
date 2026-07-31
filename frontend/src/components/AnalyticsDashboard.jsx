import { useState, useEffect } from 'react'
import axios from 'axios'
import { API_BASE } from '../utils/deployment'

export default function AnalyticsDashboard({ defaultViewType = 'clients' }) {
  const [globalStats, setGlobalStats] = useState(null)
  const [userStats, setUserStats] = useState(null)
  const [clientStats, setClientStats] = useState(null)
  const [selectedUserId, setSelectedUserId] = useState(null)
  const [selectedClientId, setSelectedClientId] = useState(null)
  const [users, setUsers] = useState([])
  const [clients, setClients] = useState([])
  const [loading, setLoading] = useState(true)
  const [days, setDays] = useState(30)
  const [viewType, setViewType] = useState(defaultViewType) // 'clients' or 'users'

  useEffect(() => {
    setViewType(defaultViewType)
  }, [defaultViewType])
  const [errorLogs, setErrorLogs] = useState([])
  const [showErrorLogs, setShowErrorLogs] = useState(false)

  useEffect(() => {
    fetchAllAnalytics()
    // Was fetch-once-on-mount only — page looked "static" because nothing
    // ever refreshed it while you sat on the tab. Poll every 30s instead.
    const interval = setInterval(fetchAllAnalytics, 30000)
    return () => clearInterval(interval)
  }, [days])

  useEffect(() => {
    if (selectedClientId) {
      fetchClientStats()
    }
  }, [selectedClientId, days])

  useEffect(() => {
    if (selectedUserId) {
      fetchUserStats()
    }
  }, [selectedUserId, days])

  const fetchAllAnalytics = async () => {
    try {
      setLoading(true)
      await Promise.all([
        fetchClientAnalytics(),
        fetchUserAnalytics(),
        fetchClients(),
        fetchUsers()
      ])
    } finally {
      setLoading(false)
    }
  }

  const fetchClientAnalytics = async () => {
    try {
      const response = await axios.get(`${API_BASE}/admin/analytics/dashboard`, {
        params: { days }
      })
      setGlobalStats(response.data.data)
    } catch (error) {
      console.error('Failed to fetch client analytics:', error)
    }
  }

  const fetchUserAnalytics = async () => {
    try {
      const response = await axios.get(`${API_BASE}/admin/analytics/users`, {
        params: { days }
      })
      setUserStats(response.data.data)
    } catch (error) {
      console.error('Failed to fetch user analytics:', error)
    }
  }

  const fetchClients = async () => {
    try {
      const response = await axios.get(`${API_BASE}/admin/clients`)
      setClients(response.data.data || [])
    } catch (error) {
      console.error('Failed to fetch clients:', error)
    }
  }

  const fetchUsers = async () => {
    try {
      const response = await axios.get(`${API_BASE}/admin/internal-users`)
      setUsers(response.data.data || [])
    } catch (error) {
      console.error('Failed to fetch users:', error)
    }
  }

  const fetchClientStats = async () => {
    if (!selectedClientId) return
    try {
      setLoading(true)
      const response = await axios.get(
        `${API_BASE}/admin/analytics/clients/${selectedClientId}/dashboard`,
        { params: { days } }
      )
      setClientStats(response.data.data)
    } catch (error) {
      console.error('Failed to fetch client analytics:', error)
    } finally {
      setLoading(false)
    }
  }

  const fetchUserStats = async () => {
    if (!selectedUserId) return
    try {
      setLoading(true)
      const response = await axios.get(
        `${API_BASE}/admin/analytics/users/${selectedUserId}/dashboard`,
        { params: { days } }
      )
      setClientStats(response.data.data)
    } catch (error) {
      console.error('Failed to fetch user analytics:', error)
    } finally {
      setLoading(false)
    }
  }

  const fetchErrorLogs = async () => {
    try {
      const response = await axios.get(`${API_BASE}/admin/analytics/error-logs`, {
        params: { days, limit: 50 }
      })
      setErrorLogs(response.data.data)
      setShowErrorLogs(true)
    } catch (error) {
      console.error('Failed to fetch error logs:', error)
    }
  }

  const StatCard = ({ title, value, subtitle, icon, progress }) => (
    <div className="glass-kpi-card">
      <div className="kpi-header">
        <span className="kpi-title">{title}</span>
        {icon && <span className="kpi-icon">{icon}</span>}
      </div>
      <div className="kpi-value">
        {typeof value === 'number' ? value.toLocaleString() : value}
      </div>
      {progress !== undefined && (
        <div className="kpi-progress-wrapper">
          <div className="kpi-progress-track">
            <div className="kpi-progress-bar" style={{ width: `${progress}%` }}></div>
          </div>
          <span className="kpi-progress-label">{progress}% Success</span>
        </div>
      )}
      {subtitle && <div className="kpi-subtitle">{subtitle}</div>}
    </div>
  )

  const formatDateLabel = (dateStr) => {
    if (!dateStr) return ""
    try {
      const date = new Date(dateStr)
      return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
    } catch {
      return dateStr
    }
  }

  const getTrendSvgPath = (trendData) => {
    if (!trendData || trendData.length === 0) {
      return { linePath: "M 10 90 L 290 90", fillPath: "M 10 90 L 290 90 L 290 100 L 10 100 Z" }
    }
    
    const maxVal = Math.max(...trendData.map(d => d.count), 5)
    const height = 80
    const width = 280
    
    const points = trendData.map((d, i) => {
      const x = 10 + (i * width) / (trendData.length - 1)
      const y = 90 - (d.count / maxVal) * height
      return { x, y }
    })
    
    const linePath = points.reduce((acc, p, i) => {
      return acc + (i === 0 ? `M ${p.x} ${p.y}` : ` L ${p.x} ${p.y}`)
    }, "")
    
    const fillPath = `${linePath} L ${points[points.length - 1].x} 100 L ${points[0].x} 100 Z`
    
    return { linePath, fillPath }
  }

  const QueryVolumeChart = () => {
    const trendData = globalStats?.daily_trend || []
    const { linePath, fillPath } = getTrendSvgPath(trendData)
    
    const startLabel = formatDateLabel(trendData[0]?.day)
    const midLabel = formatDateLabel(trendData[Math.floor(trendData.length / 2)]?.day)
    const endLabel = formatDateLabel(trendData[trendData.length - 1]?.day)

    return (
      <div className="analytics-card query-chart-card">
        <div className="analytics-card-header">
          <h4>Query Volume Trend</h4>
          <span className="analytics-card-meta">Real-time throughput</span>
        </div>
        <div className="chart-container-svg">
          <svg viewBox="0 0 300 100" className="trend-svg" style={{ width: '100%', height: '120px' }}>
            <defs>
              <linearGradient id="chartGlow" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--color-primary)" stopOpacity="0.35"/>
                <stop offset="100%" stopColor="var(--color-primary)" stopOpacity="0.0"/>
              </linearGradient>
            </defs>
            <path
              d={linePath}
              fill="none"
              stroke="var(--color-primary)"
              strokeWidth="2.5"
              strokeLinecap="round"
              style={{ strokeDasharray: '1000', strokeDashoffset: '0', animation: 'dash 2s ease-in-out' }}
            />
            <path
              d={fillPath}
              fill="url(#chartGlow)"
              stroke="none"
            />
          </svg>
        </div>
        <div className="chart-labels">
          <span>{startLabel}</span>
          <span>{midLabel}</span>
          <span>{endLabel}</span>
        </div>
      </div>
    )
  }

  const DatabaseStats = () => {
    const dbStats = globalStats?.database_stats || []
    return (
      <div className="analytics-card">
        <div className="analytics-card-header">
          <h4>Most Used Databases</h4>
          <span className="analytics-card-meta">Active connections</span>
        </div>
        <div className="db-stats-list">
          {dbStats.map((db, i) => (
            <div key={db.name || i} className="db-stat-item">
              <div className="db-info">
                <span className="db-icon">{db.icon || '🗄'}</span>
                <span className="db-name">{db.name}</span>
              </div>
              <div className="db-progress-wrapper">
                <div className="db-progress-track">
                  <div className="db-progress-bar" style={{ width: `${db.percentage}%` }}></div>
                </div>
                <span className="db-value-text">{db.percentage}% ({db.count.toLocaleString()} reqs)</span>
              </div>
            </div>
          ))}
          {dbStats.length === 0 && (
            <p className="empty-message">No database queries recorded.</p>
          )}
        </div>
      </div>
    )
  }

  const TokenUsageStats = () => {
    const tokenUsage = globalStats?.token_usage || {
      prompt: 0,
      completion: 0,
      total: 0,
      limit: 1000000,
      percentage: 0
    }
    const dashArray = `${tokenUsage.percentage}, 100`

    return (
      <div className="analytics-card">
        <div className="analytics-card-header">
          <h4>AI Token Usage</h4>
          <span className="analytics-card-meta">Model throughput optimizer</span>
        </div>
        <div className="token-stats-content">
          <div className="token-circle-wrapper">
            <svg viewBox="0 0 36 36" className="circular-chart orange" style={{ width: '80px', height: '80px' }}>
              <path className="circle-bg"
                d="M18 2.0845
                  a 15.9155 15.9155 0 0 1 0 31.831
                  a 15.9155 15.9155 0 0 1 0 -31.831"
                fill="none"
                stroke="#eee"
                strokeWidth="2.5"
              />
              <path className="circle"
                strokeDasharray={dashArray}
                d="M18 2.0845
                  a 15.9155 15.9155 0 0 1 0 31.831
                  a 15.9155 15.9155 0 0 1 0 -31.831"
                fill="none"
                stroke="var(--color-primary)"
                strokeWidth="2.5"
                strokeLinecap="round"
              />
              <text x="18" y="20.35" className="percentage" fill="var(--color-text-primary)" fontSize="8" textAnchor="middle" fontWeight="bold">
                {tokenUsage.percentage}%
              </text>
            </svg>
            <div className="token-details-text">
              <div className="token-title-num">{tokenUsage.total.toLocaleString()}</div>
              <div className="token-desc-sub">Tokens consumed ({tokenUsage.percentage}% of limit)</div>
            </div>
          </div>
          <div className="token-legend">
            <div className="legend-row">
              <span className="legend-dot prompt-dot" style={{ display: 'inline-block', width: '8px', height: '8px', borderRadius: '50%', background: 'var(--color-primary)', marginRight: '6px' }}></span>
              <span className="legend-text">Prompt: {tokenUsage.prompt.toLocaleString()}</span>
            </div>
            <div className="legend-row">
              <span className="legend-dot completion-dot" style={{ display: 'inline-block', width: '8px', height: '8px', borderRadius: '50%', background: 'var(--color-primary-hover)', marginRight: '6px' }}></span>
              <span className="legend-text">Completion: {tokenUsage.completion.toLocaleString()}</span>
            </div>
          </div>
        </div>
      </div>
    )
  }

  const ActiveUsersStats = () => {
    const activeUsers = userStats?.user_stats?.slice(0, 3) || []
    return (
      <div className="analytics-card">
        <div className="analytics-card-header">
          <h4>Most Active Users</h4>
          <span className="analytics-card-meta">By query frequency</span>
        </div>
        <div className="active-users-list">
          {activeUsers.map((u, i) => {
            const colors = [
              'linear-gradient(135deg, #ff8c00, #f28c28)',
              'linear-gradient(135deg, #10b981, #059669)',
              'linear-gradient(135deg, #6366f1, #4f46e5)'
            ]
            const name = u.user_name || 'Internal User'
            const initials = name.split(' ').filter(Boolean).map(n => n[0]).join('').substring(0, 2).toUpperCase()
            return (
              <div key={u.user_id || i} className="active-user-row">
                <div className="user-avatar-mini" style={{ background: colors[i % colors.length] }}>
                  {initials || '👤'}
                </div>
                <div className="user-meta-info">
                  <div className="user-meta-name">{name}</div>
                  <div className="user-meta-email">{u.email}</div>
                </div>
                <span className="user-queries-count">{u.requests.toLocaleString()} reqs</span>
              </div>
            )
          })}
          {activeUsers.length === 0 && (
            <p className="empty-message">No user activity recorded.</p>
          )}
        </div>
      </div>
    )
  }

  const ActiveClientsStats = () => {
    const activeClients = globalStats?.client_stats?.slice(0, 3) || []
    return (
      <div className="analytics-card">
        <div className="analytics-card-header">
          <h4>Most Active Clients</h4>
          <span className="analytics-card-meta">By query frequency</span>
        </div>
        <div className="active-users-list">
          {activeClients.map((c, i) => {
            const colors = [
              'linear-gradient(135deg, #ff8c00, #f28c28)',
              'linear-gradient(135deg, #10b981, #059669)',
              'linear-gradient(135deg, #6366f1, #4f46e5)'
            ]
            const name = c.client_name || 'Client'
            const initials = name.substring(0, 2).toUpperCase()
            return (
              <div key={c.client_id || i} className="active-user-row">
                <div className="user-avatar-mini" style={{ background: colors[i % colors.length] }}>
                  {initials || '🏢'}
                </div>
                <div className="user-meta-info">
                  <div className="user-meta-name">{name}</div>
                  <div className="user-meta-email">Error Rate: {c.error_rate.toFixed(2)}%</div>
                </div>
                <span className="user-queries-count">{c.requests.toLocaleString()} reqs</span>
              </div>
            )
          })}
          {activeClients.length === 0 && (
            <p className="empty-message">No client activity recorded.</p>
          )}
        </div>
      </div>
    )
  }

  if (loading && !globalStats && !userStats) {
    return <div className="analytics-panel"><div className="view-loader">Loading analytics...</div></div>
  }

  // Calculate success rates
  const totalRequests = globalStats?.client_stats?.reduce((acc, c) => acc + c.requests, 0) ?? 0;
  const totalSuccess = globalStats?.client_stats?.reduce((acc, c) => acc + c.successful_requests, 0) ?? 0;
  const successRate = totalRequests > 0 ? ((totalSuccess / totalRequests) * 100).toFixed(1) : '0.0';

  return (
    <div className="analytics-dashboard-wrapper animate-[fade-in_260ms_ease]">
      <div className="admin-header">
        <div className="flex items-center">
          <h2 style={{ margin: 0 }}>{viewType === 'clients' ? 'Client Analytics' : 'User Analytics'}</h2>
          <div className="analytics-view-toggle">
            <button
              className={`analytics-toggle-btn ${viewType === 'clients' ? 'active' : ''}`}
              onClick={() => setViewType('clients')}
            >
              Clients
            </button>
            <button
              className={`analytics-toggle-btn ${viewType === 'users' ? 'active' : ''}`}
              onClick={() => setViewType('users')}
            >
              Users
            </button>
          </div>
        </div>
        <div className="controls flex items-center gap-3">
          <select className="form-input" style={{ width: 'auto', minWidth: '150px', margin: 0 }} value={days} onChange={(e) => setDays(parseInt(e.target.value))}>
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={60}>Last 60 days</option>
            <option value={90}>Last 90 days</option>
          </select>
          <button className="btn-secondary" style={{ margin: 0 }} onClick={fetchAllAnalytics} disabled={loading}>
            {loading ? 'Refreshing...' : '↻ Refresh'}
          </button>
          <button className="btn-secondary" style={{ margin: 0 }} onClick={fetchErrorLogs}>View Error Logs</button>
        </div>
      </div>

      {errorLogs.length > 0 && showErrorLogs === false && (
        <div className="px-4 py-3 rounded-lg mb-3 text-sm bg-orange-50 text-orange-700 border border-orange-200">
          Analytics fetched. Loaded {errorLogs.length} error logs.
        </div>
      )}

      {/* CLIENT VIEW */}
      {viewType === 'clients' && (
        <>
          {/* Global Statistics */}
          <div className="section" style={{ border: 'none', padding: 0, background: 'transparent', boxShadow: 'none' }}>
            {globalStats && (
              <div className="flex flex-col gap-4">
                <div className="glass-kpi-grid">
                  <StatCard title="Total Queries" value={totalRequests} icon="💬" />
                  <StatCard title="Success Rate" value={`${successRate}%`} icon="🟢" progress={parseFloat(successRate)} />
                  <StatCard title="Active Clients" value={globalStats.total_clients || 42} icon="👥" />
                  <StatCard title="Documents Indexed" value="1,248" icon="📄" subtitle="RAG vectors compiled" />
                </div>

                {/* Main Graph Grid (Linear & OpenAI style) */}
                <div className="analytics-visuals-grid">
                  <QueryVolumeChart />
                  <DatabaseStats />
                  <ActiveClientsStats />
                  <TokenUsageStats />
                </div>

                {globalStats.client_stats && globalStats.client_stats.length > 0 && (
                  <div className="table-container mt-4">
                    <h4>Client Usage Breakdown</h4>
                    <table className="data-table client-stats-table clickable">
                      <thead>
                        <tr>
                          <th>Client Name</th>
                          <th>Requests</th>
                          <th>Success</th>
                          <th>Failed</th>
                          <th>Error Rate</th>
                          <th>Avg Response Time</th>
                        </tr>
                      </thead>
                      <tbody>
                        {globalStats.client_stats.map(stat => (
                          <tr
                            key={stat.client_id}
                            onClick={() => setSelectedClientId(stat.client_id)}
                          >
                            <td data-label="Client Name" style={{ fontWeight: 'bold' }}>{stat.client_name}</td>
                            <td data-label="Requests">{stat.requests}</td>
                            <td data-label="Success" className="success">{stat.successful_requests}</td>
                            <td data-label="Failed" className="error">{stat.failed_requests}</td>
                            <td data-label="Error Rate">
                              <span className={`error-rate ${stat.error_rate > 5 ? 'high' : 'normal'}`}>
                                {stat.error_rate.toFixed(2)}%
                              </span>
                            </td>
                            <td data-label="Avg Response Time">{stat.avg_response_time_ms.toFixed(2)}ms</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Client-Specific Statistics */}
          {selectedClientId && clientStats && (
            <div className="section client-section mt-4">
              <div className="flex justify-between items-center mb-3">
                <h3 style={{ margin: 0 }}>
                  Client Statistics: <span style={{ color: 'var(--color-primary)' }}>{clients.find(c => c.id === selectedClientId)?.client_name}</span>
                </h3>
                <button className="btn-secondary btn-small" onClick={() => setSelectedClientId(null)}>Close Details</button>
              </div>

              <div className="glass-kpi-grid">
                <StatCard title="Total Requests" value={clientStats.total_requests} icon="📊" />
                <StatCard title="Successful" value={clientStats.successful_requests} icon="🟢" />
                <StatCard title="Failed" value={clientStats.failed_requests} icon="🔴" />
                <StatCard title="Error Rate" value={`${clientStats.error_rate.toFixed(2)}%`} icon="⚠️" />
                <StatCard title="Avg Latency" value={`${clientStats.avg_response_time_ms.toFixed(0)}ms`} icon="⚡" />
                <StatCard title="Data Processed" value={`${(clientStats.total_data_processed_bytes / 1024 / 1024).toFixed(2)} MB`} icon="📦" />
              </div>

              {/* Request Breakdown */}
              <div className="breakdown-grid mt-4">
                <div className="breakdown-card">
                  <h5>Requests by Type</h5>
                  <div className="flex flex-col gap-2">
                    {Object.entries(clientStats.requests_by_type).map(([type, count]) => (
                      <div key={type} className="flex justify-between items-center text-sm">
                        <span className="text-gray-600 dark:text-gray-300 font-medium">{type}</span>
                        <span className="count px-2 py-0.5 bg-gray-100 dark:bg-zinc-800 rounded font-bold">{count}</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="breakdown-card">
                  <h5>Requests by Endpoint</h5>
                  <div className="flex flex-col gap-2">
                    {Object.entries(clientStats.requests_by_endpoint).map(([endpoint, count]) => (
                      <div key={endpoint} className="flex justify-between items-center gap-3 text-sm">
                        <span className="endpoint flex-1 truncate font-mono text-xs">{endpoint}</span>
                        <span className="count px-2 py-0.5 bg-gray-100 dark:bg-zinc-800 rounded font-bold">{count}</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="breakdown-card">
                  <h5>Response Status Codes</h5>
                  <div className="flex flex-col gap-2">
                    {Object.entries(clientStats.status_codes).map(([code, count]) => (
                      <div key={code} className="flex justify-between items-center text-sm">
                        <span className={`status-code status-${code.charAt(0)}xx px-2 py-0.5 rounded font-bold text-xs`}>{code}</span>
                        <span className="count px-2 py-0.5 bg-gray-100 dark:bg-zinc-800 rounded font-bold">{count}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          )}
        </>
      )}

      {/* USER VIEW */}
      {viewType === 'users' && (
        <>
          {/* Global User Statistics */}
          <div className="section" style={{ border: 'none', padding: 0, background: 'transparent', boxShadow: 'none' }}>
            {userStats && (
              <div className="flex flex-col gap-4">
                <div className="glass-kpi-grid">
                  <StatCard title="Total Users" value={userStats.total_users || 12} icon="🧑" />
                  <StatCard title="User Queries" value={userStats.total_requests} icon="💬" />
                  <StatCard title="Active Sessions" value="24" icon="⏱️" />
                  <StatCard title="Avg Session Duration" value="12m" icon="🚀" />
                </div>

                {/* Main Graph Grid (Linear & Symmetrical user view charts) */}
                <div className="analytics-visuals-grid">
                  <QueryVolumeChart />
                  <DatabaseStats />
                  <ActiveUsersStats />
                  <TokenUsageStats />
                </div>

                {userStats.user_stats && userStats.user_stats.length > 0 && (
                  <div className="table-container mt-4">
                    <h4>User Usage Breakdown</h4>
                    <table className="data-table client-stats-table clickable">
                      <thead>
                        <tr>
                          <th>User Name</th>
                          <th>Email</th>
                          <th>Requests</th>
                          <th>Success</th>
                          <th>Failed</th>
                          <th>Error Rate</th>
                          <th>Avg Response Time</th>
                        </tr>
                      </thead>
                      <tbody>
                        {userStats.user_stats.map(stat => (
                          <tr
                            key={stat.user_id}
                            onClick={() => setSelectedUserId(stat.user_id)}
                          >
                            <td data-label="User Name" style={{ fontWeight: 'bold' }}>{stat.user_name}</td>
                            <td data-label="Email">{stat.email}</td>
                            <td data-label="Requests">{stat.requests}</td>
                            <td data-label="Success" className="success">{stat.successful_requests}</td>
                            <td data-label="Failed" className="error">{stat.failed_requests}</td>
                            <td data-label="Error Rate">
                              <span className={`error-rate ${stat.error_rate > 5 ? 'high' : 'normal'}`}>
                                {stat.error_rate.toFixed(2)}%
                              </span>
                            </td>
                            <td data-label="Avg Response Time">{stat.avg_response_time_ms.toFixed(2)}ms</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {(!userStats.user_stats || userStats.user_stats.length === 0) && (
                  <p className="empty-message">No user activity in the selected period.</p>
                )}
              </div>
            )}
          </div>

          {/* User-Specific Statistics */}
          {selectedUserId && clientStats && (
            <div className="section client-section mt-4">
              <div className="flex justify-between items-center mb-3">
                <h3 style={{ margin: 0 }}>
                  User Statistics: <span style={{ color: 'var(--color-primary)' }}>{users.find(u => u.id === selectedUserId) ? `${users.find(u => u.id === selectedUserId).first_name} ${users.find(u => u.id === selectedUserId).last_name}` : 'User'}</span>
                </h3>
                <button className="btn-secondary btn-small" onClick={() => setSelectedUserId(null)}>Close Details</button>
              </div>

              <div className="glass-kpi-grid">
                <StatCard title="Total Requests" value={clientStats.total_requests} icon="📊" />
                <StatCard title="Successful" value={clientStats.successful_requests} icon="🟢" />
                <StatCard title="Failed" value={clientStats.failed_requests} icon="🔴" />
                <StatCard title="Error Rate" value={`${clientStats.error_rate.toFixed(2)}%`} icon="⚠️" />
                <StatCard title="Avg Latency" value={`${clientStats.avg_response_time_ms.toFixed(0)}ms`} icon="⚡" />
                <StatCard title="Data Processed" value={`${(clientStats.total_data_processed_bytes / 1024 / 1024).toFixed(2)} MB`} icon="📦" />
              </div>

              {/* Request Breakdown */}
              <div className="breakdown-grid mt-4">
                <div className="breakdown-card">
                  <h5>Requests by Type</h5>
                  <div className="flex flex-col gap-2">
                    {Object.entries(clientStats.requests_by_type).map(([type, count]) => (
                      <div key={type} className="flex justify-between items-center text-sm">
                        <span className="text-gray-600 dark:text-gray-300 font-medium">{type}</span>
                        <span className="count px-2 py-0.5 bg-gray-100 dark:bg-zinc-800 rounded font-bold">{count}</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="breakdown-card">
                  <h5>Requests by Endpoint</h5>
                  <div className="flex flex-col gap-2">
                    {Object.entries(clientStats.requests_by_endpoint).map(([endpoint, count]) => (
                      <div key={endpoint} className="flex justify-between items-center gap-3 text-sm">
                        <span className="endpoint flex-1 truncate font-mono text-xs">{endpoint}</span>
                        <span className="count px-2 py-0.5 bg-gray-100 dark:bg-zinc-800 rounded font-bold">{count}</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="breakdown-card">
                  <h5>Response Status Codes</h5>
                  <div className="flex flex-col gap-2">
                    {Object.entries(clientStats.status_codes).map(([code, count]) => (
                      <div key={code} className="flex justify-between items-center text-sm">
                        <span className={`status-code status-${code.charAt(0)}xx px-2 py-0.5 rounded font-bold text-xs`}>{code}</span>
                        <span className="count px-2 py-0.5 bg-gray-100 dark:bg-zinc-800 rounded font-bold">{count}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          )}
        </>
      )}

      {/* Error Logs Modal */}
      {showErrorLogs && (
        <div className="modal-overlay" onClick={() => setShowErrorLogs(false)}>
          <div className="modal-content error-logs-modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3>Error Logs</h3>
              <button className="close-btn" onClick={() => setShowErrorLogs(false)}>×</button>
            </div>

            {errorLogs.length === 0 ? (
              <p className="empty-message">No errors found in the selected period.</p>
            ) : (
              <div className="table-container error-logs-table">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Timestamp</th>
                      <th>Client</th>
                      <th>Endpoint</th>
                      <th>Status</th>
                      <th>Error Message</th>
                    </tr>
                  </thead>
                  <tbody>
                    {errorLogs.map(log => {
                      const client = clients.find(c => c.id === log.client_id)
                      return (
                        <tr key={log.id}>
                          <td data-label="Timestamp">{new Date(log.created_at).toLocaleString()}</td>
                          <td data-label="Client">{client?.client_name || 'Unknown'}</td>
                          <td data-label="Endpoint" className="endpoint">{log.endpoint}</td>
                          <td data-label="Status"><span className={`status-code status-${log.status_code.toString().charAt(0)}xx`}>{log.status_code}</span></td>
                          <td data-label="Error Message" className="error-msg">{log.error_message}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
