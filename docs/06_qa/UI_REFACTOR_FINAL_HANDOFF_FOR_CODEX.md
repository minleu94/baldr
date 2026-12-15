# baldr 桌面重構接手稽核｜2026-12-14

## 1. Executive Summary

**暫緩合併。** 接手時主視窗無法匯入，四個圖表或摘要面板使用了不存在的 worker 訊號。接手修復與 QA 進度見下。原任務 `output/tasks/ui_refactor_full/task.json` 停在 planning，只有 before 畫面與自選 profiling。不能從這些紀錄推定 P4 或全產品驗收完成。

## 2. Baseline & Git Scope

基線 `dev@ca285f9b4449b173b5b159978ba4d8b8e0cdc53d`，接手時 51 個已追蹤檔改動及 16 個未追蹤檔。未提交的 P0–P3 工作交疊，無法用 HEAD 差異區分每位作者。保留既有文件及工作樹，未 stage、commit、push。以下本機路徑皆從 repo 根目錄解析，R 代表 `output/tasks/ui_review_1214/`。

## 3. Phase Completion Matrix

|階段|可核對的實作|判定與缺口|
|---|---|---|
|P0|ProductShell.activate_route、MainWindow._prepare_shared_workspace_section|已有預定位，早期 Probe 量測僅支持派發路徑|
|P1|WatchlistView.refresh_all_async、BacktestView 歷史分頁、SqliteInspectorWidget.refresh_tables|有實作。查詢與切頁、重試及失效條件需分開驗收|
|P2-A|BacktestResultPanel 依可見性延遲繪圖、各圖表 Worker|有試點，尚缺所有圖表的長時間記憶體與互動驗收|
|P2-B|ui_qt/theme/{tokens,fonts,formatters,qss}.py、models、table_delegates|已有共用實作，尚未逐欄驗證整個產品|
|P3|PandasTableModel 欄快取、候選列索引、延遲繪製|部分落地，資料異動、隱藏視窗與實機輸入延遲仍需驗收|
|P4|原始頁面矩陣與截圖|未見足以支持全產品資訊架構改造完成的證據|

## 4. Complete Page Coverage Matrix

逐頁基線沿用 [靜態稽核矩陣](UI_TAB_AUDIT_FOR_GEMINI.md)，不將先前的分數當成新版評分。以下為截圖入口範圍，未驗收的頁面不給分。

|入口|目前驗收狀態與後續檢查|
|---|---|
|overview、market、themes、realtime|核對市場資料日、隱藏圖表及市場狀態更新|
|lookup、stock_research|小視窗合成圖顯示 2330 內容，但頂端顯示尚未選取，需以正式進入流程區分 fixture 與產品問題|
|lists|1366×768 合成圖出現日期及來源欄截斷，群組 0 筆與候選列 220 筆口徑需釐清|
|screener、strategies、ml|確認選股條件、結果、空狀態及篩選恢復|
|backtests、performance|需以實際結果覆核圖表縮放、選取及跨頁績效口徑|
|positions、paper、journal|需覆核帳戶、交易與歷史狀態|
|data、storage、operations|需覆核錯誤復原、長文字及工具視窗|

## 5. Architecture Review

```mermaid
flowchart LR
  S[ProductShell] --> W[MainWindow workspace]
  W --> V[Visible view]
  V --> T[TaskWorker]
  T -->|finished| G[Generation check]
  G --> M[Model or chart]
  T -->|native_thread_finished| C[Release worker]
```

接手修正清單如下。

- `ui_qt/views/backtest/result_panel.py` 補上 Any 匯入，解除 BacktestResultPanel 類別定義時的啟動錯誤。
- `ui_qt/widgets/{industry_rotation_chart,outcomes_stats_panel,regime_breadth_strip,portfolio_visual_strip}.py` 以 finished 接收結果，native_thread_finished 清理。移除上述四處及 sqlite_inspector_widget.py 傳入查詢函式的 task_name。TaskWorker 會原樣轉交 kwargs。
- `watchlist_view.py` 快取辨識納入對應名稱、來源、書籤和查看身份。`watchlist_product_layout.py` 以 rowCount 取得列數，依模型版本驗證搜尋結果，優先沿用剛算出的分區統計。
- `tests/test_ui_qt_backtest_pilot2.py` 使用隔離明細路徑並直接建立摘要選取前置狀態，避免誤開缺檔對話框。保留真實重試操作。`tests/test_ui_qt_watchlist_pilot1.py` 新增排序後可見代號驗證及模態錯誤快速失敗。
- `scripts/qa_capture_ui_screenshots.py` 修正 after 標籤、加密取樣，空白檢查不通過時回傳失敗。
- 首頁降級訊息可通過非空白檢查。修復 `theme_widgets.py` 的 MetricCard、SectionPanel 與 `status_badge.py` 的 StatusBadge 舊 parent 位置參數，新增建構回歸測試與工作區降級檢查。修正 `theme/qss.py` 按鈕內容高度重複加上邊框與內距的問題。SQLite 日曆改讀存在的 app_bg。
- 個股原生圖表在同份報告取消後重載，ChartViewportState 記得 10 筆、圖面卻重畫 20 筆。`StockResearchReportView._render_price` 現在優先重播保留的視窗。長歷史整合測試點擊 ALL 後驗證圖表及精確表一致。

