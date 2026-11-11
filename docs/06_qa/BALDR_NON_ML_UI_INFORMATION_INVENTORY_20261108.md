# Baldr 非 ML 資訊呈現清冊（2026-11-08）

> 本文是供 Owner 檢視的唯讀盤點與工作計畫，不是產品接受、資料修復或實機 UI 驗收。現況數字只引用有日期的 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md)；畫面與服務接線則以本次工作樹中的程式及 [FEATURE_DOCUMENT_MAP](../00_core/FEATURE_DOCUMENT_MAP.json) 為證。未能從程式或現況權威核實的資料列狀態均標「未知」。Roadmap、目標架構及歷史 QA 不作為現況證據。

## 範圍與導覽

產品殼層五組導覽為「今日總覽、探索與研究、我的投資、策略實驗室、系統管理」，定義於 [`main_window_coordinator.py`](../../ui_qt/main_window_coordinator.py)。其子路由另含市場分析、產業與題材、綜合選股、個股查詢、自選與名單、持倉管理、模擬帳與配置、研究紀錄與覆盤、策略庫、回測分析、績效比較、資料與更新、系統狀態與診斷、儲存維護。清冊聚焦非 ML 的行情、市場、產業、個股、規則推薦／回測、清單／持倉／Paper、更新與系統狀態；ML 研究、訓練、競技場資料集／標籤與部署均排除。

「已接線」僅表示可由目前程式追到 UI→service/reader→DTO/read model 的呼叫路徑，不表示來源目前可讀、資料完整或已通過真人驗收。「缺件」分為使用者尚未建立／明選的私人資料，以及系統來源缺件、過期或品質降級。私人空清單、空筆記、未選版本與未選帳戶不能當成系統失敗；系統來源 missing、stale、unavailable、degraded、identity mismatch 不能當作私人空白或數值 0。

本盤點未執行正式 SQLite 全量審計，也未操作 Baldr UI。桌面當下沒有可確認為 Baldr 的目標視窗，故所有「實際顯示」描述來自現行 Qt 控件與呈現程式的靜態證據，不宣稱已逐畫面驗證。後續 Smart Money 狀態列改動另有定向 QA，見文末。

## Workbench：跨頁跳轉附屬卡逐控件清冊

Workbench 首頁不是單一 Advice 卡。主要控件在 [`workbench_view.py`](../../ui_qt/views/workbench_view.py)；服務與每日旅程組裝在 [`workbench_source_service.py`](../../app_module/workbench_source_service.py) 及 [`daily_investment_journey.py`](../../app_module/daily_investment_journey.py)；跨頁 callbacks 由 [`main.py`](../../ui_qt/main.py) 接線。

下表是區塊導覽摘要；依使用者確認的「逐控件拆列」，每個有跨工作區跳轉能力的按鈕、連結或列操作另列於後方控件表。摘要卡本身可為純顯示；只有明列的控件會切換工作區或開啟另一頁。

| 區塊／控件 | 顯示內容與動作 | 資料來源／狀態判讀 | 證據 |
|---|---|---|---|
| 今日優先查看 | 市場、持倉健康、選股研究、個股查詢四入口；個股代碼輸入與開啟研究按鈕 | 導覽本身不等同資料已載入；代碼有效性與資料可用性在個股頁核對 | `workbench_view.py:1690-1734`、`main.py:2046-2265` |
| 題材版本摘要卡 | 顯示使用者所選保存版本的摘要與強弱觀察；「繼續查看產業與題材」跳回 Market Explore 既有題材頁 | 未明選保存題材版本是私人選擇尚未建立；不是系統來源故障。跨頁 callback 不攜帶 payload，也不重新載入或清除選取版本 | `workbench_view.py:358-394,1736-1764,2355-2361`；`main.py:2522,3519-3526` |
| 今日行動中心四卡 | 資料狀態→更新、當日市場→市場總覽、Advice 與候選→推薦、持倉覆盤→持倉；各卡有狀態、說明與 CTA | 來源為 dashboard market context、review items、每日 evidence 與 Position Health DTO。None/blocked/missing 顯示待確認，不推論無風險 | `workbench_view.py:3375-3520,3742-3759,4003-4024` |
| 每日決策旅程結論與狀態 | 決策日結論、資料狀態、警告／下一步 | `DailyInvestmentJourney` 組合 `DecisionDeskSnapshot`、scheduled status、outcomes/evidence 與持倉摘要；缺 snapshot 時市場、產業、股票、清單、持倉顯示 missing | `workbench_view.py:2533-2580,2798-3230`；`daily_investment_journey.py:163-327,1335-1446` |
| 每日旅程五張摘要卡 | 市場、產業、候選、持倉、證據成熟度；市場另顯上漲／下跌／平盤與上漲占漲跌股比 | 廣度分母與來源由 DTO 提供；快照的 `portfolio_alerts` 明確不是目前持倉狀態；候選來自保存的 scheduled recommendation snapshot，不是交易指令 | `workbench_view.py:2581-2615,2845-2865`；`daily_investment_journey.py:1384-1446` |
| 來源核對與候選選擇器 | 展開本次推薦來源、母體範圍、排除；明選候選股票 | 來源／母體不同於當頁列數；未選候選是使用者選擇狀態，不代表無候選 | `workbench_view.py:2639-2707` |
| 候選研究與原保存結果 | 開啟候選個股報告；精確讀回原推薦結果（result ID）；查看既有觀察清單、證據成熟度及同源 Advice | 候選導覽按股票、決策日及 source identity；保存結果須 exact result ID；同源 Advice 必須 result／股票／決策日／資料日相符 | `workbench_view.py:2707-2759,2798-3230`；`workbench_source_service.py:332-414` |
| 今日策略建議資料列與 Advice 表 | Advice／未升格 Advice／配置研究來源列數、摘要／警告、Advice table 與候選卡；展開理由、限制、原始 reason、source lineage | dashboard 由 read model 組成；UI 不自行重評分。0 列不代表 0% 或策略無效 | `workbench_view.py:616-805,4589-4790,5675-5925`；`workbench_source_service.py:235-327` |
| Advice 導覽與跨頁上下文 | 每日來源與排除→Workbench 首頁同筆來源細節；保存推薦→Recommendation；建立策略版本→Backtest；研究紀錄→Research Timeline／`journal`；空狀態可導 Update／Recommendation | 每日來源連結為 Workbench 內部導覽，不跳 Market Explore／Decision Desk；Recommendation 只開啟精確 `result_id`；Timeline 以精確 `result_id` 搜尋並聚焦；Backtest 帶 `AdviceContractBacktestNavigation` 供核對，不載入設定、不執行、不升版；技術診斷鈕只切換本頁原始診斷文字 | `workbench_view.py:858-948,961-1031,1088-1128,5675-5751,5812-5830,5868-5925`；`main.py:2046-2153` |
| 引導優先列與通用 detail／row 下鑽 | Priority row 可開市場、持倉、候選、資料警示或既有工作區；review/action row 依 `drilldown_target` 跳 Market Explore、Update、Recommendation、個股研究、Evidence Review、Portfolio、Watchlist | 點優先列會展開對應 panel／選取匹配 row；detail/row 依 DTO target，不代表刷新來源；`advanced`／`warnings` 只展開 Workbench 內部面板 | `workbench_view.py:1917-1971,2294-2355,3763-3815,4003-4040`；`app_module/workbench_dtos.py:18-52`；`main.py:2046-2108` |
| 人工研究決定與下次檢視 | 納入研究、略過、研究註記、重新讀回同筆決定、設定下次檢視 | 寫入私人研究 Journal，不是交易、正式持倉或 Advice 重算 | `workbench_view.py:950-1031` |
| Paper Position Health | Paper Health 摘要與表格；明選列後顯示 why／why-not、來源追溯；精確符合 identity、日期、hash 後可跳到持倉頁對應部位 | 無 receipt/read model 時明示未知並隱藏表格；不可按股票代碼推測 identity，也不可把無列當 0 風險 | `workbench_view.py:1169-1203,4228-4332`；`main.py:2247-2265` |
| 詳情檢視器／證據下鑽 | row 狀態、summary、source、diagnostics、DTO 技術欄與開啟下鑽 | 空面板、無列、來源失敗需分開；路由依 DTO drilldown target | `workbench_view.py:1310-1368,4003-4024` |
| Research Workflow 與首頁導覽 | 市場總覽、產業探索、觀察清單、持倉覆盤；返回今日總覽；唯讀刷新 | 題材專用入口與一般產業探索入口不是同一條 callback；刷新不等於更新資料 | `workbench_view.py:435-439,521-572,3375-3440`；`main.py:2513-2538` |

### Workbench 跨工作區跳轉控件（逐控件）

「跨工作區」指離開目前 Workbench 頁／子頁到另一個產品工作區；跳至 Workbench 自己的子頁或展開區明列為內部操作。資料列下鑽依當筆 DTO 的 `drilldown_target` 動態決定目的頁，沒有 target 時不跳轉。

