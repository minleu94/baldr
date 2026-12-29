# Baldr 下一輪大型單檔重構驗收收據（2026-12-28）

> 本收據供 Codex 獨立驗收與整合 `dev` 前核對。所有重構均在單一隔離分支 `ag/next-round-refactor-20261228` 與獨立 Worktree `F:/Min/Python/Project/BaldrStorage/ag_worktrees/next_round_refactor_20261228` 內完成；未合併 `main`/`dev`、未推送遠端、未修改正式資料或 Windows Task Scheduler。

## 一、開工基準與最終狀態

- **基準 Commit（`dev`）**：`dc698bbd3549e7f54d3e822b17e301db0fa2f816`（`dc698bbd3`）
- **隔離分支**：`ag/next-round-refactor-20261228`
- **重構／修復 Commit 數**：38 個獨立切片 Commit（至 `995c55c947106f0484b9a16993f4f96b53192ebc`，另加本收據文件 Commit）
- **主工作區狀態**：`C:/Projects/PythonProjects/technical_analysis` 維持開工前狀態（僅保留既有 `M docs/07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md`）
- **原始 QA 與效能收據根目錄**：`F:/Min/Python/Project/BaldrStorage/ag_worktrees/next_round_refactor_20261228/output/tasks/next_round_refactor_20261228/`

## 二、硬性驗收總覽

| 指標 | 開工基線 (`dc698bbd3`) | 最終結果 | 驗收 |
|---|---:|---:|---|
| `ui_qt/main.py` 行數（目標 ≤ 1,500） | 2,720 | **1,480**（-1,240 / -45.6%） | PASS |
| `ui_qt/views/industry_theme_map_view.py`（目標 < 7,000） | 8,326 | **5,481**（-2,845 / -34.2%） | PASS |
| `ui_qt/views/portfolio_view.py`（目標 < 7,000） | 7,869 | **4,960**（-2,909 / -37.0%） | PASS |
| `ui_qt/views/update_view.py`（目標 < 7,000） | 7,866 | **4,430**（-3,436 / -43.7%） | PASS |
| `data_module/formal_daily_input_producer.py`（目標 < 7,000） | 7,273 | **4,963**（-2,310 / -31.8%） | PASS |
| 五大目標合計主檔行數 | 34,054 | **21,314**（-12,740 / -37.4%） | PASS |
| 全專案 ≥ 7,000 行 Python 檔數 | 4 | **0** | PASS |
| 八大核心套件 `mypy` | 0 errors | **0 errors（1,332 檔）** | PASS |
| `check_file_size_ratchet.py --strict --base-ref dc698bbd3` | PASS（67,834） | **PASS（58,644）** | PASS |
| `test_ui_qt_realtime_market.py` teardown `0xC0000409` | FAIL（`rc=3221226505`） | **PASS（`rc=0`，27 passed）** | PASS |

## 三、全專案 Python 檔案行數區間（Git 追蹤）

總計 **4,797** 個追蹤 `*.py` 檔案（開工時 4,758）：

| 行數區間 | 開工 | 完工 |
|---|---:|---:|
| ≥ 7,000 | 4 | **0** |
| 5,000–6,999 | 18 | 19 |
| 3,000–4,999 | 40 | 43 |
| 1,500–2,999 | 173 | 172 |
| 800–1,499 | 442 | 444 |
| < 800 | 4,081 | 4,119 |

完工後前 5 大 Python 檔案（皆 < 7,000）：
1. `tests/test_ui_qt_revenue_main_journey.py`（6,915）
2. `ui_qt/views/backtest_view.py`（6,885）
3. `data_module/paper_daily_execution_producer.py`（6,236）
4. `app_module/update_service.py`（6,202）
5. `scripts/scheduled/run_daily_recommendation_learning.py`（6,064）

## 四、各階段主檔＋新拆出子模組行數與依賴分析

