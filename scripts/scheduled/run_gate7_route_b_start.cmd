@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0\..\.."

if "%GATE7_ROUTE_B_CONFIG%"=="" (
    echo [ERROR] GATE7_ROUTE_B_CONFIG is not set.
    exit /b 2
)
if not exist "%GATE7_ROUTE_B_CONFIG%" (
    echo [ERROR] GATE7_ROUTE_B_CONFIG file not found: %GATE7_ROUTE_B_CONFIG%
    exit /b 2
)
if not "%GATE7_ROUTE_B_SPEC%"=="" (
    if not exist "%GATE7_ROUTE_B_SPEC%" (
        echo [ERROR] GATE7_ROUTE_B_SPEC file not found: %GATE7_ROUTE_B_SPEC%
        exit /b 2
    )
)

for %%I in ("%GATE7_ROUTE_B_CONFIG%") do set "GATE7_LOG_DIR=%%~dpI"
set "GATE7_LOG_FILE=%GATE7_LOG_DIR%scheduled_start.log"

powershell.exe -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy RemoteSigned -Command "$OutputEncoding = [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false); try { & '.\scripts\switch_gate7_environment.ps1' -Config $env:GATE7_ROUTE_B_CONFIG -Action Start; exit 0 } catch { [Console]::Error.WriteLine($_.ToString()); exit 2 }" > "%GATE7_LOG_FILE%" 2>&1
set "EXIT_CODE=%ERRORLEVEL%"
exit /b %EXIT_CODE%
