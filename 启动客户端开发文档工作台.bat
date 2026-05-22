@echo off
cd /d "%~dp0"

echo ========================================
echo Client Dev Doc Workbench
echo ========================================
echo.

if not exist "appkey.config.json" (
  echo appkey.config.json not found. Creating from template...
  copy /Y "appkey.config.example.json" "appkey.config.json" >nul
  echo Please edit appkey.config.json and fill your DeepSeek API key.
  echo Then run this bat again.
  echo.
  pause
  exit /b 1
)

where node >nul 2>nul
if errorlevel 1 (
  echo Node.js was not found.
  echo Please install Node.js 18 or newer first.
  echo.
  pause
  exit /b 1
)

if not exist "node_modules" (
  echo Installing npm dependencies...
  npm install
  if errorlevel 1 (
    echo npm install failed.
    echo Please check your network or npm setup, then run this bat again.
    echo.
    pause
    exit /b 1
  )
  echo Dependencies installed.
  echo.
)

for /f %%p in ('powershell -NoProfile -ExecutionPolicy Bypass -Command "(Get-NetTCPConnection -LocalPort 3000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty OwningProcess)"') do set PORT_PID=%%p
if defined PORT_PID (
  echo Port 3000 is already in use by process %PORT_PID%.
  echo The workbench may already be running:
  echo http://localhost:3000/
  echo.
  echo To restart it, close the existing node.exe process first:
  echo taskkill /PID %PORT_PID% /F
  echo.
  pause
  exit /b 1
)

echo Starting local server...
echo Open this URL in your browser:
echo http://localhost:3000/
echo.
echo Press Ctrl+C in this window to stop the server.
echo.

npm start

echo.
echo Server exited.
pause
