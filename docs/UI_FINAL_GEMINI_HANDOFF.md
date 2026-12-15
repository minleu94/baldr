# baldr 桌面 UI 整合交接與獨立複核清單

**結論：部分通過，不能簽全產品完成。** Gemini 中途交接後由 Codex 和三組 Terra 接手。HEAD `cbc87c003cd2eceedcdcd3cfbf67507274e12cbb`，development 工作樹，本機證據根目錄 `output/tasks/ui_closeout_1215/`。所有收據路徑均相對於該目錄，舊證據另標。沒有 commit、push、重打包或啟動正式資料更新。

## 追補驗收 · 工作執行緒

- **修正範圍**。[TaskWorker 與 ProgressTaskWorker](../ui_qt/workers/task_worker.py) 維持原有建構、啟動、取消、等待、結果和進度通知介面。兩者現在是 QObject，持有原生 QThread，沒有自訂 QThread 子類的建構和重名訊號。啟動後以 QueuedConnection 派送到背景 _TaskInvocation.execute，結束前歸還執行物件並退出事件迴圈。完成通知經建立端轉送，保留 sender() 為外層 worker。併發重啟時拒絕重入，前一輪完成通知不得提前清除仍在執行的物件。
- **相容性**。儲存庫中使用的 isRunning、isFinished、wait、start 仍可用。外部擴充若依賴 isinstance(worker, QThread) 或未公開的 QThread 方法，需重新核對。未修改任何行情、計算或下單契約。[新增回歸](../tests/test_ui_qt_task_worker.py) 檢查兩種工作連續兩次執行、背景與 GUI 執行緒身分、結果順序與 sender。
- **失敗對照**。threadB/reverseB、forwardB 直接公開內層 finished 時，自選頁依 sender 清除外層 worker 失敗，下一輪讀到失效 QThread。改成外層訊號後該錯誤消失。直接連線版本仍在 threadB/scope1、report 逾時。threadD/diag1、diag2 的逾時堆疊顯示 GUI 在 QTest.qWait 等待重載失敗或版本比較，另一條執行緒無 Python frame。threadD/diag3 跨越編輯，排除於驗收。下方只使用改為佇列後的獨立程序。
- **驗收**。[threadE](../output/tasks/ui_closeout_1215/threadE/) 編譯、工作與取消等 121 項、原 scope2 順序連三輪每輪 126 項、個股與跨頁 138 項、更新工作台 118 項皆通過。updateqa 24 通過、4 跳過，mypy 1235 檔通過。各組不相加。
- **證據邊界**。已移除故障所經的 Python QThread 子類建構路徑。已定位的 sender 錯誤、逾時與原始原生存取違規是三種不同觀察。同序回歸能說明新路徑的表現，無法由此確定最早傾印中的錯誤指標從何而來。原始例外位址與舊收據保留在下方。


### 修正後的連續實機切換

每欄為 30 筆的首繪 P95 / 最長處理，單位 ms。兩次一般反向及正向沿用舊測法，納入受管工作的一欄另以 running_task_workers() 檢查無 parent 工作。最後一輪切換時曾開啟 Windows 設定檢查縮放選項，未改變該輪 DPI。每程序有一輪暖機。四組共 2,040 筆，所有路由都有首繪，抽樣結束時的活動計數為零，不代表服務全域閒置。

