@echo off
cd /d "%~dp0"
if not exist "..\python\python.exe" (
  echo Run INSTALL.bat first - the private Python is missing.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0register.ps1"
if errorlevel 1 (
  echo.
  echo Something went wrong - see the message above.
  pause
  exit /b 1
)
echo.
echo Now load the extension in your browser:
echo   1. Open  chrome://extensions   (Edge: edge://extensions, Brave: brave://extensions)
echo   2. Turn on Developer mode
echo   3. Click "Load unpacked" and choose the Chrome-Extension folder next to this one
echo.
pause
