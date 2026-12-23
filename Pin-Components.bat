@echo off
cd /d "%~dp0"
rem Maintainer tool: writes the SHA-256 of each pinned download into components.json (needs internet).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-helpers.ps1" pin
rem components.json changed, so refresh the integrity manifest too
if exist "python\python.exe" "python\python.exe" "Publisher\release_tool.py" manifest
echo.
pause
