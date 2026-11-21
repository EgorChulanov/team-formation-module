@echo off
setlocal
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
where py >nul 2>nul
if errorlevel 1 goto try_python
py -3 -c "import sys; sys.exit(sys.version_info < (3,10))"
if errorlevel 1 goto try_python
py -3 server.py --open
if errorlevel 1 pause
exit /b
:try_python
python -c "import sys; sys.exit(sys.version_info < (3,10))"
if errorlevel 1 goto no_python
python server.py --open
if errorlevel 1 pause
exit /b
:no_python
echo Install Python 3.10 or newer from https://www.python.org/downloads/ and try again.
pause
exit /b 1
