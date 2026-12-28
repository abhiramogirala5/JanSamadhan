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
if not defined CLIP_MODEL_PATH if exist "..\..\tmp\clip\model.safetensors" set "CLIP_MODEL_PATH=%~dp0..\..\tmp\clip"
if not defined CLIP_MODEL_PATH echo First run will download the CLIP model. Please wait.
set "PYTHONUTF8=1"
echo.
python clip_service.py
