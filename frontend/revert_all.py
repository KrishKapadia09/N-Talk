import glob
import os

files = glob.glob('src/**/*.jsx', recursive=True)

# Define reverse imports
imports_to_add = {
    'main.jsx': "import './index.css'\n",
    'App.jsx': "import './App.css'\n",
    'ThemeToggle.jsx': "import './ThemeToggle.css'\n",
    'UserManagementPanel.jsx': "import '../styles/AdminPanel.css'\n",
    'PromptManagementPanel.jsx': "import '../styles/AdminPanel.css'\n",
    'DatabaseManagementPanel.jsx': "import '../styles/AdminPanel.css'\n",
    'ClientManagementPanel.jsx': "import '../styles/AdminPanel.css'\n",
    'AnalyticsDashboard.jsx': "import '../styles/AnalyticsDashboard.css'\n",
    'LoginPage.jsx': "import '../App.css'\n"
}

# 1. Reverse replacements for App.jsx
replacements_app = {
    'className="flex flex-col h-screen relative bg-gray-50 text-gray-900"': 'className="app-shell"',
    'className="flex items-center justify-center h-full text-gray-500"': 'className="view-loader"',
    'className="px-4 py-2 border border-gray-300 rounded-lg bg-white shadow-sm text-sm loading-spinner"': 'className="loading-spinner"',
    'className="flex justify-center items-center h-screen bg-gray-50 loading-screen"': 'className="app-shell loading-screen"',
    'className="flex justify-between items-center gap-4 px-6 py-4 border-b border-gray-200 bg-white shadow-md z-50"': 'className="app-header"',
    'className="flex items-center gap-4"': 'className="header-left"',
    'className="text-xs text-gray-500 max-w-md hidden sm:block"': 'className="brand-subtitle"',
    'className="hidden p-2 border border-gray-200 rounded text-gray-700 bg-white"': 'className="sidebar-toggle"',
    'className="flex gap-2 items-center flex-wrap justify-end"': 'className="header-right"',
    'px-4 py-2 text-sm font-semibold rounded-lg hover:bg-gray-100 text-gray-700 transition-all': 'nav-btn',
    'px-4 py-2 text-sm font-semibold rounded-lg bg-blue-600 text-white shadow-sm': 'nav-btn active',
    'className="flex-1 overflow-y-auto flex flex-col bg-transparent w-full transition-all duration-200"': 'className="view-container view-animate"',
    'className="flex flex-1 h-full overflow-hidden relative transition-all duration-200 ': 'className="chat-view-container view-animate ',
    'w-72 h-full bg-white border-r border-gray-200 p-4 flex flex-col gap-4 overflow-y-auto shadow-sm shrink-0 ': 'sidebar ',
    'hidden lg:flex"': 'sidebar-closed"',
    'flex"': 'sidebar-open"',
    'className="fixed inset-0 bg-black/50 z-40 lg:hidden"': 'className="sidebar-backdrop"',
    'className="grid gap-2 mb-2"': 'className="mode-switch"',
    'p-3 rounded-lg border border-transparent bg-gray-50 text-left text-sm font-semibold text-gray-700 transition-all hover:bg-gray-100 hover:border-gray-300': 'mode-btn',
    'p-3 rounded-lg border border-blue-200 bg-blue-50 text-left text-sm font-semibold text-blue-800 shadow-sm': 'mode-btn active',
    'className="text-xs uppercase tracking-wider text-gray-500 font-bold mb-2"': 'className="section-title"',
    'className="flex flex-col gap-2 min-h-0"': 'className="history"',
    'className="bg-gray-50 border border-gray-200 rounded-xl p-2 max-h-[40vh] overflow-y-auto"': 'className="history-list"',
    'className="text-gray-500 text-sm p-2"': 'className="history-empty"',
    'className={`relative text-left border border-gray-200 rounded-lg bg-white p-3 mb-1 cursor-pointer transition-all hover:-translate-y-px hover:shadow-md hover:border-gray-300 group ': 'className={`history-item ',
    "${s.id === activeSessionId ? '!border-blue-300 !bg-blue-50' : ''}`": "${s.id === activeSessionId ? 'active' : ''}`",
    'className="text-sm font-bold text-gray-900"': 'className="history-title"',
    'className="text-xs text-gray-500 mt-1"': 'className="history-meta"',
    'className="absolute top-2 right-2 w-7 h-7 flex items-center justify-center rounded-md text-red-600 text-lg font-bold opacity-0 transition-opacity group-hover:opacity-100 hover:bg-red-50 hover:border-red-200 border border-transparent"': 'className="history-delete-btn"',
    'className="py-3 border-t border-gray-200 max-h-56 overflow-y-auto"': 'className="documents-list"',
    'className="flex flex-col gap-2"': 'className="docs-items"',
    'className="p-3 bg-white rounded-lg border border-gray-200 border-l-4 border-l-blue-500"': 'className="doc-item"',
    'className="flex justify-between gap-2"': 'className="doc-header"',
    'className="text-sm font-semibold text-gray-800 break-words"': 'className="doc-name"',
    'className="border border-red-300 bg-white text-red-600 rounded-md px-2 py-1 text-xs cursor-pointer hover:bg-red-50 hover:border-red-400 font-medium"': 'className="doc-delete-btn"',
    'className="text-xs text-gray-500 mt-1"': 'className="doc-chunks"',
    'className="flex-1 flex flex-col overflow-hidden h-full min-w-0 bg-gray-50"': 'className="main"',
    'className="flex gap-2 items-center px-6 pt-4 pb-2 flex-wrap"': 'className="chat-status-bar"',
    'className="text-xs font-bold tracking-wide uppercase px-3 py-1.5 rounded-full border border-blue-200 bg-blue-100 text-blue-800"': 'className="status-pill"',
    'className="text-xs font-bold tracking-wide uppercase px-3 py-1.5 rounded-full border border-gray-200 bg-white text-gray-500"': 'className="status-pill secondary"',
    'className="flex-1 min-h-0 overflow-y-auto px-6 py-4 flex flex-col"': 'className="content"',
    'className="flex flex-col gap-4 flex-1 pb-4"': 'className="chat-area"',
    'className={`opacity-100 transition-all ': 'className={`message-entry ',
    "${shouldAnimate ? 'animate-pulse' : ''}": "${shouldAnimate ? 'is-new' : ''}",
    'className="flex w-full justify-end"': 'className="chat-row right"',
    'className="max-w-[80%] p-4 rounded-xl border border-transparent bg-blue-600 text-white shadow-sm break-words text-base"': 'className="chat-bubble bubble-user"',
    'className="whitespace-pre-wrap"': 'className="bubble-text"',
    'className="flex justify-center w-full"': 'className="assistant-row"',
    'className="w-full max-w-5xl bg-white border border-gray-200 rounded-xl p-4 md:p-6 shadow-md text-gray-800 leading-relaxed"': 'className="assistant-panel"',
    'className="text-gray-500 italic text-sm"': 'className="markdown-loading"',
    'className="text-sm font-semibold text-gray-500 mb-2 border-b border-gray-100 pb-1"': 'className="panel-title"',
    'className="text-xs text-gray-600 mt-4 bg-gray-50 p-2 rounded"': 'className="sources"',
    'className="text-xs text-green-600 mt-1"': 'className="confidence"',
    'className="my-2 bg-white border border-gray-300 px-3 py-2 rounded-lg cursor-pointer font-semibold text-gray-700 hover:bg-gray-50 transition-colors"': 'className="ghost-btn"',
    'className="block overflow-auto mt-2 max-h-96 border border-gray-200 rounded-xl bg-white shadow-sm"': 'className="table-container"',
    'className="grid grid-cols-[1fr_auto] gap-3 px-6 py-4 border-t border-gray-200 bg-white w-full shadow-lg items-center"': 'className="input-bar"',
    'className="text-center text-xs text-gray-500 my-2 px-4 py-1 bg-gray-100 rounded-full mx-auto w-fit"': 'className="system-message"',
    'className="flex items-center justify-center flex-1 text-gray-500 text-base border border-dashed border-gray-300 rounded-xl bg-gray-50 p-6 m-4 text-center"': 'className="empty-state"',
}

