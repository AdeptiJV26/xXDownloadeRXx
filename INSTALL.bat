@echo off
setlocal EnableExtensions DisableDelayedExpansion

rem ---------- run in a classic console that the setup window can hide and show again ----------
if defined WDLP_HOSTED goto hosted
if /i "%WDLP_NOUI%"=="1" goto unhosted
if not exist "%~dp0install-ui.ps1" goto unhosted
if not exist "%~dp0install-helpers.ps1" goto unhosted
if not exist "%~dp0components.json" goto unhosted
if not exist "%SystemRoot%\System32\conhost.exe" goto unhosted
set "WDLP_HOSTED=1"
start "" /min "%SystemRoot%\System32\conhost.exe" "%ComSpec%" /d /c ""%~f0""
exit /b 0
:hosted
set "HOSTED=1"
set "WDLP_HOSTED="
:unhosted
title Windows-DLP - Safe installer
pushd "%~dp0"

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "BIN=%ROOT%\bin"
set "PYDIR=%ROOT%\python"
set "PYBAK=%ROOT%\python.bak"
set "TMPD=%ROOT%\_tmp"
set "STAGE=%TMPD%\stage"
set "LOG=%ROOT%\install-log.txt"
set "LOCK=%ROOT%\_install.lock"
set "HELPER=%ROOT%\install-helpers.ps1"
set "PYVER=3.12.10"
set "PYMM=3.12"
set "STEP=pre-flight checks"
set "NOVC=0"
set "LOCKED="
set "WDLP_LOG=%LOG%"
rem progress window (install-ui.ps1): UIOK is set only while the window is really running
set "UIDIR="
set "UIOK="
set "UIPH=run"
set "UICUR=1"
set "FAILMSG="
set "UIST=ok"
set "UITXT="

echo ============================================================
echo    Windows-DLP installer
echo    Safe mode: checks first, verified downloads, automatic rollback
echo ============================================================
echo.
call :log "---------- installer started ----------"

if exist "%HELPER%" goto helper_ok
echo ERROR: install-helpers.ps1 is missing next to INSTALL.bat.
echo Extract the WHOLE zip again - every file must be in the same folder.
echo (Verify-Installer.bat can also check and repair the installer files.)
goto fail_end
:helper_ok
if exist "%ROOT%\components.json" goto manifest_ok
echo ERROR: components.json is missing next to INSTALL.bat.
echo It lists the exact, checked downloads. Extract the WHOLE zip again.
echo (Verify-Installer.bat can also check and repair the installer files.)
goto fail_end
:manifest_ok
call :ui_start
rem the Python version comes from components.json so there is one place to change it (3.12.10 is the fallback)
for /f "usebackq delims=" %%V in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" field python version`) do set "PYVER=%%V"
for /f "tokens=1,2 delims=." %%A in ("%PYVER%") do set "PYMM=%%A.%%B"

rem ---------- 64-bit Windows check ----------
if /i "%PROCESSOR_ARCHITECTURE%"=="AMD64" goto arch_ok
if /i "%PROCESSOR_ARCHITEW6432%"=="AMD64" goto arch_ok
echo ERROR: This bundle needs 64-bit Windows 10 or 11.
set "FAILMSG=This bundle needs 64-bit Windows 10 or 11. Nothing was changed."
goto fail_end
:arch_ok

rem ---------- folder checks: not inside a zip, writable, no risky characters ----------
echo [0/6] Pre-flight checks
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" checkpath "%ROOT%"
if errorlevel 1 set "FAILMSG=This folder cannot be used for the install. Extract the whole zip to a normal folder such as Documents. Press See terminal log for the exact reason."
if defined FAILMSG goto fail_end

rem ---------- administrator rights: ONLY needed when the Visual C++ runtime is missing ----------
set "HAVEVC=0"
reg query "HKLM\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64" /v Installed 2>nul | find "0x1" >nul
if not errorlevel 1 set "HAVEVC=1"
if "%HAVEVC%"=="1" goto admin_done
fsutil dirty query %systemdrive% >nul 2>&1
if not errorlevel 1 goto admin_done
:ask_admin
echo The Visual C++ runtime is missing, so Windows has to ask for administrator
echo permission once. A Windows prompt will appear - please click Yes.
set "UIPH=exit"
call :ui_write
call :ui_stop
powershell -NoProfile -ExecutionPolicy Bypass -Command "try{Start-Process -FilePath '%~f0' -Verb RunAs -ErrorAction Stop}catch{exit 1}"
if errorlevel 1 goto admin_declined
popd
exit /b 0
:admin_declined
echo.
echo The administrator prompt was declined or could not open.
set "UIPH=run"
call :ui_start
call :ask RCQ "[R]etry, [C]ontinue without it (the app may not start), or [Q]uit? " "The administrator prompt was declined or could not open. Without it the Visual C++ runtime cannot be installed and the app may not start." "Try again" "Continue without it" "Quit"
if errorlevel 3 goto fail_end_pre
if errorlevel 2 goto admin_skip
goto ask_admin
:admin_skip
set "NOVC=1"
:admin_done