|路由|[正向](../output/tasks/ui_closeout_1215/forwardD/routes.json)|[反向](../output/tasks/ui_closeout_1215/reverseD/routes.json)|[反向含受管工作](../output/tasks/ui_closeout_1215/reverseManaged/routes.json)|[再次反向](../output/tasks/ui_closeout_1215/reverseG/routes.json)|
|---|---:|---:|---:|---:|
|今日總覽|9 / 10.6|10.1 / 10.8|7.3 / 9.8|14.2 / 15.4|
|市場分析|22.7 / 14.4|24.9 / 20.1|21.4 / 17.5|25.1 / 23|
|即時看盤|22.6 / 16.9|21.7 / 17.4|20.4 / 18.1|22 / 16.1|
|產業與題材|13.8 / 18.7|10.4 / 14.3|8.4 / 13.1|11.8 / 13.9|
|綜合選股|16.6 / 14.5|14.5 / 12|14.5 / 12.3|15.3 / 15.1|
|個股查詢|5.9 / 7.1|6 / 5|5.1 / 4.3|7.1 / 5.4|
|自選與名單|10.8 / 10.7|7 / 10.8|5.7 / 10.7|8.2 / 8.9|
|持倉管理|12.1 / 9.8|15.1 / 12.7|15.1 / 10.9|16.2 / 11.3|
|模擬帳與配置|29.5 / 20.2|31.5 / 20.6|28 / 19.6|29.1 / 20.3|
|研究紀錄與覆盤|18.7 / 14.3|15.5 / 18.2|13.6 / 12.8|14.7 / 13.1|
|策略庫|19.9 / 19|22 / 17.8|18.6 / 15.5|17.8 / 14.1|
|回測分析|27.9 / 20.8|26.7 / 22.8|26.2 / 21.4|24.5 / 20.5|
|績效比較|6.1 / 6.3|8.6 / 8.3|8.3 / 7.8|8.2 / 11.6|
|ML研究|13.9 / 12|20.2 / 12.7|16.2 / 14.5|18.3 / 15.7|
|資料更新|23.1 / 17.2|21.4 / 18.7|21.3 / 21.4|19.5 / 16.6|
|系統狀態與診斷|16.5 / 15.8|11.9 / 17.1|11.4 / 13.8|14.1 / 14.3|
|儲存維護|9.9 / 13.7|13.9 / 20.4|12.4 / 13.3|14 / 13.5|

## 實體螢幕補測

[可篩選原生圖庫](../output/tasks/ui_closeout_1215/desktop.html) · [Windows 縮放紀錄](../output/tasks/ui_closeout_1215/dpi-history.txt) · [逐張像素核對](../output/tasks/ui_closeout_1215/pixels.csv)

| Windows 縮放 | 實際邏輯桌面 | 1024 × 710 | 1280 × 720 | 1366 × 768 | 1440 × 900 | 1920 × 1080 |
|---|---|---:|---:|---:|---:|---:|
| 100% · 96 DPI | 3440 × 1440 | 18 | 18 | 18 | 18 | 18 |
| 125% · 120 DPI | 2752 × 1152 | 18 | 18 | 18 | 18 | 18 |
| 150% · 144 DPI | 2293 × 960 | 18 | 18 | 18 | 18 | 硬體不足 |

使用 Windows 設定變更原生縮放，未使用 Qt 模擬或離屏驗收，完成後恢復 150%。threadF/current、threadG/physical900、screen100/actual 及 screen125/actual 為程序紀錄。current 使用工作區，另外三組讓測試視窗短暫置頂，檢查實體桌面包含整個原生外框，沒有移除標題列。150% 的 1440 × 900 含框為 1440 × 930，可完整放入 960 高桌面。1920 × 1080 在 150% 光內容就需要 2880 × 1620，超出面板 1440 的實體高度。尚需 4K 等足夠高度的實體設備。252 張均核對視窗尺寸與 PNG 像素，肉眼抽查不代表逐字驗收所有控制項。

## 以下是執行緒改造前的基線與調查紀錄

原始圖庫、舊稱「最終」的前輪結果與失敗收據供追溯使用。最新判定以本文上方為準。

## 先看實際操作

在同一工作區打開 [原生畫面圖庫](../output/tasks/ui_closeout_1215/index.html)。每頁均可開啟原圖。截圖是本機忽略檔，單獨傳送 Markdown 不會帶走圖片。首輪開頁與後面個別修正分開留存。個股請以以下複測為準。

| 1024 × 710 操作 | 原生截圖 |
|---|---|
| 台積電報告與本機現況 | [摘要](../output/tasks/ui_closeout_1215/verify/1.5-1024-study.png) · [對照日線](../output/tasks/ui_closeout_1215/verify/1.5-1024-compare.png) |
| 法人、信用、分點與集保 | [調整前](../output/tasks/ui_closeout_1215/pos2/1.5-1024-flows.png) · [調整後](../output/tasks/ui_closeout_1215/verify/1.5-1024-flows.png) · [1366 寬版](../output/tasks/ui_closeout_1215/verify/1.5-1366-flows.png) |

窄窗籌碼內容最小寬由 761 降至 434，視窗中實際配置寬 734。四張卡由一列改為兩列，圖表改上下排列，內容高度由 956 增至 1454。寬版維持左右對照。數據取自 `pos2/geometry.log` 和 `verify/geometry.log`。這裡的寬高都是 Qt 邏輯像素。

## 逐頁核對與效能