# 2. Reverse replacements for AdminPanel
replacements_admin = {
    'className="p-4 md:p-6 w-full flex flex-col gap-4"': 'className="admin-panel"',
    'className="p-4 md:p-6 w-full flex justify-center items-center text-gray-500 h-full"': 'className="admin-panel loading"',
    'className="flex flex-col md:flex-row justify-between items-start md:items-center p-4 rounded-xl border border-gray-200 bg-white shadow-sm mb-4 gap-3"': 'className="admin-header"',
    'className="bg-white border border-gray-200 rounded-2xl p-5 md:p-6 mb-4 shadow-sm"': 'className="form-container"',
    'className="bg-white border border-gray-200 rounded-2xl p-5 md:p-6 mb-4 shadow-sm"': 'className="create-form"',
    'className="bg-white border border-gray-200 rounded-2xl p-5 md:p-6 mb-4 shadow-sm"': 'className="edit-form"',
    'className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4"': 'className="form-grid"',
    'className="flex flex-col mb-1"': 'className="form-group"',
    'className="flex flex-col col-span-1 md:col-span-2 mb-1"': 'className="form-group full-width"',
    'className="px-3 py-2 border border-gray-300 rounded-lg text-sm bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition"': 'className="form-input"',
    'className="flex items-center gap-3 mt-1"': 'className="inline-checkbox-group"',
    'className="mt-1 text-xs text-gray-500"': 'className="field-note"',
    'className="flex flex-wrap gap-3 justify-end mt-4"': 'className="form-actions"',
    'className="grid grid-cols-[repeat(auto-fill,minmax(300px,1fr))] gap-4"': 'className="clients-grid"',
    'className="bg-white border border-gray-200 rounded-2xl p-5 shadow-sm hover:-translate-y-1 hover:shadow-md transition-all duration-200"': 'className="client-card"',
    'className="bg-gray-50 border border-gray-200 rounded-2xl p-5 shadow-sm opacity-75"': 'className="client-card inactive-card"',
    'className="flex justify-between items-start mb-3 border-b border-gray-100 pb-3 gap-3"': 'className="client-header"',
    'className="mb-4 text-sm text-gray-600 flex flex-col gap-2"': 'className="client-details"',
    'className="flex flex-wrap gap-2"': 'className="client-actions"',
    'className="px-4 py-2 bg-blue-600 text-white rounded-lg font-semibold hover:bg-blue-700 transition shadow-sm"': 'className="btn btn-primary"',
    'className="px-4 py-2 bg-white text-gray-700 border border-gray-300 rounded-lg font-semibold hover:bg-gray-100 transition"': 'className="btn btn-secondary"',
    'className="px-4 py-2 bg-orange-50 text-orange-800 border border-orange-200 rounded-lg font-semibold hover:bg-orange-100 transition"': 'className="btn btn-warning"',
    'className="px-4 py-2 bg-red-50 text-red-700 border border-red-200 rounded-lg font-semibold hover:bg-red-100 transition"': 'className="btn btn-danger"',
    'className="px-4 py-2 bg-teal-50 text-teal-800 border border-teal-200 rounded-lg font-semibold hover:bg-teal-100 transition"': 'className="btn btn-info"',
    'className="px-3 py-1.5 text-xs bg-white text-gray-700 border border-gray-300 rounded-lg font-semibold hover:bg-gray-100 transition"': 'className="btn btn-small"',
    'className="px-3 py-1.5 text-xs bg-red-50 text-red-700 border border-red-200 rounded-lg font-semibold hover:bg-red-100 transition"': 'className="btn-small btn-danger"',
    'className="px-3 py-1.5 text-xs bg-white text-gray-700 border border-gray-300 rounded-lg font-semibold hover:bg-gray-100 transition"': 'className="btn-copy"',
    'className="px-4 py-3 rounded-lg mb-3 text-sm bg-red-50 text-red-700 border border-red-200"': 'className="error-message"',
    'className="px-4 py-3 rounded-lg mb-3 text-sm bg-green-50 text-green-700 border border-green-200"': 'className="success-message"',
    'className="fixed inset-0 bg-black/50 flex justify-center items-center z-50 p-4 transition-opacity"': 'className="modal-overlay"',
    'className="fixed inset-0 bg-black/50 flex justify-center items-center z-50 p-4"': 'className="password-modal"',
    'className="bg-white border border-gray-200 rounded-2xl p-6 w-full max-w-lg shadow-xl animate-[modalIn_200ms_ease]"': 'className="modal-content"',
    'className="bg-white border border-gray-200 rounded-2xl p-6 w-full max-w-md shadow-xl"': 'className="password-modal-content"',
    'className="bg-gray-50 border border-gray-200 rounded-lg p-3 my-4 flex items-center justify-between gap-3"': 'className="token-display"',
    'className="bg-gray-50 border border-gray-200 rounded-lg p-3 my-4 flex items-center justify-between gap-3"': 'className="password-display"',
    'className="bg-orange-50 text-orange-800 border border-orange-200 p-3 rounded-lg text-xs my-3"': 'className="warning"',
    'className="flex flex-wrap gap-3 justify-end mt-4"': 'className="modal-actions"',
    'className="flex flex-col bg-white rounded-2xl border border-gray-200 w-full max-w-4xl max-h-[85vh] p-6 shadow-xl relative"': 'className="prompt-modal"',
    'className="text-sm text-gray-600 mb-3"': 'className="prompt-description"',
    'className="flex-1 overflow-y-auto bg-gray-50 border border-gray-200 rounded-xl p-4 my-3 min-h-[260px]"': 'className="prompt-display"',
    'className="bg-white rounded-xl overflow-x-auto border border-gray-200 shadow-sm mt-4"': 'className="table-container"',
    'className="w-full min-w-[800px] border-collapse text-left"': 'className="data-table"',
    'className="opacity-60 bg-gray-50"': 'className="inactive"',
    'className="flex gap-2 flex-wrap"': 'className="actions"',
    'className="inline-block px-3 py-1 rounded-full text-xs font-bold uppercase bg-orange-100 text-orange-800"': 'className="badge badge-admin"',
    'className="inline-block px-3 py-1 rounded-full text-xs font-bold uppercase bg-teal-100 text-teal-800"': 'className="badge badge-user"',
    'className="inline-block px-3 py-1 rounded-full text-xs font-bold uppercase bg-green-100 text-green-800"': 'className="status active"',
    'className="inline-block px-3 py-1 rounded-full text-xs font-bold uppercase bg-red-100 text-red-800"': 'className="status inactive"',
    'className="flex flex-wrap gap-2 mb-4 border-b border-gray-200 pb-2"': 'className="prompt-tabs"',
    'className="px-4 py-2 border border-transparent rounded-lg bg-transparent text-gray-600 text-sm font-semibold hover:bg-gray-100 transition"': 'className="prompt-tab-btn"',
    'className="px-4 py-2 border border-blue-200 rounded-lg bg-blue-600 text-white text-sm font-semibold shadow-sm"': 'className="prompt-tab-btn active"',
    'className="flex flex-col md:flex-row justify-between items-start md:items-center gap-3 mb-4"': 'className="prompt-toolbar"',
    'className="text-gray-600 text-sm"': 'className="prompt-toolbar-copy"',
    'className="flex flex-col gap-3"': 'className="prompt-list"',
    'className="border border-gray-200 rounded-xl bg-white overflow-hidden shadow-sm hover:border-gray-300 transition-colors duration-200"': 'className="prompt-card"',
    'className="flex flex-col md:flex-row justify-between md:items-center gap-3 p-4 cursor-pointer hover:bg-gray-50 transition"': 'className="prompt-card-head"',
    'className="flex items-center gap-3 flex-wrap"': 'className="prompt-title-wrap"',
    'className="text-xs font-bold uppercase tracking-wider text-orange-800 bg-orange-100 px-3 py-1 rounded-full"': 'className="prompt-type-pill"',
    'className="text-sm font-bold text-gray-800"': 'className="prompt-title-text"',
    'className="flex items-center gap-2 mt-2 md:mt-0"': 'className="prompt-actions"',
    'className="w-8 h-8 flex items-center justify-center border border-gray-300 rounded-lg bg-white text-gray-600 hover:bg-gray-50 transition"': 'className="prompt-expand-btn"',
    'className="p-4 border-t border-gray-200 bg-gray-50"': 'className="prompt-card-body"',
    'className="mt-2 text-xs text-gray-500"': 'className="prompt-updated-at"',
    'className="bg-orange-50 border border-orange-200 rounded-lg p-3 mb-3 text-xs text-orange-800"': 'className="template-note"',
    'className="p-4 rounded-xl border border-dashed border-gray-300 bg-gray-50 text-gray-500 text-sm text-center"': 'className="list-loading"',
    'className="p-4 rounded-xl border border-dashed border-gray-300 bg-gray-50 text-gray-500 text-sm text-center"': 'className="empty-list-message"',
}

