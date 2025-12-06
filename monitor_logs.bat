@echo off
REM CXLLM Log Monitor (Windows Batch Version)

title CXLLM Live Log Monitor

echo ================================================================================
echo CXLLM Live Log Monitor
echo ================================================================================
echo.
echo Monitoring CXLLM system logs in real-time...
echo Press Ctrl+C to exit
echo.
echo ================================================================================
echo.

REM Check if Python is available and use Python script
python --version >nul 2>&1
if %errorlevel%==0 (
    python monitor_logs.py
    exit /b
)

REM Fallback: Try to tail log files with PowerShell
set LOG_DIR=c:\Users\darkt\cxllm\logs\system_logs

if exist "%LOG_DIR%" (
    echo Looking for latest log file...
    for /f "delims=" %%i in ('dir /b /o-d "%LOG_DIR%\*.log" 2^>nul ^| findstr /n "^" ^| findstr "^1:"') do set LATEST_LOG=%%i
    set LATEST_LOG=%LATEST_LOG:~2%

    if defined LATEST_LOG (
        echo Following: %LOG_DIR%\%LATEST_LOG%
        echo.
        powershell -Command "Get-Content -Path '%LOG_DIR%\%LATEST_LOG%' -Wait -Tail 50"
    ) else (
        echo No log files found yet. System may still be starting...
        echo.
        echo Please check that CXLLM is running with:
        echo   python src\main.py
    )
) else (
    echo Log directory not found: %LOG_DIR%
    echo.
    echo Please ensure CXLLM is running.
)

pause
