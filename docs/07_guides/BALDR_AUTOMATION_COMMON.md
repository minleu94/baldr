# Baldr 排程共用查核流程

先執行 `.\.venv\Scripts\python.exe scripts\inspect_scheduled_task_registration.py` 盤點工具涵蓋的 25 項具名工作，再用 `Get-ScheduledTask` 與 `Get-ScheduledTaskInfo` 補齊主機上名稱含 baldr 的工作。2026-12-23 主機基準為 32 項、24 啟用、8 停用。停用項含 `baldr-credit-candidate-preopen-retry`、Decision Evidence capture、Forward Outcomes、Direct ML 維護、ML Promotion Evidence、ML Promotion Authority、ML Allocation Copilot 與 ML Allocation Forward。已知 `baldr-decision-evidence-capture-daily` 的停用排程格式差異保留原紀錄。若查詢受沙盒限制，記 `UNKNOWN (sandbox_query_restricted)` 並回查不可變收據。

按已啟用任務比較 `NumberOfMissedRuns`、上次執行和同批收據。自上次成功查核起查 System log 的 User32 1074，並用登入紀錄與排程時窗核對。首次發現正值、計數增加、新重啟事件或實質新影響時通知，依任務與計數及重啟 EventRecordID 去重。補查前次晨報或晚報缺席期間。漏跑判定須核資料日與收據，依政策停用的工作保留歷史狀態。

只讀 PROJECT_SNAPSHOT.md 頂部與 BALDR_SCHEDULED_AUDIT_RUNBOOK.md 相關節次，遇設定差異再讀 SCHEDULE_OPERATIONS_AND_MIGRATION.md。受控 Python 檢查使用 `scripts/run_bounded_qa.py`。更新 memory.md 時保留最新基準、上次成功查核時間、告警去重資訊及未解除問題（<4KB）。
