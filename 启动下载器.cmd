@echo off
cd /d "%~dp0"
python -X utf8 -c "import desktop"
if errorlevel 1 (
  echo Please check Python and requirements.txt
  pause
  exit /b 1
)
start "" pythonw.exe -X utf8 desktop.py
