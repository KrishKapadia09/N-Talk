import glob

replacements = {
    'className="admin-panel"': 'className="p-4 md:p-6 w-full flex flex-col gap-4"',
    'className="admin-panel loading"': 'className="p-4 md:p-6 w-full flex justify-center items-center text-gray-500 h-full"',
    'className="admin-header"': 'className="flex flex-col md:flex-row justify-between items-start md:items-center p-4 rounded-xl border border-gray-200 bg-white shadow-sm mb-4 gap-3"',
    'className="form-container"': 'className="bg-white border border-gray-200 rounded-2xl p-5 md:p-6 mb-4 shadow-sm"',
    'className="create-form"': 'className="bg-white border border-gray-200 rounded-2xl p-5 md:p-6 mb-4 shadow-sm"',
    'className="edit-form"': 'className="bg-white border border-gray-200 rounded-2xl p-5 md:p-6 mb-4 shadow-sm"',
    'className="form-grid"': 'className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4"',
    'className="form-group"': 'className="flex flex-col mb-1"',
    'className="form-group full-width"': 'className="flex flex-col col-span-1 md:col-span-2 mb-1"',
    'className="form-input"': 'className="px-3 py-2 border border-gray-300 rounded-lg text-sm bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition"',
    'className="inline-checkbox-group"': 'className="flex items-center gap-3 mt-1"',
    'className="field-note"': 'className="mt-1 text-xs text-gray-500"',
    'className="form-actions"': 'className="flex flex-wrap gap-3 justify-end mt-4"',
    
    'className="clients-grid"': 'className="grid grid-cols-[repeat(auto-fill,minmax(300px,1fr))] gap-4"',
    'className="client-card"': 'className="bg-white border border-gray-200 rounded-2xl p-5 shadow-sm hover:-translate-y-1 hover:shadow-md transition-all duration-200"',
    'className="client-card inactive-card"': 'className="bg-gray-50 border border-gray-200 rounded-2xl p-5 shadow-sm opacity-75"',
    'className="client-header"': 'className="flex justify-between items-start mb-3 border-b border-gray-100 pb-3 gap-3"',
    'className="client-details"': 'className="mb-4 text-sm text-gray-600 flex flex-col gap-2"',
    'className="client-actions"': 'className="flex flex-wrap gap-2"',
    
    'className="btn btn-primary"': 'className="px-4 py-2 bg-blue-600 text-white rounded-lg font-semibold hover:bg-blue-700 transition shadow-sm"',
    'className="btn btn-secondary"': 'className="px-4 py-2 bg-white text-gray-700 border border-gray-300 rounded-lg font-semibold hover:bg-gray-100 transition"',
    'className="btn btn-warning"': 'className="px-4 py-2 bg-orange-50 text-orange-800 border border-orange-200 rounded-lg font-semibold hover:bg-orange-100 transition"',
    'className="btn btn-danger"': 'className="px-4 py-2 bg-red-50 text-red-700 border border-red-200 rounded-lg font-semibold hover:bg-red-100 transition"',
    'className="btn btn-info"': 'className="px-4 py-2 bg-teal-50 text-teal-800 border border-teal-200 rounded-lg font-semibold hover:bg-teal-100 transition"',
    'className="btn btn-small"': 'className="px-3 py-1.5 text-xs bg-white text-gray-700 border border-gray-300 rounded-lg font-semibold hover:bg-gray-100 transition"',
    'className="btn-small btn-danger"': 'className="px-3 py-1.5 text-xs bg-red-50 text-red-700 border border-red-200 rounded-lg font-semibold hover:bg-red-100 transition"',
    'className="btn-copy"': 'className="px-3 py-1.5 text-xs bg-white text-gray-700 border border-gray-300 rounded-lg font-semibold hover:bg-gray-100 transition"',
    
    'className="error-message"': 'className="px-4 py-3 rounded-lg mb-3 text-sm bg-red-50 text-red-700 border border-red-200"',
    'className="success-message"': 'className="px-4 py-3 rounded-lg mb-3 text-sm bg-green-50 text-green-700 border border-green-200"',
    
    'className="modal-overlay"': 'className="fixed inset-0 bg-black/50 flex justify-center items-center z-50 p-4 transition-opacity"',
    'className="password-modal"': 'className="fixed inset-0 bg-black/50 flex justify-center items-center z-50 p-4"',
    'className="modal-content"': 'className="bg-white border border-gray-200 rounded-2xl p-6 w-full max-w-lg shadow-xl animate-[modalIn_200ms_ease]"',
    'className="password-modal-content"': 'className="bg-white border border-gray-200 rounded-2xl p-6 w-full max-w-md shadow-xl"',
    'className="token-display"': 'className="bg-gray-50 border border-gray-200 rounded-lg p-3 my-4 flex items-center justify-between gap-3"',
    'className="password-display"': 'className="bg-gray-50 border border-gray-200 rounded-lg p-3 my-4 flex items-center justify-between gap-3"',
    'className="warning"': 'className="bg-orange-50 text-orange-800 border border-orange-200 p-3 rounded-lg text-xs my-3"',
    'className="modal-actions"': 'className="flex flex-wrap gap-3 justify-end mt-4"',
    
    'className="prompt-modal"': 'className="flex flex-col bg-white rounded-2xl border border-gray-200 w-full max-w-4xl max-h-[85vh] p-6 shadow-xl relative"',
    'className="prompt-description"': 'className="text-sm text-gray-600 mb-3"',
    'className="prompt-display"': 'className="flex-1 overflow-y-auto bg-gray-50 border border-gray-200 rounded-xl p-4 my-3 min-h-[260px]"',
    
    'className="table-container"': 'className="bg-white rounded-xl overflow-x-auto border border-gray-200 shadow-sm mt-4"',
    'className="data-table"': 'className="w-full min-w-[800px] border-collapse text-left"',
    'className="inactive"': 'className="opacity-60 bg-gray-50"',
    'className="actions"': 'className="flex gap-2 flex-wrap"',
    
    'className="badge badge-admin"': 'className="inline-block px-3 py-1 rounded-full text-xs font-bold uppercase bg-orange-100 text-orange-800"',
    'className="badge badge-user"': 'className="inline-block px-3 py-1 rounded-full text-xs font-bold uppercase bg-teal-100 text-teal-800"',
    'className="status active"': 'className="inline-block px-3 py-1 rounded-full text-xs font-bold uppercase bg-green-100 text-green-800"',
    'className="status inactive"': 'className="inline-block px-3 py-1 rounded-full text-xs font-bold uppercase bg-red-100 text-red-800"',
    
    'className="prompt-tabs"': 'className="flex flex-wrap gap-2 mb-4 border-b border-gray-200 pb-2"',
    'className="prompt-tab-btn"': 'className="px-4 py-2 border border-transparent rounded-lg bg-transparent text-gray-600 text-sm font-semibold hover:bg-gray-100 transition"',
    'className="prompt-tab-btn active"': 'className="px-4 py-2 border border-blue-200 rounded-lg bg-blue-600 text-white text-sm font-semibold shadow-sm"',
    'className="prompt-toolbar"': 'className="flex flex-col md:flex-row justify-between items-start md:items-center gap-3 mb-4"',
    'className="prompt-toolbar-copy"': 'className="text-gray-600 text-sm"',
    'className="prompt-list"': 'className="flex flex-col gap-3"',
    'className="prompt-card"': 'className="border border-gray-200 rounded-xl bg-white overflow-hidden shadow-sm hover:border-gray-300 transition-colors duration-200"',
    'className="prompt-card-head"': 'className="flex flex-col md:flex-row justify-between md:items-center gap-3 p-4 cursor-pointer hover:bg-gray-50 transition"',
    'className="prompt-title-wrap"': 'className="flex items-center gap-3 flex-wrap"',
    'className="prompt-type-pill"': 'className="text-xs font-bold uppercase tracking-wider text-orange-800 bg-orange-100 px-3 py-1 rounded-full"',
    'className="prompt-title-text"': 'className="text-sm font-bold text-gray-800"',
    'className="prompt-actions"': 'className="flex items-center gap-2 mt-2 md:mt-0"',
    'className="prompt-expand-btn"': 'className="w-8 h-8 flex items-center justify-center border border-gray-300 rounded-lg bg-white text-gray-600 hover:bg-gray-50 transition"',
    'className="prompt-card-body"': 'className="p-4 border-t border-gray-200 bg-gray-50"',
    'className="prompt-updated-at"': 'className="mt-2 text-xs text-gray-500"',
    'className="template-note"': 'className="bg-orange-50 border border-orange-200 rounded-lg p-3 mb-3 text-xs text-orange-800"',
    
    'className="list-loading"': 'className="p-4 rounded-xl border border-dashed border-gray-300 bg-gray-50 text-gray-500 text-sm text-center"',
    'className="empty-list-message"': 'className="p-4 rounded-xl border border-dashed border-gray-300 bg-gray-50 text-gray-500 text-sm text-center"',
}

