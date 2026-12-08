@echo off
setlocal EnableExtensions
chcp 65001 >nul
title Smart Power Grid Self-Healing Server
cd /d "%~dp0"

set "PYTHON_EXE="

if exist "%CD%\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=%CD%\.venv\Scripts\python.exe"
) else if exist "%CD%\venv\Scripts\python.exe" (
    set "PYTHON_EXE=%CD%\venv\Scripts\python.exe"
) else (
    for /f "usebackq delims=" %%I in (`python -c "import sys; print(sys.executable)" 2^>nul`) do (
        if not defined PYTHON_EXE set "PYTHON_EXE=%%I"
    )
    if not defined PYTHON_EXE (
        for /f "usebackq delims=" %%I in (`py -3 -c "import sys; print(sys.executable)" 2^>nul`) do (
            if not defined PYTHON_EXE set "PYTHON_EXE=%%I"
        )
    )
)

if not defined PYTHON_EXE (
    echo [ERROR] Python 3 was not found. Please install Python 3.10+ or create a .venv virtual environment.
    pause
    exit /b 1
)
if not exist "%PYTHON_EXE%" (
    echo [ERROR] Detected Python executable does not exist: "%PYTHON_EXE%"
    pause
    exit /b 1
)

"%PYTHON_EXE%" -c "import flask, matplotlib, numpy" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing missing dependencies from requirements.txt...
    "%PYTHON_EXE%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install required Python packages.
        pause
        exit /b 1
    )
)

netstat -ano | findstr ":5000 " | findstr "LISTENING" >nul 2>&1
if not errorlevel 1 (
    echo [INFO] Smart Power Grid server is already running on port 5000.
    echo [INFO] Opening http://127.0.0.1:5000 in your default browser...
    start "" "http://127.0.0.1:5000"
    exit /b 0
)

start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for ($i=0; $i -lt 30; $i++) { try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:5000/api/grid' -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200) { Start-Process 'http://127.0.0.1:5000'; break } } catch {}; Start-Sleep -Milliseconds 500 }"

set "PYTHONPATH=%~dp0"
echo [INFO] Python: %PYTHON_EXE%
echo [INFO] Starting Smart Power Grid Self-Healing Server at http://127.0.0.1:5000 ...
echo [INFO] Press Ctrl+C or run stop_project.bat to stop the server.
echo.

"%PYTHON_EXE%" app/server.py
set "SERVER_EXIT=%ERRORLEVEL%"
if not "%SERVER_EXIT%"=="0" (
    echo.
    echo [ERROR] Server exited with code %SERVER_EXIT%.
    pause
    exit /b %SERVER_EXIT%
)

exit /b 0
