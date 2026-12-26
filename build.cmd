@echo off
cd /d "%~dp0"
python -X utf8 package_windows.py
exit /b %errorlevel%