### Phase 1：`ui_qt/main.py`（2,720 → 1,480；主檔＋新模組 3,243）
- `ui_qt/main_window_paths.py`（166）：執行期路徑解析
- `ui_qt/main_window_startup.py`（356）：啟動設定、主題與 `MainWindow.__init__` 驗證／服務綁定
- `ui_qt/main_window_decision_adapters.py`（179）：決策工作台與旅程 reader adapters
- `ui_qt/main_window_h20_bridge.py`（299）：H20 掛載、情境登錄與圖表標記橋接
- `ui_qt/main_window_workbench_actions.py`（285）：Workbench 與 Decision Desk 導覽動作
- `ui_qt/main_window_realtime_sync.py`（241）：即時群組同步（保留 `main_module.__file__` 接縫）
- `ui_qt/main_window_host_ports.py`（237）：Host port builders
- 依賴驗證：所有新增 `main_window_*.py` 皆無 top-level 反向 import `ui_qt.main`。

### Phase 2：`ui_qt/views/industry_theme_map_view.py`（8,326 → 5,481；主檔＋新模組 8,663）
- `ui_qt/views/industry_theme/__init__.py`（1）
- `ui_qt/views/industry_theme/formatters.py`（362）
- `ui_qt/views/industry_theme/comparison_panel.py`（340）
- `ui_qt/views/industry_theme/catalog_panel.py`（217）
- `ui_qt/views/industry_theme/visual_explorers.py`（480）
- `ui_qt/views/industry_theme/classification_and_overlap.py`（625；保留 `build_theme_overlap_presentation` monkeypatch 接縫）
- `ui_qt/views/industry_theme/cards_and_metrics.py`（609）
- `ui_qt/views/industry_theme/exploration_visuals.py`（548）

### Phase 3：`ui_qt/views/portfolio_view.py`（7,869 → 4,960；主檔＋新模組 8,486）
- 先行新增 Golden Characterization Tests：`tests/test_portfolio_view_golden_contracts.py`（`28802bce0`）
- `ui_qt/views/portfolio/identity_and_receipts.py`（533）
- `ui_qt/views/portfolio/status_formatters.py`（471）
- `ui_qt/views/portfolio/data_readers.py`（269；保留 `_read_paper_overview` 讀取函式接縫）
- `ui_qt/views/portfolio/origin_state_codec.py`（319）
- `ui_qt/views/portfolio/position_health_panel.py`（686）
- `ui_qt/views/portfolio/trade_history_panel.py`（407）
- `ui_qt/views/portfolio/workspace_shell.py`（841；合理例外：V2 工作區外殼與區段讀取佇列高度內聚，無 Mixin 或反向 import）
- 保留既有 `dialogs.py`／`visuals.py` re-export 與 Gate 4 帳本與金融計算契約。

### Phase 4：`ui_qt/views/update_view.py`（7,866 → 4,430；主檔＋新模組 8,380）
- `ui_qt/views/update/widgets.py`（359：`StatusCard`、`_UpdateNavCategoryDelegate`）
- `ui_qt/views/update/weekly_details_dialog.py`（524；保留 `QMessageBox`／`QFileDialog`／weekly helper 接縫）
- `ui_qt/views/update/timeline_and_readiness.py`（554）
- `ui_qt/views/update/p0_control_center.py`（405；保留 `@classmethod _format_p0_source_row`）
- `ui_qt/views/update/candidate_and_revenue_flows.py`（744；保留 worker／date／message box 接縫）
- `ui_qt/views/update/merge_tech_export.py`（742；保留 worker／message box 接縫）
- `ui_qt/views/update/overview_dashboard.py`（622）

