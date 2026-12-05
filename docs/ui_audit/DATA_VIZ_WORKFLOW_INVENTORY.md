# Baldr 全程式「資料持有量 × 視覺化方式 × 核心操作流」深度盤點

- **盤點基準日**：2026-12-03（台北時間 `Asia/Taipei`）
- **正式資料庫實測來源**：`F:/Min/Python/Project/FA_Data/sqlite/twstock.db`（唯讀盤點）＋ `F:/Min/Python/Project/FA_Data_candidate/phase3c_candidate.db`
- **截圖基準**：`docs/ui_audit/screenshots_v2/`（`1920x1080`、`QT_SCALE_FACTOR=1`、離屏隔離環境）

---

## 1. 全專案資料資產 vs. 畫面呈現對照矩陣

| 頁碼 | 頁面名稱與子分頁 | 後端實際持有資料表／欄位與歷史跨度 | 目前 UI 實際取出呈現跨度 | 目前呈現方式 | 資料被埋沒的斷點 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 01 | **今日總覽** (`workbench_view.py`) | `decision_desk_snapshots`（75 筆；含 `market_regime_json`、`market_breadth_json`、`sector_rotation_json`、`portfolio_alert_json`）＋ `evidence_events`（117,790 筆） | 當日單一快照（1 日） | 結論卡＋4 張狀態摘要卡＋收合式診斷表 | 75 日歷史 `decision_desk_snapshots` 無時間序列趨勢圖（如 Regime 歷史切換軌跡）。 |
| 02 | **市場分析** (`market_analysis_workspace.py`) | `market_indices`（3,152 筆，`2014-01-02 ~ 2026-12-03`）、`industry_indices`（215,508 筆，`2014-01-02 ~ 2026-12-03`）、`broker_flows`（1,422,350 筆，`2025-10-24 ~ 2026-12-03`） | 大盤狀態看最近 1 期；強弱勢排行看日／週 2 視窗；券商分點看 1–20 日 | Top-5 橫條圖＋共用明細表＋分點買賣雙向條 | 13 年 `market_indices` 與 `industry_indices` 在強弱勢頁未提供多期間對照（1M / 3M / 1Y）。 |
| 03 | **產業與題材** (`industry_theme_map_view.py`) | `company_master`（1,952 檔）＋ `daily_prices`（5,428,887 筆，`2014-01-02 ~ 2026-12-03`）＋ 題材快照 JSON | 依所選單一快照版本（1 日／1 週） | Treemap 色塊＋長條圖＋成員表 | 須先手動選版本並按「載入所選版本」才能看任何資料；無產業輪動多期比較圖。 |
| 04 | **綜合選股** (`unified_screener_workspace.py`) | `daily_prices`（13 年）、`fundamental_monthly_revenues`（12.5 年）、`evidence_events`（117,790 筆）、`evidence_outcomes`（929 筆） | 每日推薦 1 日；自訂篩選依快照視窗 | 母體漏斗（`lens_rail`）＋結果表格＋右側抽屜 | 漏斗圖僅顯示最終留存數，缺乏各因子過濾前／後分布直方圖。 |
| 05 | **個股查詢** (`stock_lookup_landing.py`) | `company_master`（1,952 檔）＋ 自選清單 ＋ 最近查詢紀錄 | 即時索引 | 搜尋框＋範例／自選按鈕列 | 已收斂為全域搜尋列（`Ctrl+K`）與快速入口，不再需要獨立佔頁。 |
| 06 | **個股研究詳情** (`stock_research_report_view.py`) | `daily_prices`（`2014-01-02 ~ 2026-12-03`）、`technical_indicators`（5,428,701 筆）、`fundamental_monthly_revenues`（`2014-04 ~ 2026-10`，251,976 筆）、`fundamental_statement_items`（`2014-Q2 ~ 2026-Q3`，1,768,120 筆）、`fundamental_current_observations`（498,370 筆）、`fundamental_valuation_metrics`（1,671 筆）、`institutional_flows`（1,319,210 筆）、`credit_transactions`（122,084 筆）、`tdcc_shareholding`（44,884 筆） | **K 線預覽僅取 45–60 根**（`limit=60`）；籌碼雙圖取最近 60 日；基本面嚴格受 `basis_verified=1` 門檻限制 | K 線預覽／Lightweight Charts＋基本面雙圖＋法人／信用雙圖＋原值表 | **最大斷點**：DB 持有 **13 年日線**與 **12 年月營收／季報**，但預覽圖僅畫 45–60 日，且未核實口徑的歷史月營收與季報被完全擋在圖表外，只給純表格。 |
| 07 | **自選與名單** (`watchlist_view.py`) | Watchlist SQLite / JSON（純自選、候選池、代碼清單、研究收藏） | 全量清單 | 表格＋預覽卡 | 僅文字與表格，缺乏自選股強弱分布或產業集中度摘要圖。 |
| 08–09 | **持倉管理 / 模擬帳** (`portfolio_view.py`) | Portfolio DB（成交、持倉、Paper snapshot、Paper weekly benchmark） | 全部活躍持倉＋Paper 週序列 | KPI 卡＋持倉表＋Paper 淨值曲線 | 手動持倉缺乏「資金配置圓餅／長條圖」與「未實現損益分布圖」。 |
| 10 | **研究紀錄與覆盤** (`research_timeline_view.py`) | `evidence_events`（117,790 筆）＋ `evidence_outcomes`（929 筆）＋ Journal | 依時間軸分組 | 左側時間軸清單＋右側原文／Forward 追蹤 | 929 筆 `evidence_outcomes` 僅在單筆下鑽時看文字，缺少整體勝率／期望值統計圖。 |
| 11 | **策略庫** (`strategy_library_view.py`) | 內建 8 組策略登記結構＋外部保存版本 | 8 組策略 | 左側清單＋右側三欄參數表 | 純文字與參數表，無預設參數歷史績效範例圖。 |
| 12–13 | **回測分析 / 績效比較** (`backtest_view.py`, `run_registry_compare_widget.py`) | `daily_prices`（13 年）、Research Run Registry | 使用者設定區間（預設近 1 年） | 權益曲線＋回撤圖＋交易明細表 | 執行後需手動切換至「權益與圖表」分頁才能看到主圖；單股模式未提供月報酬熱力圖。 |
| 14 | **ML 研究** (`unified_screener_workspace.py`) | H20 安全副本目錄＋規則／ML 預測對照 | 單日預測名單 | 提示卡＋名單表 | 本機未設定 H20 目錄時僅顯示引導卡；缺特徵重要度／校準圖。 |
| 15–16 | **資料與更新 / 系統狀態** (`update_view.py`, `runtime_view.py`) | `twstock.db` 全表筆數與最新日＋`phase3c_candidate.db`（法人 885K、信用 79K、集保 16K）＋`scheduled/*.json` | 各來源最新日與操作序列 | 狀態卡＋`SchedulerStatusTable`＋原始日誌抽屜 | `phase3c_candidate.db` 的 2 年歷史回補進度僅以文字呈現，無缺口時間軸矩陣圖。 |
| 17 | **儲存維護** (`storage_overview_view.py`) | 磁碟總量／可用空間＋明示根盤點（最多 64 版本／4096 項） | 即時唯讀盤點 | 磁碟容量條＋GiB 數值表 | 已於 P-01 完成單位統一（GiB）與彈性路徑欄寬。 |

