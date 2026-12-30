@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "FUNES_HOME=%~dp0work"
set "HF_HUB_CACHE=%~dp0models"
set "HF_HUB_OFFLINE=1"

set "FUNES_MEMORY="
set "HF_HUB_DISABLE_TELEMETRY=1"
if not exist "%FUNES_HOME%\inbox\" goto missing
if not exist "%~dp0funes-x86_64-windows.exe" goto missing
title Funes Work
echo FUNES_HOME=%FUNES_HOME%
"%~dp0funes-x86_64-windows.exe" index --multilingual "%FUNES_HOME%\inbox" || goto failed
"%~dp0funes-x86_64-windows.exe" status || goto failed
doskey funes="%~dp0funes-x86_64-windows.exe" $*
echo Search: funes recall "question"
echo Import: funes index "%FUNES_HOME%\inbox"
cmd.exe /d /k
exit /b 0
:missing
echo Check work\inbox and the Funes executable.
pause
exit /b 1
:failed
echo Funes failed. Check messages above.
pause
exit /b 1
