# 個股研究基本面／估值／籌碼接線修復與非 PIT 資料補齊 QA（2026-12-14）

> 本文件記錄 2026-12-14 個股研究工作區之資料源盤點、四項服務／介面累積顯示修復、正式 `twstock.db` 非 PIT 表單批補齊與驗證收據。本次補齊維持所有歷史 PIT 與 Gate 3 邊界，不修改正式 PIT 基本面歷史表、不更動 ML 競技場固定包、不觸發模型訓練。

## 一、服務與介面修復項目（4 項）

1. **`fundamental_current_observations` 依 `kind` 分查，解除 `LIMIT 500` 排擠 Bug**
   - 檔案：`app_module/stock_research_report_service.py`（`_read_fundamentals`）
   - 根因：原單一查詢 `ORDER BY period DESC ... LIMIT 500` 未區分 `kind`；因字串 `'2026-Q3'`、`'2026-Q2'` 在 ASCII 排序上大於 `'2026-12-07'` 與 `'2026-11'`，當個股季報列超過 500 筆（如 `2330` 含 `2026-Q2` T164 列）時，會把 `monthly_revenue` 與 `valuation_metric` 全部擠出 500 筆之外。
   - 修復：改為依 `kind` 分別查詢並各自套用上限（`monthly_revenue` 120、`statement_item` 2,500、`valuation_metric` 600、其他 200）。
2. **月營收「近 12 月累計營收」KPI 卡跨源拼接與即時切換刷新**
   - 檔案：`ui_qt/widgets/stock_research_deep_visuals.py`（`FundamentalDeepDashboardWidget`）
   - 根因：近 5 個月來自 `fundamental_current_observations`（`verified=True`）、較早月份來自 `fundamental_monthly_revenues`（`verified=False`），KPI 2 在趨勢模式仍要求全部 `_revenue_comparable` 導致恆顯示「未提供」；且 4 張 KPI 卡在切換開關時未隨圖表重繪。
   - 修復：嚴格模式維持同源可比檢查；趨勢模式允許已轉 `TWD` 的近 12 月跨源累計並明示「（跨源拼接）」，且 KPI 2／3／4 皆納入 `_refresh_dashboard()` 同步刷新。
3. **估值 `kind == "valuation_metric"` 接線至歷史圖與摘要**
   - 檔案：`ui_qt/views/stock_research_report_view.py`、`ui_qt/widgets/stock_research_deep_visuals.py`
   - 根因：`fundamental_current_observations` 的估值列 `kind` 為 `"valuation_metric"`，但 UI 僅篩選 `item.kind == "valuation"`，使已入庫的每日 PE／PB／殖利率全被略過。
   - 修復：`_render_fundamental`、`extract_valuation_history_series` 與 `_valuation_summary` 同步承接 `"valuation_metric"`；摘要於官方即時估值缺件或過期時保留已觀測估值與日期／新鮮度註記。
4. **季度財報「年初累計（YTD）→ 推算單季」補齊三率與 EPS**
   - 檔案：`ui_qt/widgets/stock_research_deep_visuals.py`（`extract_profitability_series`）
   - 修復：在趨勢模式（`include_unverified=True`）下，對同來源同可比版本家族的連續同年度 YTD 季報（如 MOPS HTML v3 的 `2024-Q1～2026-Q3`），同步相減營收／毛利／營益／淨利與 EPS 產生 `推算單季`；嚴格模式維持純 YTD 原值不變，且不跨不相容版本相減。

---

## 二、正式 `twstock.db` 寫入判斷、備份與結果

寫前已透過 `data_module.backup_retention.create_sqlite_retained_backup(..., keep_dates=3)` 建立一致性線上備份並通過寫前 `quick_check`：
- 備份路徑：`F:\Min\Python\Project\FA_Data\sqlite\backups\twstock_stock_research_backfill_20261214_20261214_142904.db`
- 寫後 `PRAGMA quick_check`：**`ok`**
- 本機收據：`output/tasks/stock-research-backfill-20261214/apply_receipt.json`

### 已寫入正式 `twstock.db`（皆為非 PIT 研究表／`degraded` 邊界）

