# baldr 介面功能保留與改造核對矩陣

此清冊供 `ui_fusion_1214` 驗收使用。改造前程式快照為 `output/tasks/ui_fusion_1214/before/ui_qt`，路由清單取自 [main_window_coordinator.py](../../../ui_qt/main_window_coordinator.py)。本文件只依程式碼靜態盤點入口及其風險，`待驗` 包含未執行實機與自動化比對的項目，不能解讀為已驗收、已完整等價、已達效能目標或已核資料資格。

## 判定與邊界

- **靜態存在**表示改造前後仍能找到功能元件、訊號或路由，並不保證目前 UI 可見、可操作或回到相同狀態。
- **需逐項驗收**表示須以隔離資料觸發成功、空值、錯誤、取消及返回，確認相同股票、日期、版本、名單、排序、篩選與選列。
- 不能以只覆蓋單頁的測試結果代表整個路由、全部子面板或完整產品通過。頁面未映射至正式資料的部分不得以模擬值替代。
- 實作仍在並行變動，使用本清冊時需確認程式碼與 HEAD、工作樹及測試收據同一基線；如入口發生更名或搬移，補上對應新路徑及原功能驗收證據。

## 17 條主路由及個股詳情

| ID／路由 | 改造前功能基線 | 現有程式靜態定位 | 應保留的入口與跨頁狀態 | 狀態 |
|---|---|---|---|---|
| overview 今日總覽 | 今日決策、來源、研究證據、待判讀、背景證據流、處理佇列、診斷及保存研究 | [workbench_view.py](../../../ui_qt/views/workbench_view.py) 的 `UnifiedDecisionWorkbenchView` 與 `subtabs` | 來源快照身份、研究線索、行動、已保存結果和日常資料狀態；不得把歷史或保存結果換成最新數字。 | 靜態存在，需驗新舊摘要整合及來源返回。 |
| market 市場分析 | 市場總覽、大盤與 Regime、排行、均線分布、分點及相關研究 | [market_analysis_workspace.py](../../../ui_qt/views/market_analysis_workspace.py) 的 `MarketAnalysisWorkspace`；`MarketStrengthBoardView` | 原子頁、時間範圍、母體、排行及選列，進個股或分點後返回。 | 靜態存在，需驗資料日聯動和上下文。 |
| realtime 即時看盤 | 自選組別與選列、報價、五檔、K 線、分時、海外／大盤比較及重連 | [realtime_market_view.py](../../../ui_qt/views/realtime_market_view.py) 的 `RealtimeMarketView`、`stockResearchRequested` | 切換頻率、名單、連線狀態、分點／個股入口及原有報價狀態。 | 靜態存在，需驗離線、連線及刷新穩定度。 |
| themes 產業與題材 | 載入版本、比較、熱力、產業鏈、排行、題材成分股、來源與覆蓋 | [industry_theme_map_view.py](../../../ui_qt/views/industry_theme_map_view.py) 的 `IndustryThemeMapView` | 已選版本、搜尋、題材、篩選、覆蓋率及原成分股研究身份。 | 靜態存在，需驗雙版本及返回原題材。 |
| screener 綜合選股 | 每日推薦、自訂篩選、策略研究、資料來源、條件、結果與研究收藏 | [unified_screener_workspace.py](../../../ui_qt/views/unified_screener_workspace.py) 的 `UnifiedScreenerWorkspace` | 原篩選條件、資料窗、來源身份、結果和書籤；切頁不應執行篩選。 | 靜態存在，需驗多來源與版本固定。 |
| lookup 個股查詢 | 代號／名稱搜尋、最近、自選及常用股票 | [stock_lookup_landing.py](../../../ui_qt/views/stock_lookup_landing.py)、[v2_shell.py](../../../ui_qt/v2_shell.py) 的 `_open_general_stock` | 明確查詢的現況身份，搜尋失敗、空名錄及返回來源。 | 靜態存在，需驗搜尋與返回。 |
| lists 自選與名單 | 群組、手動項、候選池、來源／研究收藏、查看狀態、分析與已保存選股名單 | [watchlist_view.py](../../../ui_qt/views/watchlist_view.py) 的 `WatchlistView`、[watchlist_product_layout.py](../../../ui_qt/views/watchlist_product_layout.py) | 群組建立／切換、排序、搜尋、選列、來源、精確書籤與管理；刪除語意不可變。 | 靜態存在，需驗全部群組及大表。 |
| positions 持倉管理 | 持倉部位、交易、覆盤、聲明持倉、策略監控、籌碼、資料稽核 | [portfolio_view.py](../../../ui_qt/views/portfolio_view.py) 的 `PortfolioView` | 帳戶、成本、數量、缺價、交易詳情、個股下鑽與原帳本。 | 靜態存在，需驗讀寫與返回身份。 |
| paper 模擬帳與配置 | Paper Portfolio、帳戶概覽、健康、配置研究、情境壓力及歷史 | `PortfolioView` 的 `paper_scroll`、`portfolio_research_scenario_scroll`、`stress_workspace_tabs` | 保留模擬與真實帳本區隔、保存情境及有效證據。 | 靜態存在，需驗原有模擬操作和缺件。 |
| journal 研究紀錄與覆盤 | 時間軸、篩選、來源原件、手動筆記、後續追蹤及比較 | [research_timeline_view.py](../../../ui_qt/views/research_timeline_view.py) 的 `ResearchTimelineView`、`openOriginalRequested` | 精確 `ResearchTimelineEntry`、原保存時間與選列；不可按代號另找最新報告代替。 | 靜態存在，需驗保存原件失效與返回。 |
| strategies 策略庫 | 登記策略、保存版本、參數、來源、風險、資格及回測準備 | [strategy_library_view.py](../../../ui_qt/views/strategy_library_view.py) 的 `StrategyLibraryView` | 原 `strategy_id`、語意版本、保存 ID、參數、未提供狀態及選取回測。 | 靜態存在，待策略版本與畫面回歸。 |
| backtests 回測分析 | 執行、取消、保存／載入、策略版本、匯出、圖表、診斷、最佳化、歷史與結果 | [backtest_view.py](../../../ui_qt/views/backtest_view.py)、[result_panel.py](../../../ui_qt/views/backtest/result_panel.py)、`BacktestProductLayout` | 每次 run 原日期、參數、費用、資料身份及結果，草稿變更不應覆寫結果。 | 靜態存在，需驗各模式和全部結果頁。 |
| performance 績效比較 | 已保存 run 篩選、多選、相容性、標準化權益、參數、績效及基準 | [run_registry_compare_widget.py](../../../ui_qt/views/research_lab/run_registry_compare_widget.py) 的 `RunRegistryCompareWidget` | 2 至 5 筆身份、同日期、來源校驗、拒絕不可比、原值及錯誤。 | 靜態存在，需驗比較成功、阻擋與返回。 |
| ml ML 研究 | 一般規則與個人 H20 分流、保存 manifest、母體篩選、預測、核驗、收藏 | [personal_h20_research_widget.py](../../../ui_qt/widgets/personal_h20_research_widget.py) 的 `PersonalH20ResearchWidget` | 原 manifest／capture pin、未知列停用、研究／收藏原身份，預測未扣成本。 | 靜態存在，需驗異常來源及精確返回。 |
| data 資料與更新 | 全部資料、9 個來源分項、排程、SQLite 檢視、狀態及更新工作流程 | [update_view.py](../../../ui_qt/views/update_view.py) 的 `UpdateView._nav_items` | 已有更新、同步、合併、取消、資料日、錯誤日誌與保護邊界。 | 靜態存在，需用隔離環境驗證；更新非唯讀。 |
| operations 系統狀態與診斷 | 日常就緒、排程、治理、路徑與事件 | [runtime_view.py](../../../ui_qt/views/runtime_view.py) 的 `RuntimeView` | 日常與治理分流、來源診斷、已保存時間、未知及原始事件。 | 靜態存在，需驗各狀態與導覽。 |
| storage 儲存維護 | 磁碟容量、明示根盤點、項目篩選、引用與處置原則 | [storage_overview_view.py](../../../ui_qt/views/storage_overview_view.py) 的 `StorageOverviewView` | 容量、位置、大小完整度、篩選與保留狀態；不可在此自動刪除。 | 靜態存在，需驗不可讀、連結、上限與重新盤點。 |
| 個股研究詳情 | 個股報告、技術、財報、籌碼、事件、持倉、規則／ML、筆記及決策結果 | [stock_research_workspace.py](../../../ui_qt/views/stock_research_workspace.py)、[stock_research_report_view.py](../../../ui_qt/views/stock_research_report_view.py) | `ResearchStockContextDTO` 原來源、原股票清單、保存報告、詳情章節、筆記與返回來源。 | 靜態存在，需驗現況／歷史分流及所有子章節。 |