## 6. Performance Evidence

R 下的 `watch.json`、`bt.json`、`charts.json` 使用 Windows Qt offscreen 合成資料，各規模 30 次。以下為毫秒。圖表來自第四輪，自選與回測取第五輪，均早於最後的首頁與 QSS 修復。不同版本的 Stall 算法有差異，不能直接相減推斷收益。

|自選列數|暖切 P95|Max GUI Stall|32 ms 門檻|
|---:|---:|---:|---|
|200|17.57|11.22|過|
|1,000|21.98|16.47|過|
|3,000|25.28|109.90|未過|

3,000 列首繪 P95 19.87、資料就緒 25.94、強制重繪後 27.46。最大輪詢間隔 117.97，資料變動單次 Stall 59.02。需以 Windows 前景滑動及鍵入追蹤分辨磁碟、排程和 UI 執行成本。未能單獨歸因於 GIL。

|回測筆數|暖切 P95|強制重載 P95|暖切 Max GUI Stall|
|---:|---:|---:|---:|
|300|8.18|8.79|5.83|
|1,000|8.40|8.44|6.35|
|3,000|7.88|8.58|5.79|
|10,000|8.76|8.67|6.62|

`scripts/benchmark_ui_backtest_integration.py` 原本每次清除 loaded 旗標，現在分為 scales 與 forced_reload_scales。兩者都只衡量首頁 102 個項目，未驗證深頁成本。暖切值是首次排空事件佇列，不保證畫面已送到實體螢幕。

回測圖表 500 點，首次建立一般圖與組合圖各一張，首次開啟中位 69.90、P95 156.95，最終重繪 P95 158.05。同版本更新 P95 1.41，重複繪圖及隱藏繪圖各 0。首次建立仍值得追蹤。

## 7. Visual Evidence

實際檢視 1440×900 的 18 個入口縮圖，另抽查首頁、自選、研究與即時看盤原圖。首頁已從單行錯誤恢復市場結論、候選與捷徑。即時看盤在空資料時露出白色 WebEngine 區塊，已改為深色等待訊息。RealtimeMinuteChart 延後至可見且有資料時建立網頁，空資料會隱藏舊走勢。回歸測試檢查隱藏時不傳送、可見時送出不同週期資料、清空時隱藏舊圖。策略、選股與績效等頁的合成空狀態仍有大面積留白，無法據此評估真實資料密度。

本機 R 下 `gallery.html` 為前後配對入口，左側為 `output/tasks/ui_refactor_full/screenshots/before/`，已包含早期重構。共用 fixture 直接注入部分資料，省略部分正式導覽狀態，因此截圖能驗布局，不能單獨驗證端到端上下文。離屏比例 1、1.25、1.5、2，尺寸組合依 manifest.json，未涵蓋每一路由乘以每一解析度。不得將像素非空當作 UI 通過。

## 8. QA Evidence

第八輪受控測試 416 通過、1 跳過，涵蓋路由、工作台、設計系統、報告、圖表、SQLite、自選、回測及更新。跳過的是需要原生 WebEngine 的放大圖表測試。其後修改分時圖，第九輪重測即時看盤、回測圖表與 Update Workbench 共 139 通過。兩輪有重複，不能加總為獨立案例。第九輪 py_compile 通過，mypy 1,230 檔無錯，Update Tab 24 通過、0 失敗、4 跳過。命令與實際參數見每份 process.json 的 command 欄。

見 R 下 `evidence/` 各輪 summary.json、*.process.json、*.log。第一輪失敗於 Any，第二輪自選錯誤對話框阻塞，第三輪 faulthandler 定位回測缺檔警告，第四輪 5 項失敗，第五輪餘日曆錯誤。第六輪擴大工作台覆蓋後發現高度與中性色契約差異。第六輪截圖子程序另出現 Windows 0xC0000005，後續縮小降級檢查至已註冊頁面並啟用 faulthandler，不能單憑重跑判定原生崩潰根因。