| 資料表 | 補齊範圍 | 本次新增筆數 | 寫後總筆數 | 邊界與口徑 |
|---|---|---:|---:|---|
| `fundamental_current_observations` | MOPS `t163sb04`（損益表 YTD）與 `t163sb05`（資產負債表期末）`2024-Q1～2026-Q1`（TWSE＋TPEx，36/36 請求成功，每季 1,857～1,987 檔） | `+589,968` | `1,512,371` | `basis_verified=1`、`aggregate_feature_eligible=0`、`historical_pit_eligible=False` |
| `fundamental_current_observations` | 官方 TWSE／TPEx 當日估值（`2026-12-08～2026-12-14`，含即時重抓 `2026-12-14` TWSE 1,086 檔＋TPEx 897 檔） | `+26,389` | （同上表） | `kind='valuation_metric'`、`basis_verified=0`、`aggregate_feature_eligible=0` |
| `institutional_flows` | `2026-11-18～2026-12-14`（19/19 個交易日成功） | `+341,137` | `1,660,347` | 沿用 11/18 契約：`available_date=NULL`、`quality='degraded'`，不進歷史 PIT |
| `tdcc_shareholding` | 最新官方週報 `2026-12-11` | `+4,155` | `49,039` | 沿用 11/18 契約：`available_date=2026-12-14`、`quality='degraded'` |

### 明確未寫入正式 PIT 表／跳過項目（原因登記）

- **`fundamental_statement_items`（正式 PIT 季報表）**：不寫入無逐列歷史公告日收據之 MOPS 現況 HTML；改寫入 `fundamental_current_observations`，在不污染 PIT 回測前提下補齊個股研究 2024-Q1～2026-Q1 空窗。
- **`fundamental_monthly_revenues`（正式 PIT 月營收表）**：全市場 `2026-10`、`2026-11` 已完整存在 `fundamental_current_observations` 且已修好介面跨源 12 月累計，維持 PIT 公告日契約不強寫正式表。
- **`tdcc_shareholding` 中間三週（`2026-11-20`、`11-27`、`12-04`）**：TDCC OpenData 官方端點僅提供最新一週，屬官方端點限制，已記錄跳過。
- **`credit_transactions`**：維持 2026-12-03 政策（舊信用擷取停用、待來源資格審核），本次未寫入。
- **`corporate_action_events`／`microstructure_restriction_events`**：維持 Gate 3 隔離候選邊界，未寫入正式 `twstock.db`。

---

## 三、端到端讀回與受控 QA 收據

### 端到端讀回實測（`StockResearchReportReadService` + UI 萃取器）

- **`2330`（台積電）**：月營收 `strict=5`（`2026-07..11`）、全歷史 `152` 期（`2014-04..2026-11`）；季報連續 `50` 季（`2014-Q2..2026-Q3`，含 `2024-Q1..2026-Q3` 11 季完整 YTD 與推算單季三率／EPS）；估值 `51` 筆（`2026-06-15..2026-12-14`，PE `20.87`／PB `7.60`／殖利率 `1.07%`）；三大法人 `74` 日（至 `12/14`）、TDCC `12` 週（至 `12/11`）。
- **`2382`（廣達）、`2317`（鴻海）、`6488`（環球晶／上櫃）**：均呈現同樣完整的連續 49～50 季財報、月營收至 `2026-11`、估值至 `2026-12-14`、法人至 `2026-12-14` 與 TDCC 至 `2026-12-11`。

### 受控 QA 執行結果（`scripts/run_bounded_qa.py`，零殘留程序）

- `py_compile`（4 個變更檔）：**PASS**（`rc=0`）
- `pytest` 個股研究回歸（`test_stock_research_cumulative_wiring.py`、`test_stock_research_profitability_comparability.py`、`test_stock_research_revenue_comparability.py`、`test_stock_research_report_service.py`）：**`117 passed`**（`4.88s`）
- `pytest tests/test_ui_qt_update_view_workbench.py -q -o addopts=`：**`118 passed`**（`6.32s`）
- `scripts/qa_validate_update_tab.py`：**通過 24、失敗 0、跳過 4**
- `mypy`（3 個修改之應用程式檔）：**`Success: no issues found in 3 source files`**
- 原始收據目錄：`output/tasks/stock-research-backfill-20261214/qa_full/`
- 未驗證界線：Windows 前景實機縮放互動與固定 EXE 打包待後續另驗；既有工作樹中 `test_ui_qt_stock_research_visual_integration.py` 3 項與既有未提交介面重構相關之 toggle 測試屬非本任務變更，未強行修改該測試。
