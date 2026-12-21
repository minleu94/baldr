@echo off
setlocal EnableExtensions EnableDelayedExpansion

REM ============================================================================
REM Forward 前瞻市場事件 Stage 1 每日影子擷取候選腳本（零 SQLite 寫入）
REM
REM 安全聲明：
REM 1. 本腳本僅為排程候選檔案，不會自動註冊 Windows Task Scheduler。
REM 2. 僅呼叫 scripts.capture_prospective_market_events_shadow 寫入獨立影子目錄
REM    （create-only 原件 + SHA-256 manifest），絕不寫入正式 FA_Data SQLite。
REM 3. 回滾方式：停用排程並保留本機影子原件與收據供稽核。
REM
REM 用法（皆為選用參數）：
REM   run_forward_shadow_stage1_daily.cmd [SHADOW_OUTPUT_ROOT] [CAPTURE_DATE]
REM 環境變數覆寫：
REM   BALDR_PYTHON              指定 Python 執行檔路徑
REM   BALDR_SHADOW_OUTPUT_ROOT  指定獨立影子輸出目錄
REM   BALDR_CAPTURE_DATE        指定擷取日期（YYYY-MM-DD，台北時區）
REM ============================================================================

for %%I in ("%~dp0..\..") do set "REPO_ROOT=%%~fI"
set "PYTHONPATH=%REPO_ROOT%"

if not "%~1"=="" (
    set "SHADOW_OUTPUT_ROOT=%~1"
) else if not "%BALDR_SHADOW_OUTPUT_ROOT%"=="" (
    set "SHADOW_OUTPUT_ROOT=%BALDR_SHADOW_OUTPUT_ROOT%"
) else (
    set "SHADOW_OUTPUT_ROOT=%REPO_ROOT%\output\forward_shadow\prospective_market_events"
)

REM 防呆：禁止指向任何 .db / .sqlite 檔案路徑
echo "%SHADOW_OUTPUT_ROOT%" | findstr /I /R "\.db\"$ \.sqlite\"$ \.sqlite3\"$" >nul
if not errorlevel 1 (
    echo [ERROR] SHADOW_OUTPUT_ROOT 不可指向 SQLite 資料庫檔案：%SHADOW_OUTPUT_ROOT%
    exit /b 10
)

if not "%BALDR_PYTHON%"=="" (
    set "PYTHON_EXE=%BALDR_PYTHON%"
) else if exist "%REPO_ROOT%\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=%REPO_ROOT%\.venv\Scripts\python.exe"
) else (
    set "PYTHON_EXE=python"
)

if not "%~2"=="" (
    set "CAPTURE_DATE=%~2"
) else if not "%BALDR_CAPTURE_DATE%"=="" (
    set "CAPTURE_DATE=%BALDR_CAPTURE_DATE%"
) else (
    for /f "usebackq delims=" %%D in (`"%PYTHON_EXE%" -c "from datetime import datetime; from zoneinfo import ZoneInfo; print(datetime.now(ZoneInfo('Asia/Taipei')).date().isoformat())"`) do set "CAPTURE_DATE=%%D"
)

if "%CAPTURE_DATE%"=="" (
    echo [ERROR] 無法解析台北時區 CAPTURE_DATE，請確認 Python 環境。
    exit /b 11
)

set "LOG_DIR=%REPO_ROOT%\output\forward_shadow\logs"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"
set "LOG_FILE=%LOG_DIR%\stage1_%CAPTURE_DATE%.log"

echo [%DATE% %TIME%] 開始執行 Stage 1 影子擷取：date=%CAPTURE_DATE% output=%SHADOW_OUTPUT_ROOT% >> "%LOG_FILE%"

pushd "%REPO_ROOT%"
"%PYTHON_EXE%" -m scripts.capture_prospective_market_events_shadow ^
    --output-root "%SHADOW_OUTPUT_ROOT%" ^
    --capture-date "%CAPTURE_DATE%" >> "%LOG_FILE%" 2>&1
set "EXIT_CODE=%ERRORLEVEL%"
popd

echo [%DATE% %TIME%] 結束 Stage 1 影子擷取：exit_code=%EXIT_CODE% >> "%LOG_FILE%"
exit /b %EXIT_CODE%
