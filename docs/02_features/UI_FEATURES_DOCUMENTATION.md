# UI 功能文件（Qt）

> **快速分流（找對文件更省時間）**：
> - **想看介面長什麼樣、區塊配置、痛點與截圖**：請讀 [UI 頁面地圖（UI Audit Manifest）](../ui_audit/UI_AUDIT_MANIFEST.md)（38 KB，含 19 頁與最新補上的「即時看盤」）。
> - **想查色彩 tokens、元件規範與現行視覺債務**：請讀 [Midnight Analyst 設計系統](../01_architecture/ui_design_system_midnight_analyst.md)。
> - **想看資料持有量 × 圖表呈現斷點**：請讀 [資料視覺化與工作流盤點](../ui_audit/DATA_VIZ_WORKFLOW_INVENTORY.md)。
> - **想查逐步操作步驟與排錯**：請讀 [完整操作手冊](../07_guides/APPLICATION_MANUAL.md)。
> - **本文件責任**：僅維護各工作區的 **UI 互動契約與不可違反邊界**。日期化開發流水一律放在 `docs/06_qa/`，**禁止再於標題下方堆疊長段落增量**。
>
> **歷史完整原件**：2026-12-20 瘦身前含前置更新摘要（L1–215）與歷史日期段落（L858–1207）之完整原 bytes 已保存於 [UI_FEATURES_DOCUMENTATION.md（2026-12-20 封存原件）](../09_archive/doc_cleanup_20261220/originals/UI_FEATURES_DOCUMENTATION.md)（SHA-256 `936512556DBDE0B73108C8753AE01220DE23620E95682D32175D4A65F2AD6904`）。

