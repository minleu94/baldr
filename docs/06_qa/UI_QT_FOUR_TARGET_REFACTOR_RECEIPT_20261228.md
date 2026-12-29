# `ui_qt` 四大單檔依序重構驗收收據（2026-12-28）

> 本收據供 Codex 獨立複核使用。所有變更均在以最新 `dev`（`31e2119d2`）為基準的隔離分支與獨立工作樹完成，不更動正式資料根目錄，不自行合併至 `dev` 或 `main`。

## 1. 分支與工作樹資訊

- **基準分支／Commit**：`dev`（`31e2119d2`）
- **隔離分支**：`ag/ui-refactor-20261228`
- **隔離工作樹**：`F:/Min/Python/Project/BaldrStorage/ag_worktrees/ui_refactor_20261228`
- **重構切片 Commit 數**：17 個實作切片 Commit + 本次文件與棘輪鎖定 Commit

## 2. 四大目標縮減總覽與子模組清冊

以 `scripts/check_file_size_ratchet.py --strict --base-ref dev`（UTF-8 `splitlines()`）實測：

| 目標檔案 | 重構前（行） | 重構後（行） | 淨變動（行） | 縮減比例 | 拆分後子模組（全數 ≤ 980 行） |
|---|---:|---:|---:|---:|---|
| `ui_qt/main.py` | 5,060 | 2,720 | -2,340 | -46.2% | `main_window_shutdown.py` (403)、`main_window_lazy_workspaces.py` (364)、`main_window_setup.py` (791)、`main_window_research_routing.py` (803)、`main_window_bookmarks_timeline.py` (980) |
| `ui_qt/views/workbench_view.py` | 10,460 | 6,062 | -4,398 | -42.0% | `workbench/formatters.py` (821)、`workbench/advice_formatters.py` (295)、`workbench/guided_home_panel.py` (760)、`workbench/home_hero_builder.py` (647)、`workbench/home_hero_renderer.py` (722)、`workbench/advice_cards_panel.py` (912)、`workbench/advice_detail_controller.py` (759) |
| `ui_qt/views/recommendation_view.py` | 10,440 | 5,237 | -5,203 | -49.8% | `recommendation/config_panel.py` (898)、`recommendation/result_panel.py` (843)、`recommendation/result_panel_sections.py` (328)、`recommendation/snapshot_display.py` (865)、`recommendation/personal_policy_flow.py` (886)、`recommendation/personal_candidate_flow.py` (790)、`recommendation/execution_flow.py` (474)、`recommendation/saved_result_flow.py` (549) |
| `ui_qt/views/portfolio_view.py` | 10,782 | 7,869 | -2,913 | -27.0% | `portfolio/dialogs.py` (308)、`portfolio/visuals.py` (260)、`portfolio/positions_panel_controller.py` (890)、`portfolio/paper_panel_controller.py` (937)、`portfolio/paper_tabs_builder.py` (793) |
| **合計（12 個追蹤檔）** | **83,928** | **69,074** | **-14,854** | **-17.7%** | **27 個新子模組，0 超標、0 遺失** |

## 3. 逐切片 Commit 清單