rem ---------- is another installer running / was one interrupted? ----------
if not exist "%LOCK%" goto lock_ok
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" lockage "%LOCK%"
if errorlevel 1 goto lock_busy
echo NOTE: a previous installation was interrupted. This run will check everything
echo and repair only what is needed.
call :log "previous install was interrupted - repairing"
goto lock_ok
:lock_busy
echo Another installer window seems to be running right now.
echo Running two installers at once can corrupt files.
call :ask CQ "[C]ontinue anyway or [Q]uit? " "Another installer window seems to be running right now. Running two at once can corrupt files." "Continue anyway" "Quit"
if errorlevel 2 goto quit_quiet
:lock_ok
set "LOCKED=1"
>"%LOCK%" echo %date% %time%

rem ---------- disk space ----------
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" diskfree "%ROOT%" 1.5
if not errorlevel 1 goto disk_ok
echo.
echo WARNING: less than about 1.5 GB is free on this drive. The install may stop half way.
call :ask CQ "[C]ontinue anyway or [Q]uit and free up space first? " "Less than about 1.5 GB is free on this drive. The install may stop half way." "Continue anyway" "Quit"
if errorlevel 2 goto fail_end_pre
:disk_ok

rem ---------- internet ----------
:net_check
echo      Checking the internet connection...
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" online
if not errorlevel 1 goto net_ok
echo.
echo Could not reach the download servers. Check your internet, VPN, proxy or firewall.
call :ask RCQ "[R]etry, [C]ontinue anyway (only works if most things are installed), or [Q]uit? " "Could not reach the download servers. Check your internet, VPN, proxy or firewall." "Try again" "Continue anyway" "Quit"
if errorlevel 3 goto fail_end_pre
if errorlevel 2 goto net_ok
goto net_check
:net_ok

rem ---------- tidy up after an earlier interrupted run ----------
if not exist "%BIN%" mkdir "%BIN%"
if not exist "%TMPD%" mkdir "%TMPD%"
del /f /q "%TMPD%\*.part" >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" recover "%BIN%" "yt-dlp.exe,ffmpeg.exe,ffprobe.exe,deno.exe"

if not exist "%PYBAK%" goto pybak_done
set "PYGOOD=0"
if exist "%PYDIR%\python.exe" "%PYDIR%\python.exe" -c "import tkinter" >nul 2>&1 && set "PYGOOD=1"
if "%PYGOOD%"=="1" goto pybak_drop
echo      Restoring the previous Python folder from its backup...
call :log "restoring python from backup"
if exist "%PYDIR%" rmdir /s /q "%PYDIR%" >nul 2>&1
if exist "%PYDIR%" goto pybak_done
move "%PYBAK%" "%PYDIR%" >nul 2>&1
goto pybak_done
:pybak_drop
rmdir /s /q "%PYBAK%" >nul 2>&1
:pybak_done
echo      OK
echo.

rem ============================================================
:step1
set "STEP=1/6 Visual C++ runtime"
echo [1/6] Visual C++ runtime
call :log "step 1 vc runtime"
if defined UIOK if exist "%UIDIR%\cancel.txt" goto cancelled
set "UIST=ok"
set "UITXT=Installed"
call :ui 1 run "Checking"
if "%HAVEVC%"=="1" goto vc_have
if "%NOVC%"=="1" goto vc_skipped
call :ui 1 run "Downloading"
call :fetch vcredist "%TMPD%\vc_redist.x64.exe"
if errorlevel 1 goto vc_nodl
call :ui 1 run "Installing - Windows may ask for permission"
start "" /wait "%TMPD%\vc_redist.x64.exe" /install /quiet /norestart
set "RC=%errorlevel%"
call :log "vc_redist exit code %RC%"
if "%RC%"=="0" goto vc_ok
if "%RC%"=="1638" goto vc_ok
if "%RC%"=="3010" goto vc_reboot
echo      WARNING: the runtime installer reported code %RC%. Continuing - the final
echo      check will tell if it matters.
set "UIST=warn"
set "UITXT=Installer reported code %RC% - continuing"
goto vc_ok
:vc_reboot
echo      Installed. Windows may ask for a restart later - you can ignore it for now.
set "UITXT=Installed - a restart may be needed later"
goto vc_ok
:vc_nodl
echo      WARNING: could not download the runtime. Continuing - the final check will
echo      tell if it matters.
set "UIST=warn"
set "UITXT=Could not download - continuing"
goto vc_ok
:vc_have
set "UIST=skip"
set "UITXT=Already installed"
goto vc_ok
:vc_skipped
echo      Skipped, as you chose.
set "UIST=skip"
set "UITXT=Skipped, as you chose"
:vc_ok
echo      OK
echo.
call :ui 1 %UIST% "%UITXT%"