---

## 2. 重點深挖 A：`06 個股研究詳情`（六大章節）視覺化潛力盤點

### 2.1 六大章節現況盤點
1. **① 摘要與五問（`summary`）**：純結構化文字卡（結論、支持、反證、資料限制、風險提示）＋ 主圖預覽。無獨立圖表。
2. **② 價格與技術（`price_tech`）**：
   - 內建自繪預覽圖 `StockPriceChartWidget`（`stock_research_report_view.py:665`）＋ 可選 `LightweightStockChartWidget`。
   - **預設區間與暖機落差**：`app_module/stock_research_report_service.py:1329` 預設 `limit=60`（預覽常見 45–60 根），但 `daily_prices` 與 `technical_indicators` 實際存有 **2014-01-02 ~ 2026-12-03（約 13 年、3,000+ 交易日）**。且當輸入序列不足 60 根時，Stage 1 已透過 `_verified_chart_technical_lines` 禁止繪製未暖機的 MA60，造成短期查詢常看不到 MA60。
   - **建議補強**：在預覽圖上方增加 `3M / 6M / 1Y / 3Y / ALL` 快捷時間窗按鈕，後端直接查詢 `daily_prices` 與 `technical_indicators`（自帶預先算好的 MA5/MA10/MA20/MA60/RSI/MACD），即可零額外計算成本繪製完整長週期均線與指標。
