# MainWindow 與 7,000 行以上模組重構計畫

日期 2026-12-28。以本機 dev 合併四目標重構後的 804c385e2 為量測起點。本計畫描述後續工程目標，實際完成度以每次驗收收據為準。

已完成本輪工程行數目標並整合本機 dev；MainWindow 1,480 行，四個大型檔全部低於 7,000 行。詳細分階段及獨立驗收、既有缺口，見 [本輪收據](../06_qa/NEXT_ROUND_REFACTOR_RECEIPT_20261228.md)。

## 目標與執行順序

| 順序 | 檔案 | 現況行數 | 建議責任切片 |
| --- | --- | ---: | --- |
| 1 | ui_qt/main.py | 2,720 | 入口與應用生命週期、首頁與工作區路由、H20 掛載及 host port、即時行情與個股快速切換、查詢路徑與資源讀取 |
| 2 | ui_qt/views/industry_theme_map_view.py | 8,326 | 分類總覽、探索圖表與題材詳情、選取狀態與背景載入 |
| 3 | ui_qt/views/portfolio_view.py | 7,869 | 既有 positions／paper controller 邊界、其餘分頁建構、風險與策略呈現；保留交易與帳本契約 |
| 4 | ui_qt/views/update_view.py | 7,866 | 延續 update 子套件、來源分頁、週報對話框、任務狀態與事件接線 |
| 5 | data_module/formal_daily_input_producer.py | 7,273 | preflight、PIT 封存讀回、候選與收據核驗；逐段以正式契約特徵測試固化 |

MainWindow 建議目標為 1,000–1,500 行。其餘四檔消除 7,000 行以上單檔，依責任切片逐步朝 3,000 行改善。目標值供衡量，不能以合併多個大方法、建立巨大 Mixin 或大量搬移私有屬性作為完成依據。

## 第一階段 MainWindow

1. 建立相同資料與設定下的啟動、首次進頁、切換工作區、返回研究來源、關閉與重開基線。記錄 Qt timer heartbeat 最大間隔、首次可操作時間、worker 上限及結束程序數。
2. 分離應用啟動與視窗生命週期，沿用 launcher 公開入口。保留 splash、錯誤診斷、首次設定與 Qt deferred-delete 行為。
3. 盤點剩餘兩百行建構器和 H20 掛載、realtime／watchlist 同步、chart marker workers 等具體責任。先以明確輸入輸出與 callback port 整理協作者，再逐步減少原模組轉送方法。
4. 既有抽離模組有接收整個 window／main_mod 的狀況，需實際縮小耦合。原公開入口、Qt signal 與資料身分契約應保留。現有 monkeypatch 測試改以穩定注入點驗證相同業務行為，避免新增反向 import。
5. 每一切片獨立 commit，通過同版回歸與效能對照後更新棘輪。禁止降低現有測試斷言。

## 效能驗收先行

- 富邦 SDK 網路握手應保留子程序隔離、逾時、取消和完整退避，網路離線時主 Qt event loop 仍可操作。實際登入、即時行情資料、固定 EXE 與真實盤中負載分別驗收。
- 本輪外部診斷報告顯示歷史封套讀取約 15.8 秒。量測資料量、背景執行時間、cache 命中率、首次與後續刷新、過期回呼及 worker 數，確認瓶頸後才改 IO 與快取。
- 主執行緒禁止新增網路／大型 SQLite、CSV 或封套掃描阻塞；Qt widget 只能在正確執行緒更新。使用 request generation、合作式取消及延後釋放 QThread 保護關閉生命週期。
- 啟動和各頁操作需有真實基線對照。以 200ms 心跳量測，網路逾時期間建議最大 gap 小於 1 秒、無連續凍結，且關閉後無殘留子程序。基線與候選的資料量和設定要相同。

## 金融與資料界線

Portfolio 與 formal_daily_input_producer 涉及 Gate 4、PIT、首撮、雙 lot、帳本及證據契約。先固化相同輸入對應輸出、來源身分、可得日、Decimal／整數精度、錯誤與重跑結果，再以單一責任逐步切片。隔離 Gate 2–7 交付仍另有未合併成果，恢復及驗收需核對與現行 dev 的差異，不能因 UI 重構附帶整批合併。

## 驗收與交付

- 各切片執行 py_compile、目標測試，以及共用 UI 必驗與全套件 mypy。金融核心切片另執行專責契約回歸。使用 run_bounded_qa 並保留原始收據。
- 重跑現有定向基線失敗，區分可重現的既有缺口和新增回歸；Windows Qt teardown 非零退出不可計為完整通過。
- 每輪核對 Git 追蹤 Python 行數、模組依賴、最大方法、全檔總行數與新增模組數。完成後保留清晰 commit 和可回復封存，僅保留 main、dev 日常分支。