## 細部子分頁、面板與操作對照

| 工作區 | 改造前基線中可核對的內容 | 當前對照點 | 必測行為 |
|---|---|---|---|
| 今日總覽 | `subtabs` 包含總覽、決策來源、研究證據，另有今日待判讀、背景證據流、處理佇列及診斷。 | `UnifiedDecisionWorkbenchView` 的 `subtabs`、`advanced_queue_tabs`、`diagnostics_tabs` | 各來源無資料、未核驗、明選保存與原結果返回；預設畫面與深層入口均可達。 |
| 市場分析 | 市場總覽、大盤歷史／狀態、強弱排行、分點、研究名單分布與題材。 | `MarketAnalysisWorkspace` 的 `primary_view_selector`、`subpage_role_bar`，`main.py` 之市場組裝。 | 各原頁仍可選取，日期、母體和排序不被無關選取覆蓋。 |
| 分點 | 「依個股查分點」與「依分點查股票」、分點表、追蹤與個股明細。 | `SmartMoneyFlowView.tab_widget`、`select_stock`、`open_stock_context`、`_apply_branch_tracker`。 | 日期格式、截斷日、交易量口徑、無資料、下鑽返回與過期 worker。 |
| 產業與題材 | 已保存版本、版本比較、熱力色塊、成交金額、排行、產業鏈、共用成員、分類、成分股與覆蓋限制。 | `IndustryThemeMapView` 的 `comparison_group`、`return_tiles_group`、`ranking_group`、`members_group`。 | 固定所選版本，部分覆蓋不誤認完整，返回原題材。 |
| 自選追蹤 | `WatchlistView` 的觀察候選池、候選池操作、查看狀態分布、個股研究摘要、下一步、技術與價格收藏、H20 收藏、收藏理由與已保存選股清單。 | `WatchlistView`、`WatchlistProductLayout` 與各 bookmark controls。 | 不同群組的手動項、研究書籤和版本身份；新增、編輯、移除及切換後回讀；篩選排序與選列保留。 |
| 個股研究 | 原報告的摘要、價格／技術、基本面／營收財報、籌碼／產業事件、持倉／健康／退出、Rule／ML／歷史；個股工作區的「我的判斷」「決策 → 結果」「保存時報告」。 | `StockResearchWorkspace.report_tabs`、`StockResearchReportView.tabs`、`focus_section`。 | 全部章節可達且同股票，切換歷史保存不混現況；原圖、原表、原來源、筆記及返回身份。 |
| 個股籌碼明細 | 法人原表、信用原表、集保級距、分點明細、事件證據。 | `StockResearchReportView` 的 `detail_tabs.addTab`。 | 日期、單位、空值及來源品質逐表核對，分點不推測交易人身份。 |
| 持倉與模擬帳 | 持倉、交易歷史、情境壓力、覆盤日誌、聲明持倉研究、Paper Portfolio、配置研究封存、策略與價格監控、生命週期回顧、籌碼監控、資料稽核。 | `PortfolioView.right_widget`、`stress_workspace_tabs`。 | 保留所有原頁，不跨真實／模擬帳；驗證原交易、導入、風險與來源。 |
| 回測結果 | 實驗摘要、分析診斷、圖表、最佳化／驗證、Legacy 歷史、批次結果、推薦回放、證據覆盤、研究 Registry；推薦回放內有圖表、期間、個股貢獻、交易紀錄。 | `BacktestResultPanel._register_result_tab`、`BacktestProductLayout.select_result`。 | 各模式允許頁面、歷史分頁、精確 run、取消／關窗、草稿與結果區隔。 |
| 績效比較 | 選擇已保存 run、條件差異、原績效、共同日期標準化權益、Regime、Benchmark 及原保存來源。 | `RunRegistryCompareWidget` 的比較結果容器、原始表、圖表與相容性狀態。 | 來源讀取錯誤、版本變動、不同比較條件、共同日期不足及選取變動。 |
| ML | 原保存母體、查詢與狀態篩選、預測分布、來源核驗、個股研究及收藏。 | `PersonalH20ResearchWidget.set_cohort`、`_selection_changed`、`_request_current`。 | 未知列固定停用，母體外不可暗示全市場；重讀和返回維持精確 manifest、capture 及 SHA。 |
| 更新工作台 | 全部資料、每日股價、大盤指數、產業指數、券商分點、技術指標、月營收、三大法人、信用交易、集保股權、排程狀態、SQLite 資料檢視。 | `UpdateView._nav_items`、`_on_nav_changed`、各來源狀態與更新操作。 | 每個來源的檢查、更新、結果、取消及錯誤均可達；資料日與執行時間分離。 |
| 系統狀態 | 「現在與日常就緒」「排程與治理任務」「工程診斷（位置與事件）」，含已保存排程、健康與路徑來源。 | `RuntimeView.runtime_section_tabs`、`operations_list`、`environment_group`。 | 所選任務原始狀態、未觀測與錯誤可讀，單擊摘要不啟動更新。 |
| 儲存維護 | 「磁碟容量」「明示根盤點」「引用與處置」，位置表與盤點項目表。 | `StorageOverviewView.section_tabs`、`locations_table`、`artifacts_table`。 | 唯讀盤點、大小完整度、篩選、共用磁碟、引用未核對及錯誤。 |