1. `594450f5e` — `refactor(ui_qt): extract MainWindowShutdownCoordinator from ui_qt.main`
2. `10d61105c` — `refactor(ui_qt): extract lazy workspace lifecycle and builders from ui_qt.main`
3. `4fd91d29e` — `refactor(ui_qt): extract workspace construction and signal wiring into ui_qt.main_window_setup`
4. `46ab67f33` — `refactor(ui_qt): extract research source routing into ui_qt.main_window_research_routing`
5. `0f5a6c400` — `refactor(ui_qt): extract bookmarks and research timeline flows into ui_qt.main_window_bookmarks_timeline`
6. `fea2b8992` — `refactor(ui_qt): extract workbench and advice formatters into ui_qt.views.workbench`
7. `a6ab12655` — `refactor(ui_qt): extract guided home summary panel from workbench_view`
8. `50c98a8af` — `refactor(ui_qt): extract home hero visuals and bottom trio from workbench_view`
9. `ebf71ee00` — `refactor(ui_qt): extract workbench advice panels and detail controller into ui_qt.views.workbench`
10. `efb4f37af` — `refactor(ui_qt): extract recommendation config panel into ui_qt.views.recommendation.config_panel`
11. `a9ab3d955` — `refactor(ui_qt): extract recommendation result panel and snapshot display into ui_qt.views.recommendation`
12. `45a14a59f` — `refactor(ui_qt): extract personalization policy and candidate flows from recommendation_view`
13. `c28c9262d` — `refactor(ui_qt): extract recommendation execution and saved result flows and preserve dialog seams`
14. `9f0239b9a` — `refactor(ui_qt): extract portfolio dialogs and visual widgets into ui_qt.views.portfolio`
15. `e6f18f3e2` — `refactor(ui_qt): extract portfolio positions panel controller into ui_qt.views.portfolio`
16. `72a2f027c` — `refactor(ui_qt): extract portfolio paper and monitoring panel controller into ui_qt.views.portfolio`
17. `73bbfb2b4` — `refactor(ui_qt): extract portfolio paper and monitoring tabs builder into ui_qt.views.portfolio`

## 4. 相容性與 Gate 4 金融／帳本契約核對

- **既有介面與測試縫（seams）保留**：
  - 所有四大原檔（`MainWindow`、`UnifiedDecisionWorkbenchView`、`RecommendationView`、`PortfolioView`）保留原公開與私有方法簽章，以薄委派呼叫子模組；所有模組級輔助函式與元件類別（如 `AddTradeDialog`、`AddJournalDialog`、`GradientCard`、`_PaperNavComparisonWidget`、`_StressPositionsTableModel`、`_home_public_text`、`_advice_warning_text` 等）均於原模組重新匯出。
  - `main_window_shutdown.py`、`main_window_setup.py`、`main_window_lazy_workspaces.py` 透過 `ui_qt.main` 動態解析視圖與 `record_diagnostic`／worker 函式，維持既有 `monkeypatch` 測試縫。
  - `recommendation/*_flow.py` 與 `portfolio/paper_panel_controller.py` 透過原模組解析 `QMessageBox`／`QInputDialog`，維持對話框 monkeypatch 測試縫。
- **Gate 4 帳本與金融計算契約**：
  - `portfolio_view.py` 內既有 canonical identity 核驗、帳本讀寫與 `Decimal`／`ROUND_HALF_UP` 精確計算（含 `AddTradeDialog` 與持倉／Paper 計算）維持原邏輯不變，未新增裸 `float` 金融計算，亦未修改任何 `portfolio_module` 或正式資料帳本結構。
  - `test_formal_portfolio_ledger.py` 與 `test_formal_simulated_portfolio_ledger.py` 全數通過。

## 5. 受控 QA 與回歸驗證收據

所有重型 Python 驗證均透過共用 Windows Job Object 執行器 `scripts/run_bounded_qa.py` 執行，確認自然排空 `active_processes_before_close = 0`。

### 必驗共同門檻（`docs/agents/shared_context.md`）

| 檢查項目 | 指令摘要 | 結果 | 備註 |
|---|---|---|---|
| Update / Workbench UI 回歸 | `pytest tests/test_ui_qt_update_view_workbench.py -q -o addopts=` | **PASS (118 passed, 5.43s)** | `rc=0`, `active=0` |
| Update Tab 驗證腳本 | `scripts/qa_validate_update_tab.py` | **PASS (24 passed, 0 failed, 4 skipped)** | `rc=0`, `active=0` |
| 全套件 `mypy` | `mypy ui_qt app_module data_module analysis_module backtest_module decision_module portfolio_module runtime` | **PASS (0 issues / 1,295 source files)** | `rc=0`, `active=0` |
| 嚴格行數棘輪 | `scripts/check_file_size_ratchet.py --strict --base-ref dev` | **PASS (-14,854 lines, 0 violations)** | `rc=0`, `active=0` |
| 棘輪工具單測 | `pytest tests/test_file_size_ratchet.py -q -o addopts=` | **PASS (5 passed, 1.27s)** | `rc=0`, `active=0` |