rem ============================================================
:step2
set "STEP=2/6 Python runtime"
echo [2/6] Python runtime - private copy, your system Python is not touched
call :log "step 2 python"
if defined UIOK if exist "%UIDIR%\cancel.txt" goto cancelled
set "UIST=ok"
set "UITXT=Python %PYVER% installed"
call :ui 2 run "Checking"
set "PYOK=0"
if exist "%PYDIR%\python.exe" if exist "%PYDIR%\pythonw.exe" "%PYDIR%\python.exe" -c "import tkinter" >nul 2>&1 && set "PYOK=1"
if "%PYOK%"=="1" goto py_ok_existing

rem a Python of this exact version registered somewhere else would be REMOVED by the installer - ask first
set "REGPY="
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" regpy %PYMM%`) do set "REGPY=%%P"
if not defined REGPY goto py_download
if /i "%REGPY%"=="%PYDIR%" goto py_download
if not exist "%REGPY%\python.exe" goto py_download
echo.
echo      NOTE: Python %PYMM% is already installed on this PC at:
echo        %REGPY%
echo      Windows can hold only one copy of the same Python version, so making the
echo      private copy would first REMOVE that installation (your own Python would
echo      stop working).
call :ask RQ "[R]emove it and continue, or [Q]uit with nothing changed? " "Python %PYMM% is already installed on this PC at %REGPY% - Windows can hold only one copy of the same Python version, so making the private copy would first REMOVE that installation and your own Python would stop working." "Remove it and continue" "Quit, change nothing"
if errorlevel 2 set "FAILMSG=You chose to quit. Nothing was changed. Run INSTALL.bat again when you are ready."
if errorlevel 2 goto fail_end_pre

:py_download
call :ui 2 run "Downloading"
call :fetch python "%TMPD%\python-setup.exe"
if errorlevel 1 goto fail_dl

rem move a damaged copy aside instead of deleting it
if not exist "%PYDIR%" goto py_run
echo      An existing Python folder is damaged - it is kept as a backup until the new one works.
call :log "python folder damaged, moving aside"
if exist "%PYBAK%" rmdir /s /q "%PYBAK%" >nul 2>&1
move "%PYDIR%" "%PYBAK%" >nul 2>&1
if errorlevel 1 goto py_locked
:py_run
if not defined REGPY goto py_install
call :py_clear
:py_install
call :log "running python installer"
call :ui 2 run "Installing - this can take a minute"
start "" /wait "%TMPD%\python-setup.exe" /quiet /log "%TMPD%\python-install.log" InstallAllUsers=0 TargetDir="%PYDIR%" PrependPath=0 Shortcuts=0 AssociateFiles=0 Include_launcher=0 Include_test=0 Include_doc=0 Include_pip=0 Include_tcltk=1 CompileAll=0
set "RC=%errorlevel%"
call :log "python installer exit code %RC%"
rem The installer can hand the work to a background process and return at once (exit code 0 after a fraction of a
rem second). So wait - up to 4 minutes - until Python answers or the installer process is gone.
set "PYWAIT=0"
:py_wait
"%PYDIR%\python.exe" -c "import tkinter" >nul 2>&1
if not errorlevel 1 goto py_verified
tasklist /fi "imagename eq python-setup.exe" 2>nul | find /i "python-setup.exe" >nul
if errorlevel 1 if %PYWAIT% GEQ 6 goto py_nothing
if %PYWAIT% GEQ 240 goto py_nothing
if %PYWAIT%==0 echo      Waiting for the Python installer to finish...
ping -n 3 127.0.0.1 >nul
set /a PYWAIT+=2
goto py_wait
:py_verified
if exist "%PYBAK%" rmdir /s /q "%PYBAK%" >nul 2>&1
goto py_done

