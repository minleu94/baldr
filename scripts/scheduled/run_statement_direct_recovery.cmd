@echo off
setlocal EnableExtensions
for %%I in ("%~dp0..\..") do set "REPO_ROOT=%%~fI"
cd /d "%REPO_ROOT%" || exit /b 1
set "PYTHON=%REPO_ROOT%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" exit /b 2
if "%DATA_ROOT%"=="" set "DATA_ROOT=F:\Min\Python\Project\FA_Data"
if "%OUTPUT_ROOT%"=="" set "OUTPUT_ROOT=%DATA_ROOT%\output"
"%PYTHON%" "scripts\scheduled\run_t57_direct_recovery_batch.py" --data-root "%DATA_ROOT%" --output-root "%OUTPUT_ROOT%" --scheduled-window --apply --confirm append-verified-missing-fundamentals
exit /b %ERRORLEVEL%
