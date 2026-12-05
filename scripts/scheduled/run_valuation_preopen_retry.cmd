@echo off
setlocal EnableExtensions
set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..\..") do set "REPO_ROOT=%%~fI"
cd /d "%REPO_ROOT%" || exit /b 1
set "PYTHON=%REPO_ROOT%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" exit /b 2
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
rem 先更新同一份官方年曆；失敗時仍執行主程式，保留阻擋收據。
"%PYTHON%" "%REPO_ROOT%\scripts\scheduled\run_official_calendar_cache_refresh_daily.py" --cache-root "%REPO_ROOT%\output\paper_execution_eod_replay\calendar_cache" --status-root "%REPO_ROOT%\output\v4_ml_forward_scheduler\calendar_cache_refresh"
"%PYTHON%" "%REPO_ROOT%\scripts\scheduled\run_valuation_preopen_retry.py"
exit /b %ERRORLEVEL%
