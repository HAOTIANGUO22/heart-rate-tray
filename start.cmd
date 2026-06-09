@echo off
setlocal

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creating Python virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo Failed to create virtual environment.
        pause
        exit /b 1
    )
)

echo Installing or checking dependencies...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo Failed to install dependencies.
    pause
    exit /b 1
)

echo Closing old Heart Rate Tray instances...
powershell -NoProfile -File ".\stop-existing.ps1"

echo Starting Heart Rate Tray...
start "Heart Rate Tray" ".venv\Scripts\pythonw.exe" "%~dp0main.py" %*
exit /b 0
