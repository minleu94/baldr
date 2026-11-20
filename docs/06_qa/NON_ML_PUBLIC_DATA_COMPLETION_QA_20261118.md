# 非 ML 公開資料補齊與更新鏈修復 QA（2026-11-17–18）

## 2026-11-19 選股空態符號複核

- 使用者提供的三張版面圖是設計示意。工作樹已有部分步驟導覽、條件捷徑、漏斗條、持倉操作收合及 Paper 三張狀態卡，三張圖所示的完整雙欄工作區、四分頁合併與 Paper 淨值比較圖尚未全部實作。
- 選股來源共用空態的符號組合及文字徽章、選股歡迎區的符號拼貼與產業題材未選取提示的裝飾圖示已隱藏，原文字、狀態與動作保留。檢索 `ui_qt` 的 Python、HTML、JS、QSS、CSS 和 QML 字元來源；語意狀態、圖例、工具提示及既有圖片資產未作全面逐畫面驗收。
- 受控 Qt 測試 `220 passed, 2 deselected`，兩項重型選股來源測試在前一輪分別通過；更新頁 QA `24 passed, 4 skipped`；核心 mypy 為 1,178 檔無錯誤；本輪修改 Python 檔 `py_compile` 通過。原始收據位於本機 `output/tasks/ui-symbol-audit-20261119/`。

## 2026-11-19 個股研究與選股複核

- 依現有報告 DTO 恢復基本面圖與原值表，候選長期財報及籌碼 SQL 尚未驗證來源單位、資料版本與可得時間，不接入一般畫面。已保存推薦來源以背景工作讀取，錯誤與空清單分開，重新載入時不沿用舊清單；保存快照不補讀目前來源。
- 選股流程展開入口恢復，漏斗圖條在來源忙碌、失敗或不可用時清除，內容相同的刷新沿用原圖條。Paper 狀態摘要維持可見；持倉的已保存健康評估保留在可展開區。
- 本機受控測試中，個股研究來源、推薦契約及更新頁測試組 `277 passed`，選股測試 `36 passed, 2 deselected`，持倉與個股研究畫面測試 `219 passed`。最後修改後的個股研究與選股定向回歸 `158 passed`。更新頁 QA 為通過 24、失敗 0、跳過 4，八個核心套件 mypy 檢查 1,178 檔無錯誤，修改的 Python 檔 `py_compile` 通過。
- 其中一次合併 Qt 測試在 deferred delete 發生 native access violation，保留原始失敗收據，分組測試另行執行。選股真實 composite 與月營收來源各自通過。首次月營收 fixture 因本輪測試用的資料根經過 junction 而被原路徑防護拒絕，改用一般暫存目錄後通過。短期限診斷曾在來源 fixture 重驗階段超時；原始記錄保存在本機 `output/tasks/gemini-ui-review-20261119/`。

## Gemini 交接複核

- 正式與隔離 Paper SQLite 的 52 筆快照、228 筆部位及空的快照收據表逐列一致，兩邊的 `quick_check` 均為 `ok`。手動登錄帳沿既有私人交易路徑，複核使用私人儲存路由及合成資料測試。
- Windows 於 11/18 的最近一次 Quick Update、Freshness、官方市場事件、推薦快照及 ML Arena ODL 前瞻收集工作執行碼皆為 0。當日 Evidence 收據為 `dry_run=true`、`writes_evidence_db=false`、`exit_code=0`，業務狀態仍為 `degraded`。Paper 退回 11/16 的快照，11/18 適用日曆原件在台北 08:30 決策截點之後才擷取。7/12 健康基線缺 1325、1326、1435、1569、1721，待補可驗來源及人工健康欄位。當日收據保留原判定，Gate 2 待簽認。
- 正式市場庫與技指寫前快照均為 `quick_check=ok`。逐鍵比對 1,009 檔、696,773 列，確認新增 7,063 鍵，既有四個揭示價量欄維持原值。2024 年 110 個由有值轉空的 MA20 全落在 14 列原始 OHLC 缺件導致的連續 20 筆暖機未滿範圍。DEMA30 的寫前後差異跨到 2026 年，完整前綴與既有增量暖機的數值應依各自來源口徑判讀。本輪未重跑每個指標欄的計算。
- `company_master` 共 1,952 筆，`pit_eligible` 全為 0。Q3 已入舊季報表的現況來源共 64,977 筆／1,947 檔，均為 `degraded`、公告日空白。歷史因子讀取依來源排除這批資料，現況研究仍沿原現況表讀取。2330、2317、2382 正式庫抽驗均排除現況 HTML 列。
- `broker_flows` 的兩個時間欄位已存在，唯讀複核時 1,347,596 筆皆未填時間。新版同步於新增及變更時記錄台北同步時間及次一曆日可得下界，原值重試保留原時間。本輪只用隔離測試寫入，正式庫採唯讀檢查。
- Paper F: 遷移驗證初次因市場來源的空 WAL 在首次讀取時出現而拒絕。調整後先建立唯讀 SQLite 讀取快照，再前後核對 DB、journal 與 WAL 的指紋。實機 `--verify-scope-relocation` 回傳 `verified_read_only_relocation_inputs`。這次驗證未啟用排程及遷移 writer。
- 最終定向 pytest 通過 747 項，跳過 1 項。更新頁驗證腳本通過 24 項、失敗 0 項、跳過 4 項。核心八個套件的 mypy 檢查 1,177 個來源檔，無錯誤。改動的 Python 檔均通過 `py_compile`。各次 Windows Job 都有上限讀回及零程序殘留。原始輸出保存於本機 `output/tasks/gemini-followup-20261118/`。

