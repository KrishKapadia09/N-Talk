import os, re
import glob

replacements = {
    'className="app-shell"': 'className="flex flex-col h-screen relative bg-gray-50 text-gray-900"',
    'className="view-loader"': 'className="flex items-center justify-center h-full text-gray-500"',
    'className="loading-spinner"': 'className="px-4 py-2 border border-gray-300 rounded-lg bg-white shadow-sm text-sm loading-spinner"',
    'className="app-shell loading-screen"': 'className="flex justify-center items-center h-screen bg-gray-50 loading-screen"',
    'className="app-header"': 'className="flex justify-between items-center gap-4 px-6 py-4 border-b border-gray-200 bg-white shadow-md z-50"',
    'className="header-left"': 'className="flex items-center gap-4"',
    'className="brand-subtitle"': 'className="text-xs text-gray-500 max-w-md hidden sm:block"',
    'className="sidebar-toggle"': 'className="hidden p-2 border border-gray-200 rounded text-gray-700 bg-white"',
    'className="header-right"': 'className="flex gap-2 items-center flex-wrap justify-end"',
    'nav-btn': 'px-4 py-2 text-sm font-semibold rounded-lg hover:bg-gray-100 text-gray-700 transition-all',
    'nav-btn active': 'px-4 py-2 text-sm font-semibold rounded-lg bg-blue-600 text-white shadow-sm',
    'className="view-container view-animate"': 'className="flex-1 overflow-y-auto flex flex-col bg-transparent w-full transition-all duration-200"',
    'className="chat-view-container view-animate ': 'className="flex flex-1 h-full overflow-hidden relative transition-all duration-200 ',
    'sidebar ': 'w-72 h-full bg-white border-r border-gray-200 p-4 flex flex-col gap-4 overflow-y-auto shadow-sm shrink-0 ',
    'sidebar-closed"': 'hidden lg:flex"',
    'sidebar-open"': 'flex"',
    'className="sidebar-backdrop"': 'className="fixed inset-0 bg-black/50 z-40 lg:hidden"',
    'className="mode-switch"': 'className="grid gap-2 mb-2"',
    'mode-btn': 'p-3 rounded-lg border border-transparent bg-gray-50 text-left text-sm font-semibold text-gray-700 transition-all hover:bg-gray-100 hover:border-gray-300',
    'mode-btn active': 'p-3 rounded-lg border border-blue-200 bg-blue-50 text-left text-sm font-semibold text-blue-800 shadow-sm',
    'className="section-title"': 'className="text-xs uppercase tracking-wider text-gray-500 font-bold mb-2"',
    'className="history"': 'className="flex flex-col gap-2 min-h-0"',
    'className="history-list"': 'className="bg-gray-50 border border-gray-200 rounded-xl p-2 max-h-[40vh] overflow-y-auto"',
    'className="history-empty"': 'className="text-gray-500 text-sm p-2"',
    'className={`history-item ': 'className={`relative text-left border border-gray-200 rounded-lg bg-white p-3 mb-1 cursor-pointer transition-all hover:-translate-y-px hover:shadow-md hover:border-gray-300 group ',
    "${s.id === activeSessionId ? 'active' : ''}`": "${s.id === activeSessionId ? '!border-blue-300 !bg-blue-50' : ''}`",
    'className="history-title"': 'className="text-sm font-bold text-gray-900"',
    'className="history-meta"': 'className="text-xs text-gray-500 mt-1"',
    'className="history-delete-btn"': 'className="absolute top-2 right-2 w-7 h-7 flex items-center justify-center rounded-md text-red-600 text-lg font-bold opacity-0 transition-opacity group-hover:opacity-100 hover:bg-red-50 hover:border-red-200 border border-transparent"',
    'className="documents-list"': 'className="py-3 border-t border-gray-200 max-h-56 overflow-y-auto"',
    'className="docs-items"': 'className="flex flex-col gap-2"',
    'className="doc-item"': 'className="p-3 bg-white rounded-lg border border-gray-200 border-l-4 border-l-blue-500"',
    'className="doc-header"': 'className="flex justify-between gap-2"',
    'className="doc-name"': 'className="text-sm font-semibold text-gray-800 break-words"',
    'className="doc-delete-btn"': 'className="border border-red-300 bg-white text-red-600 rounded-md px-2 py-1 text-xs cursor-pointer hover:bg-red-50 hover:border-red-400 font-medium"',
    'className="doc-chunks"': 'className="text-xs text-gray-500 mt-1"',
    'className="main"': 'className="flex-1 flex flex-col overflow-hidden h-full min-w-0 bg-gray-50"',
    'className="chat-status-bar"': 'className="flex gap-2 items-center px-6 pt-4 pb-2 flex-wrap"',
    'className="status-pill"': 'className="text-xs font-bold tracking-wide uppercase px-3 py-1.5 rounded-full border border-blue-200 bg-blue-100 text-blue-800"',
    'className="status-pill secondary"': 'className="text-xs font-bold tracking-wide uppercase px-3 py-1.5 rounded-full border border-gray-200 bg-white text-gray-500"',
    'className="content"': 'className="flex-1 min-h-0 overflow-y-auto px-6 py-4 flex flex-col"',
    'className="chat-area"': 'className="flex flex-col gap-4 flex-1 pb-4"',
    'className={`message-entry ': 'className={`opacity-100 transition-all ',
    "${shouldAnimate ? 'is-new' : ''}": "${shouldAnimate ? 'animate-pulse' : ''}",
    'className="chat-row right"': 'className="flex w-full justify-end"',
    'className="chat-bubble bubble-user"': 'className="max-w-[80%] p-4 rounded-xl border border-transparent bg-blue-600 text-white shadow-sm break-words text-base"',
    'className="bubble-text"': 'className="whitespace-pre-wrap"',
    'className="assistant-row"': 'className="flex justify-center w-full"',
    'className="assistant-panel"': 'className="w-full max-w-5xl bg-white border border-gray-200 rounded-xl p-4 md:p-6 shadow-md text-gray-800 leading-relaxed"',
    'className="markdown-loading"': 'className="text-gray-500 italic text-sm"',
    'className="panel-title"': 'className="text-sm font-semibold text-gray-500 mb-2 border-b border-gray-100 pb-1"',
    'className="sources"': 'className="text-xs text-gray-600 mt-4 bg-gray-50 p-2 rounded"',
    'className="confidence"': 'className="text-xs text-green-600 mt-1"',
    'className="ghost-btn"': 'className="my-2 bg-white border border-gray-300 px-3 py-2 rounded-lg cursor-pointer font-semibold text-gray-700 hover:bg-gray-50 transition-colors"',
    'className="table-container"': 'className="block overflow-auto mt-2 max-h-96 border border-gray-200 rounded-xl bg-white shadow-sm"',
    'className="input-bar"': 'className="grid grid-cols-[1fr_auto] gap-3 px-6 py-4 border-t border-gray-200 bg-white w-full shadow-lg items-center"',
    'className="system-message"': 'className="text-center text-xs text-gray-500 my-2 px-4 py-1 bg-gray-100 rounded-full mx-auto w-fit"',
    'className="empty-state"': 'className="flex items-center justify-center flex-1 text-gray-500 text-base border border-dashed border-gray-300 rounded-xl bg-gray-50 p-6 m-4 text-center"',
}

files = glob.glob('src/**/*.jsx', recursive=True)
files = [f for f in files if "App.jsx" in f]

for filepath in files:
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()

    # Generic replaces based on strings
    for old, new in replacements.items():
        content = content.replace(old, new)
        
    # App.jsx specific textarea and button since they don't have className
    content = content.replace('<textarea', '<textarea className="border border-gray-300 rounded-lg p-3 text-base resize-none min-h-[42px] max-h-[140px] overflow-y-auto bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-all w-full"')
    content = content.replace('<button type="submit"', '<button type="submit" className="min-w-[100px] px-4 py-3 bg-blue-600 text-white rounded-lg font-bold text-sm hover:bg-blue-700 transition duration-200 disabled:bg-gray-400 disabled:cursor-not-allowed"')

    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(content)

print(f"Updated App.jsx")
