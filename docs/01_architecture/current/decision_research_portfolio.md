# 決策、研究與 Portfolio

每日推薦排程以執行前固定的 Quick 上市、上櫃同日清冊界定候選母體，再按原上限執行推薦；postprocess 仍逐股及大盤重驗同次來源身份。當日清冊缺失或重複時拒絕，不從舊日行情推定當日來源。研究、PIT 與自然執行資格分開判讀；操作見[每日推薦](../../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#每日推薦名單)。

每日推薦學習的 `main()`、CLI 參數、模型學習與頂層排程協調仍在 `scripts/scheduled/run_daily_recommendation_learning.py`。下列內部模組位於 `scripts/scheduled/recommendation_learning/`。

次日開盤至第 20 個官方交易日收盤的研究原型預設關閉。隔離路徑以原來源契約重驗凍結特徵、以精確行情 bundle 核驗進場與終點，保存獨立研究候選並提供重算驗證；結果為未扣成本的價格毛報酬，不表示成交、歷史 PIT 或訓練資格。每次最多處理四份到期計畫，資料缺失保留 pending；銀行獨立研究模式與完整自然成熟仍未驗收。範圍及原始收據見 [H20 原型 QA](../../06_qa/H20_NEXT_OPEN_RESEARCH_20261230.md)。

| 模組 | 職責 |
|---|---|
| `capture_identity.py` | Capture 身分、請求指紋與跨 Capture 比對 |
| `natural_outcome_samples.py` | 已核驗自然結果的樣本轉換、去重與衝突 |
| `active_model_monitor.py` | 現行模型 Capture、成熟證據、訓練列與績效核驗 |
| `natural_research.py` | Capture 保存與收集、自然研究樣本和證據的讀取 |
| `cost_scenario_custody.py` | 既有成本情境、候選封存與互斥條件 |
| `source_binding.py` | 來源契約、同次保存快照與進場價證據 |

原入口保留既有匯入名稱與函式簽章，在呼叫時把目前的核驗依賴傳入各模組。收據、雜湊及 PIT 規則沿用原契約。

保存個股報告的基本面及籌碼頁只消費保存投影，月營收、季報、法人、信用、集保與分點不沿即時歷史 reader 補入。一般報告的候補讀取使用報告 `as_of`。月營收視圖逐期保留來源、版本、品質和期間口徑；只有兩期具備相容證據才以 Decimal 計算增率。

個股報告在同一次讀取內共用唯讀 SQLite 連線及已解碼的快照。採用每日特徵前，對同一 pin 重驗 manifest、逐股原件雜湊及行情／指標輸入指紋。Current-Restated ML 查詢先核對登錄與候選中繼資料，再從最新候選開始核驗行情投影和模型 bundle，依既有條件退回已核驗的較早候選。

一般個股報告的標準 Portfolio provider 以同一次持倉投影取得選中持倉與總投入，避免同一次報告重讀交易並混用兩個版本；下一次報告仍重新讀取。自訂或覆寫原 provider 方法的呼叫端沿原個股、組合兩次入口。總額無法計算時仍保留持倉並省略 exposure；這不授歷史持倉、行情新鮮度或正式交易資格。[B02 QA](../../06_qa/B02_STOCK_REPORT_DIAGNOSTIC_20261207.md)

歷史推薦 replay 在現有日期 cutoff 與候選限制內一次建立逐股位置索引，再依原先首見順序交給 scorer；每股資料與來源核驗不因分組跳過。四均線策略驗證日期索引後會排除全空的舊日期別名，部分無效的日期仍拒絕；既有保存結果及來源身份不重算。[B06 QA](../../06_qa/B06_REPLAY_DATA_PREPARATION_20261207.md) · [B08 QA](../../06_qa/B08_MA_BACKTEST_DATE_ALIAS_20261207.md)

次日開盤回測的等權重基準共用已準備的行情。每次再平衡按原本的 PIT 規則，以可得行情的最晚日期查找凍結推薦；查無對應名單時該次不建新單。基準以自己的再平衡日期記錄快照，並獨立維持現金、持倉與成交。

Research Run 的原條件列由 comparison service 建立，服務與 UI 以相同條件判定相同、不同或未核齊。原成本為空且儲存欄為零時保留未知；可核驗的零仍按零比較。顯示層保留既有 run 類型、資料身分與比較資格限制，不修改保存結果。

2026-11-16 後繼 UI 調整：持倉清單與選中個股快覽在寬版並列、窄版上下排列；搜尋及快篩只影響目前清單，排序後重新套用且隱藏選取列時清除選取。研究時間軸先呈現保存來源身份和追蹤狀態，再顯原文；只有結果 ID 時標示待核對，不推定結果已連結。回測在足夠寬度時並列設定與結果，這些改動不改帳本、回測計算或保存來源契約。以上為後繼原始碼，不代表既有固定 EXE 已更新。

## 綜合選股共用工作流（後繼原始碼）

四維自訂篩選的唯讀查詢引擎將日線的 `YYYY-MM-DD` 與 `YYYYMMDD` 資料鍵對應至交易日，再依基準日選擇行情窗口。PE／PB 依 `as_of_date` 及 `available_date` 雙重截止，採當時已可得的最新估值及修訂。月營收依可得日截止。日期缺失或無效時保留缺件。分段讀取共用同一 SQLite 快照，先依日線建立候選母體。條件所需資料用於缺件統計與逐層漏斗，僅供顯示的營收與估值在入選後查詢。估值優先以代號及日期索引搜尋，保留舊格式與同順位修訂順序。營收連增月數只在啟用該條件時計算，數值及漏斗沿用 Decimal 與既有定義。

未指定基準日時，同一條唯讀連線取得日線基準日及篩選資料。日線、技術指標與法人可用日期索引取鍵，技術與法人日期維持 SQLite 原有正規化。遇到重複的歷史日期鍵或排序相同的法人日期，沿用既有查詢以保留結果順序。

日常「每日推薦」讀取排程保存的研究結果。決策日期取自然排程時鐘，行情日期取保存 cutoff，顯示沿原名單順序。Windows 推薦 snapshot 在凍結決策時鐘前核對共用官方日曆的快取範圍，缺失或到期時沿既有有界 capture 與 create-only 檔案刷新。重新核驗仍依其實際可得時間，來源驗證失敗會阻擋當日推薦。

研究訓練的一次呼叫入口 `fit_owner_t_plus_one_natural_research_from_database` 依完整樣本建立各日清冊，於同一唯讀交易取得來源，並在交易結束後設定評估時鐘；只消費既有收據，不啟動排程。

`scripts/research/owner_research_allocation_teacher.py` 另提供研究用配置 teacher 介面：以完整候選清冊核對同日母體，在建立共同目標前移除降級與未知股票。若原有持倉包含被排除股票，因既有 teacher 需要該持倉的成熟 outcome，介面直接拒絕，不將該股票偷偷放回候選。結果綁定母體及批次身分並標記非正式、非歷史 PIT；呼叫端仍須核驗 outcome 收據。此介面尚未接入 Portfolio assembler 或訓練 shards，不代表正式 Portfolio 訓練已排除降級資料。

`scripts/research/owner_research_training_fit.py` 提供明選的現況自然結果 T+1 研究訓練入口：先核完整來源與結果收據，再以同一決策日完整代碼清冊和正式月營收唯讀快照排除 degraded／unknown，接著才交由原研究訓練器。多個決策日以同一 SQLite 唯讀交易產生批次身分，拒絕跨批混用；可見資料沒有改變時重用逐股投影，仍分別綁定各日決策時鐘。逐筆記錄本機實際讀取開始及完成時鐘，評估時點不能早於讀取完成；這兩個時鐘不代替 Owner 假設的歷史可得時間。單月 observed 可用不等於去年同期已可計算；選擇 YoY 時須兩期均可計算。逐日來源事實、日曆判定、排除清冊和結果 hash 綁入研究 lineage，特徵觀測晚於 09:00、來源日或母體不符均拒絕。測試中的收據為隔離 fixture，learner 與來源 lineage 實際執行；真實資料端目前只完成月營收母體唯讀核對。此入口不接 UI 或排程，非 PIT、正式訓練或晉升資格；既有 Portfolio teacher 的 08:30 合格母體仍未接品質排除。

綜合選股工作區透過 `ScreenerWorkflowProvider` 取得價格母體、複合股價與月營收來源頁的唯讀狀態投影和既有控件定位；來源頁仍負責核驗、查詢、結果、取消與身份核對。投影分開保存結果版本與清單候選身份，身份不足時關係維持未知；相同決策日不代表同一版本，也不代表行情或其他來源資料日相同。價格母體使用先核驗再查詢的導覽，複合股價與月營收可先設定條件並由來源頁核驗查詢。固定摘要及來源、條件面板不自動選版本、核驗或查詢，明確重查動作沿用目前已核驗來源。技術母體的一鍵組合由同一 strict session 在使用者觸發後計算，時間採 Owner 核准的 T+1 研究假設，並不改寫原 source clock 或授予歷史 PIT；來源不完整、日曆未知或尚未到時不彙整。其他來源仍須提供同版完整母體與合適的時間契約。

固定摘要的版本列使用結果投影的 `ScreenerVersionIdentity.identity`。來源核驗入口記住返回的檢視，回到綜合名單時仍由原快取身份守衛判斷能否保留名單與選取。回訪本身只切換檢視，不重新套用條件。

## Broker Flow 訊號計算

`BrokerFlowDashboardQueryService` 先將讀取事件聚合為每檔 `StockFlowAggregation`，再交由 `FlowSignalEngine` 產生訊號。引擎每檔只遍歷一次事件，同時計算每日淨量及目前總淨量方向的分點淨量；連續流向由每日淨量的新到舊序列判斷，sparkline 則重用同一份每日淨量並由舊到新輸出。此為計算路徑優化；事件缺值處理、品質計數、來源日期範圍、整數加總、Decimal 信心折減、分數／標籤／理由及輸出順序保持原契約。合成 A/B 與證據範圍見[FlowSignalEngine 單趟掃描 QA](../../06_qa/BALDR_FLOW_SIGNAL_SINGLE_PASS_20261027.md)。

## Stress 已保存逐列資料的讀取邊界（M123）

`PortfolioStressHistoryRecord` 在構造時驗 canonical `payload_json`／SHA-256 及索引欄對同份 Stress v1 payload 的情境、狀態、計數、金額與研究用途一致；read service 遇不一致會降級，不把索引欄當可信逐列資料。`project_position_rows()` 只投影已保存 payload，不查今天的 PortfolioService 或行情、不重算金融公式，保留原數值文字與列序。新結果 v1 可選帶 `position_id`／`portfolio_id`；舊 payload 缺身份或報價欄顯未知，`positions` 缺欄與明示空陣列分開，部分缺價代號不補成壓力結果列。Qt 歷史表使用隱藏 record ID 對回原件，逐列以保存列序對回同列 hash；索引與 payload hash 只證明本地保存一致性，不授來源可得時鐘、PIT 或正式交易資格。限定驗證見[UX 實作 QA](../../06_qa/BALDR_OPUS_UX_IMPLEMENTATION_CLOSEOUT_20261023.md#m123-已保存-stress-逐列來源回訪)。

## Portfolio 籌碼監控的展示邊界（後繼原始碼）

`PortfolioChipService` 的空摘要保留原數值欄預設零，同時以 `lots_available=false`、`usable_event_count=0` 表示沒有可用股數事件。`PortfolioView` 在展示邊界先讀這些明示有效性欄位：無可用事件的風險評級、連續天數、淨量與集中度顯「資料不足」；有事件的原值零仍顯零。原累計買賣股數明確為零時，集中度沒有分母，僅 UI 顯資料不足。分點明細保持原 service 列，空列以短提示取代空表，有列以有界高度和表內捲動閱讀；未選持倉會清舊列。這不改籌碼聚合公式、`risk_reasons`、來源資格、持倉帳或交易流程；具名驗證見[實作 QA](../../../output/tasks/baldr-opus-ux-implementation/QA_RESULTS.md)。

月營收全用途後繼Source新增研究service，將官方原公布YoY／MoM百分率與需精確單位的金額分流，經逐用途policy與原件resolver後供比較、篩選及分市場shadow因子排行。歷史TTM／三月趨勢要求唯一連續月窗；capture-as-of研究不等於正式PIT。回測／ML逐cutoff及Paper／Forward月營收feature另核，不把營收作行情／現金，不更動正式權重或模型Promotion。實作／驗收界線見[全用途契約](../../03_data/MONTHLY_REVENUE_FULL_SCOPE_CONTRACT.md)與[驗收](../../06_qa/MONTHLY_REVENUE_FULL_SCOPE_ACCEPTANCE_20261021.md)。

V2 保存時報告及原價格詳情的另開最新入口由 Workspace 統一發送原 context，Main 建立獨立的一般查詢與只讀歷史返回 token。新 context 不帶原決策日、資料日、result ID 或來源 pins；Timeline 返回重讀同一 entry，其他價格返回以原 selection 執行 strict reader，保存報告核 canonical 與 identity。背景回傳須仍是同一 frame、股票查詢、頁面與 route；離頁、另開查詢或 shutdown 後不恢復舊畫面。此 UI 回訪不寫 Journal、不變更金融資格；固定 a65 EXE 未含，限定驗證見[V2 QA](../../06_qa/BALDR_V2_PRODUCT_ACCEPTANCE_20261020.md#選股保存與歷史返回qa130起)。

PaperPortfolioBaselineService 只從明選保存推薦建立 research-only 配置研究輸出，不建持倉帳。候選轉換對總分與收盤價要求有限 Decimal：缺失、null、布林、非法文字及NaN／Infinity均在配置前拒絕並指出欄位，不以0補值；明確觀測0仍交原配置政策診斷。既有日期、政策與精度不變；CLI在build成功後才寫輸出，無效來源不新建或覆寫研究檔。QA128限定回歸已驗；此契約不授合法Paper標價、現金或績效資格，固定a65 RC未含。


研究時間軸的證據對照先由 `ResearchTimelineService.read_evidence_baseline()` 重讀所選原件並逐欄核對，再以新的當下研究 context 讀取目前來源；手動筆記另核唯一修訂，價格收藏重核來源，報告沿原封存投影。對照 DTO 只保存展示文字及限制，不修改 Journal、Forward、帳本或來源用途資格；沒有封存的行情不由現況回填。入口與取消／過期回應責任見[目前工作區](application_and_workspaces.md)。固定 `412ca3e5fe4f` EXE 不含此後繼原始碼增量；新 `a65d2b2b4fd5` RC 已限定驗證正常 frozen Main 保存／fresh 對照與原 Journal／來源保持，資格邊界不變。

時間軸「檢查 Paper 條件」只重核同一筆明選原件後展示其來源身份與保存文字。Main 以 `read_evidence_baseline()` 背景驗證原件，對話框只讀；漂移、缺件、過期結果或關閉均不套用。現階段缺少把原件精確映射至 generic candidate/account 的建帳流程，以及驗證同日合法 mark/cash 的完整產製流程，故建立帳戶控制項停用；唯讀跳轉查看既有 Paper 狀態不改帳本，返回仍回時間軸。EqualWeight 是 benchmark，策略空倉 500K seed 僅屬既存 exact 帳戶，均不構成此原件的 candidate／資格。沒有原件、Journal、帳本或資格寫入；此 source 增量經 QA124／126 限定驗證，固定 `a65d2b2b4fd5` RC 不含。

V2 Registry 比較讀取邊界由 UI 傳入已載回 metadata 的 run 類型。僅明確 `single_backtest` 允許把 broker 原保存的 `equity` 投影為比較內部 `portfolio_value`；此轉接只對副本改欄名，不改 Parquet、原值、日期或成本／指紋契約。雙權益欄歧義及缺件仍拒絕，非單股類型不借用此轉接。標準化仍沿既有 Decimal 計算與明確日期交集，不補齊缺日。

## research07顯示與保存增量

saved_price_moving_average_chart只投影最多120筆已核保存價格，各日以原收盤前綴20／60筆及獨立Decimal context計算顯示用SMA；缺收盤重暖機，hash綁所用原列。結果只進原來源圖，不回流策略／篩選或填補原保存指標。績效比較與逐日訊號對照沿原分離reader，UI分別命名並展示原拒絕原因，不以完成交易筆數新增訊號門檻。

PinnedStockResearchNotesService.delete_note_family精確核明選note與整體修訂鏈，以Journal現有ACTION_REMOVED追加單一整篇tombstone；current head CAS避免併發覆蓋，重試必須核原事件與有效刪除。widget送出不可取消寫入、以generation隔離晚到結果，回執後只重讀Journal清單；未保存草稿與其他家族保持。

本冊涵蓋目前的 Recommendation、回測、研究證據與 Portfolio 責任。產品能力與 Advice 契約以 [Product Roadmap](../../00_core/PRODUCT_ROADMAP_POST_REFACTOR.md) 為準；工程 Gate 及驗收標準以 [6M Roadmap](../../00_core/ROADMAP_6M_ENGINEERING.md) 為準；現況只看 [Snapshot](../../00_core/PROJECT_SNAPSHOT.md)。

## 模組責任

### 保存策略的逐日訊號對照

`strategy_signal_context.py`從正常單股同次executor輸入擷取研究窗OHLCV、日期與解析政策，以canonical十進位文字及SHA保存；原策略各自的暖機列不納共同窗。沿typed策略／next-open欄名優先序辨認中文及英文，同時存在而值不同的別名拒絕，不任選或補未知。原execution qualification另綁context schema／SHA，再沿既有rule card與結果身分核對；不改撮合、金融計算或舊run。

`saved_strategy_signal_comparison.py`讓原完整性port每筆只載入一次，從`SavedStrategyRuleCard`新增的內部execution／context JSON投影2至5筆不同具名單股策略；原`to_dict()`與規則dialog契約保持。整個股票、提交窗、逐列價量／日期及解析政策須相同，不能用日期交集、原整段暖機指紋或目前行情代替。三態AND比較原ready與signal，分列策略／家族計數；缺上下文舊run、來源漂移或取消不發布對照，績效與歷史PIT旗標保持false。

正常Registry沿原結果頁捲動區連接`SavedStrategySignalCompareWidget`，背景讀、100列分頁與原規則dialog；選取／metadata變更清舊結果並取消，晚到／關閉不重貼。對照用獨立可捲動表格視窗，關閉回原選取；「開啟已讀對照」只開同一讀取DTO。來源Main正常保存／返回／fresh及同版交付狀態見[133 QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment133-saved-signal-comparison)，操作見[策略訊號對照](../../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#保存策略逐日進場意圖對照)。這是原P07/P08的研究可讀性出口，不接受來源權威、日曆完整、有效績效、完整F22或三面向共振。

### 三段轉折收縮的同次保存

`baldr_vcp_contract.py`保存Root預宣告的自有研究規格，`BaldrVCPExecutor.generate_signals()`只在右方觀測齊全時確認轉折，使用原欄位scalar、Decimal SMA及跨乘輸出逐列觀測／意圖。固定策略已加入原StrategyRegistry；`vcp_execution_source.py`只載入一次行情，最多保留160前置列、向前365日，不在測試前下單。沿原BacktestService／Broker產報告與Research Registry保存，不另設撮合或金融writer。敏感度變體不註冊、不冒用固定策略版號。

`vcp_rule_card.py`以獨立execution schema與parameter contract綁同次12來源SHA、輸入／成本、runtime、窗口、OHLCV／均線／已確認轉折、收縮量能及一次性事件。reader核保存列彼此一致，窗口齊全時核原五列極值與回落量和；保存邊界外不補抓，不查目前executor或Registry重算。未接受模式在讀行情前拒絕，晉升保持禁止。來源及固定124正常Main／fresh、同版輸出與尚待Native的出口見[Increment124 QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment124-vcp-integration)。

共享`BacktestService._load_price_data()`辨識合法千分位後才沿原數值邊界處理；整數股數與缺量保持object／整數而不先浮點化，CSV明讀原文字。新資料manifest及保存規則來源列出`historical-price-numeric-text.v1`，來源SHA／fingerprint保存當次版本；不寫行情庫、不遷移舊run，也不授原float DTO完整精度或歷史PIT資格。固定121仍保持原bytes，凍結規則見[原計畫§5.7](../../superpowers/plans/baldr_product_completion_plan_20261006.md#57-vcp-three-contractions)。

### 保存結果的根路徑綁定（開發分支）

`ResearchRunService.load_run_data()` 對未宣告 portfolio result marker 的 Registry run，先核 metadata 的兩個絕對路徑等於目前 `research_run_parquet_dir` 下該 run 的 final path，拒絕根內檔案／目錄連結或 reparse，然後交原 `_ArtifactReadRound` 核同份 bytes 的 SHA、預算及取消。只複製索引後仍可讀舊根不構成搬移；沒有 root alias、metadata 改寫或來源資格變更。marked portfolio sidecar 沿原獨立路徑契約；legacy repository 不在此變更範圍。驗證與未完成可攜出口見[Increment122 QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment122-registry-root-binding)。

### 布林帶寬低點突破的同次保存（開發分支）

原P07進階研究以獨立`baldr_bollinger_squeeze_v1@1.0.0`沿既有StrategyRegistry／BacktestService／Broker接線；因果指標邊界產出BBANDS30，executor只以Decimal跨乘核前列20列帶寬低點、真突破與原20日含當日量比>1.5。它不等同VCP，亦不改舊布林策略或來源權威。typed producer只載入一次、最多保留50前置列，同次封存10來源SHA與帶寬／量能／前列／訊號。新execution schema與parameter contract明確分版；readmodel核保存內部一致性，不查目前Registry或重算。

保存與reconciliation均拒研究晉升；未核批次／最佳化／Walk-forward在入口拒絕，獨立推薦回放仍沿原Profile。121固定EXE與來源Main／fresh已限定驗同次保存及金融輸出一致，120原包保持；Native與來源／PIT／績效仍待。凍結定義見[原計畫§5.6](../../superpowers/plans/baldr_product_completion_plan_20261006.md#56-bollinger-squeeze)，使用方式見[研究手冊](../../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#布林帶寬低點突破研究開發分支)。

個股目前基本面可消費明選的`OperatingSummaryReportProvider`；原2330 v1、125三公司reviewed v1及132比較v1分開選擇，不自動升級。當期沿`StockFundamentalObservationDTO`保留H1累計、TWD／percent、來源SHA與成功批次小時；132另加可選`StockFundamentalComparisonDTO`，精確綁同一原當期列及獨立前期文件／可用小時，正常目前查詢才能取得。歷史as-of與保存研究上下文不套今日比較；歷史／聚合旗標保持false，不流入P07策略、P12決策擷取或績效比較。2382及其他未接受公司維持缺件，詳[具名營益資料契約](data_storage_runtime.md#具名營益目前研究版本)。

表內先列 UI、application 與資料存取入口，再列領域責任。九個工作區與 UI／application 邊界見[UI 與應用流程](application_and_workspaces.md)；產品能力與 Gate 仍依本冊開頭所列的 Product Roadmap、6M Roadmap 與 Snapshot。

| 模組 | 主要責任 |
|---|---|
| ui_qt/ | 收集使用者輸入、呈現 DTO／圖表／狀態、工作區導航與 worker lifecycle；不負責領域計算或直接維護正式資料 |
| app_module/ | 組合 Recommendation、Backtest、Research Run、Evidence、Portfolio、Position Health 等 use case、service、DTO 與 repository |
| data_module/ | 管理資料來源、reader／writer 與市場資料保存；由 application 明示注入及呼叫 |
| runtime/ | Runtime 狀態與事件服務；UI 經 application／Runtime DTO 消費，不直接讀取 Runtime store |
| `decision_module/` | 策略與評分契約、推薦排序、理由、篩選、Regime、Factor 與純計算核心 |
| `analysis_module/` | 技術指標、型態、訊號及其他分析計算 |
| `backtest_module/` | 策略模擬、台股撮合限制、成本、部位與績效分析 |
| `portfolio_module/` | Portfolio 領域帳務投影；服務組合、研究 read model 與 UI orchestration 位於 `app_module/` |
| `financial_module/` | 金額、比例、股數等核心數值單位 |
| `ml_module/` | 受治理的模型研究、校準與 shadow 路徑；不因 package 存在而取得正式推薦權限 |

<a id="entry-and-dataflow"></a>
## 入口與上下游

後繼M1的`TPExThemeFlowReader`依賴法人每日固定批次的typed多股public reader與原一次性TPEx diagnostics用途pin，產出既有`ThemeMarketInput.flows`；舊單股API仍回原DTO，無快取或第二套原件解析。caller提供同版映射確認的TPEx代號交集，單日投影保留三原net整數和、原股數單位與raw／每日雙pin／用途SHA，不混TWSE或將股數換為TWD。QA185–188驗原API／真舊898與新888列／原映射部分覆蓋及新程序；固定08原單股法人頁另可讀新10/19日報，但沒有新batch API。後續Source以flow-only v2 manifest組裝此adapter，沿原read_theme_research_snapshot簽名／DTO及原導航；v1價格版維持，v1攜institutional namespace拒絕。v2只依同版映射的精確tpex（上櫃）集合，市場衝突或無成員拒絕；不開價格DB。QA200為型別替身及既有回歸，201a真原件與202e正常Main3560→51796已限定驗證；09未含v2，不由port或日報UI通過推定完整M1。

題材後續Source的純presentation builder提供keyword-only `ascending=False`，不改原typed DTO或reader。UI排序方向只選同snapshot的高／低端純投影，完整coverage及原值守衛相同，不讀新資料、不寫Journal。排序以原Decimal／整數穩定比較，不以受ambient context影響的算術鍵改變順序；Main原context返回仍保留同一view，固定08已含、07未含，驗證範圍見[QA176起](../../06_qa/BALDR_THEME_DAILY_QA_20261018.md#題材雙向排行qa176177)。

後繼Source的題材下鑽攜`industry_theme_snapshot` context，資料日明標為題材版本日期，一般個股報告仍使用自己的行情日期。該context內換代碼先拒絕，回原題材明選成員才建立新context；返回核同一原身份。使用者題材筆記沿既有Journal ACTION_NOTE／CAS追加，實際保存時間與原資料日分開，不產生歷史決策或交易身份；契約見[題材研究](../../02_features/INDUSTRY_THEME_MAP_DESIGN.md#54-後繼呈現與研究筆記)。

Windows 啟動入口為 baldr_launcher.py；桌面主程式入口為 ui_qt/main.py。UI 收集條件並顯示結果，經 app_module/ 的 composition／use case 發送明確請求。Application 組合來源與服務，經注入的 data_module/ reader 取得資料，呼叫領域模組計算，再把 DTO 交回 UI。需要保存時走對應的 application／data writer；View 不直接讀寫資料根或重算領域數值。

| 工作階段 | 責任 | 上游與下游 |
|---|---|---|
| UI／工作區 | 收集參數、導航與呈現 DTO，管理 worker 取消及過期回覆 | 使用者 → ui_qt/ → app_module/ |
| Use case／composition | 選來源、組合服務、驗證身份與保存流程、組裝 DTO | app_module/ → data_module/ reader／writer 與領域模組 |
| 資料存取 | 依明示來源提供 reader／writer 與保存資料 | 由 application 注入；市場及研究資料流向 application use case |
| 領域計算 | Recommendation、策略／回測、Portfolio、分析與金融數值各由其模組負責 | 收到 application 傳入的契約資料；結果回到 application |
| Runtime 狀態 | Runtime subsystem 持有事件與健康狀態 | application 封裝為 Runtime DTO，再呈現在 Runtime Observatory |

此圖描述目前責任方向，不表示所有資料路徑均已接線或通過產品 Gate。特定流程的實際開啟範圍仍依 Snapshot 與具名 QA 收據。

## Recommendation 與 Decision

`RecommendationService`、`ScreeningService` 及其 composition 位於 `app_module/`；`ScoringEngine`、策略契約、`StockScreener`、市場 Regime 與 Factor 契約位於 `decision_module/`。資料 provider 由 application 明示注入，Decision 層不自行建立資料路徑或 SQLite connection。

推薦執行依各 provider 的資料庫路徑共用同次唯讀 SQLite 連線，執行結束即釋放。自然模式的每日月營收固定市場批次，首次讀取核驗整組原件，逐股讀取檢查檔案狀態。發布前若曾採用該批資料，須重驗整組原件與固定 pin；核驗失敗時停止發布。推薦頁首次開啟時在背景取得市場狀態，收到判讀或讀取錯誤後才開放執行分析。

核心契約如下：

- 正式推薦權重使用整數 bp，總和為 10,000；評分與金融核心精度以 Decimal／整數治理。
- 舊設定未指定 threshold mode 時維持 fixed；quantile 為明確 opt-in。quantile 門檻只使用 T-1 以前資料，暖機需要足夠歷史觀測。
- 當日 eligible universe 先固定，再計算橫斷面百分位；同分保留同一排名語意，母體不足時明確拒絕，不靜默改用其他模式。
- 策略／流動性規則依有效輸入正常排除候選時，保留 `status=skipped` 與具名原因，資料品質記為 `observed`；`missing`／`degraded` 用於缺值、無法計算或來源錯誤。資料品質標記不會改變策略門檻或候選資格。
- 新 factor 必須保存 `as_of_date`、`available_date`、來源版本、品質與 missing policy。晚於決策日或可得日未知的資料不能供當下決策使用。
- `PaperPortfolioReadinessService` 將 Paper snapshot 結構完整度與 freshness 分開。readiness v3 的 snapshot freshness 以台北 08:30 cutoff 和離線 `OfficialTradingCalendar` 核對 `latest_snapshot_date`；mark-data freshness 另外核對與最新 snapshot 身分相符的 producer status 逐代碼 `t_minus_one_visible_price` 日期及對應官方交易日 session。候選輸入即使日期匹配仍標為 `candidate_only`，status 缺列／代碼 coverage 不符／日曆不可讀則為 `unverified`。這些欄位不改 `ready/partial/degraded`、不證明正式排程已啟用或取得 formal credit；UI 不需逐卡重複日期，可保留摘要狀態與日期脈絡。
- 月營收診斷 pack 使用 `fundamental-revenue-pack.v2`：三月趨勢須為當期及前兩個曆月的唯一合格輸入；缺月標 missing／skip。新高只比較明示提供的前期月份（`provided_prior_months`），沒有前期回 unknown，不能稱完整歷史新高。YoY／MoM維持原Decimal比率，各衍生因子的可得日取所有消耗輸入最晚日、品質沿最弱輸入，並保存期別、原值、來源版本／hash與方法版本。歧義期別、未知可得日及非有限當期值拒絕；不改舊保存結果。目前只有原服務／CLI與合成Registry重開驗證，尚未接正常UI或ScoringEngine，來源用途與完整F12仍待，見[135 QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment135-revenue-calendar-history)。
- Candidate／shadow 輸入與 formal decision layer 分開。診斷、Research metadata、保存排名或負面證據不等於正式分數、Advice 或 Promotion。
- Regime 的 `date`／effective date 表示請求的判斷日；`details.source_data_date` 表示實際可用行情日，兩者不得混用。此來源日期隨 DTO／snapshot lineage 傳遞；缺日期或超過 cutoff 時，不得借另一個資料集補值，也不改變分類或 PIT 資格。

## 回測與研究時間軸

推薦組合的次日開盤回測以排序後日期索引取得各交易日的價格列，收到取消時可在建立當日列前停止。訊號、成交、現金帳及基準仍使用各自既有的決策日期與撮合契約。

next-open 單股撮合對一般且欄名唯一的標準 DataFrame，沿 pandas 原逐列 values 提供欄位查詢，省去每列 Series 建立；特殊欄名、子類或替換讀取函式時回退原迭代。逐日訊號、Decimal 成交成本、現金、權益、取消及來源身份契約不變；新保存件記錄修改後 broker 來源，舊保存件不重寫。隔離對照與限制見 [B08 QA](../../06_qa/B08_MA_BACKTEST_DATE_ALIAS_20261207.md#1208-next-open-撮合逐列讀取)。

Research Timeline list refresh reads one raw Journal snapshot under the store lock when its four production readers share the same `JournalService`; the manual projection and price, report, and theme decoders then work from those in-memory records. A failed shared snapshot falls back to the existing lane readers, while lane-specific decode failures remain isolated. This read-only reuse preserves the 500-entry display bound, lane ordering, and saved references; it does not write Journal records or change source qualification. Synthetic UI timing and parity evidence are recorded in [Research Timeline Journal Snapshot Reuse QA](../../06_qa/BALDR_RESEARCH_TIMELINE_JOURNAL_SNAPSHOT_REUSE_20261027.md).

### 計分策略的版本化因果輸入

三個原計分ID以1.1.0另立缺值方法，legacy baseline1.0及穩健／暴衝1.0.0保持。`StrategyRegistry.get_strategy_meta(..., version=...)`可唯讀查明示版本的原metadata，不建立executor；未知版本回None，不借目前預設值。分析邊界`prepare_causal_score_input`核日期／OHLCV及別名，保存缺指標；`calculate_causal_score_frame`只分析連續有報價區段並清內部ATR快取，既有indicator reuse的明示因果政策不以未來非空值決定重算。原四價全缺且量明示0的列不計分、不發新單，部分缺件或矛盾仍拒絕；不在此處補價或改Broker。

原單股producer對1.1.0 fixed／next_open保存`single-backtest-rule-execution.v3`：spec、各`*-fixed.v2`契約、政策、runtime、11個來源SHA與逐日score／score_bp／ready／signal共同綁定。原saved reader純核原件、成本與版本，不查目前Registry／executor或重算。BasicStrategySavedPairReader只比較同一方法版的穩健／暴衝，核共同10份來源與runtime／政策，混版拒絕；legacy v1／v2原保存契約不遷移。service、reconciliation及UI都保留研究不可晉升；數值因果不授歷史PIT。候選狀態與原失敗見[120 QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment120-causal-score-input)。

### 四均線研究的同次來源與唯讀回訪

`baldr_ma_alignment_basic_v1@1.0.0`沿原StrategyRegistry／BacktestService／Broker及ResearchRunService；executor由同份OHLCV經既有因果SMA分析邊界取5／10／20／60期，再以Decimal比較排列及轉折。正常producer只取前180曆日最多61列供均線／前列排列，窗前不發委託、不帶部位；缺件清前列狀態並重暖機。`single-backtest-ma-alignment-execution.v1`保存同次spec、規則、10個來源檔案SHA、分析runtime、原Broker設定、輸入指紋／前置窗與逐列四MA、前後排列、訊號及原因。專用pure reader核版本、規則、排列／轉折、日期及metadata成本綁定，不查目前Registry／executor、不重算行情；原schema與共用撮合公式不改。打包新增兩份策略原始檔供同版SHA核對，宣告缺件拒絕。研究策略在service及promotion reconciliation均拒晉升；來源hash不授來源用途、歷史PIT、成本權威或績效資格。操作與平台證據見[四均線指南](../../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#四均線多頭排列研究)及[119 QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment119-ma-alignment)。

`execute_single_backtest_with_rule_source` 對原穩健／暴衝1.0.0的fixed next_open增存 `single-backtest-rule-execution.v2`，沿同一載入／typed executor／BacktestService／BrokerSimulator，不改交易與權益。producer一次捕獲StrategyMeta，保存ScoreThresholdPolicy實際門檻與五個具名來源hash；pure identity resolver只按明示schema/id/version分流。原baseline v1、其他模式及舊run保持原契約。saved reader只讀原Registry與來源，交叉綁spec／metadata／data／execution／broker；費率核原整數單位，風控先核精確raw_params再核舊ratio*100 HALF_UP投影，不能把歷史欄名誤當真bp。正常歷史規則卡共用原dialog，fresh不查當前Registry／executor、不重算或保存。原executor缺值準備有bfill限制，完整有限行情的prefix測試與來源hash不授歷史PIT；績效仍not_evaluable。

`app_module/backtest_service.py`、`batch_backtest_service.py`、`optimizer_service.py`、`walkforward_service.py` 與推薦組合回放服務組合 `backtest_module/`。服務負責資料讀取、策略執行、結果保存與交接；UI 不自行計算訊號、撮合、權重或績效。

- `next-session-open.v2` 在 T 日收盤形成委託，於下一個有效且可交易 session 開盤撮合；停牌、零量或缺開盤時不回退到收盤價。
- 單股撮合未成交仍進入當日收盤處理，保留逐session權益、原反向取消及下一開盤使用的最近完成收盤；限價／量能／費稅／整手公式不改。預存MACD重用沿重算相同的MACD_Signal別名，原NaN及既有欄位優先保留，scorer觀測守衛不變。
- UI將total_trades標為已完成進出場配對；零配對不能推論零成交。即時摘要只讀report明示成交與期末持股，未知不補零；歷史摘要沿既有保存欄位，不重算或變更Registry格式。缺分數／門檻不推論原因，未平倉權益不當已實現損益。
- 明確標記的舊同日收盤路徑保留其舊語意；未版本化舊 run 不會被改寫成新契約。
- benchmark、特徵、標準化、篩選、停損停利與交易價格只使用決策當時可取得的資料。
- Walk-forward 的 OOS 交易狀態在測試窗起點重設；訓練窗口可提供 T-1 歷史特徵，不能把訓練期持倉或交易混進 OOS 績效。
- Replay、OOS、forward、paper 與 live 是不同證據層級。歷史回放不能替代真實決策日後的 outcome。

金融核心金額、成本、股數、PnL、權重與風控不得新增裸 `float` 計算；使用 Decimal、整數股數、整數 bp 或分為單位的整數金額。浮點數只在隔離的 analytics／展示邊界使用。

Research Lab 的保存績效由 `StrategyHistoricalPerformanceReadService` 沿Registry exact run讀回，Paper快照由 `StrategyPerformanceReadService` 沿明示strategy／version／account namespace／operation／snapshot／aware cutoff讀回。Paper catalogue只在同一READY route內作query-only有限查詢，最多200候選及截斷提示，候選不自授verified／eligible；選列後仍須公開exact reader核完整來源。帳戶每日operation SHA與ledger operation SHA分開保存，各自按原 `sha256:<hex>` 契約核對，不互相替代。兩張卡分開generation，關閉時合作式取消並等待native worker完成，失效回覆不得套用。

一般單股與批次回測的Registry保存入口先以 `research_run_dated_equity_copy` 保留實際date／日期欄或DatetimeIndex，再交既有writer以index=False保存；原曲線、金額與attrs不改，拒缺日、重複、乱序與模糊日期。舊run缺日不由requested period補造；版本化期間損益、幣別／成本、同股雙策略完整比較仍待，日期保存不授績效資格。

舊`BacktestRunRepository`的新Parquet保存沿用Registry的`normalize_research_run_json_value`：先複製DataFrame，只將attrs內有限Decimal轉成精確文字；列值、index與producer原attrs不改。這避免原曲線／交易因附註JSON序列化失敗而降級CSV，再由舊CSV reader推斷為float。既有CSV reader、SQLite REAL摘要與真正Parquet失敗時的降級行為保留；不遷移歷史、不把既有float DTO升格為精確Decimal權威。來源版保存／fresh證據與固定EXE界線見[Increment116 QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment116-legacy-parquet-precision)。

Research Lab雙run完整期間頁沿同一FullPeriodPairReadV1展示兩側capture.observations的原Decimal文字，以實際日期聯集與每頁100日排列現金／持倉估值／權益及原件可選P&L。UI不讀Registry附件、不補日或重算金融；分頁不觸發reader，返回／取消／選取變更沿原generation及clear清空。來源、幣別、日曆、成本缺件與performance/PIT資格維持原reader判定，原wire shape及金融引擎不變。

通用Registry metadata comparator 遇到任一 recommendation_portfolio run 即回 incompatible，UI停用一般「比較選中」並指向兩筆exact run的完整期間診斷；直接呼叫服務也不可輸出通用績效混排或標準化權益。其他run仍沿原比較規則。這只阻止錯誤金融判讀，不補足pair的來源、日曆、貨幣、成本權威或完整績效資格。

Research Registry 比較頁的清單首次載入／刷新走 Qt 背景 worker，類型、策略及標籤篩選只作用於已載入 snapshot；狀態回報清單總數與符合數，刷新失敗保留上次有效清單。這只改變 UI 等待與篩選路徑，不改 repository integrity filtering、comparator 或 exact reader 的資料／績效資格。

兩個原 `1.0.0` 單股基本策略的對照另走 `BasicStrategySavedPairReader`，不從通用metadata comparability授績效。它以所選兩個 exact run 核原執行輸入、實際權益期間、共同來源hash、成本／成交設定及版本化指標，再走原 `ResearchHistoryLookup`、`StrategyHistoricalPerformanceReadService` 與保存規則卡讀回；任一缺件不並列數值。UI只投影原保存摘要，可逐側開原明細並返回同一選取，沒有新增保存格式、重算或排名資格。原規則卡的 `performance_status=not_evaluable` 必須保留；歷史PIT、成本／來源權威及完整雙策略帳本仍分開驗收。

P03正常Main由成對的外部binding path/hash解析固定cohort及既有接受錨點，經decision composition重驗全市場，注入同一reader至preparer/provider；session固定hash-bound pin及natural invocation clock，共用可用時間取較晚者，推薦context保存同pin與實際read outcomes。無配置保留原路由，部分配置／錯版本／任一必要快照失效拒絕，不fallback。合成Main父29512→新PID33656已限定驗證input/context，不代表完整推薦、官方接受或EXE；歷史/select-latest保持原版本路由。

P08 `recommendation_portfolio_period_precision_v2` DTO/codec保存精確Decimal text；原next-session-open.v2 producer現於轉float前直接捕獲實際cash／position value／equity。僅全部來源／訂單／持倉／推薦為同一精確股票時發行captured_unqualified，取消只保留partial實際列，未入迴圈fallback不是觀察；多股／需正規化代碼／三元組不符拒絕。每日realized/unrealized P&L未提供仍為None，不新增算式。新tuple不加入V1 DTO／Registry wire shape；V2 sidecar／exact reader及期間比較仍待。缺currency、來源clock/raw、正式calendar與成本authority不授真來源／績效資格。

Paper外部artifacts root為可選明示設定，缺少或無效只停用Paper查找；版本來源沿用正常Main與Research Lab共同的StrategyVersionService。此consumer不建立帳戶、不寫帳本、不改用latest；單一快照沒有完整期間曲線或底層來源可得性時，績效指標保持None／未合格。正式工作樹限定QA與正常Main／fresh／同版EXE的資格分開，最新證據見[本輪補完QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md)。

P08 雙 run 診斷沿既有 pair／public portfolio reader，固定兩筆 metadata SHA、外部日曆原件 SHA／市場及 protected roots；V1 保留 parent，V2 交叉綁策略／parent／capture／precision。typed取消穿過 Registry、replay child 與 pair ports，不掩蓋 integrity error。Backtest controller 保留 worker 至 native finished，再重核選取、execution generation、日曆 pin 與 metadata；換版或關閉時合作取消。JSON metadata finalize 沿 staging codec 比對 Decimal text／tuple，仍拒絕既有值變更及 CAS 衝突，不新增 float 計算。限定診斷接線不授候選日曆／unknown來源資格，完整績效仍待。

原next-open producer另捕獲 `RecommendationPortfolioExecutionInputsV1`：submitted fee／slippage／tax及lot與實際effective route分列，policy metadata深層凍結，None不合併明示0。正常保存入口把原捕獲明示交給同一Registry owner，以additive V3包原V1／V2 canonical document；V3綁run／parent／真Parquet SHA、策略與原執行／成本／lot，讀回同一DTO欄位。未opt-in者維持原V1／V2，舊run不補新值；同ID更改None／0輸入會衝突。V3與V2讀前同設16MiB上限，public reader預設也拒絕超大sidecar。input SHA僅識別原輸入，不是execution或cost implementation authority；不從DataFrame／市場／cents補造source或currency。正常Main／fresh重用保存來源已限定驗證，完整績效仍待；原FAIL與QA狀態見[Increment22紀錄](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment22原producer執行輸入捕獲進行中)。

## Portfolio、Paper 與持倉研究

Qt 持倉刷新先套用同一份背景取得的 `PortfolioDTO`，呈現手動持倉表和摘要。交易、日誌、聲明研究、情境、監控及 Paper 下層頁面依當前路由要求既有服務背景讀取。Paper 帳戶概覽在同一個背景請求唯讀取得 readiness、帳戶淨值、等權基準淨值和已核對來源的參考目標權重，Qt 主執行緒套用結果並更新畫面。資料稽核按需重建最近週報。切頁、刷新或參數變更會撤銷較早的請求，畫面套用前核對當前請求身分。新增的分頁讀取等待同類舊工作完成後才啟動最新請求，交易歷史沿既有查詢世代。首頁點入 Paper 持倉健康沿明選來源、刷新輪次及 `position_id` 核對後選列。

手動毛損益圖及損益分類共用當期報價核對條件，零值必須有原價格與有效行情日。單股交易入口由所選部位 DTO 取股號，交易歷史依其獨立篩選欄位查詢。Paper 及配置研究的權重圖在 UI 用整數 bp 投影到 0–100% 刻度，沿原帳本快照／保存情境／配置預覽讀值。配置另存仍需同一個有效預覽和原封存身分，圖表缺值留白。

配置研究的已保存清單沿原帳種與帳戶讀取最多 25 個封存識別碼，背景逐筆使用原唯讀核驗取得日期與情境類型。讀取異常的選項標記為待核對。明選後開啟仍重新核對該筆原件及完整識別碼。帳務稽核逐項使用既有快照、等權基準、成本及週報投影。

### 手動 Portfolio 到 Stress 的同次報價呈現契約（M122）

`PortfolioService._position_to_dto()` 沿原 SQLite 優先、CSV 降級及日期排序／檔內首列取價，同一次來源讀取建立 `current_price` 與可選 `quote_data_date`、`quote_source_id`、`quote_source_snapshot_hash`、`quote_freshness_status`。SQLite 指紋為選列正規化 hash，CSV 指紋為同次讀入檔案 bytes 的 SHA-256；CSV 同股重複列的 hash 不是獨立列指紋，選價仍依檔內首列。`get_current_price()` 保留純價格 API；另有 `get_current_price_observation()` 供其他畫面獨立查詢，但 Stress 不用另讀觀測與同價比對推日期。日期或來源缺件時價格仍依原規則可用，metadata 保持未知／未核實，不補造市場時鐘。

`PortfolioStressLabService.evaluate_positions()` 保留既有 Decimal 衝擊公式、partial／not-computable 與全域 `as_of_date` 語義，只把所消費 `PositionDTO` 的可選 quote metadata 原列傳給 `StressPositionResult`；不按股票代碼合併或從不同列推全域日期。新 `portfolio-stress-lab.v1` payload 可選帶逐列欄位，舊保存 payload 及 hash 不回填。Qt 目前情境表顯摘要與明選列完整指紋；freshness 僅為市場日曆資料日判讀，不授原始公告可得時鐘、歷史 PIT、行情用途或可交易資格。正式私人 Portfolio 與保存歷史逐列來源回訪仍分別待驗／待做。

Increment47 為首次策略帳研究加入 `PortfolioResearchInitialSourceProvider`，由正常 Main 以原 `PaperCheckpointAccountInputs` 的 PERSONAL／合約根及同一版本服務組裝，workspace 保持可選注入，原 v3 artifact／v1 scenario store 不換版。公開策略 checkpoint DTO 增帶原 mark 證據及可選 allocation prefix；ledger 在同一 query-only transaction 驗證決策日前完整前綴與所選 operation hash，若有後續 operation（包括零成交）則拒用舊 checkpoint。週換手沿原 common-price weights／canonical turnover 及 rolling 7 日排除決策日，不加總 fill gross、不把缺件填零；舊不要求 prefix 的 reader 呼叫契約保留。

`position_health_strategy_archive` additive v2 只接同 namespace／checkpoint／原行情／可證開倉 lineage，保留原 Health baseline、evaluator、custody 與 projector。v1 策略 namespace 拒絕規則不動。prepare、原評估、publish 可由 `run_strategy_position_health.py` 明示五項身分串接；只寫衍生版本、不改交易或排程。收據固定來源／baseline／result SHA、實際 writer clock 及 Health 決策日期，重開沿原日期重核，不能以今天時間替舊版本取得 PIT。缺治理來源仍是 degraded WATCH，initial provider 拒將其當已知 Health；流動性／cooldown 未提供，沿原配置守衛。

首次比較與保存接回原 scenario service/repository；保存以原 preview decision_at 重核來源及 canonical bytes，取消只在提交前生效。UI 明選成對來源與股票、保存後同步原帳戶身分，未保存不得借舊 artifact 下鑽。原等權 construction／配置由 scenario service 外層固定 Decimal 60 精度，避免 caller prec/traps 改變結果。此為策略帳已有完整來源的限定出口；手動／聲明初次來源、未持有候選等原 P06 範圍仍待；Registry 引用路徑見下述 Increment52。

Increment68 將 P06 初次來源的研究時鐘接回原 v2 Health 收據：清單只提供 `available_at` 台北日期與 `decision_date` 相同的 checkpoint／Health 對，另計跨日才保存的收據；比較先從同 namespace 有界收據清單核精確 reference／SHA 與實際 `available_at`，再以該原時刻重建 exact account reader 與 Health reader。這避免先以今日帳本核舊 checkpoint 而混入後續 operation；任何帳本、原 mark、Health 或收據晚於原 cutoff 仍沿原 guard 拒絕，保存也用同一 preview 時鐘與 canonical artifact 重核。這是同日已保存證據的研究快照，不補歷史 PIT、未持有候選 Health／行情或正式交易資格。

手動 Portfolio 既有帳務、使用者聲明持倉、虛擬 execution trace 與 Paper Trade Ledger 是不同來源。它們的 identity、保存位置、寫入者與證據資格不能因共用股票代碼或畫面而合併。

- 手動交易不會由 backtest 或 recommendation 自動匯入；回測 run 不是實際 fill。
- 使用者聲明持倉只形成研究投影，依 cutoff、可得時間、來源品質與 snapshot hash 判讀；缺少 entry lineage 時不能當成實際成交、已實現損益或績效校準。
- Paper trade event 使用明示的 research-only identity；paper snapshot、benchmark、成本與 execution gap 必須可追溯。查詢服務不建 schema、不寫資料、不把 paper 結果轉成正式 Portfolio。
- Paper daily account 的 writer 以策略 id/version、paper account namespace、operation id、execution date、portfolio identity、aware decision／mark cutoff、selected READY route 與 policy 綁定同一 operation；金融量值採固定 Decimal context。ledger 與 state 各有獨立 SQLite transaction；兩庫之間沒有原子提交保證，`PENDING → LEDGER_COMMITTED → FINALIZED` 未到 `FINALIZED` 不可供 availability reader 當完成結果。重試必須核同一 operation identity、payload、marker/hash 與既有 checkpoint；不可跳過 partial finalize、以新 identity 重做同一 operation，或把部分提交投影成可用 Paper snapshot。
- Paper 歷史收據在單次佇列掃描內批次回讀帳本。每個成交鍵須查得唯一一列，重複或缺少成交鍵均不通過該收據的核驗。無成交結案須在同一唯讀交易檢查成交、部位轉換和每日操作三張表。
- Position Health／Exit 輸出是具來源及資料品質的 read model 或 proposal；不自動交易、平倉或改寫持倉 lifecycle。Saved Health 結果以 immutable result、receipt、baseline 與 source witness 綁定及各自 hashes 發布；writer 在發布並讀回後才簽發 aware UTC `available_at`，相同有效重試沿用原 receipt clock。這個 writer availability 只表示 exact receipt 可讀，不替代 witness 的 source availability 或 PIT 資格。讀取以 exact `receipt_id` 選取，並核 portfolio、snapshot、decision date、完整 position IDs／股票／股數及 aware cutoff；要求 receipt 可得時間不晚於 cutoff、result `observed_at` 不晚於 writer availability，且 result、receipt、baseline、source witness 的 identity／hash／scope 全部相符。缺件、晚到、identity 或 hash 不符一律拒絕；不以 mutable latest 補件。
- Portfolio research scenario 將 account kind、portfolio、snapshot、source hash、request 與 aware cutoff 綁成 exact context。`portfolio-research-scenarios.v3` 是 canonical JSON artifact payload，`portfolio-research-store.v1` 是獨立 SQL store schema，不能混為同一版本；reader 以原 bytes/hash 核版本、canonical encoding 與完整欄位，未知 schema、浮點／非有限金額或含糊 payload 一律拒絕。保存完整 cash、shares、mark、market value 與 NAV；以 Decimal／整數單位維持金額守恆，bp 僅供呈現、不反推金額，正股數即使呈現為 0 bp 仍是持倉。讀取只沿 `PORTFOLIO_RESEARCH` 明示 route，不 fallback 到其他帳戶或市場資料。
- 新增或重播資料以不同 namespace／evidence tier 保存；不得以目前市場資料補回舊保存結果。

`PortfolioResearchScenarioWorkspace` 將既有 v3 artifact／v1 store 接到 Portfolio「配置研究封存」。正常 Main 沿中央 `PersonalStoreSelection` 組合 `PORTFOLIO_RESEARCH` route；未配置不回退 legacy，LEGACY_READ_ONLY 不可 append。背景 exact read 後只允許改 request 的 explicit target；account、完整 context、原 cutoff、candidate、turnover 與 source hash 不變，現行 allocation policy hash 與原 artifact 不同則拒絕重算。另存重新核原件及預覽，再交原 repository append，不產製 Health、不讀今日市場、不寫交易。UI 以 generation 拒收舊回呼，返回個股只恢復同 artifact，不能用手動帳同股選取取代；其他帳種的初次 account/context、未持有候選仍待；策略帳限定初次來源見本節 Increment47。

Increment52 的 `PortfolioScenarioRegistryService` 與 Main 共用原 `ResearchRunRepository`，只把明確保存的 scenario 登錄為 `portfolio-scenario-registry-reference.v1`。同一 Registry SQLite 追加獨立 `portfolio_scenario_registry` 表及該名稱的 version 1 marker；原 `research_runs` version 2、metadata、Parquet 與情境 store 格式不變。不建立假本金／成本／空回測表。建構與查詢不建表，缺表回空；不相容、缺一半 marker/table、錯 columns／主鍵／trigger 一律拒絕。只有 PERSONAL 情境的明確登錄可建新表，既有 Registry v1／未知版不自動遷移。

引用 canonical JSON 上限 8 KiB，獨立 SHA 綁 record、帳種／portfolio、artifact、snapshot、decision、原保存時間、登錄時間及 input hash；資料量檢查先於 JSON 載入，列表最多 200、正常 UI 25 筆。相同來源重試保留首筆登錄，衝突不覆寫。保存與登錄不是跨庫交易，失敗保留原 artifact 可重試。開啟時固定 selection 的引用 SHA，再以原 repository exact 原件交叉核身分／時間／hash；不重算、另存或讀 latest。登錄不改原可得時間、不授 PIT／績效／自然成熟。兩個 UI 的唯讀 worker 沿 cancellation／generation／native 終態，寫入期間禁止取消與來源切換；Main 正常路由回同一 Portfolio panel 與原個股返回。

Increment40 的 `registered_strategy_spec()` 沿 public `StrategyRegistry.get_strategy_meta()` 解析同策略明確且無衝突的版本，複製原設定形成新請求。BacktestView 的一般／逐檔執行、規則卡與 Walk-forward 共用此接點；Optimizer 在行情讀取及執行組合前固定一次 metadata，每組只替換 params。缺件拒絕，不預設版本或重新標記歷史 run；原金融引擎、Registry 格式及 module boundaries 不變。版本正確不能取代 source／PIT／performance qualification，既有 UI mypy ignore 也不代表強型別。

Increment44 將 `PortfolioScenarioStockReference(account_kind, portfolio_id, artifact_id)` 接入原 `ResearchStockContextDTO`；Main 對個股 reader 注入同一 `PortfolioResearchScenarioWorkspace`。唯讀 exact 重讀後再次核 canonical hash、帳種／帳戶、外層 account source hash、原決策日及現在時鐘，再由 `portfolio_research_stock_projection` 複製原現金／NAV／股數／估值／Health／targets，不重跑金融計算。Mapping 入口也驗來源交叉綁定，失配不走目前持倉 reader；未保存預覽不冒用舊 artifact。完整帳本中無此候選持倉的 0 股與缺件錯誤分開。UI 失敗／取消／換股清除投影，普通持倉與 H20 沿原路徑；行情獨立可得時間缺件及初次來源 producer 仍未補齊。

### Saved Health 的 exact consumer 與回訪偏好

首頁目前評估的同版本定位另用 `PortfolioView.request_position_health_focus(source, position_id)` 排入下一個 `refresh_generation`。既有持倉刷新完成後，以自有 `read_latest` 核完整 model／row 相等及唯一部位，才選 Paper 與健康列；後來刷新、取消、關閉或失配即丟棄，不以股票代碼推測手動／聲明持倉。此 UI 交接沒有持久化副作用，評估日期及 observed／available clock 不是行情估值日，也不從 mutable status path 推造 immutable receipt ID。它與下述歷史 exact consumer 分開；[本輪 QA](../../06_qa/BALDR_THEME_DAILY_QA_20261018.md#首頁-paper-同版本部位導航qa108112)只授具名範圍。

`PositionHealthExactPaperScopeFactory` 從 receipt 指定的同 route Paper snapshot 重建完整持倉 scope；`PositionHealthSavedPanel` 由正常 Main 成對注入 scope factory 與 `SavedHealthSelectionStore`。`portfolio-saved-health-selection.v1` 只保存回訪偏好，包含 receipt／result／snapshot rows hashes、decision date、完整 Paper identity、選中 position id 與分開的時鐘。不能按股票代號、最新結果或檔案 mtime 推測缺件。使用者流程見[已保存健康評估與回訪](../../07_guides/manuals/WATCHLIST_AND_PORTFOLIO.md#已保存健康評估與回訪)。

Immutable archive reader 與 snapshot reader 保持 bounded、no-follow、regular-file／alias 與 read-only 契約。讀者重核 exact receipt、snapshot、positions、cutoffs、witness 與來源 SHA；缺件、未來時鐘、錯誤身份及晚到回呼保持拒絕／未知。Panel 只允許當前 generation 在 UI thread 提交選擇偏好，正常 close 先取消並等待 native TaskWorker 收尾；reader 不建立 schema、不產製 Health，也不操作帳本。偏好以 16 KiB 上限、精確欄位與 canonical bytes 讀回，不授來源、PIT、模型或交易資格。

推薦頁的公開 exact-open port 只接受明確結果 ID，沿原 single-get／canonical 身份讀回；外部明選不繼承另一筆列表選項的 expected identity，原列表入口仍保持該守衛。相符的 scheduled pointer 仍重核日期／筆數；讀回不取得 save receipt、採用或回測傳送資格。shutdown 開始即拒絕新讀，晚到回呼與取消沿既有 generation。首頁的較早保存來源只作原版本研究，不改今日 freshness、來源/PIT 或 ML 資格。

## Evidence 與模型權限

P02的候選 `daily_market_technical_official_disposition_composite_query_v2` 消費同一sealed V3 group，F07價格facts與MA／KDJ／波動共用來源、母體及callback；價格範圍是既有四組AND／OR後的共通AND gate。V1四組三態計數保留，V2另列價格與最終可見計數，完整母體先排序再分頁，價格缺值置尾並以股票代碼作穩定tie-break。Result／page的逐次發行錨點核完整欄位與原V3 group，不能僅重算hash取得reader-verified資格。V2 presenter及bookmark只接受該版公開結果；bookmark恢復須由caller提供匹配的sealed V3 group，不能自行開latest。保存來源直接重播、型別及V2正常view已驗；Main新增「官方條件與價格研究」，Watchlist有獨立V2 envelope／typed add/read與schema分派，V1路徑保留。指定合成257股／雙parent的正常Main父54060→新PID34696旅程另通過，pins、query/result/page、basket、條件及scroll精確一致；首次view的scroll恢復用有界layout/range穩定檢查並綁generation/result/page/選列，確實套用後才發成功終態。此為候選限定範圍，未授原producer suite、真N、來源/PIT、Native、EXE或完整P02。具名驗證見[本輪QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md)。

```text
Recommendation／Portfolio／Health 輸出
  → Forward outcome／Paper／Live evidence
  → 人工 review 與效果歸因
  → 保留、限制、降權、退休或另行提出 promotion
```

Evidence Event／Outcome、Research Run Registry、Evidence Review 與 Workbench read model 以已保存 metadata 和 source trace 建立可回溯投影。缺少來源、期限、樣本或可得時間時保留 blocker／unknown，不用歷史 replay 補足正式資格。Promotion、Demotion、Retirement 與 production scheduler 必須經各自受控權限，不由 dashboard、readiness 或 ML projection 自動觸發。

`DecisionQualityDashboardResult` 另帶來源可用性與審查筆數，供 Qt 區分無審查紀錄的「未提供」、DB／表不可用的「未知」與已觀測真零；原 0–10000 流程分數計算不變。批次回測 adapter 沿逐股 `single_backtest_metrics_contract` 投影 CAGR／Sharpe／最大回撤／勝率有效性後才計入排行榜與中位數，舊無契約 run 保留舊值；Qt 只顯有效樣本數及 `n=0` 未知，不重算績效。

Evidence Operations History 的 query-only read model 在缺 DB／表時明示 `source_available=False`，成功空查詢仍為可用來源與真零計數；Qt 錯誤時清舊卡。`production_scheduler_allowed` 只表示保存週報的允許欄位，不等於排程實際啟動。Decision Desk 的具名 Regime DTO 將 `match_score_bp` 投影到既有 `regime_confidence` 欄時，在 metadata 加 `regime_value_kind=match_score_bp`，Qt 僅憑此明確標記顯 bp 單位；未標記的舊來源沿舊標籤，不改判斷公式。

Paper adapter 將一般 Portfolio alerts／risk prompts 與 Paper research lane 的 alerts、risk、status、readiness、blockers 分開保存；研究 seed 不覆蓋使用者持倉。Health read model 將機器治理缺件與使用者待辦分列。排程摘要也要分辨 child return code、來源／研究資格、工程故障與使用者待辦；控制 run 的 evidence writers 留在 QA 控制 namespace，不能因 wrapper 成功就寫入正式市場、Paper 或 Evidence store。

需跨觀測日或保存樣本的研究沿明示 parent／child receipts、calendar、price point、benchmark、cost policy 與固定 cutoff 建立 exact projection。讀者重驗來源 pins，不掃 latest、不呼叫 producer、不寫 outcome store；沒有官方可得時點、benchmark 或 custody evidence 時，狀態仍為未接受。Forward close-to-close return 固定 `is_execution_pnl=false`，不可作為成交損益、next-open 回測或績效校準。 DecisionOutcomeJourney的逐期read model另保留同一唯一且可見outcome之計畫目標日、實際取價日、資料截止與target-price原因；只接受canonical ISO日期，計畫欄另需原`maturity_basis=official_market_sessions`。舊`expected_maturity_date`、目前日曆與其他價格列不補作計畫證據；deferred／conflict不帶入未可見日期，原payload、報酬與品質／採認旗標保持。這是可選DTO投影，不改儲存schema、producer或正式writer。

Forward rule observation producer 只接受 exact parent plan／receipt、完整 cohort／generation 與來源 cutoff 等已釘選輸入，predicate 由服務依來源資料計算；caller 不可提供 score、target、fill 或 source clock 來宣稱結果。來源 `captured_at` 不早於 parent receipt completion，parent receipt completion 不早於 source cutoff；artifact 與 receipt 寫入並讀回後才由 writer 產生 `available_at`。reader 要求 aware cutoff 不早於該時間，並重核 parent、cohort、generation、來源時鐘與 hashes。它是窄用途的 regular-file/no-follow bounded reader：單次 capture 至多 2 MiB、256 captures、保留 bytes 合計至多 64 MiB；此限額只適用此 observation reader，不是一般檔案或全域讀取預算。

sealed label readiness、模型公平比較與 shadow acceptance 可讀既有 sealed evidence／匯出 DTO，核同一 sample IDs、decision-source pins、label envelope、split 與成本契約。研究 consumer 不 fit、不改寫 registry、不啟用 model loader，也不把 read-only acceptance 轉成 promotion。Person H20 是個人研究 lane：自然成熟 caller 先核 exact completed terminal，再按完整 `current_symbols` 建獨立 cohort／daily／entry／outcome identity；一般推薦 current-observed eligible 子集合不得替代完整母體。候選 `training_as_of` 是 fit cutoff；merged-lineage manifest 的 `training_as_of` 是 lineage cutoff，兩者不可混為一個欄位。若 candidate 有獨立 `training_cutoff`，它必須等於 lineage cutoff，且 fit cutoff 不晚於 lineage cutoff；沒有獨立欄位的 legacy candidate 只有在 fit cutoff 等於 lineage cutoff 時才可讀。decision-time lane 的兩個 cutoff 均不得晚於 decision date，sample label availability 也須不晚於相應 training cutoff。歷史漏日不回填，這些 identity 規則不代表模型已具 formal 或自然成熟資格。

Recommendation ML Shadow、Portfolio Allocation ML 與 Personal H20 是不同用途及來源路徑。模型存在、訓練成功或 UI 可讀均不代表正式 ScoringEngine 已使用 ML。Formal input、自然成熟 evidence、校準、Promotion review 與 rollback 條件分別依產品 Gate 及對應 QA／運維文件核對。

P08新版 `RecommendationPortfolioPeriodPrecisionCaptureV2` 只由原next-open Decimal loop在float展示邊界前產生。Registry將capture與原V1 canonical結果包成 `recommendation-portfolio-result.v2`，同一附件沿既有staging／finalize CAS／create-only publish／reconcile／同id exact equality；service、repository及public reader依精確schema/revision路由，V1 decoder不變。Initial capital、requested日期與execution在保存／讀回都核Registry明示值；策略／成本缺件保留capture但不建立precision，來源／幣別／calendar unknown不轉資格。合成Main56200→fresh40264的opener／附件讀回已驗，雙策略全期間／UI保存、真來源、Native／EXE仍待。詳[本輪QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md)。

P03 Selection opt-in V2攜full immutable cohort pin與row batch／first-persist identity，在DB open前及finish核全市場；clock只聲明cohort_hour_bound，仍current-only／PITfalse。V1 snapshot wrapper明確拒V2，不降格丟pin；完整V2保存／重開及consumer進度見下方，正常V2投影／UI仍待接線。

接續已以獨立 `FundamentalReadSnapshotSessionV2` 沿原copy owner完成 full pin保存／complete manifest原件SHA／外部hash reference及exact新copy重開，未改V1 schema。全必要市場在發布前再核，發布後取消不撤回已發token；讀reference仍驗原件/root/全部市場。合成父24716→fresh9700、15sourcefiles不變及983mypy/精度守衛已驗；原庫漂移具名拒收，尚無V2 raw archive繞過原庫變化。後續consumer／每日選版進度如下，正常UI與官方／PIT／Native／EXE仍待，原全Gate未接受。

接續 `DailyMarketMonthlyRevenueReadSessionV2` 與Fact／FinishedV2／SourceReferenceV3真走public snapshot，完整code分母及provider／fact雙ledger/counts各自保存；raw source kind不混舊archive V2。`daily_monthly_revenue_series` 由外部固定trust hash與最多64個明示pins／報告月選一次，固定同reader；全missing也須批次hour<=cutoff。合成100PASS／7FAIL後精確7PASS、986mypy／精度守衛與新PID51228重讀舊parent已驗，15來源不變；原F17頁面V2 query／比較／書籤、來源與Native／EXE仍待，全Gate未接受。詳[本輪QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md)。

同日後續已接 `selection_monthly_revenue_yoy_v2`／`daily_market_monthly_revenue_yoy_index_v2`，來源與投影ledger/count獨立，原Decimal方法不變。`daily_monthly_revenue_series_binding`由external binding SHA、bounded pointer/catalog及exact cohort files構成；正常Main只注入lazy factory，RecommendationInputSession在自然invocation首次月營收使用時clone provider與固定reader/pin。失敗不回落未釘選provider，歷史路徑不選live series。Daily snapshot BOM分支保留原件bytes/stat/hash，另綁cohort canonical raw SHA，V1原拒絕不改。正常Main37740→新PID45128的30sourcefiles／fullpin／V3 Index精確重開已驗；F17原頁面的V2 typed source/query/presenter/recipe/bookmark仍待，不用私有小viewer替代。正式publisher、來源/PIT、原庫漂移archive、完整Recommendation、Native／EXE及完整Gate均未接受。

接續已補獨立Revenue QueryV2／SourceV2與ReferenceV3 artifact；F17原read session只增加typed V2方法，full declared母體、硬篩選、issuer pins、全域排序再分頁及V1路徑保留。SourceV2先取得exact F17 cutoff再呼monthly reader factory，保存pin重開則沿外部trust與descriptor/ref雙SHA，不讀mutable catalog。合成實際PID49312→4680、11月營收／參照檔及原320 F17檔不變；混合分母與精確Decimal另有限定驗證。ExactRead／Index建立、翻頁、close需同owner thread，原短命TaskWorker模式尚須接長駐序列工作階段；V2正常頁面、presenter、比較、外層bookmark／Watchlist及Main新程序仍未驗。詳[本輪QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md)。

2026-10-14 原月營收研究頁的每日 SourceV2 已接獨立 BookmarkV2／PresenterV2 及 RevenueSourceActorV2。正常 Main 只從已解析 settings 注入 reader 或 lazy factory／exact-pin factory 與同來源 provider，來源讀取仍在使用者明示選取保存版本後發生。Actor 保持單一 owner-thread，candidate projection 完成才替換，分頁／比較不重選來源，合作 shutdown 等原生執行緒退出；V1 來源路徑保留。Watchlist V2 schema／source／ID／選股嚴格匹配，正常Main重開另讀實際保存內容，不轉一般研究context。候選實證與正常Main／新PID限度見每日政策QA；整體F17仍 current-only／availability unknown／PIT false。
### V2 自含原件封存的下層接線（2026-10-14）

原snapshot Core只共用機械copy／WAL及owner-thread守衛；V2另外發行完整daily pin的archive DTO、私有verified subject與copy binding。public facade新增create-only封存與明示exact archived reopen，Selection reader按exact V2 binding核完整pin；歷史clock／reference不改寫，logical原路徑映射到保存的完整SQLite及raw HTML／CSV樹。既有live-state exact仍拒絕原庫漂移；封存讀回改用自己保存的原件、complete manifest及完整ordered ledger，不跨schema降為V1。

底層合成父16548→新1924在原DB／HTML改變、原snapshot移開後，相同Decimal／full pin／ledger與12檔核對通過；64既有回歸、998mypy及金融精度守衛通過。此為Increment16當時的底層證據；當時consumer／Index／Source／ReferenceV3 artifact／recipe與收藏archive lane尚未整合，Increment17–18後續限定接線及交叉SHA證據見下節，不將舊recipe偷偷換來源。daily immutable市場root與trusted acceptance仍需存在。正式來源接受、publisher／Task、Native／EXE、歷史PIT及完整Gate未接受；限定QA見每日快照政策報告，工作順序沿原補完plan§9.5。

### Increment 17：Monthly／Index V2 封存研究 lane（2026-10-14）

本段更新前述下層封存段當時「consumer 尚未整合」的狀態，不刪除其歷史記錄。新增的 `DailyMarketMonthlyRevenueReadSessionV2.open_exact_archived()` 與 `DailyMarketMonthlyRevenueYoyIndexSessionV2.open_exact_archived()` 要求原 `SourceReferenceV3` 和 `ArchiveReferenceV2` 各自的 caller-provided 外部 SHA，並重驗 crossbind、完整 daily cohort pin、原 decision cutoff、完整 declared stock set，以及 provider-result／fact 雙 ledger。缺件、錯 hash、錯 scope、未來 cutoff 或已變更來源均拒絕；不回落到 live exact、latest 或 V1。一般 live exact 仍只走原 pinned-source 路徑，也不自動切換到 archive lane；caller 必須明確選擇其中一種。

`DailyMarketMonthlyRevenueReadSessionV2`／`DailyMarketMonthlyRevenueYoyIndexSessionV2` 只在完成 finish 後可呼叫 `archive_monthly_raw_sources()`，並檢查 ArchiveReferenceV2 與原 snapshot reference 的 crossbind；已封存 replay 不會再冒充另一份原始 archive。`DailyMarketMonthlyRevenueArchiveReferenceArtifactV4` 以有界雙檔封套保存原 ArtifactV3 descriptor、SourceReferenceV3、ArchiveReferenceV2 的完整 bytes。讀回只產生 Unverified DTO；外部 descriptor／source／archive SHA 才能固定跨程序身份。Archived SavedRecipeV3 綁定原 SavedRecipeV2 和原 V3／V2 外部錨點；翻頁只透過 `with_page()` 改頁面選擇，不改寫原始來源 reference。公開 Archived SourceV3 open／reopen 會重跑完整 F17 exact scope，從自含 archive 原件建新 Monthly／Index V2 operation，再比對穩定 source content、pin、cutoff、codes 與 ledgers。新 operation 可重發新的 SourceReferenceV3／ArtifactV3，但不得覆蓋 recipe 所保存的 origin anchors。

因此，原 DB／capture、原 HTML／CSV、原 snapshot 目錄或原 ArtifactV3 漂移／移走時，封存 lane 仍可讀回已保存的原始 Monthly／Index 來源；完整 immutable daily market roots 與 trusted acceptance 仍須由 caller 提供。封存不授來源接受或歷史可得性；輸出保持 `current_only`，F17 外層 availability 為 `unknown`，月營收 pin 僅標 `cohort_hour_bound`，historical/formal PIT 均為 false。V1 recipe／reader 不 cast、不降格為 V2。

Root 已確認 Monthly 8、Artifact V4 8、Recipe 5、Source V3 8 個限定測試通過。Source V3 native 雙 PID 以父 PID 55252→新 PID 9188 通過：同一 named job、原 120-phase／270-driver 範圍，terminal 與 handles 關閉後才啟動 fresh process。原 DB、raw、snapshot、ArtifactV3 路徑漂移後，完整 258 股票、雙 ledger、full pin、頁 1、Decimal `22.006875`、origin RecipeV3 與 source identity 均保持；fresh ReferenceV3 重發 SHA 不同，原三個外部錨點不變，14 個封存／V4 pair／daily 檔及原 320 個 F17 assets 不變。這是限定 backend 雙 PID 證據，不代表 UI／Watchlist 收藏、EXE 或整體 Gate 已驗；正式來源接受及歷史 PIT 也不在這項狹窄接線的授權範圍。

後續正式樹已接入正常 Main 的 archived SourceV3 月營收研究頁，並以共用 owner-thread actor 管理來源建立、使用與關閉；Bookmark3／Watchlist3 使用明確 typed 路由，既有 V1／V2 僅沿嚴格 live 路徑。Main 從凍結設定讀取帶外部 SHA 的 binding metadata 以取得 source roots，不讀 mutable pointer；完成 protected-root 與路徑重疊檢查後，才建立互為 sibling 的 `monthly-references.v3`、`raw-archives.v2`、`archive-references.v4` 三個保存目錄。V3 公開 source getters 具名型別為 `query: DailyMarketTechnicalOfficialDispositionRevenueQueryV2`、`result: DailyMarketTechnicalOfficialDispositionRevenueVerifiedQueryResultV2`、`request: DailyMarketTechnicalOfficialDispositionRevenuePageRequestV2`、`page: DailyMarketTechnicalOfficialDispositionRevenueQueryPageV2`、`f17_query: DailyMarketTechnicalOfficialDispositionQueryV1`、`monthly_reference: DailyMarketMonthlyRevenueSourceReferenceV3`、`monthly_cohort_pin: DailyMonthlyRevenueCohortPin`、`artifact_descriptor: DailyMarketMonthlyRevenueArchiveReferenceArtifactDescriptorV4`、`source_pair_identity_sha256: str` 與 `monthly_sqlite_connection_closed: bool`；狀態 literals 為 `source_scope="current_only"`、`availability_status="unknown"`、`monthly_availability_status="cohort_hour_bound"`、`historical_pit_eligible=False`、`formal_pit_eligible=False`。Unverified decoder 輸出不授予來源資格。Bookmark3 固定四個 caller-provided 外部錨點：原月營收 SourceReferenceV3、原 ArtifactV3 descriptor、ArchiveReferenceV2、封存 ArtifactV4 descriptor。

限縮回歸證據：Bookmark3 9 PASS、storage 27 PASS／1 protected-reparse SKIP、Watchlist3 5 PASS；standalone 真 archived UI 流程 1 PASS（44.49 秒），涵蓋完整 258 股票、原 1000 YoY、跨頁保存，並在 DB／raw 漂移及原 snapshot／ArtifactV3 移開後精確重開且 actor 關閉。正常 Main/native/fresh 限定合成流程亦由 Root 記錄通過：父 PID 54640→fresh PID 32420，父／fresh source SHA 分別為 `960e1ea04c719afca56ef4a580d38cf191cc40ea58d9cf4aca2996841b089c7e`／`a126fed641ed15584a48a97de74a107b12445b2e381ca11ee779793c4abfb1f3`，外層收據 `a9fd1398409b0c14f8510c4ed6e7e0ba3f20a3417f24dbc859b8a5c7d2fc063d` 已閉鎖。26 個固定來源在父／fresh bytes、SHA、mtime 相同，原 320 個 F17 assets 不變；Main typed saver 與 Watchlist 實際個股分析按鈕重開後保留頁 1、完整 258 股票、1128、origin Recipe3 與四個外部錨點。父程序關閉後再更正私有 DB／raw、移開原 snapshot 與 `monthly-references.v3`、改壞 mutable series pointer，fresh 仍依固定 binding metadata roots 精確重開；原 phase／driver 期限未改，且自然結束、handles 關閉後才進 fresh phase。此為限定合成與保存／重開證據，不代表正式來源用途接受、完整 Recommendation、歷史／正式 PIT、EXE 或整體 Gate 已驗。mypy 1003 PASS 也不證明 UI 強型別已完整驗證，因既有 `ui_qt.*` 設定 `ignore_errors=True`。

### Increment21：日曆完整批次與exact讀回

Data層的typed JSON transport固定raw bytes／HTTP完整性，application的daily snapshot沿原calendar evidence parser建立兩市場分區與session-date manifest。Capture／manifest／receipt是create-only保存版本；reader要求caller的外部manifest／receipt SHA及兩市場獨立來源用途錨點，重驗raw、schema、partition、日曆與台北批次時間，不能由封套自授接受。改正另存、原版不換latest，pending／failure拒讀；93 inclusive日上限保留，長期組合仍待。

19案與合成父6316→新13156已讀回相同8份保存來源，取消空窗修正後限定2案／mypy1010通過；檔案及新程序證據不證斷電目錄耐久。Increment23已新增明示daily read pin及同一pair reader路由：Registry controller只固定批次目錄、外部雙SHA、由owner提供的獨立typed接受錨點與當下UTC aware cutoff，不從封套重建信任；前後以同一daily reader核對版本，結果保留批次／capture／兩SHA與可用小時。原artifact簽名與候選資格不變。

新backend與原pair／新舊controller、widget及必要UI檢查已各自限定驗證；Main父33268→新17672重用17來源，沒有重產run或calendar。兩次操作的actual cutoff各自保留，其餘版本與診斷一致，來源bytes／完整stat不變。這只有隔離QA的合成接受錨點，正式Main尚未配置真用途接受，daily預設阻擋；不授自動更新、正式publisher或Task。來源／幣別／成本、歷史PIT與完整績效不能由批次小時或完整日期推得。規格見[每日來源契約](../../03_data/DAILY_SOURCE_SNAPSHOT_CONTRACT.md#日曆完整json批次increment21)，原FAIL與收據見[Increment23 QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment23每日日曆版本接原registry診斷)。


## 日期化接線細節

以下保留原始細節段落，改按策略／回測與跨頁研究責任查找。段落中的驗收、版本及限制只適用原記錄所述範圍；目前狀態看本頁 Snapshot 引用及具名 QA。

### 策略、版本與回測結果
W底基礎研究`baldr_w_bottom_basic_v1@1.0.0`已接原StrategyRegistry／正常單股producer與保存出口。`causal_w_bottom`以獨立Decimal Context60逐列確認嚴格三點收盤谷，只保留27列；相鄰雙谷／5列前置跌勢／第一谷5%差／頸線高1%／等待與失效按原計畫§5.3，不使用全段find_peaks／ATR均值／補值。executor深拷貝spec與frame，輸出逐列確認證據及意圖；episode只固定原頸線，不是已成交部位。缺行情清幾何但保留既有意圖的歷史頸線；unavailable含暖機／缺件／重啟，不等於原始缺資料列數。

新`single-backtest-w-bottom-execution.v1`沿原manifest保存同次spec／effective rules、9個source-file hash、日期／狀態／意圖／兩谷與頸線證據、原Broker config、runtime及`prior_rows=0`的測試窗全狀態重設政策；不套布林band／暖機。專用pure reader只核已保存規則、原值／日期與episode交叉一致性，不讀current Registry或重跑訊號。metadata builder另核獨立傳入的identity、params、原capital／所有Broker輸入及requested/actual bounds；metadata存實際窗，原請求窗保留raw_params。缺成本不補0，來源收尾取消不回填完整manifest。原baseline／兩策略v2／布林schema不改，原Broker撮合／金融公式不變，研究資格在service與reconciliation明確拒絕；source hash只識別檔案，不授來源／PIT或績效權威。限定正常Main／fresh已驗，其他模式及Native／EXE仍待。

`baldr_bollinger_basic_v1@1.0.0`以獨立純契約／executor接原StrategyRegistry，固定既有causal BBANDS30/2/SMA分析邊界；決策只以Decimal比較當列／前列原值，不走ScoringEngine、補值或自認成交。正常producer同次有界讀取前180曆日、最多31個prior觀測，fingerprint綁實用完整frame；原service按test_start重設確認並裁切後才撮合／計績效。新`single-backtest-bollinger-execution.v1`沿既有Registry保存spec、effective rules、逐日訊號、input_context、分析runtime版本及十個源碼hash，原baseline v1／兩策略v2不換版。專用pure reader核schema／identity／規則／成本／來源集合／qualification及訊號日期與型別，再交原規則卡與結果出口，不查當前Registry或重跑。指標float仍在分析邊界，來源hash不是權威／PIT證明；缺日曆完整性保持unknown，研究版不能由SOP或直接Registry晉升取得正式資格。本輪只驗正常單股研究，其他模式與完整家族仍各自待。

`StrategyVersionService.create_version`的新建身份採時間前綴加UUID，explicit ID沿既有reader的安全basename限制；同目錄獨立exclusive `.tmp`完整flush/fsync後，Windows rename／其他平台hard-link以create-only發布，目標存在必須失敗。只有本次確實建立的暫存可清理，清理錯誤記錄而不遮蔽原例外或已發布成功。catalog僅接受檔名與payload ID一致的JSON，舊暫存原件不刪；明確`update_version`仍是既有可變聲明，不宣稱不可變版本庫。promotion回填失敗先讀回exact backlink，已回填或未知保留版本；僅確認未引用才補償本次新建。生命週期紀錄失敗不刪已回填JSON，標示`reconciliation_required`並由原掃描列出；狀態寫入也失敗時保留原錯誤與log，不授晉升成功。這不是跨store transaction或自動修復，亦不改原preflight／金融／lifecycle門檻。

`SavedStrategyVersionReader`唯讀消費現有VersionService與ResearchHistoryLookup。清單保存canonical版本聲明及exact來源entry，開啟前後重讀版本，核策略／params、source config、data fingerprint、成交／sizing及已存在backlink；版本號是生命週期標籤，不與原run執行器版號強制相等。新`select_registry_run`只按明示ID建metadata/context選取，原resolve再核完整性／預算；不掃latest或建立來源。SavedRuleCard新增可選預算／取消透傳，舊呼叫契約不變。Qt元件只接回原結果／dialog，generation與合作關閉拒晚到；catalog分頁不改run身份。版本JSON摘要只證本次選取一致，沒有跨程序不可變／來源權威效力；legacy缺執行來源及績效未知仍沿原reader，不用目前設定補章。

Increment59固定來源包為兩個既有策略的v2規則收據加三份raw source datas（兩executor與metadata wrapper）；原四份執行來源及兩technical kernels保留。build metadata以AST讀取spec明示literal來源清單，不執行spec；完整三份才加對應hash，partial／缺檔拒絕，舊spec及僅註解含路徑不冒稱v2。runtime仍對實際原檔取hash，metadata不能替代缺檔或來源權威；固定export與EXE各自正常保存／fresh再比金融內容，沒有修改已固定export來補件。

原analyzer的PF改nullable，附 `closed-pair-net-pnl-ratio.v1`／status；Decimal60內計算及既有analytics輸出分開。`backtest_contracts.profit_factor_projection`讓單股／batch／optimizer／新repository只傳有效有限值；缺版本舊值不升格。原runs schema不遷移，未定義保存NULL、舊比較與promotion摘要PF不可用；歷史七欄不增欄或重算。固定9fa尚未backport，見[PF指南](../../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#獲利因子的可用性與舊結果)。

原 `PerformanceAnalyzer` 增補逐指標有效性，保持原計算／數值出口；新 `single-backtest-performance.v1` node 由原 `BacktestService` 發行，固定七個保存欄位、單位、實際期間／列數、完成配對與股票身份。十進位值文字指紋使原 float analytics 與 UI 的 Decimal JSON 解碼一致；整 node SHA 綁有效性與期間，原 Registry metadata／Parquet 外部身份仍各自核驗，不把 checksum 當來源授權。原 `ResearchRunService` 只對新宣告另保留實際日期欄並在寫入前核對原表；舊無 node 保存／hash 不變。公開歷史 reader 與被動卡片重驗 node／摘要，顯示原已知值，fallback／零配對／無期間維持 None；不重算或推進 qualification／comparability。操作見[指南](../../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#新單股保存結果的歷史指標後續開發分支)。

### 價格研究、個股與 Portfolio 跨頁接線

`ResearchPaperProducer`新增人工確認的通用保存研究事件入口，消費原Timeline與原策略帳戶，不重寫scheduled producer。Typed context只攜帶核實的原件／現金／持倉／同日mark及sector，政策與費用由Decimal純預覽和提交共用邏輯計算。原ledger的CAS、同日唯一operation及原子fill／transition／marker保持；Reader重試必須exact-read原operation且目前rowset仍等於其post hash，再重建原prefix prestate。後續異動、來源或用途改變即拒絕重試，不靠布林旗標跳驗。外部binding與用途收據只接受明選SHA，無預設本金或research-price成交替代；NAV／Forward另循原投影資格。見[整合決策](../BALDR_V2_SOURCE_PAPER_INTEGRATION_20261021.md)。

F07後續Source以同一筆記服務的`source_read_scope()`在worker內啟用有界語義證明，只有完整成功讀取的repository proof可登記。Main把同一服務的factory交給原收藏與價格頁的完整來源reader，避免各入口重做冷語義計算；查詢、翻頁與單股投影仍走原路徑。保存、明選讀取與來源開啟每次仍核完整當前原件，只省去相同SHA原件的重複語義計算，不重用舊DTO、來源狀態或P01授權。Journal／CAS、實際保存時鐘及不可取消寫入保持；新程序冷驗、128份上限及竄改拒絕邊界見[QA163–168](../../06_qa/BALDR_THEME_DAILY_QA_20261018.md#f07語義證明範圍qa163164)。固定06不含此修改，完整旅程與後續候選的接受範圍依具名QA分開記錄。

同View、同query的返回候選沿既有P01翻頁語義：已發行session／result及完整選取pins相符時，由原public `result.read_page`重讀該頁所涉批次，核manifest及該批全部raw的bytes／SHA／layout，以新page重建完整selection再比對。它保留已開啟的母體session，不宣稱每次返回都重新核完整parent／receipt graph，也不直接套舊page DTO。沒有符合狀態仍走原fresh full重開；快路徑遇取消、竄改或失配直接拒絕，不吞錯重試。筆記保存、讀取與開啟原版本的完整fresh來源路徑不變；驗證狀態見同段QA。

`stock_research_report_snapshot_codec`以`stock-research-report-projection-snapshot.v1`固定完整report與typed context。QA82a編譯／19項定向／單檔mypy及QA82b四股實際public report往返通過；先前FAIL保留。顯式DTO／Enum allowlist、Decimal／展示float無損表示、原字串／tuple/list、4MiB／depth64／node100000守衛保持；排名context建構會解析路徑，v1明確拒絕。公開DTO內層可變，store/render均按canonical JSON+SHA重讀，內容hash不授上游來源／PIT。新`StockResearchReportNoteService`沿Journal ACTION_NOTE／CAS保存原文與完整typed payload、獨立根／直接修訂；result_id與decision_date留空，report查詢截至／原產生時間／實際保存時間分開。Main的「保存時報告」使用獨立只讀ReportView，不接即時providers，也不重查producer；一般報告Journal／UI接線已由QA89／90g及固定03限定驗證保存、直接修訂比較與新程序，原失敗與範圍見[QA82以後](../../06_qa/BALDR_THEME_DAILY_QA_20261018.md#一般報告保存整合qa82起)。

`PinnedStockResearchSource`只接受既有F07 bookmark的canonical JSON，綁股票、原查詢／頁／選取／snapshot；保存及開啟前沿public exact reader重驗。`PinnedStockResearchNoteService`沿Journal ACTION_NOTE與CAS追加獨立根／直接修訂，原文完整保存於payload，摘要沿Journal既有正規化；股票明示，推薦result_id與decision_date留空，不製造候選或歷史決策身份。實際Journal保存時間、行情觀測日及原研究日分開。缺原件仍可讀原筆記，但新寫入、修訂及開啟來源拒絕；不改金融值、PIT或用途資格。

後續Source新增`save_with_readback()`與不可變`PinnedStockResearchNoteSaveReadback`：每次保存前仍fresh exact，typed state與原canonical bookmark須在寫入前一致；CAS追加後實讀Journal並核唯一修訂、原文／parent與實際保存時間。舊`save()`維持回傳Note。UI僅同generation／股票／完整bookmark、沒有既存pending load且非關閉中時，用同次核驗與Journal回讀刷新；錯收據、缺保存時間或來源切換均回原刷新／確認路徑，不提供下一次動作免驗。QA154／154a限定定向與共同防線通過，155原240秒FAIL保留；後續167／168已完成Source全旅程，固定06未含，固定07由173a另驗完整EXE旅程；詳[保存回讀QA](../../06_qa/BALDR_THEME_DAILY_QA_20261018.md#f07保存回讀qa154155)。

正常Main注入同一Journal服務，個股工作區以持續存在的捲動容器掛「我的判斷」。背景讀取按generation／股票／選取拒晚到，來源開啟按下當下再重驗，沿原bookmark route恢復同源個股及返回；換股草稿保留原來源但清除修訂parent。已送出寫入不被合作取消，結果與native thread終態齊備才回收worker，關閉須等寫入排空。本分支只補`technical_price_saved_source`，與上述一般整份報告的完整snapshot契約分開；原接線證據見[QA](../../06_qa/BALDR_THEME_DAILY_QA_20261018.md#原價格版本的個股判斷qa62至qa70)。

後繼Source的個股首屏仍只投影既有report／context DTO：行情事實不被持倉摘要覆蓋；本次Rule沿原去除保存／歷史理由的規則呈現，保存Advice須明選並核同股及原日期。H20、自然結果及使用者判斷保持各自來源，不新建producer或授資格；筆記直接父子比較只讀已載入Journal投影，不改儲存／CAS。限定狀態見[題材研究QA](../../06_qa/BALDR_THEME_DAILY_QA_20261018.md)。

持倉頁的手動帳列表獨立於下方進階證據splitter，直接接四張狀態卡／活躍摘要；原DTO、分帳、刷新與交易服務不改。進階切換主動刷新操作列方向，中等寬度保留直列避免裁字。價格研究增三步引導及名稱，UI parser在格式／重複守衛後把代碼集合排序才呼叫原query；不改catalog／strict source session／核心篩選／收藏契約，舊後端仍拒非canonical順序。個股漲跌沿原價差方向守衛，說明缺件不代表0。

Increment71 的價格頁只在 UI 層清除既有篩選並對同一 exact read session 重查，不改來源、價格事實、query／comparison／bookmark DTO 或 PIT 資格。單檔收藏把比較選取留空，不把不足兩檔的籃子冒充比較。手動交易表單的代碼／名稱互補只讀本機公司名冊，唯一且精確匹配才自動填；不改 Portfolio 交易 writer。未連結保存 result 的手動持倉下鑽傳 `current_stock_research`，一般個股 reader 因而可讀目前行情與技術；已有 validated result 的持倉仍傳原保存 scope。回測頁只調 splitter 與選用查找呈現，原結果 reader／金融資料不重算。

價格選股後續可見性修正只在互動式 `source_read`／`query` 成功且 `_PriceViewState` 核驗後收合條件與詳情，依當次 generation／state 在外層結果捲動區定位結果；失敗、取消、翻頁、原來源返回與收藏還原不觸發定位。來源及結果計數仍可展開，原查詢、strict session、basket、bookmark、Decimal／PIT守衛和儲存契約未改。固定 `ec5c95733608` EXE 尚未含此後續來源修正。

個股研究另有獨立 typed `StockOfficialAttentionDTO`／row 與 `official_attention` 尾端欄位；正常 report service 透過 `OfficialAttentionReportProvider` 讀明選 snapshot。三個 `OFFICIAL_ATTENTION_*` 環境設定只識別固定版本，不是資格接受；錯設定隔離此區塊，當日報告用實際 clock，歷史報告截止該台北日末，不能看到後來保存版本。原價／本益比字串、公開來源、雙 SHA、資料日／可用小時與限制投影至正常個股頁，與 `attention_reasons`、market status 交易限制及 Advice 分離；不新增策略規則。持久化與時間守衛見[資料架構](data_storage_runtime.md)，操作見[指南](../../07_guides/manuals/DATA_AND_MARKET_RESEARCH.md#單日官方注意公告後續開發分支)。

一般手動觀察股票的未連結研究，由 Watchlist 僅在無source ID、無result／決策日／snapshot且identity=unknown時明示選擇目前個股研究context；現有report reader讀目前行情，返回按原代號定位。已有來源或身份衝突仍保留保存來源路由；不將讀取失敗改成目前行情，也不授歷史PIT。儲存格式、public reader、金融計算與原收藏版本路徑均沿用，限定驗證見[Increment34 QA](../../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment34v1一般觀察股票下鑽與回訪)。

Watchlist 後繼 M120 的唯讀 `WatchlistService.get_review_snapshot()` 每次候選池載入時投影候選列、原 `get_stocks()` 呈現欄位、每列私人查看狀態與頂層 repository revision。`WatchlistReviewSnapshotRow.to_stock_mapping()` 供 Qt 表格沿原欄位顯示，status 統計取同一批 row，不逐列呼叫 `get_review_state()` 拼成分布。SQLite revision 為原非負整數，legacy JSON 為 `None`；成功空集合、清單缺件、讀取不可用分開。缺身份、重複 identity、schema/hash 失配或未知擴充狀態皆是 `unknown`，只有有效身份且無擴充欄位才是 pending。既有 notes 仍只沿原候選欄位呈現，不新增 review reason 欄或輸出 extension。選列另讀若 revision 與表格快照不同，Qt 停用保存並要求刷新；原逐列 CAS writer、私人 store、研究來源與金融公式未改。限定證據見[UX 實作收尾](../../06_qa/BALDR_OPUS_UX_IMPLEMENTATION_CLOSEOUT_20261023.md#m120-watchlist-同版私人查看狀態分布)。

MainWindow 啟動路徑的 Watchlist 基本介面先建立，再由 `TaskWorker` 背景讀取同一份唯讀 review snapshot 與展示用名稱；結果經 generation guard 回到 GUI 執行緒後才建立表格模型。直接建構的相容路徑、手動刷新與既有寫入後讀回仍同步，讀取失敗留在頁內，不改快照、revision 或保存契約。
