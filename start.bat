@echo off
rem FaceSense AI - one-command start (Windows). Double-click or run: start.bat
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    py -3 -m venv .venv 2>nul || python -m venv .venv
    if errorlevel 1 (
        echo Could not create a virtual environment. Install Python 3.10+ from python.org.
        pause
        exit /b 1
    )
)

if not exist ".env" (
    echo No .env found - copying .env.example. Edit .env and add your API key + URL.
    copy ".env.example" ".env" >nul
)

".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
    echo Dependency install failed.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" run.py
pause