> **V2 新增工作區補充**：`即時看盤`（`ui_qt/views/realtime_market_view.py`、`ui_qt/widgets/realtime_minute_chart.py`）之版面區塊、三來源切換與邊界狀態見 [UI 頁面地圖 §19](../ui_audit/UI_AUDIT_MANIFEST.md#19-即時看盤realtimemarketview) 及 [即時看盤架構](../01_architecture/current/application_and_workspaces.md#即時行情觀察)。

---

## 按九個工作區查找

Track A 後繼展示增量：個股工作區名稱／保存動作、股票身份／章節導航各自共列，減少首屏控制高度；首頁候選缺件時收起不可操作的股票控制，保留缺件結論與可核的原保存結果入口，刷新後恢復明選。只調整既有 View 排版與可視性，Reader、DTO、日期身份、來源與金融資格不變；驗收見[圖卡體驗 QA](../06_qa/BALDR_V2_CARD_EXPERIENCE_20261022.md#track-a-首屏增量2026-10-22)。

Track A A2 將次要待辦改為短列，題材觀察與最近研究靠近主要圖卡，額外查股／工作區捷徑可展開。首頁題材值沿既有高／低端投影與完整覆蓋規則，保留日期、分母、負號與 Unknown，不建立金融判斷或新的來源流程。正常 Main 的驗證界線見[首頁資訊層級 QA](../06_qa/BALDR_V2_CARD_EXPERIENCE_20261022.md#track-a-a2-首頁資訊層級)。

已有候選時，候選卡只列原候選理由、資料日／品質與研究限制；原來源未提供個別理由就明示缺件。市場缺件仍由市場及資料卡呈現，個股綜合摘要原文保留在每日來源詳情，避免同張卡一面列出股票、一面讓綜合降級摘要被誤讀為沒有候選。

Track A A3 的原保存比較以共用純文字元件分列支持、反證、未知及原條件／日期／分母；完整來源可展開，不重新解釋或計算規則。兩類比較對話框局部隔離來源捲動區透明樣式，技術母體操作移近結果，價格比較呈現上限與既有 Reader 的256欄契約一致。原 Reader、DTO、返回與收藏身份保持；驗證及未驗界線見[原證據比較 QA](../06_qa/BALDR_V2_CARD_EXPERIENCE_20261022.md#track-a-a3-原證據比較與結果操作)。

共用選股摘要亦讀取 v4 頁面的原始扁平母體計數，顯示宣告、納入、處理、排除及缺資料範圍；單純計數並列以保留結果空間，三態計數仍獨立列出。缺資料與待處理可能重疊，不可加總為另一個母體；缺值維持未提供，不使用可見列數推估。

Track A A5 在單股「實驗摘要」加入原結果圖卡與同源權益預覽，指標沿原availability契約、成本只標原費率假設；歷史重開與設定草稿分離，詳細圖表保留自身來源。原Reader、DTO、金融公式、保存及Main接線不變；操作見[Research Lab手冊](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#新單股保存結果的歷史指標後續開發分支)，限定原件驗證見[圖卡QA](../06_qa/BALDR_V2_CARD_EXPERIENCE_20261022.md#track-a-a5-單股原結果圖卡與權益預覽)。

兩個基本策略的原保存對照亦改為完整欄寬、就近原明細與來源漸進揭露，成功／返回定位原結果；Registry頁不混入單股舊假設。原完整期間日曆控制項只加收合容器，pin／controller／來源守衛保持；見[兩策略QA](../06_qa/BALDR_V2_CARD_EXPERIENCE_20261022.md#track-a-a5-原策略比較與返回可讀性)。

V2 後繼 Python 候選新增同題材成員的上一檔／下一檔，來源版本與原選列必須保持；已保存報告不可切股。各股票行情與題材來源日分開判讀，缺價不借題材數值。QA096 正常 Main 與新程序的成員來回及選列變動拒絕已通過，固定 `2b164aede953` EXE 未含；新 `412ca3e5fe4f` 候選已通過 QA103 包內正常 Main first/fresh；操作及過期來源的處理見 [題材手冊](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md#產業與題材後繼source)。

九個 workspace key 是 Feature Map、路由及來源上下文使用的穩定識別；V2 以四個主導覽群組和「系統管理」呈現，不代表後端頁面或責任已合併。共用個股 Detail 依來源身份隔離一般報告、價格研究及其他保存來源，返回時仍核對原上下文。V2 導覽與 QA023／024 的限定證據見[完整操作手冊 V2 導航](../07_guides/APPLICATION_MANUAL.md#v2開發分支導航尚非固定rc)；該證據不構成 RC、Native、真人或金融資格接受。

固定120將原三個計分策略另立1.1.0：正常單股fixed／next_open保留未知分數、另列已知／未知日數，成功才可保存。失敗報告停用保存／匯出／晉升並隱藏上次圖表，不把空交易表當零績效；明示`can_promote=False`即使SOP PASS仍停用晉升。兩策略對照須同一缺值方法版本；原版本與保存reader保留。1366px shell沿原520／600px兩欄驗收，不放寬既有幾何斷言。操作與資格邊界見[計分指南](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#計分策略110的缺值與保存後續候選)；來源／EXE的Qt功能不當Native／真人接受，119舊包不變。

| 工作區 | UI 功能契約 | 手冊／操作權威 | 可搜尋詞 |
|---|---|---|---|
| 決策工作台 | [決策工作台](#workspace-decision-workbench) | [每日決策](../07_guides/APPLICATION_MANUAL.md#8-每日決策-daily-decision-desk) | Daily Decision Desk、Advice、決策來源、來源追溯、唯讀 |
| 市場探索 | [市場探索](#workspace-market-exploration) | [資料與市場研究手冊](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md) | 市場總覽、指數、強勢／弱勢、主力流向、source date、unknown |
| 推薦分析 | [推薦分析](#workspace-recommendation) | [推薦與 Research Lab 手冊](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md) | Profile、Why／WhyNot、每日研究、價格選股、篩選、收藏 |
| 策略回測／Research Lab | [策略回測](#workspace-backtest-research-lab) | [推薦與 Research Lab 手冊](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md) | 單股、批次、Registry、run identity、完成配對、PF、Walk-forward |
| 觀察清單 | [觀察清單](#workspace-watchlist) | [觀察清單與持倉手冊](../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md) | 手動觀察、bookmark、source ID、exact reopen、未連結 |
| 個股研究 | [個股研究](#workspace-stock-research) | [推薦與 Research Lab 手冊](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md) | ResearchStockContextDTO、decision_date、saved／current、官方注意公告、ML |
| 持倉管理 | [持倉管理](#workspace-portfolio-management) | [觀察清單與持倉手冊](../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md) | 手動帳、持倉、Paper、Health、配置研究、交易紀錄 |
| 數據更新 | [數據更新](#workspace-data-update) | [資料與市場研究手冊](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md) | freshness、正式／候選、CSV、SQLite、取消、唯讀 |
| Runtime Observatory | [Runtime Observatory](#workspace-runtime-observatory) | [系統狀態手冊](../07_guides/APPLICATION_MANUAL.md#11-系統狀態與決策擷取終態) | event、worker、receipt SHA、終態、過期回呼、unknown |

### 系統管理：儲存維護

三批 UI 複核的研究回訪沿主視窗原來源核驗。研究時間軸以同次讀取的原紀錄恢復選列與捲動；題材以同次成員與版本核對。清單計數取目前分頁資格與篩選後的可見列，市場強弱榜按各自的資料口徑呈現。操作見[主手冊](../07_guides/APPLICATION_MANUAL.md)。

儲存維護分為磁碟容量、明示根盤點及引用與處置三個頁籤。容量條按明示位置解析後的實際磁碟分組，位置表保留原路徑。「資料與更新」的手動更新區在窄窗分行顯示結束日期、回溯天數及更新範圍；「綜合選股 → 自訂篩選」可在頁首核對已載入結果版本，並由來源核驗區回訪原結果。現行操作見[完整手冊](../07_guides/APPLICATION_MANUAL.md)。

儲存維護頁提供唯讀、有界的儲存位置及版本盤點。原始碼啟動只檢查明示的 repo／dist 版本容器；封裝啟動只檢查目前套件位置，不搜尋父磁碟或其他 Trial。磁碟容量欄代表整個磁碟，不是目錄用量；最多盤點 64 個版本及 4096 個項目，超限、不可讀或未跟隨內層連結時保留部分／不可用狀態。未盤點不等於零；沒有清理或刪除資格，引用、備份與回退未逐件核對的版本一律保留。操作及狀態判讀見[APPLICATION_MANUAL 儲存維護](../07_guides/APPLICATION_MANUAL.md#系統管理儲存維護)。後繼原始碼的定向、正常 Main 首次盤點及雙次刷新證據見[V2驗收紀錄](../06_qa/BALDR_V2_PRODUCT_ACCEPTANCE_20261020.md#儲存盤點缺件診斷qa058-起)；舊 e369 EXE 不含此修復。

首頁「最近研究」保留既有「開啟研究紀錄與覆盤」入口；只有保存原件為 report 且同時有來源資料日與來源身份時，另顯示「回訪原報告」。報告卡的行情日只取實際 `StockResearchReportNote.snapshot.report.price_points[-1].data_date`；原件型別不符、沒有價格列或末筆日期缺失時顯示原件未提供，不從 context 推算。新入口以同次讀取的 exact entry 選取時間軸，重用原件 reader 背景重核後才呈現保存時 snapshot；首頁來源返回首頁，時間軸原入口仍返回時間軸。過期 entry、缺 provenance、原件欄位不符或讀取失敗不會改開同 ID／同股的其他版本。保存時間、來源資料日、來源資格與當下行情各自判讀；保存 snapshot 不代表最新資料或投資建議。操作步驟及限制見 [APPLICATION_MANUAL V2 導航](../07_guides/APPLICATION_MANUAL.md#v2開發分支導航尚非固定rc)。本段描述目前原始碼接線，不宣稱 QA 已通過或既有 EXE 已包含。

研究時間軸刷新在背景使用同一份 Journal 歷史快照整理手動、價格、報告與題材 lane，使同次清單對應同一讀取截面；共享快照不可用時回退原有獨立讀取，單 lane 解碼失敗仍隔離並顯示警告。此路徑只重用唯讀歷史，不改 Journal 原件、內容、PIT 或來源資格。限定 QA 以 6,000 筆合成 JSONL、offscreen Qt 量測刷新至模型更新；p50 由 610.6 ms 降至 335.1 ms，讀檔 4 次降為 1 次，不能代表正式資料或原生繪製延遲，詳[Research Timeline Journal 重用 QA](../06_qa/BALDR_RESEARCH_TIMELINE_JOURNAL_SNAPSHOT_REUSE_20261027.md)。

研究時間軸另有「對照目前可讀資料」候選操作，以左右欄呈現原件與獨立讀取的目前來源及各自日期、來源限制，不計算差值。原件變更或身份不符時整體拒絕；重新讀取、換選、離頁或關閉會使舊結果失效。手動筆記無封存行情，題材筆記不含行情值且只對照明選目錄中的目前版本；價格重驗原來源，報告保留原保存投影。此操作不寫回 Journal、不計金融差值，也不提升 PIT 或資料資格。研究時間軸選取紀錄後先看原文；窄窗清單隱藏原文摘要欄與無意義列號以免水平捲動，選取詳情仍呈現完整原文；「延伸核對與後續結果」預設收合，避免比較、Paper 檢查與 Forward 旅程搶佔主要紀錄閱讀區。QA110 正常 MainWindow 首次／重開功能與 QA112 的 125% 雙欄同屏及長 SHA 換行已通過；固定 `412ca3e5fe4f` EXE 未包含此增量；新 `a65d2b2b4fd5` RC 已通過 QA117 包內正常 Main 保存／fresh 對照及 QA121 同筆記150%重開。五旅程 PARTIAL、Native停止／真人待驗與金融資格保持。

研究時間軸新增「檢查 Paper 條件」唯讀入口：Main 對同一筆明選 ResearchTimelineEntry 背景呼叫 `ResearchTimelineService.read_evidence_baseline()` 重核原件，成功後才顯示原件身份與文字。讀取失敗或原件漂移時不顯示對話框、不換版本。現有對話框明示缺少將研究精確綁定至 generic Paper candidate/account 的建帳流程，以及驗證同日合法 mark/cash 的 producer；建立帳戶操作停用，只能另行檢視既有 Paper 狀態並返回原研究。EqualWeight 僅 benchmark，策略空倉 500K seed 僅其既存 exact account，均不構成本研究的 candidate 或資格。此入口不改原件、Journal、Paper 帳本或資格；本增量經 QA124／126 限定驗證，固定 `a65d2b2b4fd5` RC 不含。

本頁說明 UI 呈現與互動契約；操作步驟、參數、安全限制、結果判讀及排錯以操作手冊為準。工作區責任與資料流見[目前架構分冊](../01_architecture/current/application_and_workspaces.md)，Recommendation、Backtest、Portfolio 計算責任見[決策、研究與 Portfolio](../01_architecture/current/decision_research_portfolio.md)。目前產品狀態以 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md) 為準，驗收範圍依各原 QA 收據判讀。

## 跨頁責任與搜尋入口

| 查找問題 | 正文入口 | 常用搜尋詞 |
|---|---|---|
| UI 輸入、呈現、取消與拒收過期結果 | 對應工作區及[UI Contract](#ui-contract) | DTO、generation、stale result、worker |
| 保存來源如何跨頁定位與返回 | [個股研究](#workspace-stock-research)、[觀察清單](#workspace-watchlist) | source identity、source pin、result ID、run ID、saved／current |
| Recommendation、Backtest、Portfolio 的計算責任 | [決策、研究與 Portfolio](../01_architecture/current/decision_research_portfolio.md) | application service、provider、Decimal、PIT、unknown |
| 使用者現在能用什麼、尚有哪些限制 | [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md) | 固定版本、試用範圍、待辦、Gate、限制 |
| 有界驗收與原始證據 | [產品與個股研究 QA 索引](../06_qa/PRODUCT_UX_QA_INDEX.md) | feature、交付、Increment、source SHA、Native、fresh |

## 一、UI 定位

2026-09-21 候選池判讀呈現更新：首頁與每日決策的候選觸發提醒改列股票代號、指標變化原因、資料日期／品質及查看步驟；缺前次分數明示無法確認新轉強。首頁一般觸發提醒可直接前往候選池；獨立風險提示仍保留其原判讀入口。候選表以「推薦來源」的已連結／未連結／來源不一致狀態取代原始 `decision_identity` 字典，完整資料保留供原推薦與結果追溯，不改觸發規則或來源綁定。操作與排錯見完整手冊第 7.1 節。

Qt UI 不是單純顯示股票名單，而是把「資料更新、候選觀察、策略研究、推薦、持倉檢查、Agent runtime 觀測」串成可回溯的投資決策工作台。

今日總覽的「來源、研究與進階診斷」分為策略建議、導覽與來源、待辦與檢視器、系統診斷。各頁共用原 Workbench 資料。從首頁候選卡可開啟同筆策略判讀，提醒卡可直達待判讀或警告明細。策略卡比例條對應保存的規則分數百分位；檢查清單分開呈現通過、待確認、阻擋與缺件；證據窗口計數取自當日證據投影。操作見[今日總覽的來源與進階診斷](../07_guides/APPLICATION_MANUAL.md#今日總覽的來源與進階診斷)。

目前入口為：

- `ui_qt/main.py`
- `ui_qt/views/`
- `ui_qt/widgets/`

主要設計原則：

- UI 只負責呈現、輸入、互動與事件轉接。
- 核心計算、資料讀寫與策略邏輯必須在 service / domain 層。
- Recommendation、Backtest、Portfolio 之間的交接必須保留來源 metadata。
- 策略、回測、績效、持倉與金融金額計算不得在 UI 內新增裸 `float` 核心計算。
- 涉及回測或推薦訊號時，必須維持 Look-ahead bias 防線。

---


## 二、頂層 Tab

<a id="workspace-data-update"></a>
### 1. 數據更新

主要 view：

- `ui_qt/views/update_view.py`
- `ui_qt/widgets/sqlite_inspector_widget.py`

主要能力：

- 每日股價、大盤、產業、券商分點與技術指標更新；每日股價一鍵更新包含 TWSE + TPEX，TPEX timeout 以 warning 呈現且不阻斷其他資料同步。
- TWSE 每日股價若明確回報失敗，單一來源流程會在 TPEX／SQLite／技術指標之前 fail-closed；只有已驗證的官方無交易日（`no_data_skipped_dates`）才允許後續流程繼續。
- 快速更新（跳過大型合併）與安全更新（CSV + SQLite）分流；兩者預設補齊結束日前最近 10 個工作日，快速更新跳過大型合併，安全更新保留完整 CSV 合併與 SQLite 同步。
- SQLite 狀態檢查、資料表檢視、唯讀 SQL preview，以及具有日期預設（單日今天、區間本月）、完整日期欄寬、穩定排序、重複顯示欄名防護、分頁控制與 stale-result 防護的檢視器分頁。
- 更新狀態卡只在 service 回傳明確的 `ok`／`success`／`current`／`normal` 時顯示綠色「最新」；`error`、`missing`、`empty`、`unavailable` 與部分狀態查詢失敗會顯示異常，不會因描述文字含「最新」而假綠。inline 摘要也會把 `success`／`current`／`normal` 統一顯示為中文「正常」。狀態 payload 缺少資料源時會清除上一輪卡片與 inline 摘要，避免殘留數字或「0 筆」被誤讀；全域檢查也會同步刷新六個核心與三個候選來源頁面的 inline 摘要；個別來源詳情查詢失敗時只標記該來源，不污染其他卡片；全域檢查失敗時九個來源摘要會同步清除舊內容並保留共同錯誤原因。尚未執行檢查的 placeholder 不會被解析成狀態，燈號維持「未檢查」。候選來源仍標示為 research-only，不會因此進入正式評分或交易流程。
- 更新頁所有「今日」日期控件都以台灣市場日期為基準，不受桌面作業系統時區跨日影響；localized `不可用` 會落到異常燈號，避免被誤讀為單純待更新。
- 更新流程的進度由外層 coordinator 統一映射，技術指標子流程固定落在外層區間內；每日資料合併會回報檔案／讀取批次／寫入批次，若沒有新 CSV 會以結構化 no-op 狀態揭露「資料已是最新」，CSV 匯出會回報查詢總筆數與已處理筆數，單一工作生命週期內不會倒退，最終資料狀態檢查完成且通過後才顯示 100%。所有 CSV／SQLite／合併／技術指標／匯出寫入工作具互斥保護，重複啟動會提示等待，唯讀來源詳情仍可並行查詢；合併／匯出取消均保留原子目標檔，不在半個檔案內提交。
- SQLite sync 在寫入前會將日期、股票代號與股票名稱的受治理中英文欄位別名正規化為 canonical 欄位，並統一日期／四碼代號格式；只處理寫入副本，不改 raw CSV，缺必要欄位仍維持 fail-closed。
- 快速／安全一鍵更新先驗證更新前總覽；核心資料源若明確回報 `error`／`failed`／`exception`，會在任何寫入前 fail-closed 並回傳失敗資料源，避免在基線已不可讀時繼續產生部分更新。
- SQLite Inspector 啟動與刷新採明確 `mode=ro`／`PRAGMA query_only=ON`；資料庫不存在、損毀或不可讀時保留頁面並顯示「SQLite 不可用」，不建立空資料庫，也不讓主視窗因 Inspector 初始化失敗而中止。若使用 immutable fallback，頁首會明示快照可能非即時。
- UpdateService 的 overview／detail／technical coverage 狀態查詢共用同一個 query-only adapter；不論資料庫是否已存在，狀態讀取都不建構可寫 `DBManager`、不初始化 schema 或切換 WAL。
- 「全庫 OHLC 檢查」只在使用者明確點擊後執行，掃描目前 SQLite `daily_prices` 全部已存在列，按 OHLC 四欄非 NULL 狀態統計完整、部分缺欄、四欄全空筆數，各欄缺值筆數與檢查時間。這是獨立的手動全表掃描；輕量 Overview、一般狀態檢查、freshness 與排程不會觸發，不修改資料庫、不併入 freshness 或改變排程。結果不驗證數值正確性、不涵蓋不存在的股票／日期列，也不代表市場覆蓋、來源資格或歷史 PIT。
- Portfolio 的目前價格／未實現損益投影也共用 query-only adapter；缺少正式 SQLite 時只降級讀取既有 CSV，不會因打開持倉頁而建立空 `twstock.db`。
- Windows 一般 read lock 不可取得時，狀態 payload 會帶 `read_mode=immutable_fallback` 與提醒；UpdateView 以黃色「待更新」及 inline `讀取模式`／`提醒` 揭露可能只到最後已提交內容，不把快照假裝成即時讀取。
- 每日股價分頁的 TPEX 背景補齊會在頁面內顯示 `尚未啟動`／`執行中`／`完成`／`失敗` 與最後更新時間；狀態 JSON 無法建立或讀取時會顯示錯誤並記錄日誌，無法可靠追蹤時不啟動背景程序，避免按鈕已顯示執行中但沒有可查進度的假狀態。日期範圍同步若發生例外也會保留可見日誌。
- UpdateView 內容使用可垂直捲動的工作區；窄版（小於 720px）會將來源導覽移到上方、六張核心狀態卡改為雙欄、候選卡改為單欄、操作按鈕改為直列，避免固定 160px 導覽與六欄卡片把資料更新畫面壓成不可讀細條。
- 券商分點資料更新、合併、長碼解密與品質狀態呈現；SQLite `broker_flows` 唯一鍵包含 `trade_type`，可保存同日買超 / 賣超榜單。CSV 同步依完整鍵合併，保留未包含的鍵及未觀測的度量；同鍵重複時停止並回滾交易。新增或改值時記錄本機觀測與可得日期，歷史資料用途依來源資格判定。市場分析的 TAIEX 摘要支援滑鼠與鍵盤查看原資料列，大盤指數的技術細節可另開視窗。
- 「三大法人」、「信用交易」、「集保股權」與「自動排程狀態」為唯讀治理頁；前三者只讀 SQLite 筆數／最新決策日期，`MISSING` 或 0 筆代表未接線或尚未匯入，不能解讀為中性數值，也不提供誤導性的下載控制。

文件同步重點：

- 更新流程改動需同步 `docs/03_data/` 相關指南。
- SQLite、CSV capture／projection 行為改動需同步 [目前系統架構](../01_architecture/system_architecture.md) 與 [每日資料更新指南](../03_data/daily_data_update_guide.md)；若影響使用者操作，再同步[操作手冊](../07_guides/APPLICATION_MANUAL.md)。

<a id="workspace-market-exploration"></a>
### 2. 市場探索

即時看盤位於「探索與研究」子頁，與自選頁同步組別及增刪，顯示目前組別前 50 檔純自選、焦點富邦五檔與多週期分鐘圖。台美大盤另以 Yahoo 輪詢提供可能延遲的參考；一般個股標題列可按「五檔」展開行情，保存來源可明選目前盤口。更新頻率、資料時間與排錯見[即時看盤操作](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md#即時看盤)。

題材研究01固定候選新增「產業與題材」子頁，明選本機已保存manifest後顯示四類觀察卡、排行、產業鏈、題材、欄位覆蓋及成員；首頁入口接續同一頁。成員沿現有個股研究context往返，換股須回題材選取；來源版本與行情日期分開呈現，載入失敗不沿用舊成員。使用者判斷沿Journal追加修訂，原文唯讀，回訪核原SHA；資料缺件不補零。143原包不變；操作／限制見[題材研究](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md#產業與題材後繼source)。

固定研究11另補預設收合的產業鏈卡片目錄（固定10未含；Source與同版EXE／新程序限定通過）：所有原鏈各一張卡，列題材數／去重成員數與名稱序最多三項捷徑，沿原filter／成員定位。具名QObject接收槽核原snapshot identity／忙碌／關閉，換版清舊控制；漲跌僅完整覆蓋且有限Decimal顯原值，缺件不補零，不新增來源或金融公式。

2026-10-27 強勢個股排名保留各股票被選中的來源行情列日期 `行情日`，與整體 DTO `effective_date` 分開；缺少逐列日期顯示「未提供」，不推論無交易或補價。弱勢輸出 schema 不變。詳細限制與限定 QA 見[逐列行情日 QA](../06_qa/BALDR_STRONG_STOCKS_ROW_MARKET_DATE_20261027.md)。

主要 views：

- `ui_qt/views/decision_desk_view.py`（「市場總覽」唯一 Decision Desk instance）
- `ui_qt/views/market_regime_view.py`
- `ui_qt/views/taiex_history_view.py`（唯讀 TAIEX 歷史原值；由 `app_module/taiex_history_presentation.py` 有界讀取）
- `ui_qt/views/industry_theme_map_view.py`
- `ui_qt/views/strong_stocks_view.py`
- `ui_qt/views/weak_stocks_view.py`
- `ui_qt/views/strong_industries_view.py`
- `ui_qt/views/weak_industries_view.py`
- `ui_qt/views/smart_money/smart_money_flow_view.py`

子 Tab：

- 市場總覽
- 大盤指數
- 加權指數走勢（原開高低收／成交量，缺欄位退回收盤線；最多 120 個不同資料日，同次資料可切換最近 20／60／120 筆）
- 強勢個股
- 弱勢個股
- 強勢產業
- 弱勢產業
- 主力流向

主要能力：

- 市場總覽以 answer-first dashboard 顯示結論、焦點與來源可見性；Workbench「決策來源」只導向此唯一實例，不建立第二份 widget。
- 月營收、季財報項目、三大法人、信用交易、TDCC 與券商分點來源列以逐來源分行顯示品質／列數／股票數，再分開顯示觀測日、可得日、可得時間狀態、資格及警示；`historical_pit_unverified`、`observation_date_only` 等狀態使用白話，未知碼仍保留原值。月營收／季財報列若缺 `announced_date`，會顯示缺漏筆數；季財報以唯讀 aggregate 統計 cutoff 以前的 `as_of_date`／`available_date`，品質沿用資料列標記；`DEGRADED` 會明示來源品質降級，且資格保持 `research_only`，未把資料存在或 observed 標記解讀為來源接受。操作提示明示依來源核對缺漏、可得時間、授權與覆蓋，未核清前不作歷史回測或 ML。`row_count=0`／MISSING／DEGRADED 表示缺漏，不是中性分數或業務數值為零，且不參與 action、focus、Score 或品質聚合。
- 原法人CLI可明選 `twse_institutional`，並以 `seal` 旁存成功批次小時／不可覆寫版本；正常「數據更新 → 三大法人」可用目錄、雙外部SHA與代碼唯讀重開。完整原件／品質／時間通過才呈現逐日三類整數股數與時鐘；錯誤／輸入變動清除舊結果，合作取消及新程序限定驗證。批次報表列數不是股票真N，無匹配不補零；仍candidate-only／用途未接受／PIT false，連買與原狀態卡資格不提升。固定9fa包未含；[操作及缺件](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md#單獨保存-twse-法人候選)。
- Increment43新每日讀取要求原body明示股數單位與官方宣告合計，數字矛盾／證據缺件拒絕，舊原件不回填。真單日21,000報表列品質已核，原成功批次可用小時之前仍拒讀；不從單日或工程PASS推論來源用途、全股票母體或歷史／連買資格。
- Increment45已在實際可用小時後，沿同一真T86版本完成正常Main／fresh四代碼逐欄讀回及切頁返回；無HTTP／seal／apply，來源檔不變。這是候選事實檢視的真來源限定證據，授權及歷史資格仍分開，固定試用包不變。
- Increment46 原官方市場／處置頁可讀新 v3 pin 的 TWSE 英文原件，原 v2 保存語意不變；修正正向終止公文型別接線，停止與終止日期仍分開核。真名錄／處置配四股合成行情的正常Main／新程序同來源讀回通過，缺列維持unknown，原觀測不冒充今日或歷史PIT；[操作與排錯](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md#官方處置原件重讀後續開發分支)。固定試用包不變。
- 「資料更新 > 全部資料」的月營收狀態卡分開顯示已匯入期別與依該期全部資料 `available_date` 判定的目前完整 PIT 可用期別；只要同一期仍有公司尚未生效，該期就會顯示在待生效數與完整可用起始日中，不會誤標成更新失敗。
- 市場 regime 判斷。
- 「研究名單均線分布」沿每日快照條件頁已核驗的同一投影，頁內共用原來源選擇器，可查詢或明選保存名單，也可明確輸入最多 16 檔、名單與截止時間，觸發既有的研究快照建立及讀回。分布卡顯示以完整具名名單為分母的站上比例與三態檔數；股票表依代號、名稱、各條件的站上／未站上／未知或雙線站上篩選，未知不併入未站上。股票表使用整頁捲動，選股結果固定顯示於下方。完整來源稽核於明選後建立；上述不改金融方法、來源資格或正式資料。操作見[研究名單手冊](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md#每日研究條件與具名研究母體)。
- TAIEX 歷史視圖只讀目前 SQLite `market_indices` 的精確 TAIEX 觀測列，顯示原資料日、來源與缺值；開收盤方向使用台股紅漲綠跌、平盤中性。最近 20／60／120 個已有資料日只從同次 120 筆上限結果裁切，顯示實際筆數，換範圍清原選取且不重讀；品質狀態首行中文呈現，原碼留在提示。圖中央明示初始／載入／失敗／取消／來源不可用與無收盤值各自狀態，刷新及失敗不保留舊選日、提示或圖。交易觀測日不等於可得時間，來源沒有通用 `known_at`，歷史 PIT 資格及成交量單位均未建立；缺庫、重複日期或衝突收盤值不畫成零或沿用舊圖。
- 強弱勢股票與產業篩選。
- 強弱勢探索表格會在載入中、成功、空結果與失敗時顯示可見狀態；強勢個股行情讀取與篩選在受管背景 worker 執行，Qt 模型只在 GUI 執行緒更新。週期或資料來源變更會撤銷舊 generation，過期回應不覆蓋目前頁面；首次載入顯示載入中，刷新保留前次列時會明示其筆數與資料日。成功狀態保留筆數／掃描範圍並顯示來源 DTO 的 `effective_date`，切回週期快取會恢復對應 `Universe` 與快照資料日，缺日期明示「資料日未提供」，不以刷新時間補值。強勢個股原全市場清單可按代號／名稱部分文字篩選；研究快照投影目前只有代號欄，搜尋框明示只按代號。兩種模式都顯示目前列符合數與清單總數，區分未載入、空清單與零符合；搜尋不重新讀取來源、不擴大 Universe 或改寫研究快照條件。強勢個股刷新失敗會清空過期模型並顯示 `Universe: unavailable`，不保留前次筆數冒充目前資料。搜尋回歸及驗收限制見[QA](../06_qa/BALDR_STRONG_STOCKS_LOCAL_SEARCH_20261027.md)與[背景載入 QA](../06_qa/BALDR_STRONG_STOCKS_ASYNC_LOAD_20261027.md)。
- 「券商分點買賣超」提供依個股查分點及依分點查股票。摘要沿用本次分點樣本的可分類訊號，主表計數及品質依目前顯示列更新。日／週／月、來源日期、追蹤範圍與品質仍可分開查看。淨買賣超保留帶符號的整數張數，紅買超、綠賣超，同表共用零軸及尺度。分點明細的估算與未知有各自標示。操作見[分點手冊](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md#券商分點買賣超)。
- 主表按模型與字型快取有限的欄寬量測；視窗、分隔板和字型變更時合併版面更新。個股分點明細由整數張數模型提供共用尺度，縮放或捲動只繪製當下可見的列。分點追蹤在選用該分頁時查詢。
- 券商分點摘要卡與篩選列依寬度重排。窄窗的個股明細在主表下方，載入後會露出前三筆可用分點。表格版面可選「自動」、「精簡」或「完整」，數字與淨買賣超零軸條間有垂直留白。未載入、零結果與讀取失敗均有狀態提示。
- Smart Money 主表可在目前已載入範圍內按股票代號或名稱做不區分大小寫的部分比對；符合數與品質摘要隨搜尋更新，清除搜尋可還原主表列。搜尋不重新查詢、不擴大範圍，也不改本次掃描的分點摘要；若搜尋隱藏目前選取列，右側個股明細會清空並提示原因，避免保留與畫面不符的舊資料。詳[主表範圍搜尋 QA](../06_qa/BALDR_SMART_MONEY_SCOPE_SEARCH_20261027.md)。
- 券商分點主表的摘要列顯示實際資料日、交易日涵蓋、來源品質、未知市場分母與目前顯示列的估算及未知計數。日期區間、來源筆數、來源警示、前次與目前的週期範圍可由提示查看。重新整理遇到錯誤而保留資料時，摘要列標明前次結果。分點追蹤有自己的狀態列，切換分點時清除前一分點列。
- 券商 week／month／股票明細採背景查詢並具 stale-result guard；已在榜單且使用同一乾淨、無警示的觀測快照時，分點明細重用該股票已載入事件，避免重複讀取來源；未上榜或快照降級、有警示、日期／週期不符時沿用唯讀查詢。Smart Money 的 60 日 semantic batch 也會在來源版本、資料日、交易日序列及事件身份吻合時重用 dashboard 已載入的重疊事件，只讀取缺少日期；來源或股票名稱身份不確定時回退完整查詢，摘要規則與品質語意不變。選取新股票時先清除舊分點列，並在面板顯示目前股票與資料日。載入中、觀測到的空結果、來源缺漏／降級及查詢失敗各有明確狀態；失敗與新選取不保留上一檔資料，單一來源錯誤不凍結主 UI。分點欄寬依面板大小重排，一般寬度同時呈現買進、賣出與淨買賣超，窄版面可水平捲動。效能樣本與限制見[Semantic overlap QA](../06_qa/BALDR_SMART_MONEY_SEMANTIC_OVERLAP_PROFILE_20261027.md)。
- 可把觀察標的送入候選池 / Watchlist。
- 候選池在載入中、成功、空清單與失敗時都顯示可見狀態；空清單／失敗使用真正的空模型，不插入 `-` 佔位列，避免把狀態提示誤讀為候選標的。
- MainWindow 路徑的首次候選快照讀取在背景完成；頁面先顯示載入中，使用者可先切到其他工作區。讀取錯誤留在候選池頁內；較早請求的舊 generation 不覆蓋較新的清單。手動刷新及既有寫入後同步 reload 仍維持同步，不能視為所有刷新都非阻塞。
- 唯讀顯示名稱查詢在 `daily_prices` 有完整 `(證券代號, 日期)` 複合主鍵或兩欄唯一索引，且名稱欄為文字時，按請求代號取得最新非空名稱，避免載入所有歷史列；不合條件時保留舊查詢與 fallback。這只影響名稱補顯，不改候選身份或來源資格；未有正式資料／啟動延遲量測。詳[Watchlist 名稱查詢 QA](../06_qa/BALDR_WATCHLIST_DISPLAY_NAME_QUERY_20261027.md)。
- V4.2 C 線的市場焦點卡接到共用 `DecisionPresentationDTO`，顯示研究動作、證據品質、理由、風險、資料日與來源追溯；市場焦點仍是研究輸入，不直接產生正式 Advice 或買賣指令。

### 固定法人與官方資料研究

Source的題材法人v2只消費明選TPEx同日原股數，缺價格／TWD／日曆不補值。首屏白話標示僅上櫃diagnostics與上市／興櫃／未知市場未納入；部分法人合計／家數／比例標示已覆蓋成員，零覆蓋家數顯示未提供與0/N，有觀察的原零值保持。完整排行仍只取全成員覆蓋，不將partial極值混入。QA200 compile／61PASS、2個環境symlink略過／85／25-0-4／mypy1082；UI既有ignore不證強型別。201a真v2原件、202e正常Source與209a固定10同版EXE／新程序已限定通過，09未含；[操作與限制](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md#tpex法人題材診斷source-v2)。

法人長來源身份下的表格使用自然垂直下限，顯示／清除／錯誤後通知外層重新配置；不固定整頁高度、不縮刪來源／資格說明，也不改九個原整數股數。先垂直捲到表格底，再水平捲到最後欄。QA189b舊08裁切FAIL保留；Source QA190定向21、Workbench85、validator25／0／4及mypy1082，191a正常Main35948→28512逐欄可到達與重開通過，尚非新固定EXE／Native或真人接受。詳[法人表格修復](../06_qa/BALDR_THEME_DAILY_QA_20261018.md#法人表格可操作性qa189191a)。

固定法人唯讀區可明選 TWSE 與 TPEx OpenAPI 批次；身份列顯示已核市場，九個股數值仍沿原 int 投影，不猜 market、不觸發資料取得或金融重算。來源錯誤、未到可用小時、pending 或輸入換版時清除舊結果，候選與 P0 資格邊界保留。操作見[TPEx 單日指南](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md#tpex法人openapi單日版本後續開發分支)。

固定法人區的用途接受檔與 SHA 必須成對明選，沿原三參數 signal、不可變 request pin、owner worker、generation 與取消路由；只有 TPEx typed diagnostics 顯示接受 ID、SHA、時間與來源顯名。裸 True、錯市場或 scope 拒絕；無 pin 維持原 candidate 讀取，讀取不重寫來源或接受狀態，也不觸發抓取。操作見[用途接受指南](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md#tpex法人用途接受與重開後續開發分支)。

文件同步重點：

- 籌碼、分點、資料品質語意改動需同步 `docs/04_broker_branch/`。
- Regime 或 scoring 輸出語意改動需同步 `docs/02_features/SCORE_EXPLANATION.md`。

<a id="workspace-decision-workbench"></a>

後續 Source 的每日候選明選控制項位於首頁候選列下方，無須展開技術工作台；多檔先選、單檔預選，來源／日期／逐列身份改變清選擇。context 攜原 result/source/snapshot/date，返回要求原首頁身份仍相符。stale 仍不能作今日候選，但可明示讀回精確原保存結果，沿推薦頁既有 single get／身份與取消守衛，不重跑或挑 latest。個股筆記沿原 candidate Journal，缺行情或ML不補值。固定03未含；具名 Source／真來源回放／正常入口界線見[本輪 QA](../06_qa/BALDR_THEME_DAILY_QA_20261018.md#首頁真保存候選閉環qa118123)，操作見[每日決策](../07_guides/APPLICATION_MANUAL.md#8-每日決策-daily-decision-desk)。
### 2.5 決策工作台

主要 view / model：

- `ui_qt/views/workbench_view.py`
- `ui_qt/models/workbench_table_models.py`

主要能力：

- Phase 2 Unified Decision Workbench MVP shell，頂層分頁名稱為「決策工作台」。
- 總覽第一屏新增「今日行動中心」：只用既有 `WorkbenchDashboardDTO` 的資料狀態、review items、Advice DTO 與 Action Items，整理資料／市場／Advice／持倉四張行動卡與一個下一步按鈕。按鈕僅呼叫既有數據更新、Daily Decision、推薦分析或持倉管理導覽 callback；不讀 DB、不更新資料、不執行 Policy、不寫入持倉或交易。
- 首屏持倉警示及候選判讀的三句已知英文來源文案在呈現層顯繁中，包含「未套用任何動作」與「未產生買賣建議」限制；原 DTO、表格及提示保留來源文字，未知文案不猜譯。只影響首屏文字，不更改人工判讀狀態、來源資格或導覽身份。
- 主 shell 使用 `ui_qt/widgets/adaptive_workspace_stack.py`，只讓當前可見工作區貢獻尺寸提示，避免隱藏工作區的圖表／設定面板鎖死視窗最小尺寸；主視窗在窄桌面寬度會暫時收合左側導覽，但不改變 workspace、資料載入或 service 行為。
- Runtime 窄版（小於 720px）會把治理左右面板改為上下排列，並以內嵌垂直捲動保留完整診斷內容；Session context status strip 會依可用寬度截斷文字。主視窗明確窄版下限為 320px，避免 Runtime 的長路徑提示把視窗鎖在桌面尺寸。
- 第一版已從中文 read-only shell 推進到 background evidence feed / read-only Action Items 人工佇列體驗，並完成 Phase 2 read-only Operating Loop closeout：呈現 status strip、今日待判讀、背景證據流、依 severity / queue group / source 排序的只讀 Action Items、操作節奏、Evidence mode / data quality、Daily Checklist、warnings / degraded source。
- 只透過 `WorkbenchSourceService` 取得 `WorkbenchDashboardDTO`，或直接呈現呼叫端提供的 DTO；UI 不直接讀 SQLite、不讀 replay DB、不寫 DB、不啟用 scheduler。
- 主程式開啟後，Workbench 首次讀取與重新整理由受管 `TaskWorker` 在背景取得唯讀 DTO，不會在建構主視窗時同步讀資料；Research Console 只在第一次切入「研究證據」分頁時載入。SQL／artifact 讀取支援合作式取消；主視窗關閉會取消這兩項讀取並等待安全結束，舊日期／成本情境結果不會覆蓋最新請求。狀態與關閉診斷只記錄階段、耗時與 worker 數，不改 DTO、財務計算、正式資料 writer 或交易邊界。
- Workbench 的 current Decision Desk／Pre-V2／Evidence projection 以台灣市場今日為日期上限；正式來源若含 future snapshot，畫面保留 raw future date 的 warning／source gap，但不把它當成 current evidence 或完成 gate。
- 背景證據流只彙整既有 DTO / service payload：Daily Decision snapshot、Evidence Review readiness、Portfolio alerts 與可選 replay summary diagnostics；不在 UI 端重算任何 source gap、portfolio、scoring、backtest 或 lifecycle。
- 今日決策的「決策品質」五張 0–10000 流程分數卡只呈現既有計算：成功查詢但無審查紀錄顯「未提供」，DB／表不可用或查詢失敗顯「未知」，有觀測的真零顯 0；失敗時清舊卡，來源診斷保留。這些不是報酬率或模型信心。
- 決策品質按日期與覆盤類型篩出原覆盤後，項目表與待處理／已覆盤／已略過計數只包含這些覆盤 `review_id` 的原項目；明填 Portfolio ID 時再依原覆盤 `metadata_json.portfolio_id` 精確限縮，舊紀錄缺身份不猜。無符合覆盤時不顯示其他範圍的全域項目。流程分數的既有計算及原始證據不變。
- 決策品質項目表只對既有八種項目類型、三級嚴重度與三種狀態顯示中文；hover 可讀原碼，明細同時列中文與原碼。新／未知碼直接保留原文，空值顯「未知」；`source_type` 仍保留原來源字串，篩選及 DTO 原碼不變。
- 決策品質「最低分數」只接受留空或 0–10000 的整數；非法輸入不呼叫唯讀來源，欄位與結果區明示錯誤，清除上次卡片／表格／詳情且拒絕遲到的舊請求結果。修正後重新整理才顯示新結果；此驗證只防止 UI 錯誤與舊資料誤認，不更動門檻作用範圍或原分數計算。
- 決策品質篩選左欄（M103）設有內部捲動與固定的「重新整理」按鈕。產品範圍採整體覆盤分數契約：股票代號只篩下方項目列，分數卡仍顯示所選覆盤範圍最新整體分數，不解讀為單股分數；最低分數比較篩選後最新覆盤的整體決策品質分數，未達時只清空項目列，分數卡保留原值。門檻不是逐項分數，也不會重算原分數或改變 reader。
- 決策品質窄欄版面（M105）：左側標籤在欄寬不足時換到輸入欄上方，日期、股票、Portfolio ID、項目、嚴重度、狀態與最低分數的控制右界留在內層視口；保留左欄垂直捲動與固定刷新。右側原分數卡、表格及金融語義不變。
- 證據覆盤「資料缺口」（M106）在原表上方以 2×2 分布條呈現服務已回報、且與已載入列數一致的 observed／degraded／missing／其他品質代碼筆數。每類保留精確數字，其他代碼保留原碼；成功空集合才是真 0，診斷、缺計數或計數矛盾均顯未知。刷新及失敗清除前次卡、表與選列詳情。條長只描述本次載入的資料狀態，不代表投資績效、來源資格或正式缺口統計；原 service、DTO、金融計算、PIT 與來源身份不變。
- 大盤指數「檢測市場狀態」在受管背景工作讀取原 Regime service；進行中停用按鈕、顯示載入並清舊分類／技術值／策略文字，完成或錯誤才恢復按鈕。既有 Regime history 的轉移與 CAS 衝突仍由原 service 決定，錯誤明示而不套用舊結論；關窗會等待受管工作自然結束，合作式取消不代表既有 history 寫入回滾。
- 大盤指數市場結論層與來源條件層在視窗寬度低於 820 個 Qt logical px 時改為上下排列，先顯示結論、再以完整寬度呈現來源條件；寬版維持左右 3:2。縮窄／放寬只調整版面，不改條件、文字、資料來源或 Regime 判斷；限定 offscreen 版面 QA 見[市況總覽窄版響應式版面](../06_qa/BALDR_MARKET_REGIME_RESPONSIVE_LAYOUT_20261027.md)。
- 覆盤歷史結果另帶只讀來源可用性：成功查詢的空集合可顯計數 0，缺 DB／表或錯誤顯未知並清舊卡；已知週報／排程條件碼在細節顯中文及原碼。`production_scheduler_allowed` 的卡片稱「允許正式排程」，不稱排程已啟用或已執行。
- 覆盤歷史選列詳情提供報告 SHA-256；只有歷史 ID、hash、期間能重新核對且 projection 已設定時，才可開啟 Owner 覆核。覆核表單要求操作者自我聲明姓名／識別、Owner 角色、理由與二次確認；服務只 append 至獨立 projection、阻擋同週期覆寫，且 `formal_credit_authorized=false`。此紀錄不代表登入身分驗證、來源接受、Gate／ML credit 或 scheduler approval。
- 只讀 Action Items 只列人工待處理事項；每列必須帶 `severity`、`queue_group`、`source_label`、`source_trace`、`degraded_reason`、`sort_rank` 與 `drilldown_target`，且 `write_intent=false`。Qt model 只顯示 DTO payload，drill-down target 必須對齊舊頁導向（Daily Decision、Evidence Review、Portfolio），Workbench 不建立 action item repository、不 append DB、不自動標記完成。
- Read-only Operating Loop 只從 `WorkbenchDashboardDTO.operating_loop_steps` 顯示 daily first-look、manual queue、weekly review history、multi-day dry-run、manual review note 與 scheduler gate；每列必須帶 `source_trace`、`linked_item_ids`、`drilldown_target`、`guidance` 與 `write_intent=false`。Qt model 不標記完成、不寫 DB、不補 Phase 0 時間 gate。
- 若週期紀錄位於隔離 working-copy DB，Workbench 只會讀取 owner 明確提供的 `approved-weekly-history-projection.v1` 路徑，絕不掃描暫存目錄或合併 DB；projection 固定 `formal_credit_authorized=false`，僅顯示已具名核准的 weekly Gate 計數，不構成 formal clock credit、scheduler、交易或任何下游資格。
- Evidence Feed、Action Items 與 Operating Loop 空狀態必須說明「目前沒有 DTO rows」不等於 gate passed 或 actionable 建議；degraded 狀態只提醒人工覆盤資料不完整，不補值、不觸發 replay / scheduler / lifecycle。
- Advice 區以 `WAITING_FOR_ADVICE_DTO`、`NO_ELIGIBLE_ADVICE`、`ADVICE_DTO_ERROR` 分別呈現尚未載入、已載入但無合格建議、與 DTO 損毀／安全拒絕；來源降級但仍有有效 recommendation 時仍渲染表格與 warning，不得誤標為 DTO error。
- V4.2 C 線把決策工作台、Daily Decision／市場總覽、產業探索、觀察清單與持倉覆盤標成單一路徑：`市場總覽 → 產業／市場探索 → 關鍵股研究 → 觀察清單 → 持倉覆盤`。Workbench 提供市場、產業、觀察清單與持倉導覽；關鍵股研究則由市場焦點、觀察清單或持倉列選取個股後，透過 `ResearchStockContextDTO` 開啟個股研究報告。
- 後續 Source 候選的 Paper 健康區提供明選列導覽：「在模擬帳持倉健康查看此部位」。Workbench 只把已驗證的完整 `PositionHealthReadModel` 與唯一 `position_id` 傳給 Main；Main 先請 Portfolio 排入下一輪 refresh，接受後才切頁。Portfolio 自己呼叫 `read_latest`，只在完整 read model 與唯一部位列仍相同時切到 Paper 帳並定位；變更、缺件、失敗、取消、過期或關閉都保留既有帳本選擇，不回退到手動或聲明持倉的同股票列。一般持倉入口仍維持單純工作區導覽；左側可切回決策工作台，切頁本身不代表重新核驗。評估日、observed_at、available_at 不等於行情估值日，此功能也不重開歷史 saved receipt／snapshot。未納入固定03，正常 Source Main／新程序的控制資料往返與1280可視列已驗，真實 Paper 原件旅程尚未驗，不能據此宣稱 Paper 自然成熟、金融資格或真人接受；操作見[觀察清單與持倉手冊](../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md)。
- 市場焦點、觀察清單分析、Advice、持倉詳情與個股報告共用 `DecisionPresentationService`／`DecisionPresentationDTO` adapter；所有畫面分開呈現排名分數、校準機率、成本後獲利機率、動作適合度、證據狀態／信心、樣本數、適用期間、理由、風險、失效條件、權重差距、決策日、資料日與來源追溯。Advice 的 `cost_basis_bp` 顯示為「成本假設：… bp」，持倉平均成本才顯示「成本基準：TWD …」；兩者缺值各自顯示未知，不把 bp 當金額。排名只作排序，不能推導任何機率；缺值固定顯示未知／研究中並 fail-closed。
- 觀察清單以研究／等待與買進候選的既有來源理由、風險、失效條件為主；持倉則將既有 condition monitor 的 valid／warning／invalid 映射為持有／減碼候選／退出候選，並揭露 target／current／gap 權重與成本基準。這些都是唯讀判讀與候選分類，不是自動下單、調倉或平倉。
- 相關決策頁面均補上 status、decision/data-as-of date、source trace 與可返回來源的 context；研究報告沒有來源時隱藏返回控制，避免製造虛假導覽。表格採單列選取、禁止編輯、StrongFocus、Tab 導覽、交替列色與窄版捲動；完整證據移至可選列的詳情區，避免主表塞入低價值長文。
- 共用 adapter 對不支援的 Advice DTO 或非法 bp／機率欄位拒絕適配，不把 ranking score 轉成 probability，也不由 UI 補算權重差距或核心金融數值；契約測試涵蓋欄位分離、字串 bp 正規化與缺值狀態。
- Optional Historical Replay JSON summary 只作 simulated evidence input；若 DTO 帶 replay summary，data quality 區塊必須揭露 `simulated_scheduler`、source gap、payload gap、outcome maturity、benchmark coverage、missing industry benchmark 與 pending future-data。
- Workbench `Evidence` 子頁已由 placeholder 替換為唯讀 `ResearchConsoleView`：三區依序顯示固定 fail-closed Safety Boundary、Development Dataset V0 / Rule baseline / ML challenger / E2E frozen projection，以及 EV1–EV5、P0-13、獨立 Broker lane、P0 Data Source Control Center 與 Artifact Inspector。Control Center 固定保留 13 個 P0 source，顯示 contract、machine/audit、人工 decision、blockers 與 downstream eligibility；沒有 audit artifact 時明示 `contract_only`／`Not supplied`，不把缺資料誤顯示為 ready。資料只來自 `ResearchConsoleSourceService` 的 injected mapping 或顯式 sanitized JSON path；缺 artifact / 欄位顯示 Missing / Unknown，不補零、不讀 DB、不重算 domain logic。
- Research Console 不提供 Apply、Promote、Retrain、Blend、Accept Source 或 Trade；development / candidate / provisional / degraded / fixture / replay 以文字狀態與顏色共同區分，不能解讀為 formal OOS、forward evidence、source accepted 或 production ready。
- Research Console 頂端先顯示中文結論（Rule 使用中、ML 未參與、正式輸入缺漏或投影過期），載入狀態與「重新載入唯讀 projection」緊鄰並列；原始 machine token 與技術診斷預設收合，按「顯示技術診斷」才展開。唯讀投影重讀控制採自然寬度，不獨佔內容列；這只改變閱讀次序，不改任何 gate。

防線：

- 不重算 scoring、recommendation、portfolio、backtest 或 lifecycle。
- 不產生買賣建議、不下單、不套用 lifecycle action。
- Phase 0 weekly history 與 multi-day dry-run 只顯示具名 owner-approved projection 提供的 readiness；計數會隨來源變更，本文件不固定保存 `3/3 ready` 等即時數值。`formal_credit_authorized=false` 時，read-only readiness 不構成 Formal evidence credit 或 production scheduler approval；pending sidecar 週期仍須 owner/reviewer 審核，不能用 fixture、手動改表或 replay 取代。最新狀態以 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md) 與具名 QA 為準。

### Gate 1 Advice（決策工作台）

決策工作台在 DTO 已提供 Advice 時，會顯示 mode、decision / data-as-of date、action、理由、資料品質、可成交性、source trace，以及 Portfolio 的 target/current/gap。畫面是唯讀：不會建立委託、寫入資料庫、套用 lifecycle 或重算 scoring / portfolio / backtest。

- Advice 是否提供不由 promoted 狀態或 Professional／Guided 模式決定；candidate 與未升格策略仍可輸出人工 Advice，生命週期／作者契約限制以警示呈現。來源資格、資料品質、日期及身份核驗仍能拒絕或降級。
- 選取與每日候選 exact result、股票、決策日、資料日及 snapshot ID 一致的 Advice 列時，Workbench 唯讀載入同一筆人工研究狀態；讀取中或失敗不會自動新增決定，明確寫入按鈕才會 append-only 保存。按保存／重新讀取後，狀態區先即時顯示處理中，再顯示精確讀回結果；處理中不代表成功。可用「設定下次檢視」選擇台北時間，並在同一候選讀回核對；identity 失配或資料過期時不寫入。
- Advice 詳情按先核對每日來源／原始結果、再讀判讀理由與限制、作者選填說明，最後記錄研究決定排序；若無法核對同筆但今日來源仍可讀，提供明示非同筆核對的今日總覽來源導覽；無來源或 stale 時保留限制提示，不自動換選結果。完整判讀依內容展開，由 Workbench 外層頁面承載捲動，避免內外兩層捲軸。展開詳情以不同色彩與卡片層級標出本筆身份、判讀限制、逐股來源及作者選填說明；內容仍為唯讀原值。精確同筆時可直達每日「來源與排除」；有保存 result ID 時可用詳情中的文字連結打開「研究紀錄與覆盤」，以該 ID 搜尋既有歷史。連結只導覽與篩選，不代表找到已保存的研究動作，也不會把歷史紀錄補回 Advice。
- `NO_NEW_POSITION`、`RESEARCH`、`AVOID` 是資料、風險、可成交性或策略狀態不符合時的正常安全輸出，不表示系統故障。
- 平衡限制為最低現金 `2000 bp`、最多 8 檔、單檔上限 `1500 bp`；UI 只呈現 contract 結果。
- 首屏「今日策略建議」以獨立小卡呈現正式 Advice 與未升格策略候選，保留來源順序；卡片摘要列出標的、動作、信心、主要理由、策略限制、風險、資料品質與可成交性，點卡可展開完整判讀及人工研究記錄。策略版本狀態與證據限制以文字呈現，使用者自行判斷及手動記錄，系統不會下單。可選配置研究列仍以表格呈現，視窗變窄時會收合次要欄位。
- Advice 不保證報酬、不是 broker 指令，且不解除 weekly evidence、production scheduler 或其他產品 Gate。

<a id="workspace-backtest-research-lab"></a>
### 3. 策略回測

主要 views：

- `ui_qt/views/backtest_view.py`
- `ui_qt/views/backtest/config_panel.py`
- `ui_qt/views/backtest/result_panel.py`
- `ui_qt/widgets/fast_chart_widget.py`

主要能力：

- 單股回測、候選池批次回測、推薦組合回放。
- 批次回測的逐股 CAGR、Sharpe、最大回撤及勝率沿版本化單股指標契約逐欄投影不可用狀態；統計只取有效樣本，CAGR／MDD 中位數 `n=0` 顯「未知」，有觀測真零仍顯零。舊版缺契約結果沿原值，不追溯授來源資格。
- Strategy registry / preset / promotion 整合。
- Walk-forward、baseline comparison、overfitting risk、validation status。
- Fixed / quantile threshold mode UI 控制與無交易診斷。
- 結果保存已接入 Research Run Registry；Research Lab 內新增 Registry 比較子頁，可篩選、分頁、多選 2 至 5 個非推薦回放 run，顯示 comparability、參數差異、normalized equity、metrics、Regime 與保存 benchmark。首次顯示及手動刷新在背景載入，類型／策略／標籤只重新篩選目前已載入快照，狀態列顯示載入／更新狀態、總數與符合數；讀取失敗保留上一份清單，錯誤詳情可由狀態提示查看。推薦回放不由通用 metadata 比較授績效資格；選到推薦回放時停用「比較選中」，由兩筆 exact run 的完整期間診斷分列來源、日曆、幣別、成本與原觀測，缺件維持阻擋。推薦回放另要求完整 DTO 才能新存為 marked Registry run；單選可走 strict reader 開啟保存的 DTO 與已驗證 child，不重新執行，也不進 legacy portfolio history dropdown。舊 markerless Registry run 明示完整 DTO unavailable；marked DTO 沒有 canonical child 時，若保存 snapshots 有推薦列則保留並標明 child 不可用；snapshots 為空則顯示沒有推薦 snapshots、canonical child 不可用。損毀或錯誤 hash 不顯示 partial 結果。Registry-based Promote Gate 已接入 service 層，且 Month 6 起需通過 lifecycle gate；策略版本 JSON 與 Registry 回填具補償與 reconciliation 防線。
- 多選 run 時，清單下方即時顯示 A–E 與 run 名稱、類型、策略及短 ID 的順序預覽；順序沿用比較結果的 run 順序，完整身份可由提示文字核對。選取改變後會標示下方仍保留的上一組比較身份；清除選取會清掉目前選取預覽，並保留該提醒直到下一次比較成功或載入失敗清除舊結果身份。載入失敗會清空比較表並標示沒有新結果。它只標示既有選取，不載入或改寫研究結果。
- 後續開發來源可在同一 Registry 恰選兩個原 `1.0.0` 基本策略，按「對照兩個基本策略」只讀並列同條件、同實際期間的原保存版本化摘要，逐側開原 run 明細並返回同一對選取；缺來源、成本或實際期間條件時不顯示並列值。通用「保存條件相同」標籤不授歷史績效／PIT資格；一般單股比較在成本或期間不符時清除數值區。此子旅程尚未納入固定 `ec5c95733608` 試用包，也未完成來源／成本權威及完整雙策略績效。
- 規格化 Excel 報告匯出：單股、批次及組合回放結果的背景原子匯出，缺值自動標記 N/A。
- Fast chart renderer：權益曲線、回撤曲線、報酬分佈、持有天數。
- M92 在隔離合成 Legacy run 的正常 Main／真 Windows DPI144 補驗上述後三種 canvas：A 的三圖可見，切 B 後仍可用的回撤圖更新，缺交易的兩圖清舊並顯各自缺件提示。M93 只修 Fast chart 回撤圖的 Y 軸文字：小幅值按刻度間距保留足以區分的小數、附 `%`、顯示真零不作 `-0`；權益圖整數刻度與原圖 payload、範圍及計算不變。收據與前後圖見[實作收尾](../06_qa/BALDR_OPUS_UX_IMPLEMENTATION_CLOSEOUT_20261023.md)；固定 EXE 與正式來源尚未驗收。
- 「找已保存結果」明選並成功開啟原 Registry run 後，自動收起查找區，使原績效圖卡在結果首屏可見；重新展開保留原選列。來源讀取或結果呈現失敗時保持展開，不改保存資料或 reader 資格。100% Windows 正常 Main 的隔離合成單股 run 已驗此路徑；真 125%／150% OS DPI 與正式來源尚未驗。
- 進入 Research Lab「證據覆盤」結果分頁時收合回測設定欄，使 1280×760 的決策品質五張卡在首屏完整可見；原「展開左側設定」仍可返回編輯，其他結果分頁不自動收合。正常 Main 的 Workbench 導覽、三種合成決策品質狀態與前後畫面已核，未改證據讀取或回測設定。
- 策略回測日期欄與 Research Lab 證據覆盤日期篩選採受控日曆 popup；回測日期開啟時定位今天，未設定的 evidence 日期篩選也定位今天，不落到 sentinel 年份。
- Research Lab「證據覆盤 > 排程狀態」會分開顯示 freshness warnings、pipeline warning 與 advisory 的 occurrences / unique types、pipeline overall status、推薦結果 research-only write 與 production evidence / trading write risk；pipeline degraded 時不會只因 exit code 0 顯示為 passed，`ready_with_advisories` 也不會被誤標 degraded。
- 排程狀態的前瞻結果（M107）在原卡旁列各期限 ready／pending／missing 原計數及各期限內比例；數字期限依數值排序，其他原標籤照原文，最多六列，其餘仍可在原明細查閱。三欄齊備的 0／0／0 為真零且不畫比例，缺欄、非整數與負值為未知，不補零；刷新及來源未知清舊，最後可信狀態保留時醒目標 STALE。此圖只描述本次有界 health 摘要的成熟狀態，不代表全歷史、報酬、勝率、交易訊號、來源資格或正式排程成功；原 producer、DTO、read service 與金融契約不變。
- Research Lab「覆盤歷史」dashboard 採 query-only history repository；缺少 history DB／table 時顯示明確唯讀診斷與建立指引，不會因打開畫面而初始化空 schema。表格在週期後直接列原始保存時間，明選後詳情仍分列時間、週期與 Record ID；時間缺件顯示「未提供」，不推算時區或以週期日期代替。
- 覆盤歷史沿原日期篩選、`period_end DESC, period_start DESC, review_id ASC` 的只讀 keyset cursor 每頁最多展示 50 筆，額外只讀一筆判斷是否有更舊頁；上一頁／下一頁與本頁索引可見，改日期清除舊頁，卡片只統計本頁。來源不可用時顯示範圍未知，不推算總筆數。表格已知覆盤／排程條件碼顯中文，tooltip 保留原碼；未知碼原文。
- 參數最佳化沿同份單股回測已簽指標契約投影逐欄有效性：真零保留、不可用值留空並附狀態；原回測錯誤、契約失效或目標指標不可用的組合不進排名。舊無契約結果維持相容排序但標未驗證，Top-N 有效樣本不包含它；表格重排後依畫面排名核對選取參數。原報酬公式及策略／來源資格不變。
- Legacy 回測保存清單與圖表來源沿原 `BacktestRunRepository` 使用 `COALESCE(created_at,'') DESC, run_id DESC` 的只讀 keyset cursor；清單每頁 100 筆可前後翻，圖表下拉每批追加 50 筆。兩處多讀一筆判斷是否尚有較舊結果，明示本頁／已載入筆數，不推精確總數。換清單頁清選取但保留 run ID 操作身份；圖表追加保留已選來源與原碼提示，失敗可重試；NULL 保存時間顯未提供。與版本化 Registry 歷史來源及資格分開。
- 覆盤歷史六卡在 View 可用寬度至少 1050 px 時單列呈現，較窄時保留三欄兩列；資料範圍、表格原五列最小高度、明選詳情及外層捲動不變。正常 Main 1280×760 首屏可完整看到三列，而非由卡片佔用兩行後只剩約一列。
- Legacy 保存圖表切換 run 時，先清除前一來源的四圖及延遲繪圖；所選 run 的權益／回撤／交易報酬／持有天數逐圖載入，有資料才呈圖，缺件或不可讀只顯該圖資料不可用，不沿用上一筆。圖表初始化後即移除「首次開啟才載入」佔位文字。這只是現有保存資料的展示守衛，不重判績效或來源資格。
- 圖表候選刷新時，原選 run 若在首 50 筆之外，先向原 repository 核對仍存在，再暫列精確 run ID 並保留選取；後續批次碰到該 ID 不重複加入。已刪或核對失敗則清選取與舊圖，避免下拉選單未選、來源標籤卻指向舊 run。範圍數字仍只是當前已載入候選，不是資料庫精確總數。
- Research Lab 的 Paper 保存快照查找可選擇外部 artifacts root，沿用 Research Lab 策略版本來源，並要求明示策略、版本、帳戶命名空間與含時區截止時間，再列出最多 200 筆候選供使用者選取讀回；截斷時會明示。未設定或無效的 root 只停用 Paper 查找；不自動選取候選、不建立／更新資料。候選清單本身尚未核對；即使 exact 讀回成功，也不代表底層來源可得性或績效資格已驗證。關閉工作區時取消未完成查找並拒收過期回覆。

### 策略研究、保存版本與歷史卡

原P07新增「四均線多頭排列（研究）」1.0.0，固定四期、不套分數門檻；診斷顯示可判讀／不可判讀列及進出場意圖。執行、保存、查原規則／結果、返回與fresh沿正常單股入口，保存前後排列與10個來源SHA；缺件不回退舊Score診斷。原撮合／精度／來源與研究禁止晉升守衛保留；批次與參數研究未驗。操作見[四均線指南](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#四均線多頭排列研究)，實際平台範圍依[119 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment119-ma-alignment)。

後續 source 分支可在原策略回測清單加入「W 底頸線突破（研究）」1.0.0，參數為第二谷確認後等待 5／10／20 觀測列，預設 20；原規則、執行／保存、歷史與保存版本來源／結果、切頁返回與 fresh 沿原入口。摘要顯示可判讀／不可判讀及進出場意圖；已知 schema 缺件明示不可用，不回退為 50 分或布林 band；暖機、缺行情和失效重啟均不可判讀。保存前改畫面參數仍保存當次凍結 request；錯 identity／股票／期間／本金／成本／params 拒絕，requested 與實際窗分列，收尾取消不發布完整來源。研究不可正式晉升，原金融與來源守衛保持。操作見[W 底指南](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#w底頸線突破研究後續開發分支)。固定 0f644faa 預覽未含此增量；批次／參數研究／Walk-forward 與 Native／EXE 未驗。

後續 source 分支也可在原策略選單加入「布林基礎突破（研究）」1.0.0，僅顯示突破確認 1／2／3 交易列；原規則、執行／保存、歷史規則與結果、保存版本來源及返回沿原入口。摘要顯示可用／不可用觀測與進出場意圖日數，不套分數門檻；進場意圖、實際成交及完成配對分開。研究版阻止正式晉升；close／加碼／ATR 等未核設定明確拒絕，不暗自忽略。操作見[布林基礎指南](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#布林基礎突破研究後續開發分支)。正常 Main／fresh 的限定證據與操作見[布林基礎指南](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#布林基礎突破研究後續開發分支)；固定 0f644faa 預覽未含此增量，其他模式未驗。

已保存策略版本區可手動刷新、翻頁、明選後查看原規則或開原結果；保存版號與來源執行版號分列。缺件／metadata-only 不開啟；取消、換選、新研究及關閉拒收過期結果。沒有新增 promotion、執行舊版本或調參動作；保存狀態不代表資格。操作見[保存版本指南](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#已保存策略版本與來源研究後續開發分支)。Main／fresh 的限定證據、空清單與舊版排錯見[保存版本指南](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#已保存策略版本與來源研究後續開發分支)；固定 0f644faa 預覽未含此增量。

PF 摘要顯示有限無量綱值或具體不可用原因，None 不再中斷格式化；批次／最佳化表附狀態與語意，舊比較不把未版本化值當有效 PF。固定 9fa EXE 尚待窄版修補；QA262 正常 Main／fresh 成功不等於新 EXE 交付。操作見[PF 指南](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#獲利因子的可用性與舊結果)。

單股歷史卡區分新宣告版本與舊未版本化結果。新卡逐欄綁定所選 metadata、原指標與摘要，顯示原實際期間、單位及已完成配對；不以 0 推論勝率、平均或無期間 CAGR。長小數只在畫面標「約」縮短，完整保存 Decimal 留在提示，極小非零不顯成零；原 ratio、Sharpe 與倍數單位保持。qualification 維持 unknown，comparability 未評估；不是完整雙策略績效或原精度升級。查找、開啟結果、換頁返回與新程序沿同一 run。操作見[歷史指標指南](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#新單股保存結果的歷史指標後續開發分支)。固定第一版不改版。

### 單股結果語意與 1366px 版面

Increment71 將策略回測視窗整理為 1366px 下左設定、右結果；三種歷史／版本／Paper 查找預設收合並互斥展開，摘要文字可在自身區域捲動。固定 ec5c95733608 包不變，後續交付須看[Increment71 原 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment71真人試用回報的四流程可用性修正)與候選收據。

單股 next-open 結果不跳過未成交日的收盤估值／取消；預存 MACD 重用提供計分器正式別名，已有值可用，缺值與暖機維持未知。正常真 2317 低本金與有買入的高本金結果已保存並在新程序按原 run 讀回，舊結果不改寫。完成交易數是進出場配對，零配對顯示「尚無已完成交易」；即時結果分列原成交與期末持股，缺值為未提供，歷史頁不由空配對表推論零成交。缺分數／門檻不推論原因，未平倉估值不當已實現損益。固定 9fa EXE 正常保存／歷史返回／fresh 已驗，計算及保存格式不變。來源、成本與 PIT 資格不由本修復授予；詳[Increment36 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment36v1單股回測未成交日的金融正確性)及[Increment37 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment37v1回測零完成配對的正確判讀)。

回測防線：

- 回測訊號只能使用決策當下可取得的資料。
- `next_open` / `close` 撮合假設必須透過 metadata 或 warning 呈現。
- Quantile 模式的門檻需由策略執行器輸出，不應在 UI 或 service 端用完整期間重算。

文件同步重點：

- 回測邏輯變更需同步 `docs/02_features/BACKTEST_LAB_FEATURES.md`。
- 策略參數與門檻語意變更需同步 `docs/02_features/STRATEGY_DESIGN_SPECIFICATION.md`。

<a id="workspace-recommendation"></a>
### 4. 推薦分析

綜合選股預設顯示「每日推薦」。頁面在背景讀取已保存的排程名單，以表格上方的摘要列呈現狀態、決策日、行情日、入選數、掃描範圍及來源限制，窄視窗會自動換行。較早的已核對結果標為「前次成功名單」，今日狀態或排程失敗原因另列一行。自訂條件與 Profile 操作分別由「自訂篩選」及「策略研究」開啟。

主要 view：

- `ui_qt/views/recommendation_view.py`

主要能力：

- Profile / mode / strategy config 推薦。
- Why / WhyNot / Explain panel。
- 推薦列上方來源摘要固定顯示結論、限制與下一步；展開後不重貼摘要，改以分段標題及逐欄項目呈現公司分類、產業指數觀察、同次市場來源、時間／範圍、雜湊與警告。unknown 與 PIT 限制保留明確文字，色彩只作掃讀輔助。
- Explain 的圖形理由會顯示 rolling detector 已確認的型態名稱、方向與距確認日；若只有方向訊號而沒有型態名稱，會顯示保守的 generic 圖形訊號，不從分數臆測具體型態。
- Regime snapshot 與推薦 metadata 保存。
- 推薦結果保存與 round-trip 載入。
- 一鍵送策略回測。
- 送 Research Lab 批次回測。
- 推薦結果表的單股研究按鈕、雙擊與右鍵入口會建立 `ResearchStockContextDTO`，帶入股票、決策日、資料日、結果 ID、Profile 與來源 workspace；市場探索頁的共用 context strip 可顯示這些欄位並返回來源清單。
- 「官方市場與技術條件研究」是使用既有保存來源的獨立子頁，不執行推薦評分；支援技術、四均線、KDJ、波動率條件群與官方市場／處置外層條件，明示 AND／OR、未知政策、全域排序及每頁最多 256 列。資料缺件或可得時間未知時保留未知／來源限制，不推成 Advice、歷史 PIT 或交易資格。操作見 [APPLICATION_MANUAL §6.7](../07_guides/APPLICATION_MANUAL.md#67-官方市場與技術條件研究)。
- 保存母體的選版、篩選、翻頁及返回讀取沿受管背景 worker 執行合作式取消；取消保留最後已核結果，晚到結果不覆蓋新請求。已開始的檔案讀取會安全排空後收尾；等待狀態結束再重試，不強制終止執行緒。此接線不新增操作參數；千檔效能、完整 Main／原來源／同版 EXE 與真人驗收仍依具名 QA 分別判讀。
- 建立候選池 / Watchlist。
- Fixed / quantile 門檻模式與 eligible universe 橫斷面百分位排名。
- 可選月營收 YoY 最低值與 PE 最高值篩選；啟用時只讀 `available_date <= decision_date` 的 PIT 基本面版本，無法標準化決策日期、缺 PE／去年同期營收或不符門檻者寫入 screening matrix 的 `skipped` 原因，不補零也不讀未來資料。
- 目前推薦 Excel 報告匯出：包含今日配置、Regime 狀態與股票名單的背景原子匯出。

推薦防線：

- Quantile / percentile 推薦必須先固定當日 eligible universe。
- 母體不足時應拒絕降級並顯示可理解錯誤。
- 排序需穩定化，避免相同分數因輸入順序造成結果不可重現。

### 價格選股、來源回訪與結果篩選

Increment118把正常Main價格結果的已核驗stock／selection直接交給既有個股工作區，以獨立來源頁展示保存價量與原五規則；一般報告與H20頁留在另一容器，不把舊四股報告當成目前選股內容。原來源返回、比較籃及bookmark schema沿用，Main以外宿主保持原dialog；值只作展示投影，不補資料、重算指標或升格來源用途。操作見[同源個股研究](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#官方條件與價格研究)，實際接受範圍見[QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment118-price-stock-workspace)。

固定 ec5c95733608 本機候選將每日研究長頁拆成預設「價格選股」及每日快照／兩個進階母體子頁。價格選股保留原 catalog、嚴格來源核驗、query、比較、收藏及返回契約；首屏顯示資料日、母體、處理數和不可選原因，原路徑／SHA 可展開。單股回測同 run 摘要並列完成配對、成交、明細及期末持股；歷史缺欄維持未知。四股漲跌方向只在隔離試用價庫中，從同股同日、同收盤與同價差的正式唯讀列精確補接；舊包和正式資料不變，不授歷史 PIT 或完整績效。固定入口為 output/trial/Baldr-Daily-Research-66/Launch-Baldr.cmd；同目錄指南與已知問題列出四股及原技術來源路徑限制。受改 source 測試與 UI 共同防線、正常來源／同版 EXE Native Main 與新程序的限定旅程、真人試用及未接受範圍見[Increment66 原 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment66日常研究修正版候選依原計畫04)。

成功載入／套用後，價格選股收合條件表並將它移到結果區；表格上方保留修改條件、符合數、翻頁、逐股比較與收藏入口，完整分母／排除原因可展開。錯誤或取消保留原已核結果，翻頁、來源返回與收藏重開不套新的自動捲動；操作見[價格選股指南](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#官方條件與價格研究)及[Increment70 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment70價格選股載入後顯示結果)。

Increment71 價格結果列雙擊維持原保存來源的獨立研究視窗，不導向個股研究主頁；「顯示此來源全部股票」重設本頁篩選，摘要分列已處理與目前條件符合數。逐股比較須選取兩筆同來源資料，單筆選取可建立研究收藏；該收藏的保存來源及精確重開見[觀察清單](#workspace-watchlist)，個股研究身份與返回契約見[個股研究](#workspace-stock-research)。固定 ec5c95733608 包不變，是否交付新版以[Increment71 原 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment71真人試用回報的四流程可用性修正)與候選收據為準。

第一版價格研究窄結果區將每日研究頁的價格條件、規則篩選與比較操作直向排列；價格區和表格受可視寬度限制，不再依賴外層隱藏水平捲軸才能選股。保留原 widget／輸入／query／bookmark 及來源資格，獨立視圖仍沿原高度配置。固定候選 1024px 的套用、比較、個股返回、收藏、新程序 exact 重開已限定驗證，其他尺寸與真人未全驗；詳[Increment35 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment35v1價格條件在窄結果區可操作)。

文件同步重點：

- 推薦分數與百分位語意需同步 `docs/02_features/SCORE_EXPLANATION.md`。
- 推薦策略 contract 需同步 `docs/02_features/STRATEGY_DESIGN_SPECIFICATION.md`。

<a id="workspace-watchlist"></a>
### 5. 觀察清單

主要 view：

- `ui_qt/views/watchlist_view.py`

主要能力：

- 候選池 / watchlist 管理。
- 可依目前已載入候選列的股票代號或名稱做本機部分搜尋，顯示符合候選列數；不重讀來源，同股不同來源列仍分開計數。
- 從 Market Watch、Recommendation、Backtest 取得候選標的。
- 支援後續送入 Backtest / Research workflow。
- 觀察清單單股下鑽會只讀保存結果 metadata 取得來源 ID／資料日／Profile，無保存結果時保留明確缺漏，不重新計算推薦或猜測來源。
- 支援官方市場與技術條件研究的專用收藏列；儲存原來源、查詢、頁面、選取與比較狀態，從列按「查看選中個股研究報告」或雙擊會沿固定來源重新核驗後重開，失配時不改讀最新來源。
- 選取標的時以共用呈現契約顯示既有保存的排名分數、排名百分位／方法、樣本數與理由；校準機率沒有合格來源時固定顯示研究中／不可用，不補值。
- `saved` 只代表有保存的研究結果，動作適合度仍為研究；`not_in_result` 不解讀為看空，也不轉成 0 分。

Increment71 可將價格選股的單一結果列存為研究收藏；來源 ID、日期與 query 仍沿本頁原 bookmark contract 保存。此情況不代表比較選取：逐股比較仍須兩筆同源選取，完整互動見[推薦分析價格選股契約](#workspace-recommendation)。

文件同步重點：

- Watchlist 語意若改為正式投組、研究候選池或交易候選池，需同步 Snapshot、User Guide 與 architecture。

<a id="workspace-portfolio-management"></a>
### 6. 持倉管理

「模擬帳與配置」的概覽先顯示持倉，窄窗可切換淨值和權重。兩頁共用的權重圖刻度隨橫條縮放。持倉健康可篩出待確認部位，詳情跟隨目前選列。配置研究的已保存入口按原快照日、帳戶及情境顯示，開啟後優先顯示比較結果。資料稽核逐項呈現現有帳本來源及操作。詳見[模擬帳操作](../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md#paper-portfolio)。

Increment47 在同一「配置研究封存」新增首次策略／Health 成對來源：明示策略、版本與 namespace，載入候選後選來源及股票，比較並保存；未保存不能下鑽，保存後同步為同一 Paper 帳本並回原 target／個股／返回／重開。Main 僅在既有 PERSONAL／合約根可用時注入 provider。Increment68 將清單限於 Health 收據在評估日台北當天已保存者，標出原可得時刻與跨日排除數；比較以該原時刻重核 exact 帳本及 Health，保存仍沿 preview 時鐘重核。股票提示限同帳本已持有且具同源 Health／行情，未持有候選不補零。缺 thesis／條件／指標／日曆或未持有候選來源仍不可比較，v1 strategy 拒絕規則與原配置限制保留。正常 Main／fresh 已限定驗證合成來源，真來源、手動／聲明初次來源與完整 P06 尚待；固定 ec5 試用包不含此後續修正。

Increment44 補齊封存情境到個股的實際內容：保存後鑽取顯示原帳戶現金／NAV、股數、mark／市值、Health 及三情境 targets，保留 hash／時鐘與未知；預覽未保存會提示先另存。帳戶或來源不符拒絕，失敗／取消／換股清舊投影；完整帳本未持有候選股顯示 0 股，不用今日手動帳代替。正常 Main 與新程序同封存讀回已限定驗證；初次來源與完整 P06 仍待，固定試用包不變。

後續開發分支新增「配置研究封存」進階分頁，沿既有私人 scenario store 明選帳種／portfolio／artifact，讀回完整現金、NAV、股數與維持／等權／明示配置；可改原股票範圍內的整數 bp target，沿原事實、時鐘與同 policy hash 比較，再另存不可變研究假設。不是當前帳本或交易，缺初始 Health／現金／行情不補值。返回個股核同 artifact，新程序以保存 hash 明選重開；未配置／唯讀／空庫及版本錯誤各自顯示。固定 `9fa4518c` 試用包不變，完整 P06 尚待；詳[操作指南](../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md#配置研究封存與另存假設)。

後續 Increment40 使回測／規則卡／Walk-forward／參數掃描保留真實登記版本，暴衝與穩健策略不再被新 run 錯標 `1.0`。未知或衝突版本在啟動前提示並拒絕；掃描整輪固定同一版本。正常 Main 保存／歷史返回／新程序 exact 重開兩策略已驗，舊 run 原樣保留；固定試用包與來源資格不變。詳[回測指南](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#選模式和研究範圍)。

Increment57沿原歷史「查看保存規則」提供兩策略fixed next_open新實驗的當次規則來源：顯示實際門檻、成本、風控及來源，改目前設定後仍讀同一保存run。錯來源／版本／成本拒絕，歷史只讀；正常Main及fresh已限定驗證。舊baseline v1與舊run不改，來源核對不授PIT／績效／正式資格，固定試用EXE尚未含此增量。

主要 view：

- `ui_qt/views/portfolio_view.py`

右側子 Tab：

- 交易歷史
- 覆盤日誌
- Paper Portfolio
- 情境壓力
- 策略與價格監控
- 生命週期回顧
- 籌碼監控

主要能力：

- 手動記錄交易並投影目前持倉。
- 後繼 Portfolio 手動帳為 0 筆時保留零列模型、持倉數與明確空態摘要，隱藏沒有資料的表格，使手動記錄交易、個股研究與整理刷新在 1280 首屏可見；1–2 筆顯示至少兩列並保留橫向捲動，三筆以上維持可伸展表格。原選列、持倉資料與交易流程不變。
- Portfolio 行情日期狀態僅將已知 `current`／`stale`／`future_rejected`／`unverified` 轉成中文日期判讀並保留原碼；未識別碼不猜測，原行情日期、價格與來源資格守衛不變。
- 策略版本來源持倉的監控分頁沿原保存摘要顯示總報酬、Sharpe 與最大回撤；各欄缺失、非法或非有限時獨立顯示「未提供」，有效零保留數值與原單位。原回測計算、版本身份及資格不變；固定 EXE 未含此增量。
- 「匯入交易 CSV」先做 UTF-8／CP950、欄位、買賣別、數值、日期與重複交易 ID 預覽；只有檔案 hash 未變更且使用者二次確認後，才由 `PortfolioService.record_trades()` 批次驗證並 append，取消或錯誤不寫入。
- 交易歷史提供常駐的「刪除選取交易」操作；只有選取一筆原始交易時才可按，經確認後交由 `PortfolioService.delete_trade` 驗證剩餘交易仍可重算合法持倉。持倉彙總列不會直接刪除整檔歷史。
- 保存 Recommendation / Backtest / Strategy Version 來源 metadata。
- 顯示目前價格、未實現損益、停損 / 停利與條件監控。
- 一般持倉／聲明持倉研究的日曆核驗預設使用即時 UTC（live_now）；只有明示注入歷史 clock 才用 historical_as_of。行情資料日、來源取得時間與有效期分開；歷史觀測不授 PIT，過期／缺件不補為新鮮。未新增模式切換控制項；操作與排錯見[持倉手冊](../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md)。
- 已保存 Paper-main Health 提供明示選取、持倉列選擇與 exact receipt／snapshot 回訪；正常 Main 關閉後可在 fresh Main 重新核驗保存偏好。缺件與 WATCH 保留未知，不讀最新結果補件，也不由此入口執行 producer 或交易。操作依[已保存健康評估與回訪](../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md#已保存健康評估與回訪)，服務契約依[目前架構](../01_architecture/current/decision_research_portfolio.md#saved-health-的-exact-consumer-與回訪偏好)；最新 QA 與完整工作包未接受範圍依 Snapshot。
- 決策工作台的 Paper 部位導覽是另一條 same-version 當前表定位路徑：Main 僅在 Portfolio 接受排入後切頁，Portfolio 下一輪刷新再用自己的 read model 比對全部版本與 position identity。它不取代已保存健康評估的歷史 exact 回訪，source mismatch 時不選同股票的其他帳本。此 Source 候選尚未納入固定03；正常 Main／新程序未驗證。
- 頂端摘要只顯示有最新價格持倉的「持倉市值（未含現金）」；缺價格會顯示 N/A 與缺漏股票，不把投入金額／已實現損益冒充完整 NAV。
- 情境壓力：由 `PortfolioStressLabService` 對已標記持倉套用固定、可重播的研究情境；缺價只做部分計算，輪動／來源中斷等缺少必要輸入時 fail-closed，不寫資料、不改持倉、不產生交易指令。
- Stress 工作區版面（M101）：寬畫面進入情境壓力時，右側研究明細預設約 70%，左側 Paper 健康狀態仍可見；切回其他頁籤恢復一般 60／40。使用者拖曳分隔線後保留手動比例，窄畫面上下分割維持原比例。這只改展示配置，不改 Stress 原值、資料來源、狀態或帳本；固定舊 EXE 尚未包含 M101。
- Stress 情境身份（M102）：切換目前情境下拉選項時清除前次計算摘要、診斷與明細表，並停用保存；只有對新選項重新執行並取得結果才可保存。保存入口再核對結果與目前選項的 scenario ID，避免舊結果繞過 UI 寫入研究歷史。執行失敗也清舊；原 partial、不可計算、缺值、真零與二次確認維持既有契約，固定舊 EXE 尚未包含 M102。
- Stress 輸入來源（M104）：目前情境及保存確認明示資料取自 `PortfolioService` 的交易／手動持倉 DTO（Main 預設 `portfolio_id=default`）；Stress 放在 Paper 分區只是導覽位置，不讀 Paper snapshot、ledger 或 Health。切換導覽分區不更換 Stress 結果身份或其資料來源；未改 Stress service、公式、保存 payload 或 Paper 帳。
- Stress 歷史：按「保存研究快照」並經明確確認後，才由 `PortfolioStressHistoryRepository` 以 hash-idempotent append-only 方式保存目前情境結果。「情境壓力」內的「目前情境／已保存歷史」子頁分開即時結果與只讀回訪；選取歷史列後，同筆卡片並列原基準市值、壓力後市值與變動（TWD）、情境、日期、覆蓋和狀態。M100 將歷史表可見高度限制在最多約七列，超過時用表內垂直捲動，選列卡保持內容高度；換模型或讀取失敗會重算空表高度。`PortfolioStressHistoryReadService` 仍 query-only，缺 DB 不初始化，原表與 hash 保留；缺值／真零分開，換列、刷新、空結果及讀取錯誤清除舊卡，固定揭露研究用途與 `writes_allowed=false`。不計算跨情境排名、跌幅或預測；固定 EXE 尚未包含 M100。
- Paper Portfolio：由 `PaperPortfolioReadinessService` 唯讀讀取 daily status、append-only snapshot 與可選 Equal Weight ledger；摘要顯示 snapshot、benchmark、成交成本帳各自的日期區間與筆數，缺日期或成交資料明確標示，避免只看筆數而漏掉期間不一致。遇到 future row 會保留 blocker／diagnostic、降級並排除於 current projection。操作控制改三列雙欄以保留較窄畫面及高 DPI 下的完整名稱；缺 snapshot、benchmark 或成本帳時明示 `partial`／`degraded`／`not_computable`，不建立 schema、不把 paper 結果冒充正式持倉或投資績效。
- Paper Trade Ledger v1：由獨立 append-only contract 保存研究用 fill event，要求 requested／filled 數量、狀態、Decimal 成本、turnover、execution gap 與來源；Portfolio readiness 會唯讀顯示 ledger 狀態與 full／partial／reject／override 統計，缺欄位不放行 weekly report。
- Paper 成交 CSV：Paper Portfolio 分頁可先預覽完整 execution CSV，要求狀態、reference／fill price、Decimal 成本、turnover、execution gap 與來源事件；只有二次確認且檔案 hash 未變更才由 `PaperTradeImportService` atomic append 至 Paper Trade Ledger，不更新手動 Portfolio、snapshot 或 broker。
- Paper 成交範本：同一分頁可先匯出只含受治理欄位標題的空白 CSV 範本；範本不填入示例成交、拒絕覆寫既有檔案，也不建立 ledger。填入真實 execution 後仍必須回到 Paper 成交 CSV 的預覽／二次確認流程。
- Paper weekly evidence v1：Portfolio 的 Paper 分頁可按「計算最近週報」，以最近 snapshot 邊界唯讀讀取 Paper snapshot、Equal Weight ledger 與成本帳，顯示毛／淨報酬、benchmark、淨超額、成本、換手與觀測日數；未來 period／snapshot、期間邊界、成本欄位或 ledger 缺件時維持 `partial`／`degraded`／`not_computable`，不補值、不寫資料。Equal Weight builder 以「預覽／更新」比對既有 ledger 與完整因果重算；僅接受精確歷史前綴並追加缺少的連續尾段，既有列不同或缺行時拒絕更新。Builder 仍在 preview／apply 前拒絕 future snapshot。
- 顯示策略版本或推薦來源追蹤。
- 生命週期回顧：顯示 thesis 狀態、來源追溯、執行落差、訊號 / 市場 / 資料品質 attribution 與摘要 tokens。
- 生命週期回顧的來源、條件、論點、指標、品質與建倉來源已知狀態碼在首層顯中文，原碼留在 tooltip；未識別碼顯原文，不改健康 DTO 或 position identity。
- 籌碼監控：主力淨買賣、集中度、連續流向天數與風險級別。服務明示沒有可用股數事件時，四項首層值顯「資料不足」而非預設零；有事件的真零保留。集中度原買賣股數分母為零時同樣顯資料不足。分點明細空列有短提示、不佔大空表；有列先顯最多約五列並可捲全量，原摘要、警示與下鑽保留。
- 從 Portfolio 下鑽至 Market Watch 的主力流向並定位個股。
- 持倉表整合共用呈現契約的動作適合度、目標／目前／差距權重（整數 bp）與失效條件；既有 Condition Monitor 的 `valid`／`warning`／`invalid` 只映射為持有／減碼候選／退出候選的唯讀分類。
- 權重差距只接受既有 Portfolio Advice 或持倉來源摘要明確提供的欄位；缺欄位顯示未知並保留警告，UI 不由目標減目前自行推導。
- 持倉條件監控的目前 Regime／分數只讀持倉來源摘要已提供的 current snapshot；缺資料時顯示待更新，不在 UI 掃描全市場或重建推薦分數。

### 手動帳、來源研究與配置研究入口

手動交易表單只在本機名冊有唯一完全符合時互補股票代號／名稱；矛盾或重複資料不猜配。未連結已保存研究的手動持倉，從持倉下鑽時明示使用當下個股研究 scope；已連結來源仍沿原 exact 守衛。資料與返回身份細節見[個股研究](#workspace-stock-research)。

手動帳持倉表全寬接在四卡／活躍持倉摘要後；手動帳摘要保留估值限制、健康來源狀態與下一步，不在摘要中重複列持倉數及已由下方活躍持倉摘要顯示的股票名稱；交易操作保留，Health／詳細頁放進階區，分帳與金融服務不變。此修補未納入固定 9fa／4b530；長 tab 整頁整理仍在後續版本範圍。價格研究增三步指引、區分來源批次與股票篩選，個股價格表說明缺價差或方向不補值；指南見[價格研究](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#官方條件與價格研究)及[手動帳](../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md#手動帳)。

後續 source 分支的「配置研究封存」在 exact 已保存且沒有比較預覽時，可明確「登錄研究紀錄」。原研究 Registry 增加獨立配置研究區，輸入帳種／portfolio_id 並明選一筆後回 Portfolio 精確重開，再沿原個股與返回；不參與回測比較／升級、不假造績效。讀取換帳／關閉丟棄晚到結果，寫入等待收尾，原件或引用不符時拒絕。操作見[配置研究登錄指南](../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md#登錄研究紀錄與跨頁重開)；此第二階段增量不改固定四流程試用候選。

持倉防線：

- 金額、成本、股數、PnL 必須使用 domain/service 層的 Decimal / 整數單位。
- UI 不應自行重算金融核心數值。
- 來源追溯不能被 UI 手動覆蓋成不可追蹤狀態。

Gate 4 的產品目標與驗收範圍涵蓋 Paper Portfolio cash-flow ledger、受控 Paper producer 的實際來源資料與人工 review、Equal Weight builder 的正式 output review，以及 Stress Lab 的正式 evidence 與跨期間 review。現有 UI 可揭露 Paper snapshot／cost ledger readiness、預覽／匯入 Paper fills、重建最近週報並保存研究用 Stress history；本段是功能／驗收範圍摘要，不是即時完成狀態。實際進度以 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md)、[6M Engineering Roadmap](../00_core/ROADMAP_6M_ENGINEERING.md) 與最新具名 QA 為準。

後繼原始碼 Paper 概覽以同一 `PaperPortfolioReadinessDTO` 的原計數、可選金額、帳戶命名空間與 snapshot ID 呈現緊湊空狀態；尚無 snapshot 和最新 snapshot 零持倉分開說明，空表不合成假持倉。`None` 金額顯示未知，原 `Decimal(0)` 顯示真零；有持倉仍顯示原表。此為唯讀 Qt 投影，沒有建立帳戶、改 ledger 或接受績效用途，固定 EXE 未含。

文件同步重點：

- Portfolio 來源模型、條件監控、生命週期回顧或籌碼監控改動需同步 Snapshot、architecture 與 Manual。

<a id="workspace-runtime-observatory"></a>
### 7. Runtime Observatory

主要 view：

- `ui_qt/views/runtime_view.py`
- `ui_qt/bridges/runtime_event_bridge.py`

主要能力：

- 顯示 AI Runtime Subsystem 狀態。
- 觀測 FSM 狀態、health snapshot 與 event stream。
- 透過 Qt bridge 接收 runtime event bus。

後續開發分支在「系統狀態 → 日常排程 → 決策證據擷取 → 詳細」呈現同次 run 的核驗狀態、收據 SHA、完成時間、保存未知值、安全原因及未完成階段。切頁返回與被動刷新保留明選工作；換選其他工作或無型別舊結果清除舊診斷。逾時不顯假「未保存」，孤立 passed 不計已核成功；沒有新增啟動／重試控制。步驟及排錯見[終態指南](../07_guides/APPLICATION_MANUAL.md#11-系統狀態與決策擷取終態)。此功能尚未放入固定四流程 V1 或 50ddb 開發 EXE。

M97 在上述詳細區的原文字後附同次事件耗時橫條，最多依原順序顯示 32 筆、揭露省略數；同名事件分列，零值、無效值與超長截限分開呈現。條長只相對於當次已顯示最長階段；原狀態、毫秒文字、錯誤類型與整體未完成階段清單仍可核對。篩選／換列／刷新與缺型別結果清舊，不從階段名稱推定某筆事件未完成，也不把條長解讀為成功率、全 run 總耗時或來源資格。這是後繼原始碼改動，既有固定 EXE 尚未包含。

後繼原始碼對已保存的 `ScheduledOperationsSnapshotDTO.operations` 新增純顯示狀態篩選；預設全部，按原 normalized state 精確過濾，摘要列可見數與總數。全量 raw status、read state、來源提示與原始診斷仍保留；篩掉選列會清掉舊 capture detail，空篩選不改整體工作判讀，也不觸發 scheduler。固定 EXE 未含。

文件同步重點：

- Runtime 狀態、事件或治理規則改動需同步 `docs/01_architecture/runtime_observatory_rules.md`。

---


<a id="workspace-stock-research"></a>
## 個股研究（共用工作區）

後繼Source的「個股研究｜價格選股原來源」新增「我的判斷」：原文唯讀回訪、直接追加修訂、按下開啟時重驗原來源及合作關閉。保存綁既有bookmark、股票與原查詢，資料日與實際保存時間分開；一般即時報告與題材筆記不互換。缺原件仍可讀筆記但拒絕開啟／修訂；固定題材研究02未含本葉片。操作見[個股判斷](../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md#原價格版本的個股判斷後繼source)，驗證見[QA](../06_qa/BALDR_THEME_DAILY_QA_20261018.md#原價格版本的個股判斷qa62至qa70)。

後繼Source首屏保留有日期的行情事實，持倉關係另列；本次技術線索不以H5成熟狀態代替。明選且股票／原日期可綁定的保存推薦，才列當時支持與反對原句，與模型估計分開；缺資料維持不可用，完整原文仍在決策／歷史。這批Source及筆記前版比較尚未含於題材01固定包，限定驗證見[題材QA](../06_qa/BALDR_THEME_DAILY_QA_20261018.md)。

Increment132比較候選沿同一基本面分頁，先顯示2317／2330／2454的2026-H1／2025-H1／變化五列四欄；當期CSV與前期官方半年報分開列來源。營收同比用%，四率差用百分點；缺件／披露精度不穩定維持不可用。舊125及131仍是各自的當期五欄版本，新比較真可用小時與受改Main／EXE出口見[132 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment132-fundamental-comparison)，正常步驟與限制見[操作](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#三公司去年同期比較increment132開發候選)。

後續分支的基本面頁可沿原report port讀明選的2330／2026-H1營益固定版本，顯示五項原數值、來源／授權及前期缺件。只有這個發行人與版本接受目前研究；未明選、不完整、錯版或未到成功批次小時只隔離此來源。原價格／技術、返回與歷史來源守衛保持。配置與步驟見[具名營益固定版本](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#具名營益固定版本研究)，各平台驗證範圍見[Increment117 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment117-operating-summary)。

個股研究是 Recommendation、觀察清單、Portfolio 等流程共用的同一工作區，保存結果與當下市場研究的來源身份不可互換。操作步驟看[推薦與 Research Lab 手冊](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md)。

個股「價格與技術」圖表在 K 線／成交量下方提供 RSI(14) 與 MACD(12,26,9) 子圖，共用日期軸；指標以 Decimal 從同一份已載入價格資料的收盤價推導，並使用完整報告歷史暖機。缺值會切斷序列，暖機不足不補線；這些圖表值不回寫 DTO／來源，不參與推薦或策略判斷，也不授予歷史 PIT 資格。推薦結果頁的保存結果讀回區預設收合，展開後仍走原讀取流程；結果表與選股判讀區之間提供可調分隔線，以減少擠壓。

個股研究搜尋欄支援股票代號及公司名稱片段。名稱以目前 `companies.csv` 名錄比對；唯一名稱符合時會先要求確認，多檔或無結果時會提示候選／可用的下一步。搜尋只讀名錄，不查行情表；確認載入後仍經原報告服務及既有來源身份守衛。這是現況名稱查找，不代表歷史日期的公司名稱或 PIT 身份。操作及限制見[個股研究搜尋](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#個股研究搜尋)。

基本面頁只有在唯一可見月營收柱圖逐列涵蓋原表所有觀測時，才預設收合重複的月營收原值表；按「展開逐筆月營收原值與來源明細」可查全表及逐列可得時間。來源分組不唯一、任一原表列未進入圖表或圖卡建立失敗時，原表仍直接呈現。此變更只調整資訊展開順序，不改 DTO、數值、來源資格或資料查詢。

### M108 ML 估計完整性提示

後繼原始碼在「個股研究 → 摘要／五問」保留最多前三筆有效整數 ML 基準超額估計；多於三筆時明示其餘筆數，指向原「資料稽核」完整表。若同次報告走 H5 專用摘要，畫面保留原 H5 與 H20、成本和資格文字，並改以完整 ML 表有效總筆數提示，避免把 H5 註記誤當前三筆。模型鍵沒有可比較期間契約，未另畫趨勢／強弱圖；未改 DTO、金融數值、來源資格或原值表。限定 QA 與真 Windows Main 前後圖見[本輪收尾](../06_qa/BALDR_OPUS_UX_IMPLEMENTATION_CLOSEOUT_20261023.md#m108-個股研究-ml-估計完整性提示與收尾)，固定試用 EXE 尚未包含。

### 保存來源、當下研究與返回守衛

第一版一般手動觀察股票若完全沒有保存來源身份，從候選池開啟報告會明示「目前既有行情研究」，並返回原代號。這條路徑不要求不存在的推薦圖表 artifact；有來源ID、決策日、snapshot或連結／衝突身份時仍保留原來源守衛，不用目前行情補保存研究。操作見[觀察清單手冊](../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md)，限定驗證見[Increment34 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment34v1一般觀察股票下鑽與回訪)。

觀察清單、持倉共用的個股報告在綁定前重驗同股／run／日期／來源快照；完整封存但未入選的分析可保存其排除理由，未完成或失敗的空結果不能保存。切股及改來源會立即隱藏舊內容，再由 Qt 延後釋放，避免新表格與上一份提示重疊。「查看當下獨立 ML 研究（保留保存 Advice）」讓目前研究輸出與原保存 Advice 分別可讀，並可返回原來源；基點預測、H5 自然成熟、模型資格各自列示，不把研究輸出顯示成正式勝率。

報告另列持倉觀測日及行情資料日，Exit 使用現有持倉條件唯讀結果；歷史查詢不借今天持倉。基本面保留來源單位／期間基礎，官方目前估值與上市／交易狀態顯示來源時間及 partial／unknown 診斷。操作、參數與排錯見 [Manual 的本輪補充](../07_guides/APPLICATION_MANUAL.md#2026-10-04-保存來源當下研究與持倉日期)，實際驗收範圍見 [Astra 工程收尾](../06_qa/ASTRA_ENGINEERING_CLOSEOUT_20261003.md)。

未連結持倉的研究頁首沿用同部位、同股行情快照的資料日，不再回退最後交易日；已保存來源的日期與身份保留。市場總覽另分列判斷日與實際指數行情日，缺少得分或訊號強度時顯示未知，真實零值仍為 0；具名 DTO 的 `match_score_bp` 另以精確 metadata 標成「匹配分數（bp）」，不作信心率解讀。

### 決策到結果、Journal 與個人模型研究

左側日常導覽新增「個股研究」。既有下鑽在主程式內更新單一 `StockResearchWorkspace`，包含報告與「決策 → 結果」；返回來源只切頁並定位目前股票，保留來源篩選及報告內容。來源識別仍沿用 `ResearchStockContextDTO`，不以同股票替代 exact result identity。主程式關閉會同時取消報告與 Journey 的背景讀取。

推薦分析的個人採用、拒絕與推翻理由沿用唯一 typed Journal writer；「決策 → 結果」以唯讀、按時間排列的 append-only 歷史呈現已核驗的同結果／股票／日期／來源 snapshot 選擇。重複紀錄保留為歷史，不表示同時有效；identity 或 artifact 衝突時 fail closed，且不取代獨立的 Evidence／Outcome 狀態。操作步驟與限制見 [APPLICATION_MANUAL.md §9.9.1e](../07_guides/APPLICATION_MANUAL.md#991e-已保存推薦的個人決定與旅程回看2026-09-28)。

推薦分析另有個人模型評估唯讀區，要求使用者明確選擇目前已核驗結果的 personal capture 與 Stage C summary JSON；因目前沒有可信 result→summary 索引，UI 不掃描資料夾或猜 latest。服務重新驗證 canonical result、capture、政策、summary hash 與來源；pending／unknown、缺件及 null metrics 依 DTO 顯示，失配則拒絕並清除舊內容。這不執行 Stage C、不寫入資料、不代表自然績效，且非官方 PIT 或成交損益。操作與限制見 [APPLICATION_MANUAL.md §9.9.1f](../07_guides/APPLICATION_MANUAL.md#991f-個人模型評估摘要讀回唯讀)。

籌碼頁分列分點、法人、信用、集保持股分布與事件；級距 JSON 轉成持股範圍、人數、股數與比例，差異數調整／合計明確標示。事件顯示白話標籤，原始識別與可得時間可追溯，缺資料仍顯示缺資料，不轉成零值或評分。


> **最後整理**：2026-10-07
> **內容記錄範圍**：本頁先按九個工作區與跨頁責任整理 UI 契約，再保留日期化功能與工程紀錄；最新增量記錄至 2026-10-15（Increment71）。日期段落只證明其記載時點與範圍；目前狀態見 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md)，驗收範圍依各原 QA 收據判讀。
> **適用範圍**：`ui_qt/` 目前主要使用者介面。

### 官方注意公告與缺值顯示

後續開發分支的個股研究報告在市場狀態旁顯示獨立 TWSE 官方注意公告，原字串以 PlainText 呈現，另列來源日期、可用小時／basis、雙 SHA（tooltip 完整值）及限制。未知與查無此代碼分開；換股／清空會清除舊公告身份。三值固定版本設定、保存、重開與排錯見[單日官方注意公告](../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md#單日官方注意公告後續開發分支)。原固定9fa候選不變；不授 TPEx、歷史 PIT、處置或交易建議資格。
## 三、跨 Tab 工作流

### 市場觀察到候選池

1. 使用 Market Watch 找出強勢 / 弱勢 / 籌碼異常標的。
2. 加入 Watchlist / Candidate Pool。
3. 候選池可送 Backtest 或作為 Recommendation / Research workflow 的輸入。

### 推薦到回測

1. Recommendation 依 Profile、Regime、strategy config 產生推薦。
2. 使用一鍵送回測或送 Research Lab 批次回測。
3. Backtest 保存 run metadata，必要時 Promote 為策略版本。

### 回測到持倉

1. Backtest run 若符合條件，可建立或輔助建立持倉。
2. Portfolio 保存 `source_type`、`source_id`、strategy / recommendation metadata。
3. 持倉後續用價格、regime、score、籌碼監控做假設檢查。

### 持倉回到研究

1. Portfolio 顯示假設失效、停損 / 停利、籌碼惡化或來源策略資訊。
2. 使用下鑽回 Market Watch / Smart Money 查原因。
3. 回到 Backtest / Recommendation 調整研究假設。

---


<a id="ui-contract"></a>
## 四、UI Contract

### UI 可做

- 顯示資料、表格、圖表與警示。
- 收集使用者輸入並轉成 service config。
- 轉接跨 Tab 事件。
- 顯示 service/domain 回傳的 metadata、diagnostics 與 validation status。

### UI 不應做

- 不在 UI 內新增策略核心計算。
- 不在 UI 內重算金融金額、PnL、持倉 average cost。
- 不在 UI 內用完整期間資料重算回測門檻或推薦百分位。
- 不直接寫正式資料根目錄，必須透過既有 service / repository。
- Backtest / Research Lab 的新保存入口必須呼叫 `ResearchRunService.save_run()`；UI 只能送出已完成結果 DTO 與執行快照，不可保存 stale pending result。

---


## 五、早期缺口清單（現況待核）

> 以下是較早的缺口記錄，未逐項附上最新核對日期，僅供追溯，不代表目前未完成事項或目前工程優先序。現況與工程順序請查 [PROJECT_SNAPSHOT.md](../00_core/PROJECT_SNAPSHOT.md)、[ROADMAP_6M_ENGINEERING.md](../00_core/ROADMAP_6M_ENGINEERING.md) 及對應的具名 QA。

原清單列出的 UI 缺口：

- Phase 5 大表格分頁已完成 (SQLite 檢視器分頁)。
- 規格化 Excel 報告輸出已完成；PDF 仍待完成。
- Research Run Registry 的基礎保存入口、第一版跨 run 比較 UI 與 registry-based Promote service Gate 已完成；後續仍可補更完整的 reconciliation 操作 UI。
- Factor Layer、營收估值、三大法人資料加入後，需要新增可檢查資料品質與 available date 的呈現方式。

對應文件：

- [PROJECT_SNAPSHOT.md](../00_core/PROJECT_SNAPSHOT.md)
- [ROADMAP_6M_ENGINEERING.md](../00_core/ROADMAP_6M_ENGINEERING.md)
- [DEVELOPMENT_ROADMAP.md](../00_core/DEVELOPMENT_ROADMAP.md)
- [system_architecture.md](../01_architecture/system_architecture.md)
- [BACKTEST_LAB_FEATURES.md](BACKTEST_LAB_FEATURES.md)
- [USER_GUIDE.md](USER_GUIDE.md)
- [APPLICATION_MANUAL.md](../07_guides/APPLICATION_MANUAL.md)

---

<a id="date-history"></a>
## 日期化歷史與交付邊界

本文件已於 2026-12-20 移除頂部堆疊之 207 行無標題更新摘要與底部 350 行舊日期段落（2026-09-06 ～ 2026-10-15），完整原件保留於 [2026-12-20 封存原件](../09_archive/doc_cleanup_20261220/originals/UI_FEATURES_DOCUMENTATION.md)。

- 近期 UI/UX 驗證收據入口：[產品 UX QA 索引](../06_qa/PRODUCT_UX_QA_INDEX.md)
- 2026-10-23 ～ 10-29 代表收據：[Opus UX 修復收尾](../06_qa/BALDR_OPUS_UX_IMPLEMENTATION_CLOSEOUT_20261023.md)、[UI 呈現審查](../06_qa/BALDR_UI_PRESENTATION_REVIEW_20261028.md)、[Advice 卡面 QA](../06_qa/BALDR_WORKBENCH_ADVICE_CARD_LAYOUT_20261027.md)、[即時 readiness QA](../06_qa/BALDR_PROGRAM_READINESS_LIVE_UI_20261025.md)
- 2026-12-08 即時看盤收據：[BALDR_FUBON_REALTIME_WATCH_20261208.md](../06_qa/BALDR_FUBON_REALTIME_WATCH_20261208.md)
