@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_all.ps1"
if errorlevel 1 (
  echo.
  echo Startup failed. Check the logs under .run\logs for details.
  pause
  exit /b 1
)
echo.
echo Open in browser: http://127.0.0.1:5173
echo Services are running in the background.
echo To stop them, run: stop_all.bat
echo.
pause