:py_nothing
rem Still nothing. If python.exe never appeared, the installer most likely did nothing because Windows still has an
rem old registration of this Python version (a deleted or moved Windows-DLP folder, or an earlier install).
if exist "%PYDIR%\python.exe" goto py_bad
if defined PYRETRY goto py_bad
set "PYRETRY=1"
call :log "python installer finished (code %RC%) but python.exe was not created - probably a stale registration"
echo.
echo      The Python installer finished but installed nothing. This usually means Windows
echo      still has an OLD registration of Python %PYMM% (for example from a deleted or moved
echo      Windows-DLP folder). It can be cleared first - but that would also REMOVE a
echo      Python %PYMM% that you installed yourself.
call :ask RQ "[R]emove the old registration and try again, or [Q]uit with nothing else changed? " "The Python installer finished but installed nothing. Windows probably still has an OLD registration of Python %PYMM% - for example from a deleted or moved Windows-DLP folder. It can be cleared first, but that also REMOVES a Python %PYMM% that you installed yourself." "Remove the old registration and retry" "Quit"
if errorlevel 2 goto py_bad
call :py_clear
goto py_install
:py_ok_existing
echo      Already installed and working - skipping.
set "UIST=skip"
set "UITXT=Already installed and working"
:py_done
echo      OK
echo.
call :ui 2 %UIST% "%UITXT%"

rem ============================================================
:step3
set "STEP=3/6 yt-dlp"
echo [3/6] yt-dlp - latest release (checked against its published SHA-256)
call :log "step 3 yt-dlp"
if defined UIOK if exist "%UIDIR%\cancel.txt" goto cancelled
set "UIST=ok"
set "UITXT=Updated to the latest version"
call :ui 3 run "Downloading the latest release"
set "YTOK=0"
if exist "%BIN%\yt-dlp.exe" "%BIN%\yt-dlp.exe" --version >nul 2>&1 && set "YTOK=1"
call :fetch yt-dlp "%TMPD%\yt-dlp.exe"
set "GRC=%errorlevel%"
if not "%GRC%"=="0" goto yt_nodl
echo      Testing the new file before using it...
call :ui 3 run "Testing the new file"
"%TMPD%\yt-dlp.exe" --version >nul 2>&1
if errorlevel 1 goto yt_badfile
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" install "%TMPD%" "yt-dlp.exe" "%BIN%"
if errorlevel 1 goto yt_noswap
echo      Updated to the latest version.
goto yt_end
:yt_nodl
echo      Could not download a verified copy of the latest yt-dlp.
goto yt_keep
:yt_badfile
echo      The downloaded yt-dlp did not start - antivirus may have blocked it.
if exist "%TMPD%\yt-dlp.exe" del /f /q "%TMPD%\yt-dlp.exe" >nul 2>&1
goto yt_keep
:yt_noswap
echo      Could not put the new yt-dlp.exe in place. The old file was left untouched.
:yt_keep
if "%YTOK%"=="1" goto yt_keep_ok
goto fail_dl
:yt_keep_ok
echo      Keeping your current working yt-dlp. Use the Update yt-dlp button in the app later.
set "UIST=skip"
set "UITXT=Kept your current working version"
:yt_end
echo      OK
echo.
call :ui 3 %UIST% "%UITXT%"

rem ============================================================
:step4
set "STEP=4/6 FFmpeg and FFprobe"
echo [4/6] FFmpeg and FFprobe - needed for MP3 conversion and merging video+audio (pinned, SHA-256 checked)
call :log "step 4 ffmpeg"
if defined UIOK if exist "%UIDIR%\cancel.txt" goto cancelled
set "UIST=ok"
set "UITXT=Installed"
call :ui 4 run "Checking"
call :healthy ffmpeg -version
if errorlevel 1 goto ff_get
call :healthy ffprobe -version
if errorlevel 1 goto ff_get
echo      Already installed and working - skipping the download.
set "UIST=skip"
set "UITXT=Already installed and working"
goto ff_ok
:ff_get
if exist "%BIN%\ffmpeg.exe" echo      The existing FFmpeg is missing parts or damaged - replacing it safely.
if exist "%BIN%\ffmpeg.exe" set "UITXT=Replaced a damaged copy"
call :ui 4 run "Downloading"
call :fetch ffmpeg "%TMPD%\ffmpeg.zip"
if errorlevel 1 goto fail_dl
:ff_have
call :ui 4 run "Unpacking"
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" extract "%TMPD%\ffmpeg.zip" "ffmpeg.exe,ffprobe.exe" "%STAGE%"
if errorlevel 1 goto fail_unpack
echo      Testing the new files before using them...
call :ui 4 run "Testing the new files"
"%STAGE%\ffmpeg.exe" -version >nul 2>&1
if errorlevel 1 goto fail_blocked
"%STAGE%\ffprobe.exe" -version >nul 2>&1
if errorlevel 1 goto fail_blocked
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" install "%STAGE%" "ffmpeg.exe,ffprobe.exe" "%BIN%"
if errorlevel 1 goto fail_swap
:ff_ok
echo      OK
echo.
call :ui 4 %UIST% "%UITXT%"