## 摘要與結論

本階段以單一 writer 完成 Baldr 非 ML 公開資料補齊、更新鏈阻塞根因修復與畫面讀回驗證；`twstock.db` 全庫 `PRAGMA quick_check=ok`，C／F 槽可用空間維持於 `121.75 GiB`／`253.42 GiB`（高於 110／210 GiB 提醒線與 100／200 GiB 停止線）。

---

## 一、 工程根因修復

1. **交易日曆年底跨年解析修復（`data_module/official_trading_calendar.py`）**
   - **根因**：TWSE OpenAPI `holidaySchedule` 在年底切換至 2027 年後忽略 `queryYear=115`，回傳 `2027 != 2026`，且本機 `calendar_cache` 的 2026 快取已逾 freshness 期效，導致 `UpdateService` 無法解析 `2026-11-16`、`2026-11-17` 及後續交易日。
   - **修復**：保留既有 OpenAPI 與所有 fail-closed 驗證機制，當 OpenAPI 回傳 `year mismatch` 時改查 TWSE 官方 RWD 年度端點（`https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?date={year}0101&response=json`）並重驗年份與 `source_hash`。已實測解析 `2026-11-16`、`2026-11-17` 與 `2026-11-18`。
2. **舊修復收據 custody 阻塞修復（`data_module/revision_custody_relocation.py`）**
   - **根因**：`F:\Min\Python\Project\FA_Data\output\scheduled\{excluded_daily_price_repair_receipts,formal_market_repair_receipts,historical_session_repair_receipts}\20260923_run01` 中未固定 hash 的 `sqlite_before.db` 備份檔先前已移除，而 `_validate_marker_directory` 使用集合相等（`actual != allowed`），導致 `UpdateService` 寫入 `daily_prices`、`market_indices`、`technical_indicators` 時觸發 `revision_custody_unlisted_run_entry`。
   - **修復**：不更動 `accepted_revision_custody_20261022.json` SHA-256 pin，改為嚴格拒絕任何未列舉檔案（`actual_folded ⊆ folded`）、維持 `rollback_receipt.json` 拒絕、且強制要求全部 SHA-256 固定 JSON 與目錄存在並通過雜湊校驗。
3. **個股研究報告 TDCC 新舊版本覆寫修復（`app_module/stock_research_report_service.py`）**
   - **根因**：`StockResearchReportReadService._read_market_ownership` 在 `include_current=True` 時，會用較舊的 `2026-10-22` current-observed 候選無條件覆蓋已入庫的較新 SQLite `tdcc_shareholding`（`2026-11-13`）。
   - **修復**：僅在 SQLite 無資料或候選 `data_as_of >= existing_date` 時才覆蓋，確保現況報告讀回最新的 `2026-11-13` TDCC 資料。

---

## 二、 正式資料庫（`twstock.db`）寫入與讀回狀態

寫前已建立一致性快照 `output/tasks/nonml-public-data-completion-20261117/backups/twstock.db.pre_20261116_1117_price_index_tech.bak`、`twstock.db.pre_tdcc_10week_20261117.bak` 與 `twstock.db.pre_group1_20261116_1117.bak`（`4,936,278,016` bytes，`quick_check=ok`），並保留既有 3 份 BaldrStorage 快照未刪除。

