@echo off
setlocal EnableExtensions

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..\..") do set "REPO_ROOT=%%~fI"
cd /d "%REPO_ROOT%" || exit /b 1

set "PYTHON=%REPO_ROOT%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"
if "%DATA_ROOT%"=="" set "DATA_ROOT=F:\Min\Python\Project\FA_Data"
if "%OUTPUT_ROOT%"=="" set "OUTPUT_ROOT=%DATA_ROOT%\output"

"%PYTHON%" "scripts\scheduled\run_scheduled_decision_evidence_capture.py" --data-root "%DATA_ROOT%" --output-root "%OUTPUT_ROOT%" --db-path "%DATA_ROOT%\sqlite\twstock.db"
exit /b %ERRORLEVEL%
