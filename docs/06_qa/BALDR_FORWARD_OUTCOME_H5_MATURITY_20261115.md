# Forward outcome H5 到期補算（2026-11-15）

## 範圍與結果

本報告記錄兩批共 15 筆 `recommendation_included` 事件的 H5 補算。第一批為 2026-11-04 六筆事件；以下表格與來源限制先記錄該批。第二批 Round 12 為 2026-10-29 至 2026-11-03 九筆事件，詳見文末增補。端點均依正式 `daily_prices` 交易日序列截至 2026-11-13 判定，並以 Scrapling 保存的 TWSE 官方 `STOCK_DAY` 原始回應交叉核對。

| 代號 | H5 端點 | close-to-close forward return | 正式列品質 |
|---|---|---:|---|
| 1416 | 2026-11-11 | +4,240 bp | ready / degraded |
| 1568 | 2026-11-11 | -231 bp | ready / degraded |
| 1709 | 2026-11-11 | +351 bp | ready / degraded |
| 1528 | 2026-11-11 | +199 bp | ready / degraded |
| 1410 | 2026-11-11 | +76 bp | ready / degraded |
| 1611 | 2026-11-11 | +220 bp | ready / degraded |

使用既有 `run_scheduled_forward_outcomes` production writer，以六個 exact event ID、`windows=(5,)`、`data_as_of_date=2026-11-13`、完整 cohort identity 限定執行。受控寫入更新既有六列，新增 0 列；讀回確認日期、報酬與品質欄位。正式資料庫備份先以 SQLite backup API 建立，備份完整性 `ok`，SHA-256 為 `2cbbb6bda3a8e4f66e35a98755f80eb0b18c5577d152efd9bba0cd885d7e520e`；寫入後正式庫 `PRAGMA quick_check=ok`。

## 來源限制與警告

Scrapling 保存的官方 TWSE 公司行動結果查詢（除權息、減資、面額變更、停復牌）與處置查詢，在 2026-11-05 至 2026-11-11 沒有這六個代號的命中；逐日 `TWT85U` 也沒有目標列。這是所查官方結果表的事件後核對，不提供發行人首次公告時鐘，也不等於正式事件表已完整建置。

注意交易公告在此區間命中 1416 與 1528，屬監理提醒。TWSE `TWT84U` 顯示 1416 在 2026-11-09 收盤漲停且賣出揭示為 0；2026-11-11 的查詢亦顯示 1416、1528、1709 收盤漲停且賣出揭示為 0。這些是 EOD 鎖漲停觀察，表示不能由 close-to-close 報酬推論可成交性。

六筆正式 outcome 都保留 `corporate_action_source_not_ingested`、`trading_restriction_source_not_ingested`，`data_quality=degraded`。本次 daily-price source bundle 的 `formal_source_contract_eligible=false`，source observation 的 availability 為 unknown、`pit_qualified=false`、`training_eligible=false`。這些列只可作研究用 forward evidence；沒有清除警告、沒有升格為 ML 樣本或績效宣稱，也沒有重建固定 arena bundle 或訓練模型。

## 可追溯收據

- TWSE 原始回應、逐檔收盤交叉核對與事件限制摘要：`F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/outcomes_h5_round11_dryrun/official_sources/`
- formal writer run：`20261114T203444494798Z`；`confirm=true`；6 updates、0 creates；readback 為 ready/degraded。
- SQLite 寫入前備份與雜湊：`F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/outcomes_h5_round11_dryrun/backup/backup_receipt.json`
- 任務紀錄：`output/tasks/nonml-data-completion-20261114/task.json`

## Round 12：9 筆 H5 補算

唯讀盤點找到 9 筆已成熟且 cohort identity 完整的 H5 缺值。以 TWSE 官方 `STOCK_DAY` October／November 原件比對 8 檔股票在 2026-10-29 至 2026-11-10 共 9 個交易日的收盤價，72/72 值與正式行情庫一致；所有 source request 均 HTTP 200。受控 dry-run 9/9 可計算、0 缺進場價、0 缺端點價、0 未成熟，再由正式 producer 更新既有 9 列。

| 事件日 | 代號 | H5 端點 | close-to-close forward return |
|---|---|---|---:|
| 2026-10-29 | 1201 | 2026-11-05 | +364 bp |
| 2026-10-30 | 1201 | 2026-11-06 | -775 bp |
| 2026-10-30 | 1526 | 2026-11-06 | -153 bp |
| 2026-11-02 | 1232 | 2026-11-09 | -366 bp |
| 2026-11-02 | 1235 | 2026-11-09 | +487 bp |
| 2026-11-02 | 1416 | 2026-11-09 | +3,247 bp |
| 2026-11-02 | 1456 | 2026-11-09 | -315 bp |
| 2026-11-02 | 1528 | 2026-11-09 | -706 bp |
| 2026-11-03 | 1233 | 2026-11-10 | -122 bp |

讀回確認 9 列均為 `ready / degraded`，每列仍保留 `corporate_action_source_not_ingested` 與 `trading_restriction_source_not_ingested`。TWT84U 原件顯示 1416 的 2026-11-09 端點為漲停且賣出揭示為 0；該列不能解讀為可成交績效。source bundle 仍 `formal_source_contract_eligible=false`，source availability unknown、PIT/training eligibility=false。這批不具 ML 樣本資格。

- 正式 writer run：`20261114T204526731452Z`；confirm=true；9 updates、0 creates；正式 DB `PRAGMA quick_check=ok`。
- 寫入前 SQLite backup：`F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/outcomes_h5_round12_dryrun/backup/backup_receipt.json`；4,227,637,248 bytes；SHA-256 `df398fb1fc53634879b0c4f85a1be87cba0b9ce78886ada1ae6be10cb8bdb512`；備份 integrity `ok`。
- TWSE 原始回應、價格交叉核對、TWT84U 鎖漲停檢查、dry-run／正式 writer 收據均位於 `F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/outcomes_h5_round12_dryrun/`。
- 固定 arena bundle 未重建，模型未訓練；正式列僅作帶警告的研究用 forward evidence。
