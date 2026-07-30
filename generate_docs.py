import os

def generate_markdown():
    root_dir = r"D:\Coding\Backup new\chatbot"
    output_file = os.path.join(root_dir, "project_codebase.md")
    
    ignore_dirs = {'.git', 'node_modules', '__pycache__', 'venv', '.venv', 'env', '.pytest_cache', 'dist', 'build', '.next'}
    ignore_files = {'package-lock.json', 'yarn.lock', 'generate_docs.py', 'project_codebase.md', '.DS_Store'}
    ignore_exts = {'.png', '.jpg', '.jpeg', '.gif', '.ico', '.svg', '.pyc', '.pyo', '.pyd', '.dll', '.exe', '.db', '.sqlite3', '.pdf', '.woff', '.woff2', '.ttf', '.eot'}
    
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write("# Project Codebase\n\n")
        f.write("## File Structure\n\n```text\n")
        
        # Write directory tree
        for root, dirs, files in os.walk(root_dir):
            dirs[:] = [d for d in dirs if d not in ignore_dirs]
            level = root.replace(root_dir, '').count(os.sep)
            indent = ' ' * 4 * (level)
            folder_name = os.path.basename(root)
            if not folder_name:
                folder_name = "chatbot"
            f.write(f"{indent}{folder_name}/\n")
            subindent = ' ' * 4 * (level + 1)
            for file in files:
                if file not in ignore_files and not file.startswith('.env') and not any(file.endswith(ext) for ext in ignore_exts):
                    f.write(f"{subindent}{file}\n")
                    
        f.write("```\n\n## File Contents\n\n")
        
        # Write file contents
        for root, dirs, files in os.walk(root_dir):
            dirs[:] = [d for d in dirs if d not in ignore_dirs]
            for file in files:
                if file not in ignore_files and not file.startswith('.env') and not any(file.endswith(ext) for ext in ignore_exts):
                    file_path = os.path.join(root, file)
                    rel_path = os.path.relpath(file_path, root_dir)
                    f.write(f"### `{rel_path}`\n\n")
                    
                    # Try to guess language
                    ext = os.path.splitext(file)[1].lower()
                    lang = ""
                    if ext == '.py': lang = "python"
                    elif ext in ['.js', '.jsx']: lang = "javascript"
                    elif ext in ['.ts', '.tsx']: lang = "typescript"
                    elif ext == '.html': lang = "html"
                    elif ext == '.css': lang = "css"
                    elif ext == '.json': lang = "json"
                    elif ext == '.md': lang = "markdown"
                    elif ext == '.sh': lang = "bash"
                    elif ext == '.yml' or ext == '.yaml': lang = "yaml"
                    
                    f.write(f"```{lang}\n")
                    try:
                        with open(file_path, 'r', encoding='utf-8') as code_file:
                            content = code_file.read()
                            f.write(content)
                    except Exception as e:
                        f.write(f"Error reading file: {e}\n")
                    f.write("\n```\n\n")

if __name__ == "__main__":
    generate_markdown()