rem ============================================================
:step5
set "STEP=5/6 Deno"
echo [5/6] Deno - JavaScript runtime that solves YouTube's challenges (pinned, SHA-256 checked)
call :log "step 5 deno"
if defined UIOK if exist "%UIDIR%\cancel.txt" goto cancelled
set "UIST=ok"
set "UITXT=Installed"
call :ui 5 run "Checking"
call :healthy deno --version
if errorlevel 1 goto dn_get
echo      Already installed and working - skipping the download.
set "UIST=skip"
set "UITXT=Already installed and working"
goto dn_ok
:dn_get
if exist "%BIN%\deno.exe" echo      The existing Deno is damaged - replacing it safely.
if exist "%BIN%\deno.exe" set "UITXT=Replaced a damaged copy"
call :ui 5 run "Downloading"
call :fetch deno "%TMPD%\deno.zip"
if errorlevel 1 goto fail_dl
call :ui 5 run "Unpacking"
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" extract "%TMPD%\deno.zip" "deno.exe" "%STAGE%"
if errorlevel 1 goto fail_unpack
echo      Testing the new file before using it...
call :ui 5 run "Testing the new file"
"%STAGE%\deno.exe" --version >nul 2>&1
if errorlevel 1 goto fail_blocked
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" install "%STAGE%" "deno.exe" "%BIN%"
if errorlevel 1 goto fail_swap
:dn_ok
echo      OK
echo.
call :ui 5 %UIST% "%UITXT%"

rem ============================================================
:step6
set "STEP=6/6 Final check"
echo [6/6] Verifying everything
call :log "step 6 verify"
if defined UIOK if exist "%UIDIR%\cancel.txt" goto cancelled
call :ui 6 run "Starting every tool once"
set "BADTOOL="
"%BIN%\yt-dlp.exe" --version
if errorlevel 1 set "BADTOOL=yt-dlp.exe"
if defined BADTOOL goto fail_tool
"%BIN%\ffmpeg.exe" -version >nul 2>&1
if errorlevel 1 set "BADTOOL=ffmpeg.exe"
if defined BADTOOL goto fail_tool
"%BIN%\ffprobe.exe" -version >nul 2>&1
if errorlevel 1 set "BADTOOL=ffprobe.exe"
if defined BADTOOL goto fail_tool
"%BIN%\deno.exe" --version >nul 2>&1
if errorlevel 1 set "BADTOOL=deno.exe"
if defined BADTOOL goto fail_tool
"%PYDIR%\python.exe" -c "import tkinter" >nul 2>&1
if errorlevel 1 set "BADTOOL=python (tkinter)"
if defined BADTOOL goto fail_tool
echo      yt-dlp, ffmpeg, ffprobe, deno, python/tkinter - all OK
echo.
call :ui 6 ok "All tools start correctly"

rem everything works: old backups are no longer needed
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" recover "%BIN%" "yt-dlp.exe,ffmpeg.exe,ffprobe.exe,deno.exe" >nul 2>&1

rem ---------- Shortcuts: the arc reactor icon next to START.bat, and on the desktop only if wanted ----------
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" shortcut folder "%ROOT%"
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" shortcut hasdesktop "%ROOT%"
if not errorlevel 1 goto desk_make
call :ask YN "Put a Windows-DLP icon on your desktop? [Y/N] " "Do you want a Windows-DLP shortcut icon on your desktop?" "Yes, add it" "No thanks"
if errorlevel 2 goto desk_done
:desk_make
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" shortcut desktop "%ROOT%"
:desk_done

if exist "%TMPD%" rmdir /s /q "%TMPD%" >nul 2>&1
call :log "INSTALL COMPLETE"
del /f /q "%LOCK%" >nul 2>&1
set "UIPH=done"
call :ui_write

echo ============================================================
echo    INSTALL COMPLETE
echo    Start the app with START.bat or the Windows-DLP arc reactor icon.
echo    Run INSTALL.bat again at any time to repair or update.
echo ============================================================
rem Start the app NOT elevated (explorer runs it as the normal user)
explorer.exe "%ROOT%\START.bat"
timeout /t 5 >nul
set "UIPH=exit"
call :ui_write
call :ui_stop
popd
exit /b 0


