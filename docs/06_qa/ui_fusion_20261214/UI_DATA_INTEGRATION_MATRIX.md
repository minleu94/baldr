# baldr UI 資料整合矩陣

### 自選追蹤更新紀錄

`WatchlistView` → `read_review_for_view` → 個人來源檢查 → `WatchlistRepository.load_for_view`。SQLite v3 在同一唯讀交易內取得含已提交 WAL 的資料庫影像。群組與 SHA-256 必須同時符合畫面及儲存庫上次驗證結果才能沿用。影像超過 8 MiB 或無法序列化就完整核驗。舊版沿用原讀取器。資料異動會重新核驗清單、物件及事件，讀取失敗不切換至另一個來源。

本文件為 `ui_fusion_1214` 的靜態程式碼盤點。路由依 [main_window_coordinator.py](../../../ui_qt/main_window_coordinator.py) 的 17 筆 `PRODUCT_ROUTES`；個股研究為詳情工作區，另列一筆。原版 UI 快照位於 `output/tasks/ui_fusion_1214/before/ui_qt`。並行修改仍在進行，功能存在不等於資料已可用，也不等於已通過功能、效能或實機驗收。正式資料庫資料表、日期與涵蓋率由 root 的唯讀索引附錄提供，本表不推定其數值。

## 資料領域與取得路徑

