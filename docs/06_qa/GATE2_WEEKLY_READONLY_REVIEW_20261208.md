# Gate 2 唯讀週摘要接線與驗證（2026-12-08）

## 實作與界線

現有 `baldr-v2-2-weekly-collection` controller 在 core exit 0 且 sidecar record 讀回一致時，依 collection 的期間讀取既有每日 Evidence terminal 原件，於獨立的專案 output create-only 發布人工審閱用 Markdown。每日收據的 schema、任務、run ID、日期、時間及 exit 型別均檢查，保留失敗、degraded、未確認與來源 hash；重複 JSON key、來源不安全旗標、過大／過多收據或缺件不變成成功。週報不獨立核實 scheduler instance、也不寫 Evidence、Paper 或市場 DB，不記錄 Owner 決定。

同次 controller terminal 的 `weekly_evidence_review` 記錄 `created`／`failed`／`skipped` 與相應 path、SHA 或原因。摘要失敗保留既有 core exit；CMD 後續工作也可能影響 Windows Task 最終結果。路徑、核對及人工流程依[每週 Runbook](../07_guides/V2_2_WEEKLY_REVIEW_RUNBOOK.md#3-每週固定操作順序)。未修改 Scheduler 的註冊與觸發時間；首次自然週報尚待觀察，不因隔離預覽推定成功。

## 真實原件的隔離預覽

唯讀核對 `weekly_2556a39fe3c348f083d5be2edbb669c6` terminal 原 bytes，SHA-256 `41f3d7b6bb62d72ebfe86ef6a70c8da4e3a548a0755c3aa1b10e675617d84b2d`，其 core 的 `readback_status=verified`、exit 0。用該 collection record 與原每日收據在隔離位置產生 11/30–12/06 預覽，讀回七份日收據：五天 wrapper `failed`／exit 2，兩天 `degraded`／exit 0；行情來源 `degraded`、22 列缺價，預期母體未知。這是 retrospective 摘要，不表示日收據已逐筆完成自然排程 instance 綁定或資料品質已恢復。

預覽路徑 `C:/Users/archi/.codex/visualizations/2026/12/08/01a25805-4e78-7c81-9cee-b176444d1653/gate2-weekly-preview-v2/scheduled/gate2_weekly_reviews/gate2-review-2026-12-06-weekly_2556a39fe3c348f083d5be2edbb669c6.md`；SHA-256 `588396e9c9d4984a7c074c85cfc6adc21063ddd79d79e15e7c09b2a2da7281d7`。本機路徑非可攜共享證據；受控預覽執行收據為同位置下 `gate2-weekly-preview-v2-qa/summary.json`。

## 工程 QA

`gate2-weekly-v4-qa/summary.json` 紀錄受控 Windows Job 編譯通過、`tests/test_gate2_weekly_readonly_report.py` 與 `tests/test_weekly_collection_controller.py` 共 **47 passed**，以及兩個實作檔 mypy 通過。測試涵蓋隔離資料庫與真實週收集子程序的串接、來源原 bytes 不變、缺件／失敗／降級、重複 key、不安全旗標、根目錄重疊、create-only 與週報失敗不改 core exit。

文件一般結構、功能對應與 12 份文件連結檢查通過。另行執行可選的 `check --context-metadata` 未通過：既有 `scheduler_automation` 閱讀路由列出四個 HEAD 中存在的 `.ps1`／`.cmd`，但 `document_context.py` 的 metadata 檢查只接受 `.md`／`.py`。該檢查器與閱讀 selector 本次均未修改；此結果不影響已執行的功能測試，也不能記作 metadata check 通過，原輸出在 `gate2-b07-final-doc-qa/summary.json`。

先前測試依賴具名搬遷時的 live sidecar／locator 持續等於 10 月固定 hash；它們之後自然更新，因此舊身分綁定應拒絕。測試保留原件仍精確吻合時的正向檢查，並在 live 檔案已漂移時核對搬遷原件 hash、實際漂移及兩條舊／新路徑均拒絕；未變更或放寬 runtime 身分驗證。

## 尚待自然觀察與人工工作

12/08 Evidence 仍是 wrapper exit 2，主因與來源限制見 [B07 晚間讀回](B07_OWNER_UNIVERSE_8183_20261208.md#2026-12-08-晚間-evidence-唯讀核對)。12/09 Rule source 已自然 exit 0，但同次 PIT task 因官方 Swagger 連線失敗而 exit 2，詳[B07 盤前讀回](B07_OWNER_UNIVERSE_8183_20261208.md#1208-quick-與-1209-盤前自然讀回)。新版名單生效後的自然 Evidence 及首次自然每週摘要仍應各自查同次收據。六筆研究 Paper 進場身分未證實，sector rotation 的現況 mapping 與歷史可得時間限制仍在；不能以自動彙整或更改顯示來補證據。Gate 2 的真實人工審閱、逐日資料、恢復演練與正式 writer 授權仍依既有條件辦理。