rem ============================================================
rem Subroutines
rem ============================================================

rem :log "text"  - append to install-log.txt and keep the lock file fresh
:log
>>"%LOG%" echo [%date% %time%] %~1
if defined LOCKED >"%LOCK%" echo %date% %time%
exit /b 0

rem :py_clear - remove an old registration of this Python version. One whose folder was deleted or moved cannot be
rem uninstalled directly (error 1603), so it is REPAIRED first (that puts its files back) and then removed.
:py_clear
echo      Clearing the old Python registration (repair, then remove) - this can take a minute...
call :ui 2 run "Clearing the old Python registration - this can take a minute"
start "" /wait "%TMPD%\python-setup.exe" /repair /quiet
call :log "python repair exit code %errorlevel%"
start "" /wait "%TMPD%\python-setup.exe" /uninstall /quiet
call :log "python uninstall exit code %errorlevel%"
exit /b 0

rem :healthy name arg  - does bin\name.exe start?
:healthy
if not exist "%BIN%\%~1.exe" exit /b 1
"%BIN%\%~1.exe" %~2 >nul 2>&1
exit /b %errorlevel%

rem :fetch name outfile  - download one component listed in components.json and verify it.
rem   Every source is tried in order, three attempts each. The file is accepted only when its SHA-256 matches a
rem   trusted value (pinned in components.json or recorded by GitHub for that exact release file), or - for Python and
rem   the Visual C++ runtime - when its digital signature is valid and from the expected publisher.
rem   No checksum available = the file is refused, never skipped.
:fetch
call :log "fetch %~1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" fetch "%~1" "%~2"
set "FRC=%errorlevel%"
if not "%FRC%"=="0" call :log "fetch %~1 failed (code %FRC%)"
exit /b %FRC%


rem ------------------------------------------------------------
rem Progress window. All of it is optional: when install-ui.ps1 is missing or cannot start (UIOK stays empty)
rem everything below does nothing and the installer keeps talking in this console, exactly as before.
rem ------------------------------------------------------------

rem :ui_start - open the window and wait (up to 10 s) until it says it is alive
:ui_start
if /i "%WDLP_NOUI%"=="1" exit /b 0
if not exist "%ROOT%\install-ui.ps1" exit /b 0
set "UIDIR=%TEMP%\windlp-installer-ui-%RANDOM%%RANDOM%"
rmdir /s /q "%UIDIR%" >nul 2>&1
mkdir "%UIDIR%" >nul 2>&1
if not exist "%UIDIR%" exit /b 0
set "UIPH=run"
set "UICUR=1"
call :ui_dump
start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Sta -File "%ROOT%\install-ui.ps1" -Dir "%UIDIR%" -Log "%LOG%"
set "UIW=0"
:ui_start_wait
if exist "%UIDIR%\alive" goto ui_start_ok
if %UIW% GEQ 20 goto ui_start_fail
ping -n 2 127.0.0.1 >nul
set /a UIW+=1
goto ui_start_wait
:ui_start_ok
set "UIOK=1"
set "WDLP_UIDIR=%UIDIR%"
call :log "progress window started"
if defined HOSTED powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" console hide "%UIDIR%"
exit /b 0
:ui_start_fail
call :log "progress window did not start - using the text view"
call :console_show
exit /b 0

rem :ui step status text   status = run / ok / skip / warn / fail. Sets one row of the window and makes it the current step.
:ui
set "UI%~1=%~2#%~3"
set "UICUR=%~1"
rem :ui_write - publish the snapshot (only while the window is alive)
:ui_write
if not defined UIOK exit /b 0
if exist "%UIDIR%\alive" goto ui_dump
set "UIOK="
set "WDLP_UIDIR="
call :log "progress window was closed - continuing in the text view"
call :console_show
exit /b 0
:ui_dump
>"%UIDIR%\state.new" echo cur=%UICUR%
>>"%UIDIR%\state.new" echo phase=%UIPH%
>>"%UIDIR%\state.new" echo s1=%UI1%
>>"%UIDIR%\state.new" echo s2=%UI2%
>>"%UIDIR%\state.new" echo s3=%UI3%
>>"%UIDIR%\state.new" echo s4=%UI4%
>>"%UIDIR%\state.new" echo s5=%UI5%
>>"%UIDIR%\state.new" echo s6=%UI6%
>>"%UIDIR%\state.new" echo stop=%STEP%
>>"%UIDIR%\state.new" echo err=%FAILMSG%
move /y "%UIDIR%\state.new" "%UIDIR%\state.txt" >nul 2>&1
exit /b 0