| 區塊 | 單一控件／操作 | 目的與動作 | 身份／空值界線 | 證據 |
|---|---|---|---|---|
| 今日優先查看 | `看盤勢` | 跨工作區至 Market Explore | 只導覽；來源品質在目的頁讀取 | `workbench_view.py:1697-1712`；target `market_explore` |
| 今日優先查看 | `持倉健康` | 跨工作區至 Portfolio | 不代表已有持倉或健康資料 | 同上；target `portfolio` |
| 今日優先查看 | `選股研究` | 跨工作區至 Recommendation | 不觸發推薦運算 | 同上；target `recommendation` |
| 今日優先查看 | `個股研究` | 聚焦個股代碼輸入欄；已有輸入時開啟個股研究 | 空欄只聚焦；股號格式檢查後才開啟 | `workbench_view.py:1700-1726,2326-2341` |
| 今日優先查看 | `home_stock_input` 按 Enter | 跨工作區至個股研究，使用輸入代碼與當下來源 | 明確搜尋，不繼承候選或保存結果身份 | `workbench_view.py:1718-1724,2363-2385` |
| 今日優先查看 | `開啟當下研究` | 跨工作區至個股研究，使用輸入代碼與當下來源 | 同上；無效代碼留在本頁提示 | 同上 |
| 題材摘要卡 | `繼續查看產業與題材` | 跨工作區返回目前題材研究頁 | 沿用目前明選保存版本，不重新載入或清除版本 | `workbench_view.py:1736-1764,2355-2361`；`main.py:2522,3519-3526` |
| 首頁研究入口 | `開啟研究證據` | 切至 Workbench「研究證據」子頁 | Workbench 內部導覽，不是外部工作區 | `workbench_view.py:481-490` |
| 首頁研究入口 | `展開完整工作台` | 展開 Workbench 進階面板 | 只展開現有資料與診斷 | `workbench_view.py:491-510` |
| Research Workflow | `1 市場總覽` | 跨工作區至 Decision Desk | 只導覽，不刷新來源 | `workbench_view.py:533-548`；`main.py:2520,2521` |
| Research Workflow | `2 產業探索` | 跨工作區至 Market Explore | 與題材研究專用入口不同；不自動載入題材版本 | `workbench_view.py:533-548`；`main.py:2521` |
| Research Workflow | `4 觀察清單` | 跨工作區至 Watchlist | 不新增或修改清單 | `workbench_view.py:533-568`；`main.py:2526` |
| Research Workflow | `5 持倉覆盤` | 跨工作區至 Portfolio | 導覽不代表交易紀錄完整 | `workbench_view.py:533-568`；`main.py:2524` |
| Workbench 決策來源子頁 | `市場來源導覽`（先切至決策來源子頁） | Workbench 內部切頁；子頁的鏡像按鈕再觸發既有 `daily_decision_button`，跨工作區至 Decision Desk | 不嵌入第二份 Decision Desk | `workbench_view.py:1509-1546,1548-1585` |
| Workbench 決策來源子頁 | 鏡像 `daily_decision_button` | 跨工作區至 Decision Desk | 觸發主視窗既有按鈕 callback | `workbench_view.py:1548-1585`；`main.py:2520-2521` |
| Workbench 持倉追蹤子頁 | `持倉追蹤導覽`（先切至持倉追蹤子頁） | Workbench 內部切頁；子頁鏡像按鈕再跨工作區至 Portfolio | 持倉／觀察清單摘要仍留在 Workbench | `workbench_view.py:1537-1546,1548-1585` |
| Workbench 持倉追蹤子頁 | 鏡像 `portfolio_button` | 跨工作區至 Portfolio | 觸發主視窗既有按鈕 callback | `workbench_view.py:1548-1585`；`main.py:2524` |
| Workbench 進階目的地列 | `市場來源導覽` | 切至 Workbench「決策來源」子頁 | 內部切頁 | `workbench_view.py:1603-1617` |
| Workbench 進階目的地列 | `研究證據詳情` | 切至 Workbench「研究證據」子頁 | 載入沿用 Research Console；不離開 Workbench | `workbench_view.py:1603-1617` |
| Workbench 進階目的地列 | `持倉追蹤導覽` | 切至 Workbench「持倉追蹤」子頁 | 內部切頁；另有子頁 mirror button 導至 Portfolio | `workbench_view.py:1603-1617` |
| Workbench 進階目的地列 | `操作節奏詳情` | 切至 Workbench「操作節奏」子頁 | 內部切頁；子頁呈現 DTO 狀態 | `workbench_view.py:1603-1617` |
| 輔助頁標頭 | `返回今日總覽` | 回到 Workbench 首頁 | Workbench 內部頁面導覽 | `workbench_view.py:435-439` |
| 每日旅程 | `展開來源／範圍／排除` | 展開同一筆 Daily Journey 的來源細節 | Workbench 內部展開；不重跑推薦 | `workbench_view.py:2662-2680,3214-3230` |
| 每日旅程 | `研究股票` 候選選擇器 | 明選每日候選以供後續操作 | 選取本身不跳頁；不選候選不推論無候選 | `workbench_view.py:2682-2711` |
| 每日旅程 | `開啟候選研究報告` | 跨工作區至個股研究 | 傳遞候選股票、決策日及來源 identity；需明選且精確身份可開啟 | `workbench_view.py:2714-2718,3242-3274` |
| 每日旅程 | `讀回這筆保存的推薦結果` | 跨工作區至 Recommendation 的精確保存結果 | 只以原 `result_id` 讀回，不重跑分析 | `workbench_view.py:2723-2732,3218-3241`；`main.py:2537` |
| 每日旅程 | `查看既有觀察清單` | 跨工作區至 Watchlist | 僅檢視既有清單，不由候選自動新增 | `workbench_view.py:2740-2751`；`main.py:2526` |
| 每日旅程 | `查看證據成熟度` | 切至 Workbench「Evidence」子頁 | Workbench 內部導覽；不重算成熟度 | `workbench_view.py:2752-2759` |
| 每日旅程 | `查看這檔策略判讀` | 在 Workbench 選取同源 Advice 列並展開判讀 | Workbench 內部選取；result、股票、決策日與資料日須完全一致 | `workbench_view.py:2760-2768,3340-3359` |
| 今日行動中心 | `資料狀態` 卡的 `查看數據更新` | 跨工作區至 Update | 狀態可用性只作提示；目的頁檢查來源與資料日 | `workbench_view.py:3470-3495,4003-4011`；`main.py:2530` |
| 今日行動中心 | `當日市場` 卡的 `開啟市場總覽` | 跨工作區至 Decision Desk | 待判讀數是已保存狀態，不保證來源完整 | `workbench_view.py:3470-3495,4003-4024`；`main.py:2520` |
| 今日行動中心 | `Advice 與候選` 卡的 `前往推薦分析` | 跨工作區至 Recommendation | 只導覽，不自動執行推薦 | 同上；`main.py:2533` |
| 今日行動中心 | `持倉覆盤` 卡的 `開啟持倉管理` | 跨工作區至 Portfolio | 缺持倉 read model 不代表零風險 | 同上；`main.py:2524` |
| 今日行動中心 | `開始今天的檢查`（動態主要 CTA） | 依 dashboard 狀態導至 Update、Portfolio、個股研究、Watchlist、Recommendation、Decision Desk，或刷新本頁 | 目的由當前存在的待辦／來源狀態決定；不執行策略或交易 | `workbench_view.py:3412-3423,3553-3558,3708-3740`；`main.py:2520-2538` |
| 今日行動中心 | `重新整理狀態` | 在 Workbench 內重新唯讀載入 dashboard | 不更新正式資料、不執行 writer | `workbench_view.py:3422-3430` |
| 今日優先列 | `持倉風險與待辦` 的 `查看` | 有可用 target 時跨工作區至 Portfolio；同時在本頁定位持倉證據 | target 由 DTO 提供；缺 target 則只展開／定位本頁內容 | `workbench_view.py:1793-1862,1974-1981,2294-2325` |
| 今日優先列 | `大盤與市場` 的 `查看` | 跨工作區至 Market Explore；並定位本頁市場列 | 只導覽和選取既有列 | 同上 |
| 今日優先列 | `選股研究線索` 的 `查看` | 若 DTO target 可路由，跨工作區至對應頁；否則定位本頁候選列 | 不以沒有候選證據推論零候選 | 同上 |
| 今日優先列 | `資料影響` 的 `查看` | 展開 Workbench advanced／warnings 區 | 內部展開，不自動轉至 Update | 同上 |
| 今日優先列 | `其他待處理` 的 `查看` | 只有 DTO target 非 `advanced`／`warnings` 才按 target 導頁，否則留在 Workbench | 該列預設隱藏；target 缺失不跳轉 | 同上 |
| Advice 來源診斷 | `advice_source_unavailable_label` 內的連結 | 跳至 Workbench 首頁來源細節區 | 只在特定來源動作不可用時顯示；不宣稱同一列身份 | `workbench_view.py:864-880,5812-5830` |
| Advice 來源診斷 | `今日總覽｜每日來源與排除` | 跳至 Workbench 首頁同一筆來源細節 | 僅在每日 result identity 精確吻合時出現；是 Workbench 內部導覽 | `workbench_view.py:890-900,5895-5910` |
| Advice 來源診斷 | `綜合選股｜保存推薦結果` | 跨工作區至 Recommendation 的保存結果 | 僅 exact `result_id`、股票及當日 read model 相符才開啟 | `workbench_view.py:902-912,5913-5930`；`main.py:2537` |
| Advice 策略版本 | `前往策略回測建立新版本` | 跨工作區至 Backtest 核對契約與待填欄位 | 帶 Advice contract context；不代填、不執行、不升版 | `workbench_view.py:933-945,5729-5740`；`main.py:2536` |
| Advice 研究紀錄 | `前往研究紀錄與覆盤查找目前 Advice 結果` | 跨工作區至 Research Timeline／Journal | 以精確 `result_id` 查找並聚焦 | `workbench_view.py:961-977,5882-5893`；`main.py:2538` |
| Advice 空狀態 | `前往數據更新工作台` | 跨工作區至 Update | 只導覽 | `workbench_view.py:1124-1128`；`main.py:2530` |
| Advice 空狀態 | `前往推薦分析工作區` | 跨工作區至 Recommendation | 只導覽 | `workbench_view.py:1124-1128`；`main.py:2533` |
| Review table | 單擊列 | 在 Workbench 詳情檢視器顯示該列 | 不跳頁 | `workbench_view.py:1269-1276` |
| Review table | 雙擊列 | 跨工作區至該 Review DTO 的 `drilldown_target` | 無 target 不跳轉；連續性覆盤列走精確 result identity | `workbench_view.py:1270-1276,4031-4050` |
| Evidence feed table | 單擊列 | 在 Workbench 詳情檢視器顯示證據診斷 | 不跳頁 | `workbench_view.py:1283-1288` |
| Evidence feed table | 雙擊列 | 跨工作區至該 Evidence DTO 的 `drilldown_target` | 目的頁由該列 DTO 指定 | `workbench_view.py:1287-1291,4031-4050` |
| Action item table | 單擊列 | 在 Workbench 詳情檢視器顯示 action item | 不跳頁 | `workbench_view.py:1299-1304` |
| Action item table | 雙擊列 | 跨工作區至該 Action DTO 的 `drilldown_target` | 目的頁由該列 DTO 指定 | `workbench_view.py:1303-1307,4031-4050` |
| 詳情檢視器 | `開啟下鑽` | 跨工作區至所選 DTO 的 `drilldown_target` | 只用當前所選項目 target；空 target 停留本頁 | `workbench_view.py:1335-1337,4003-4030`；`main.py:2046-2108` |
| Paper Position Health | `開啟對應持倉` | 跨工作區至 Portfolio 中精確匹配部位 | 需 position identity、日期與 hash 精確相符；不以股票代碼猜配 | `workbench_view.py:1179-1184,4280-4332`；`main.py:2247-2265` |
| Operating Loop timeline | 單擊卡片 | 在 Workbench 顯示該步驟詳情 | 不跳頁 | `workbench_view.py:6834` |
| Operating Loop timeline | 雙擊卡片 | 跨工作區至步驟 DTO 的 `drilldown_target` | 無 target 不跳轉 | `workbench_view.py:6834,4031-4050` |
| Checklist status | 單擊卡片 | 在 Workbench 顯示 checklist 項目詳情 | 僅詳情選取，不觸發跨頁 | `workbench_view.py:6856` |
| 操作下鑽面板 | `開啟市場總覽` | 跨工作區至 Market Explore 的唯一 Decision Desk | 不攜帶資料列身份；只切工作區與目標分頁 | `workbench_view.py:1206-1215`；`main.py:2046-2067,2520` |
| 操作下鑽面板 | `開啟市場探索` | 跨工作區至 Market Explore | 不自動載入或選取特定題材 | `workbench_view.py:1216-1220`；`main.py:2062-2067,2521` |
| 操作下鑽面板 | `開啟證據覆盤` | 跨工作區至 Backtest 的「證據覆盤」分頁 | 導覽不啟用排程器或執行回測 | `workbench_view.py:1221-1225`；`main.py:2069-2078,2523` |
| 操作下鑽面板 | `開啟持倉管理` | 跨工作區至 Portfolio 的「配置研究封存」分頁 | 導覽不代表持倉或交易資料完整 | `workbench_view.py:1226-1229`；`main.py:2080-2089,2524` |
| 最近研究卡 | `開啟研究紀錄與覆盤` | 跨工作區至 Research Timeline／Journal，選取同一個時間軸 entry | 必須仍可在目前時間軸讀回精確 `ResearchTimelineEntry`；否則留在原頁並提示重新明選 | `recent_research_widget.py:26-30,54-79,107-111`；`main.py:2877-2883,3206-3212` |
| 最近研究卡 | `回訪原報告` | 跨工作區至 Research Timeline／Journal 的保存報告原版本 | 僅 `report` kind 且具有原 `data_date` 與 `source_identity` 才顯示；重新核對 entry 後才開啟，返回路由為 overview | `recent_research_widget.py:112-120`；`main.py:3214-3226` |

