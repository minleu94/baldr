# QA 證據導覽

- [次日開盤 H20 研究原型與舊來源查核（2026-12-30）](H20_NEXT_OPEN_RESEARCH_20261230.md)：預設關閉的隔離原型、時間與來源驗證、效能範圍及 checkpoint 復原限制。

- [個股研究快照容量保護（2026-12-30）](CURRENT_STOCK_SNAPSHOT_CAPACITY_20261230.md)：32 個快照、單檔容量上限、擋截與既有快照保留規則。

- [≥5,000 行 Python 檔案拆分收據（2026-12-29）](REFACTOR_5000_20261229.md)：18 個目標拆分、Paper 證據中繼資料變更、來源釘選、測試缺口與 r028 不可變基準例外。

- [Graphify 文件關聯刷新（2026-12-29）](GRAPHIFY_DOCUMENT_RELATIONSHIP_REFRESH_20261229.md)：本機增量 AST、Markdown 連結與 Feature Map 導覽更新，並用 Obsidian 核對頁面關聯及既有 unresolved／orphan 範圍。

- [Baldr 下一輪大型單檔重構驗收收據（2026-12-28）](NEXT_ROUND_REFACTOR_RECEIPT_20261228.md)：五大目標（`main.py`、`industry_theme_map_view.py`、`portfolio_view.py`、`update_view.py`、`formal_daily_input_producer.py`）38 個切片 Commit、全專案 ≥ 7,000 行歸零、效能前後對照、八大套件 `mypy` 0 錯與 `0xC0000409` teardown 修復收據，供 Codex 獨立複核。

- [每日研究快照恢復（台北 2026-12-29）](DECISION_SNAPSHOT_REFRESH_20261228.md)：手動 12/28 快照與獨立盤後排程註冊讀回、測試及自然驗收界線。

- [`ui_qt` 四大單檔依序重構驗收收據（2026-12-28）](UI_QT_FOUR_TARGET_REFACTOR_RECEIPT_20261228.md)：`main.py`、`workbench_view.py`、`recommendation_view.py`、`portfolio_view.py` 四目標 17 切片拆分（淨縮減 14,854 行）、全套件 `mypy` 0 錯與回歸收據，供 Codex 獨立複核。

- [信用快照與 A0 來源恢復檢查（2026-12-16）](CREDIT_A0_SOURCE_RECOVERY_20261216.md)：快照缺件、transport 重試、A0 候選與自然排程驗收界線。

- [Evidence／Paper 來源查核與接續（2026-12-16）](EVIDENCE_SOURCE_RECOVERY_HANDOFF_20261216.md)：自然與隔離收據、月營收逐筆狀態、Q3 原件、成份缺口及可重用產物。

- [UI 非同步與測試逾時修復（2026-12-16）](UI_ASYNC_AND_TEST_TIMEOUT_REPAIR_20261216.md)：工作台 worker 生命週期、時間軸執行緒驗證與完整合成選股測試。

- [多持有期重驗](COLAB_HORIZONS_20261214.md) 比較 H5 到 H360、H20 移轉與全池等權。
- [V27 多特徵 HGB 與 LightGBM 比較](COLAB_V27_TREES_20261214.md) 包含五組欄位、40 次擬合、排序與前十毛超額的配對區間。

- [Colab 增量訓練與 SSD 基準（2026-12-14）](COLAB_INCREMENTAL_IO_20261214.md) 記錄私有 CPU、跨 VM 重現、Windows 磁碟計數及未驗證界線。

