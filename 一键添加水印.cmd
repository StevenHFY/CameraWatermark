@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
where py >nul 2>&1
if not errorlevel 1 (
  py -3 "%~dp0watermark.py" --choose --open-output %*
) else (
  python "%~dp0watermark.py" --choose --open-output %*
)
if errorlevel 1 pause