# 3. Reverse replacements for AnalyticsDashboard
replacements_analytics = {
    'className="p-4 md:p-6 w-full flex flex-col gap-4 animate-[fade-in_260ms_ease]"': 'className="analytics-dashboard"',
    'className="flex flex-col md:flex-row justify-between items-start md:items-center gap-3 border border-gray-200 rounded-xl p-4 bg-white shadow-sm"': 'className="dashboard-header"',
    'className="flex gap-2 items-center flex-wrap justify-end"': 'className="controls"',
    'className="flex gap-1 bg-gray-50 rounded-lg p-1 border border-gray-200"': 'className="view-tabs"',
    'className="px-3 py-1.5 rounded-md text-gray-500 font-semibold text-xs transition hover:text-gray-900 hover:bg-gray-100"': 'className="tab-btn"',
    'className="px-3 py-1.5 rounded-md bg-blue-600 text-white font-semibold text-xs shadow-sm"': 'className="tab-btn active"',
    'className="bg-white border border-gray-200 rounded-2xl p-5 mb-2 shadow-sm"': 'className="section"',
    'className="grid grid-cols-[repeat(auto-fit,minmax(190px,1fr))] gap-4 mb-4"': 'className="stat-grid"',
    'className="text-white p-5 py-6 rounded-xl shadow-[0_4px_12px_rgba(0,0,0,0.1)] transition hover:-translate-y-1 hover:shadow-lg bg-gradient-to-br from-blue-500 to-blue-700"': 'className="stat-card"',
    'className="text-xs font-bold uppercase tracking-wider opacity-90 mb-2"': 'className="stat-title"',
    'className="text-3xl font-extrabold leading-none m-0"': 'className="stat-value"',
    'className="text-sm opacity-90 ml-1 font-normal"': 'className="stat-unit"',
    'className="text-xs mt-2 opacity-90"': 'className="stat-subtitle"',
    'className="mt-3 overflow-x-auto border border-gray-200 rounded-xl bg-white"': 'className="client-stats-table"',
    'className="cursor-pointer hover:bg-gray-50 transition"': 'className="client-stats-table clickable"',
    'className="px-2 py-1 rounded-full font-bold text-xs"': 'className="error-rate"',
    'className="px-2 py-1 rounded-full font-bold text-xs bg-green-100 text-green-800"': 'className="error-rate normal"',
    'className="px-2 py-1 rounded-full font-bold text-xs bg-red-100 text-red-800"': 'className="error-rate high"',
    'className="grid grid-cols-[repeat(auto-fit,minmax(260px,1fr))] gap-3 mt-3"': 'className="breakdown-grid"',
    'className="bg-white border border-gray-200 rounded-xl p-4 shadow-sm"': 'className="breakdown-card"',
    'className="px-2 py-1 rounded-full font-bold font-mono text-xs"': 'className="status-code"',
    'className="bg-green-100 text-green-800"': 'className="status-2xx"',
    'className="bg-gray-200 text-gray-800"': 'className="status-3xx"',
    'className="bg-orange-100 text-orange-800"': 'className="status-4xx"',
    'className="bg-red-100 text-red-800"': 'className="status-5xx"',
    'className="border-l-4 border-l-blue-400"': 'className="client-section"',
    'className="flex justify-between items-center mb-3 border-b border-gray-100 pb-3"': 'className="modal-header"',
    'className="w-8 h-8 rounded-lg border border-gray-200 bg-white text-gray-500 text-xl flex items-center justify-center hover:border-gray-400 hover:text-gray-800 transition"': 'className="close-btn"',
    'className="overflow-x-auto border border-gray-200 rounded-xl bg-white shadow-sm"': 'className="error-logs-table"',
    'className="text-red-700 max-w-[340px] break-words"': 'className="error-msg"',
    'className="text-center text-gray-600 p-6 text-sm"': 'className="empty-message"',
    'className="text-blue-700 font-mono text-xs flex-1 break-all"': 'className="endpoint"',
    'className="font-bold text-white bg-blue-600 px-3 py-1 rounded-full text-xs min-w-[38px] text-center"': 'className="count"',
    'className="bg-white border border-gray-200 rounded-2xl p-5 w-full max-w-5xl shadow-xl max-h-[86vh] overflow-y-auto"': 'className="modal-content error-logs-modal"',
    'className="p-6 w-full flex justify-center items-center h-full text-gray-500"': 'className="analytics-dashboard loading"',
}

