# 後端優化交接：Gemini 接手

**狀態：本聊天依使用者要求暫停，後端優化計畫尚未全部完成。** 本文件彙整截至 2026-12-08 台灣時間約 09:21 的狀態；接手時先重新讀取 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md)、[後端優化計畫](../01_architecture/BACKEND_OPTIMIZATION_PLAN.md)、`AGENTS.md`／共用安全規則及相應 Scoped SSOT，並重新核對工作樹、時鐘與最新收據。原 task 狀態在 `output/tasks/backend-optimization-continuation-20261207/task.json`，已設為 paused；接手應遵守單一 owner 規則，不和原聊天同時寫該狀態。

## 已完成且需保留

- B03 更新狀態 reader 收斂及 B04-A TPEx 逐列讀回優化已實作；12/07 自然 Quick 的同次 TPEx publisher 發布 858 列、4.127 秒，但來源資格欄位仍為 false，不等於正式來源接受。[B09](B09_BACKEND_INTEGRATION_20261205.md)
- B04-B 技術指標增量快讀及 CSV／SQLite 最新日期失配守衛已實作；隔離三組對照中位數 280.517→219.418 秒，輸出 hash 一致，增加約 2.51 GB 讀取。守衛只檢最新日，不證明歷史值一致。[QA](B04B_TECHNICAL_INCREMENTAL_20261207.md)
- B02 個股報告共用同次持倉投影；隔離兩股中位數改善約 15%–16%，未達建議的 20% 起點。B06 歷史 replay 一次分組逐股輸入，合成 scorer 三組對照約快 42%–44%；自然推薦尚未驗。[B02 QA](B02_STOCK_REPORT_DIAGNOSTIC_20261207.md) · [B06 QA](B06_REPLAY_DATA_PREPARATION_20261207.md)
- B08 修復四均線全空舊日期別名，並優化 next-open 撮合逐列讀取。三個新程序兩股隔離回測端到端中位數改善約 31%–38%，逐筆回歸及實際合成回測保存重開等 **146 passed**。修改來源為 `backtest_module/broker_simulator.py`，對應測試 `tests/test_single_backtest_row_iteration.py`；新版來源 SHA `cb16a73147756be4b196a9d4593fd43e5acb05be81bf76924819f08ffc8c3517`。既有保存件不重寫。[QA](B08_MA_BACKTEST_DATE_ALIAS_20261207.md)
- 推薦保存／forward reader 的 Windows 長路徑修正、Rule source 同次離線日曆觀測，以及技術指標→推薦保存重開、更新總覽→報告來源更新讀回的有限整合均已完成；不等於完整 Main、實際 forward 發布或固定 EXE 驗收。[長路徑 QA](RECOMMENDATION_WINDOWS_LONG_PATH_20261207.md) · [B09](B09_BACKEND_CONTINUATION_20261208.md)

## 剩餘工作，依優先序

1. **B05：千檔篩選 p95。** 現版固定母體篩選 p95 為 329.877 ms，原門檻是嚴格 `< 300 ms`。多種原型曾在小樣本達標，但純 Python 候選接入後的 warm p95 仍為 313.199 ms，收益有限而已撤回；現有 repository source SHA 已恢復 `b37e22c79eced89fb2dd8c36d619f2a54184fa621f79b7b9a96c208614a49c71`。原生候選需先證明與 `os.lstat` 的權限／分享／錯誤與逐次檢查語意、可攜打包、取消和來源變動等價，不能把原型 p95 當成產品通過。固定封存 fixture 在 `C:/t/p01_b3mrz9_8/`，只讀使用；核對 [B05 QA](B05_TECHNICAL_UNIVERSE_20261207.md) 的來源與 store pins，再按原控制器執行五 cold／一 warm、翻頁／篩選／排序各 30 次，以及 selected／unselected tamper、junction、取消、重入與 fresh-I/O 順序。不得用無失效邊界的檔案狀態快取跳過來源、bytes／SHA 或安全檢查。
2. **B07：自然 Rule／Evidence 與 health 身分。** 使用者已核准只移除 `8183`，新的 1,931 檔 baseline 已新增並核對，自 2026-12-09 生效，舊版保留；不得再改名單或重寫行情。12/08 08:00 自然 Rule 仍用舊版且因 `8183` blocked。上次唯讀 Task Scheduler 顯示台灣時間 12/08 20:20 Quick、21:15 Evidence，以及 12/09 08:00 會呼叫 Rule 的 PIT 盤前 task；接手時重新讀取排程，按同次 run ID、來源日期與 hash 查看自然收據。**12/08 Evidence 早於新名單生效，不能當作 12/09 新版驗收。** 12/09 仍須核新 baseline 實際被選用、T-1 行情足夠、Rule bundle 與後續 Evidence 自然成功。12/07 health 另有 `health_baseline_identity_unverified`，須獨立確認；相關 health 檔已有其他未提交工作，不得覆寫或降低來源資格。[版本、日曆與排程 QA](B07_OWNER_UNIVERSE_8183_20261208.md)
3. **B09：同版整合與交付邊界。** 已有隔離技術指標→推薦保存重開、狀態→報告更新讀回、回測→研究保存重開；仍未完成完整 Main 使用旅程、實際 forward 完整發布或固定來源 EXE 同版驗證。後續先核各卡來源、策略／撮合 source hash、保存與重新開啟，再依原固定來源／依賴鎖建置和驗證；不可將工作樹測試包冒充固定 commit。已有候選、正式資料、使用者狀態及其他聊天的變更不得覆蓋。[B09](B09_BACKEND_CONTINUATION_20261208.md) · [可攜版規範](../07_guides/PORTABLE_WINDOWS.md)
4. **後續可選改善與範圍。** B02 的收益仍低於建議 20%，是否再開卡應先有可重現瓶頸及原 DTO／持倉一致性證據；B06 自然推薦與 B04-B 自然 Quick 尚不能由合成測試推論。這些項目與正式資料品質／PIT 資格分開判讀。[計畫與驗收](../01_architecture/BACKEND_OPTIMIZATION_PLAN.md)

## 接手安全與驗證

- 工作樹還有多個使用者／其他聊天未提交檔案；不要 reset、revert、清理、stage 或 commit 非本任務變更。Stage、commit、push、發布與正式資料寫入依共用規則及使用者已授權範圍處理；不得假設一般優化授權涵蓋它們。
- `F:/Min/Python/Project/FA_Data` 是正式資料根；除已完成、使用者具名核准的 1,931 檔新版本外，其他寫入、回填、migration、重建或清理需明確授權與精確範圍。`output`／`dist`／`.t` 為 junction，先核實實際目標。
- Windows Python 驗證使用 `.venv/Scripts/python.exe scripts/run_bounded_qa.py`，同一工作區序列執行；8 GiB Job committed memory、最多 12 程序、啟動前至少 8 GiB 可用 RAM。每次確認 Job 自然排空、剩餘 PID 0、handles 關閉及共用鎖釋放後再開下一輪；pytest 使用全新 `--basetemp`，不清理不明目錄。
- QA 原始輸出在 `C:/Users/archi/.codex/visualizations/2026/12/06/01a24aec-7d46-7a50-b34c-1639a22e68e9/`。此位置是本機證據，不是可移植的正式資料；具名收據及 hash 在各 QA 正文。最後一輪 quant guard 與變更 AST 差異檢查通過，但只涵蓋工具支援模式，不證明所有 PIT 與金融正確性。
