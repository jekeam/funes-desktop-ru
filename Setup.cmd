@echo off
setlocal
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
powershell.exe -NoProfile -File "%~dp0Setup.ps1"
if errorlevel 1 pause
