@echo off
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
"%~dp0training\.venv\Scripts\python.exe" "%~dp0training\pipeline.py" %*
if errorlevel 1 echo Training did not complete. Check training reports.
pause