沿用 [功能入口矩陣](UI_FEATURE_PARITY_MATRIX.md)、[資料邊界](UI_DATA_INTEGRATION_MATRIX.md)、[舊交接](UI_PRODUCT_REDESIGN_HANDOFF.md) 及 [舊效能定義](UI_PERFORMANCE_BEFORE_AFTER.md)。以下每列列出原生畫面和檢查重點。未新增平行工作區。首屏巡覽並未遍歷全部深層功能。

原生 Windows S34J55x，實測 144 DPI（150%），工作區 2293 × 912，依 GetDpiForWindow、Qt 比率及視窗外框確認。僅有這一個螢幕。1024 × 710、1280 × 720、1366 × 768 各 18 張，用 `physical.py` 在 Windows 顯示視窗並擷取，未注入 QT_SCALE_FACTOR。尺寸見 `physical/1.5-routes.json`。**實測 54 / 270 個頁面尺寸組合**。150% 的 1440 × 900 含框、1920 × 1080 均無法完整放入工作區。100%、125% 各五個尺寸全部待驗。沒有改動系統顯示設定，沒有將單元測試的 offscreen 或早期模擬圖算進來。

效能以同螢幕 1366 × 768、`perf.py` 與六檔隔離資料量測。每程序先暖機一輪，各路由 30 筆，首繪 P95 取排序第 29 筆。最長指同步切換函式與單次事件處理最大值，不是背景資料完成時間。基線為 `ui_fusion_1214/before` 保存的 ui_qt、app_module 加上目前其餘依賴，不是完整歷史 checkout。首繪目標 50 ms，單次上限 32 ms。數值均為 ms。個股屬詳情頁，不混入主路由計時。


| 工作區與截圖 | 檢查重點 | 基線 P95 / 最長 | 最終正向 P95 / 最長 | 細修前反向 P95 / 最長 |
|---|---|---:|---:|---:|
|[今日總覽](../output/tasks/ui_closeout_1215/physical/1.5-1024-overview.png)|大盤、產業和自選異動同屏，按產業開成員清單|7.6 / 9.1|7.9 / 11|7.3 / 12.3|
|[市場分析](../output/tasks/ui_closeout_1215/physical/1.5-1024-market.png)|修復無法啟動的重複函式，缺決策快照時顯示原因|31.2 / 22.9|20 / 15.9|25.5 / 18.9|
|[即時看盤](../output/tasks/ui_closeout_1215/physical/1.5-1024-realtime.png)|窄版操作分列，離線無報價，未驗券商訂閱|22.4 / 16.6|22.6 / 17|21 / 14.5|
|[產業與題材](../output/tasks/ui_closeout_1215/physical/1.5-1024-themes.png)|版本日、覆蓋及成分股分點入口，延後刪除後重選|9.2 / 9.7|13.2 / 18.7|9.2 / 13.5|
|[綜合選股](../output/tasks/ui_closeout_1215/physical/1.5-1024-screener.png)|首頁無保存結果，批次名單及排序同步另驗|17.7 / 14.6|17.4 / 13.6|16.7 / 13|
|[個股查詢](../output/tasks/ui_closeout_1215/physical/1.5-1024-lookup.png)|最近查詢與常用股可回訪，空名單不補值|6.4 / 6.5|4.3 / 5.2|6.8 / 5.2|
|[自選與名單](../output/tasks/ui_closeout_1215/physical/1.5-1024-lists.png)|研究原價缺漏提示，群組往返另驗|11.1 / 10|6.6 / 8.4|10.1 / 10.5|
|[個股研究](../output/tasks/ui_closeout_1215/verify/1.5-1024-study.png)|本機現況與報告分列，四類籌碼獨立標示日期|—|—|—|
|[持倉管理](../output/tasks/ui_closeout_1215/physical/1.5-1024-positions.png)|空帳戶提示、交易與研究入口，反向切換曾超標|12.5 / 11.1|9.2 / 9.1|35.3 / 32.4|
|[模擬帳與配置](../output/tasks/ui_closeout_1215/physical/1.5-1024-paper.png)|清楚標示模擬帳，無保存帳戶時提供核對途徑|25.1 / 16|24.7 / 15.9|27.6 / 19.8|
|[研究紀錄與覆盤](../output/tasks/ui_closeout_1215/physical/1.5-1024-journal.png)|空狀態保留查找與重讀，原件返回另驗|18.1 / 14.6|14.8 / 11.2|18.2 / 16.3|
|[策略庫](../output/tasks/ui_closeout_1215/physical/1.5-1024-strategies.png)|九項欄位缺漏與收合，保留風險說明|24.8 / 21.9|18.7 / 20|17.6 / 14.8|
|[回測分析](../output/tasks/ui_closeout_1215/physical/1.5-1024-backtests.png)|核對策略草稿與區間，未啟動正式計算|24.4 / 24.4|23.3 / 16.9|27.6 / 20.8|
|[績效比較](../output/tasks/ui_closeout_1215/physical/1.5-1024-performance.png)|無結果時提示回測，另測保存版本比較|7.1 / 9.2|6.4 / 6.9|9.3 / 8.2|
|[ML研究](../output/tasks/ui_closeout_1215/physical/1.5-1024-ml.png)|缺名單時顯示前置條件，未重新訓練|14.7 / 10.2|10.8 / 8.8|19.7 / 12.5|
|[資料更新](../output/tasks/ui_closeout_1215/physical/1.5-1024-data.png)|窄窗保留來源、狀態及日誌，未執行正式更新|30.6 / 25.1|23.3 / 16.6|21.3 / 19.5|
|[系統狀態與診斷](../output/tasks/ui_closeout_1215/physical/1.5-1024-operations.png)|來源未讀取與結果分開，保留明細|16 / 16.9|15.1 / 14.5|12.8 / 14.9|
|[儲存維護](../output/tasks/ui_closeout_1215/physical/1.5-1024-storage.png)|顯示容量與略縮路徑，未清理資料|8.8 / 10.5|7 / 10.8|11.9 / 13.2|