**純顯示與不跳轉控件**：每日旅程的市場、產業、候選、持倉、證據成熟度五張 `MetricCard` 沒有 click／double-click 路由；Advice recommendation／candidate／portfolio 表格單擊只更新本頁判讀；Checklists 單擊只開本頁詳情；刷新只重讀 Workbench。上述不列作跨工作區跳轉入口。

### Workbench 已知資料缺件

截至 2026-11-09，正式 Paper DB 仍停於 2026-09-07、ledger 停於 2026-09-08；Health read model 尚未成為正式 baseline。隔離 candidate 已更新至決策日 2026-11-09、6 positions，逐持倉 T-1 行情日均為 2026-11-06；仍 `candidate_only=true`、`formal_credit=false`，不能解除正式 freshness blocker。正式 scheduler 仍缺同一 instance 的自然執行收據。Workbench 卡本身已將無 read model 呈現為未知；完整資料缺口見 [Snapshot](../00_core/PROJECT_SNAPSHOT.md) 及 [Paper／持倉 coverage 盤點](BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-paper與持倉健康coverage)。

盤點時的程式差異：`PaperPortfolioReadinessService` 檢查 status／snapshot identity、缺件、格式與未來日期，但 `_overall_status()` 不比較最新 Paper snapshot 與預期最新交易日；當時 UI 引導使用者自行看日期。P1-A 現已在服務另加 snapshot decision-date freshness，依 Taipei 08:30 cutoff 與離線官方交易日曆判斷；不改結構 readiness。另一個 `PaperDecisionDeskEvidenceSource` 的 `max_health_age_days=31` 是 Position Health baseline 警告門檻，不套用到 Paper Portfolio snapshot freshness。

### 2026-11-10 Workbench 跨頁控件靜態完整性複核

依使用者要求，將逐控件表第 36–105 行與現行 `workbench_view.py` callback 注入／事件接線、`main.py` callback 實作及 `recent_research_widget.py` 按鈕逐項對照。覆蓋控制群包含首頁與題材卡、Advice、Priority／drilldown row、Review／Evidence／Action table 單雙擊、Paper Position Health 精確部位跳轉、Operating Loop 雙擊、操作下鑽面板、每日旅程、今日行動中心及最近研究卡兩個按鈕。`main.py:2520–2538` 接線 Workbench 跨工作區 callbacks；最近研究卡在 `2877–2883` 掛載，導航實作位於 `3206–3226`；卡片控件定義在 `recent_research_widget.py:26,54–120`。本次靜態比對未發現明確漏列的跨頁控件。此結論只限目前程式碼可見的按鈕／signal/callback，不涵蓋執行時條件、無障礙／鍵盤替代路徑或 Owner UAT。

可重現搜尋：`rg -n "clicked\\.connect|doubleClicked\\.connect|linkActivated\\.connect|navigate_to_.*callback" ui_qt/views/workbench_view.py`，以及 `rg -n "recent_research|_open_recent_research|_open_recent_report_original" ui_qt/main.py ui_qt/widgets/recent_research_widget.py`；逐項對照本文件第 36–105 行。這是文件／程式靜態盤點，沒有操作原生 UI 或執行 UAT。