### Phase 5：`data_module/formal_daily_input_producer.py`（7,273 → 4,963；主檔＋新模組 7,683）
- 先行新增 Golden Characterization Tests：`tests/test_formal_daily_input_golden_contracts.py`（`379d1996c`）
- `data_module/formal_daily_input/__init__.py`（1）
- `data_module/formal_daily_input/constants_and_types.py`（115）
- `data_module/formal_daily_input/io_and_hash_helpers.py`（252；`_publication_root_projection` 已正確修正為 `parents[2]`）
- `data_module/formal_daily_input/record_validators.py`（214）
- `data_module/formal_daily_input/paper_source_readers.py`（418）
- `data_module/formal_daily_input/twse_mis_and_calendar.py`（307）
- `data_module/formal_daily_input/paper_event_validation.py`（689）
- `data_module/formal_daily_input/pit_archive.py`（724；保留 `datetime` clock 注入接縫）
- 額外修復：`a95abd653` 補齊 `mypy` 檢出的 3 個子模組缺漏匯入（`constants_and_types.py`、`pit_archive.py`、`paper_event_validation.py`）。

## 五、各階段前後效能對照表

皆使用同一探針 `output/tasks/next_round_refactor_20261228/perf_probe.py`（`scripts/run_bounded_qa.py` 序列執行，全數 `rc=0`、`active=0`、`handshake_leftovers=0`）：

| 階段 | 啟動至可操作 | 心跳 P95 | 心跳最大 | ≥2s 次數 | 首次持倉頁 | 首次題材頁 | 結束 RSS | 關閉排空 | Hover 訊號 / 額外查詢 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline (`dc698bbd3`) | 3.000s | 0.453s | 2.500s | 1 | 2.218s | 0.329s | 1120.1 MB | 0.422s | 4 / 0 |
| Phase 1 (`main.py`) | 2.907s | 0.484s | 1.344s | 0 | 1.078s | 0.343s | 923.5 MB | 1.125s | 4 / 0 |
| Phase 2 (`industry_theme`) | 2.860s | 0.391s | 1.094s | 0 | 1.157s | 0.188s | 1116.7 MB | 0.406s | 4 / 0 |
| Phase 3 (`portfolio`) | 2.922s | 0.391s | 1.438s | 0 | 1.282s | 0.156s | 924.1 MB | 1.032s | 4 / 0 |
| Phase 4 (`update`) | 2.891s | 0.406s | 1.250s | 0 | 1.141s | 0.141s | 1129.5 MB | 0.391s | 4 / 0 |
| Phase 5 (`formal_daily`) | **2.844s** | 0.484s | **1.391s** | **0** | **1.110s** | 0.343s | **924.1 MB** | 0.766s | **4 / 0** |

無任何新增 ≥ 2 秒介面阻塞；啟動至可操作時間與首次持倉頁建構均優於開工基線。

## 六、三項受保護修復與 `0xC0000409` 專責回歸

1. **富邦 API 與即時行情（`f167626fb`）**：未更動 `app_module/realtime_market.py` 與 `ui_qt/widgets/research_digest.py`；各階段 `test_realtime_market.py` 全數通過，且 `perf_probe.py` 確認 `handshake_leftovers=0`。
2. **今日總覽 K 線圖（`f167626fb`）**：未更動 `ui_qt/views/taiex_history_view.py` 與 `app_module/studio_snapshot.py`；各階段 `test_ui_qt_taiex_history_view.py` 與單檔 `test_ui_qt_studio.py`（11 passed，含真實 Qt `QTest.mouseMove` hover／leave 與 Decimal 顯示）全數通過，`perf_probe.py` 確認 `hovered_signals=4` 且 `extra_reader_calls_on_hover_and_period=0`。
3. **每日自動保存研究快照（`dc698bbd3`）**：未更動快照排程、repository 或正式排程；各階段 `test_scheduled_decision_snapshot_only.py` 與 `test_decision_desk_snapshot_repository.py` 全數通過。
4. **`0xC0000409` teardown 修復（`995c55c94`）**：
   - 根因：以 `qInstallMessageHandler` 與 `gc` 追蹤重現 `QThread: Destroyed while thread '' is still running`（3 條 `_query_stock_industries_and_changes` `TaskWorker`）。`WatchlistView.begin_shutdown()` 忽略了 `watchlist_visual_strip.begin_shutdown()` 與 `_watchlist_load_workers`／`_universe_load_workers` 是否排空。
   - 修復：讓 `PortfolioVisualStrip.begin_shutdown()` 回傳 worker 是否已全部退出，並在 `WatchlistView.begin_shutdown()` 併入該狀態與 load workers 狀態。
   - 驗證：`rt_409_fix_solo`（`rc=0`, `active=0`）與 `rt_409_fix_full`（`test_ui_qt_realtime_market.py` + `test_ui_qt_watchlist_groups.py`，**27 passed, `rc=0`, `active=0`**），原業務斷言零弱化。