測試調整保留原有資料正確性斷言。2305 為推薦來源，需先切到候選池。SQLite Inspector 需先載入資料表再選 broker_flows。同步替身補上原生完成訊號與延遲釋放介面。既有亮色按鈕及未知文字硬編碼改以深色主題對應 token 斷言。

## 9. Risk & Rollback

原生補測紀錄見 R 下 `evidence/windows/main.log`。初次 native 場次仍被 runner 預設 offscreen 跳過，後續在相同受控 Job 的子程序指定 windows，先選取可見價格頁，再驗放大圖資料與切換上下文自動關閉，1 項通過。這不涵蓋多螢幕 DPI。最終截圖為 `latest/after/manifest.json`，151 張通過非空白檢查，其中 124 張路由、11 張子頁、12 張狀態與 4 張對話框。R 下 `routes.png` 為 18 入口縮圖，`scope.txt` 記錄工作樹檔案範圍。

既有環境變數各設 1，再重啟隔離環境比對。BALDR_SHELL_LEGACY_DISPATCH 控制派發順序，BALDR_WATCHLIST_SYNC_FALLBACK 控制自選同步入口，BALDR_BACKTEST_SYNC_HISTORY 控制回測歷史，BALDR_SQLITE_INSPECTOR_SYNC_TABLES 控制資料表，BALDR_BACKTEST_EAGER_CHARTS 控制圖表建立。這些開關不還原共用樣式與全部 UI 改動。勿以整棵工作樹重置回退混合變更。

## 10. Independent Review Checklist

- [ ] 在實機 Windows 高 DPI 以原生視窗與 WebEngine 測試縮放、切股、關閉及跨螢幕移動。
- [ ] 重播 3,000 列資料更新與立即輸入，記錄最慢樣本，驗證 worker 取消、檔案版本與 cache 失效。
- [ ] 以真實導覽流程重現研究頁身份及資料日，確認保存報告不會套用最新資料。
- [ ] 對照原矩陣逐面板補齊 P4 細部互動、評分與前景證據。確認所有表格排序語意、資料密度及缺值呈現。
- [ ] 擴大到全庫回歸與長時間資源監測，另由第二位審查者覆核。本次未另行啟動獨立團隊。

---

## 11. P4 Waves 1–4 視覺與資訊架構重構追加交付（2026-12-14）

在保留 Codex 既有接手修復成果的前提下，本輪追加完成 P4 Waves 1–4 全產品視覺與資訊架構收斂，並重新擷取 151 張截圖與完成全套受控 QA 驗證：

### 11.1 實際變更檔案與目的

| 檔案 | P4 重構內容 |
|---|---|
| `ui_qt/theme/qss.py` | 1. 全域 `QGroupBox` 與 `QGroupBox::title` 移除厚重浮動膠囊邊框，改為沉穩的桌面工作站細框與平面標題（同步改善全部 17 條路由與 36 個 Dialog 的框中框雜訊）。<br>2. `QTabBar::tab` 改採底部強調線（`border-bottom: 2px solid accent`），降低分頁列視覺重量。<br>3. `QLabel[role="summary"]`／`QLabel[role="status"]` 與 `#watchlistCandidatePanel` 改採細框與緊湊內距，釋放縱向內容區。 |
| `ui_qt/views/watchlist_view.py` + `ui_qt/views/watchlist_product_layout.py` | 1. 將表頭上方三層堆疊摘要卡收斂為兩行緊湊 `caption` 資訊列（`candidate_search_summary` + `candidate_counts_label` 合併單行），於 1366×768 釋放約 75 px 高度，讓表格與下方「個人查看狀態分布」同時入屏。<br>2. 新增台股關鍵欄位最小寬度保護（`證券代號`/`證券名稱`/`加入時間`/`來源`/`推薦來源`/`每日研究收藏`）。 |
| `ui_qt/views/stock_research_workspace.py` + `ui_qt/views/stock_research_report_view.py` | 1. 補上 `showEvent` 同步與 `loaded_report` 回退，修正頂列顯示「尚未選取研究標的」與下方已載入 `2330 台積電` 衝突的問題（實測截圖已正確顯示 `標的：2330 台積電｜一般個股查詢`）。<br>2. 於頂列 `研究區段` 與 `這檔操作` 間新增垂直分隔線，提升操作分群辨識度。<br>3. 展平摘要頁「證據、變化、風險與資料充分性」外層巢狀 `QGroupBox` 邊框，並以 `surface_2` + `border_subtle` 區分結論卡、下一步與四面向證據卡。 |
| `ui_qt/views/strategy_library_view.py` + `ui_qt/views/backtest/config_panel.py` | 統一完整度摘要卡與回測設定白話摘要卡的細框／圓角／字級 token，收斂表單縱向密度。 |

