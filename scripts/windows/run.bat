@echo off
setlocal
REM Zero-admin launcher for Global Memory Industry Intelligence System (localhost only: 127.0.0.1:8000)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
endlocal