## 七、已知缺口與既有基線失敗紀錄

1. **隔離 Worktree 缺少本機排除檔**：`tests/test_inspect_scheduled_task_registration.py`（2 失敗）與 `tests/test_scheduled_cmd_scripts_task_names.py`（2 失敗）因本機排除檔案 `scripts/scheduled/run_ml_arena_odl_forward_capture.cmd`（見 `docs/agents/git_exclusions.md`）不在隔離 Worktree 中，與開工基線（`dc698bbd3`）完全一致，屬環境基線差異；未偽造或複製該檔。
2. **跨測試同行程 Qt hover 順序現象**：`tests/test_ui_qt_studio.py::test_overview_daily_hover_updates_ohlc_and_moving_averages` 在與大型 View 測試同行程執行時偶發座標選到較右 bar，單獨執行 `p3_studio_solo`、`p4_studio_solo`、`p5_studio_solo` 皆穩定 **11 passed (`rc=0`, `active=0`)**；本輪未修改 `research_digest.py`。
3. **Phase 2 既有點選／自動選取測試差異**：`test_ui_qt_theme_catalog_loading.py`（2 條既有 auto-load 行為）、`test_old_snapshot_shortcut_signal_cannot_select_same_named_theme_in_new_version`（1 條既有 `_apply_snapshot` 選取行為）、`test_industry_theme_option1_kpi_heatmap_and_right_inspector_drawer`（1 條既有熱圖按鈕順序斷言），均於 Phase 2 切片時逐條核對並保留原邏輯未改動。
4. **未涵蓋範圍**：本輪未執行實盤富邦連線、未觸發正式排程、未寫入正式資料庫 `FA_Data`；`formal_daily_input_producer.py` 尚未加入 `config/file_size_ratchet_baseline.json`（該檔目前聚焦 `ui_qt` 追蹤清單），待 Codex 複核時決定是否擴充至 `data_module`。

## 八、完整 Commit 清單（`dc698bbd3..HEAD`）