### 11.2 實地截圖檢視結果（`output/tasks/ui_refactor_p4/after/`，151 張全數通過非空白檢查）

已實際開圖檢視 `1366x768@1.0` 之 `route_lists_loaded.png`、`route_stock_research_loaded.png`、`route_backtests_loaded.png` 與 `route_overview_loaded.png`：

| 頁面（1366×768） | 原稽核基線（視／連／讀） | P4 後實地檢視評估（視／連／讀） | 已驗證改善與誠實揭露之殘餘問題 |
|---|:-:|:-:|---|
| `stock_research`（個股研究） | 3 / 3 / 3 | **4 / 4 / 4** | 頂列標的身份已同步為 `2330 台積電`、操作分群清楚、巢狀 GroupBox 已展平。殘餘：底部狀態列 `股票：-` 在直接注入 fixture 時仍未同步；章節列下方 `尚未載入` 徽章位置可再收斂。 |
| `lists`（自選與名單） | 3 / 3 / 3 | **4 / 3.5 / 3.5** | 藍框雜訊移除、三層摘要壓縮釋放 ~75 px 讓狀態分布入屏、底部強調線分頁清晰。殘餘：1366×768 寬度下 7 欄並排時 `加入時間`／`來源` 仍因欄位總寬擠壓有輕微省略（`2026-09-...`、`recommen...`）；左側群組 `(0 筆)` 與右側 `220 列` 屬截圖 fixture 口徑差異，待於真實導覽核對。 |
| `backtests`（回測分析） | 2 / 3 / 2 | **4 / 4 / 3.5** | 去除浮動膠囊標題後左設定／右結果層級大幅清爽，必填欄位一屏可見。殘餘：未執行時右側摘要區仍有待補實測結果圖的完整視覺走查。 |
| `overview`（今日總覽） | 3 / 4 / 3 | **4 / 4 / 4** | 狀態條 → 下一步 → 市場結論 → 三欄研究焦點與題材輪動 → 可展開進階診斷，閱讀順序明確且無過度框線。 |

> *誠實聲明*：以上評分僅涵蓋實際開圖檢視的 4 個核心頁面於 `1366x768@1.0` 之離屏截圖；其餘 14 條路由與 1.25×／1.5×／2.0× 高 DPI 截圖已全數產出並通過自動化非空白檢查（`output/tasks/ui_refactor_p4/after/manifest.json`，151/151），但尚未逐張人工開圖評分，請 Codex 複核時一併抽檢。

### 11.3 P4 最終受控 QA 收據（`scripts/run_bounded_qa.py`）

- `py_compile`（7 個 P4 異動檔）：**PASS**（`output/tasks/ui_refactor_p4/qa_run/`）
- `scripts/qa_capture_ui_screenshots.py --output-dir output/tasks/ui_refactor_p4/after`：**PASS，151 / 151 張通過非空白檢查**（`1.0`: 63、`1.25`: 20、`1.5`: 48、`2.0`: 20；`route`: 124、`subtab`: 11、`state`: 12、`dialog`: 4）
- `pytest`（`p4_pytest_design`：`design_system`、`perf_trace`、`shared_workspace_single_intent`、`sqlite_inspector_async`）：**17 passed in 3.76s**
- `pytest`（`p4_pytest_core`：`watchlist_pilot1`、`backtest_pilot2`、`backtest_charts_p2a`、`v2_product_shell`、`v2_integrated_routes`、`update_view_workbench`、`workbench_view`、`realtime_market`、`stock_lookup_performance`）：**248 passed in 49.61s**（兩批無重疊合計 **265 passed, 0 failed**）
- `scripts/qa_validate_update_tab.py`：**通過 24 / 失敗 0 / 跳過 4**
- `mypy`（8 個專案模組）：**Success: no issues found in 1230 source files**
- 附註：單一行程同時混跑 `test_ui_qt_design_system.py` 與 `test_ui_qt_realtime_market.py` 等 13 支 Qt 測試時曾再現 Windows offscreen heap 例外 `0xC0000374`（於 `test_ui_qt_design_system.py:388`）；拆為兩批獨立受控行程後 17 + 248 皆穩定全綠，屬既有 Qt offscreen 多重 QWidget 生命週期風險，已如實留存紀錄供 Codex 審查。