[基線](../output/tasks/ui_closeout_1215/before/routes.json) · [最終正向](../output/tasks/ui_closeout_1215/forwardFinal/routes.json) · [早期反向](../output/tasks/ui_closeout_1215/reverse/routes.json) · [最終反向失敗](../output/tasks/ui_closeout_1215/verify/reverseFinal.log)

正向 510 筆都有首繪。市場分析 P95 從 31.2 降至 20.0，題材則從 9.2 增至 13.2。單機樣本未控制外部行情或背景負載。**最終反向未通過**，只寫出 6 個完整計分輪，第 7 輪自選頁發生 0xC0000005。表中早期反向僅作定位參考，不以殘缺樣本算 P95。當時的 QThread 活動數只來自視窗子物件，不能據此斷言所有無 parent 的 TaskWorker 都已退出。

## 本輪修改與資料契約

- Root 修復 `ui_qt/views/decision_desk_view.py` 中斷函式的重複定義。接手後第一次啟動在第 3065 行發生 IndentationError，收據 `first/screen.log`。保留單一定義、還原 12 px 上下邊界，恢復無產業強度資料時的提早返回。
- `ui_qt/views/stock_research_report_view.py` 的籌碼頁誤讀 StockMetricDTO.data_date。法人、信用、集保改用 data_as_of，分點用 data_date，僅對照同資料日的 available_at。顯示秒級時間，完整時間在提示和無障礙名稱。報告收盤與本機現況分開。範例中的即時報價條可與盤後報告日期不同。
- `ui_qt/widgets/stock_research_deep_visuals.py` 依可用寬度重排原圖表和事件，保留控制項。自選提示保留保存日與缺值語意。分點範圍相容讀回與原始警示透過既有測試核驗。
- Terra Invest 修改 `recommendation_view.py` 的研究與匯出列。預覽和批次送出共用取碼，排序後讀取模型代號欄，未選列沿用原推薦前 20 檔。逐日回放規則保留。Terra Lab 修改 `strategy_library_view.py`、`backtest_view.py`，缺件收合與九欄核對、登記版本草稿來源提示。沒有更動策略、交易、推薦計算或儲存格式。
- Root 核對 `portfolio_view.py` 的模擬帳到手動持倉切換。原始反向一次 dispatch 32.38 ms。先以 cProfile 定位可見性觸發的頁首重排，再於既有批次切換期間暫停頁首 layout，finally 還原。10 次 `activate_route` 累積由 213 降到 69 ms。見 `pos/profile.log` 與 `pos2/profile.log`。此數字不代替路由首繪。
- 連動測試涵蓋總覽→題材→個股→分點→原題材、即時組別返回、每日推薦到研究與收藏、自選切組、持倉與研究紀錄、保存原件重開、策略到回測和績效、更新狀態到日誌與儲存參照。詳見 tests/test_ui_qt_journey_{market,invest,lab}.py。這些為隔離功能測試，另見舊驗收 `output/tasks/ui_fusion_1214/themeTrip2/` 和 `sector3/`。
- 資料由 mode=ro 與 query_only 讀取本機資料庫，六檔子集複製至隔離目錄，總覽快照另讀市場資料。個人名單為測試資料，正式帳本未寫入。原頁面行情服務可能連線取得公開或即時行情，未驗證正式訂閱、全市場分點排名、實際交易、新訓練或大規模正式回測。單元測試另用 fixture。不能聲稱所有資料都來自同一歷史截面。