## 必要的端到端驗收紀錄

各項以本機 output/tasks/ui_fusion_1214/evidence 中的受控 QA 收據追溯，測試名稱及斷言保存來源與身分。以下為原目標，實際覆蓋列於表中。

1. 今日總覽 → 市場／題材 → 個股 → 分點 → 返回題材或原名單。
2. 即時看盤 → 指定群組 → 個股研究 → 返回原選列，檢查報價與保存資料日期分離。
3. 篩選結果 → 原來源個股研究 → 加入自選 → 返回原篩選與來源。
4. 各自選群組 → 股票快覽 → 原收藏研究 → 返回同一書籤與群組。
5. 持倉 → 個股研究 → 研究紀錄 → 返回同帳戶與原選列。
6. 策略版本 → 回測 → 保存 run → 績效比較 → 原結果，檢查參數與身份。
7. 歷史研究 → 保存報告／原圖 → 返回原來源；來源缺失時拒絕以最新值替代。
8. 更新狀態 → 特定資料來源 → 檢查與原日誌；確認導覽不自動寫入。
9. 系統狀態 → 排程／位置原始明細 → 返回；儲存盤點 → 所選項目 → 引用限制。

|旅程|已驗證項目|收據與限制|
|---|---|---|
|1|題材成員 2330 選取、原快照與 2026-10-16 資料日傳至分點、返回原股與選列，日期缺失按鈕禁用|journeys/market，原生 MainWindow、隔離快照及手動 worker|
|2|即時頁 growth 群組選股、一般研究與返回，保留選列並分離日期|journeys/market，行情替身|
|3|每日推薦 2454 開啟現況、手動加入測試名單、回到原篩選|journeys/invest，未由此證明歷史來源回訪|
|4|g2 群組 2317 快覽與研究返回，保留代號查詢|journeys/invest，手動來源|
|5|持倉進入研究、研究紀錄與原帳戶選列|journeys/invest，明確導覽返回、隔離部位|
|6|baseline_score_threshold 策略版本派送及兩筆 journey run 的寫入、重讀比較|nav/widgets，回測主機替身，合成回測資料|
|7|Journal 保存原件、回訪、缺原件拒絕|journeys/invest，暫存資料|
|8|更新狀態開啟來源與錯誤時間軸，未執行更新|nav/widgets，來源替身|
|9|排程明細及儲存盤點引用限制|nav/widgets，隔離 DTO|