| 領域與內容 | 原始來源或存取介面 | 現有服務／投影證據 | 現在可見位置及建議整合 | 來源限制與待驗 |
|---|---|---|---|---|
| 日線與成交 | SQLite `daily_prices` | [stock_research_report_service.py](../../../app_module/stock_research_report_service.py) 的 `read_report`、`_read_prices`；[stock_chart_history_service.py](../../../app_module/stock_chart_history_service.py) 的 `StockChartHistoryReadService` | 個股研究、圖表、自選、今日總覽 | 需保留交易日、收盤價來源、未調整／調整口徑及缺值；不同研究截止日不得混接最新日線。 |
| 大盤與指數 | SQLite `market_indices`、市場參照資料 | [market_regime_view.py](../../../ui_qt/views/market_regime_view.py) 的 `RegimeService`；原版快照的 `app_module/studio_snapshot.py` 曾讀 TAIEX | 市場分析、今日總覽、即時看盤 | 前次 studio 使用相鄰收盤計算；若改接正式服務須核對各自日期及漲跌口徑。 |
| 技術指標 | SQLite `technical_indicators`、已保存技術圖 | `StockResearchReportReadService._read_technical`、`_read_technical_history` | 個股技術、篩選與回測 | 保留原資料窗與截止日；已保存圖需要使用保存來源及原身份。 |
| 市場狀態及廣度 | 已保存市場狀態、研究母體 | `RegimeService`、[market_strength_board_view.py](../../../ui_qt/views/market_strength_board_view.py) 的 `ScreeningService` | 市場分析、總覽及研究名單均線分布 | 狀態、分母及母體不等同市場全體；需可查看資料日、資格和計算方式。 |
| 產業分類及指數 | `company_master`、產業指數 | [company_registry.py](../../../data_module/company_registry.py)、`MarketAnalysisWorkspace` | 產業研究、個股產業、同業比較 | 目前分類不能回填歷史分類；單純成分股平均不等同官方產業指數。 |
| 題材與產業鏈 | 題材快照、版本目錄 | [industry_theme_map_view.py](../../../ui_qt/views/industry_theme_map_view.py)、`ThemeResearchSnapshot`、`theme_snapshot_catalog` | 熱力、排行、成分股、上下游與版本比較 | 版本需明選；覆蓋不足不代表零；雙版本原值不是跨期績效。 |
| 三大法人 | `institutional_flows` 或可驗的現況觀測 | `StockResearchReportReadService` 及其 source DTO | 個股籌碼、表格原值；待核總覽與自選的接線 | 顯示交易日、可用日、來源和品質。原來源未提供 `available_date` 不可宣稱歷史 PIT 可用。 |
| 分點交易 | `broker_flows` 及已設定分點資料來源 | [broker_flow_service.py](../../../app_module/broker_flow_service.py) 的 `load_dashboard_snapshot`、`load_stock_branch_detail`、`load_branch_tracker` | `SmartMoneyFlowView` 個股查分點、分點查股票、追蹤；個股報告分點明細 | 可見資料受追蹤清單及日期覆蓋限制，不得推論交易人身份與持股；跨頁帶入代號／日期後還需驗收。 |
| 月營收 | `fundamental_monthly_revenues`、`fundamental_current_observations` | `StockResearchReportReadService`、fundamental reader | 個股財務與原始表；選股來源 | 月別、公告日、可用日及現況 fallback 須分開；不能把非 PIT 現況當成歷史決策時可得。 |
| 財報與估值 | `fundamental_statement_items`、`fundamental_valuation_metrics`、現況觀測 | `StockResearchReportReadService` | 個股財報、三率、估值、來源明細 | 單季換算、現況、PIT 的身份不同；缺漏不補零，不以本期值取代歷史原件。 |
| 信用與集保 | 個股報告原表與研究來源 | `StockResearchReportReadService`、個股報告「信用原表」「集保級距」 | 個股籌碼、持倉籌碼監控 | 資料資格、觀測日與覆蓋需逐來源核對；信用政策及候選資料不因 UI 出現即取得正式資格。 |
| 即時報價 | 行情服務／連線狀態 | [realtime_market_view.py](../../../ui_qt/views/realtime_market_view.py) 的 `RealtimeMarketService`、`MarketIndexReferenceService` | 即時看盤、五檔及個股內即時報價 | 即時、延遲、收盤與離線需分別標示；不以當前報價替代保存研究。 |
| 自選群組與收藏 | `WatchlistService` 所管理之觀察清單及來源書籤 | [watchlist_view.py](../../../ui_qt/views/watchlist_view.py)、`WatchlistAnalysisService`、`UniverseService` | 自選與名單、即時看盤、研究下鑽 | 書籤身份、手動項、群組、來源及狀態需精確保留；本文件不主張各入口已驗證等價。 |
| 選股／研究名單 | 已保存研究與來源快照、候選條件 | [unified_screener_workspace.py](../../../ui_qt/views/unified_screener_workspace.py)、`screener_lens_projection` | 綜合選股、自選收藏、個股研究 | 條件、母體、來源版本和完成狀態必須固定；篩選結果不能暗示涵蓋全市場。 |
| 持倉與交易 | 使用者帳本、交易與研究情境 | `PortfolioService`、`TradeImportService`、`DecisionPresentationService` | 持倉部位、交易、損益及個股研究 | 使用者聲明、真實持倉與模擬帳需區分；缺價及交易成本不以零代替。 |
| Paper 與配置 | 已保存模擬帳、配置研究及證據 | `PaperPortfolioReadinessService`、`PaperPortfolioWeeklyEvidenceService`、`PortfolioResearchScenarioWorkspace` | 模擬帳、配置、壓力與資料稽核 | 模擬不代表實際成交、策略資格或正式 Gate 接受；來源和快照日需標示。 |
| 研究紀錄與筆記 | 保存決策、原報告快照、筆記與生命週期 | `ResearchTimelineService`、`JournalService`、`DecisionOutcomeJourneyService` | 研究紀錄與覆盤、個股研究 | 嚴守原保存版本、證據 hash 與時間；快速筆記與原保存報告筆記可能不同儲存邊界。 |
| 策略與保存版本 | 策略 Registry、StrategyVersion | `StrategyRegistry`、`StrategyVersionService`、`StrategyLibraryView` | 策略庫、回測設定 | 版本與保存 ID 必須精確帶入；缺少成本、資料假設或資格欄位不得自行補完。 |
| 單股／組合回測 | 回測原結果、權益、交易、run registry | `BacktestView`、`ResearchRunService`、`RecommendationPortfolioBacktestService` | 回測摘要、診斷、圖表、推薦回放、歷史及績效 | 價格、執行、成本、期間及資料身份以同筆 run 為準；保存結果不得混用目前草稿。 |
| 跨 run 比較 | Registry 元資料、原權益及共同日期 | `ResearchRunComparisonService`、`RunRegistryCompareWidget` | 績效比較、參數差異及標準化權益 | 條件不可比或無共同日期應拒絕／顯示限制，不可用不一致來源排名。 |
| ML H20 | 原 manifest、capture、原保存預測 | `PersonalH20ResearchWidget`、`PersonalH20ProductEvidence` | ML 研究、個股研究 H20 保存預測 | 未扣成本毛報酬預測，不是勝率或交易建議；未知列不得使用新 cycle 或重算值取代。 |
| 更新與來源品質 | 各資料來源狀態、候選來源與執行收據 | `UpdateView`、`UpdateService`、`P0SourceControlCenterService` | 資料與更新、來源詳情、時間軸 | 資料日、檢查時間、排程完成時間須分離。候選不代表已接受；更新操作非唯讀。 |
| 系統與儲存 | 已保存排程狀態、Runtime 觀測、明示根盤點 | `RuntimeView`、`StorageOverviewView`、`StorageOverview` | 日常就緒、治理、磁碟與引用盤點 | 已保存排程狀態不等於 Windows 排程現況；共用磁碟容量不重複相加；盤點上限及未知須保留。 |

## 依使用者路由核對資料與來源