- [個股研究基本面／估值／籌碼接線修復與非 PIT 資料補齊 QA（2026-12-14）](STOCK_RESEARCH_DATA_WIRING_AND_BACKFILL_20261214.md)：修復 `fundamental_current_observations` 分 `kind` 查詢避免 `LIMIT 500` 排擠、月營收近 12 月跨源累計 KPI、估值 `valuation_metric` 接線與 MOPS YTD 推算單季三率／EPS；單批備份寫入 589,968 筆 `2024-Q1～2026-Q1` MOPS 季報、26,389 筆 `12/08～12/14` 估值、341,137 筆 `11/18～12/14` 法人與 4,155 筆 `12/11` TDCC，`quick_check=ok`，回歸 117＋118 項與更新頁 QA 24 passed 通過。
- [競技場實驗清冊與 V27 前瞻驗證（2026-12-14）](ML_ARENA_INVENTORY_20261214.md) 收錄歷史變體、缺件、去留與後續重驗條件。

- [桌面 UI 與 Tab 切換稽核（2026-12-13）](UI_TAB_AUDIT_FOR_GEMINI.md) 收錄頁面評分、同步讀取與重複刷新鏈路、Gemini 分階段優化問題。此為唯讀程式碼審查，尚未量測前景效能。
- [桌面重構接手稽核與修復（2026-12-14）](UI_REFACTOR_FINAL_HANDOFF_FOR_CODEX.md) 含中斷版本缺陷、修復範圍、離屏壓測與合併前缺口。

- Gate 2 三週簽核皆為 `coverage_only`。12/09 台北的自然 Evidence 乾跑讀回 `exit 0`／`degraded`。同份收據記錄前期 15 個交易日 `exit 2` 與風險提示驗證。[Gate 2 週簽核與乾跑收據](GATE2_WEEKLY_SIGNOFF_AND_RISK_PROMPT_20261209.md)
- Gate 3 已記錄六類 P0 研究用途裁決、13 個 source ID 的候選投影，以及公司行動／交易限制的隔離可信度接線和補測。[Gate 3 P0 來源狀態清冊](GATE3_P0_SOURCE_STATUS_LEDGER_20261209.md)
- [Gate 2 唯讀週摘要（2026-12-08）](GATE2_WEEKLY_READONLY_REVIEW_20261208.md)：每週自動彙整接線、真實原件隔離預覽、測試與尚待自然驗證的界線。
- [Gate 2–7 現況與缺口核對（2026-12-08 收據）](GATE_2_TO_7_STATUS_AUDIT_20261208.md)：區分實際收據中的阻擋、研究候選、未逐項核實的條件與後續依賴；包含 Gate 2／6 當日 Evidence 讀回。
- [富邦即時看盤 QA（2026-12-08）](BALDR_FUBON_REALTIME_WATCH_20261208.md)：盤後唯讀連線、訂閱切換、離屏圖表與合成負載的限定證據。