## 同一標的的不同來源

強弱勢排行帶入選列的資料來源。自選重載以原觀察紀錄身分還原，同代號另一筆不能代替消失的原紀錄。個股研究狀態列可核對保存編號、決策日、資料日與映射版本。跨程序保存再讀取見 `evidence/round5`，名單、研究狀態與跨頁回歸見 `evidence/id5`，均位於本機任務目錄。

## 已知尚需驗收的重構差異

- 原版 `InlineSection` 已撤除。總覽沿用工作台的 overview_scroll_area，研究沿用報告 summary，名單沿用 stocks_table 和 selected_stock_preview_card。保留表格、筆記、分組、原件操作及來源核對。查股預覽與原報告可分開選擇 K 線、期間，原件不讀取現況快覽。
- 本機 screens.html 提供改造前後 17 個路由及個股詳情，另有獨立的有資料操作實測。實際走過產業成員到研究、異動股到研究與分點返回、名單選取、切換最新日線和各財務籌碼章節。詳見[交接與限制](UI_PRODUCT_REDESIGN_HANDOFF.md)。待驗的其他路徑不得因入口可見便視為完整通過。
- 資料來源及時間安全矩陣見 [資料整合矩陣](UI_DATA_INTEGRATION_MATRIX.md)。正式資料日及覆蓋率以 root 另行產生的唯讀索引為準。