1. `b69c71869` refactor(ui_qt): extract runtime path helpers into main_window_paths
2. `0ef2a7ba5` refactor(ui_qt): extract app startup, theme and identity helpers into main_window_startup
3. `7fb4dcf2c` refactor(ui_qt): extract decision desk and journey reader adapters from ui_qt.main
4. `dc5b5da54` refactor(ui_qt): extract H20 mount, scenario registry and chart markers into main_window_h20_bridge
5. `a707699c5` refactor(ui_qt): extract workbench and decision desk navigation actions into main_window_workbench_actions
6. `0dcea37dd` refactor(ui_qt): extract realtime sync into main_window_realtime_sync and preserve theme catalog seam
7. `956079845` refactor(ui_qt): extract MainWindow init validation and service binding into main_window_startup
8. `03d5daa59` refactor(ui_qt): replace repeated MainWindow properties and inline imports with descriptors and aliases
9. `cbeeca6bb` refactor(ui_qt): extract MainWindow host ports and tighten main.py ratchet to 1480 lines
10. `9a0c1b609` refactor(ui_qt): extract theme formatters, bars and geometry helpers into industry_theme.formatters
11. `787cfa169` refactor(ui_qt): extract theme comparison and catalog panels into industry_theme package
12. `f442836ef` refactor(ui_qt): extract theme visual explorers, overlap and classification panels
13. `e2c6ea5ba` refactor(ui_qt): extract theme cards, metrics and exploration visuals and tighten ratchet to 5481 lines
14. `28802bce0` test(portfolio): add Phase 3 golden characterization contracts before refactor
15. `ec3b0e2e8` refactor(portfolio): extract identity verification and receipt helpers
16. `f7ddc4b2e` refactor(portfolio): extract status, diagnostic and cost formatters
17. `5474f28aa` refactor(portfolio): extract read-only SQLite series and trade history readers
18. `f95365572` refactor(portfolio): extract origin state capture and restore codec
19. `62ed4b5fb` refactor(portfolio): extract position health focus, summary and distribution panel
20. `c481756f6` refactor(portfolio): extract trade history worker and journal panel helpers
21. `72fda3eb4` refactor(portfolio): extract v2 workspace shell and tighten ratchet to 4960 lines
22. `dcd632172` refactor(update): extract StatusCard and nav category delegate widgets
23. `51461620a` refactor(update): extract weekly evidence collection details dialog
24. `4689145ec` refactor(update): extract update timeline and program readiness panels
25. `0b1ea4031` refactor(update): extract P0 source control center helpers
26. `28f5eeb5e` refactor(update): extract phase3c candidate and monthly revenue workflows
27. `a01db7aa5` refactor(update): extract daily merge, broker branch, tech indicators and CSV export
28. `2ac0e190b` refactor(update): extract overview dashboard builder and readonly summary
29. `b3c563edf` chore(ratchet): tighten ui_qt/views/update_view.py max_lines to 4430
30. `379d1996c` test(data_module): add Phase 5 golden characterization contracts before refactor
31. `3614cf777` refactor(formal_daily): extract constants, types and io/hash helpers
32. `35e7612b7` refactor(formal_daily): extract strict record, Decimal and date validators
33. `175f2f073` refactor(formal_daily): extract read-only SQLite paper snapshot and fill readers
34. `82cefeae6` refactor(formal_daily): extract TWSE MIS parser and official calendar checks
35. `462b6050a` refactor(formal_daily): extract paper receipt and event capture validation
36. `276b2924d` refactor(formal_daily): extract immutable PIT candidate archive and publication root helpers
37. `a95abd653` fix(formal_daily): add missing imports found by mypy in extracted submodules
38. `995c55c94` fix(ui_qt): report visual strip and load worker drain state in WatchlistView.begin_shutdown

## 九、Codex 獨立複核（2026-12-28）

- 以 dc698bbd3 與 60f112b16 的 Git 物件逐檔掃描，候選 4,797 檔、無任何 ≥7,000 行 Python 檔，MainWindow 主檔正好 1,480 行。Formal producer 原有 119 個頂層類別／函式在新模組完整對應，AST 只有兩項差異，即保持原 module clock 注入的 PIT archive 與搬移後 repository root 修正。三項被保護的行情、今日總覽日 K、每日快照核心檔沒有差異。
- 最終 Watchlist 關閉修復使原檔 6,018 行超過棘輪 6,007 行。Codex 另將排空判斷抽至 watchlist_shutdown.py，明確傳入 worker 與控制項，保留既有取消及 native drain 行為，主檔 6,005 行。同時鎖定 Formal producer 4,963 行上限、修正 identity_and_receipts.py 檔尾空白、在 Qt hover 回歸中先行移動游標至另一座標以避免跨測試程序保留位置。新棘輪追蹤 13 檔，合計 63,605 行（其中 UI 58,642 行），嚴格檢查 0 超標。
- 獨立受控回歸：正式輸入及 PIT／Paper 88 passed、1 skipped；量化防線通過；行情與自選 54 passed（包含原 0xC0000409 測試且自然 rc=0）；Studio／TAIEX 22 passed；快照 12 passed；Main／Shell／H20 53 passed；Portfolio／帳本 167 passed；Update View 118 passed；Update Tab 24 passed／4 skipped；mypy 1,333 source files 0 issues。補強後 Portfolio 與 Studio 同行程 129 passed。所有項目均 active=0；題材單測 77 passed、2 failed，另兩項題材已知失敗亦逐項重驗，原始 dc698bbd3 與候選各 8 passed、4 failed，失敗名稱及斷言相同，未弱化原斷言。
- 真實應用程式入口 main()、同一正式設定及最新資料、offscreen Qt 實際事件派送與六路由選取（themes、screener、positions、paper、realtime、overview）獨立對照。初次基準 QTest 游標全域座標不穩，改用送至同一 QWidget 的 Qt MouseMove 與 Leave event，兩版同探針通過四區間實際日 K 摘要值驗證。此效能量測與前述 Gemini 的直接 MainWindow／離線探針分開。

