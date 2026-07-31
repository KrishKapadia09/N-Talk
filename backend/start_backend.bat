@echo off
setlocal

cd /d "%~dp0"

echo Starting n-Talk Backend Service...

:: Check if virtual environment exists
if not exist ".venv\Scripts\activate.bat" (
    echo Virtual environment not found. Please run setup first.
    pause
    exit /b 1
)

:: Activate virtual environment
call .venv\Scripts\activate.bat

:: Start uvicorn
echo Running FastAPI server...
python -m uvicorn app.main:app --host 0.0.0.0 --port 8001 --proxy-headers --forwarded-allow-ips="*" --log-level info

endlocal