## R4 原生異常複核

1. 原始 `output/tasks/ui_fusion_1214/evidence/scope2/theme.log` 在重讀失敗案例，current thread 0x59a8 經 _start_snapshot_load 到 _ManagedTaskThread.__init__ 的 QThread 建構。rc 3221225477。沒有找到該次可確實配對的原生 dump。
2. Gemini 同順序再現的 `qa_m1_scope2_theme/r4_scope2_theme.log` 在 IndustryRotationChartWidget.showEvent 建立工作執行緒時失敗，另有四條輪動查詢。Windows 事件 2026-12-14 21:06:07 -08:00 和對應 Python PID 460 的本地傾印顯示同一錯誤，執行緒 0x6938 與該 log 一致。用 PE 時戳及函式範圍核對，故障位置在 pyside6.abi3.dll + 0x1ba6c 的 PySide::SignalManager::retrieveMetaObject。另兩個相同位置的傾印也落在此函式。見 `windows-events.json`、`gate/symbols.log`，只取例外與模組資訊。未外傳傾印。
3. Terra Stability 查出可獨立重現的 Qt 生命週期錯誤。清空題材會將成分列延遲銷毀，下次渲染卻再次對舊列呼叫 setEnabled。`study/control.log` 的負對照重現 Internal C++ object already deleted。改由當前 layout 持有和清理，避免舊列別名。新增實際排空 DeferredDelete 後的重選測試。TaskWorker 的原生完成槽加靜態 Slot。Root 修正隱藏輪動圖更新版本卻未先取消舊世代的漏洞，拒收舊結果，查詢期間清空舊圖並呈現重試提示。
4. **尚未證明失效 QWidget 與原始原生例外存在唯一因果鏈**。上述對照重現的是 RuntimeError，非原生存取違規。靜態 Slot 也在建構之後，無法據此證明解決原生初始化失敗。原始六檔精確順序 core 與 check 各三個獨立程序皆通過。若再現，需保留同一 PID／執行緒的原生堆疊與符號、Qt 物件釋放順序，用單一變因的原始碼對照確認觸發條件。禁止只採成功收據。
5. 舊版分點來源缺筆數時顯示未知，保留原始診斷、交易日與分點排除數。由 tests/test_ui_qt_smart_money_flow_view.py、test_ui_qt_smart_money_flow_async.py 核對。原始 `scope1` 的缺欄例外未在同順序測試再現。

6. **阻擋驗收**。最新 verify/reverseFinal.log 在執行緒 0x61a4 出現同一例外碼，從自選非同步回呼 _on_watchlist_async_load_finished → _load_watchlist → _refresh_technical_bookmark_controls → refresh_bookmarks → TaskWorker.__init__ → task_worker.py:201。這條路徑沒有題材快照讀取。沒有對應的新 dump，不能推定原生位址相同。即使題材測試通過，共用建構路徑仍有崩潰風險。

7. [額外追蹤](../output/tasks/ui_closeout_1215/trace/reverseTrace.log) 在同一原生反向流程以 trace.py 包裝建構、觀察 gc.callbacks 和 running_task_workers()。30 輪內沒有記到建構期間重入或 GC。事件處理結束後模擬帳 4 次、持倉 2 次仍有一個受管工作在跑。這個程序有探針改變時序，未重現崩潰，不能排除競態或覆蓋原驗收結果。下一步優先在原生 debugger 捕捉 first-chance access violation，對照 Qt 建構時的 wrapper 與物件銷毀堆疊。勿依據題材單頁成功就關閉問題。

## 測試與覆核順序

任務 [task.json](../output/tasks/ui_closeout_1215/task.json) 保存 52 份程序紀錄，含 7 次失敗。文件 check 及 [health](../output/tasks/ui_closeout_1215/health.json) 通過，僅限文件結構與登記。Feature Map 未自動對應 task_worker.py 和 fusion_lab、journey_lab、recommendation_layout、scope2_stability_regression 四個測試檔，需人工核對共用執行緒影響範圍。修改範圍 git diff --check 通過，未追蹤檔另查。報告相對連結已核對本機存在。

