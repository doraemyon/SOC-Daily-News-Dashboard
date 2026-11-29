@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONDONTWRITEBYTECODE=1"
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
    py -3 -X utf8 report_app.py
    if errorlevel 1 pause
    exit /b
)
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
    python -X utf8 report_app.py
    if errorlevel 1 pause
    exit /b
)
echo Python 3.10+ is required. See README.md.
pause
