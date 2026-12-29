# UI 與應用流程

> **導覽與維護原則（2026-12-20）**：本冊描述 PySide6 UI 與 application layer 的現行架構契約，**不再於開頭無標題堆疊日期化增量**。想看介面長相與區塊請先讀 [UI 頁面地圖](../../ui_audit/UI_AUDIT_MANIFEST.md)；設計規範與債務見 [Midnight Analyst 設計系統](../ui_design_system_midnight_analyst.md)；操作步驟見 [完整操作手冊](../../07_guides/APPLICATION_MANUAL.md)。
>
> **章節目錄**：[research07 操作邊界增量](#research07操作邊界增量) · [入口與分層](#入口與分層) · [九個頂層工作區](#九個頂層工作區) · [即時行情觀察](#即時行情觀察) · [工作區責任](#工作區責任) · [主要資料流](#主要資料流) · [研究畫面與保存身份](#研究畫面與保存身份) · [邊界與導覽](#邊界與導覽)

「我的投資」主導覽沿用原工作區路由。持倉管理以原持倉、交易及手動情境元件組成單層頁籤，與 Paper 的帳戶概覽、持倉健康、配置研究、資料稽核分開。概覽的持倉表優先顯示，稽核按來源拆出狀態及原帳務操作。健康待確認篩選只作用於展示列，狀態分布沿完整評估。首頁精確定位在 Portfolio 刷新核對完整來源與唯一部位後才啟用「持倉健康」。自選模式、搜尋與狀態共用同一張候選表，遮罩只依現有來源與同次私人狀態快照。研究時間軸的日期標頭由展示層繪製，保持原紀錄列索引、身份與精確回訪。

個股研究的一般報告可延遲讀取保存推薦來源，正式來源清單由背景 worker 查詢並依目前報告物件核對結果；失敗不視為空清單，重載清除舊快取。保存報告的基本面和籌碼僅顯示原保存投影，不從目前歷史表補資料。一般報告的候補查詢使用報告截止日；缺少已核來源、版本、單位、品質或期間口徑的月營收與財報列只留在原表，不計入圖卡。月營收圖卡以解析器、市場及原件格式核對跨期來源口徑，同報告年增另核對原始快照與期別。MOPS HTML v3 季報只有來源、市場、報表類型、期間基礎相符且期別相鄰才連線。同一期的比率計算仍使用完整版本比對。這些 UI 判定不升格來源或歷史 PIT 資格。

後繼原始碼的個股價格頁以背景唯讀服務在同一 SQLite 交易內取得最多 1,500 筆行情與額外暖機列；投影必須比對原報告的股票、截止日、來源、重疊行情及技術列，失配不擴充。保存快照及帶保存身份的研究不讀取這份目前歷史。圖表使用隨包離線 Lightweight Charts，圖表及表格共用同一投影；來源品質、可得時間與歷史 PIT 不因補入而升格。QtWebEngine 或圖表資產失敗時保留原生圖及價格表；切股、關閉及遲到的背景結果沿 request identity 守衛。這是後繼開發狀態，不代表固定發行版或正式來源驗收。

首頁的 `DailyInvestmentJourneyService` 從 `config.output_root/scheduled/recommendation_snapshot/latest_status.json` 讀排程指標，再經原推薦 query 核對保存的 execution、cohort 與身份。明確 `scheduled_snapshot` 的 canonical 結果，決策日沿 `canonical_scheduled_decision_date()` 核對自然時鐘與 cutoff 契約，行情截止日另保留為 `candidate_data_date`。無效契約不退回同日猜測，未標記排程的舊結果保留原 as-of 比對；過時與未來來源仍沿既有拒絕／回訪規則。這項 reader 修正不改 producer、保存格式或金融資格。

綜合選股的「每日推薦」在顯示時由背景 worker 讀取 `latest_status.json`，以精確 result ID 取得原推薦。排程決策日沿共用 `canonical_scheduled_decision_date()` 判定，另核保存筆數與原件完整性。最新狀態不可用時，工作區以既有逐日成功日誌定位較早版本，再核對 canonical 排程標記、日期及筆數。畫面以原日期標示回訪結果。

`UnifiedScreenerWorkspace` 在正常入口持有四個頁籤，來源頁保有原查詢與驗證責任。自訂篩選初次進入每日技術規則時，V4 來源在自己的 worker 從完整清冊定位唯一最新完成版本，沿精確讀取程序核對保存原件及月營收品質。自動讀取及後續三組查詢只使用本機來源與日曆。策略研究設定欄只於該頁顯示，ML 觀測頁使用已掛載的保存來源或顯示準備狀態。個股查詢沿原報告請求識別取消前次讀取，已送出寫入的筆記保有原完成流程。

儲存維護由 Main 明示盤點邊界：原始碼模式使用 repo 的 `dist` 版本容器；封裝模式使用目前 `sys.executable` 所在套件作單一項目，不向父目錄尋找其他版本。`inspect_storage` 只查三個設定位置的磁碟容量及明示盤點根；共用 4096 項／64 版本上限，內層連結不跟隨。回傳另含盤點位置、可用性與診斷，缺失或不可讀不能當成成功空清單；大小完整性與引用／清理資格分開。此後繼原始碼修復不在固定 e369 EXE，驗證範圍見 [V2 驗收紀錄](../../06_qa/BALDR_V2_PRODUCT_ACCEPTANCE_20261020.md)。

強勢個股由 `StockScreener` 先依各證券實際最新來源列形成排名，再經 `ScreeningService` 保留整體資料框 `effective_date`；強勢排名列另帶該股票的 `行情日`，弱勢舊 schema 不變。UI 分開呈現兩種日期，缺少逐列欄位只顯「未提供」，不從整體日期或刷新時間回填，也不推論無交易／補價。限定來源與 UI 驗證見[強勢個股逐列行情日 QA](../../06_qa/BALDR_STRONG_STOCKS_ROW_MARKET_DATE_20261027.md)。

V2 月營收結果的「開啟一般個股研究」由 view 產生不可變的 `RevenueStockResearchOrigin`，核對原來源、query、page request、page 與 row SHA。Main 只將股票及來源識別映射到原 `ResearchStockContextDTO`，一般報告另讀行情，不攜入月營收 facts 或推定其日期。返回只接受仍在當前已核快照的原頁原列，忙碌或身份改變即拒絕；此短期回返不代替收藏跨程序的磁碟原件核驗。

## research07操作邊界增量

個股研究頁首及主殼層共用返回路由。Main 按原來源分派回訪，研究時間軸以同次載入的原紀錄身分還原選列，題材成員的捲動還原則在現有版本與成員核對後執行。讀取題材導覽脈絡本身不會覆蓋離開前保存的位置。

V2 後繼 Python 候選以 `ThemeMemberNavigation` 固定已選題材的 snapshot 物件、SHA、成員順序、原選列及 selection revision；Main 核對來源後，Report 的上一檔／下一檔只替換 context 的股票代碼與名稱。行情仍由一般報告 reader 各自讀取，返回不移動原題材選列。換來源、篩選或選列後拒絕沿舊脈絡切股與返回；保存時報告仍不可切股。此接線已通過 QA096 正常 Main 與新程序的成員來回及選列變動拒絕，固定 `2b164aede953` EXE 未含；新 `412ca3e5fe4f` 候選已通過 QA103 包內正常 Main first/fresh，實際接受範圍見 [V2 驗收紀錄](../../06_qa/BALDR_V2_PRODUCT_ACCEPTANCE_20261020.md)。

StockResearchWorkspace的一般查詢動作建立空名稱、無原保存ID／日期／SHA的explicit_latest_stock_research脈絡，由原一般報告service辨識名稱與行情；保存來源重讀仍走原來源。題材清除沿既有generation與worker取消，先處理筆記busy／草稿確認，modal確認後再核generation、snapshot與worker身份；不寫來源或已保存筆記。原價格圖的顯示用SMA邊界見decision_research_portfolio分冊。

本冊描述目前 PySide6 UI 與 application layer 的責任。系統全貌見[目前系統架構](../system_architecture.md)，操作步驟與畫面判讀見[Application Manual](../../07_guides/APPLICATION_MANUAL.md)。工作包完成度仍以 Snapshot 與具名 QA 收據為準。

## 入口與分層

V2研究Paper由Main重核目前選取的Timeline原件後組裝：未明選外部證據保留前置頁；明選證據時開啟`ResearchPaperSimulationDialog`。來源預覽、純事件預覽及確認保存均走背景TaskWorker；換選、刷新、離頁、關閉與generation守衛拒絕晚到套用。Writer只在人工確認後由account-derived route建立；UI不能指定帳本檔名。首次確認取實際時鐘，重試保持同immutable intent，原研究返回與既有Paper route分開接線。詳細契約見[整合決策](../BALDR_V2_SOURCE_PAPER_INTEGRATION_20261021.md)。

### V2 開發分支導航（尚非固定 RC）

V2 分支的 ProductShell 將入口分為「今日總覽」、「探索與研究」、「我的投資」、「策略實驗室」四個主工作區，另以齒輪「系統管理」提供資料、執行狀態及診斷入口。此為目前導覽層，不取代現有九個頂層工作區契約，也不表示各子頁已完成整合。`main_window_coordinator.py` 將 market、realtime、themes、screener、lookup、lists、positions、paper、journal、strategies、backtests、performance、ml、data、operations、diagnostics、storage 等子路由交給對應 Views；PortfolioView 的新分區仍重用原持倉／Paper／Journal 元件與服務。

工作區子頁按鈕由 `WorkspaceSubnav` 依容器寬度排列：寬版單列、中窄版雙欄、極窄版單欄。該版面只影響導覽可達性，不改 route identity、選取狀態或既有 View／服務行為。

全域查詢由 `v2_shell.py` 的 Ctrl+K 搜尋列提供。Main 將 `companies.csv` 路徑交給 ProductShell，後者以 `read_stock_search_directory` 背景讀取公司名錄；名稱子字串或代號命中時，選單最多列 20 筆公司候選，明選後開一般個股資料。4–6 位數字代號也可直接明選一般可用資料。題材名稱、產業鏈及映射內股票則另由目前已載入的題材映射提供，題材選取攜帶版本身份；載入失效或版本改變時拒絕舊結果。名錄僅提供搜尋定位，不代表行情或歷史資格。一般報告與價格研究保留不同來源身份，日期／來源分開呈現，不以相同代號作資料拼接。

來源版的 WorkspaceSubnav 以搜尋按鈕作 Tab 前置點，只讓目前啟用子頁成為 Tab 停駐點，換組或換頁時重接；反向 Shift+Tab 回搜尋按鈕。價格詳情快捷返回經原 return_button 的來源配對驗證與 typed selection 訊號，再由 Main 還原原查詢，不直接切換路由。這兩項為 eefd2163 候選之後的來源修復，具名 QA 見 V2 產品驗收。

V2 個股查詢共用 ProductShell 搜尋列，常用標的和自選捷徑沿同一個一般個股查詢入口。ProductShell 在詳情頁首提供全域查找和返回原來源，報告同步隱藏重複操作。獨立報告仍保留自己的導覽，保存時報告可返回「我的判斷」。返回時沿原來源身份核對。

個股詳情的 Alt+Left 沿原來源返回，並經既有來源上下文守衛核對身份；若原身份失效則不應回訪錯誤來源。主視窗寬度約 1280 像素時左側 rail 自動收合。今日總覽使用原 Workbench readmodel 與元件整理為單一可捲頁，另保留完整工作台及研究證據入口；不建立第二份首頁 readmodel。首頁「最近研究」直接投影同一次 ResearchTimelineView read result，最多三筆，卡片呈現研究類型、代號、保存時間、資料日及摘要；資料日或來源身份缺少時由提示說明原件未提供並引導至研究紀錄核對，並非額外來源欄位。卡片讀取失敗或取消時清空，late result 由 generation 守衛拒收；mount ownership 保證沿用同一時間軸 view 與讀取結果，不另造 read model。按「開啟研究紀錄與覆盤」以同次結果的 entry 物件身份選取原項目；若 entry 已過期即拒絕，不以相同 ID 搜尋或替換新版本。Stock Research 以明確動作切換研究內容、保存判斷及成果追蹤，仍維持一般報告快照和價格選股來源的不同身份、日期及回訪路徑。

「我的投資 > 自選與名單」把純自選、候選與其他來源、已保存股票代碼清單、保存研究與查詢、來源內比較／返回原研究分區呈現。純自選新增與移除仍經既有 WatchlistService；其他來源及未能核對的舊收藏保留原列與操作。股票代碼清單僅保存代碼，不是研究條件或資料版本快照。保存研究與查詢沿已核對的原來源回訪；來源內比較只把已保存的來源內比較交回原研究，不提供建立或編輯獨立比較清單的功能。

最近研究的一般報告另列「原研究來源日」與「行情日」，後者只從 typed `StockResearchReportNote` 保存快照末筆價格取得，缺件不回填 context 日期。report 具來源日與身份時提供「回訪原報告」：Main 先以同次 entry 物件選取時間軸，再沿既有 `read_original` 背景重核及 canonical snapshot 呈現。detail origin 限定為首頁或時間軸；返回前仍核原件、可見保存快照及目前 origin，過期或晚到結果不套用。QA075 正常 Main fresh 已驗同報告開啟、首頁返回、同卡與 Journal 保持；不新增 readmodel、DTO 或持久化格式。推薦頁延後版面更新由該 View 自有單次 QTimer 執行，成功關閉停止、銷毀時取消，避免 deferred delete 後存取已刪除 viewport；QA073 歷史推薦 first/fresh 自然關閉已驗。

Stock Research 詳情頭部另提供純自選、來源內比較與準備回測。純自選由 Main 重驗目前可見的 `ResearchStockContextDTO` 後，僅以股票代號／名稱寫入預設 Watchlist，不保存研究 Query 或來源 bookmark。比較只接受母體價格選股詳情攜帶的原 `DailyMarketTechnicalUniversePriceSelectionV1`；Main 還會以原價格 view 的當前 query／page 重建 selection 並逐欄比對，通過才將原選列加入其既有比較籃，來源變動則拒絕、不替換其他版本。回測入口僅接受與 workspace 當前 live general report context 完全相同的 `explicit_latest_stock_research` context；`BacktestView.prepare_stock_research` 只切單股模式並預填代號，不保存清單、不帶入原報告價格或啟動執行。保存報告、歷史 context 與原價格來源不符合此入口資格。

目前另有 Research Timeline 的唯讀瀏覽 View、Strategy Library 的唯讀登記／版本 View，以及 Unified Screener 對現有來源計數的跨域狀態呈現。漏斗沒有分母時顯示未提供，不從可見列推算，亦不代表所有條件已接線；策略庫明選 ID／版本不等於回測執行。條件範本只經 V4 View 的 `apply_condition_recipe` 設定既有規則控件，以 AND／單規則符合替換原規則篩選；來源、其他條件與原結果仍保留，須使用者明確查詢。忙碌、未載入或未知方案拒絕，控件訊號不觸發查詢。Timeline 的「回訪原版本」由 Main 對明選 entry 排背景 fresh read，`ResearchTimelineService.read_original` 按 kind 呼叫原 note reader，核對 entry/reference 全欄及重新投影的一致性；price 另 fresh 驗證原 bookmark/source state，report 開保存 snapshot，theme 沿原 manifest identity。核驗失敗或選取／頁面已改時拒絕套用，不回退到同股最新來源；舊首頁 entry 也不能替換成新 entry。題材 catalog 預設只從設定目錄查找最新可讀 `price-v1`；`flow-v2` 保留明選歷史 manifest 的路徑，目錄設定只定位資料，不授予用途或資格。Storage 只盤點具名位置與有界 Trial 容量，引用未核一律保留，沒有刪除操作。QA023／024 分別核實一般報告與題材筆記的正常 Main 保存／新程序讀回；這些增量仍屬 V2 開發分支，尚無固定 RC、真人或完整五旅程驗收結論。

Unified Screener 的來源、條件及漏斗改由互斥覆蓋面板承載，面板狀態屬 UI 狀態；來源與查詢狀態仍由原 provider 擁有。技術母體可由使用者明確啟動背景批次，以同一 strict read session 讀全母體三個單規則的符合與未知，保留來源 pin 及個別頁面；切換已計算組合不重新查詢。彙整採 Owner 核准的 T+1 09:00 研究假設，交易日曆未能核對或尚未到時拒絕；這不升格原始資料來源為歷史 PIT。`screener_lens_projection` 拒絕版本、日期與完整母體不一致；其他來源若未提供完整快取仍不可彙整。價格與技術母體預覽沿原來源 worker 核對選列與版本。

V4 在工作區的來源核驗、手動查詢及一鍵組合皆以正式月營收唯讀交易固定 as-of 快照，在計數與分頁前排除降級與當期未知；快照身分納入批次及逐股證據。使用者邏輯股票條件與內部合格清冊分開；空清冊以 explicit-empty selection 表示。切換至未核品質的舊結果時只隱藏結果並提示明確重查，不自動啟動讀取；舊收藏原版本保留，個股與晚到預覽不得繞過守衛。比較籃的舊內容保留，但不合目前品質／來源時禁止比較與收藏。其他價格來源仍未接此品質守衛。

部分技術來源的手動查詢僅對已處理清冊固定品質快照，保留待處理計數且不聲稱完整；一鍵跨組合彙整仍要求完整 receipt。摘要中的研究決策日與來源截止日分開提供，來源版本的原決策日不因顯示而改寫。

月營收研究的 V1、V2／封存來源可綁定正式表的唯讀 as-of 快照：每檔取決策日前最新可得期別及其去年同期，來源單位已核、兩期皆 observed 才計算年增率；當期或比較期 degraded 於全母體計數及分頁前排除。篩選、排序及結果詳情使用正式事實，既有研究快照另保留，不將不同期別或批次冒充同一筆資料。同日版本衝突或缺件維持未知。查詢結果 pin 與新版本保存 recipe 均綁定正式快照內容及時間口徑，重開時若內容變動則拒絕；舊無品質 pin 的保存結果不得在品質啟用模式下冒充已核對版本。應用程式預設注入正式資料庫路徑與交易日曆，以 Owner 核准的 T+1 09:00 研究假設選取正式資料，並保留資料日及決策日；日曆不明或尚未到時拒絕。單獨呼叫舊 reader 若未注入路徑，仍是舊研究契約，不可聲稱已套用正式資料守衛。現況自然結果的隔離研究訓練入口另已接逐日品質母體與 T+1；既有正式訓練母體尚未接入，不得由此推論歷史 PIT。未驗證的組合表現仍明示未驗證。

Unified Screener 的「儲存篩選條件」候選只代理目前來源已登錄的原生 bookmark button，沿原 `prepare_bookmark`、typed payload 與 Main 保存 handler；未登錄來源停用並提供原因。V4 recipe dirty 狀態沿來源 button gate：成功套用新的明確查詢前不可收藏；失敗或取消維持舊 query/page，但不得以舊 query 生成新收藏。QA137定向與共同防線已通過；正常Main另核入口可見，固定 `a65d2b2b4fd5` RC 不含。

保存時報告／price 明確要求「另開最新可用資料」時，Main 以清掉歷史 pins、日期與來源身份的 `explicit_latest_stock_research` context 開啟一般最新可用讀取，歷史 note/source identity 不併入新請求；返回以保存的 view token 重新核對歷史入口與原件。一般 Global Stock Research latest search 沿現有 view state 返回，不主動 reload／refresh。QA136 R168已限定驗證保存報告正常Main往返；價格詳情亦由QA141 R176驗證strict返回及原query／page／row。固定 `a65d2b2b4fd5` RC 不含，後繼 `eefd2163ad95` 候選已由QA148真正frozen Main重核上述兩種原件往返及Paper前置停用；20／10產品模組由PyiFrozenLoader載入，原件與來源不變，非完整金融或真人接受。

Research Timeline 的「對照目前可讀資料」候選流程以目前選取 entry 建立唯讀基準，再由 `ResearchEvidenceComparisonService` 獨立讀取當前來源，交由雙欄 widget 顯示來源、日期與限制；不計算金融差值、不寫回 Journal。手動筆記沒有封存行情；題材筆記只核對目前明選目錄中的版本身份、不含行情值；價格來源重驗原 bookmark，報告沿用保存投影。原件變更或身份不符時整體拒絕，換選、重新讀取、離頁及關閉會阻止過期結果套用。QA110 正常 MainWindow 首次／重開功能與 QA112 的 125% 同屏及長來源換行已限定通過；固定 `412ca3e5fe4f` EXE 不含本增量；新 `a65d2b2b4fd5` RC 經 QA117／121 由12個 `PyiFrozenLoader` 產品模組執行正常 Main 保存／fresh 對照，原件及來源保持、worker／pool0且自然刪除，不使用工作樹 fallback。

時間軸另以 `paperPrerequisitesRequested` 接出「檢查 Paper 條件」。`MainWindow._check_timeline_paper_prerequisites` 僅接受目前 ResearchTimelineView 的同一 selected entry 與可見 route，再由 `_verify_timeline_entry(..., evidence_baseline=True)` 背景呼叫 `ResearchTimelineService.read_evidence_baseline()`；原件缺失、變動、晚到或 Main 關閉時不顯示結果。核驗成功才建立 `ResearchPaperPrerequisiteDialog`，呈現原件 ID、保存時間、資料日、來源身份與保存原文。對話框不寫 Paper：因缺少 generic candidate/account 的精確建帳流程及同日合法 mark/cash 的完整 producer，「建立 Paper 帳戶」固定停用；可另開既有 Paper 狀態，再返回時間軸。返回保留時間軸原件上下文；不建立帳戶、不修改原件或 Journal、不提升資料資格。EqualWeight 是 benchmark；策略空倉 500K seed 只屬其既有 exact 帳戶，不能替代本研究 candidate。此增量 QA 待驗，固定 `a65d2b2b4fd5` RC 不含。

```text
使用者
  → ui_qt/main.py（視窗、工作區、表單與呈現）
  → app_module/（use case、service composition、DTO、repository）
  → decision_module/、backtest_module/、portfolio_module/、analysis_module/
  → data_module/（來源、reader、writer 與市場資料保存）
```

Windows 由 `baldr_launcher.py` 啟動；source 與 frozen 執行都交給既有 Qt composition。`ui_qt/main.py` 建立視窗與 widget，`app_module/` 的 composition factory 建立服務並以 DTO／明示 provider 注入 UI。Domain 與 Runtime 不反向依賴 Qt。

巢狀研究分頁共用`layout_helpers.CurrentPageSizeTabWidget`，只依作用中頁的自然高度配置外層捲動；Recommendation原私有類名保留相容別名。價格頁只在外層可捲宿主保留表格下限，獨立宿主的零尺寸延後還原守衛保持。F07收藏回訪沿同次verified state還原原頁後，用原選列開同源個股，不改讀一般價庫。

Watchlist的名稱查詢可從目前行情及`meta_data/companies.csv`讀唯一精確名稱，只作展示；清單及typed收藏的原名稱／身份／hash不重寫。此顯示補充不證名冊用途、來源clock、真N或歷史PIT；缺名維持未提供。

固定Windows候選由commit archive建置，不與工作目錄拼接來源；執行收據需讀的raw sources由spec明示datas，metadata逐檔核資源身份。兩原策略v2另帶executor／wrapper三檔，AST只解析literal宣告而不執行spec；缺檔／partial拒建metadata，舊四來源版本不追補hash。包與固定export、正常Native保存／fresh及金融投影各別核驗，細節見[研究邊界](decision_research_portfolio.md#模組責任)與[候選指南](../../07_guides/PORTABLE_WINDOWS.md#試用回報修正預覽increment59)。

## 九個頂層工作區

固定研究11在原題材頁加入可收合的全產業鏈卡片目錄，僅投影既有ThemeResearchPresentation.chains。卡片題材捷徑由Qt具名slot讀建立時的snapshot identity與原chain/theme，通過當前identity／忙碌／關閉守衛後沿原篩選器定位；不另開工作區或查來源。名稱序前三項不是金融排名，完整覆蓋與有限Decimal顯示守衛保持；固定10未含此UI增量；固定11的同版EXE與新程序限定證據見QA215–219a。

後繼Source的「市場探索 → 產業與題材」重用同一市場分頁及`ResearchStockContextDTO`，由application層讀明選的本機snapshot與聚合。載入開始即清除舊可操作來源；成員下鑽攜原manifest身份與資料日，返回前核同一身份並保留原view篩選／捲動。一般個股價庫與題材版本各標日期，不將兩份行情混接。原萃取模組與143固定包不改；契約與驗證狀態見[每日題材研究](../../02_features/INDUSTRY_THEME_MAP_DESIGN.md#53-後繼每日研究實作2026-10-18)。

首頁題材入口只選回上述現有widget，接收snapshotChanged作短摘要；不重讀來源。個股以明確current_stock_research讀一般行情，題材日期／hash只作原探索脈絡；換股必須回題材明選。研究判斷以既有Journal追加，保存時鐘與資料日分開，新程序回訪核原文與原SHA。

首頁候選沿原 selector／context，控制項移至日常候選列下方，保留結果、快照及日期；返回要求同一原首頁身份。較早候選不放寬今日 guard，而以明示按鈕交 Main 呼叫 `RecommendationView.open_saved_recommendation_result(result_id)`，排入既有 single-get worker 後才切推薦工作區。它不經整體 list／latest，不產製推薦；canonical 身份、matching pointer 日期／筆數、generation／取消及關閉守衛保持。筆記沿原 candidate Journal，與整份報告保存分開。

市場探索的保存來源 backend 提供明確 opt-in 的 Projection Group V3 opener：同一次 verified-parent callback 產生 MA／KDJ／volatility／F07 Decimal price facts，完整 exact cohort 核對後才發行 session，price digest 進入 group identity。V2 opener 與既有價格分類沿原契約；V3 不另讀價格母體，也不自行接 UI、query predicate 或 bookmark。實際驗證與未完成範圍見[本輪補完 QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md)。

1. 決策工作台
2. 市場探索
3. 綜合選股（沿用原推薦分析工作區）
4. 策略回測／Research Lab
5. 觀察清單
6. 個股研究
7. 持倉管理
8. 數據更新
9. Runtime Observatory

Daily Decision Desk 沒有第二個頂層 widget；它位於「市場探索 > 市場總覽」，決策工作台的「決策來源」只導向同一個畫面。`StockResearchWorkspace` 是主視窗中的單一工作區，會以明示的研究 context 在報告、結果與來源之間導覽。

市場分析的「研究名單均線分布」消費每日快照條件頁已核驗的 `DailyMarketCohortProjection` 與固定條件列，個股下鑽沿原快照保存的方法集合。來源稽核在明選時才建立。券商分點買賣超透過原唯讀 dashboard、個股明細與分點追蹤服務取得資料。分點追蹤在首次切入該結果頁或切換分點時查詢，刷新後以新 dashboard 身份重查。Qt 明細模型持有整數張數與一次建立的共用長條尺度。

Daily Decision Desk 的市場資料可見性由 application service 唯讀彙總，再經 `MarketDataVisibilitySummary`／`SourceVisibilityStatus` 交給 UI；不觸發抓取、回填或來源接受。法人、信用與集保列只有觀測日及可得日都符合判斷日條件時才進摘要；台北當日另可顯示有效觀測日範圍內缺少有效可得日期的列數。這項 current-only 診斷不含金融值、不顯示未來可得日、不適用歷史 as-of，也不授予來源或 PIT 資格。

Source 候選另有首頁明選 Paper 健康列的同版本導覽：Workbench 將既有 `PositionHealthReadModel` 與唯一 `position_id` 交給 Main，持倉頁先排入下一次刷新，再由自己的 reader 核對完整同版本及該部位，才打開 Paper 持倉健康頁並明選原列。來源變更、失敗或過期回呼不回退手動帳同股；返回「決策工作台」沿既有工作區保留首頁上下文，不自動刷新。這條路徑不建立帳本、不產製評估，也不取代歷史 exact receipt 重開；驗證界線見[QA108／112](../../06_qa/BALDR_THEME_DAILY_QA_20261018.md#首頁-paper-同版本部位導航qa108112)。

Workbench 的策略研究 Advice 以市場資料、保存結果、策略版本與來源證據為輸入，不要求券商／真實帳戶連線或風險預算；持倉與交易由使用者手動記錄。總覽首屏顯示摘要，完整的「今日策略建議」位於預設收合的「來源、研究與進階診斷」。展開後可切換策略建議、導覽與來源、待辦與檢視器或系統診斷。四頁共用原 WorkbenchDashboardDTO；證據回查沿原 Advice DTO／exact source 回呼。尚未載入、無符合條件結果與讀取失敗以不同白話狀態呈現；技術狀態碼與原始診斷由使用者展開查看，讀取失敗時先清除舊建議。這是呈現與排錯引導，不改 Advice 資格判斷。可選配置列只在有資料時顯示，Paper account context 只在使用者明確傳入 snapshot 後出現。Portfolio「配置研究封存」的 Paper snapshot 可由使用者明確傳至 Main，Workbench Source 只投影為獨立背景 DTO，並核對 Paper identity、決策日與 available-at 時鐘；日期／時間不符時只保留來源身份和診斷並清空金額與持倉。此 DTO 不進 AdviceComposer、portfolio_result 或 risk budget，是可選研究背景而非策略 Advice 前置條件。詳[Advice 首屏 QA](../../06_qa/BALDR_WORKBENCH_ADVICE_SOURCE_BRIDGE_20261024.md#2026-10-25-workbench-首屏顯示今日策略建議)、[Advice 帳戶背景 QA](../../06_qa/BALDR_WORKBENCH_ADVICE_SOURCE_BRIDGE_20261024.md#2026-10-26-paper-snapshot-明確傳至-workbench-背景顯示)及[Advice 狀態呈現 QA](../../06_qa/BALDR_WORKBENCH_ADVICE_STATE_CLARITY_20261027.md)。

AdviceComposer 另從同一保存結果 read model 投影逐股票篩選、Why Not 與流動性列到 Advice DTO；只採完全相同的 `stock_code`，不把排除股票的理由串到另一個建議。Workbench 選列後獨立顯示這些來源證據。Advice DTO 另以 optional 欄位沿用同筆保存列的規則分數、分數百分位與母體日期／大小、產業及行情值；百分位母體未提供時維持未知。卡片只作中性百分位描述，不將規則分數映射成信心或勝率。重複出現的共用限制集中在 Advice 區塊，原始逐股理由、限制與證據仍留在 DTO／展開詳情。沒有同股資料時明示未提供，不代表無反證或無風險；這些欄位與證據不參與 Policy、推薦排序或 action 決定，詳[逐股保存證據 QA](../../06_qa/BALDR_WORKBENCH_ADVICE_SOURCE_BRIDGE_20261024.md#2026-10-25-advice-保存結果逐股證據呈現)。

DailyInvestmentJourney 另以唯讀 EvidenceEventRepository 依決策日與 source ID 讀取候選篩選事件，並在投影摘要前精確核對 source snapshot ID；WorkbenchDailyEvidence 將同結果的流動性排除、screening pass／fail／missing／degraded／skipped 與 why-not 事件摘要放入收合的「每日來源詳情」。摘要保持事件數、唯一股票數與 `data_quality` 分列；缺 snapshot、缺事件、身份不合或讀取上限會留下警告，不推論沒有排除或來源已接受。這是查看同一每日候選結果的證據，沒有改動 Advice 的候選、排序或 action。

Advice 缺欄判讀卡的回查按鈕只沿 Advice DTO 的結構化 `source_result_id` 回開保存推薦結果；該欄位只在每日 read model 與 Advice 同一結果 ID／決策日／資料日對齊時填入。Workbench 再核對目前 daily candidate ID、股票與 fresh dashboard，Main 才呼叫 Recommendation exact open；canonical verified payload hash 可選附於 Advice DTO 及按鈕提示。自由文字 source trace 不用來解析 ID，缺 ID、日期／股票不符或 stale 時隱藏入口。此流程只回查原件，不補契約欄位或 Gate evidence；詳[Advice exact source 回查 QA](../../06_qa/BALDR_WORKBENCH_ADVICE_SOURCE_BRIDGE_20261024.md#2026-10-26-advice-缺欄列的-exact-保存來源回查)。

缺欄卡將同筆來源欄位與策略作者契約欄位分開：來源欄位只在同一個保存推薦結果有 exact ID 時提供回查；進場論點、失效條件、持有期間與檢視頻率若缺漏，明示只能在新合格回測建立新策略版本時由作者填寫。既有版本不補綁；新按鈕只透過 Main 切到 Backtest，不執行回測、不升版，也不回寫 Workbench Advice。新舊入口的條件與驗收見[Advice 缺欄 QA](../../06_qa/BALDR_WORKBENCH_ADVICE_SOURCE_BRIDGE_20261024.md#2026-10-27-workbench-advice-缺欄改為按欄位來源導引)。

Backtest 對新保存的單股 Research Run 升版時，criteria inspection 與 promotion 都使用同一個 Research Run Registry／StrategyVersionService。`PromotionReconciliationService` 再讀回版本 JSON 與 Registry backlink，核對來源 run、策略、參數和 Advice 契約 hash；只有兩側 identity 一致且狀態為 `synced` 才回報升版成功。讀回不符會留下 `reconciliation_required` 供後續查核；這是保存一致性保證，不等同正式 Advice 或 Gate 接受。

RecommendationView 另提供使用者明確觸發的 canonical 保存結果 handoff：只發送單一 result ID，Main 由 WorkbenchSourceService 重新 query/readback，核對 canonical payload/index integrity、execution/result ID、schema revision、推薦列及原始 decision/data dates，再以 `research_only=True` 組成 Professional Advice。Workbench 把其顯示在獨立、記憶體內的 `ManualSavedResearchLaneDTO` 區塊，不寫入 `WorkbenchDashboardDTO`，不覆蓋 scheduled Advice／DailyInvestmentJourney，不接研究決定 writer。拒讀 legacy、缺日期、schema／hash／身份失配；明選 lane 清除或 app 重啟後不保留。此路徑保留原日期並強制 RESEARCH，不代表 Gate 1、正式來源或 PIT 通過。

<a id="daily-decision-desk"></a>
<a id="4-daily-decision-desk"></a>
## 即時行情觀察

`RealtimeMarketService` 以既有 `load_fubon_readonly_runtime` 與富邦 SDK 登入取得行情設定。SDK 2.5.0 連線逾時可能持續佔用 GIL，因此登入與 init_realtime 握手由獨立子程序執行，逾時上限 12 秒，關閉、重新連線或清空訂閱可取消並回收子程序。行情傳輸設定只透過匿名 pipe 傳回，訂閱變動不提前縮短重連退避。股票 `aggregates`、加權指數 IX0001 的 `indices` 和焦點商品 `candles` 走單一 Normal WebSocket；指數頻道使用來源微秒時間戳確認交易日，欠缺漲跌與成交量欄位維持未知。當前股先以有逾時的 REST 查詢取得五檔與一分 K，自選名單以兩市快照補尚未收到的列。每個訂閱使用獨立識別，換股、退訂確認、連線世代與焦點世代用於拒收遲到資料；斷線使用遞增間隔重連，連續失敗後等待使用者重新連線。離開行情頁先退訂，五秒內返回可沿用連線，關閉主視窗則要求服務結束。

來源行情只保留於有界記憶體快取，UI 以 250 毫秒更新焦點五檔、500 毫秒更新自選表。資料日、富邦快照或串流、試撮與本機接收時間分開呈現。分鐘圖使用隨包離線 TradingView Lightweight Charts、本機資產與網路請求攔截。新資料只供行情畫面，既有報告、策略、回測、Portfolio、正式 SQLite 及已保存快照仍依各自來源與權限。富邦 SDK 曾在 2.2.8 的本機環境連線，其他版本及固定 EXE 需各自驗證。

自選頁與看盤頁以明示 watchlist ID 同步，讀取與精確移除、查看狀態、保存來源及批次送出皆沿同一組；切組使舊 worker 的讀回失效。個人 JSON COW 啟用後列出 SQLite 中各組並維持預設組別的來源別名；新組使用不覆寫的唯一 ID。看盤最多同時使用 51 檔 `aggregates` 與焦點一筆 `candles`，訂閱額度錯誤停下並等待使用者重試；REST 429 維持 60 秒等待。Yahoo 大盤由另一唯讀背景輪詢服務提供，離頁不再發起下一輪，已在途呼叫結束後丟棄舊世代結果；輪詢時間只是本機取得時間。較長分鐘 K 在展示邊界按台北時間聚合，已知缺量不補零。

## 工作區責任

主視窗在首次顯示回測工作區時讀取推薦組合回測歷史。Runtime 工作區顯示時立即讀取狀態並啟動輪詢，隱藏時停止輪詢。

| 層 | 主要責任 | 不負責 |
|---|---|---|
| `ui_qt/` | 收集參數、送出 application 請求、顯示 DTO／圖表／狀態、工作區導航及 worker lifecycle | 評分、策略、撮合、資料資格判斷與直接維護正式資料 |
| `app_module/` | 組合 use case、選擇來源、整理 DTO、管理保存流程與服務協調 | 持有 UI 狀態或複製領域計算 |
| `ui_qt/workers/` | 在背景執行長任務，回報進度及結果；透過取消與請求世代拒收過期結果 | 成為資料或決策權威 |

View 只把已驗證的 application 結果投影到畫面。來源、時間、狀態不明時保留 unknown／degraded；呈現層不補值、不把研究訊號升級為正式 Advice。

## 主要資料流

### 更新市場資料

```text
數據更新工作區
  → UpdateService／來源更新服務
  → TWSE、TPEX 或其他明示來源
  → raw CSV／市場 SQLite sync
  → 技術指標 job（由父程序單一 writer 發布）
  → 更新結果 DTO 與來源品質提示
```

更新步驟與錯誤處理由 `app_module/` 的服務與 `ui_qt/views/update/` coordinator 分工；UI 收集日期、來源與選項，不能繞過明示 write path。狀態與詳情查詢保持唯讀，SQLite 不存在或不可讀時顯示 diagnostics。

### 市場觀察與推薦

```text
既有 market frame／來源 observations
  → application composition 與 RecommendationService／ScreeningService
  → decision_module 的 regime、screening、scoring 與 reasons
  → recommendation／Decision Desk DTO
  → 市場探索、推薦分析與 Workbench 呈現
```

服務先依決策日、資料可得日與來源資格界定輸入，再執行計算。Recommendation 結果保存來源、設定、母體與負面證據 metadata；畫面、報告與重開都讀取已產生或已保存的 DTO，不在 UI 重新評分。

Decision Desk 的市場廣度由每日行情 SQLite 計算；僅在方向欄無法解析時，診斷器才讀取 hash-verified 官方日行情 custody，並以代碼、變動額、收盤價與成交量精確比對後分類空白方向符或官方排除狀態。Evidence CLI 將讀取根與本次可寫 output root 分離，dry-run 使用 scratch 時以 `--market-quote-custody-root` 指定只讀行情來源；不將 scratch 當成缺件證據，也不寫入正式快照。UI 可將快照中已有的分類分母與排除數呈現於廣度圖卡。驗收見[MarketSessionCadence／breadth QA](../../06_qa/BALDR_MARKET_SESSION_TEMPORARY_CLOSURE_CADENCE_20261026.md)。

### 研究與持倉

回測、批次、最佳化、Walk-forward 與推薦組合回放由 application service 協調 `backtest_module/` 與既有策略；UI 呈現結果或提交保存請求。持倉管理把手動帳務、使用者聲明研究持倉與 paper research lane 分開；名稱相似不代表來源身份可互換。見[決策、研究與 Portfolio 分冊](decision_research_portfolio.md)。

Portfolio 的「配置研究封存」沿 Main 中央私人 store route 注入既有情境 repository；明選帳種／帳本／artifact 後可重開、研究新 target 及另存。這條舊證據研究路徑與當前手動帳刷新獨立，返回個股核同 artifact，worker 於 native finished 後才釋放；操作與未完成界線見[手冊](../../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md#配置研究封存與另存假設)。

Research Lab 的 Paper 保存快照查找使用可選的外部 artifacts root；根目錄未設定或無效時，只停用 Paper 查找，不阻斷其他研究工作。版本來源沿用 Research Lab 的策略版本選取，查找仍需明示策略、版本、帳戶命名空間及含時區的截止時間，不自動改選最新版本。查找先列出最多 200 筆有限候選並明示截斷，再由使用者選取保存快照讀回卡片；不自動挑選最新項目、不建立或更新保存資料，也不授予候選驗證或績效資格。關閉工作區時會合作式取消未完成查找，並拒收過期回覆。

## 研究畫面與保存身份

價格選股在正常Main的下鑽沿既有PriceV1 reader-issued stock與selection：`DailyMarketResearchView`通過原query／頁核驗後發`priceStockResearchRequested`，Main呼叫`StockResearchWorkspace.show_price_research`，不轉成一般report context或查最新價庫。既有詳情視圖核stock／row／snapshot／source／選取身份，僅把最多120列保存OHLCV投影到原圖表與明細；五規則與unknown照原件呈現。工作區以stack隔離一般報告／H20和原價格來源，返回由`restore_price_research_origin`沿原`restore_origin`恢復頁與選取；非Main宿主保留dialog。未修改來源、保存schema、指標計算、來源用途或歷史PIT，工程驗證見[Increment118](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment118-price-stock-workspace)。

F07後續Source在Main組裝時，將同一`PinnedStockResearchNoteService.source_read_scope`交給收藏controls與價格view。factory於排程前擷取，僅在原full-reader worker內啟用；錯誤／取消亦退出範圍，generation／選取／晚到／關閉守衛不變。查詢、翻頁與單股投影不新增scope。這只重用repository發行的有界語義證明，每次原件仍fresh，新程序冷驗；完整旅程與固定包界線見[QA163–168](../../06_qa/BALDR_THEME_DAILY_QA_20261018.md#f07語義證明範圍qa163164)。

Main的日曆接受配置沿原`ApplicationSettings`→BacktestView→result_panel→Registry controller。明示外部path／SHA只載入已有的兩市場typed用途接受，來源家族在binding與pin分別核對；不讀batch、不自建接受或選latest。Main複製caller設定並固定本視窗接受tuple；缺設定或讀取失敗只停用daily用途，錯誤跨模式保留。原worker native-finished、世代／pin／metadata重驗及關閉取消流程不變。配置與時間契約見[每日來源契約](../../03_data/DAILY_SOURCE_SNAPSHOT_CONTRACT.md#tpex年度股票日曆候選解析)。

市場研究畫面消費具來源版本、日期、母體、方法與 hash 的 snapshot／manifest。Daily Research、候選摘要、研究書籤與跨頁投影沿同一已核驗來源和 query；readback 按保存的 source identity 重開，不搜尋 latest、不在 UI 重算指標或重新執行 producer。來源缺件、修訂、方法不相容或日期不可判定時保留 unknown／拒絕，不能套用舊投影或改讀一般即時行情。

原生個股排名是獨立研究來源，須以已驗證的 feature snapshot 與明示母體作 parent。原排名發布者、reader、每日研究 consumer 與 pinned 個股 context 保留同一 manifest／artifact 身份；版本化收藏保存方法、比較窗、母體、排序與所選股票。舊 v1 收藏維持原 bytes／identity 語意，rank context 走明示 v2。另開 latest 個股研究是不同路由，不改寫原收藏；收藏也不造新的 Recommendation `result_id` 或持倉 ledger。

保存母體的多 artifact reader 只有在呼叫端明確 opt-in、且原 TaskWorker 能發行綁定原 worker／取消 event／callback／執行緒的一次性能力時，才可使用合作式取消 probe。能力 claim 只可成功一次；callback、執行緒或封印不符時不提供 probe，該次 claim 已消耗並退回序列讀取。只有明確支援此能力的 task 可取得它；取消 callback 存在但 reader 沒有該能力時不得平行讀取。合格讀取最多保留 8 個未完成 future，結果與回呼依原 artifact index 順序消費。取消或錯誤時停止提交後續工作，並等待已啟動讀取自然收尾；不強制終止 worker／future，也不把取消當成 rollback。

固定篩選 preset 和 multi-method summary 是唯讀投影，只讀已發布候選與完整 declared denominator，不新增資料來源、打分方法或正式資格。現行條件若來自同一方法家族，不按不同均線數量冒充獨立證據家族；跨來源／跨方法資料不足時留 unknown。使用者確認後才可把來源和 query 存入既有收藏；單純套用 preset 不改變收藏的方法身份。

保存的 Recommendation 圖表使用原次 request 的 prepared market frame、選中範圍與同次指標，不讀最新行情、不補算缺失均線。Stock Research 的切股、返回及 viewport 投影都要先核 source/context/generation identity；來源變更或過期 worker 回應不能覆蓋目前選取。共用狀態顯示 helper 只翻譯已知狀態，未知值保留原碼與明細，不改 DTO/domain 資格。

## 邊界與導覽

技術封存恢復沿 `technical_source_copy` 的closed映射及原strict reader。恢復期間可保留初次完整SHA已驗的原件bytes，每檔最多256KiB、總計最多384MiB且不超過原複製預算；中途讀取仍核預期SHA與身分，開始寫入前及發布收據前重新從實體來源／目的讀取完整清冊與SHA。一般複製與收藏的封存檢查預設不保留這些bytes；不增加I/O執行緒、程序或Root Job上限。這是既有首次設定的內部讀取修正，是否解除600秒阻礙另依[具名QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment140-archive-byte-reuse)，不授整包可攜或P14接受。

`trial_first_setup`保留v1讀取，v2才允許明選月營收封存及單一市場狀態歷史原件；兩者沿原件SHA複製，不接評分或重建原數值。來源及資料副本於設定發布前再核，預設正式根的拒寫不因DATA_ROOT環境值消失。provider專用key不寫入共同config，由啟動器明選環境；月營收資格及可得小時仍由原個股public reader裁決，首次設定的bytes核對不替代來源接受；固定包實際出口見[141 QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment141-full-trial-exe)。

- QWidget 不直接查詢 Runtime store；Runtime Observatory 顯示透過 application／Runtime DTO 注入的狀態。
- 保存後重新開啟結果時，應按保存 identity、版本與 source pins 讀回，不隱式改讀最新資料。
- 產品操作與安全限制以 Manual 為準；架構契約不代表按鈕已開啟、資料來源已接受或 Gate 已通過。
- 舊相容錨點 `system_architecture.md#4-daily-decision-desk` 仍由目前架構首頁導向本節。

P02補完候選在推薦結果來源分頁新增「官方條件與價格研究」，保留既有官方市場條件頁與V1收藏。新頁使用同一sealed V3 group的四組與價格facts，價格作共通AND、全域排序後分頁；Main按V1/V2 typed envelope選相對應的Watchlist writer／reader與頁面，拒絕restore時保持目前workspace。指定合成257股／雙parent的Main父→新PID已有限驗證，來源／歷史PIT／真N／Native／EXE及完整Gate另判。操作見[官方條件與價格研究](../../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#官方條件與價格研究)，證據見[本輪QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md)。

題材頁後續Source的股票反查只使用已讀snapshot.mapping與既有成員索引；選項攜snapshot identity／股票／鏈／題材，定位核同版本及成員代號後沿原stockSelected。公開signal、DTO、Main與reader不改；不新增來源查詢或跨版本快取。