| 本機收據目錄 | 結果與限制 |
|---|---|
| core | scope1、scope2、scope3 各 126 通過。lab 28 通過。stable 自選缺值提示、invest 本機日與台北日不同、market 版面邊界失敗，保留 log。修正提示與版面，日期測試獨立用 Asia/Taipei 核對，未改產品時間契約。 |
| gate | fixed 178 通過。sr 兩項失敗定位 StockMetricDTO 欄位錯用，修後 check/sr 122 通過。 |
| check | regression 30 通過，另有原順序連三輪各 126 通過。physical 的 54 張為本輪主頁巡覽，不涵蓋隨後細修的所有狀態。 |
| study、study2 | 舊元件負對照成立。首版量測腳本漏匯入 Qt，修正後完成。 |
| pos、pos2 | 定位持倉切換成本，pos2/portfolio 130 通過，包括共享工作區與持倉返回。 |
| verify | 編譯本輪 Python，report 138 通過，含新增四卡縮放回歸與三組跨頁測試。更新工作台 118 通過，updateqa 24 通過、4 跳過。mypy 1235 個來源檔無錯誤，未註型函式仍有提示。各組有重疊，不累加為獨立測試總數。 |

本輪程式與測試檔如下，以上為本次接手範圍，未對其他既有變更宣稱所有權。

- [ui_qt/views/decision_desk_view.py](../ui_qt/views/decision_desk_view.py)
- [ui_qt/views/watchlist_view.py](../ui_qt/views/watchlist_view.py)
- [ui_qt/views/stock_research_report_view.py](../ui_qt/views/stock_research_report_view.py)
- [ui_qt/views/strategy_library_view.py](../ui_qt/views/strategy_library_view.py)
- [ui_qt/views/backtest_view.py](../ui_qt/views/backtest_view.py)
- [ui_qt/views/recommendation_view.py](../ui_qt/views/recommendation_view.py)
- [ui_qt/widgets/industry_rotation_chart.py](../ui_qt/widgets/industry_rotation_chart.py)
- [ui_qt/views/industry_theme_map_view.py](../ui_qt/views/industry_theme_map_view.py)
- [ui_qt/workers/task_worker.py](../ui_qt/workers/task_worker.py)
- [tests/test_ui_qt_research_workflow.py](../tests/test_ui_qt_research_workflow.py)
- [tests/test_ui_qt_scope2_stability_regression.py](../tests/test_ui_qt_scope2_stability_regression.py)
- [tests/test_ui_qt_journey_lab.py](../tests/test_ui_qt_journey_lab.py)
- [tests/test_ui_qt_fusion_lab.py](../tests/test_ui_qt_fusion_lab.py)
- [tests/test_ui_qt_recommendation_layout.py](../tests/test_ui_qt_recommendation_layout.py)
- [tests/test_ui_qt_stock_research_report.py](../tests/test_ui_qt_stock_research_report.py)
- [ui_qt/widgets/stock_research_deep_visuals.py](../ui_qt/widgets/stock_research_deep_visuals.py)
- [ui_qt/views/portfolio_view.py](../ui_qt/views/portfolio_view.py)

文件同步涵蓋 docs/README.md、07_guides/APPLICATION_MANUAL.md、資料與市場、推薦與研究、觀察及持倉三份分冊與本報告。未提交的基線本已混有其他工作，任務治理快照在接手後建立，不能藉以證明所有較早檔案逐位元未變。

## 尚待驗收

- R3 尚缺 150% 的 1920 × 1080 共 18 個實體畫面。以足夠高度的螢幕使用 actual_dpi.py 及新輸出目錄，確認 GetDpiForWindow 回報 144 並核對外框和原圖。
- R4 尚缺原生存取違規的完整成因證明，不能給出已完全消除的結論。
- R1、R2 的逐頁巡覽及九條旅程不能推出所有子面板、真實帳戶和歷史組合皆已驗收。特別要查高 DPI 長名稱、缺值、空狀態以外的完整名單及長表，依矩陣逐一核對。既有 JSON 3,000 列異動的 33.2 ms 峰值也未由本次暖切結果代替。
- 回復須以檔案和差異區段為單位，先核對其他人的未提交修改。不要將早期 before 目錄整體寫回工作樹。