排程核驗補充（2026-11-09）：唯讀 Task Scheduler readback 確認本機 `baldr-paper-portfolio-daily` 在 `\` 已註冊且 enabled，台北每日 08:25 啟動；最近自然執行為台北 2026-11-09 08:25，`LastTaskResult=2`。launch receipt `output/scheduled_launches/baldr-paper-portfolio-daily/20261109T002501630688Z-066bea62/terminal.json` 與 `stdout.bin` 記錄 `state_head_target_path_mismatch`，所以此自然執行未成功。後來隔離狀態檔出現 11/09 `passed` candidate snapshot，但沒有新的自然 Task Scheduler 成功收據綁定該狀態；本輪唯讀 relocation verifier 現已通過，proof SHA-256 `sha256:98ecd06748f165dd587d783b0193593f08f562097d33040e29886fad2881429b`，受控 receipt `.codex_task/tasks/nonml/root/single_owned_qa_999a54921a62436cb74e2f04cd64d93e/receipt.json` SHA-256 `17653d245f5e142fe6f1e09122559f3fd90531a00328347eb2df0e617dd1ddca`，`activation_written=false`、`formal_credit=false`、`scheduler_write_authorized=false`。故排程定義、enabled 狀態、該次自然執行結果與後續 candidate 狀態分開記錄，不能把較新的 isolated `passed` 倒推成 scheduler 成功或正式 freshness。
排程現況與 Paper freshness 報告已同步上述 readback；Snapshot、P1 inventory、Paper freshness report 與月營收／季報報告的 `document_control check` **passed**，受控 receipt `.codex_task/tasks/nonml/root/single_owned_qa_bd23bb01f4cc41348ebaa4094192b7f9/receipt.json`，SHA-256 `9deac9405e774519544568807a1c9ef5715375871919358c50c0cb31fa00430f`。

目前尚無可直接落地的完整 freshness contract：Readiness DTO 的 `generated_at` 是本次檢查時間，不是 Paper runner 執行時間。runner status 普遍沒有可用的執行／完成時間；只有 `skipped_future_decision` 留有 `checked_at`，但那是執行前檢查時間，不能證明 runner 已完成或排程曾自然執行。status 以逐代碼診斷記錄 T-1 可見價格日期，但沒有獨立的頂層行情日與來源版本。故應維持獨立 `freshness_status`，不要改寫既有結構性 `ready/partial` 語意。完整案例應包含：交易日當日有效 status 與對應 snapshot；08:30 前等待狀態；交易日超過 Owner 核准的完成寬限但仍是前一操作日資料；經核實休市且 status 為當日 skip；日曆缺件／過期時 unverified；status 與 exact snapshot identity/date 不符；Paper snapshot 新鮮但 benchmark／成本帳落後。完成寬限、排程未獲准時如何表示與 mark-data session 的正式權威來源，屬 Owner／產品契約決策。

## 其他頁面清冊

| 導覽／頁面 | 卡片、表格與圖表內容 | 資料來源及日期／品質 | 缺件與接線狀態 |
|---|---|---|---|
| 市場總覽（Decision Desk） | 整體狀態、決策日期／產生時間、結論、產業與股票焦點、廣度分區圖與 legend、產業超額績效圖卡、月營收／法人可見性、模組狀態與警告 | `DecisionDeskBuilderFactory`、SQLite daily-price breadth、sector rotation 與各 read model snapshot；`DecisionDeskSnapshot` DTO | 已接線。缺資料和品質保持 unknown；月營收／法人可見性卡是 coverage observation，不是評分輸入。市場樣本和正式全表涵蓋不可混稱。[`decision_desk_view.py:220-620`](../../ui_qt/views/decision_desk_view.py)；[`decision_desk_builder_factory.py`](../../app_module/decision_desk_builder_factory.py) |
| 大盤指數／Market Regime | 市場狀態、規則符合度／描述、條件與理由、風險／下一步；可展開價格均線、趨勢、評分貢獻、其他指標、判斷條件與原始資料 | 注入 `RegimeService`／DTO | 已接線；規則符合度不是未來機率。當前實際資料日與 quality 未從 DB 讀取。[`market_regime_view.py:156-445,1039-1160`](../../ui_qt/views/market_regime_view.py) |
| 加權指數歷史走勢 | 最近 20／60／120 資料日、選日、收盤線或 OHLC 蠟燭、成交量、游標 OHLCV、來源／可得時間／PIT／成交量單位與 warnings | `TaiexHistoryReader` 唯讀讀 `market_indices`，最多 120 日，輸出 `TaiexHistoryDTO` | 已接線。無表／schema／讀取錯誤→unavailable；無有效 bar→missing；不完整欄位→partial。實際本機資料品質未知。[`taiex_history_view.py:86-154,218-235,327-493`](../../ui_qt/views/taiex_history_view.py)；[`taiex_history_presentation.py:67-200`](../../app_module/taiex_history_presentation.py) |
| 強勢／弱勢個股 | 本日／本週、Top N、載入刷新、搜尋（強勢）、代碼／名稱／行情日／收盤／漲跌幅／成交量變化／評分／理由；雙擊研究、可加觀察清單 | 注入 `ScreeningService`，使用 strong/weak stock DTO 或 legacy fallback | 已接線；兩頁均展示 DTO 資料日；弱勢排名列也輸出實際行情日。legacy 無日期時保留「資料日未提供／未提供」，不以刷新時間或篩選整體日期代填逐列行情日。市場母體與逐列 quality 仍未知。[`strong_stocks_view.py`](../../ui_qt/views/strong_stocks_view.py)；[`weak_stocks_view.py`](../../ui_qt/views/weak_stocks_view.py)；[`stock_screener.py`](../../decision_module/stock_screener.py)；主視窗注入見 [`main.py:2356-2374`](../../ui_qt/main.py) |
| 強勢／弱勢產業 | 期間、leaf／aggregate／all 層級、排名表：產業、層級、5／20日漲幅、超額、覆蓋率、代表股與資料品質；可下鑽代表股研究 | `ScreeningService` industry strength DTO；可選 comparable service | 已接線。頁面註明來源不是具名股票 cohort；成分 identity 缺失時比較性未知。空表初始是尚未載入。[`strong_industries_view.py`](../../ui_qt/views/strong_industries_view.py)；[`weak_industries_view.py`](../../ui_qt/views/weak_industries_view.py) |
| 產業與題材 | 保存版本選擇、雙版本原值／coverage 比較、領先卡、題材漲跌格、成交金額面積圖、完整覆蓋排行、共用成員鄰域、分類與成員探索、九項指標、題材成員表及研究註記 | `ThemeSnapshotCatalog`、selected snapshot reader、theme presentation／classification／overlap | 已接線但屬使用者選擇的保存研究快照，不是全市場即時資料。未選版本是私人選擇；值不完整顯資料不足，不推作 0；排除面積圖列須保留原因。實際快照日期／覆蓋未知。[`industry_theme_map_view.py:242-373,387-675,677-810,972-1095`](../../ui_qt/views/industry_theme_map_view.py) |
| 主力流向 | 日／週／月、Top／Bottom／全部、搜尋、排序表、直方／線／面積圖、品質摘要；個股摘要與分點明細、券商分點追蹤表 | `BrokerFlowService`、`SmartMoneySemanticService`、`BrokerFlowDashboardQuery` | 狀態列顯示來源資料日、品質、1／5／20 交易日目標的實際日期覆蓋、查詢來源列數、證券／分點數；無來源列時資料日明示無可用資料日。這些列計數不提供完整市場證券／分點分母；來源讀取失敗、未載入與零結果仍分流。[`smart_money_flow_view.py`](../../ui_qt/views/smart_money/smart_money_flow_view.py)；[`broker_flow_dashboard_query_service.py`](../../app_module/broker_flow_dashboard_query_service.py)；[`broker_flow_dashboard_dtos.py`](../../app_module/broker_flow_dashboard_dtos.py) |
| 個股查詢／研究報告 | 價格歷史與均線圖、技術欄位卡、上市／交易狀態、官方注意公告、摘要與限制、來源表、基本面／事件／持股級距圖表、持倉與風險速覽、規則證據與歷史決策→結果 | `StockResearchReportReadService` 與 SQLite read sessions、daily snapshot、官方注意／月營收／持倉投影等 | 已接線。每區有自身來源日期／品質／限制；ML 研究區排除。2026-11-09 唯讀正式 DB 為 `degraded` 719 列（686 缺 F22 事件、31 舊 snapshot 列仍 degraded、2 筆 `3712` selector 邊界）；`observed` 251,232 列（包含 `3712/2026-01..02` 新來源版本）。`2330/2026-Q2` 正式季報列仍為 0。[`stock_research_report_view.py:1588-1845,4374-5190,5394-5490,6114-6125`](../../ui_qt/views/stock_research_report_view.py)；[Snapshot](../00_core/PROJECT_SNAPSHOT.md) |
| 推薦分析（規則） | 市場狀態、策略建議、Profile、技術／圖形條件、漲幅量比 YoY PE 產業條件、fixed／quantile 排名門檻；結果表、所選股票判讀、結果來源與 lineage | `RecommendationService`、`RegimeService`、`RecommendationProfileService`、Universe／Watchlist service、execution DTO／canonical saved result reader | 已接線。缺值／degraded 不等一般排除；結果保存／讀回不代表策略有效。模型評估、個人模型卡排除。[`recommendation_view.py:3316-3817,3922-4159,4736-4790`](../../ui_qt/views/recommendation_view.py) |
| 推薦結果成熟度／outcome | 由個股決策旅程或保存事件身份連結後續結果；不是推薦結果表自動補成報酬 | outcome read model、事件／價格／日曆證據 | 2026-11-09 唯讀讀回：286 個 `recommendation_included` 事件中 215 無 outcome row；這 215 筆在 `daily_prices` 均已有至少 37 個後續交易日，43 筆有至少 60 日。原缺件的 215 個事件已於 2026-11-09 append-only 追加 H5/H10/H20 共 645 列至正式 Evidence DB；全部仍為 `ready`／`degraded`，公司行動與交易限制來源警告保留，18 列另缺產業基準。資料仍不可視為未調整績效或正式 ML 標籤。[`decision_outcome_journey.py`](../../app_module/decision_outcome_journey.py)；[Snapshot](../00_core/PROJECT_SNAPSHOT.md)；[outcome 只讀稽核補記](#2026-11-09-recommendation-outcome-candidate-review) |
| 策略庫／回測設定 | 模式、策略來源／版本、資料來源、資金與成本、執行、倉位、限制、優化、Walk-forward、推薦回放與批次選股清單 | `BacktestService`、`BatchBacktestService`、Preset／Universe service、run repositories、Optimizer／WalkForward | 已接線；設定完整不代表結果具有策略接受資格。當前狀態應以每個 run DTO 的母體、期間、成本和來源判讀。[`config_panel.py:86`](../../ui_qt/views/backtest/config_panel.py)；[`backtest_view.py:2493`](../../ui_qt/views/backtest_view.py) |
| 回測結果／績效比較 | 實驗摘要、交易明細、權益／回撤／交易報酬／持有天數圖、最佳化 Top-N、歷史結果比較、批次排名與組合貢獻 | `ChartDataService`、BacktestRunRepository、ResearchRunService、performance read services | 已接線。Snapshot 指 baseline FAIL，Walk-forward、成本／來源權威、PIT、完整雙策略績效尚未開；示範或保存比較不等於策略有效。[`result_panel.py:727-1264`](../../ui_qt/views/backtest/result_panel.py)；[Snapshot](../00_core/PROJECT_SNAPSHOT.md) |
| 觀察清單／收藏 | 私人候選池、狀態分布、個股摘要、下一步、技術／價格／個人 H20 收藏、收藏理由、保存選股清單與成員預覽 | `WatchlistService`、`WatchlistAnalysisService`、`DecisionPresentationService`、bookmark controls、`UniverseService` | 已接線。空候選池／無保存清單可只是尚未建立私人資料；service unavailable 才是系統問題。個人 H20 收藏是明確私人研究來源，不和正式市場涵蓋混淆。[`watchlist_view.py:311-835`](../../ui_qt/views/watchlist_view.py) |
| 持倉管理／Paper | 持倉摘要與損益家數分布、Position Health summary／distribution／table、明選持倉證據詳情、交易歷史、覆盤日誌、聲明持倉、Paper snapshot／週報、配置研究封存、壓力情境與歷史、策略價格監控、生命週期、籌碼風險／近5日分點明細 | `PortfolioService`、Journal、PositionHealth、UserDeclaredHolding、PaperReadiness／WeeklyEvidence、Scenario repositories、stress/chip services | 已接線但資料域要分開判斷。正式 Paper DB／ledger／Health freshness 有上述缺口；使用者未建立的手動帳／聲明持倉／情境則不是系統缺件。Stress 的私人手動 Portfolio 來源不讀 Paper ledger/Health。[`portfolio_view.py:1430-2718`](../../ui_qt/views/portfolio_view.py)；[Snapshot](../00_core/PROJECT_SNAPSHOT.md) |
| 數據更新 | 每日行情、指數、產業指數、分點、技術、月營收狀態卡；更新時間軸 current/history、即時操作、日誌 | `UpdateService.check_data_status`、update runner 與 timeline/status projection | 已接線。可呈現最新日期／筆數／狀態，但不是每筆品質或來源資格皆已被完整歸納；正式 writer／排程未獲准不等於工程 capture 已啟用正式更新。[`update_view.py:1180-1300,1825-2377`](../../ui_qt/views/update_view.py)；[`update_service.py:3736-3988,4352-4374`](../../app_module/update_service.py) |
| 系統狀態／診斷 | 資料與保存位置、已保存排程結果、任務狀態機、Runtime Context、治理 Runtime、事件流 | runtime DTO／health/readiness projection 與 runtime context service | 接線可見；未實機讀目前診斷列。狀態應保留 unavailable／unknown，不能由任務設定存在推定成功執行。[`runtime_view.py:181-410`](../../ui_qt/views/runtime_view.py)；[現行架構](../01_architecture/current/data_storage_runtime.md) |

### 2026-11-09 弱勢個股資料日呈現補齊

靜態檢查發現，弱勢個股服務 DTO 有 `effective_date`，但 UI 只取 `to_legacy()` 丟棄日期；篩選器也只在強勢列輸出逐列 `行情日`。因此弱勢頁的同一項來源日期資訊比強勢頁少。

- `StockScreener` 現在對強／弱排名列都輸出該股票實際選中來源行情列的 `行情日`；沒有原始列日期的 legacy fallback 不會補造日期。
- 弱勢頁保留 DTO `effective_date` 於載入與快取狀態，並呈現 `行情日` 欄。若 legacy service 沒提供 DTO 日期，狀態顯示「資料日未提供」；逐列缺日期顯示「未提供」。
- 驗證：`tests/test_ui_qt_weak_market_views.py`、`tests/test_stock_screener_provider.py`、`tests/test_stock_screener_sqlite_first.py` **26 passed**；`decision_module/stock_screener.py`、`ui_qt/views/weak_stocks_view.py` `py_compile` passed。受控 receipt：`.codex_task/tasks/nonml/root/single_owned_qa_7f60932cfe9c40758438c6b8a2f5042c/receipt.json`，SHA-256 `d193712d626289e71f7c012df5574e8492f8dc45316b973e5128e283c9f6bcf8`；8 GiB／12-process limits verified，remaining PIDs 0，handles closed，無強制清理。
- 本修正只補日期呈現，不改排名計算、篩選母體或來源資格。Universe 完整性與逐列來源品質仍未知；沒有正式資料寫入、網路擷取或 ML 工作。首次驗證中兩處新增日期預期寫錯，已依來源 fixture 修正後由上述成功收據重跑通過。

## 共用依賴與狀態矩陣

<a id="2026-11-09-recommendation-outcome-candidate-review"></a>

### 2026-11-09 推薦 outcome 候選覆核

唯讀 Evidence Access 查詢精確範圍 `event_type=recommendation_included`，讀回 286 個事件及 71 個已有 outcome 的事件（284 個 outcome rows）；另 215 個事件沒有 outcome row。以事件日期與正式 `daily_prices` 的證券交易日作唯讀比較，215 個事件都有至少 37 個後續交易日，215/215 至少 20 日、43/215 至少 60 日；因此缺列不能只歸因於 outcome 尚未成熟。這個日期數只證明原始價格列存在，不證明公司行動調整、交易限制或完整來源資格。

既有隔離 dry-run preview 綁定同一 215 個 event IDs（SHA-256 `8bb99f51f59f2e2162ddbe0f45e5477dfd8449cfb5ad1332f9381804a75a8043`），計算 H5/H10/H20 共 645 個候選 outcome，均為 `outcome_status=ready`、`data_quality=degraded`；全部有 `corporate_action_source_not_ingested`、`trading_restriction_source_not_ingested` 警告，18 筆另有 `missing_industry_benchmark`。Preview SHA-256 `c277a333ded111bc832fee657c209f600afb6517daf99d65239f835d857556dc`，路徑 `.codex_task/tasks/nonml/root/missing_recommendation_outcome_preview_20261109.json`。另以同一事件 ID 清單作 H60 dry-run：43 筆 `READY / DEGRADED`，167 筆仍 `INSUFFICIENT_FUTURE_DATA / MISSING`，5 筆 `MISSING_PRICE / MISSING`；43 筆均有公司行動與交易限制來源未接入警告，其中 4 筆另缺產業基準。H60 preview SHA-256 `431ca3c240f663f12bccf1033661433fd06a9099bc49f47dd1e2c8307c675093`，位於 `.codex_task/tasks/nonml/root/missing_recommendation_h60_preview_20261109.json`。受控 dry-run 收據 `.codex_task/tasks/nonml/root/single_owned_qa_1d95e6d9e4b041e4b029bd30d8e9973a/receipt.json`，SHA-256 `688a5fd292a908d2c07d382a09ffbe92c8e1d2844782861d3d573ebba41ed082`，Job 8 GiB／12-process limits readback 通過、無殘留 process、未強制清理。兩份 preview 都標示 `dry_run=true`、`formal_database_written=false`、`source_acceptance_granted=false`、`pit_eligible=false`，這些欄位描述候選預覽產生當時的狀態。其後已依明確授權，以 INSERT-only 將 645 列追加至正式 Evidence DB，並以獨立唯讀回讀核實 645/645 筆身份、品質與警告；收據見[正式 append 收據](../../.codex_task/tasks/nonml/root/recommendation_outcome_append_645_receipt_20261109.json)。追加沒有清除 degraded 品質、公司行動／交易限制／產業基準警告，也未授予來源接受、PIT 或 ML 資格。

2026-11-10 對上述警告做官方來源候選補充複核後，仍無任何一類可安全全域解除：公司行動候選缺公告可得時鐘；TWSE／TPEx 交易限制歷史覆蓋不完整；18 筆 benchmark 缺少事件日歷史身份、序列與可得時鐘。詳見[645 列警告來源稽核](BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-10-recommendation-outcome-warning-source-audit)。正式 Evidence DB、mapping 與 warning state 均未再修改。

| 共用來源 | 主要下游頁面 | 典型資料品質／空值界線 |
|---|---|---|
| `TWStockConfig`／正式資料根、每日行情 SQLite | 指數、廣度、Regime、個股、選股、推薦／回測、持倉行情 | 行情表日期、各頁研究樣本日期與來源發布時間不可互換；OHLC 缺失不得補零，candidate 時間不能當 PIT 可得時間 |
| 官方市場事件／注意處置 | 市場探索、個股報告、部分規則推薦／結果解釋 | 缺事件來源不等於沒有事件；觀察候選資料不等於正式來源接受 |
| 題材保存快照／映射 | 題材頁、Workbench 題材卡、個股導覽 | 未選版本是私人狀態；覆蓋不全、映射不明與完整值缺失應保留警告／未知 |
| 月營收／季報 snapshot 與公告事件 | 個股基本面、推薦條件、資料更新品質 | 719 degraded、686 缺公告事件、季報正式列數 0 是系統缺件，不可由空值或候選版本掩蓋 |
| Recommendation saved result／事件與 outcome | 推薦、Workbench、個股決策→結果、Journal、回測比較 | 精確保存身份缺失不以代號／日期猜配；outcome 未到期／缺價／calendar unknown 不算零報酬 |
| Portfolio／Paper snapshot、ledger、Health | Workbench Paper Health、持倉、Paper、配置情境 | 私人帳尚未建立與正式來源過期要分離；candidate-only 不解除 formal freshness |
| 私人 Watchlist／Journal／Scenario stores | 觀察清單、研究筆記、持倉情境、決策記錄 | 空集合可能只是尚未建立；需用 store/read status 區分 unreadable 或身份錯誤 |
| Update／Runtime 狀態與排程證據 | 更新、系統診斷、Workbench 行動卡 | last run、latest data date、scheduler registration、formal writer approval 各是不同事實 |

## 工作排序與建議分工

| 優先 | 工作包 | 目標／完成條件 | 建議角色 |
|---|---|---|---|
| P0 | 全頁「未載入／私人未建立／來源缺件／stale／degraded／unknown」狀態清冊 | 每個卡、表、圖可判斷空白原因及是否有下一步；不以 0 補缺值；跨頁一致 | Tech Lead 定義狀態詞與證據要求；Data Audit 核來源與品質；UI Execution 梳理接線；QA 做狀態矩陣覆核；Documentation 補說明 |
| P1-A | Paper snapshot／標記行情 freshness | 已新增獨立 `current/stale/unverified/candidate_only` 狀態：以最近已到期官方交易日比對 snapshot decision date，另以 runner status 的逐持倉 T-1 日期判讀 mark-data freshness，唯讀比對行情收盤價與 snapshot mark。Portfolio 摘要／詳情呈現三種狀態與診斷。對帳 helper 已直接驗證 matched／mismatch／source-row-missing 三種結果；Task Scheduler 已確認 registered/enabled，但最新自然 run exit 2（state-head target path mismatch）；目前唯讀 relocation proof 通過、較新的 11/09 candidate status pass，仍無自然 Scheduler 成功收據綁定該候選或正式來源接受 | Execution 已完成程式與呈現接線；對帳 service 定向 QA 23 passed，Portfolio UI/offscreen 亦在 173 passed 群組中通過；本輪額外只讀 scheduler／relocation 核驗；未做原生 UI／Owner UAT |
| P1-B | 月營收／季報缺件 | 已接上個股研究零列／預期期別提示與推薦 execution 封存基本面診斷展開區；只讀呈現證據，不把 candidate、零列或 quality flag 改寫為未申報／推薦資格。後續已新增 3712 2026-01、02 兩筆官方更正版 observed source-version rows；719 個舊 snapshot 列仍 degraded，2330/Q2 仍無正式季報列 | Data Audit 完成指定範圍正式讀回、3712 兩列回填與 Q2 四筆數值對帳；來源接受、歷史版本／公告可得鏈與正式季報列仍未完成，Recommendation eligibility 未更動 |
| P2 | 推薦成熟度與回測判讀 | 研究歷史選取 run 後，現已摘要保存期間、母體數、成本欄位、source cutoff/fingerprint、原 PIT 宣告、baseline 欄位與未核驗成熟度。215 個已保存推薦事件中，原缺件的 215 個事件已追加 H5/H10/H20 共 645 列至正式 Evidence DB，全部 `ready/degraded`；H60 有 43 `ready/degraded`、167 未成熟及 5 缺目標價。官方公司行動 candidate 在嚴格期間可對上 86 個 outcome windows／35 個事件，但沒有交易限制 coverage 或歷史 decision-time 可得證據，所有缺件品質警告保持不變。仍未統一候選來源資格、實際成本、baseline 同期可比性、樣本成熟標準或接受界線，研究比較不得冒充有效績效[詳見缺件 outcome 與官方行動候選對照](BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-09-missing-outcome-official-action-candidate-crosswalk) | Recommendation/Backtest domain owner 待指派；Data Audit、QA、Documentation |
| P2 | 市場／產業／主力流向覆蓋 | 主力流向狀態列已補來源日期覆蓋與來源列／證券／分點計數，並明示完整分母未知；Decision Desk 產業強度提示／輔助說明明示目前可辨識公司映射分母及完整市場／歷史成分分母未知。現另把 2026-11-06 current-only TWSE `MI_INDEX type=IND` 捕獲時間與 receipt/raw/rowset/projection hash 接到 Decision Desk；須收據、raw、CSV、marker、SQLite 六欄 rowset 全匹配且日期等於摘要有效日才顯示。官方可得時間仍未知，非 PIT，市場總覽／TAIEX 及其他歷史列逐來源 lineage 尚未完成；空白不得解讀成無訊號 | UI Execution + Data Audit；Tech Lead 共用狀態覆核 |
| P3 | 私人資料空狀態 | 候選清單、覆盤日記與研究時間軸的「未建立／部分可讀／讀取失敗」文案已補；聲明持倉與配置情境原有 empty/error 分支。損毀保存清單、Timeline lane error 與 Portfolio View 已由定向離線 UI／service QA 覆核；Native UI／Owner UAT 不在本輪 | Execution、Documentation 已處理；定向 QA 173 passed |

## 待決定事項與下一步

1. 逐控件拆列 Workbench 跨頁附屬卡：**已採納並完成靜態盤點**。
2. 每張卡都重複顯示決策日／資料日／來源可得日：**不採用**。日期保留於合適摘要、來源診斷或結果 context，不強制每卡重複。
3. P1 排序：**Paper freshness 先、月營收／季報缺件後**。
4. 分工：已指派 Luna 子 Agent 靜態盤點 Workbench、其餘頁面及 Paper freshness 契約；root 整合並保留高風險／正式資料邊界。子 Agent 沒有寫檔、查正式全庫或跑測試。
5. 本文件資料日期／計數只對應 Snapshot 的具名日期；未讀本機正式 DB，也未操作 UI。P1-A 依現有 runner 08:30 cutoff 與官方日曆，不加額外寬限；檢查即時反映 08:30 後仍未到預期交易日的狀態。排程 activation 仍須獨立證據；Paper snapshot 沒保存逐持倉 mark-data session，故 UI 不宣稱行情標記新鮮。正式資料 writer、backfill、排程註冊或重建仍不在範圍。

### P1-A 實作與驗證

`PaperPortfolioReadinessService` 增加 `freshness_status`、預期最新 snapshot 日及獨立診斷。以台北時區 08:30 為 cutoff：cutoff 前核最近已完成官方交易日，cutoff 起核當日官方 session；官方日曆以 `allow_online_probe=False` 離線讀取，解析失敗標 `unverified`。snapshot 日期落後標 `stale`；isolated candidate-only 明確保留 candidate-only。readiness `ready/partial/degraded` 不因 freshness 欄位而變更。status 的逐代碼 T-1 診斷提供行情日期線索；`mark_data_freshness_status` 判讀行情 session，新增的 `mark_price_reconciliation_status` 以唯讀方式比對指定行情日 `daily_prices` 收盤價與 snapshot 標記價，將不符、缺列／缺收盤價及資料庫不可用分別保留為 mismatch／unverified diagnostics。Portfolio 摘要／詳情現在顯示 snapshot freshness、mark-data freshness、標記價核對狀態及各自診斷，不重複印出決策日／資料日／來源可得日三欄。數值相符只證明當次本機日期鍵與數值相同，不證明行情列來源版本、公告可得時間或來源接受；候選 snapshot 仍不取得 formal credit。對帳 helper 的 matched／mismatch／missing-row 三分支由 `tests/test_paper_portfolio_readiness_service.py` 直接覆蓋；Portfolio offscreen 顯示及共用 QA suite 173 passed。此離線 QA 不等同原生 UI／Owner UAT，不證明 Task Scheduler 已啟用，也不授予 Paper formal credit 或 Position Health baseline freshness。

2026-11-09 增量：runner receipt 時間語意已按 `scripts/run_paper_portfolio_daily.py` 修準。標記價對帳 helper 的直接服務測試 **23 passed**；受控收據 `.codex_task/tasks/nonml/root/single_owned_qa_217022a7fa244cfa9b3456bace83896d/receipt.json`，SHA-256 `ea83192e1258241b295d62c1b70f50041f7a5ee7e311dac417aa9e7fd7892170`；8 GiB／12 process Job 限制讀回確認，無殘留程序、未強制清理。

2026-11-09 QA：`tests/test_paper_portfolio_readiness_service.py` + `tests/test_ui_qt_portfolio_view.py` 130 passed；`tests/test_ui_qt_update_view_workbench.py` 109 passed；Update validator 25 passed／0 failed／4 skipped；三個變更 Python 檔 `py_compile` 通過。repo-wide mypy 有 8 errors/5 files（見日期 QA 報告）；`document_control check --context-metadata` 發現多個既有越界 output 連結。詳見 [`BALDR_PAPER_SNAPSHOT_FRESHNESS_20261108.md`](BALDR_PAPER_SNAPSHOT_FRESHNESS_20261108.md)。

### P1-B 來源核對與接線

- 個股研究基本面表可顯示月營收值、期間、公告日、可得時間；品質提示涵蓋缺公告時間、缺值、單位／期間基礎、聚合與 PIT 資格，來源表另呈現 source status、quality、data date、available time、freshness、version、row count、expected period 與更新說明。若來源組別不唯一會保留未知；無可用 rows 時有「沒有可用公告／可得日基本面資料；不以缺資料推論利空」提示。Data Audit 確認 719 個舊 degraded key 的類型、31 筆新 revision 的 target-version mapping；3712 原 static snapshot 仍 degraded，另有兩筆官方更正詳頁版本已正式追加且自 2026-11-10 才可得。`2330/2026-Q2` 零列本身仍不自動證明缺期；需 expected-period／coverage 證據才能標成未申報。
- Recommendation 規則列有「月營收缺值或缺公告時間」及「月營收年增率未達門檻」兩種原因；門檻預設值為 -100，代表月營收條件未啟用，候選可依其他因素繼續評分，並非缺件被當成 0。啟用門檻時，無法計算 YoY 會走 missing/skipped。排除候選的逐列篩選表只在特定 sealed screening 證據條件成立時呈現。推薦 service 將 `fundamental_input_diagnostics` 與月營收輸入資料寫入 run context，並保留 available/observed/source-available 時間欄位；這些 run context 診斷不等同一般結果 DTO 可見。
- eligibility 路徑已沿正式 availability CSV、`FundamentalSQLiteProvider.load_monthly_revenues()`、PIT firewall、recommendation session 與 evaluator 追到 gate：MOPS mapping 必須具 `formal-availability.v2` provenance 並精確綁 `target_source_version`；資料列與 mapping 的公司／期別／as-of／公告日／可得日／版本需匹配，缺公告日或版本映射不符時 fail closed。`quality` 保留為診斷欄位、不獨立作 eligibility gate；因此不把 degraded 一律判成無資格，也不改策略門檻或候選判定。
- 正式 SQLite 後續讀回仍有 719 筆 degraded 月營收，均為舊 `mops.monthly_revenue_static_snapshot` 列且公告日皆空；31 筆新 revision 有精確 F22 event 與 target-version mapping，`available_date=2026-10-30`，相同 key 的舊 snapshot 保留 degraded。3712 的 2026-01、02 已另追加官方更正詳頁綁定的新來源版本，值為 864,154、424,909（新台幣仟元），公告日 2026-10-12、可得日 2026-11-10；截至 2026-11-10 兩個新版本已到可得日，原 static snapshot 仍 degraded，歷史舊值未改寫。2330/Q2 正式 statement 表仍無列；完整 65 頁英文財報 bytes/hash 已於 2026-11-09 加入 candidate custody，並已取得官方 MOPS 公告事件時間及 T57 上傳時間，但缺少同期 T164 原始回應證明保存的數值版本當時可得；正式 mapping／來源接受仍未完成。細節見 [`BALDR_MONTHLY_REVENUE_STATEMENT_GAPS_20261108.md`](BALDR_MONTHLY_REVENUE_STATEMENT_GAPS_20261108.md) 及[季報數值橋](BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-08-2330-q2-官方完整財報數值橋)。
- 個股研究基本面區現在在 SQLite 月營收／財報 source row_count 為 0 時，明示是否具備 receipt `expected_period`；沒有 expected period 時明說無法判定特定期別，避免將空查詢等同未申報。推薦結果來源區可選擇展開同次 execution 的 `current_fundamental_lineage` event，讀取 requests、facts、diagnostics 中的 quality／期間／來源／版本／時鐘欄位；只接受唯一且 result identity/schema/scope 相符的 event。這是保存結果的診斷呈現，不改推薦分數、門檻或 eligibility。
- Data Audit 已完成正式 DB、availability mapping 與靜態 gate 路徑的窄範圍核對；MOPS mapping 需具 `formal-availability.v2` provenance 並精確綁 `target_source_version`，資料列與 mapping 的公司／期別／as-of／公告日／可得日／版本需匹配，否則 PIT firewall fail closed。`quality` 是診斷欄位，不獨立作 eligibility gate；此次不改策略門檻或候選判定。
- 現有欄位足以呈現目前證據，沒有新增 reason code，避免把 selector 邊界或未證實期別編成確定原因。未重驗 31 份原件 hash、未執行 production Gate、未做原生 UI／Owner UAT。Luna 子 Agent 完成唯讀來源 lineage 核對，沒有寫入程式、正式資料或測試，也未碰 ML arena prep。

### P2 Smart Money 來源涵蓋狀態

狀態列現在以 `selected_trading_dates` 的最後一日作來源資料日；沒有來源交易日（包含舊 DTO 未提供欄位）時顯示「無可用資料日」，不拿查詢截止日代替。另列實際涵蓋交易日數／日週月目標（1／5／20）、來源事件列、證券與分點數。這些計數只描述查詢結果，市場完整證券／分點分母仍未知；品質仍獨立呈現。

定向 QA 收據：`.codex_task/tasks/nonml/root/single_owned_qa_2248518d864044c6a1415fa4e4e78f69/receipt.json`，SHA-256 `a53786f9e079c589ccbfb869ea7edbd9ea84e550f2a09f42110a017570d489d3`；`test_broker_flow_dashboard_query_service.py`、`test_broker_flow_sqlite_read_repository.py`、`test_ui_qt_smart_money_flow_async.py`、`test_ui_qt_smart_money_flow_view.py` 共 76 passed，三個改動 Python 檔 `py_compile` 通過。受控 Job 上限 8 GiB／12 processes、結束時無殘留 PID，Job／process handle 關閉；QA 沒改正式資料。這不驗證原生 UI、正式來源完整度或全市場分母。

### P0 強弱產業空結果狀態

強勢／弱勢產業頁保留 `ScreeningResultDTO` 診斷。結果為空時按來源品質分辨缺件／不可用、降級、估算、查詢完成但無可排名列，並顯示有效資料日、來源、版本與原始 warning；快取重讀保留相同診斷。若 DTO 有來源 rows 但目前選取層級為空，另顯來源列數，避免誤稱整體來源無排名。未改變排名與來源資格，也未讀寫正式資料。

QA：`tests/test_ui_qt_weak_market_views.py` 與共同 UI 回歸 `tests/test_ui_qt_update_view_workbench.py` 共 127 passed；同一次驗證另包含 run 證據摘要測試，詳下節。改動兩個產業 Python 檔 `py_compile` 通過。Update validator 在本機隔離輸出目錄執行為 25 passed／0 failed／4 skipped；最新合併收據見下節。Mypy 檢查 1,170 個來源檔後有 6 個錯誤，位於 3 個未變更的 ML dataset／capture 模組，未命中本輪產業頁檔案；全域 mypy 未通過。QA Job 無殘留、handles 關閉。這些工程測試不等於原生 UI／Owner UAT。

### P2 每個回測 run 的保存證據摘要

研究歷史選取 run 時，狀態區摘要原 metadata 的期間、母體數、保存成本欄位、source cutoff／fingerprint、歷史 PIT 宣告、baseline 欄位及未經 metadata 核驗的樣本／outcome maturity。缺欄或 PIT 宣告互相衝突明示未知，並標示該摘要不授比較資格、有效績效或正式接受；原 JSON／metadata hash 仍可展開讀取。這補足的是證據可見性，不建立新的 source qualification、成本模型、baseline 相容性、成熟期或 Owner 接受契約。

QA：純呈現與 offscreen UI 共 4 passed；加上 P0／共同 UI 的 127 passed，兩個 pytest 群組皆 pass。四個改動 Python 檔 `py_compile` 通過，Update validator 25 passed／0 failed／4 skipped。受控 run receipt `.codex_task/tasks/nonml/root/single_owned_qa_f3f79bcd966840f39bf69023671a82f8/receipt.json`，SHA-256 `ca7828174106355c1811cd901e0fbeb6d9146fde4f3ddc8c44d95b4b562306b4`；Job 結束無殘留 PID、handles 關閉。Repo-wide mypy 為 6 errors／1,170 source files，錯誤僅落在 `ml_arena_forward_capture.py`、`ml_arena_odl_capture.py`、`portfolio_ml_dataset_assembler.py` 三個未變更的 ML 資料集／capture 模組；run 因此整體 exit 1。另曾擴大嘗試 `test_ui_qt_saved_strategy_rule_card.py` 與 `test_baldr_b07_research_history.py`；收據 `.codex_task/tasks/nonml/root/single_owned_qa_846067b74e0a4016847cfeeb0242dd14/receipt.json`（SHA-256 `835fd890ff683dda77891b1b250fd2c287676d3c850ca5c4e0ed8916bb0d33a8`）記錄 11 個案例在既有 `ResearchHistoryLookupWidget` 背景 worker 10 秒等待內逾時。Final pass scope 改以直接注入精確歷史 entry 的 offscreen UI 測試驗證本次選取摘要與原始 JSON 對話框；B07 整合套件仍記為未通過／未完成覆核。

### P0 強弱個股 DTO 品質狀態

強勢／弱勢個股頁現在保留 `ScreeningResultDTO.quality` 與 `warnings`，連同 `effective_date` 進入同週期快取。`degraded`／`estimated` 顯示警告，`missing`／`unavailable` 顯示錯誤；legacy 服務未提供品質欄位時標示未知，不因結果表有列而呈現成功。排名、候選名單、資料日期及來源資格不變。定向離線測試覆蓋 DTO 降級、缺件、legacy 品質未知及快取回看；`tests/test_ui_qt_weak_market_views.py` 與必要 Workbench UI 回歸共 **130 passed**。改動 Python 檔 `py_compile` 通過，Update validator **25 passed／0 failed／4 skipped**。受控 QA 收據 `.codex_task/tasks/nonml/root/single_owned_qa_bdd1bea4752d4ada8ef9e0c1910d0f6b/receipt.json`，SHA-256 `9fc7869bcb611f3051be7c1cc12a5cfce6d54b970b8feefa4cd550066a9f2a95`；Job 上限 8 GiB／12 processes、無殘留 PID、handles 關閉。Repo-wide mypy 檢查 1,171 個檔案後有 6 個錯誤，均位於 3 個未變更 ML 檔案；因此 mypy 整體 exit 1，未宣稱全庫通過。未做原生 UI／Owner UAT。

### P3 私人資料空狀態與讀取失敗

唯讀靜態盤點找到三個可修的狀態混淆：保存選股清單 JSON 損毀時 `UniverseService` 略過原件而未向 UI 回報；Portfolio 覆盤日記讀取例外只寫 log；Research Timeline 有 lane 失敗時仍可能宣稱完整歷史沒有符合結果。現已補上：UniverseService 保存讀取錯誤數與檔名／例外類別摘要，Workbench 清單狀態分開顯示尚未建立、部分載入與無法判定；覆盤日記失敗時顯示不可選取的明確錯誤列；Research Timeline 有任何 lane warning 時只報目前可讀結果，空結果不宣稱完整歷史為零。

P3 定向 UI／service QA：觀察清單版面、損毀 JSON 清單的部分載入提示、Portfolio View 與 Research Timeline service/view 共 **173 passed**。受控收據 `.codex_task/tasks/nonml/root/single_owned_qa_4d4e4a009018445ab8ee25316673e184/receipt.json`，SHA-256 `d10da2da24273fbf77499d44a75ac1ac77a7234693f5ecd32cd9fea0d706a549`；8 GiB／12 process Job 限制讀回確認，無殘留程序、未強制清理。此 QA 覆蓋離線服務／offscreen UI，不等同原生 UI／Owner UAT。

2026-11-09 產業分母提示補充：Decision Desk 產業強度 tooltip／輔助說明按 `coverage_denominator` 區分目前可辨識公司分類映射、已接受 PIT 成分列及未知分母；current registry 路徑明示完整市場／歷史指數成分分母未知。定向 UI 與 Workbench 回歸 **165 passed**，Update validator **25 passed／0 failed／4 skipped**，改動 Python 檔 `py_compile` 通過。受控收據 `.codex_task/tasks/nonml/root/single_owned_qa_5d461d479d1947ccba2eea59813d672d/receipt.json`，SHA-256 `d3f371dac2eaad260d325efbe6845c1926c608a12026b63092e40d4a3515f22f`；全庫 mypy 1,171 檔有 6 errors，均位於 3 個未變更 ML dataset／capture 檔，未命中本次程式。以上工程測試不等於原生 UI／Owner UAT。

2026-11-09 產業資料唯讀讀回：`market_indices` 最新資料日為 2026-11-06（3,133 列／1 個指數名）；`industry_indices` 為同日（214,150 列／79 個歷史索引名），當日有 75 列。這 75 列可精確對上 TWSE `MI_INDEX?date=20261106&type=IND` 本機 receipt/raw 與 SQLite projection marker 的共同 rowset SHA-256 `ebd7f6553293a41a5b3f6c3cb881c5668023901335d938c429210d4ddc5ca3c0`；receipt SHA-256 `1710b6729b73dbb1c033863dbeeefe969fd34409d919887b9f17323f07cc7d49`、原始回應 SHA-256 `7c6bfc4e9d4b01dee5798d4614e013c0461ac092f7859cdce2dad501bc9e1f2a`，捕獲時間 `2026-11-06T12:38:49.938106Z`。此證據只支持 11/06 這次 TWSE type=IND 的本機捕獲／投影身份；來源標記 `available_at=null`、`published_at=null`、官方可得狀態 unknown、正式來源契約 false、歷史 PIT false，scope 不含 TPEx／興櫃／成分母體；batch marker 另標 `partial`。原件在正式資料根 `output/industry_capture/twse/2026-11-06/7c6bfc4e9d4b01dee579/`，投影 marker 在 `output/industry_capture/twse/projection_commits/ec/ec3313d06f49e4bebbe347fdf7001cd426c6f23f47e08c73ba72eb9797380c8d.json`。

## 本次未執行

- 未修改正式 SQLite、原始行情、月營收或季報資料；P1-A／P1-B 只修改程式、測試與文件。
- 未重跑全量資料品質審計或 GUI UAT；有限唯讀資料查詢和定向測試範圍詳見 P1-B QA 報告。全 repo mypy／document-control 結果詳見 P1-A QA 報告。
- 未閱讀／變更其他對話留下的 ML arena 未提交內容；該工作樹變更仍保持原狀且不納入本任務。

2026-11-09 產業捕獲 lineage 接入：`verified_industry_projection_captures` 向後相容地提供已核實 capture 與 projection marker hash；Decision Desk SQLite provider 只對本次查詢有效日期中最新產業列，唯讀驗證 marker、receipt/raw、CSV 與 SQLite 完整六欄 rowset。摘要只在該捕獲日等於有效產業資料日且不晚於 request cutoff 時附上來源時間與 hash；官方可得時間仍 unknown、formal eligibility=false、historical PIT=false，不改評分／quality、不聲稱 TAIEX 來源、不回填。UI 輔助說明展示該捕獲身份與限制，操作手冊同步更新。

2026-11-09 月營收／季報報告時態修正：保留報告開頭的較早 SQLite 截面與當時「未核 candidate」判讀，另加後續證據註記及通往 2330/Q2、6884 附錄的精確連結；目前 2330/Q2 正式 statement 仍 0 列，6884 仍缺公告時分／單位契約，不把後續頁面證據倒寫成較早已知。缺件報告及本清冊的 `document_control check` 皆通過，受控收據 `.codex_task/tasks/nonml/root/single_owned_qa_48769995c2a84f0586fd099b4ffaee81/receipt.json`，SHA-256 `7d6f19620759f99d58d97a732bfa3b60bd001366b22702ff8c1101181bd5eb78`。

受控 QA `.codex_task/tasks/nonml/root/single_owned_qa_bef21ff05a7c4b3aac2bdcfdb4cd79f8/receipt.json`，SHA-256 `c4c10480b72b44f86f06b266fd0aa747fd87de936dbdd9c3fc4d481528fa7057`：捕獲／產業服務／Decision Desk 定向測試 **123 passed／1 skipped**；Workbench 回歸 **109 passed**；Update validator **25 passed／0 failed／4 skipped**；改動 Python 檔 `py_compile` 通過。repo-wide mypy 檢查 1,171 檔有 6 errors，皆在未變更的 3 個 ML 檔，未命中本次程式；指定 3 個檔案的 mypy 路徑也只回報 transitive ML assembler 同一個錯誤，未命中修改檔；因此全庫與該指定檔案檢查都沒有記作 PASS。Windows Job 限制讀回為 8 GiB／12 processes，無殘留 PID、無強制清理，handles 已關閉。僅為工程／offscreen 驗證，不等於原生 UI／Owner UAT 或來源正式接受。

## 2026-11-09 任務範圍更新

使用者已將委託範圍擴大為完成所有非 ML 缺項，排除原生 UI 操作與 Owner UAT；Workbench 清冊涵蓋所有跨頁跳轉附屬卡，日期由系統內部掌握，不要求每卡重複顯示決策日／資料日／來源可得日。執行優先序為 Paper freshness，其次月營收／季報，再處理推薦 outcome、回測判讀及其他市場／產業來源 lineage。這項更新取代本文件較早的「正式 writer／backfill 不在本輪範圍」描述；但它不把尚未取得的來源、candidate 或未發生的自然排程改寫成完成。正式資料變更僅以來源、期別、可得時間與 row identity 可核實的明確批次進行，候選品質與來源警告必須保留。

此範圍下目前仍未結案：11/10 Task Scheduler 自然執行已由 Operational instance/action events 綁定至成功的 isolated candidate launcher；但正式 Paper 最新快照仍為 2026-09-07、3 持倉，candidate 6 持倉與 8 筆候選成交仍 research-only，需 Owner 判定；719 個舊月營收 degraded keys 中 684 個尚無 observed 替代列；`2330/2026-Q2` 正式季報列仍為 0，完整 65 頁 PDF 已候選保管，MOPS 公告事件與 T57 上傳時間已查得，但 T164 數值版本同期可得性、正式 mapping／來源接受尚未完成；645 列 H5/H10/H20 已追加正式 Evidence DB，仍 degraded 且警告全開。

### 2026-11-09 後續執行核對

- Workbench 跨工作區控件已再次逐項對照 `workbench_view.py` 的互動接線、動態目的地、`main.py` callbacks 與最近研究卡；未發現清冊漏列。此為靜態程式核對，不是原生 UI／Owner UAT。
- Paper 2026-11-10 08:25 台北自然排程已確認：Task Scheduler Operational events 100／200／201／102 綁定 instance `{64912efd-d154-4790-9764-8396326aceaf}`，action return 0，與 launcher terminal 的起訖時間分別相差約 49 ms／11 ms。`paper-main-20261110` 隔離 snapshot status passed、6 positions、mark-data 日期為 11/09；仍 `candidate_only=true`、`formal_credit=false`。正式快照為 3 持倉、日期 2026-09-07，正式 execution ledger 不存在，故不升格或回寫；持倉／成交對帳與 Owner 判定仍待辦。詳見 [Paper freshness QA](BALDR_PAPER_SNAPSHOT_FRESHNESS_20261108.md#2026-11-10-paper-launcher-候選終態讀回)。
- Recommendation／營運 Gate 的剩餘條件仍包括真實操作日與週期覆核、Owner 核准、逐來源可得日／授權／coverage／接受決議，以及推薦 outcome 所缺公司行動與交易限制來源；正式 Evidence DB 現有 645 列 H5/H10/H20 outcome 仍全為 degraded，來源警告仍開啟。不得用隔離 preview 代替正式結果或人工作業收據。
- Outcome 限制來源後續核對：本機已保存 6,222 筆官方事件候選；TWSE TWT49U／TWTAUU 僅能交叉到 86 個 outcome 視窗、35/215 個推薦事件，歷史交易限制沒有完整 coverage。程式已有 TPEx 處置與分盤撮合 OpenAPI 的 current-observation routes，但來源仍標示 `requires_review`；歷史事件回補目前僅有 TPEx `sprcHis` 停復牌 parser，不能把目前名單當成歷史逐日可交易證據。官方[TPEx 處置資訊頁](https://www.tpex.org.tw/zh-tw/announce/market/disposal.html)可按日期區間查詢且列有 2003-09 起資料；[政府資料開放平臺 dataset 11396](https://data.gov.tw/dataset/11396)明列每日公告處置資料、公布日期／證券代號／處置期間／原因與內容、政府資料開放授權條款第 1 版及免費，故這一資料集本身有開放授權依據。官方[資訊商店](https://www.tpex.org.tw/zh-tw/service/data/product/post.html)另列每日處置資訊付費產品；這不改變 dataset 11396 的免費授權，但也不能替代對應 resource／API schema、歷史保留與首次可得時間的核實。本輪官方 OpenAPI 規格與 TPEx CSV resource 由研究擷取端回應 403，故未確認是否能用 dataset 授權資源取得完整歷史原件，亦未新增採集器或寫正式 Evidence DB；公司行動與交易限制警告維持 degraded。
- TSMC 65 頁官方 Q2 PDF bytes/hash 已在工作區以 candidate-only 保存；SEC EDGAR 證明最遲於 2026-08-14 公開，官方 MOPS listing 顯示公告事件時間為 2026-08-14 13:46:30 +08:00、T57 上傳時間為 13:59:44 +08:00。保存的 T164 numeric source-version 尚無同期原始回應證明當時可得；正式 mapping／來源接受仍未完成，`2330/2026-Q2` 正式 statement rows 仍為 0。