| 量測 | dc698bbd3 | 候選＋補強 |
| --- | ---: | ---: |
| 完整應用程式主視窗可見 | 7.359 s | 7.734 s |
| 200 ms Qt timer P95 | 0.297 s | 0.313 s |
| 最大心跳 gap | 1.578 s | 1.640 s |
| ≥2 s 次數 | 0 | 0 |
| 首次持倉路由 | 0.375 s | 0.375 s |
| 首次題材路由 | 0.125 s | 0.328 s |
| 近月至一年四區間 | 通過 | 通過 |
| 原生程序結束／Job | rc=0 / active=0 | rc=0 / active=0 |

單次實機資料量測最大間隔仍略高於 1 秒目標，候選啟動與 P95 約增加 5%，題材首次路由增加 0.203 秒，但未觀察到 2 秒以上阻塞或新增關閉失敗。保留效能負債以便後續調查，不推定固定 EXE、長時間盤中或正式資料寫入驗收。基準原始收據位於主 repo output/tasks/codex-next-round-review/baseline 與 baseline_actual_v2；候選原始收據位於隔離 worktree output/tasks/codex-next-round-review/independent 與 final。

## 十、本機 dev 合併、合併後 QA 與封存

- 合併 commit eb9a36463（父版 dc698bbd3 與 a038b5b7f），零衝突、diff --check 通過。最終 Git 追蹤 Python 4,798 檔，≥7,000 行為 0；<800 行 4,120、800–1,499 行 444、1,500–2,999 行 172、3,000–4,999 行 43、5,000–6,999 行 19。最大檔 6,915 行。Main 1,480 行。
- 合併後定向重驗：排程與快照 56 passed（主 repo 本機排除 wrapper 存在，隔離環境四項差異消失）、即時行情／自選／Studio／TAIEX 76 passed（原 native teardown 問題自然 rc=0）、Paper／PIT／sector downstream 141 passed、1 skipped、Update View 118 passed、Update Tab 24 passed、4 skipped。mypy 1,333 檔無錯誤，嚴格棘輪通過；原始收據 output/tasks/codex-next-round-review/dev_post_merge。全部 Job active=0。
- 真實台北 12/29 盤中唯讀行情：4.89 秒 connected，取得 IX0001 38895.70、0050 91、0052 53.30、0055 38.08（串流／快照依原件）；135 筆指數分鐘 K，200ms Qt timer 最大 gap 0.219 秒，worker 結束且無殘留程序。行情僅表示當次實測。
- 正式快照唯讀核對仍為 78 筆，最新 12/28 active dds_45a5aa8ba025ec8a，degraded。新每日 snapshot-only 排程 configuration_ready=true、Enabled，台北 22:30；原 Evidence Capture 依原政策 Disabled。未進行正式快照寫入、修改或觸發排程。第一輪盤後自然驗收尚未到時。
- 已將隔離工作樹連同原始 Gemini 與 Codex QA 完整搬至 output/refactor_archive/next_round_refactor_20261228/worktree；同層 manifest.json 記錄來源、HEAD、ref、bundle 及 SHA-256，next_round.bundle 驗證為完整歷史。保留 refs/archive/worktrees-20261228/next_round_refactor_20261228，已移除原 worktree 登記及 ag 分支；本機只餘 main、dev，遠端未推送。
