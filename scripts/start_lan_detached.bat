@echo off
setlocal
cd /d "%~dp0.."
if not exist "logs" mkdir "logs"
set "RUNNER=%TEMP%\docnode_streamlit_8501.cmd"
>"%RUNNER%" echo @echo off
>>"%RUNNER%" echo cd /d "%CD%"
>>"%RUNNER%" echo python -m streamlit run app.py --server.address 0.0.0.0 --server.port 8501 ^> "logs\streamlit-8501.out.log" 2^>^&1
start "Document Node Extraction Assistant" /min cmd /d /k "%RUNNER%"
echo.
echo Started Document Node Extraction Assistant in a minimized server window.
echo Local:   http://localhost:8501
echo LAN:     http://192.168.1.144:8501
echo Log:     %CD%\logs\streamlit-8501.out.log
echo.
echo Keep the minimized server window open. Closing it stops the app.
endlocal
