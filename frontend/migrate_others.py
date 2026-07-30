import glob

replacements = {
    # LoginPage
    'className="login-container"': 'className="flex justify-center items-center min-h-screen bg-gray-50"',
    'className="login-card"': 'className="bg-white border border-gray-200 backdrop-blur-md p-8 rounded-2xl shadow-lg w-full max-w-md"',
    'className="subtitle"': 'className="text-center text-gray-500 mb-6 text-sm"',
    'className="login-form"': 'className="flex flex-col gap-4"',
    'className="login-error"': 'className="p-3 bg-red-50 text-red-700 rounded-lg text-sm text-center border border-red-200"',
    'className="login-btn"': 'className="p-3 bg-blue-600 text-white border-0 rounded-xl text-sm font-bold cursor-pointer transition-all hover:-translate-y-px hover:shadow-md disabled:bg-gray-400 disabled:cursor-not-allowed"',
    '<h1>AI Console</h1>': '<h1 className="text-center m-0 mb-2 text-gray-900 text-3xl font-bold">AI Console</h1>',
    
    # DocumentUpload
    'className="document-upload"': 'className="my-3"',
    'className="upload-btn"': 'className="flex items-center justify-center gap-2 w-full p-3 bg-white border border-dashed border-gray-300 rounded-xl text-gray-600 text-sm font-semibold cursor-pointer transition-colors hover:bg-gray-50 hover:border-gray-400 disabled:opacity-70 disabled:cursor-not-allowed"',
    
    # SidebarUserProfile
    'className="sidebar-user-profile"': 'className="relative mt-auto pt-4 border-t border-gray-200"',
    'className="profile-button"': 'className="flex items-center w-full gap-3 p-2 bg-transparent border-0 rounded-xl cursor-pointer text-left transition hover:bg-gray-100"',
    'className="profile-avatar"': 'className="w-10 h-10 rounded-full bg-blue-600 text-white flex justify-center items-center font-bold text-sm shadow-sm shrink-0"',
    'className="profile-content"': 'className="flex flex-col flex-1 min-w-0"',
    'className="profile-name"': 'className="text-sm font-bold text-gray-800 truncate"',
    'className="profile-type"': 'className="text-xs text-gray-500 capitalize truncate"',
    'className={`profile-chevron ': 'className={`ml-auto text-gray-400 transition-transform duration-200 ',
    "${isOpen ? 'open' : ''}`": "${isOpen ? 'rotate-180' : ''}`",
    'className="profile-menu"': 'className="absolute bottom-full left-0 mb-2 w-full bg-white border border-gray-200 rounded-xl shadow-lg p-2 z-50 animate-[fade-in_200ms_ease]"',
    'className="profile-menu-header"': 'className="flex items-center gap-3 p-3 mb-1"',
    'className="menu-user-avatar"': 'className="w-10 h-10 rounded-full bg-blue-600 text-white flex justify-center items-center font-bold text-sm shadow-sm shrink-0"',
    'className="menu-user-info"': 'className="flex flex-col min-w-0"',
    'className="menu-user-name"': 'className="text-sm font-bold text-gray-900 truncate"',
    'className="menu-user-email"': 'className="text-xs text-gray-500 truncate"',
    'className="profile-menu-divider"': 'className="h-px bg-gray-200 my-1 mx-1"',
    'className="profile-menu-item"': 'className="flex items-center gap-3 w-full p-2.5 rounded-lg border-none bg-transparent text-gray-700 cursor-pointer transition hover:bg-gray-100 text-sm font-medium"',
    'className="profile-menu-item logout-item"': 'className="flex items-center gap-3 w-full p-2.5 rounded-lg border-none bg-transparent text-red-600 cursor-pointer transition hover:bg-red-50 text-sm font-medium"',
    'className="menu-icon"': 'className="text-lg opacity-80"',
    
    # UserProfile (if any)
    'className="user-profile-container"': 'className="relative inline-block"',
    'className="user-profile-btn"': 'className="flex items-center gap-2 border-0 bg-transparent cursor-pointer p-1.5 rounded-full transition hover:bg-gray-100"',
    'className="user-avatar"': 'className="w-8 h-8 rounded-full bg-blue-600 text-white flex justify-center items-center font-bold text-sm shadow-sm"',
    'className="user-profile-info"': 'className="hidden sm:flex flex-col text-left"',
    'className="user-name"': 'className="text-xs font-bold text-gray-800"',
    'className="user-type"': 'className="text-[10px] text-gray-500 leading-tight capitalize"',
    'className="user-menu"': 'className="absolute top-[120%] right-0 min-w-[220px] bg-white border border-gray-200 rounded-xl p-2 shadow-lg z-50 animate-[fade-in_200ms_ease]"',
    'className="user-menu-header"': 'className="p-3 border-b border-gray-100 mb-1"',
    'className="user-menu-divider"': 'className="h-px bg-gray-100 my-1"',
    'className="user-menu-item"': 'className="flex items-center w-full gap-2 px-3 py-2 text-sm text-gray-700 hover:bg-gray-50 rounded-lg cursor-pointer bg-transparent border-0 font-medium transition"',
    'className="user-menu-item logout-item"': 'className="flex items-center w-full gap-2 px-3 py-2 text-sm text-red-600 hover:bg-red-50 rounded-lg cursor-pointer bg-transparent border-0 font-medium transition"',
}

files = glob.glob('src/**/*.jsx', recursive=True)

for filepath in files:
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()

    for old, new in replacements.items():
        content = content.replace(old, new)

    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(content)

print("Updated remaining components.")