3. **③ 基本面與營收（`fundamental`）**：
   - **目前圖表**：`FundamentalDeepDashboardWidget`（內含 `MonthlyRevenueDualChartWidget` 月營收＋YoY 雙軸圖、`ProfitabilityMiniChart` 獲利三率圖）。
   - **為何在有 12 年資料時圖表仍常空白？**
     - `stock_research_report_view.py:5482` 會呼叫 `service._read_fundamentals_history_candidate_unqualified(stock_code)`，確實從 `fundamental_monthly_revenues`（251,976 筆，`2014-04 ~ 2026-10`）與 `fundamental_statement_items`（1,768,120 筆，`2014-Q2 ~ 2026-Q3`）讀出 `sql_monthly_rows` 與 `sql_statement_rows`。
     - 然而，`ui_qt/widgets/stock_research_deep_visuals.py` 的 `extract_monthly_revenue_series`（**L503**）與 `extract_profitability_series`（**L626**）嚴格檢查 `getattr(item, "basis_verified", False) is True`（只認 `fundamental_current_observations` 中 `basis_verified=1` 的紀錄）。
     - 結果導致只要 `fundamental_current_observations` 缺件或 `basis_verified=0`，**即便下方有 12 年月營收與季報原表，上方兩個主圖仍全部顯示「尚無可繪圖的月營收序列／尚無已核期間基礎之獲利比率」**。
     - **解除方案**：在 `MonthlyRevenuePoint` 與 `ProfitabilityPoint` 新增 `verified: bool = True` 欄位；當 `basis_verified=False` 且屬於同一 `source + unit` 群組時，允許繪製為「**半透明虛線／空心柱狀圖**」並在圖例加註「`未核實口徑原值（僅供趨勢參考）`」，即可在不違反 PIT 契約下釋放 12 年基本面視覺化。
4. **④ 籌碼與事件（`chips`）**：
   - 內建 `InstitutionalCreditDualChartWidget`（`stock_research_deep_visuals.py:1224`，預設取最近 60 個交易日），整合三大法人買賣超與融資融券餘額，以及集保股權分散長條圖（`tdcc_shareholding`）＋ 券商分點明細表。
   - **潛力**：正式庫＋Candidate DB 合計持有近 2 年三大法人（220 萬+ 筆）與信用交易（20 萬+ 筆），可進一步支援 6M / 1Y 籌碼累積曲線。
5. **⑤ 持倉與退出（`position`）** 與 **⑥ 策略 / ML 與稽核（`audit`）**：均為唯讀狀態卡與稽核表格，適合維持表格／徽章為主。

---

## 3. 重點深挖 B：`04 綜合選股`（與 `03 產業題材`、`12 回測分析`）操作流與心智模型拆解

### 3.1 `04 綜合選股` 自訂條件選股步驟鏈與摩擦點
1. **完整步驟鏈（實際 UI 路徑）**：
   - 步驟 1：進入「探索與研究 → 綜合選股」，預設落在「每日推薦」純規則名單（非自訂篩選）。
   - 步驟 2：點擊上方分頁「自訂篩選」（`_custom_screener_button`），此時顯示條件面板與右側母體漏斗（`lens_rail`）。
   - 步驟 3：若資料快照尚未載入或過期，須先展開來源工具列進行「選擇／核驗快照」。
   - 步驟 4：於左側條件面板勾選／設定跨來源條件，按「套用條件／執行查詢」才觸發篩選（顯式查詢原則）。
2. **6+ 種異質來源容器的認知摩擦**：
   - 目前系統將 **V1 價量技術、V2 注意／處置股、V4 月營收、估值 PE/PB、籌碼法人、研究名單均線** 拆為不同版本的 Lens 容器。
   - **三大痛點**：
     1. **AND/OR 關係不透明**：跨 Lens 之間預設為 AND 交集，但單一 Lens 內部分條件有自訂邏輯，使用者不易直覺判斷「為何加一個條件後筆數歸零」。
     2. **單位與口徑未並排標示**：例如月營收 YoY（%）、成交張數（張 vs 股）、股價（元）在控件旁缺乏統一的尾碼單位標籤。
     3. **`lens_rail` 母體漏斗混淆**：漏斗同時混合「資料可用母體（有價量／有營收）」與「使用者篩選條件」，容易讓使用者誤以為缺資料是「條件不符合」。

### 3.2 `03 產業與題材` 與 `12 回測分析` 操作摩擦點
- **`03 產業與題材`**：進入後為空狀態，必須執行「選版本 → 按載入所選版本 → 選產業鏈 → 選題材 → 再切 2A/2B 檢視」共 4–5 步才能看到單一題材成員；建議於版本下拉選單變更或進頁時提供「一鍵載入最新可讀版本」的明確主按鈕聚焦。
- **`12 回測分析`**：左側配置包含 5 個群組框，執行完單股回測後預設停留在「實驗摘要」文字分頁，使用者必須主動點擊上方「權益與圖表」才能檢視淨值與回撤曲線；建議執行完成後可提供「直接跳轉權益曲線」選項或於摘要卡嵌入迷你淨值縮圖。

