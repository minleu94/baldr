# Decision Desk 每日研究快照恢復（台北 2026-12-29）

## 原因與授權

原 baldr-decision-evidence-capture-daily 同時保存快照及 Evidence Event，依既有 Owner 停用政策於 12/03 恢復 Disabled。12/03 當次收據顯示曾新增 2,137 筆研究事件；歷史啟用來源及下游消費尚待查證。21:15 Evidence dry-run 為另一工作。本次 Owner 授權追加 12/28 手動研究快照，並恢復後續自動更新，採獨立 snapshot-only 排程。舊工作維持 Disabled，註冊前後 XML 相同。

## 手動追加與正式讀回

- 來源日與決策快照日 2026-12-28；實際擷取時間 2026-12-29 09:28:36 +08:00。
- snapshot_id dds_45a5aa8ba025ec8a，degraded、14 項 warnings、research_only=true、natural_authority=false、preopen_authority=false、temporal_precision_unproven。
- 原表 77 筆 → 78 筆，所有既有 77 筆逐欄相等，Evidence Event 數量無變動。操作前完整快照表、schema 與版本列另存本機 output/tasks/decision-snapshot-refresh-20261228/snapshot_table_before.json，SHA-256 c0f8e16f5e104ab09b19a6359252a76d08cb170d161c860d79a70475719e5f83。
- 同一 Quick 收據 20261228-25780 為 passed_with_warnings，正式同日正收盤值 1,963 列且 TAIEX 存在。正式唯讀讀回 78 筆，12/28 active snapshot 身分相同。

## 獨立的盤後自動更新

新工作 baldr-decision-snapshot-only-daily 已註冊、Enabled、Ready；NextRun 為台北 2026-12-29 22:30 +08:00，每日固定時區。失敗依 Windows 設定每隔 30 分鐘重試兩次，ExecutionTimeLimit 10 分鐘、IgnoreNew，hidden launcher 保留收據。新 task inspector 單項 configuration_ready=true，原本停用 task 的已知時區格式 mismatch 未修改。原 task XML 完全不變。

執行入口 scripts/scheduled/run_scheduled_decision_snapshot_only.py 與 run_decision_snapshot_only.cmd。只在官方交易日收盤後、同日 Quick 成功或成功含警告、正式資料庫具有同日 TAIEX 與有效股票日價時建立研究快照。取得 canonical writer reservation 後重核時間及資料日期，同日 active 已存在則跳過；repository 寫入在 BEGIN IMMEDIATE 內保護現有日期，避免覆蓋手動資料。收據使用實際擷取時鐘，research_only=true、preopen_authority=false、natural_authority=false，不寫 Evidence Event、策略、Paper、ML 或券商交易。缺件、休市、日期不符或 reservation 失敗有明確終態；不補造歷史自然快照。

每次保存／跳過／失敗於 DATA_ROOT/output/scheduled/decision_snapshot_only 保存具名收據及 latest_status.json。註冊與原 task XML、原表封存與手動保存原始收據位於 repo output/tasks/decision-snapshot-refresh-20261228。

## 驗證結果

- 受控手動保存 rc=0、active=0，舊列相等及證據事件數未變。
- Repository、每日快照服務及排程 inspection 測試 42 passed；新增測試驗證隔離保存、重跑不新增、休市與未知日曆、Quick 過期與盤前阻擋。
- 原排程與註冊合約／Decision Evidence capture 回歸 60 passed。
- compile、quant_guard_linter（精度與 look-ahead）、mypy 定向檢查通過；各 QA active=0。
- 12/28 實際 production read-only Quick preflight 及現有快照讀回，排程選擇器回報 skipped_existing。新註冊單項唯讀讀回 configuration_ready=true、NextRun 22:30 台北、RestartCount=2、RestartInterval=PT30M。
- 第一次自然工作預計台北 12/29 22:30，尚未自然執行。等待同日最新 Quick 達成，核對 latest_status.json、snapshot ID 與正式 DB 原件後才可宣告自然成功。既有其他停用政策及產品 Gate 不變。