# 4. Reverse replacements for Others
replacements_others = {
    'className="flex justify-center items-center min-h-screen bg-gray-50"': 'className="login-container"',
    'className="bg-white border border-gray-200 backdrop-blur-md p-8 rounded-2xl shadow-lg w-full max-w-md"': 'className="login-card"',
    'className="text-center text-gray-500 mb-6 text-sm"': 'className="subtitle"',
    'className="flex flex-col gap-4"': 'className="login-form"',
    'className="p-3 bg-red-50 text-red-700 rounded-lg text-sm text-center border border-red-200"': 'className="login-error"',
    'className="p-3 bg-blue-600 text-white border-0 rounded-xl text-sm font-bold cursor-pointer transition-all hover:-translate-y-px hover:shadow-md disabled:bg-gray-400 disabled:cursor-not-allowed"': 'className="login-btn"',
    '<h1 className="text-center m-0 mb-2 text-gray-900 text-3xl font-bold">AI Console</h1>': '<h1>AI Console</h1>',
    'className="my-3"': 'className="document-upload"',
    'className="flex items-center justify-center gap-2 w-full p-3 bg-white border border-dashed border-gray-300 rounded-xl text-gray-600 text-sm font-semibold cursor-pointer transition-colors hover:bg-gray-50 hover:border-gray-400 disabled:opacity-70 disabled:cursor-not-allowed"': 'className="upload-btn"',
    'className="relative mt-auto pt-4 border-t border-gray-200"': 'className="sidebar-user-profile"',
    'className="flex items-center w-full gap-3 p-2 bg-transparent border-0 rounded-xl cursor-pointer text-left transition hover:bg-gray-100"': 'className="profile-button"',
    'className="w-10 h-10 rounded-full bg-blue-600 text-white flex justify-center items-center font-bold text-sm shadow-sm shrink-0"': 'className="profile-avatar"',
    'className="flex flex-col flex-1 min-w-0"': 'className="profile-content"',
    'className="text-sm font-bold text-gray-800 truncate"': 'className="profile-name"',
    'className="text-xs text-gray-500 capitalize truncate"': 'className="profile-type"',
    'className={`ml-auto text-gray-400 transition-transform duration-200 ': 'className={`profile-chevron ',
    "${isOpen ? 'rotate-180' : ''}`": "${isOpen ? 'open' : ''}`",
    'className="absolute bottom-full left-0 mb-2 w-full bg-white border border-gray-200 rounded-xl shadow-lg p-2 z-50 animate-[fade-in_200ms_ease]"': 'className="profile-menu"',
    'className="flex items-center gap-3 p-3 mb-1"': 'className="profile-menu-header"',
    'className="w-10 h-10 rounded-full bg-blue-600 text-white flex justify-center items-center font-bold text-sm shadow-sm shrink-0"': 'className="menu-user-avatar"',
    'className="flex flex-col min-w-0"': 'className="menu-user-info"',
    'className="text-sm font-bold text-gray-900 truncate"': 'className="menu-user-name"',
    'className="text-xs text-gray-500 truncate"': 'className="menu-user-email"',
    'className="h-px bg-gray-200 my-1 mx-1"': 'className="profile-menu-divider"',
    'className="flex items-center gap-3 w-full p-2.5 rounded-lg border-none bg-transparent text-gray-700 cursor-pointer transition hover:bg-gray-100 text-sm font-medium"': 'className="profile-menu-item"',
    'className="flex items-center gap-3 w-full p-2.5 rounded-lg border-none bg-transparent text-red-600 cursor-pointer transition hover:bg-red-50 text-sm font-medium"': 'className="profile-menu-item logout-item"',
    'className="text-lg opacity-80"': 'className="menu-icon"',
    'className="relative inline-block"': 'className="user-profile-container"',
    'className="flex items-center gap-2 border-0 bg-transparent cursor-pointer p-1.5 rounded-full transition hover:bg-gray-100"': 'className="user-profile-btn"',
    'className="w-8 h-8 rounded-full bg-blue-600 text-white flex justify-center items-center font-bold text-sm shadow-sm"': 'className="user-avatar"',
    'className="hidden sm:flex flex-col text-left"': 'className="user-profile-info"',
    'className="text-xs font-bold text-gray-800"': 'className="user-name"',
    'className="text-[10px] text-gray-500 leading-tight capitalize"': 'className="user-type"',
    'className="absolute top-[120%] right-0 min-w-[220px] bg-white border border-gray-200 rounded-xl p-2 shadow-lg z-50 animate-[fade-in_200ms_ease]"': 'className="user-menu"',
    'className="p-3 border-b border-gray-100 mb-1"': 'className="user-menu-header"',
    'className="h-px bg-gray-100 my-1"': 'className="user-menu-divider"',
    'className="flex items-center w-full gap-2 px-3 py-2 text-sm text-gray-700 hover:bg-gray-50 rounded-lg cursor-pointer bg-transparent border-0 font-medium transition"': 'className="user-menu-item"',
    'className="flex items-center w-full gap-2 px-3 py-2 text-sm text-red-600 hover:bg-red-50 rounded-lg cursor-pointer bg-transparent border-0 font-medium transition"': 'className="user-menu-item logout-item"',
}

