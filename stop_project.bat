@echo off
setlocal EnableExtensions
chcp 65001 >nul
title Stop Smart Power Grid System
cd /d "%~dp0"

set "PROJECT_DIR=%CD%"
set "STOPPED_ANY=0"

for /f "tokens=5" %%P in ('netstat -ano ^| findstr ":5000 " ^| findstr "LISTENING"') do (
    if not "%%P"=="0" (
        echo [INFO] Stopping process PID %%P listening on port 5000...
        taskkill /F /T /PID %%P >nul 2>&1
        if not errorlevel 1 set "STOPPED_ANY=1"
    )
)

for /f "usebackq tokens=1,2 delims=:" %%A in (`powershell -NoProfile -Command "$proj = $env:PROJECT_DIR.ToLower(); Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^python(\d+(\.\d+)*)?w?\.exe$' -and $_.CommandLine } | ForEach-Object { $cmd = $_.CommandLine; $norm = $cmd.ToLower().Replace('/', '\'); if ($cmd -match '(?i)app[/\\]server\.py' -and ($norm.Contains($proj) -or $cmd -match '(?i)(?:^|\s|\x22|\.[/\\])app[/\\]server\.py(?:\s|\x22|$)')) { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; Write-Output ('STOPPED_PID:' + $_.ProcessId) } }"`) do (
    if "%%A"=="STOPPED_PID" (
        echo [INFO] Stopped Python server process PID %%B.
        set "STOPPED_ANY=1"
    )
)

for /f "delims=" %%L in ('taskkill /F /T /FI "WINDOWTITLE eq Smart Power Grid Self-Healing Server*" 2^>nul ^| findstr /I "SUCCESS:"') do (
    echo [INFO] Closed launcher console window.
    set "STOPPED_ANY=1"
)

if "%STOPPED_ANY%"=="1" (
    ping -n 2 127.0.0.1 >nul
)

netstat -ano | findstr ":5000 " | findstr "LISTENING" >nul 2>&1
if not errorlevel 1 (
    echo [ERROR] Port 5000 is still in use.
    exit /b 1
)

if "%STOPPED_ANY%"=="1" (
    echo [OK] Server stopped and port 5000 is now free.
) else (
    echo [INFO] No active Smart Power Grid server was running.
)

exit /b 0
