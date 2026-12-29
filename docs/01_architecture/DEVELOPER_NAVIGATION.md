# baldr 開發者導航

> 2026-12-16 由根目錄 `PROJECT_NAVIGATION.md` 遷入；穩定的分層與目錄摘要見 [AGENT_CONTEXT](../../AGENT_CONTEXT.md)，本頁保留功能入口與高風險程式區等細節。

這份文件提供程式碼定位與功能閱讀路徑，不保存目前完成度或任務流水帳。產品目前狀態見 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md)，現行模組邊界見[系統架構](./system_architecture.md)，使用步驟見[操作手冊](../07_guides/APPLICATION_MANUAL.md)。

## V2 開發分支導航（尚非固定 RC）

月營收具名OpenData pipeline入口為`data_module/opendata_monthly_revenue.py`，沿原daily snapshot與cohort binding。保存研究Paper的核驗reader、producer、Main composition分別位於`app_module/research_paper_evidence_binding.py`、`research_paper_producer.py`、`research_paper_ui_composition.py`；對話框為`ui_qt/widgets/research_paper_simulation_dialog.py`。它們消費原Timeline、StrategyPaperAccountService與PaperTradeLedgerRepository，不另建帳本；[增量決策](./BALDR_V2_SOURCE_PAPER_INTEGRATION_20261021.md)記錄權限與資料界線。

