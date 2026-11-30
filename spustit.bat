@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto makevenv
goto install
:makevenv
where py >nul 2>&1
if %errorlevel%==0 (
  py -3 -m venv .venv
) else (
  python -m venv .venv
)
if errorlevel 1 (
  echo Nepodarilo se vytvorit prostredi Pythonu.
  pause
  exit /b 1
)
:install
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
  echo Instalace knihoven selhala.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0vytvorit-zastupce.ps1" >nul 2>&1
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" "%~dp0app.py"
  exit /b 0
)
".venv\Scripts\python.exe" app.py
if errorlevel 1 pause
