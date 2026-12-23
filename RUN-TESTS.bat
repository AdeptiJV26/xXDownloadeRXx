@echo off
rem Runs the automatic tests. They need no internet and change nothing (they use temporary folders).
cd /d "%~dp0"
set "PY=python\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -m unittest discover -s tests -t . %*
if errorlevel 1 (echo. & echo SOME TESTS FAILED - see above.) else (echo. & echo All tests passed.)
pause
