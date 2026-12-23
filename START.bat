@echo off
cd /d "%~dp0"
if not exist "app.py" goto missingapp
if not exist "dlp\main.py" goto missingapp
rem an interrupted install leaves this file behind - let the installer repair it
if exist "_install.lock" goto needinstall
if not exist "python\pythonw.exe" goto needinstall
if not exist "bin\yt-dlp.exe" goto needinstall
if not exist "bin\ffmpeg.exe" goto needinstall
if not exist "bin\ffprobe.exe" goto needinstall
if not exist "bin\deno.exe" goto needinstall
rem files that exist but are far too small are cut-off downloads
for %%F in ("bin\yt-dlp.exe") do if %%~zF LSS 3000000 goto needinstall
for %%F in ("bin\ffmpeg.exe" "bin\ffprobe.exe" "bin\deno.exe") do if %%~zF LSS 10000000 goto needinstall
start "" "python\pythonw.exe" "app.py"
exit /b

:missingapp
echo app.py or the dlp folder is missing. Extract the WHOLE zip again, then run START.bat.
pause
exit /b 1

:needinstall
echo Some components are missing or damaged - running the installer first...
call "%~dp0INSTALL.bat"
exit /b
