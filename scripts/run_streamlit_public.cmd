@echo off
setlocal

set "PROJECT_ROOT=%~1"
set "PORT=%~2"
set "LOG_FILE=%~3"

if "%PROJECT_ROOT%"=="" set "PROJECT_ROOT=%~dp0.."
if "%PORT%"=="" set "PORT=8501"
if "%LOG_FILE%"=="" set "LOG_FILE=%PROJECT_ROOT%\logs\streamlit-public-%PORT%.out.log"

cd /d "%PROJECT_ROOT%"
python -m streamlit run app.py --server.address 127.0.0.1 --server.port %PORT% > "%LOG_FILE%" 2>&1
