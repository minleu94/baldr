@echo off
setlocal EnableExtensions
for %%I in ("%~dp0..\..") do set "REPO_ROOT=%%~fI"
cd /d "%REPO_ROOT%" || exit /b 1
set "PYTHON=%REPO_ROOT%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" exit /b 2
if "%DATA_ROOT%"=="" set "DATA_ROOT=F:\Min\Python\Project\FA_Data"
if "%OUTPUT_ROOT%"=="" set "OUTPUT_ROOT=%DATA_ROOT%\output"
rem 各來源有獨立補試預算與收據，避免跨入 Quick／交易排程時段。
"%PYTHON%" "scripts\scheduled\run_fundamental_recovery_daily.py" --data-root "%DATA_ROOT%" --output-root "%OUTPUT_ROOT%" --confirm append-verified-missing-fundamentals
exit /b %ERRORLEVEL%
