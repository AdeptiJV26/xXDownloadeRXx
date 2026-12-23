@echo off
cd /d "%~dp0"
rem Emergency button: puts back anything Plus Ultra froze, blocked or stopped.
if exist "python\python.exe" (
  "python\python.exe" plus_ultra.py --restore
) else (
  python plus_ultra.py --restore
)
echo.
pause
