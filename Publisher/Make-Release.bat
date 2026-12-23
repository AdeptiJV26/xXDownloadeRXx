@echo off
cd /d "%~dp0"
rem Publisher tool. Examples:
rem   Make-Release.bat keygen
rem   Make-Release.bat release 14.1 https://example.com/windlp/ --notes "Fixed something"
if not exist "..\python\python.exe" (
  echo Run INSTALL.bat first - the private Python is missing.
  pause
  exit /b 1
)
"..\python\python.exe" "%~dp0release_tool.py" %*
echo.
pause