### 四大目標分組回歸驗證

| 目標 | 測試套件 | 結果 |
|---|---|---|
| `main.py` | `test_main_window_coordinator.py`、`test_main_window_navigation_returns.py`、`test_main_window_services.py`、`test_ui_qt_shutdown_coordinator.py`、`test_industry_theme_main_navigation.py`、`test_daily_market_cohort_main_bridge.py`、`test_ui_qt_research_paper_prerequisite_main.py` | **PASS (41 passed, rc=0, active=0)**；另 `test_ui_qt_stock_research_navigation.py`（6 passed）與 `test_ux03_research_bookmark_ui.py`（12 passed）測試斷言全數通過，僅於 Windows Qt offscreen teardown 出現既有 `0xC0000409` 結束碼 |
| `workbench_view.py` | `test_ui_qt_workbench_view.py`、`test_workbench_visuals.py`、`test_ui_qt_workbench_home_single_page.py`、`test_workbench_view_presenter.py`、`test_ui_qt_workbench_candidate_selection.py`、`test_ui_qt_workbench_candidate_return.py`、`test_ui_qt_workbench_theme_entry.py`、`test_ui_qt_v5_workbench_guided.py`、`test_ui_qt_workbench_portfolio_health_navigation.py` | **PASS (133 passed in 30.77s, rc=0, active=0)** |
| `recommendation_view.py` | `test_ui_qt_recommendation_layout.py`、`test_ui_qt_recommendation_profiles.py`、`test_ui_qt_recommendation_metadata.py`、`test_ui_qt_recommendation_portfolio_results.py`、`test_ui_qt_recommendation_next_steps_copy_text.py`、`test_ui_qt_recommendation_calendar_error.py`、`test_ui_qt_recommendation_saved_chart.py`、`test_ui_qt_saved_recommendation_compact_layout.py` | **PASS (35 + 24 + 7 passed across slices, rc=0, active=0)** |
| `portfolio_view.py` | `test_ui_qt_portfolio_view.py`、`test_ui_qt_portfolio_v2_sections.py`、`test_ui_qt_portfolio_scenario_stock_report.py`、`test_ui_qt_portfolio_strategy_metric_missing.py`、`test_formal_portfolio_ledger.py`、`test_formal_simulated_portfolio_ledger.py` | **PASS (160 passed in 18.67s, rc=0, active=0)** |

## 6. 已知既有基準差異與未涵蓋界線（誠實揭露）

1. **既存在於 `dev` 的既有測試失敗（非本次重構引入）**：
   - `tests/test_ui_qt_decision_desk_main_integration.py`：測試替身 `_DummyResearchTimelineView` 缺少 `page_header`、`_DummyDecisionDeskView` 缺少 `capture_snapshot_callback`。
   - `tests/test_workbench_advice_contract.py`：4 項既有斷言失敗（`Why Not：最終入選 · 結果=未通過` 格式、`advice_presentation_detail.verticalScrollBar().maximum() == 0`、`advice_empty_label` 文案）；同檔其餘 16 項通過。
   - `tests/test_ui_qt_recommendation_exact_saved_entry.py::test_public_exact_open_compacts_empty_canonical_result_to_one_row_frame`：`status_top = 217 <= 24`（其餘 12/13 項通過）。
   - `tests/test_ui_qt_recommendation_execution.py::test_recommendation_result_change_uses_taiwan_market_direction_colors`：`PandasTableModel` `ForegroundRole` 既有色彩斷言。
2. **未涵蓋界線**：
   - 本次為純結構重構與離屏 Qt 自動化驗證，未執行實機桌面人工 UAT，亦未變更使用者可見操作流程（故未改寫 `docs/07_guides/APPLICATION_MANUAL.md`）。
   - 隔離分支 `ag/ui-refactor-20261228` 尚未合併至 `dev`，待 Codex 獨立複核後再行整合。
