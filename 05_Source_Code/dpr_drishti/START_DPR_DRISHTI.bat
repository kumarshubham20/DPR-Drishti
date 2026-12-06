@echo off
title DPR Drishti - AI-assisted DPR Review
cd /d "%~dp0"
echo ============================================
echo   DPR Drishti - starting local server
echo ============================================
python --version >nul 2>&1
if errorlevel 1 (
  echo Python 3.10+ is required. Install it from https://www.python.org/downloads/ and tick "Add to PATH".
  pause
  exit /b 1
)
echo Installing / checking required libraries (first run only takes a minute)...
python -m pip install -q -r requirements.txt
echo.
echo Opening http://127.0.0.1:8000 in your browser. Keep this window open while using the tool.
echo Press Ctrl+C in this window to stop.
python backend\app.py
pause
