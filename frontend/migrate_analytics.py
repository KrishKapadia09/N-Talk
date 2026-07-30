import glob

replacements = {
    'className="analytics-dashboard"': 'className="p-4 md:p-6 w-full flex flex-col gap-4 animate-[fade-in_260ms_ease]"',
    'className="dashboard-header"': 'className="flex flex-col md:flex-row justify-between items-start md:items-center gap-3 border border-gray-200 rounded-xl p-4 bg-white shadow-sm"',
    'className="controls"': 'className="flex gap-2 items-center flex-wrap justify-end"',
    'className="view-tabs"': 'className="flex gap-1 bg-gray-50 rounded-lg p-1 border border-gray-200"',
    'className="tab-btn"': 'className="px-3 py-1.5 rounded-md text-gray-500 font-semibold text-xs transition hover:text-gray-900 hover:bg-gray-100"',
    'className="tab-btn active"': 'className="px-3 py-1.5 rounded-md bg-blue-600 text-white font-semibold text-xs shadow-sm"',
    'className="section"': 'className="bg-white border border-gray-200 rounded-2xl p-5 mb-2 shadow-sm"',
    'className="stat-grid"': 'className="grid grid-cols-[repeat(auto-fit,minmax(190px,1fr))] gap-4 mb-4"',
    'className="stat-card"': 'className="text-white p-5 py-6 rounded-xl shadow-[0_4px_12px_rgba(0,0,0,0.1)] transition hover:-translate-y-1 hover:shadow-lg bg-gradient-to-br from-blue-500 to-blue-700"',
    'className="stat-title"': 'className="text-xs font-bold uppercase tracking-wider opacity-90 mb-2"',
    'className="stat-value"': 'className="text-3xl font-extrabold leading-none m-0"',
    'className="stat-unit"': 'className="text-sm opacity-90 ml-1 font-normal"',
    'className="stat-subtitle"': 'className="text-xs mt-2 opacity-90"',
    'className="client-stats-table"': 'className="mt-3 overflow-x-auto border border-gray-200 rounded-xl bg-white"',
    'className="client-stats-table clickable"': 'className="cursor-pointer hover:bg-gray-50 transition"',
    'className="error-rate"': 'className="px-2 py-1 rounded-full font-bold text-xs"',
    'className="error-rate normal"': 'className="px-2 py-1 rounded-full font-bold text-xs bg-green-100 text-green-800"',
    'className="error-rate high"': 'className="px-2 py-1 rounded-full font-bold text-xs bg-red-100 text-red-800"',
    'className="breakdown-grid"': 'className="grid grid-cols-[repeat(auto-fit,minmax(260px,1fr))] gap-3 mt-3"',
    'className="breakdown-card"': 'className="bg-white border border-gray-200 rounded-xl p-4 shadow-sm"',
    'className="status-code"': 'className="px-2 py-1 rounded-full font-bold font-mono text-xs"',
    'className="status-2xx"': 'className="bg-green-100 text-green-800"',
    'className="status-3xx"': 'className="bg-gray-200 text-gray-800"',
    'className="status-4xx"': 'className="bg-orange-100 text-orange-800"',
    'className="status-5xx"': 'className="bg-red-100 text-red-800"',
    'className="client-section"': 'className="border-l-4 border-l-blue-400"',
    
    'className="modal-header"': 'className="flex justify-between items-center mb-3 border-b border-gray-100 pb-3"',
    'className="close-btn"': 'className="w-8 h-8 rounded-lg border border-gray-200 bg-white text-gray-500 text-xl flex items-center justify-center hover:border-gray-400 hover:text-gray-800 transition"',
    'className="error-logs-table"': 'className="overflow-x-auto border border-gray-200 rounded-xl bg-white shadow-sm"',
    'className="error-msg"': 'className="text-red-700 max-w-[340px] break-words"',
    'className="empty-message"': 'className="text-center text-gray-600 p-6 text-sm"',
    'className="endpoint"': 'className="text-blue-700 font-mono text-xs flex-1 break-all"',
    'className="count"': 'className="font-bold text-white bg-blue-600 px-3 py-1 rounded-full text-xs min-w-[38px] text-center"',
    'className="modal-overlay"': 'className="fixed inset-0 bg-black/50 flex justify-center items-center z-50 p-4 transition-opacity"',
    'className="modal-content error-logs-modal"': 'className="bg-white border border-gray-200 rounded-2xl p-5 w-full max-w-5xl shadow-xl max-h-[86vh] overflow-y-auto"',
    'className="analytics-dashboard loading"': 'className="p-6 w-full flex justify-center items-center h-full text-gray-500"',
}

filepath = 'src/components/AnalyticsDashboard.jsx'

with open(filepath, 'r', encoding='utf-8') as f:
    content = f.read()

for old, new in replacements.items():
    content = content.replace(old, new)

# Tables / forms
content = content.replace('<select value=', '<select className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition text-sm" value=')
content = content.replace('<select\n              value=', '<select\n              className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition text-sm"\n              value=')
content = content.replace('<table>', '<table className="w-full min-w-[760px] border-collapse text-sm text-gray-800">')
content = content.replace('<thead>', '<thead className="bg-gray-50 border-b border-gray-200">')
content = content.replace('<th>', '<th className="px-4 py-3 text-left font-bold text-gray-800 border-b border-gray-200">')
content = content.replace('<td>', '<td className="px-4 py-3 text-left border-b border-gray-200">')

with open(filepath, 'w', encoding='utf-8') as f:
    f.write(content)

print(f"Updated AnalyticsDashboard.jsx.")