| 資料表 | 最新日期／期別 | 總筆數 | 本輪新增／更新說明 | 畫面／服務讀回實證 |
|---|---|---:|---|---|
| `daily_prices` | **`2026-11-17`** (`3,140` 日) | `5,405,195` | 經 `UpdateService` 補入 `11/16`（1,977 鍵，與官方 4 碼候選 0 遺漏）與 `11/17`（1,966 鍵） | `StockResearchReportReadService("2330")` 讀回 `2026-11-17` 收盤 `2170.0`；`MarketBreadthService(2026-11-17)` `advancing=397, declining=1451` |
| `technical_indicators` | **`2026-11-17`** (`3,140` 日) | `5,397,970` | 以 `start_date='2026-11-13'` 補齊 `11/16`（1,967 列）與 `11/17`（1,956 列），同步 `all_stocks_data.csv`（1,976 檔成功、0 失敗） | `UpdateService.check_data_status()` 顯示 `2026-11-17` |
| `market_indices` | **`2026-11-17`** (`3,140` 日) | `3,140` | `11/16`（`41,040.08`）、`11/17`（`40,092.11`） | `TaiexHistoryReader.read(2026-11-17)` 讀回 60 bars、最新收盤 `40,092.11` |
| `industry_indices` | **`2026-11-17`** (`3,140` 日) | `214,608` | `11/16` 與 `11/17` 各 75 筆，與官方候選 0 差異 | `IndustryStrengthService.latest_available_date()` = `2026-11-17` |
| `broker_flows` | **`2026-11-17`** (`266` 日) | `1,340,753` | 經 `update_broker_branch` + `sync_source_to_sqlite` 同步 `11/16`–`11/17`（+13,731 列），保留 Top-50 聯集口徑 | 落後解除；完整分點歷史仍無免費來源（TWSE E-Shop 需 NT\$80,000／月） |
| `institutional_flows` | **`2026-11-17`** (`55` 日) | `1,319,210` | 新增 `2026-09-09`–`2026-11-17` 共 45 日 `1,089,738` 列（70/70 端點 0 錯誤）；`available_date=NULL`、`quality=degraded` | `StockResearchReportReadService("2330")` 現況模式讀回 `2026-11-17`（PIT 模式安全排除） |
| `credit_transactions` | **`2026-11-17`** (`55` 日) | `122,084` | 新增 `2026-09-09`–`2026-11-17` 共 45 日 `99,921` 列；TWSE `trading_units` / TPEx `lots` 分開、`available_date=NULL`、`quality=degraded` | `StockResearchReportReadService("2330")` 現況模式讀回 `2026-11-17`（PIT 模式安全排除） |
| `tdcc_shareholding` | **`2026-11-13`** (`11` 週) | `44,884` | 新增 `2026-09-11`–`2026-11-13` 共 10 週 `40,837` 列（排除 69+4 隔離列）；`publication_at=NULL`、`available_date=2026-11-18`、`quality=degraded` | `StockResearchReportReadService("2330")` 現況模式讀回 `2026-11-13` |
| `fundamental_current_observations` | **`2026-Q3`** (`10` 期) | `414,417` | 新增 `2026-Q3` MOPS 現況 `79,498` 列（1,973 檔）；`aggregate_feature_eligible=0`、現金流 `basis_verified=0` | `StockResearchReportReadService("2330")` 現況模式含 `2026-Q3` |
| `fundamental_monthly_revenues` | **`2026-10`** (`151` 期) | `251,976` | 原樣保留 `7848`（`2025-07..2026-10` 共 16 筆 `observed`）與 `719` 筆舊 `degraded` 例外 | `2026-11` 尚未到申報期 |

---

## 三、 2024 年初補價 1,009 檔技術指標全範圍影子驗證

- **產品暖機口徑**：`TechnicalIndicatorJob` 預設增量模式使用 `incremental_lookback_days=120` + `warmup_sessions=60`（僅 `force_all=True` 採全前綴）。
- **全範圍 1,009 檔影子比對**（`output/tasks/nonml-public-data-completion-20261117/tech_2024_shadow_diff/full_1009_summary.json`、`full_1009_column_diff_summary.csv`、`rollback_plan.md`）：
  - `20240102–20240110` 缺 `MA20` 6,842 列、`DEMA30` 6,571 列（共 7,063 筆補價鍵未覆寫入正式 `technical_indicators`）。
  - `20240111` 後與全前綴比對：`MA20` 671,771 格中有 18,302 格差異 `> 1e-9`；`DEMA30` 658,289 格中有 394,345 格差異 `> 1e-9`。待產品／Tech Lead 裁決正式暖機口徑後，再依 `rollback_plan.md` 執行受控補算。

---

## 四、 驗證收據

- `.\.venv\Scripts\python.exe -m py_compile app_module/stock_research_report_service.py data_module/official_trading_calendar.py data_module/revision_custody_relocation.py`：通過。
- `.\.venv\Scripts\python.exe -m pytest tests/test_revision_custody_relocation.py tests/test_official_trading_calendar.py tests/test_stock_research_report_service.py -q -o addopts=`：**`77 passed, 1 skipped in 4.75s`**。
- `.\.venv\Scripts\python.exe -m pytest tests/test_ui_qt_update_view_workbench.py -q -o addopts=`：**`109 passed in 4.66s`**。
- `.\.venv\Scripts\python.exe scripts\qa_validate_update_tab.py`：**通過 24、失敗 0、跳過 4**。
- `.\.venv\Scripts\python.exe -m mypy data_module/official_trading_calendar.py data_module/revision_custody_relocation.py`：修改檔案 **0 errors**（另報告 `portfolio_ml_dataset_assembler.py`、`paper_daily_execution_producer.py` 既有 2 筆型別錯誤）。
