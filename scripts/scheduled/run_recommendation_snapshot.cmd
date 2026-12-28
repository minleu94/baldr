@echo off
setlocal EnableExtensions

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..\..") do set "REPO_ROOT=%%~fI"
cd /d "%REPO_ROOT%" || exit /b 1

set "PYTHON=%REPO_ROOT%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"
if "%BALDR_WAIT_TPEX_RECOVERY%"=="1" (
  "%PYTHON%" "scripts\scheduled\retry_missing_tpex_before_freshness.py" --wait
  if errorlevel 1 exit /b 2
)
if "%DATA_ROOT%"=="" set "DATA_ROOT=F:\Min\Python\Project\FA_Data"
if "%OUTPUT_ROOT%"=="" set "OUTPUT_ROOT=%DATA_ROOT%\output"
if "%CURRENT_OBSERVED_SOURCE_OUTPUT_ROOT%"=="" set "CURRENT_OBSERVED_SOURCE_OUTPUT_ROOT=%OUTPUT_ROOT%"
if "%MAX_STOCKS%"=="" set "MAX_STOCKS=200"
if "%TOP_N%"=="" set "TOP_N=50"
if "%FORWARD_CANDIDATE_OUTPUT_ROOT%"=="" set "FORWARD_CANDIDATE_OUTPUT_ROOT=%REPO_ROOT%\output\forward_position_thesis"
if "%FORWARD_THESIS_POLICY_PATH%"=="" set "FORWARD_THESIS_POLICY_PATH=%REPO_ROOT%\output\forward_position_thesis\policies\paper-machine-thesis-benchmark-v1_2026-09-08-approved-v1.json"

set "FORWARD_ARGS=--forward-candidate-output-root "%FORWARD_CANDIDATE_OUTPUT_ROOT%""
if not "%FORWARD_THESIS_POLICY_PATH%"=="" set "FORWARD_ARGS=%FORWARD_ARGS% --forward-thesis-policy-path "%FORWARD_THESIS_POLICY_PATH%""
if not "%FORWARD_CALENDAR_CACHE_PATH%"=="" set "FORWARD_ARGS=%FORWARD_ARGS% --forward-calendar-cache-path "%FORWARD_CALENDAR_CACHE_PATH%""
if not defined EXPORT_PAPER_FROZEN_SOURCE set "EXPORT_PAPER_FROZEN_SOURCE=1"
set "PAPER_FROZEN_EXPORT_ARGS="
if "%EXPORT_PAPER_FROZEN_SOURCE%"=="1" set "PAPER_FROZEN_EXPORT_ARGS=--export-paper-frozen-source"

"%PYTHON%" "scripts\scheduled\run_scheduled_recommendation_snapshot.py" --data-root "%DATA_ROOT%" --output-root "%OUTPUT_ROOT%" --current-fundamental-source-root "%CURRENT_OBSERVED_SOURCE_OUTPUT_ROOT%" --max-stocks "%MAX_STOCKS%" --top-n "%TOP_N%" --refresh-official-calendar %FORWARD_ARGS% %PAPER_FROZEN_EXPORT_ARGS%
exit /b %ERRORLEVEL%
