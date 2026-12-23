@echo off
rem Checks every program file of Windows-DLP against integrity-manifest.json and repairs what is missing or damaged.
rem Separate from INSTALL.bat on purpose: it only looks at / restores the installer files themselves.
rem Options: -CheckOnly (look, change nothing)   -Auto (no questions)   -Source "zip or https address"   -NoPause
rem The "& exit /b" keeps cmd from reading this file again, so the checker may safely replace it.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0verify-installer.ps1" %* & exit /b
