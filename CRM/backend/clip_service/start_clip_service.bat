@echo off
REM ============================================================
REM Start the CLIP microservice (Windows)
REM Run this once before starting the Node.js backend.
REM ============================================================

cd /d "%~dp0"

REM Create virtual env if it doesn't exist
IF NOT EXIST venv (
    echo Creating Python virtual environment...
    python -m venv venv
)

REM Activate venv
call venv\Scripts\activate.bat

REM Install dependencies (skips already-installed packages)
pip install -r requirements.txt --quiet

REM Start the service (default port 5001)
echo.
echo Starting CLIP service on port 5001...
echo First run will download the CLIP model (~350 MB). Please wait.
echo.
python clip_service.py