- H180／H360 等多天期比較保留為探索診斷。更正決策母體、等權基準與完整成本後，再重驗中長線規則及按天期／盤勢分流的假說。[多天期研究更正與重驗條件](ML_ARENA_MULTI_HORIZON_H180_H360_STUDY_20261207.md#horizon-evidence-correction)
- [舊 H5 重訓退役評估與 E17（151–300 中型池）最小探路規劃（2026-11-30）](ML_ARENA_H5_RETIREMENT_AND_E17_SCOUT_PLAN_20261130.md)：建議將 `colab-legacy-ml-20261120` 舊 H5 與多週期重訓計畫直接歸檔退役，並為 E17（Rank 151–300）定義 A0 跑穩後再執行的單次最小探路與止損準則。
- [非 ML 公開資料補齊與更新鏈修復 QA（2026-11-17–18）](NON_ML_PUBLIC_DATA_COMPLETION_QA_20261118.md)：修復 `OfficialTradingCalendar` 年底跨年 RWD 回退、`revision_custody_relocation.py` 未固定備份檔缺席保護與 `StockResearchReportReadService` TDCC 覆寫問題；透過正常 `UpdateService` 鏈補齊 `daily_prices`、`technical_indicators`、`market_indices`、`industry_indices`、`broker_flows` 至 `2026-11-17`，並正式入庫 `institutional_flows`、`credit_transactions`（至 `11/17`）、`tdcc_shareholding`（10 週至 `11/13`）與 `2026-Q3` MOPS 現況觀測，完成 1,009 檔 2024 技指全範圍影子驗證。
- [ML 競技場既有執行紀錄對照（2026-11-15）](ML_ARENA_RUN_EVIDENCE_RECONCILIATION_20261115.md)：區分合成示範及 E0–E3、路由、更新頻率的已保存研究報告；列私有同步原件 hash、PIT／標籤／holdout／權利界線，未重算結果。
- [Round6 官方季報 PDF 列項回填（2026-11-15）](BALDR_ROUND6_QUARTERLY_STATEMENT_BACKFILL_20261115.md)：936 個官方對帳鍵中，52,335 列 direct、396 列缺碼唯一映射 direct、1,793 列精確符號差異、34 列缺碼符號幾何列、2,372 列中文 PDF 同列 alias、344 列英文附件代碼／金額同列 alias、7 列 sign-label alias、102 列 candidate-only AIA 幾何項目、19 列欄位幾何補件、17 列期別／欄位順序補件及 37 列合計／小計已寫入正式基本面表（Round6 累計 57,422 列）。17 列與 19 列均 12 欄逐列讀回通過；本次再新增 2 列 direct 缺碼唯一裁決。另有 1,086 列 alias、4,874 列 canonical aggregate 與 233 列 canonical 符號差異候選隔離；PDF 時鐘不推定為 T164 歷史 PIT，arena package 未更新。
- [2330／2026-Q2 季報資料 QA（2026-11-15）](BALDR_2330_Q2_CURRENT_SNAPSHOT_20261115.md)：172 列 T164 current-only observations 與 166 列官方 T57 PDF 主表／附註映射項目分軌保存（含 7050 符號裁決、7 列附註十九及 20 列合計／代碼映射，另含英文 PDF 直接列 5900）；正式列 available_date=2026-08-15，其餘 6 列仍未升格，競技場包未更新。
- [MOPS 月營收更正版與新掛牌公司追加（2026-11-14–16）](MONTHLY_REVENUE_F22_REVISION_RECOVERY_20261114.md)：五個更正版、6825／7867 新掛牌資料與 7848 自 2025-07 至 2026-10 的16個 F22 期間；含 available-date firewall、正式資料讀回及3份 DB 備份輪替紀錄。7848 的 post-open 現況名錄刷新仍待完成；不代表全月營收公告時鐘缺口、ML eligibility 或 arena 固定包已更新。
- 同一份 QA 也記錄 2026-11-15 TWSE／TPEx 現況公司名錄刷新、Scrapling 原件、完整公司名錄來源 sidecar 與 current-only／PIT=false 限制。
- 同一份 QA 另記錄 2026-10 全市場 MOPS current snapshot 的 1,859 個現況營收列、3,708 列現況觀測寫入、OpenAPI 交叉核對及 PIT／ML 排除界線。
- [Forward outcome H60 到期候選重核（2026-11-14）](BALDR_FORWARD_OUTCOME_H60_MATURITY_20261114.md)：72 筆成熟候選分批 dry-run、來源收據讀回及 cohort／來源警告；正式 outcome DB 未寫入。
- [Forward outcome H5 到期補算（2026-11-15）](BALDR_FORWARD_OUTCOME_H5_MATURITY_20261115.md)：兩批共 15 筆事件經官方收盤交叉核對後受控更新；維持 degraded、交易限制與來源資格警告。
- [Forward outcome H10 到期補算（2026-11-15）](BALDR_FORWARD_OUTCOME_H10_MATURITY_20261115.md)：Round 13 受控更新 16 筆成熟事件；TWSE／TPEx OHLC 逐欄交叉核對，保留來源警告與 ML 排除。
- [TWSE 產業指數來源對帳與異常日校正（2026-11-15）](BALDR_INDUSTRY_INDEX_69DAY_RECONCILIATION_20261115.md)：5,037 個來源對應列完成官方核對、修正 2026-07-30 一筆漲跌欄位；另依官方休市日與空白 MI_INDEX 回應，清除 2017-05-01 的 67 筆異常列。均保留事後來源與非 PIT 限制。
- [2024 年初 TWSE 部分日回補（2026-11-13）](BALDR_2024_TWSE_PARTIAL_PRICE_RECOVERY_20261113.md)：正式價格 7,063 鍵受控新增與讀回、技指前後影子差異、備份回復及競技場固定來源限制。

- [Paper snapshot freshness（2026-11-08）](BALDR_PAPER_SNAPSHOT_FRESHNESS_20261108.md)：P1-A freshness read model、Portfolio UI 與受控 QA 結果；清楚記錄全 repo mypy／document-control 阻塞及正式資料、自然排程、Owner UAT 未涵蓋項目。
- [月營收／季報缺件呈現（2026-11-08）](BALDR_MONTHLY_REVENUE_STATEMENT_GAPS_20261108.md)：SQLite 唯讀樣本核對與個股／推薦來源診斷呈現；不更改推薦 eligibility，並記錄待重跑的測試修正。
- [Baldr 非 ML 資訊呈現清冊（2026-11-08）](BALDR_NON_ML_UI_INFORMATION_INVENTORY_20261108.md)：按五組導覽盤點主要卡片、表格、圖表、資料讀取服務、已知來源缺件及接線界線；含 Workbench 跨頁附屬卡逐控件表與依阻塞／使用者價值排序的工作計畫。此文件是程式靜態盤點，不是實機 UI、正式資料全量稽核或產品驗收。
- [產業題材頁探索與卡片優先呈現（2026-10-28）](BALDR_THEME_PAGE_EXPLORATION_ORDER_20261028.md)：排行與成員預設卡片、九項指標改以指標卡閱讀，完整表格可切換／展開；主要題材探索及明細前移。題材 UI 61 passed，必要 Workbench UI、Update validator、定向 mypy 與編譯結果及 repo-wide mypy 阻塞均有記錄。
- [Gate 1 日常 Advice 與保存讀回證據（2026-10-28）](BALDR_GATE1_DAILY_E2E_20261028.md)：隔離 MainWindow／journal readback、busy-close 與 500 筆上限外的歷史查找已通過；凍結資料／策略／Advice policy 的完整推薦至 Advice deterministic replay 也通過。Owner 於 2026-11-02 接受唯讀／Paper 限定範圍；該接受不涵蓋全市場 coverage、正式來源或 PIT 資格。
- [2026-10-27 Evidence Review 內保存候選處置與 SQLite WAL 防競態](BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-10-27-evidence-review-內保存候選處置與-sqlite-wal-防競態)：候選處置可由 UI 綁到明選 working-copy weekly history，完整重驗 SQLite file set 並讀回 ID/hash；Owner UAT 與 Gate 2 真實週期仍未完成。
- [2026-11-03 Gate 2 三操作日 outcome 唯讀 dry-run](BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-11-03-三操作日-outcome-dry-run-與未發布年度行事曆分類修正)：修正未發布未來年度行事曆的成熟度分類並驗證三操作日 observation readback；不寫 evidence DB、不代表 Gate 2 通過。

- [MarketSessionCadence 與 Evidence dry-run 修正（2026-10-26/27）](BALDR_MARKET_SESSION_TEMPORARY_CLOSURE_CADENCE_20261026.md)：讀取臨時休市 sidecar、歷史 replay 以決策日驗證日曆，並以 hash-verified TWSE 原始方向符分類 Breadth；完整隔離流程無 pipeline blocker，已知官方不可比排除保留數量並列 advisory，Forward summary 仍 degraded。
- [Forward 來源觀察 chunk 上限修正（2026-10-26）](BALDR_FORWARD_SOURCE_OBSERVATION_CHUNK_CAP_20261026.md)：修復 128 chunk 上限早於 query／manifest／run-byte 契約失敗，129 個小型 query 回歸通過；正式自然 Forward run 尚待驗。
- [Opus／Antigravity UX 工程收尾](BALDR_OPUS_UX_IMPLEMENTATION_CLOSEOUT_20261023.md)：Opus 起始、Antigravity 接手審查的來源核對，Sol／Luna M1–M125 切片、同源警示與持倉報價日期的隔離 QA，以及尚未接受的正式 Gate。M 編號是切片序號，不是功能數。

- [Track B 六包交付獨立複核](BALDR_TRACK_B_SIX_PACKAGE_REVIEW_20261023.md)：七筆 Legacy、Weekly 遷移信任範圍、Forward 每事件政策、9,423 筆版本矩陣與精確 output 導航登記；不授正式來源接受。

- [Track B 金融資料與營運補完](BALDR_TRACK_B_DATA_OPERATIONS_20261022.md)：10/22 新自然收據、修訂 custody 語義核驗、Formal immutable terminal、七維狀態矩陣及 Track A/C 契約；金融接受與新自然執行另判。
- [每日營運恢復觀測（2026-10-21）](BALDR_DAILY_OPERATIONS_RECOVERY_20261021.md)：21 個 Windows task readback、六軌操作觀測、Freshness／Evidence same-run 收據契約與各分支未驗條件；設定 readback、有限只讀 scope 與候選修復不代表自然 run 或金融 Gate 通過。
- [V2 Release Closeout](BALDR_V2_RELEASE_CLOSEOUT_20261021.md)：唯一 Source／EXE、Windows 全發現、Codex 設定讀回與恢復邊界；自然運行、金融資格及真人接受分軌。

- [月營收全用途整合](MONTHLY_REVENUE_FULL_SCOPE_ACCEPTANCE_20261021.md)：雙市場原件、版本歸檔、逐用途資格與研究接線；Source 工程與正式金融接受分別判讀。
- [MOPS 月營收衝突報告獨立複核（2026-10-28）](MOPS_MONTHLY_REVENUE_CONFLICT_REAUDIT_20261028.md)：逐類對照 412 列問題與 325 列處置清冊、核對 37 列 OpenAPI 值、直接檢視可達的 F22 明細頁及正式 SQLite 月份覆蓋；區分本機缺件、MOPS 頁面觀察、來源版本衝突與正式 DB 尚未載入。
- [MOPS 每日月營收候選排程 QA（2026-10-29）](MOPS_DAILY_SNAPSHOT_CAPTURE_QA_20261029.md)：Daily Quick 獨立抓取雙市場 MOPS 候選、完整發布 marker、期別週末順延及待下一次自然排程核實的狀態。

- [V2工程補完與整合](BALDR_V2_FINAL_COMPLETION_20261021.md)：具名月營收來源、人工確認Paper producer、真Main歷史來源保存重開與五旅程五軌判讀；不取代原金融批准或Native／Owner驗收。

- [10/18 後繼題材每日研究](BALDR_THEME_DAILY_QA_20261018.md)：M1定向驗證、真實資料工程量測、M2接線及各自未驗界線；[研究12](BALDR_THEME_DAILY_QA_20261018.md#固定12research07回報交付qa227234)另核research07五項回報、固定EXE／新程序及交付，原完整Gate不變。

- [2026-10-25 產業方向圖卡與公告時間對照](BALDR_INDUSTRY_LEADER_CARDS_20261025.md)：領先／落後卡成員方向圖及 Q2 公告時間候選匹配、實際 formal 解除數；不宣稱全市場寬度、正式資料寫入或來源／Gate 接受。

- [2026-10-26 產業卡與人工研究決定 UI 增量](BALDR_INDUSTRY_LEADER_CARDS_20261025.md#首屏法人淨額分布增量2026-10-25-root-驗證)、[Workbench Advice 收據](BALDR_WORKBENCH_ADVICE_SOURCE_BRIDGE_20261024.md#2026-10-26-workbench-advice-人工研究決定入口)、[保存研究結果交接](BALDR_WORKBENCH_ADVICE_SOURCE_BRIDGE_20261024.md#2026-10-26-手動保存研究結果交接至-workbench)：題材法人家數分布、精確 Advice 人工研究記錄及 canonical 保存結果的手動讀取流程；不建立交易或連線帳戶、不授 Gate credit。

- [2026-10-26 promoted 策略研究候選降級](BALDR_WORKBENCH_ADVICE_SOURCE_BRIDGE_20261024.md#2026-10-26-promoted-策略缺接受證據時保留研究候選)：正式採用／鎖參／揭露證據缺漏時保留 RESEARCH 候選、絕不升格正式 Advice；Gate 1 狀態未變。

- [2026-10-26 Gate 2 weekly collection 匯出與 working-copy 證據](BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-10-26-gate-2-weekly-candidate-review-packet)：更新頁可匯出唯讀候選 JSON，人工 review、history 與 Gate credit 仍未接通。
- [2026-10-27 Gate 2 候選處置綁定週報 history](BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-10-27-candidate-disposition-綁定週報-history)：candidate artifact 先綁入 working-copy history，再核對精確 hash 由 Owner append-only approval；真實週期與 Gate 2 條件仍待完成。

- [2026-10-25 本機資料品質唯讀盤點](BALDR_DATA_QUALITY_INVENTORY_20261025.md)：fundamental 資料現況、Open Data 季報候選及 MOPS 公告時間 crosswalk；另記 2026-10-26 2330／2026-Q2 MOPS 公告與 T57 上傳時間分欄的候選 builder，以及 2026-10-28 T164 PDF disposition bundle 完整性重驗。原始 DB 以唯讀核查，不能由 candidate matches 推成正式資料資格。

> 本目錄保存日期化驗收、調查與交接證據。它們描述各自的範圍與時間點；目前專案狀態請看 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md)，產品操作請看 [APPLICATION_MANUAL](../07_guides/APPLICATION_MANUAL.md)。主題相同不代表證據可互換，舊報告中的待辦也不自動成為目前待辦。

## 先從這裡開始

1. [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md)：目前狀態、未成熟項目與阻礙。
2. [10/08 產品補完缺口再核對](BALDR_COMPLETION_GAP_REVIEW_20261008.md)：近期補完範圍與缺口入口。
3. [10/08 排程修復](BALDR_SCHEDULE_REPAIR_20261008.md)：近期排程修復的證據入口；查更早時點再讀 [9/30 排程修復](SCHEDULED_OPERATIONS_REPAIR_20260930.md)。
4. [10/09 排程與 Codex automation 修正](BALDR_SCHEDULE_REMEDIATION_20261009.md)：21 個 Task 的回讀結果、仍未解除的來源缺口與回復資訊；producer 結果與排程 exit code 分開判讀，共同只讀操作規則見 [排程稽核 Runbook](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md)。
5. [10/09 產品補完恢復開發基線](BALDR_COMPLETION_RESUME_20261009.md)：記錄 checkpoint 後的工作分工與首輪驗證；不是產品完成或發布收據。原暫停點見 [10/09 交接](BALDR_COMPLETION_HANDOFF_20261009.md)。
6. [10/10 複合研究真人驗收](BALDR_COMPOSITE_HUMAN_CHECK_20261010.md)：自動化旅程已通過，但真人結果尚未取得；只完成逐步真人操作並留下結果後才算驗收。
7. [10/10 補完進度](BALDR_PRODUCT_COMPLETION_STATUS_20261010.md)、[P08 行情證據](BALDR_P08_PRICE_EVIDENCE_SLICE_20261010.md)與[前向現金開戶](BALDR_P08_CASH_SEED_SLICE_20261010.md)：完整待辦範圍、同次唯讀取值及版本專屬空帳戶；不代表 daily／策略績效資格完成。
8. 按下方主題地圖選擇索引；需要操作步驟時回到 [APPLICATION_MANUAL](../07_guides/APPLICATION_MANUAL.md)。

- [10/12 補完恢復增量](BALDR_COMPLETION_RESUME_PROGRESS_20261012.md)：治理後 M27 封套、Root 串行 QA、Main 原生診斷及 Health 來源重封；按具名收據判讀，不授完整工作包或 Gate 接受。
- [10/14 補完暫停 checkpoint](BALDR_COMPLETION_CHECKPOINT_20261014.md)：P01 效能暫緩、P08 六組限定 PASS、未封存共同接線、Root 全量來源讀回與恢復順序；完整 Gate 尚未接受。

<a id="主題地圖"></a>
## 主題地圖

| 主題 | 入口 | 範圍 |
|---|---|---|
| 產品、個股研究與 UX | [產品與個股研究索引](PRODUCT_UX_QA_INDEX.md) | H20、BALDR B01–B14、功能驗收鏈、Watchlist、投資組合與圖表。 |
| 資料、ML 與來源治理 | [資料與 ML 索引](DATA_ML_GOVERNANCE_QA_INDEX.md) | R026／R031、ML Shadow、前瞻證據、PIT、基本面與來源接受。 |
| 跨工作流整合 | [整合索引](INTEGRATION_QA_INDEX.md) | WP1–WP5、Task Loop、Continuity／Decision Journey、LUNA 與跨工作流收據。 |
| 程式規模與產品落差研究 | [2026-10-12 固定研究基線](../09_archive/product_research_baseline_20261012/README.md) | 行數、長檔案／函式、精確 AST 候選與產品交付診斷；重構前沿用，未做效能或完整產品驗收。 |
| 營運與測試 | [營運與測試索引](OPERATIONS_TESTING_QA_INDEX.md) | 排程、資料更新效能、測試路由、固定路徑與維運證據。 |
| 儲存與冷封存 | [C 槽冷封存狀態對照（2026-10-09）](C_DRIVE_QA_COLD_ARCHIVE_RECONCILIATION_20261009.md) | 第一批 6/6、第二批 28/28 已按終態收據完成；摘要未重新計算全量 SHA，容量數字是時間點快照。 |

## 相容深連結

<a id="ml-shadow-與前瞻證據"></a>
### ML Shadow 與前瞻證據

前瞻與 ML 收據請從[資料與 ML 索引](DATA_ML_GOVERNANCE_QA_INDEX.md)進入；目前模型狀態依 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md) 判讀。

<a id="排程與自動化"></a>
### 排程與自動化

排程修復、稽核與測試收據請從[營運與測試索引](OPERATIONS_TESTING_QA_INDEX.md)進入；全排程共用操作見 [BALDR Scheduled Audit Runbook](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md)。

<a id="h20-個股研究"></a>
### H20 個股研究

個股研究與 H20 收據請從[產品與個股研究索引](PRODUCT_UX_QA_INDEX.md)進入；目前狀態依 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md) 判讀。

<a id="wp1wp5-package-evidence-index"></a>
### WP1–WP5 工作包收據索引

工作包收據已移至[整合索引](INTEGRATION_QA_INDEX.md#wp1wp5-package-evidence-index)。保留此錨點供既有連結使用；原收據仍保留各自範圍，不代表全部工作包已通過。

<a id="baldr-b01b14"></a>
### BALDR B01–B14

功能收據已移至[產品與個股研究索引](PRODUCT_UX_QA_INDEX.md#baldr-b01b14)。保留此錨點供既有連結使用；依產品補完缺口表判讀各自範圍。

## 閱讀與歸檔規則

- QA 原文保存當時輸入、失敗、結果、回滾與接受邊界；入口摘要只供導覽，不改寫證據結論。
- **生命週期**：日期或「完成」標籤不代表可搬移。仍有未解 Gate／重驗、活躍文件引用、測試／腳本依賴或固定輸出路徑的收據留在本目錄；只有結案、替代入口明確且依賴解除後才歸檔，保留舊路徑導引與原件 bytes／hash。詳見 [DOCUMENTATION_STRUCTURE](../00_core/DOCUMENTATION_STRUCTURE.md#qa-evidence-retention)。
- 超長報告先讀標題、開頭的範圍／結論及本頁入口，再依問題查原始章節；不要把整份 terminal dump 當成目前狀態。
- 全 repository 的文件分類、逐檔核讀狀態與未解矛盾見 [全 docs 文件治理狀態矩陣](../09_archive/document_governance_baseline_20261011/DOCUMENT_GOVERNANCE_STATUS_MATRIX_20261011.md) 及[逐檔 manifest](../09_archive/document_governance_baseline_20261011/DOCUMENT_GOVERNANCE_PATH_MANIFEST_20261011.csv)；矩陣不是產品現況 SSOT，產品狀態仍以 Snapshot 為準。四個主題索引與冷封存對照表提供 QA 內容文件導覽；逐篇核讀進度與尚未完成的覆蓋核對見矩陣及 Coverage History。索引可達不代表正文已核讀或驗收通過。
- G02／G03／G04／G05／G10 的逐項裁決、修復與未驗收界線見[五項治理問題收據（2026-10-12）](DOCUMENT_GOVERNANCE_ISSUE_RESOLUTION_20261012.md)；工程回歸與自然排程事件、完整產品接受分別判讀。
- **2026-08-14 BALDR 本機狀態報告**：JSON 與 HTML 原件已逐位元組封存至 [歷史報告套件](../09_archive/project_status_2026_08_14/README.md)；[舊 QA 路徑相容導引](project_status_2026_08_14/README.md)保留原路徑入口。這是當日 CPU／MCP／Git／QA 快照，不代表目前狀態；現況看 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md)，來源 bytes／SHA 與依賴檢查見 [Coverage History Entry 117](../09_archive/DOC_COVERAGE_HISTORY_2026.md#coverage-entry-117)。
- 其他 JSON 收據與機器／報告伴隨物，仍須與對應說明文件一起判讀；不要只憑檔名把它們當作獨立產品文件。
- 歷史 archive 的定位與規則見 [docs/09_archive README](../09_archive/README.md)；完整文件分類見 [DOCUMENTATION_INDEX](../00_core/DOCUMENTATION_INDEX.md)。
- 已歸檔 QA： [文件編碼稽核（2026-06-16）](../09_archive/DOCUMENT_ENCODING_AUDIT_2026_06_16.md)、[文件與 Roadmap 重整稽核（2026-07-03）](../09_archive/DOCUMENTATION_ROADMAP_REBASELINE_AUDIT_2026_07_03.md)、[Pre-push 文件治理稽核（2026-07-06）](../09_archive/DOCUMENTATION_PRE_PUSH_AUDIT_2026_07_06_HISTORY.md)、[Pre-V2 非排程 readiness closeout（2026-07-06）](../09_archive/PRE_V2_NON_SCHEDULE_READINESS_CLOSEOUT_2026_07_06_HISTORY.md)、[ML Shadow 推論操作 closeout（2026-07-15）](../09_archive/ML_SHADOW_INFERENCE_OPERATIONS_CLOSEOUT_2026_07_15_HISTORY.md)、[SQLite inspector 關閉探測（2026-09-15）](../09_archive/QT_SQLITE_INSPECTOR_SHUTDOWN_PROBE_2026_09_15.md)。