rem :console_show - bring the hidden terminal back when the window cannot be used
:console_show
if defined HOSTED powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" console show
exit /b 0

rem :ask keys "console prompt" "question for the window" "button 1" "button 2" ["button 3"]  ->  errorlevel 1, 2 or 3
rem With the window the question appears in it; without it the old console prompt (choice) is used.
:ask
if not defined UIOK goto ask_console
>"%UIDIR%\ask.txt" echo %~3
>>"%UIDIR%\ask.txt" echo %~4
>>"%UIDIR%\ask.txt" echo %~5
set "ASKLAST=2"
if not "%~6"=="" set "ASKLAST=3"
if not "%~6"=="" >>"%UIDIR%\ask.txt" echo %~6
del /f /q "%UIDIR%\answer.txt" >nul 2>&1
set "UIPH=ask"
call :ui_write
set "ASKW=0"
:ask_wait
if exist "%UIDIR%\answer.txt" goto ask_got
if not exist "%UIDIR%\alive" goto ask_lost
if %ASKW% GEQ 900 goto ask_timeout
ping -n 2 127.0.0.1 >nul
set /a ASKW+=1
goto ask_wait
:ask_lost
call :ui_write
goto ask_console
:ask_timeout
>"%UIDIR%\answer.txt" echo %ASKLAST%
:ask_got
set "ANS=%ASKLAST%"
set /p ANS=<"%UIDIR%\answer.txt"
del /f /q "%UIDIR%\ask.txt" >nul 2>&1
set "UIPH=run"
call :ui_write
if "%ANS%"=="1" exit /b 1
if "%ANS%"=="3" exit /b 3
exit /b 2
:ask_console
choice /c %~1 /n /m "%~2"
exit /b %errorlevel%

rem :ui_wait_close - keep the window (and so the error message) on screen until the person closes it
:ui_wait_close
set "UIW=0"
:ui_wait_close_loop
if not defined UIOK exit /b 0
if not exist "%UIDIR%\alive" exit /b 0
if %UIW% GEQ 1800 exit /b 0
ping -n 2 127.0.0.1 >nul
set /a UIW+=1
goto ui_wait_close_loop

rem :ui_stop - give the window a moment to close itself, then remove its working folder
:ui_stop
if not defined UIDIR exit /b 0
set "UIW=0"
:ui_stop_wait
if not exist "%UIDIR%\alive" goto ui_stop_end
if %UIW% GEQ 6 goto ui_stop_end
ping -n 2 127.0.0.1 >nul
set /a UIW+=1
goto ui_stop_wait
:ui_stop_end
rmdir /s /q "%UIDIR%" >nul 2>&1
set "UIOK="
exit /b 0

rem ============================================================
rem Failure handlers
rem ============================================================
:py_locked
echo.
echo ERROR: The old Python folder could not be moved - it is in use.
echo Close Windows-DLP and any Python windows, then run INSTALL.bat again.
set "FAILMSG=The old Python folder could not be moved because it is in use. Close Windows-DLP and any Python windows, then run INSTALL.bat again."
goto fail_end

:py_bad
rem write down what is really there, so the reason is in install-log.txt (the folder is removed below)
call :log "PYTHON SETUP FAILED - diagnostics follow (installer exit code %RC%)"
if exist "%PYDIR%\python.exe" call :log "python.exe is present in %PYDIR%"
if not exist "%PYDIR%\python.exe" call :log "python.exe is NOT present in %PYDIR%"
if exist "%PYDIR%\DLLs\_tkinter.pyd" call :log "_tkinter.pyd is present"
if not exist "%PYDIR%\DLLs\_tkinter.pyd" call :log "_tkinter.pyd is NOT present"
if exist "%PYDIR%\DLLs\tcl86t.dll" call :log "tcl86t.dll is present"
if not exist "%PYDIR%\DLLs\tcl86t.dll" call :log "tcl86t.dll is NOT present"
del /q "%TMPD%\py-check.txt" >nul 2>&1
if exist "%PYDIR%\python.exe" "%PYDIR%\python.exe" -c "import tkinter" >"%TMPD%\py-check.txt" 2>&1
if exist "%TMPD%\py-check.txt" call :log "what Python said when importing tkinter:"
if exist "%TMPD%\py-check.txt" type "%TMPD%\py-check.txt" >>"%LOG%"
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" pyinfo >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -File "%HELPER%" tail "%TMPD%\python-install.log" 40 >nul 2>&1
copy /y "%TMPD%\python-install*.log" "%ROOT%\" >nul 2>&1
call :log "installer logs copied next to INSTALL.bat as python-install*.log"
echo.
echo      The new Python did not install correctly - installer exit code %RC%.
if exist "%PYDIR%" rmdir /s /q "%PYDIR%" >nul 2>&1
if exist "%PYBAK%" move "%PYBAK%" "%PYDIR%" >nul 2>&1
echo ERROR: The bundled Python could not be set up - tkinter is missing.
echo If there was a previous Python folder it has been put back.
echo Details were written to install-log.txt, and the installer's own logs were copied next
echo to INSTALL.bat as python-install*.log. If it repeats, keep those files.
echo Also open Windows Settings ^> Apps, find "Python %PYMM%" (64-bit), choose Modify ^> Repair,
echo then uninstall it, and run INSTALL.bat again.
set "FAILMSG=The bundled Python could not be set up - tkinter is missing. Details are in install-log.txt and the Python installer logs were copied next to INSTALL.bat as python-install*.log - keep them if it repeats. Then open Windows Settings, Apps, find Python %PYMM% (64-bit), choose Modify, Repair, uninstall it, and run INSTALL.bat again."
goto fail_end

