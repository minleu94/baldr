# UI/UX 與視覺化審查規格書（UI Audit Manifest）

- **專案名稱**：Baldr（台股量化與投資研究工作台）
- **技術棧與介面框架**：Python 3.11+ / PySide6（Qt6）+ `QWebEngineView`（離線 Lightweight Charts）+ 自繪 `QPainter` 圖表元件
- **截圖基準環境**：`1920x1080`（主視窗固定桌面基準解析度，彈窗依實際內容尺寸）、`QT_SCALE_FACTOR=1`（DPI 縮放 `1.0x`，離屏 `offscreen` 渲染 + `register_qt_chinese_fonts()`）、深色主題 `MIDNIGHT_ANALYST`
- **基準截圖日期**：2026-12-03（26 張基礎截圖於 `docs/ui_audit/screenshots/`；2026-12-03 另有 21 張滿載互動截圖於 `screenshots_v2/`；其餘資料夾為 2026-12-04 修復迭代紀錄）
- **地圖最後核對**：2026-12-20（已補齊「即時看盤」並更新靜態掃描視覺債務；尚未重拍 `19` 截圖）
- **權威定位**：本文件為 Baldr **現行 UI 頁面地圖**（頁面長相、區塊、對應程式檔、互動痛點與截圖對照）。操作步驟見[完整操作手冊](../07_guides/APPLICATION_MANUAL.md)，設計 Token 與視覺債務清單見[Midnight Analyst 設計系統](../01_architecture/ui_design_system_midnight_analyst.md)，資料 × 圖表斷點見[資料視覺化盤點](DATA_VIZ_WORKFLOW_INVENTORY.md)。

---

## 1. 全域資訊架構（Information Architecture）

### 1.1 頁面與導覽總覽
| 序號 | 模組 / 分頁名稱 | 對應檔案路徑 | 一句話核心目標 | 入口位置 | 對應截圖檔名 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 01 | 今日總覽（`overview`） | `ui_qt/views/workbench_view.py` | 一眼掌握今日市場結論、候選焦點、待判讀／警告佇列與系統就緒度 | 左側主導覽「今日總覽」（啟動預設頁） | `01_wb_main_overview_default.png`, `01_wb_main_overview_diagnostics.png` |
| 02 | 市場分析（`market`） | `ui_qt/views/market_analysis_workspace.py` | 對照大盤走勢、強弱勢排行、名單均線分布與券商分點買賣超 | 左側主導覽「探索與研究」→「市場分析」 | `02_mkt_market_analysis_default.png`, `02_mkt_market_analysis_strength_board.png`, `02_mkt_market_analysis_broker_flow.png` |
| 03 | 產業與題材（`themes`） | `ui_qt/views/industry_theme_map_view.py` | 載入已保存題材研究版本，檢視產業鏈輪動、九項指標與成分股下鑽 | 左側主導覽「探索與研究」→「產業與題材」 | `03_thm_industry_theme_default.png` |
| 04 | 綜合選股（`screener`） | `ui_qt/views/unified_screener_workspace.py` | 整合每日推薦名單、技術規則、月營收與價格來源的多條件篩選與母體漏斗 | 左側主導覽「探索與研究」→「綜合選股」 | `04_scr_unified_screener_default.png` |
| 05 | 個股查詢（`lookup`） | `ui_qt/views/stock_lookup_landing.py` | 透過全域搜尋（`Ctrl+K`）、自選、最近查詢與常用標的快查直達個股研究 | 左側主導覽「探索與研究」→「個股查詢」 | `05_lkp_stock_lookup_default.png` |
| 06 | 個股研究詳情（`stock_research`） | `ui_qt/views/stock_research_workspace.py` / `stock_research_report_view.py` | 針對單一標的呈現六章完整研究報告、K線圖、五問結論與筆記／成果追蹤 | 任意頁面點選個股下鑽或全域搜尋 | `06_res_stock_detail_default.png`, `06_res_stock_detail_fundamental.png` |
| 07 | 自選與名單（`lists`） | `ui_qt/views/watchlist_view.py` / `watchlist_product_layout.py` | 分離管理純自選、候選池、代碼清單與已核對身份之研究收藏 | 左側主導覽「我的投資」→「自選與名單」 | `07_lst_watchlist_default.png` |
| 08 | 持倉管理（`positions`） | `ui_qt/views/portfolio_view.py` | 管理手動持倉部位、買賣交易歷史與單股／組合情境壓力測試 | 左側主導覽「我的投資」→「持倉管理」 | `08_pos_portfolio_positions_default.png` |
| 09 | 模擬帳與配置（`paper`） | `ui_qt/views/portfolio_view.py` | 檢視 Paper 帳戶淨值／權重、持倉健康異常優先表、配置研究與資料稽核 | 左側主導覽「我的投資」→「模擬帳與配置」 | `09_ppr_paper_portfolio_default.png` |
| 10 | 研究紀錄與覆盤（`journal`） | `ui_qt/views/research_timeline_view.py` | 依時間軸、來源類型與股號／`result_id` 回溯已保存研究原件與決定 | 左側主導覽「我的投資」→「研究紀錄與覆盤」 | `10_jnl_research_timeline_default.png` |
| 11 | 策略庫（`strategies`） | `ui_qt/views/strategy_library_view.py` | 瀏覽內建與已保存策略版本、核對規則／成本參數並帶入回測設定 | 左側主導覽「策略實驗室」→「策略庫」 | `11_str_strategy_library_default.png` |
| 12 | 回測分析（`backtests`） | `ui_qt/views/backtest_view.py` / `backtest_product_layout.py` | 設定單股／批次／固定組合／推薦回放參數，檢視權益曲線、回撤與交易明細 | 左側主導覽「策略實驗室」→「回測分析」 | `12_bkt_backtest_analysis_default.png` |
| 13 | 績效比較（`performance`） | `ui_qt/views/research_lab/run_registry_compare_widget.py` | 將 2–5 筆回測 run 加入比較籃，對照條件差異與共同區間權益／回撤 | 左側主導覽「策略實驗室」→「績效比較」 | `13_prf_performance_compare_default.png` |
| 14 | ML 研究（`ml`） | `ui_qt/views/unified_screener_workspace.py` | 觀測個人模型選股研究（H20 毛報酬）、樣本成熟度與規則對照 | 左側主導覽「策略實驗室」→「ML 研究」 | `14_ml_ml_research_default.png` |
| 15 | 資料與更新（`data`） | `ui_qt/views/update_view.py` | 檢查各資料源最新日期、設定工作日區間執行快速／安全更新、檢視排程與 SQLite | 左側主導覽「系統管理」→「資料與更新」 | `15_dat_data_update_default.png`, `15_dat_data_update_scheduler.png` |
| 16 | 系統狀態與診斷（`operations`） | `ui_qt/views/runtime_view.py` | 唯讀觀測日常營運排程、治理任務狀態機、A0 前瞻看板與儲存環境診斷 | 左側主導覽「系統管理」→「系統狀態與診斷」 | `16_ops_runtime_status_default.png`, `16_ops_runtime_status_governance.png` |
| 17 | 儲存維護（`storage`） | `ui_qt/views/storage_overview_view.py` | 唯讀盤點各磁碟可用空間、明示根大小完整度與引用保留原則 | 左側主導覽「系統管理」→「儲存維護」 | `17_stg_storage_overview_default.png`, `17_stg_storage_overview_artifacts.png` |
| 18 | 重要彈窗與對話框（`dialogs`） | `ui_qt/views/portfolio_view.py` / `ui_qt/widgets/info_button.py` 等 | 提供各頁使用說明、新增手動交易、研究筆記、策略規則卡與模擬試算 | 各頁標題列 `(i)` 按鈕或表格操作列 | `18_dlg_info_help_default.png`, `18_dlg_add_trade_default.png` |
| 19 | 即時看盤（`realtime`） | `ui_qt/views/realtime_market_view.py` / `ui_qt/widgets/realtime_minute_chart.py` | 富邦即時報價、五組自選（每組最多 50 檔）、台美大盤對比、五檔明細、分鐘圖與盤中異動 | 左側主導覽「即時看盤」 | `19_rt_realtime_market_default.png`, `19_rt_realtime_market_narrow.png` |

