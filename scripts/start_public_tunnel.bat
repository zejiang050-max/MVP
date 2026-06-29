@echo off
setlocal

cd /d "%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_public_tunnel.ps1" %*
exit /b %ERRORLEVEL%

endlocal