開發分支的導覽群組與頁面對照見 [UI 工作區地圖](../../AGENT_CONTEXT.md#ui-工作區地圖)。齒輪「系統管理」進入資料與診斷子頁。路由接線看 `ui_qt/main_window_coordinator.py`，殼層與快捷鍵看 `ui_qt/v2_shell.py`，左側導覽與子導覽看 `ui_qt/widgets/left_navigation.py`、`ui_qt/widgets/workspace_subnav.py`，全域搜尋看 `ui_qt/widgets/global_search_bar.py`。Ctrl+K 後需明選查詢結果；未映射名稱不會有結果。Alt+Left 依原來源身份守衛返回，約 1280 像素寬自動收合 rail。完整使用步驟、一般報告與價格研究來源差異、缺件處理及限制見[操作手冊 V2 分支節](../07_guides/APPLICATION_MANUAL.md#v2開發分支導航尚非固定rc)。此處是開發中導覽，Journal 統一時間軸、跨域漏斗、Storage 容量／引用清冊及策略庫版面仍未完成，也不是固定 RC 或通過驗收的說明。

## 依任務選入口

「我的投資」的手動帳、Paper 帳與健康定位從 `ui_qt/views/portfolio_view.py` 進入，配置研究使用 `ui_qt/widgets/portfolio_research_scenario_widget.py`。自選分區導覽在 `ui_qt/views/watchlist_product_layout.py`，研究紀錄的日期分組與原件選取在 `ui_qt/views/research_timeline_view.py`。各頁操作見[我的投資四個子頁](../07_guides/APPLICATION_MANUAL.md#我的投資四個子頁)。

富邦即時看盤的共享訂閱和有界快取在 `app_module/realtime_market.py`，Yahoo 大盤參考輪詢在 `app_module/market_index_reference.py`；自選與五檔介面在 `ui_qt/views/realtime_market_view.py`，分鐘圖在 `ui_qt/widgets/realtime_minute_chart.py`。SDK 握手子程序與退避亦由 `app_module/realtime_market.py` 管理；頁面建構與訊號接線見 `ui_qt/main_window_setup.py`，組別同步與一般個股研究沿 `ui_qt/main.py` 的公開入口；資料流及來源界線見[即時行情觀察](./current/application_and_workspaces.md#即時行情觀察)。

| 你要處理的工作 | 先看 | 再看 |
|---|---|---|
| 找某項 UI 功能、服務與資料來源 | [功能文件對照表](../00_core/FEATURE_DOCUMENT_MAP.json) | 對照表列出的功能文件、UI、application service 與來源模組 |
| 了解或優化某個介面長相、區塊與設計規範 | [UI 頁面地圖](../ui_audit/UI_AUDIT_MANIFEST.md) | [資料視覺化盤點](../ui_audit/DATA_VIZ_WORKFLOW_INVENTORY.md)與[設計系統與視覺債務](./ui_design_system_midnight_analyst.md) |
| 了解目前架構與資料流 | [系統架構](./system_architecture.md) | 對應 package 與測試；目標設計另看[最終目標架構](./target_architecture_2026_09_22/FINAL_TARGET_ARCHITECTURE.md) |
| 查目前工作、未解風險或產品界線 | [專案快照](../00_core/PROJECT_SNAPSHOT.md) | 依問題轉到 scoped authority 或具名 QA |
| 修改使用者可操作流程 | [完整操作手冊](../07_guides/APPLICATION_MANUAL.md) | [指南章節地圖](../07_guides/README.md)與對應功能文件 |
| 理解 Windows／Codex 排程 | [排程運維與搬機指南](../07_guides/SCHEDULE_OPERATIONS_AND_MIGRATION.md) | [全排程唯讀稽核 Runbook](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md)及 `scripts/scheduled/README.md` |
| 理解專案目錄與 package 職責 | [AGENT_CONTEXT 目錄與模組地圖](../../AGENT_CONTEXT.md#目錄與模組地圖) | 各模組的實際入口由本頁功能表定位 |
| 變更程式或文件的治理流程 | [AGENTS.md](../../AGENTS.md) | [Coverage](../00_core/DOC_COVERAGE_MAP.md)、[任務上下文／Context CLI](../00_core/PRODUCT_CHANGE_WORKFLOW.md#任務上下文與漸進閱讀)與對應 Agent 文件 |

## 高風險程式區

新增或修改策略、推薦、回測、行情設定與持倉計算前，先確認依賴、資料日期、金融精度及未來函數邊界：

- `decision_module/scoring_engine.py`、`decision_module/strategy_configurator.py`、`decision_module/stock_screener.py`
- `app_module/recommendation_service.py`、`app_module/backtest_service.py`、`app_module/walkforward_service.py`
- 回測、規則卡、Walk-forward 與參數掃描的新請求版本沿 `app_module/registered_strategy_spec.py` 讀 public Registry metadata；不改歷史 run。入口判讀見[回測指南](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#選模式和研究範圍)。
- `backtest_module/performance_metrics.py`、`backtest_module/broker_simulator.py`
- `decision_module/market_regime_detector.py`
- `data_module/config.py`：`TWStockConfig` 是正式資料路徑的設定權威；不得由 repo 相對路徑猜測使用者資料位置。
- 法人固定候選批次沿 `app_module/institutional_daily_snapshot.py` 重驗原capture／parser／成功小時，`UpdateService`接正常UpdateView與純展示widget；開啟、雙SHA及候選界線見[資料操作指南](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md#單獨保存-twse-法人候選)。
- Portfolio 配置研究封存沿 `app_module/portfolio_research_scenario_workspace.py` → 既有 scenario service／artifact／repository，正常入口是 `ui_qt/views/portfolio_view.py` 與 `ui_qt/widgets/portfolio_research_scenario_widget.py`；先讀[封存操作及來源界線](../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md#配置研究封存與另存假設)。
- 日曆接受配置沿`app_module/application_bootstrap.py`與`app_module/recommendation_portfolio_calendar_acceptance_binding_v1.py`定位，再看Main／Backtest結果面板的typed注入；來源接受與每日品質界線見[每日來源契約](../03_data/DAILY_SOURCE_SNAPSHOT_CONTRACT.md#tpex年度股票日曆候選解析)。

策略、回測、推薦、資金、倉位、風控、費用與績效等金融核心數值使用 `Decimal` 或有明確單位的整數格式。任何決策日期運算都只可使用當時已取得的資料。完整防線見 [AGENTS.md](../../AGENTS.md) 與 `docs/agents/skills/quant_defense_guard.md`。