### 1.2 跨頁資料流與連動關係
- **全域狀態（Global State）**：
  - 由 `ui_qt/v2_shell.py`（`ProductShell`）與 `ui_qt/main_window_coordinator.py` 管理全域頂部搜尋列（`Ctrl+K`）、麵包屑與返回棧（`Alt+Left`）。
  - 底部狀態列固定顯示：系統日期、版本模式（`開發版`）、`研究上下文`（目前股票代號、決策日、資料日、來源身份與模式）。
  - **不同步項目**：切換個股研究對象僅更新 `StockResearchWorkspace` 與底部研究上下文，**不會**自動覆寫「市場分析」、「綜合選股」或「產業與題材」既有的快照條件與篩選結果，避免混用不同資料日期／來源口徑。
  - **全頁連動項目**：在「資料與更新」調整結束日期與回溯工作日數時，`_sync_dates` 會同步更新其右側 12 個子分頁的共用日期範圍。
- **典型使用者任務動線（User Flows）**：
  1. **每日決策閉環**：`今日總覽 (01)` 檢視候選與提醒 → 點擊進入 `綜合選股 (04)` 或直接下鑽 `個股研究詳情 (06)` 核對 K 線／五問／基本面 → 儲存判斷至 `研究紀錄與覆盤 (10)` → 按「返回原頁」回到原選列與捲動位置。
  2. **題材輪動與成員研究**：`產業與題材 (03)` 載入版本 → 透過同層快捷列切換瀏覽／強弱排行 → 選取題材展開 `2A 指標` 與 `2B 成分股` → 開啟 `個股研究詳情 (06)` → 返回後維持原產業鏈、題材與捲動位置。
  3. **策略研究與驗證**：`策略庫 (11)` 選定策略與版本 → 帶入參數至 `回測分析 (12)` 執行回測 → 切換至 `績效比較 (13)` 加入比較籃對照權益／回撤曲線。

### 1.3 現有視覺規範（Design Tokens）
- **統一 Token 來源**：`ui_qt/theme/tokens.py`（`MIDNIGHT_ANALYST`）與 `ui_qt/theme/qss.py`。
  - **背景與表面層級**：`app_bg: #070b12`、`surface_1: #101722`、`surface_2: #182231`、`surface_3: #223047`、`border: #2a3548`、`border_subtle: #1f2937`
  - **文字層級**：`text_primary: #eef3f8`、`text_secondary: #a8b3c2`、`text_muted: #909aaa`
  - **品牌強調與語意色**：`accent: #4fb7e5`、`accent_hover: #75cdf5`、`status_success: #2dd4bf`、`status_warning: #f6b44b`、`status_error: #e879f9`、`status_info: #77aef5`
  - **台股市場方向色（紅漲綠跌）**：`market_up: #ef4444`、`market_down: #22c55e`、`market_flat: #a8b3c2`
  - **表格互動**：`table_hover: #20334a`、`table_selected: #1d4f6b`、`radius_panel: 8px`、`radius_badge: 4px`
- **字體與字級**：
  - 主要字體：`'Microsoft JhengHei UI', 'Segoe UI', Arial`（基礎字級 `10pt`；頁面大標 `19pt` Bold 搭配底部 `2px` 強調線；區塊標題 `11pt` Bold）
  - 等寬字體：`Consolas, 'Cascadia Mono', monospace`