---

## 4. `screenshots_v2/` 滿載資料與互動展開態截圖清單

所有截圖均為 `1920x1080`（`InfoDialog` 為彈窗原生尺寸），於隔離環境中等待非同步 Worker 完成後擷取，無「讀取中…」黑屏或空表：

| 檔名 | 對應頁面／狀態 | 資料來源標註 |
| :--- | :--- | :--- |
| `v2_01_overview.png` | 01 今日總覽（單一 Primary CTA、同步展開/收合按鈕） | 隔離實測環境（`twstock.db` + `data_freshness`） |
| `v2_02_market_strength.png` | 02 市場分析－強弱勢排行（緊湊膠囊頁籤、紅漲綠跌、Top 5 副標） | 高密度 Fixture（20 檔台股 × 45 交易日） |
| `v2_03_theme_loaded_detail.png` | 03 產業與題材（已載入版本＋15pt 標題＋緊湊狀態徽章） | 隔離實測環境＋自動觸發版本載入 |
| `v2_04_screener_daily_loaded.png` | 04 綜合選股－每日推薦載入完成態（已隱藏重複 ML 分頁） | 隔離實測環境（載入完成後擷取） |
| `v2_04_screener_custom_filters_open.png` | 04 綜合選股－自訂篩選＋條件面板與母體漏斗展開態 | 高密度 Fixture（20 檔台股＋公司主檔） |
| `v2_04_screener_strategy_tab.png` | 04 綜合選股－策略研究頁籤展開態 | 隔離實測環境 |
| `v2_06_stock_ch1_summary.png` | 06 個股詳情 `2330`－① 摘要與五問＋K 線中間日期刻度 | 高密度 Fixture（45 日 OHLCV + MA5/10/20） |
| `v2_06_stock_ch2_price_tech.png` | 06 個股詳情 `2330`－② 價格與技術 | 高密度 Fixture（OHLCV + RSI/MACD/MA） |
| `v2_06_stock_ch3_fundamental.png` | 06 個股詳情 `2330`－③ 基本面與營收（雙圖滿載＋`NumericTableDelegate` 原值表） | 高密度 Fixture（18 個月已核營收＋6 季財報三率/EPS） |
| `v2_06_stock_ch4_chips.png` | 06 個股詳情 `2330`－④ 籌碼與事件（法人＋信用＋集保＋分點） | 高密度 Fixture（20 日法人/信用 + TDCC + 5 日分點） |
| `v2_07_watchlist.png` | 07 自選與名單（19pt 標題＋單一 `(i)` 入口） | 隔離實測環境 |
| `v2_08_portfolio_with_positions.png` | 08 持倉管理（19pt 標題＋`EmptyStateCard` 空帳引導） | 隔離實測環境 |
| `v2_09_paper_with_curve.png` | 09 模擬帳與配置（統一 Midnight Analyst KPI 卡） | 隔離實測環境 |
| `v2_10_timeline.png` | 10 研究紀錄與覆盤（`PageHeader`＋`evidence_events` 時間軸） | 高密度 Fixture（8 筆研究事件＋Forward 成果） |
| `v2_11_strategy_library.png` | 11 策略庫（`PageHeader`＋右側三欄對齊參數表） | 內建 8 組真實策略 Schema |
| `v2_12_backtest_result_charts.png` | 12 回測分析（19pt 標題＋台北日期＋去黑洞緊湊版面） | 隔離實測環境 |
| `v2_13_compare_runs.png` | 13 績效比較（`PageHeader`＋卡片化空狀態） | 隔離實測環境 |
| `v2_14_ml_research.png` | 14 ML 研究 | 隔離實測環境 |
| `v2_15_data_update.png` | 15 資料與更新（統一「資料」用語與更新按鈕權重） | 隔離實測環境 |
| `v2_15_scheduler_table.png` | 15 排程狀態（共用 `SchedulerStatusTable`＋收合原始日誌抽屜） | 高密度 Fixture（`data_freshness/latest_status.json`） |
| `v2_16_runtime_governance.png` | 16 系統狀態與診斷－排程與治理任務（預設展開明細） | 隔離實測環境 |
| `v2_17_storage_overview.png` | 17 儲存維護（`GiB` 表格＋`NumericTableDelegate`＋寬路徑欄） | 隔離實測環境 |
| `v2_18_info_dialog.png` | 18 InfoDialog（已同步「今日總覽」與白話中文術語） | 內建 `TAB_INFO["workbench"]` |
