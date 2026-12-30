@echo off
setlocal
pwsh.exe -NoProfile -File "%~dp0build-exe.ps1"
exit /b %errorlevel%