# Merge all
all_replacements = {}
all_replacements.update(replacements_app)
all_replacements.update(replacements_admin)
all_replacements.update(replacements_analytics)
all_replacements.update(replacements_others)

for filepath in files:
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()

    # Revert programmatic fixes first
    content = content.replace('<textarea className="border border-gray-300 rounded-lg p-3 text-base resize-none min-h-[42px] max-h-[140px] overflow-y-auto bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-all w-full"', '<textarea')
    content = content.replace('<button type="submit" className="min-w-[100px] px-4 py-3 bg-blue-600 text-white rounded-lg font-bold text-sm hover:bg-blue-700 transition duration-200 disabled:bg-gray-400 disabled:cursor-not-allowed"', '<button type="submit"')
    content = content.replace('<label className="font-semibold mb-2 text-gray-700 text-sm">', '<label>')
    content = content.replace('<input type="text" className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full"', '<input type="text"')
    content = content.replace('<input\n              type="text"\n              className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full"', '<input\n              type="text"')
    content = content.replace('<input type="email" className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full"', '<input type="email"')
    content = content.replace('<input\n              type="email"\n              className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full"', '<input\n              type="email"')
    content = content.replace('<input type="password" className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full"', '<input type="password"')
    content = content.replace('<select\n              className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full"\n              value=', '<select\n              value=')
    content = content.replace('<select className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full" value=', '<select value=')
    content = content.replace('<th className="px-4 py-3 bg-gray-100 text-gray-800 font-bold text-sm border-b border-gray-200">', '<th>')
    content = content.replace('<td className="px-4 py-3 text-sm text-gray-600 border-b border-gray-200">', '<td>')
    content = content.replace('<select className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition text-sm" value=', '<select value=')
    content = content.replace('<select\n              className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition text-sm"\n              value=', '<select\n              value=')
    content = content.replace('<table className="w-full min-w-[760px] border-collapse text-sm text-gray-800">', '<table>')
    content = content.replace('<thead className="bg-gray-50 border-b border-gray-200">', '<thead>')
    content = content.replace('<th className="px-4 py-3 text-left font-bold text-gray-800 border-b border-gray-200">', '<th>')
    content = content.replace('<td className="px-4 py-3 text-left border-b border-gray-200">', '<td>')

    # Apply all general dictionary reverts
    for new_text, old_text in all_replacements.items():
        content = content.replace(new_text, old_text)

    # Re-insert CSS imports if they were removed
    filename = os.path.basename(filepath)
    if filename in imports_to_add:
        # insert right after the last import
        import_stmt = imports_to_add[filename]
        if import_stmt.strip() not in content:
            # find last import
            last_import = content.rfind('import ')
            if last_import != -1:
                end_of_line = content.find('\\n', last_import)
                if end_of_line == -1: end_of_line = content.find('\\n', last_import)
                if end_of_line != -1:
                    content = content[:end_of_line+1] + import_stmt + content[end_of_line+1:]
                else:
                    lines = content.split('\\n')
                    last_imp_idx = 0
                    for i, l in enumerate(lines):
                        if l.startswith('import '): last_imp_idx = i
                    lines.insert(last_imp_idx + 1, import_stmt.strip())
                    content = '\\n'.join(lines)
            else:
                content = import_stmt + content

    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(content)

print(f"Reverted all files.")
