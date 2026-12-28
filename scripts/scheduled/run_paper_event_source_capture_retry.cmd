@echo off
setlocal EnableExtensions
set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..\..") do set "REPO_ROOT=%%~fI"
cd /d "%REPO_ROOT%" || exit /b 1
set "FORMAL_DAILY_RUNTIME_ENVIRONMENT_FILE=%REPO_ROOT%\output\v4_next_formal\formal_runtime_environment_binding_20261025.json"
if defined BALDR_PYTHON set "PYTHON=%BALDR_PYTHON%"
if not defined PYTHON if exist "%REPO_ROOT%\.venv\Scripts\python.exe" set "PYTHON=%REPO_ROOT%\.venv\Scripts\python.exe"
if not defined PYTHON set "PYTHON=python"
if not defined FORMAL_DAILY_PUBLICATION_ROOT set "FORMAL_DAILY_PUBLICATION_ROOT=%REPO_ROOT%\output\formal_daily_publications"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
rem 13:20 自然補試只擷取原凍結 Paper 來源；既有合格原件由 producer 重用，13:30 起拒絕擷取。
"%PYTHON%" "%REPO_ROOT%\scripts\scheduled\run_paper_event_source_capture_daily.py"
exit /b %ERRORLEVEL%