files = glob.glob('src/**/*.jsx', recursive=True)

# Additional programmatic fixes for inputs and tables
for filepath in files:
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()

    # Remove css imports
    content = content.replace("import '../styles/AdminPanel.css'", '')
    content = content.replace("import '../styles/AnalyticsDashboard.css'", '')
    content = content.replace("import './App.css'", '')
    content = content.replace("import '../App.css'", '')
    content = content.replace("import './ThemeToggle.css'", '')
    content = content.replace("import './index.css'", '')

    for old, new in replacements.items():
        content = content.replace(old, new)

    # Some missed elements:
    content = content.replace('<label>', '<label className="font-semibold mb-2 text-gray-700 text-sm">')
    content = content.replace('<input type="text"', '<input type="text" className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full"')
    content = content.replace('<input\n              type="text"', '<input\n              type="text"\n              className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full"')
    content = content.replace('<input type="email"', '<input type="email" className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full"')
    content = content.replace('<input\n              type="email"', '<input\n              type="email"\n              className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full"')
    content = content.replace('<input type="password"', '<input type="password" className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full"')
    content = content.replace('<select\n              value=', '<select\n              className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full"\n              value=')
    content = content.replace('<select value=', '<select className="px-3 py-2 border border-gray-300 rounded-lg bg-white text-gray-800 focus:outline-none focus:ring-2 focus:ring-blue-500 transition w-full" value=')
    
    # Table headers and cells
    content = content.replace('<th>', '<th className="px-4 py-3 bg-gray-100 text-gray-800 font-bold text-sm border-b border-gray-200">')
    content = content.replace('<td>', '<td className="px-4 py-3 text-sm text-gray-600 border-b border-gray-200">')
    
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(content)

print(f"Updated all files.")