- **程式碼觀察（分散色碼，2026-12-20 靜態掃描）**：`ui_qt/views/` 仍有 32 檔、286 處寫死 6 碼 hex 色碼（前段為 `workbench_view.py` 55 處、`recommendation/presenter.py` 46 處、`smart_money/summary_strip.py` 15 處、`stock_research_report_view.py` 14 處、`recommendation_view.py` 13 處），`ui_qt/widgets/` 另有 12 檔、111 處（前段為 `stock_research_deep_visuals.py` 46 處、`fast_chart_widget.py` 16 處、`chart_payloads.py` 13 處）。相較 2026-12-03，`update_view.py` 已從 54 降為 6、`portfolio_view.py` 已從 46 降為 7。完整債務清單統一維護於[設計系統規格 §9](../01_architecture/ui_design_system_midnight_analyst.md#9-全-ui-遷移狀態)。

---

## 2. 逐頁詳細規格（Page-by-Page Breakdown）

### [01] 今日總覽（`UnifiedDecisionWorkbenchView`）
- **對應截圖**：
  - `01_wb_main_overview_default.png`：預設首頁狀態，呈現資料可用性摘要條、下一步引導、市場結論卡、三欄追蹤（候選焦點／產業輪動／提醒重點與工作區捷徑）。
  - `01_wb_main_overview_diagnostics.png`：展開「來源、研究與進階診斷」區塊後，呈現待辦檢視器與系統診斷入口。
- **入口與離開方式**：程式啟動預設首頁，或點擊左側主導覽「今日總覽」；可透過卡片按鈕跳往綜合選股、產業與題材、自選名單、資料狀態、研究證據與個股研究詳情，返回時自動還原原捲動位置與診斷頁籤。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：今日資料是否齊備、市場整體結論、待處理提醒數量與排程狀態。
  - 操作：點擊「重新整理目前狀態」、切換至待判讀／警告佇列，或下鑽至候選個股／輔助工作區。
- **畫面區塊與視覺化元件**：
  - **頂部 / 工具列**：頁面標題、`(i)` 說明鈕、狀態標籤（保存決策／市場資料／個股資料）與「重新整理目前狀態」主按鈕。
  - **主視覺區**：市場結論卡、三欄式「研究焦點／產業輪動／提醒重點與捷徑」卡片。
  - **側邊 / 輔助區**：可收合之「來源、研究與進階診斷」分頁區（策略建議／導覽與來源／待辦與檢視器／系統診斷）。
- **互動邏輯與資料行為**：點擊「重新整理目前狀態」啟動 `TaskWorker` 非同步讀取本機決策快照與 SQLite 狀態，完成後同步更新三欄卡片與診斷佇列。
- **邊界狀態處理**：
  - 空資料：各卡片顯示保守文案（「尚未載入市場結論；空白不代表無風險」），按鈕保持可點擊。
  - 載入中：頂部「下一步」提示顯示等待工作台狀態，不阻塞 UI 主執行緒。
  - 錯誤：保留既有狀態並於診斷區呈現具體錯誤與來源缺件原因。
- **程式碼觀察與已知痛點**：`workbench_view.py` 達 10,618 行且含 82 處寫死 hex 色碼；在無當日快照時，多個卡片會同時重複呈現「尚未載入／未知」狀態。

---

### [02] 市場分析（`MarketAnalysisWorkspace`）
- **對應截圖**：
  - `02_mkt_market_analysis_default.png`：市場總覽預設分頁，呈現當日比較口徑與快照摘要。
  - `02_mkt_market_analysis_strength_board.png`：強弱勢排行分頁（20 檔真實密度資料），含 Top 5 強／弱水平長條圖與下方 20 檔明細表。
  - `02_mkt_market_analysis_broker_flow.png`：券商分點買賣超分頁，含週期／範圍／搜尋／趨勢圖／版面切換與左右分欄明細。
- **入口與離開方式**：左側導覽「探索與研究」→「市場分析」；分頁內選股可直接點擊「開啟個股研究 →」或「+ 自選」。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：各口徑（市場總覽、大盤、強弱勢排行、均線分布、分點買賣超）各自的資料截至日與樣本分母。
  - 操作：同層切換五項市場分析工具、篩選產業／均線條件，並下鑽至個股研究。
- **畫面區塊與視覺化元件**：
  - **頂部 / 工具列**：五項同層切換膠囊鈕、固定比較口徑說明條 `comparison_context_label`。
  - **主視覺區**：Top 5 強弱排行雙欄卡片（紅漲綠跌水平比例條）＋ 排序明細表；分點頁採左右分割檢視。
- **互動邏輯與資料行為**：各分頁獨立向 SQLite／CSV 讀取資料（強弱勢排行讀取 `daily_prices` 並於畫面計算排行，分點須手動點擊「開始掃描」啟動背景掃描）。
- **邊界狀態處理**：無快照或無分點資料時明確顯示空態說明與下一步操作（如「可調整週期或掃描範圍後重試」），不會將缺料畫成 0。
- **程式碼觀察與已知痛點**：五個分頁各自持有不同時間口徑（例如分點預設週線 5 日、強弱排行預設今日／5 日），雖已加上 `comparison_context_label` 提示，但大盤走勢與排行仍為各自獨立查詢。

---

### [03] 產業與題材（`IndustryThemeMapView`）
- **對應截圖**：
  - `03_thm_industry_theme_default.png`：預設進入狀態，顯示版本選擇器、同層快捷導覽列（「瀏覽與選擇」、「強弱排行與圖表」、「成員與指標詳情」）與來源說明。
- **入口與離開方式**：左側導覽「探索與研究」→「產業與題材」；選取題材成員後可下鑽「個股研究詳情」，返回後透過 `restore_saved_scroll_position()` 恢復原捲動位置。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：目前載入哪一個題材研究版本與資料日、哪些題材強弱領先、個股覆蓋率。
  - 操作：載入保存版本 → 切換排序與搜尋題材 → 選取題材展開 `2A 指標` 與 `2B 成分股`。
- **畫面區塊與視覺化元件**：
  - **頂部 / 工具列**：版本選擇下拉選單、「載入所選版本」按鈕、同層快捷導覽列。
  - **主視覺區**：強弱排行卡片、分類瀏覽與（選取題材後顯示的）左右分割 `theme_detail_splitter`（步驟 2A 九項指標＋步驟 2B 成分股表格／卡片）。
- **互動邏輯與資料行為**：未選取題材前 `theme_detail_splitter` 隱藏，避免佔用空白右欄；點擊任一題材後同步展開指標覆蓋表與分頁成分股。
- **邊界狀態處理**：本機無題材 manifest 時明確顯示引導按鈕（選擇保存資料夾），不自動掃描父目錄。
- **程式碼觀察與已知痛點**：`industry_theme_map_view.py` 單檔達 6,945 行，各視覺化區塊（漲跌格、成交額樹圖、雙版本比較、分類瀏覽）全數垂直掛載於同一捲動區，高度較深。

---

### [04] 綜合選股（`UnifiedScreenerWorkspace`）
- **對應截圖**：
  - `04_scr_unified_screener_default.png`：綜合選股預設畫面，顯示固定來源摘要列 `ScreenerContextHeader`、左側組合清單（`lens_rail`）與右側來源面板。
- **入口與離開方式**：左側導覽「探索與研究」→「綜合選股」；選中個股可下鑽至「個股研究詳情」；點「選擇／核驗快照」可切換至來源核驗並透過「返回原篩選結果」還原原條件與選列。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：目前研究來源、決策日、資料日、版本、品質與條件是否已套用。
  - 操作：切換每日推薦／自訂篩選／策略研究／ML 觀測頁籤，調整條件並執行查詢或預覽母體漏斗。
- **畫面區塊與視覺化元件**：
  - **頂部 / 工具列**：固定 `ScreenerContextHeader`（顯示來源、決策日、資料日、版本、狀態與「選擇／核驗快照」、「篩選條件」、「篩選統計」、「套用條件」、「載入最新快照」、「返回原篩選結果」）。
  - **主視覺區**：左側組合漏斗導覽＋右側響應式結果表與詳情抽屜。
- **互動邏輯與資料行為**：採用顯式查詢原則，切換條件或來源不會自動觸發重算；必須由使用者按下「套用條件」或「載入最新快照」。
- **邊界狀態處理**：尚未核驗來源時以 `EmptyStatePanel` 引導選擇或核驗快照，不假設為零檔結果。
- **程式碼觀察與已知痛點**：支援多達 6 種以上異質來源容器（V1 價格、V2 官方處置、V4 月營收等），各來源的內部 widget 結構不同，須依賴 `_widget_layout` 安全適配器處理原生與屬性型 `.layout`。

---

### [05] 個股查詢（`StockLookupLanding`）
- **對應截圖**：
  - `05_lkp_stock_lookup_default.png`：個股查詢入口頁，顯示上方搜尋引導、自選股票快速入口、最近查詢（本次工作階段）及 5 檔常用標的快查按鈕（2330、0050、2317、2454、2881）。
- **入口與離開方式**：左側導覽「探索與研究」→「個股查詢」；點擊任一標的按鈕或於頂部搜尋列輸入代號／中文名稱即可跳轉至 `StockResearchWorkspace`。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：目前有哪些自選與本次工作階段曾查過的標的。
  - 操作：快速單鍵進入目標個股的一般研究報告。
- **畫面區塊與視覺化元件**：雙欄卡片（自選入口＋最近查詢）搭配底部橫排常用標的快查按鈕與資料範圍說明。
- **互動邏輯與資料行為**：點擊按鈕發送 `stockSelected(code)` 訊號由 `MainWindow` 開啟個股研究詳情並記錄至最近查詢清單。
- **邊界狀態處理**：自選或最近查詢為空時分別提示前往「自選與名單」新增或說明重開程式不保留工作階段記錄。
- **程式碼觀察與已知痛點**：當左側導覽切換至此頁時，主要搜尋輸入框位於頂部全域搜尋列而非頁內，需靠提示文字引導聚焦（`Ctrl+K`）。

---

### [06] 個股研究詳情（`StockResearchWorkspace` / `StockResearchReportView`）
- **對應截圖**：
  - `06_res_stock_detail_default.png`：2330 台積電完整報告首頁（摘要與五問），顯示 45 筆真實 K 線圖（紅漲綠跌＋MA20/MA60＋成交量）、右側研究結論與五問證據卡、下方營收／法人／信用／集保狀態摘要。
  - `06_res_stock_detail_fundamental.png`：切換至「③ 基本面與營收」章節，呈現月營收、季報與估值指標對照。
- **入口與離開方式**：由全域搜尋、個股查詢、綜合選股、產業與題材或自選名單下鑽進入；頂部固定「返回原頁」按鈕（`workspace_return_button`）與麵包屑返回原來源。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：標的身份、來源類型、決策日與資料截至日，以及價量、五問結論、基本面、籌碼、持倉健康與稽核證據。
  - 操作：透過「上一章／下一章」或六章標籤切換閱讀、開啟完整互動圖（Lightweight Charts）、加入自選／比較／準備回測、撰寫研究判斷筆記。
- **畫面區塊與視覺化元件**：
  - **頂部 / 工具列**：固定返回鈕、標的與日期身份標籤、`研究內容／保存判斷／成果追蹤` 區段切換、`上一章／下一章` 與 `加入自選／加入比較／準備回測` 動作列。
  - **主視覺區**：自繪 K 線＋均線＋成交量主圖（支援開啟離線 `QWebEngineView` Lightweight Charts 完整互動圖）、五問證據面板與分章表格／圖卡。
- **互動邏輯與資料行為**：切換標的後清空舊價格並啟動 `TaskWorker` 非同步載入 SQLite 行情、指標、營收、財報與估值。
- **邊界狀態處理**：部分來源缺件（如集保缺件、無保存 H20 預測）時頂部顯示「部分可用（資料缺件）」琥珀色標籤，各子卡獨立標示「待核對／品質降級／缺件」，絕不以 0 填補。
- **程式碼觀察與已知痛點**：`stock_research_report_view.py` 達 8,723 行；當由一般查詢進入時，底部狀態列與頂部身份標籤的「決策日」為 `未標示／未知`（因非保存推薦快照），與歷史快照來源的語義需靠來源文字區分。

---

### [07] 自選與名單（`WatchlistView` / `WatchlistProductLayout`）
- **對應截圖**：
  - `07_lst_watchlist_default.png`：自選與名單預設視圖，顯示四大名單切換列（純自選／候選池／代碼清單／研究收藏）、`section_status` 總數／可見／已選計數列、搜尋新增列與表格。
- **入口與離開方式**：左側導覽「我的投資」→「自選與名單」；選列後可開啟個股研究詳情，或於研究收藏開啟同源比較。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：目前所在名單類型、總筆數、篩選後可見筆數與已選筆數，區分手動自選與帶有版本身份的研究收藏。
  - 操作：新增／移除股票、關鍵字篩選、匯入代碼清單或回訪已保存研究收藏。
- **畫面區塊與視覺化元件**：上方名單分頁按鈕＋搜尋與操作工具列，中間主表＋右側詳情預覽分割視圖。
- **互動邏輯與資料行為**：`WatchlistProductLayout.sync_rows()` 即時過濾顯示列並更新 `總數／目前可見／已選` 摘要，不自動寫入檔案。
- **邊界狀態處理**：空清單明確區分尚未建立、篩選後零筆與讀取失敗。
- **程式碼觀察與已知痛點**：`watchlist_view.py`（4,959 行）由外掛式 `WatchlistProductLayout`（404 行）接管頂部佈局與分區過濾，兩者透過 `stocks_table` 與 `stocks_model` 訊號耦合。

---

### [08] 持倉管理（`PortfolioView` — 手動持倉）
- **對應截圖**：
  - `08_pos_portfolio_positions_default.png`：持倉管理預設視圖，顯示同層頁籤（持倉部位／交易歷史／手動情境）、總覽估值摘要與持倉表格。
- **入口與離開方式**：左側導覽「我的投資」→「持倉管理」；選取部位後可開啟 `AddTradeDialog` 新增交易或跳轉個股研究。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：實際帳戶持有部位、成本、市值、未實現損益（零軸條）與報價資料日。
  - 操作：新增買賣交易、查詢交易歷史、執行情境壓力試算。
- **畫面區塊與視覺化元件**：上方帳戶總覽與動作列、持倉部位表（含自繪損益零軸條）、交易歷史與情境分析子頁籤。
- **互動邏輯與資料行為**：交易與持倉讀寫隔離或正式個人帳本（受 `PersonalStoreRoute` 約束），選列後同步更新目標股票與可用操作。
- **邊界狀態處理**：尚無持倉或報價過期時標示未知／過期文字，不將缺價部位當作 0 損益。
- **程式碼觀察與已知痛點**：`portfolio_view.py` 單檔達 9,339 行（同時承載手動持倉與模擬帳兩大路由），並含 46 處寫死 hex 色碼。

---

### [09] 模擬帳與配置（`PortfolioView` — Paper Portfolio）
- **對應截圖**：
  - `09_ppr_paper_portfolio_default.png`：模擬帳與配置預設視圖，顯示帳戶身份條 `paper_identity_label`、四子頁籤（帳戶概覽／持倉健康／配置研究／資料稽核）與淨值／持倉表。
- **入口與離開方式**：左側導覽「我的投資」→「模擬帳與配置」。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：目前模擬帳命名空間與最新 snapshot ID、淨值與權重、健康待確認部位、配置封存對比及資料稽核狀態。
  - 操作：切換四個子頁籤核對部位健康、比較已封存配置權重與檢視稽核缺件。
- **畫面區塊與視覺化元件**：固定帳本身份條＋四分頁工作區（含共同日期淨值曲線、權重比較條、異常優先健康表與稽核清單）。
- **互動邏輯與資料行為**：唯讀讀取 Paper snapshot 與配置研究封存，有明確寫入風險的帳務操作獨立分區。
- **邊界狀態處理**：無可用 Paper snapshot 或配置封存時顯示空態與缺失原因，禁止無基準比較。
- **程式碼觀察與已知痛點**：與手動持倉共用同一個 `PortfolioView` 類別，依啟動路由切換顯示分頁集合。

---

### [10] 研究紀錄與覆盤（`ResearchTimelineView`）
- **對應截圖**：
  - `10_jnl_research_timeline_default.png`：研究紀錄與覆盤預設視圖，顯示查找控制列（來源篩選、股號／`result_id` 搜尋、重新讀取）、時間軸分組表與右側詳情／後續追蹤摘要卡。
- **入口與離開方式**：左側導覽「我的投資」→「研究紀錄與覆盤」；選中紀錄可點選回訪原版本（開啟對應研究或個股詳情）。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：按保存日期分組的歷史研究紀錄、來源種類、股票代號與後續追蹤（Forward Journey）關聯狀態。
  - 操作：依來源或股號／`result_id` 搜尋、選取紀錄檢視全文、比對後續證據或回訪原頁。
- **畫面區塊與視覺化元件**：頂部搜尋過濾列、左側自繪日期分組表 `_DateGroupedTimeline`、右側詳情與後續追蹤摘要卡。
- **互動邏輯與資料行為**：非同步讀取 `ResearchTimelineReadPort`（列表預設最新 500 筆，輸入關鍵字或完整 `result_id` 可穿透搜尋完整 Journal）；`capture_view_state`／`restore_view_state` 保留選列與捲動位置。
- **邊界狀態處理**：讀取失敗或取消時保留目前可用紀錄並於狀態列提示。
- **程式碼觀察與已知痛點**：在大量紀錄且窄窗時，原文摘要改由表列底部橫條渲染（`_TimelineEntryDelegate`），長摘要會截斷並依賴右側詳情檢視全文。

---

### [11] 策略庫（`StrategyLibraryView`）
- **對應截圖**：
  - `11_str_strategy_library_default.png`：策略庫預設視圖，呈現策略清冊、搜尋篩選、版本與規則詳情及「準備回測」入口。
- **入口與離開方式**：左側導覽「策略實驗室」→「策略庫」；點擊「準備回測」將選定策略與版本預填帶入「回測分析」。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：各策略名稱、用途、適用時間窗、資格狀態與保存版本參數。
  - 操作：搜尋與篩選策略、比較版本參數並帶入回測頁（僅預填設定，不自動執行回測）。
- **畫面區塊與視覺化元件**：左側策略清單與篩選控制＋右側版本詳情與參數預覽區。
- **互動邏輯與資料行為**：選取策略後顯示對應版本與規則細節，暫不可用策略標示原因。
- **邊界狀態處理**：無已保存自訂版本時僅列內建策略並提示。
- **程式碼觀察與已知痛點**：多數策略規則以結構化文字與參數表呈現，缺乏兩版本差異的視覺化高亮標示。

---

### [12] 回測分析（`BacktestView` / `BacktestProductLayout`）
- **對應截圖**：
  - `12_bkt_backtest_analysis_default.png`：回測分析預設視圖，顯示實驗模式選擇、基本設定（標的、期間、策略、成交與成本假設）與結果摘要／圖表區。
- **入口與離開方式**：左側導覽「策略實驗室」→「回測分析」，或由「策略庫」／「個股詳情」預填帶入。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：目前實驗模式、標的／母體、策略版本、成本假設與回測績效／回撤／交易明細。
  - 操作：配置參數並執行回測，透過 `BacktestProductLayout` 快速切換實驗摘要、圖表、交易、診斷與證據覆盤。
- **畫面區塊與視覺化元件**：上方參數設定表單＋下方 `BacktestOutcomeSummary` 身份摘要條、分類切換鈕與單層結果選擇器。
- **互動邏輯與資料行為**：透過 `TaskWorker` 非同步執行回測；參數草稿變更時與已呈現結果快照區分標示，執行中鎖定重跑按鈕避免併發衝突。
- **邊界狀態處理**：未執行回測前顯示明確引導空態；缺價或欄位未填就地顯示原因。
- **程式碼觀察與已知痛點**：`backtest_view.py` 達 6,391 行，承載單股、批次、固定組合、推薦回放與最佳化等多種模式，透過外掛 `BacktestProductLayout`（946 行）隱藏原生多層 `QTabBar` 並轉為單層選擇器。

---

### [13] 績效比較（`RunRegistryCompareWidget`）
- **對應截圖**：
  - `13_prf_performance_compare_default.png`：績效比較預設視圖，顯示回測 run 登錄清單、比較籃控制與差異／權益對照區。
- **入口與離開方式**：左側導覽「策略實驗室」→「績效比較」，或由「回測分析」保存結果後跳轉。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：各 run 的策略、日期、樣本與來源類型，以及兩筆以上 run 條件是否相同／不同／未核齊。
  - 操作：挑選 2–5 筆同類 run 加入比較籃，執行績效／權益與完整期間差異比較。
- **畫面區塊與視覺化元件**：全寬 run 清單表、比較籃摘要列與比較結果／權益曲線圖區。
- **互動邏輯與資料行為**：唯讀讀取本機 run registry，比較前檢查來源與契約相容性，禁止混合不相容來源靜默比較。
- **邊界狀態處理**：無已保存 run 時顯示全寬空清單與引導前往回測的提示。
- **程式碼觀察與已知痛點**：混合來源或不同日曆的 run 若缺少完整欄位，僅能顯示「未核齊」並停用跨期曲線比較。

---

### [14] ML 研究（`UnifiedScreenerWorkspace` — ML Mode）
- **對應截圖**：
  - `14_ml_ml_research_default.png`：ML 研究預設視圖，呈現個人模型選股研究（H20 毛報酬）、來源讀取控制與樣本成熟度／研究限制說明。
- **入口與離開方式**：左側導覽「策略實驗室」→「ML 研究」。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：目前模型／規則批次、預測目標（H20 毛報酬）、樣本成熟度（已成熟／待成熟／未知）與來源邊界限制。
  - 操作：讀取已核驗之個人 H20 保存來源、並列檢視模型與規則名單並下鑽個股 H20 詳情。
- **畫面區塊與視覺化元件**：共用 `UnifiedScreenerWorkspace` 框架，顯示來源狀態與安全邊界提示。
- **互動邏輯與資料行為**：嚴格隔離未核准或不可讀之 ML 登錄，以 `MLResearchOutputBoundaryError` 降級為規則研究模式並明示原因。
- **邊界狀態處理**：無可用 ML 登錄時顯示明確邊界原因，不推導或補造模型效能。
- **程式碼觀察與已知痛點**：與「綜合選股」共用同一個 `UnifiedScreenerWorkspace` 類別，部分選股專用的來源抽屜控制需靠 `ml` 旗標隱藏。

---

### [15] 資料與更新（`UpdateView`）
- **對應截圖**：
  - `15_dat_data_update_default.png`：數據更新看板（已執行唯讀 SQLite 狀態檢查），4 張域卡顯示「已讀取／已檢查」、「2026-11-30」與實際筆數（900 / 45 / 75），完整呈現「選定更新範圍」與三顆更新按鈕。
  - `15_dat_data_update_scheduler.png`：切換左側至「排程狀態」，呈現唯讀排程紀錄與最近執行觀測。
- **入口與離開方式**：左側導覽「系統管理」→「資料與更新」；頂部「查看排程狀態」可直接跳至排程子分頁。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：各資料領域（每日股價、大盤、產業、技指、月營收、三大法人等）實際資料日、筆數與新鮮度狀態。
  - 操作：按「檢查數據狀態」唯讀偵測 DB、設定截止日期與回溯工作日數、執行快速／安全更新或全庫 OHLC 檢查。
- **畫面區塊與視覺化元件**：左側 12 項導覽列表、頂部 4 張健康摘要卡、手動更新範圍與動作區、資料領域狀態對照表、底部進度條與可收合之作業日誌。
- **互動邏輯與資料行為**：所有更新與檢查均透過 `TaskWorker`／`ProgressTaskWorker` 背景執行並支援取消；日期變更透過 `_sync_dates` 同步至各子分頁；寬度 `< 860px` 時自動將導覽列、日期控制與更新按鈕轉為縱向排列防止截斷。
- **邊界狀態處理**：未檢查前狀態卡顯示「待檢查／未知」，不將未檢查視為最新；唯讀檢查不會寫入資料。
- **程式碼觀察與已知痛點**：`update_view.py` 達 7,685 行且含 54 處寫死 hex 色碼；12 個子分頁中部分候選研究資料（如三大法人／信用／集保）僅寫入隔離 Candidate DB，與正式表格之語義差異需仰賴文字提示區分。

---

### [16] 系統狀態與診斷（`RuntimeView`）
- **對應截圖**：
  - `16_ops_runtime_status_default.png`：系統狀態與診斷預設視圖，呈現三域健康總覽卡（日常營運排程／資料與保存位置／治理 Runtime）與「現在與日常就緒」分頁。
  - `16_ops_runtime_status_governance.png`：切換至「排程與治理任務」分頁，呈現治理任務狀態機、上下文與事件時間軸。
- **入口與離開方式**：左側導覽「系統管理」→「系統狀態與診斷」。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：日常排程最新狀態、A0 前瞻追蹤狀態、治理 Runtime 是否正常或違規停機，以及環境讀寫邊界。
  - 操作：在同層三頁籤（「現在與日常就緒」、「排程與治理任務」、「位置與原始診斷」）之間切換查閱，並展開原始事件明細。
- **畫面區塊與視覺化元件**：頂部三張領域卡片、同層三頁籤 `runtime_section_tabs`、營運排程分布條與事件時間軸清單。
- **互動邏輯與資料行為**：純唯讀觀測 `OUTPUT_ROOT/scheduled` 已保存狀態與 Runtime 事件日誌，不會觸發或修改 Windows Task Scheduler。
- **邊界狀態處理**：未讀取排程或事件檔不可讀時明確標示讀取狀態與診斷訊息，不將歷史違規事件混為當前停機狀態。
- **程式碼觀察與已知痛點**：已透過三頁籤大幅降低垂直捲動深度，惟排程狀態與「資料與更新 → 排程狀態」兩處各有排程紀錄檢視入口（角色分別為總覽診斷 vs. 資料更新對照）。

---

### [17] 儲存維護（`StorageOverviewView`）
- **對應截圖**：
  - `17_stg_storage_overview_default.png`：儲存維護盤點完成狀態（磁碟容量分頁），顯示 `C:\` 單一容量條（「已用 82%｜可用 169.8 GiB / 930.5 GiB」）、共用位置合併提示與位置明細表。
  - `17_stg_storage_overview_artifacts.png`：切換至「明示根盤點」分頁，顯示搜尋篩選框與盤點項目大小／完整度表格。
- **入口與離開方式**：左側導覽「系統管理」→「儲存維護」。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：各實體磁碟剩餘可用空間（同磁碟不跨位置相加）、明示根目錄已量測大小是否完整（或受 64 版本／4096 項上限截斷）。
  - 操作：同層切換「磁碟容量」、「明示根盤點」、「引用與處置」，關鍵字過濾盤點項目或重新執行唯讀盤點。
- **畫面區塊與視覺化元件**：外層 `QScrollArea`、頂部說明與盤點鈕、三頁籤 `section_tabs`（去重磁碟進度條卡片＋唯讀表格）。
- **互動邏輯與資料行為**：進入頁面自動啟動 `TaskWorker` 執行有界唯讀盤點（`inspect_storage`），禁止提供任何刪除、清除或移除按鈕。
- **邊界狀態處理**：路徑不存在或含未跟隨連結時，狀態列明確提示「盤點未完成」或「大小不完整／已達上限」，不將缺失視為空清單。
- **程式碼觀察與已知痛點**：明示根盤點上限為 64 版本／4096 項，超過上限時表格僅顯示已量測下界並於摘要提醒。

---

### [18] 重要彈窗與對話框（`InfoDialog` / `AddTradeDialog` 等）
- **對應截圖**：
  - `18_dlg_info_help_default.png`：各頁標題列 `(i)` 按鈕觸發之功能說明與限制彈窗（`InfoDialog`）。
  - `18_dlg_add_trade_default.png`：持倉管理「新增交易」表單彈窗（`AddTradeDialog`），含代號自動帶入名稱、買賣類別、股數、單價、日期、手續費／稅金與策略脈絡欄位。
- **入口與離開方式**：分別由各頁右上角 `InfoButton` 或持倉操作按鈕開啟，`OK`／`Cancel`／關閉鈕離開。
- **使用者核心任務（Jobs to be Done）**：快速查閱頁面使用口徑與限制，或輸入結構化交易／筆記資料。
- **畫面區塊與視覺化元件**：固定表單布局（`QFormLayout`）搭配可捲動說明文字區。
- **互動邏輯與資料行為**：`AddTradeDialog` 支援輸入完整名稱從本機名冊帶入代號，並自動試算參考手續費。
- **邊界狀態處理**：必填欄位以 `*` 標示並於提交前驗證數值合法性。
- **程式碼觀察與已知痛點**：專案另有 `AddJournalDialog`、`StrategyRuleCardDialog`、`ActionItemLifecycleDialog`、`ResearchPaperPrerequisiteDialog`、`ResearchPaperSimulationDialog` 等 7 種彈窗；2026-12-20 靜態掃描顯示 `ui_qt/` 仍有 9 個檔案共 46 處使用 `QDialogButtonBox` 預設 `Ok`/`Cancel` 按鈕（分布於 `backtest_view.py` 12、`watchlist_view.py` 8、`evidence_operations_history_view.py` 7、`update_view.py` 5、`portfolio_view.py` 4、`daily_market_technical_v4_production_setup.py` 4、`workbench_view.py` 3、`date_format.py` 2、`research_digest.py` 1），尚未統一中文化為「確認／取消」。

---

### [19] 即時看盤（`RealtimeMarketView`）
- **對應截圖**：本機 `screenshots/19_rt_realtime_market_default.png`（1440×900）與 `screenshots/19_rt_realtime_market_narrow.png`（1024×710）。兩張均為 96 DPI 離屏空態，原生高 DPI 與盤中資料畫面仍待驗。
- **入口與離開方式**：左側主導覽「即時看盤」；支援切換「自選清單／我的持倉／每日推薦」三種來源，可由「開啟個股研究」或雙擊表列下鑽至個股研究詳情，或點擊「查看分點」開啟券商分點研究。離頁暫停更新，返回時在五秒內沿用既有連線。
- **使用者核心任務（Jobs to be Done）**：
  - 看懂：富邦即時連線狀態、資料日與本機接收時刻、台美大盤對比、自選群組漲跌分布與個股五檔／試撮狀態。
  - 操作：輸入代號查看即時報價與分鐘圖、管理最多 5 組純自選（每組最多 50 檔）、依漲跌／待確認篩選表列、展開五檔／快照／研究側欄與盤中異動（±2%、±5% 門檻）。
- **畫面區塊與視覺化元件**：
  - **頂部 / 工具列**：`PageHeader`、股票代號輸入框、「查看／+ 加入自選／移除選中／重新讀取自選」、右側主按鈕「開啟個股研究」與「查看分點」、以及 `StatusBadge` 連線狀態列。
  - **大盤與摘要區**：`MarketIndexComparisonPanel`（台美大盤指數對比，Yahoo 參考輪詢，無五檔）、三來源切換鈕、`watch_summary` 漲跌統計條、領先／落後快捷鈕與紅平綠待確認分段長條。
  - **主體三欄（寬窗左右／窄窗 `<1150px` 縱向）**：左側群組切換、篩選與 6 欄行情表（代號／名稱／現價／漲跌幅／成交量／階段時刻）；中央 `RealtimeMinuteChart`（離線 Lightweight Charts 分鐘圖，附原生繪圖備援）；右側可收合詳情側欄（五檔 `RealtimeQuotePanel`／快照／研究摘要分頁）。
  - **底部**：可收合「盤中異動」區塊（最多顯示 5 筆門檻觸發事件快捷鈕）。
- **互動邏輯與資料行為**：單一 `RealtimeMarketService` 共享富邦 WebSocket／REST 訂閱與有界快取。顯示有當日未收盤串流時每 125 ms 更新，其餘狀態每 1000 ms，最小化期間停止畫面輪詢。250 ms 五檔／500 ms 自選策略由服務狀態控管。缺值、試撮與非當日行情各自保留狀態，不補零也不覆寫正式歷史 SQLite。
- **邊界狀態處理**：未連線、試撮、非當日「前次行情」與缺值皆有獨立標記；篩選僅隱藏顯示列，不改變訂閱與整組統計。
- **程式碼觀察**：即時看盤與分鐘圖使用 `MIDNIGHT_ANALYST` token。實機截圖驗收仍應涵蓋寬窗與 `<1150px` 窄窗縱向狀態。

---

## 3. 建議分批審查清單（Review Batches）
方便設計與產品審查員依模組分批檢視 26 張截圖：

- **Batch 1（全域主覽與研究入口）**：`01_wb_main_overview_default.png`, `01_wb_main_overview_diagnostics.png`, `05_lkp_stock_lookup_default.png`, `10_jnl_research_timeline_default.png`
- **Batch 2（市場探索、題材與選股）**：`02_mkt_market_analysis_default.png`, `02_mkt_market_analysis_strength_board.png`, `02_mkt_market_analysis_broker_flow.png`, `03_thm_industry_theme_default.png`, `04_scr_unified_screener_default.png`
- **Batch 3（個股深度研究與投資組合）**：`06_res_stock_detail_default.png`, `06_res_stock_detail_fundamental.png`, `07_lst_watchlist_default.png`, `08_pos_portfolio_positions_default.png`, `09_ppr_paper_portfolio_default.png`
- **Batch 4（策略實驗室與模型回測）**：`11_str_strategy_library_default.png`, `12_bkt_backtest_analysis_default.png`, `13_prf_performance_compare_default.png`, `14_ml_ml_research_default.png`
- **Batch 5（系統維運、儲存與對話框）**：`15_dat_data_update_default.png`, `15_dat_data_update_scheduler.png`, `16_ops_runtime_status_default.png`, `16_ops_runtime_status_governance.png`, `17_stg_storage_overview_default.png`, `17_stg_storage_overview_artifacts.png`, `18_dlg_info_help_default.png`, `18_dlg_add_trade_default.png`
