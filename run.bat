@echo off
setlocal

set "ROOT=%~dp0"
set "MODE=%~1"

if /I "%MODE%"=="" set "MODE=all"

if /I "%MODE%"=="backend" goto run_backend
if /I "%MODE%"=="frontend" goto run_frontend
if /I "%MODE%"=="all" goto run_all
if /I "%MODE%"=="production" goto run_production

echo Usage: %~nx0 [backend^|frontend^|all^|production]
exit /b 1

:run_all
call :start_backend_dev
call :start_frontend
goto :eof

:run_backend
call :start_backend_dev
goto :eof

:run_frontend
call :start_frontend
goto :eof

:run_production
call :start_backend_prod
call :start_frontend
goto :eof

:start_backend_dev
REM Development mode — with --reload for hot reloading
if exist "%ROOT%.venv\Scripts\activate.bat" (
    start "Backend (dev)" cmd /k "call "%ROOT%.venv\Scripts\activate.bat" && cd /d "%ROOT%backend" && python -m uvicorn app.main:app --host 0.0.0.0 --reload --port 8001 --proxy-headers --forwarded-allow-ips="*""
) else (
    start "Backend (dev)" cmd /k "cd /d "%ROOT%backend" && python -m uvicorn app.main:app --host 0.0.0.0 --reload --port 8001 --proxy-headers --forwarded-allow-ips="*""
)
goto :eof

:start_backend_prod
REM Production mode — no reload, multiple workers
if exist "%ROOT%.venv\Scripts\activate.bat" (
    start "Backend (prod)" cmd /k "call "%ROOT%.venv\Scripts\activate.bat" && cd /d "%ROOT%backend" && python -m uvicorn app.main:app --host 0.0.0.0 --port 8001 --workers 4 --no-reload --proxy-headers --forwarded-allow-ips="*""
) else (
    start "Backend (prod)" cmd /k "cd /d "%ROOT%backend" && python -m uvicorn app.main:app --host 0.0.0.0 --port 8001 --workers 4 --no-reload --proxy-headers --forwarded-allow-ips="*""
)
goto :eof

:start_frontend
start "Frontend" cmd /k "cd /d "%ROOT%frontend" && npm run dev"
goto :eof