:fail_dl
if defined UIOK if exist "%UIDIR%\cancel.txt" goto cancelled
echo.
echo ERROR: A file could not be downloaded, or it failed its SHA-256 / signature check and was NOT used.
echo   - Check your internet connection, VPN or proxy.
echo   - Make sure antivirus or a firewall is not blocking the download.
echo   - Wait a minute and run INSTALL.bat again. Everything that already works is kept.
set "FAILMSG=A file could not be downloaded, or it failed its SHA-256 or signature check and was NOT used. Check your internet connection, VPN or proxy, make sure antivirus or a firewall is not blocking the download, wait a minute and run INSTALL.bat again. Everything that already works is kept."
goto fail_end

:fail_unpack
echo.
echo ERROR: The downloaded archive could not be unpacked.
echo Run INSTALL.bat again - damaged downloads are thrown away and fetched again.
set "FAILMSG=The downloaded archive could not be unpacked. Run INSTALL.bat again - damaged downloads are thrown away and fetched again."
goto fail_end

:fail_blocked
echo.
echo ERROR: The new program was downloaded but does not start.
echo Antivirus may have blocked or quarantined it. Allow this folder in your
echo antivirus, then run INSTALL.bat again. Your old files were not changed.
set "FAILMSG=The new program was downloaded but does not start. Antivirus may have blocked or quarantined it. Allow this folder in your antivirus, then run INSTALL.bat again. Your old files were not changed."
goto fail_end

:fail_swap
echo.
echo ERROR: Could not put the new file in place. Close Windows-DLP and try again.
echo Your old files were restored.
set "FAILMSG=Could not put the new file in place. Close Windows-DLP and try again. Your old files were restored."
goto fail_end

:fail_tool
echo.
echo ERROR: %BADTOOL% does not run after installation.
echo Delete it from the bin folder and run INSTALL.bat again. If it repeats, an
echo antivirus is probably removing it.
set "FAILMSG=%BADTOOL% does not run after installation. Delete it from the bin folder and run INSTALL.bat again. If it repeats, an antivirus is probably removing it."
goto fail_end

:fail_end_pre
echo.
echo Nothing was changed. Fix the problem above and run INSTALL.bat again.
if not defined FAILMSG set "FAILMSG=The installer stopped before changing anything. Run INSTALL.bat again when you are ready. Details are in install-log.txt."
goto fail_end

:cancelled
call :log "cancelled from the progress window"
set "FAILMSG=You stopped the installation. Nothing broken was left behind and everything that already works is kept. Run INSTALL.bat again whenever you like."
set "UIPH=cancelled"
goto fail_end

:fail_end
call :log "STOPPED at step %STEP%"
echo.
echo Stopped at step: %STEP%
echo A detailed record was saved to install-log.txt
if defined LOCKED del /f /q "%LOCK%" >nul 2>&1
echo.
if defined UIOK goto fail_ui
pause
popd
exit /b 1
:fail_ui
if "%UIPH%"=="cancelled" (call :ui %UICUR% warn "Cancelled here") else (call :ui %UICUR% fail "Stopped here")
if not "%UIPH%"=="cancelled" set "UIPH=error"
call :ui_write
call :ui_wait_close
call :ui_stop
popd
exit /b 1

:quit_quiet
set "UIPH=exit"
call :ui_write
call :ui_stop
popd
exit /b 1