| 路由 | 主要資料／功能來源 | 程式定位 | 整合及驗收重點 |
|---|---|---|---|
| overview 今日總覽 | 決策、研究證據、行情、市場、題材、自選與資料狀態 | `UnifiedDecisionWorkbenchView`、`WorkbenchSourceService` | 對照全部原有待判讀、背景證據、處理佇列及來源區，確認不同日期並顯示。 |
| market 市場分析 | 大盤、Regime、強弱與分點 | `MarketAnalysisWorkspace`、`MarketRegimeView`、`MarketStrengthBoardView` | 選擇期間及母體後的資料與跨頁選取需實測。 |
| realtime 即時看盤 | `RealtimeMarketService`、`MarketIndexReferenceService`、`WatchlistService` | `RealtimeMarketView` | 模擬離線／連線與群組變更；需區分即時與歷史。 |
| themes 產業與題材 | 題材快照與分類版本 | `IndustryThemeMapView`、`ThemeResearchSnapshot` | 成員、排行、分類及原版本返回須驗證。 |
| screener 綜合選股 | 已保存推薦與技術／官方資料來源 | `UnifiedScreenerWorkspace`、`screener_lens_projection` | 條件變動不得觸發未授權計算；對照來源與結果身份。 |
| lookup 個股查詢 | 搜尋名錄、最近與自選 | `StockLookupLanding`、`GlobalSearchBar` | 查詢代號帶入個股研究，不能取代保存來源。 |
| lists 自選與名單 | 觀察清單、研究收藏、已保存選股 | `WatchlistView`、`WatchlistService` | 各群組、來源、標籤及收藏身份需逐一驗收。 |
| positions 持倉管理 | 使用者帳本、成本與持倉研究 | `PortfolioView`、`PortfolioService` | 帳戶、缺價、日期、交易身份及個股下鑽。 |
| paper 模擬帳與配置 | Paper、情境與風險 | `PortfolioView`、`PaperPortfolioReadinessService` | 區分模擬及真實，原證據與保存情境應可讀。 |
| journal 研究紀錄與覆盤 | 時間軸、筆記與原保存報告 | `ResearchTimelineView`、`ResearchTimelineService` | 原來源與返回選列、過期／損壞來源拒絕替代。 |
| strategies 策略庫 | 策略登記、已保存版本 | `StrategyLibraryView`、`StrategyVersionService` | 選中策略與版本帶回測；未提供欄位維持未知。 |
| backtests 回測分析 | 策略設定、結果、圖表與歷史 | `BacktestView`、`BacktestProductLayout` | 保留執行、停止、保存、歷史與各結果原件。 |
| performance 績效比較 | 研究 Registry、原權益／條件 | `RunRegistryCompareWidget` | 相容性阻擋、共同日期、原始版本與清除選擇。 |
| ml ML 研究 | 保存 H20 manifest、預測與來源核驗 | `PersonalH20ResearchWidget` | 持續與一般規則研究分流，未知列不得下鑽。 |
| data 資料與更新 | 來源狀態、候選、更新與 SQLite 檢視 | `UpdateView`、`UpdateService` | 導覽及狀態檢查與實際寫入更新需明確分開。 |
| operations 系統狀態與診斷 | 日常任務、治理與路徑狀態 | `RuntimeView` | 未觀測與過期不可顯示成功。 |
| storage 儲存維護 | 明示根盤點、磁碟及引用 | `StorageOverviewView`、`StorageOverview` | 唯讀、受限盤點、不可讀項及大小不完整需顯示。 |
| detail 個股研究 | 日線、技術、財報、籌碼、來源快照與筆記 | `StockResearchWorkspace`、`StockResearchReportReadService` | 來源和資料時間必須依 `ResearchStockContextDTO` 原身份，保存報告和現況分流。 |

## 本輪實作與資料邊界

主程式設定完成後由 `ui_qt/widgets/research_digest.py::install` 掛入原有工作區。ResearchData 依視窗共用行情和最多 96 個明細快取項，重新整理遞增世代，過期讀取不覆蓋新資料。股票日線、分類和營收由 `app_module/studio_snapshot.py` 走 SQLite mode=ro，分點沿既有 BrokerFlowService，原報告沿原 reader。查股輸入、名單、持倉及每日推薦同股預覽共用該視窗的現況。原版本回訪不使用現況取代保存證據。

現況分類等權平均、官方類股指數和題材成員是三種不同母體。分點近一週只挑有可核對張數且非估算的列；現況法人的 available_date 若缺漏，交易日並不保證當日已可取得。完整日期與批次列數見[原工作區稽核](UI_PRODUCT_REDESIGN_AUDIT.md)。

## 尚未形成完整證據的整合

- 頁面是否統一使用同一個資料服務、快取和股票／日期上下文，必須由 root 追蹤新實作與同次執行資料後驗證，不能由靜態引用推定。
- 分點到個股的日期、完整來源身份及返回脈絡，需以真實 View、缺來源與過期快照測試確認。
- 題材、產業分類及市場狀態各有獨立版本或日期，尚需驗證所有比較視圖對使用者清楚揭露差異。
- 保留原操作入口的靜態矩陣見 [功能保留矩陣](UI_FEATURE_PARITY_MATRIX.md)。本文件不證明功能可用、PIT 資格、效能或正式 Gate 接受。
