@echo off
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (
  "..\.venv\Scripts\python.exe" -B -X utf8 launch.py
) else (
  python -B -X utf8 launch.py
)
if errorlevel 1 pause