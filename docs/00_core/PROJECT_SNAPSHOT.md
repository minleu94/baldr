# PROJECT_SNAPSHOT（目前狀態）

> **Snapshot 職責與歷史可追溯性聲明（2026-11-04 安全瘦身）**
> 本檔為 Baldr 現行狀態摘要與風險入口，只保留各主要工作領域的最新有效狀態、已驗收／已實作能力、尚未通過的 Gate、重要限制、下一步，以及通往各權威規格與 QA 證據檔的連結。
> 瘦身前的逐輪 QA 與中間進度完整原件保留於 Git 歷史（HEAD Commit `1e76f2fdb49e05c4dd378898b851734c2a7e7876`、Blob SHA `daeb931fc104c5f90537058c0fd3ab1188f3de3f`、SHA-256 `73ab53dfd4034e52dca7056fb458029ec1144114a9041a4978725f92719ee721`、UTF-8 `293,496` bytes／`174,950` 字元／`729` 行），可隨時透過 `git show daeb931fc104c5f90537058c0fd3ab1188f3de3f` 完整恢復。

**階段與決策**：產品完成度與 Gate 契約見 [PRODUCT_ROADMAP_POST_REFACTOR.md](PRODUCT_ROADMAP_POST_REFACTOR.md) 及 [Owner 決策與外部依賴表](PRODUCT_ROADMAP_POST_REFACTOR.md#21-owner-decisions-and-remaining-external-dependencies)；六個月工程優先序（E0–E6）見 [ROADMAP_6M_ENGINEERING.md](ROADMAP_6M_ENGINEERING.md)；現行系統架構見 [system_architecture.md](../01_architecture/system_architecture.md) 與 [current/README.md](../01_architecture/current/README.md)；目標架構見 [FINAL_TARGET_ARCHITECTURE.md](../01_architecture/target_architecture_2026_09_22/FINAL_TARGET_ARCHITECTURE.md)（目標設計不得當作已實作或已驗收）。

### 狀態分類與全域驗收總覽（截至 2026-11-07）

| 狀態分類 | 涵義與判準 | 目前適用項目摘要 |
|---|---|---|
| **已驗收（限定範圍）** | 具真機／Owner UAT 或具名範圍簽認收據；**不外推至未驗收範圍** | **Gate 0**（產品核心定位）、**Gate 1**（2026-11-02 Owner 原生 GUI UAT 限定範圍接受：Workbench「今日策略建議」唯讀／Paper 路徑，非全市場／非 ML／非無頭腳本）、**V2 Release Closeout** `2026.10.21+06a4e1c15ed9`（限定候選範圍）、**首次設定全新包本機出口**（`Baldr-Daily-Research-143`） |
| **已實作／工程驗證通過（待 Gate 或真人 UAT）** | 程式碼、單元／整合測試与隔離驗證 `PASS`，但尚未完成正式 Gate 簽認或自然日累積 | **Gate 1 垂直閉環與 Workbench Advice 橋接**、**UI/UX 呈現審查 Round 1–101 與 Opus M1–M169**、**2026-10-27 畫面與非同步載入效能切片**、**L2 產業題材地圖獨立模組**、**Storage 外移與唯讀檢查** |
| **正在開發／證據收集中** | 進行多操作日 dry-run、自然日累積或缺口收斂中 | **Gate 2 每操作日更新與每週 Owner 覆盤**（已核對 3 個操作日 `2026-10-30`、`2026-11-02`、`2026-11-04` 唯讀 rowset 與數量門檻，及 3 個歷史週期 Owner 覆盤簽認；2026-11-04 wrapper exit 2 已確認為 Paper health 前置資料 blocked 後的 fail-closed 結果；仍待合格 status／baseline、逐日包具名 review 與排程核准）、**Gate 3 候選資料源 shadow/forward 觀察**、**MOPS 月營收與季報 PIT 缺口收斂** |
| **路線圖後續／條件式（尚未通過 Gate）** | 路線圖所列後續能力尚未達各自 Exit Criteria；選配與條件式範圍不構成必做或 production 承諾 | **Gate 4**（可選 Portfolio Coach）、**Gate 5**（Signal Effectiveness & Pruning）、**Gate 6**（Position Health & Exit v1）、**Gate 7**（僅在 Gate 5 有可判讀 baseline 後考慮 ML Shadow，不承諾 production ML）；正式排程寫入仍須另獲 Owner 明確核准 |
| **已延後（Owner Deferred）** | Owner 明確裁決延後，不阻塞每日規則型投資閉環 | **11 項 P0 付費／外部商業與籌碼衍生資料源**（見 [Owner 決策表](PRODUCT_ROADMAP_POST_REFACTOR.md#21-owner-decisions-and-remaining-external-dependencies)）、**題材有向供應鏈／跨期強弱（M75）** |
| **僅研究候選（Research-only）** | 僅供離線或研究參考，禁止升格為正式宣稱 | **Promoted 缺完整接受證據之策略候選**、**Q2 季報 MOPS T164／PDF 候選與 Fubon 歷史 candles 探測**、**DannyQuant 外部架構對照** |
| **未知／待確認（Unknown）** | 缺官方歷史事件、缺來源憑證或現況待裁決 | **月營收 719 筆 `degraded`（686 筆缺 F22 公告事件、31 筆舊 static snapshot 列仍 degraded〔另存修訂版本已 observed〕、2 筆 `3712` 子公司 selector 邊界）**、**`2330/2026-Q2` T164 172 列與 PDF 4 筆未解差異（正式季報列數仍為 `0`）**、**價格選股 5 筆 `UNKNOWN` 與名錄來源 clock** |

---

### 核心工作線最新有效狀態

#### 1. 產品 Gate 0 / Gate 1 / Gate 2 / Gate 3 進度與操作閉環
- **Gate 0 & Gate 1（每日盤後投資決策閉環）**：
  - **2026-11-02 Owner 原生 GUI UAT 與限定範圍接受**：在 Baldr Workbench「今日策略建議」以原生 GUI 核對 2026-11-02 每日 Advice（5 筆候選：`1416`、`1528`、`1456`、`1232`、`1235`，決策日與行情資料日均為 `2026-11-02`）；展開 `1416` 卡可讀動作、理由、品質與未知限制；當日來源唯讀回讀結果 `rec_ab35aaa1276841879f706f9d4e10486a` 對齊身份鏈；確認既存 `1569`／`2026-10-28` Journal `accepted` 決定可找回。Owner 接受 Gate 1 日常 Advice 僅限 read-only／paper 限定範圍；全市場 coverage、正式來源／PIT、ML 分支與排程寫入不外推為已驗收。詳見 [BALDR_GATE1_DAILY_E2E_20261028.md](../06_qa/BALDR_GATE1_DAILY_E2E_20261028.md#2026-11-02-owner-原生-gui-uat-與-gate-1-限定範圍接受)。
  - **2026-10-26 方向重收斂原則**：工作樹收斂以 Gate 1 垂直流程（市場與資料日期 → 候選／明確排除 → Why／Why Not／Inaction → 進場／停損／目標價 → 下次檢視與研究紀錄讀回）為核心，不新開橫向探索分支。
  - **Workbench Advice 與決策橋接能力（已實作驗證）**：包含 Guided Advice 缺策略契約 fail-closed、流動性 Gate 投影、未知欄位與來源追溯完整性、保存來源 hash 與 exact 缺欄回查、快速判讀摘要與信心欄、人工研究決定與下次檢視設定、跨頁導覽與時間軸全文檢索（UI 列表維持最新 500 筆，搜尋代號或 result ID 穿透查詢完整 Journal）、重開機 deterministic replay、策略晉升對帳與可選 ML 失效時保留規則啟動。完整收據見：
    - [BALDR_GATE1_DAILY_E2E_20261028.md](../06_qa/BALDR_GATE1_DAILY_E2E_20261028.md)
    - [BALDR_WORKBENCH_ADVICE_SOURCE_BRIDGE_20261024.md](../06_qa/BALDR_WORKBENCH_ADVICE_SOURCE_BRIDGE_20261024.md)
    - [BALDR_GATE1_ADVICE_UNLOCK_20261027.md](../06_qa/BALDR_GATE1_ADVICE_UNLOCK_20261027.md)
    - [BALDR_WORKBENCH_ADVICE_CARD_LAYOUT_20261027.md](../06_qa/BALDR_WORKBENCH_ADVICE_CARD_LAYOUT_20261027.md)
    - [BALDR_WORKBENCH_ADVICE_QUICK_READ_RESPONSIVE_20261027.md](../06_qa/BALDR_WORKBENCH_ADVICE_QUICK_READ_RESPONSIVE_20261027.md)
    - [BALDR_WORKBENCH_ADVICE_COMPARISON_FIELDS_20261028.md](../06_qa/BALDR_WORKBENCH_ADVICE_COMPARISON_FIELDS_20261028.md)
    - [BALDR_WORKBENCH_ADVICE_STATE_CLARITY_20261027.md](../06_qa/BALDR_WORKBENCH_ADVICE_STATE_CLARITY_20261027.md)
    - [BALDR_WORKBENCH_ADVICE_EMPTY_STATE_20261025.md](../06_qa/BALDR_WORKBENCH_ADVICE_EMPTY_STATE_20261025.md)
    - [BALDR_ADVICE_CLASSIFICATION_20261024.md](../06_qa/BALDR_ADVICE_CLASSIFICATION_20261024.md)
    - [BALDR_DAILY_DECISION_NEXT_ACTION_20261024.md](../06_qa/BALDR_DAILY_DECISION_NEXT_ACTION_20261024.md)
- **Gate 2（每操作日更新與每週 Owner 覆盤）**：
  - **2026-11-02 至 2026-11-04 最新狀態（進行中，未結案）**：
    1. **三操作日工程收據**：已核對 `2026-10-30`、`2026-11-02`、`2026-11-04` 三個操作日（唯讀 event rowset 分別為 2,058／2,070／2,061 筆，綁定 Task Scheduler 時間窗與 rowset hash），三日操作日數量門檻已滿足（`qualifying_record_count=3`）。歷史 capture receipts 未記錄 `db_path` 且未保存 producer PID ancestor chain，不回填改寫原始收據。
    2. **三週期歷史覆盤簽認與隔離機制**：Owner（`Archie`）已完成 `2026-09-28..2026-10-04`、`2026-10-12..2026-10-18`、`2026-10-19..2026-10-25` 三個歷史週期的覆盤簽認（`coverage_only`）。隔離 working copy smoke 驗證重複輸入冪等性（首次 1,686 筆、第二次 0 筆新增）；Action Item lifecycle 驗證 5 項目 10 事件，目前僅涵蓋單一 review period，尚未建立跨週真實 Owner 節奏。
    3. **明確界線與未結案原因**：2026-11-04 子管線 exit `0`，外層 scheduled evidence pipeline wrapper 因 Paper health refresh／baseline 前置狀態 blocked 而依設計回傳 `2`；精確原因與不可沿用舊 baseline 的保護行為見 [2026-11-07 因果複核](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-11-07-gate-2-wrapper-exit-2-因果複核)。仍缺合格的當日 status／baseline、當日 manual pipeline dry-run、逐日包具名 Owner review；部分 recovery 證據缺 day binding。目前 `scheduler_readiness=not_ready`、`formal_evidence_credit_allowed=false`、`production_scheduler_allowed=false`；本輪 Task Scheduler 時間窗只綁定工程 capture，不構成正式 `FA_Data` writer 已註冊、啟用或獲准的證據。自然 outcome 未成熟／觀測受限不是 Gate 2 解鎖條件。**不得因操作日數量門檻滿足即宣告 Gate 2 通過或啟用正式排程**。
  - **Paper 輸入新鮮度（台北決策日 2026-11-06）**：正式 Paper DB 停在 2026-09-07（27 snapshots），Paper ledger 停在 2026-09-08（8 events），Health read model 停在 2026-10-20，尚無 11/06 Health baseline。另有 11/06 六持倉 repo 隔離 candidate snapshot，status=`passed` 但 `candidate_only=true`、`formal_credit=false`，且未含同日 Scheduler instance／trigger receipt，因此不解除正式來源或排程狀態；位置身份、成交 lineage、thesis 與 PIT condition 等仍需各自證據。詳見[Paper／持倉資料 freshness 盤點](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-paper與持倉健康coverage)。
  - **相關工程防線與收據**：臨時休市日曆 sidecar（`2026-10-23` 颱風休市具名略過）、排程證據重放隔離、每週候選稽核、Paper 成交匯入預覽、Formal Owner 放行檢查。詳見：
    - [BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md)（含 [2026-11-02 Owner 週期決定保存與容量修正](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-11-02-owner-週期決定保存與每日-outcome-manifest-容量修正)、[2026-11-02 排程週報可讀性盤點](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-11-02-排程週報可讀性與容量唯讀盤點)、[2026-11-03 三操作日 outcome dry-run](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-11-03-三操作日-outcome-dry-run-與未發布年度行事曆分類修正)、[2026-11-04 工程證據與剩餘界線](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-11-04-gate-2-操作日工程證據與剩餘界線)）
    - [BALDR_GATE2_WEEKLY_OWNER_REVIEW_WORKFLOW_20261026.md](../06_qa/BALDR_GATE2_WEEKLY_OWNER_REVIEW_WORKFLOW_20261026.md)
    - [BALDR_MARKET_SESSION_TEMPORARY_CLOSURE_CADENCE_20261026.md](../06_qa/BALDR_MARKET_SESSION_TEMPORARY_CLOSURE_CADENCE_20261026.md)
    - [BALDR_SCHEDULED_EVIDENCE_REPLAY_ISOLATION_20261025.md](../06_qa/BALDR_SCHEDULED_EVIDENCE_REPLAY_ISOLATION_20261025.md)
    - [BALDR_WEEKLY_REVIEW_CANDIDATE_AUDIT_20261025.md](../06_qa/BALDR_WEEKLY_REVIEW_CANDIDATE_AUDIT_20261025.md)
    - [BALDR_WEEKLY_COLLECTION_DETAIL_QA_20261025.md](../06_qa/BALDR_WEEKLY_COLLECTION_DETAIL_QA_20261025.md)
    - [BALDR_DAILY_WEEKLY_DISCLOSURE_QA_20261025.md](../06_qa/BALDR_DAILY_WEEKLY_DISCLOSURE_QA_20261025.md)
    - [BALDR_PAPER_FILL_IMPORT_PREVIEW_QA_20261025.md](../06_qa/BALDR_PAPER_FILL_IMPORT_PREVIEW_QA_20261025.md)
    - [BALDR_FORMAL_OWNER_CLEARANCE_20261025.md](../06_qa/BALDR_FORMAL_OWNER_CLEARANCE_20261025.md)
    - [BALDR_PROGRAM_READINESS_LIVE_UI_20261025.md](../06_qa/BALDR_PROGRAM_READINESS_LIVE_UI_20261025.md)
    - [BALDR_P0_DECISION_CLARITY_QA_20261025.md](../06_qa/BALDR_P0_DECISION_CLARITY_QA_20261025.md)
    - [BALDR_FORMAL_INPUT_PATH_RECHECK_20261024.md](../06_qa/BALDR_FORMAL_INPUT_PATH_RECHECK_20261024.md)
    - [BALDR_LIVE_MARKET_FRESHNESS_RECHECK_20261024.md](../06_qa/BALDR_LIVE_MARKET_FRESHNESS_RECHECK_20261024.md)
    - [BALDR_DAILY_UPDATE_OFFLINE_CLOSED_LOOP_QA_20261024.md](../06_qa/BALDR_DAILY_UPDATE_OFFLINE_CLOSED_LOOP_QA_20261024.md)
- **Gate 3（候選資料源 Shadow／Forward 觀察）**：
  - 已實作 forward source observation chunk cap 與觀察可見度摘要，自然交易日（`>= 15` 個交易日）仍在累積中，未升格為正式來源。詳見 [BALDR_FORWARD_SOURCE_OBSERVATION_CHUNK_CAP_20261026.md](../06_qa/BALDR_FORWARD_SOURCE_OBSERVATION_CHUNK_CAP_20261026.md) 與 [BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md)。

#### 2. MOPS 月營收、季報 PIT 與 P0 資料品質盤點
- **Owner 公開資料研究取用指示（2026-10-28）**：Owner 明確指示研究可用公開資訊應可取用，不因嚴格驗證門檻一律阻斷；但 `observed` vs `degraded`、缺公告日、重述與欄位衝突仍須誠實標示，不得將 `degraded` 偽裝為已驗證 PIT。契約見 [MONTHLY_REVENUE_FULL_SCOPE_CONTRACT.md](../03_data/MONTHLY_REVENUE_FULL_SCOPE_CONTRACT.md#owner-研究取用指示2026-10-28) 與 [MONTHLY_REVENUE_RESEARCH_PIPELINE.md](../07_guides/MONTHLY_REVENUE_RESEARCH_PIPELINE.md)。
- **2026-09 月營收來源版本鍵複核**：`3390`、`4426`、`4577`、`4739`、`6441` 的 MOPS F22 候選頁已擷取並確認 parser 可定位唯一「本月／營業收入淨額」欄。用 Decimal 比對時五筆 F22 目前頁均不等於 2026-11-05 OpenAPI 候選；正式表五筆均等於 OpenAPI 候選。OpenAPI 金額單位與 F22 數值修訂時間尚未核實，因此差異未裁決，不能認定哪個值正確。QA 提到的 `6825`、`7867` 仍缺可核候選與正式列。詳見[月營收 key-only 交叉核對](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-monthly-revenue-version-key-crosscheck)、[五鍵 F22 候選原件](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-monthly-revenue-f22-five-key-capture)及[parser selector 與跨來源值核對](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-monthly-revenue-f22-five-key-value-crosscheck)。
- **月營收全量現況（正式 SQLite 唯讀讀回截至 2026-11-05）**：
  - 正式 `monthly_revenue` 共 **`251,949` 筆**：**`251,230` 筆 `observed`**、**`719` 筆 `degraded`**、**`0` 筆 `null`**。
  - **剩餘 `719` 筆 `degraded` 具名拆解**：
    1. **`686` 筆缺對應 MOPS F22 公告事件**（含 4130、5371、8183、2867、6806 五檔共 `664` 筆長序列缺口，以及 6884 和 20 筆單期缺口；五檔於 2026 年停止交易／終止市場資格的日期已另核官方公告，但這不補出歷史公告時鐘，歷史資料仍保留，僅自有效停止交易日起排除於當期可交易 universe，保持 `degraded`）。
    2. **`31` 筆 2026-06-16 舊 static snapshot 的晚公告版本問題**：舊列仍為 `degraded`；已另存 31 筆 F22 detail revision，公告日為 `2026-06-18` 至 `2026-10-12`，新版本 `available_date=2026-10-30` 且品質為 `observed`。新版本不會把舊快照值追溯變成已公告資料。
    3. **`2` 筆 `3712`（永崴投控 `2026-01`、`2026-02`）子公司 F22 selector 邊界**（待獨立 multi-company F22 規則處理前保持 `degraded`）。2026-11-06 對已保存頁面做 metadata-only readback，兩期都只是相同的 34 個代碼 selector（母代碼加 33 個子公司），沒有 issuer-detail mapping；尚未發出新查詢。詳[指定代碼候選只讀追查](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-mops-existing-candidate-targeted-followups)。
  - **最新月營收期別與候選**：正式庫最新期別仍為 `2026-09`，共 1,862 列（`available_date=2026-10-30`）。2026-11-05 MOPS 候選同一期有 1,864 列（TWSE 997、TPEx 867）；候選新增 key 為 6825、7867，兩檔於 2026-10-30 才轉入上市／上櫃市場。1,862 個共通 key 中 1,857 個數值相同；3390、4426、4577、4739、6441 五個不同值目前是 unresolved source/version conflict，雖有初始 F22 公告，尚無保存的更正／修訂證據。候選未套用；兩個新增 key 也缺正式公告 mapping 與 PIT 資格。詳見 [2026-11-05 正式讀回與候選捕獲](../06_qa/MOPS_MONTHLY_REVENUE_CONFLICT_REAUDIT_20261028.md#2026-11-05-正式月營收讀回與最新候選捕獲)。
  - **UI 與推薦防線**：個股頁與月營收畫面清楚標示缺營收值或缺公告日；當啟用月營收 YoY 門檻時，推薦與選股自動排除 `degraded` 列，不混入通過名單。
  - **每日更新候選保存**：Daily Quick Update 已接線雙市場（sii／otc）MOPS OpenAPI 靜態快照候選擷取，並防範靜態報表日期（如 `2026-05`/`2026-06` 3,680 筆）誤升格為正式公告日。
  - **完整收據連結**：
    - [MOPS_MONTHLY_REVENUE_CONFLICT_REAUDIT_20261028.md](../06_qa/MOPS_MONTHLY_REVENUE_CONFLICT_REAUDIT_20261028.md)（含 [2026-10-30 剩餘 719 筆 degraded 盤點裁決與 UI 排除驗證](../06_qa/MOPS_MONTHLY_REVENUE_CONFLICT_REAUDIT_20261028.md#2026-10-30-剩餘-719-筆-degraded-盤點裁決ui-清楚顯示與推薦排除驗證)）
    - [MOPS_DAILY_SNAPSHOT_CAPTURE_QA_20261029.md](../06_qa/MOPS_DAILY_SNAPSHOT_CAPTURE_QA_20261029.md)
    - [MONTHLY_REVENUE_FULL_SCOPE_ACCEPTANCE_20261021.md](../06_qa/MONTHLY_REVENUE_FULL_SCOPE_ACCEPTANCE_20261021.md)
- **季報 PIT（`2330/2026-Q2`）與 P0 品質盤點現況**：
  - 已完成 MOPS 季報公告事件候選 hash 讀回、版本綁定、T164 XBRL 橋接（Round 99 修復 `mops_t164_pdf_disposition_bridge.py` 語法錯誤，`mypy` 1,161 檔 0 issues）與 PDF 財報對照。
  - **重要限制（未解差異）**：`2330/2026-Q2` 候選共有 `172` 列 T164 XBRL 映射，但與官方財報 PDF 核對仍有 **`4` 筆語義／口徑差異未解**，因此正式 `fundamental_statement_items` 的 Q2 正式列數仍維持 **`0`**（fail-closed，不寫入未解衝突數值）。
  - **全市場正式季報 coverage**：`fundamental_statement_items` 有 `1,645,555` 列、涵蓋 2014-Q2–2024-Q1，但全部 `degraded`、公告日全空，批次 `available_date` 不是 PIT 公告時鐘；歷史有 `1,364` 個代碼－季別缺少至少一類報表。2024-Q2–2026-Q1 正式列為 0 且完整 issuer 分母未知；2026-Q2 正式列為 0，現存 306,067 列跨 TWSE／TPEx 候選全部不具 aggregate feature eligibility。2026-Q3 於 2026-11-05 尚未到法定申報期限；11/06 OpenAPI 隔離候選已觀測到 496 列 Q3 preview，但母體、公告時鐘與報表 scope 未確認。2026-11-06 只讀回查也確認現有 `5371/2026-Q2` 數值候選與公告 mapping 均未命中；此缺席不能證明未申報或無申報義務。詳見[季報 coverage 與 PIT 缺口](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-05-全市場季報coverage與pit缺口)及[指定代碼候選只讀追查](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-mops-existing-candidate-targeted-followups)。
  - **候選原件擷取（2024-Q2）**：2026-11-05 從 TWSE／TPEx 六個 MOPS 財報端點隔離保存 79,203 列 candidate observation；僅供核對目前回應，沒有正式 DB 寫入，不能補足歷史 PIT 或 issuer 分母。詳見[候選原件擷取紀錄](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-05-2024-q2-mops-candidate-capture)。
  - **最新季度 OpenAPI 候選（2026-Q3）**：2026-11-05／06 執行 26 個固定官方端點；全部 request receipts 讀回驗證，496 列 preview，其中 18 列留在 key/schema review。此為當下觀測，不代表完整市場或 PIT，沒有正式 DB 寫入。詳見[季度 OpenAPI 候選紀錄](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-quarterly-openapi-latest-candidate)。
  - **其他資料域成熟度**：market／industry indices 更新至 2026-11-05，但缺逐列來源／可得時鐘；2026-11-06 唯讀 schema metadata 盤點另確認兩表無宣告主鍵，僅有日期欄，未見 source/version/availability 欄。institutional flows、credit transactions、TDCC 仍為 candidate-only（最新資料約至 2026-09）；其 schema 雖有 available／observed／source-version 欄位，尚未核實欄值、時鐘可信度或修訂覆蓋。月營收與季報 schema 也含公告／可得時鐘及版本欄，但欄位存在不代表值或來源合格；broker flows 有約一年短史且 schema 未見明示公告／可得／版本欄，仍待來源重新驗證。資料表名稱清單沒有同名正式公司行動、官方市場事件或交易日曆表；不能因此推論其他資料表沒有相關證據。2026-11-06 原四類候選來源的 19 個 Forward 窗口無命中；後續 TWSE 處置／注意資訊 bounded 候選補抓在 5/19 個窗口找到 14 筆代碼日期候選，但 38 個來源警告仍開啟。TPEx 11395／11396 當前快照已 candidate-only 隔離保存，合計 19,054 bytes；metadata-only 比對 19 個 Forward warning windows 為 0 命中，僅表示當前快照未匹配，不能證明歷史窗口無事件或關閉警告；來源歷史範圍、逐事件可得時間與完整性仍 unknown。詳見[TPEx Open Data 當前快照擷取與窗口比對](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-tpex-current-snapshot-window-crosscheck)及[schema metadata 唯讀盤點](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-正式資料庫資料表-schema-metadata-唯讀盤點)。E-Shop 歷史產品是付費且仍屬 Owner Deferred，未訂購或下載。詳見[其他市場資料域 coverage 與來源資格](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-05-其他市場資料域覆蓋與來源資格)、[官方市場事件候選補抓與來源線索](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-official-market-event-candidate-capture)及[TWSE 處置／注意候選窗口補抓](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-twse-disposition-attention-candidate-capture)。
  - **離線 ML 前置資料順序**：先補歷史 universe／身份沿革、日線來源時鐘與價格基礎、公司行動／交易限制及可驗證標籤；現況名錄不能當歷史分母，當前有效價候選也不等於正式 outcome。可重現離線季度候選產生器已將 2024-Q2–2026-Q3 展為 20,270 列：2024-Q2 有 1,825 筆 date-supported／202 筆 unknown，2026-Q3 為 1,986／41；已將 171 筆晚掛牌 episode 與 4 筆 cutoff 前終止 episode 的原始排除列改列為身份未知，使兩季捕獲到的 2,027 個代碼鍵全列候選或未知。這是以 2026-11-06 現況名錄與 2024–2026 終止查詢回看歷史的 candidate-only 結果，不是當時可得資料或完整分母；原始來源中 27 筆缺掛牌日的終止列有 27/27 在 cutoff 前正成交量行情觀測，但正式日線沒有市場／來源時鐘，不能證明當季身份連續或完整分母。日線 publication receipt 可綁定有原件的捕獲版本，但正式 `daily_prices` 尚無逐列歷史可得時間；最新 adjustment sidecar 已從 canonical 全量重建一致（12,956/12,956），但僅 TWSE 兩種事件、含兩條可得時間歧義修訂鏈，仍標為 prospective-only／非 PIT／非正式來源且未綁定標籤資料集。正式 daily_prices 仍為未還原原始價；v7 研究包仍只對 17 檔子群使用保存的公司行動參考價因子建立調整特徵與股票標籤，並設定 T+21 09:05 成熟欄。總報酬基準以 MFI94U 收盤和同日 TAIEX OHLC 推導開盤代理，不是官方直接發布的開盤值；這不代表正式資料或全市場資格已完成。Forward 標籤仍未備齊：215 個事件仍無 outcome row；截至 2026-11-06，H60 日曆／價格機械投影為 43/215 已到期且有正收盤、172 筆仍在預定日期範圍，未寫入 outcome；這只是 coverage，不是已接受標籤，詳[H60 唯讀成熟度更新](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-h60-maturity-refresh)。月營收／季報與三大法人／信用／分點／TDCC 依預先選定的模型特徵範圍逐域驗證；某域未選入一個實驗，不表示該域已補齊。Paper／Position Health 屬營運資料。若排除資料不足公司，須用決策日當時可知且預先定義的條件，保留下市歷史與排除理由；不得用目前名錄回裁歷史。詳見[ML 前置資料優先序與排除規則](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-pre-ml-data-readiness)、[日線可得時間與價格基礎契約核對](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-日線可得時間與價格基礎契約核對)、[publication receipt 覆蓋盤點](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-日線-publication-receipt-覆蓋盤點)與[2024-Q2 歷史證券名錄試收集](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-historical-issuer-denominator-pilot)及[可重現離線季度候選產生器](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-offline-issuer-quarter-candidate-builder)。
  - **2026-11-08 官方 ODL 前瞻候選收集**：已建立隔離的 TWSE ODL 收集器與本機週一至週五 17:20（台北）候選任務。六個端點預檢通過，但 `saved_source_data=false`；首筆實際擷取預定 2026-11-09，尚未產生可載入資料集。收集器已升至候選格式 v2，成功 run 會保存實際交易日曆解析列、來源收據與 response／row hashes；目前仍沒有實際 run artifact。`decision_at_candidate_utc` 僅記成功來源回應中的最晚實際收件時間，不是固定截面 `decision_at`；arena bundle v2 預計固定 17:30 並將晚到來源降級。固定 20 檔僅供候選觀察，特徵／標籤資格皆為 false。TAIEX TRI 日收盤可由 ODL 11871 對應的 MFI94U 開放資料取得，但尚無已核實的 09:05 TRI 開盤來源；完整公司行動台帳及 bundle v1/v2 收件時間語義仍未閉合，不能交付 Colab 訓練。詳[ML 競技場前瞻候選資料收集說明](../ML_ARENA_FORWARD_CAPTURE.md)。
  - **2024-Q2 名錄候選重新擷取**：11 個官方查詢均 HTTP 200、零重試，共 2,446,947 bytes；候選表 2,027 列：1,825 `candidate_date_backed`、27 `unknown_continuity`、175 `excluded`。TWSE 三份相同 RWD 回應已排除，這份候選仍不完整且不具實際可交易、法定分母、PIT／ML 資格；CSV 與來源 provenance 見[2024-Q2 名錄候選重新擷取](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-issuer-candidate-recapture)。
  - 另已完成 `1541` 缺 OHLC 日確認與富邦歷史 candles 探測、Issuer 例外查核、Recommendation 缺分原因呈現。詳見 [BALDR_DATA_QUALITY_INVENTORY_20261025.md](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md)。

  - **價格標籤與交易日曆核對**：08:30 決策與當日開盤進場的時間慣例吻合；2026 TAIEX 日期與快取日曆 203/203 相符。11/06 已隔離擷取 64 個交易所官方來源回應（63 HTTP 200、1 HTTP 302 本文保留、1,191,640 bytes；64/64 原件 hash／EOF／長度回讀通過）。其中有 1 次手動修正 TPEx 日期格式後的同意圖查詢；沒有自動傳輸重試，但嚴格零重試條件未完全符合。TPEx 年度表 2014–2025 抬頭年份逐年相符但回應 `endDate=20260101`；TWSE RWD 2014–2020 為空、2021–2025 有表列；TWSE OpenAPI 的 `queryYear` 回應則全部是同一份 2026 資料。另保存 TWSE 2019 官方年度日曆 JPG、六個 E-Shop 年度公告頁、三份 TWSE 臨時休市 PDF 及 TPEx 2024 年度／2025 下半年修正版公告與附件。修正後 TPEx 查詢僅查 7/24–25 發文日且為 0 筆，沒有查到 7/23 發出的休市公告；TPEx 臨時休市原件仍缺。2026-11-06 已加入價格標籤逐列 cutoff 修正：股票與 benchmark 路徑的記錄時鐘須符合 training cutoff，未知時鐘的缺價契約 fail closed；Exporter 只傳明示／公告／首次觀測時鐘且不以 event_at 補造；daily_prices eligibility 未提供這些欄位，現行缺價時鐘預期 unknown 並 fail closed；靜態複核已完成，兩個修改檔案 py_compile exit 0，assembler／測試尚未執行；結果仍不具 PIT／ML 資格。價格 spool 仍不保留可按 cutoff 選取的修訂版本，來源時鐘也可能回退 event_at，因此仍不具歷史 PIT／ML 資格。價格標籤及日曆都仍不具 PIT／ML 資格，詳[價格標籤時間、交易日曆與 cutoff 核對](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-price-label-calendar-semantics-audit)與[歷史交易日曆來源試收集](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-historical-trading-calendar-source-capture-pilot)。

  - **2026-11-07 首份 ML 競技場歷史研究資料包**：以本機候選行情、日線資料與月營收建立 17 檔、126 個決策日、2,122 列的 Colab 可載入研究包；T+1 至 T+21 標籤端點均已到期，20 列 2313 依 `rights_event_crossed` 來源旗標排除，原件未證明權利現金對價。短期 ZIP 保留較早版本的排除原因名稱，詳文件說明。包含 5 個完整特徵欄位、Purged Walk-Forward 時間欄及品質報告。這讓第一輪探索資料可開始使用，不改變正式來源／全市場資格；Colab runner 尚未提供 real-research 執行模式。詳[第一份 ML 競技場歷史研究資料包](../03_data/ML_ARENA_FIRST_RESEARCH_DATASET.md)。
  - **2026-11-08 長歷史 ML 競技場研究候選資料包 v9**：v7 基線、v8 T86 個股法人流向及 v9 BFI82U 市場級法人金額已建置；維持 49,802 股票列、3,045 決策日（2014-04-08–2026-10-05）、17 檔 TWSE 固定研究群。T86 與 BFI82U 原件分別覆蓋 3,133/3,133 個交易日；T86 在 49,802 個股票日期有 49,776 列報表觀測、26 列 `security_not_reported` 保留缺值。v9 BFI82U 市場旁表有 3,045 列。價量＋TAIEX 主候選 47,561 列；T86 核心候選 47,555 列；T86 外資舊制／拆分制候選 14,036／33,087 列；BFI82U 外資舊制／拆分制候選 14,126／33,125 列。v9 ZIP SHA-256：`b47a24353ad619480749222d6f45881bc1ce50b7bf12cf43cc0535387c0b0e39`；T86 v8 ZIP SHA-256：`157d8dea11fc4c8d0c1ecb70d39abcdf28993fcb45f2860911e744956a85c98d`。ZIP／sidecar、逐列缺值、日期落後和原候選欄位保存核對通過。這是可載入的受限研究候選，不是完整市場或正式交易資格：17 檔固定 cohort、TAIEX TRI 開盤代理、歷史市值、成本／成交限制仍有限；未訓練、未上傳、未呼叫 Gemini／AGY。詳[長歷史研究資料包與欄位缺口](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。

  - **2026-11-08 全體本機觀測來源輸入包 v2**：新增 2,218 個本機日線觀測代號、5,384,328 列 raw OHLCV／成交資料，以及月營收、季報、法人、融資融券、TDCC、分點與估值來源原件；ZIP SHA-256：`6b693375af8d922f433d72d5704234b143e799ed726555b91b0b4fc0af534666`。來源日期／品質欄與 null/placeholder 統計隨包保存；全體原始日線尚無已生成的調整後特徵／標籤，v9 標籤仍限原固定 17 檔。季報公告日、法人 available date、公司行動 TPEx 覆蓋、TDCC 品質、成本／成交限制等欄位缺口見[研究資料包與 v2 來源覆蓋報告](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。未訓練、未上傳、未呼叫 Gemini／AGY。
  - **2026-11-08 全體觀測代號 T86 候選面板 v1**：沿用本機已捕獲的 3,133 個 TWSE T86 報表日與 450 份原件，對照 v2 觀測代號產生 2,862,799 列稀疏來源面板，1,235 個代碼有匹配紀錄；983 個無匹配代碼保留缺列語義。ZIP SHA-256：`c2afa6c5346cb0ca408750ad86a69b9139c72e987def38d9ce3905e84dfef36a`。這擴大法人來源候選，不擴大 v9 固定 17 檔調整後特徵／標籤；TPEx 法人、全體公司行動還原標籤與成本欄位仍缺。未訓練、未上傳。詳[研究資料包與 T86 覆蓋報告](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。

  - **2026-11-08 全體本機觀測矩陣 v10**：從 v2 的 2,218 個本機觀測代號與 5,384,328 列日線，產生 5,293,734 列樣本（2,215 個代號有樣本）、4,379,223 列價量＋TAIEX＋市場寬度候選；公告日營收候選 3,620,924 列，嚴格 available-date 營收候選 118,032 列。標籤為 T+1 至 T+21 開盤 20 日毛超額報酬，5,051,401 列成熟。ZIP SHA-256：`924c5cd915494750e1ebf80a6e90b7447718c422dde8e9f4badbbb7ee965960c`。TPEx／TWSE 除權息與減資因子共 19,397 列；公司行動類型仍未全覆蓋，權利對價未明窗口留空。T86 本版只封存原件，尚未 join；成本／成交限制、歷史可交易母體及季報特徵仍缺。獨立 package readback 通過；未訓練、未上傳、未寫正式資料庫或呼叫 Gemini／AGY。詳[長歷史研究資料包 v10 與資料缺口](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。
  - **2026-11-08 全體本機觀測矩陣 v12（目前版）**：修正 2026 TWSE 行動事件更新並加強 TPEx 候選表逐年列數、因子、事件鍵及原件雜湊核對。矩陣仍為 5,293,734 列／2,215 個有樣本代號，價量＋TAIEX＋市場寬度候選 4,379,192 列；公告日營收候選 3,620,915 列、嚴格 available-date 候選 118,023 列，成熟總報酬標籤 5,051,361 列。行動來源 2014-01-01–2026-11-06，共 19,407 列；4 個 TWSE 減資來源鍵歧義、9 個因子缺列與權利對價未知窗口均保留為缺值／排除。ZIP SHA-256：`7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb`；獨立逐列讀回與來源核對通過。另已產出每日流動性 Top-150 companion：453,450 列、3,073 個矩陣日期（2014-04-08–2026-11-06），3,023 日選滿 150 檔、50 日零合格；453,450 列均以 `sample_id` 對回主矩陣。其 `core_features_available_at` 是明示決策切點，不是原始來源擷取時間；封包 SHA-256：`191d6914c696e992132a99dfdd4c1f85e7fc500518129be52433b5b89e69d594`。再產生 32,093,284 bytes 的 Colab 直接載入合併包：453,450 列含 10 個核心特徵、兩組可選月營收、標籤與 maturity/status；439,693 列有成熟主標籤、13,757 列保留為空標籤及原 `label_status`。SHA-256：`657c81a9110f16fa9c07bc25427eb328274d4b00d492a10ee8708aef4c5c7a64`；封包與 session 位移／成熟欄讀回通過。仍是本機觀測母體 gross-only 候選，不是官方台灣 50／中型 100 歷史成分；官方歷史可交易母體、季報、未列出的公司行動類型、成本與成交限制仍未補。未訓練、未上傳、未寫正式資料庫、未呼叫 Gemini／AGY。詳[目前 v12 研究資料包、Top-150 名單與 Colab 可載入包](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。
  - **2026-11-08 Top-150 TWSE T86 選配資料包 v1**：在 v2 母包上加入 20 個原始買賣超股數欄的獨立旁表；453,450 列中 358,267 列按 `symbol + available_session_date = symbol + decision_date` 對上 T86，95,183 列保留 missing。母包 439,693 筆成熟標籤與所有 label status 未改。旁表的來源日映射是下一個 TAIEX session 的日期級延遲，並非實際發布時刻；TPEx flow 仍缺，且外資舊／新 regime 分開。封包大小 49,121,738 bytes、SHA-256：`7686cf83d3521f880c7f627c585646ae7399a0fcac22c7e3643b655311587114`；ZIP CRC、資料檔雜湊、逐列 identity 與 label readback 通過。未訓練、未上傳、未寫正式資料庫、未呼叫 Gemini／AGY。詳[競技場研究資料包與欄位缺口](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。
  - **2026-11-08 Top-150 權利事件稽核旁表 v2**：在 T86 選配包上增加 7,823 筆權利對價未知樣本的事件明細，共 7,830 個樣本－事件配對、513 個來源事件；對應原件的 TPEx 114 個事件欄位保留，44 個含付費認股條件、72 個含無償配股條件（2 個兩者兼有）。主資料 bytes、439,693 筆成熟目標及全部 label status 不變；旁表不含目標值，僅 target-audit-only，不能作模型特徵，也沒有重算標籤。封包 SHA-256：`3f9d9d32d81a5020f90fb23d1d962916df767a904f9f1deb16e1e74a5e72b5e5`；builder 與獨立 source rejoin／ZIP readback 通過。未訓練或上傳；詳[競技場研究資料包與欄位缺口](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。
  - **2026-11-08 Top-150 Arena 欄位補件包 v5**：新增 3,133 日 TAIEX OHLC／官方 TRI close 與公式推導開盤代理、453,450 列當日 issuer name metadata，並明列 primary target 與 6 個 feature set 各自的可用時間欄。獨立 source rejoin 重算 benchmark proxy、掃描 5,384,328 列 raw 日線核對名稱，且父包全部非 metadata members SHA 一致；439,693 筆成熟標籤與全體 label status 未變。ZIP 51,872,797 bytes、SHA-256 `e9cb89b591f818c2585a5528759ae964e1d4455c7547db69415e10efbe6fd70a`。第一場價量 Arena 資料已可載入；market/venue、security type、歷史 issuer episode、逐日可成交狀態與淨成本仍是整體欄位缺口，結果暫限本機觀測 Top-150 的 gross 研究。未訓練、未上傳、未寫正式資料庫、未呼叫 Gemini／AGY。詳[競技場研究資料包與欄位缺口](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。
  - **2026-11-08 Top-150 公司行動標籤重算包 v4（目前載入候選）**：以 v3 為父版，453,450 × 120，核心 10 特徵串流不變；按 TWSE 官方比例重算 85 筆受 0050 分割及 5 件普通股面額變更影響的成熟目標，主標籤可用數為 439,693，另 6 筆個股開盤端點仍缺。4763／2025-07-15 既有除權息因子的 available 時鐘將 1 筆標籤延至當日 23:59:59。ZIP SHA-256：`19593023b1371676968bebc1db411c323cd29022bc0d859b1fff10b85b9981fa`；ZIP CRC、85 列重算、核心特徵與非目標串流核對通過。歷史 TWSE 五筆普通股因子未提供首次公告時鐘；TAIEX TRI 開盤仍為 proxy，完整公司行動、歷史市場身份、可成交狀態與成本仍未補。研究候選限定本機觀測 Top-150 gross 資料；未訓練、未上傳 Colab／Drive、未寫正式資料庫、未呼叫 Gemini／AGY。詳[競技場研究資料包與欄位缺口](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。
  - **2026-11-08 Top-150 TPEx 純無償配股併入包 v5（目前載入候選）**：以公司行動重算 v4 為父版，453,450 × 120、10 個核心特徵串流不變；新增 4 個嚴格 TPEx 純無償配股事件，將 57 筆成熟目標併入主標籤，另 3 筆缺端點由 rights-unknown 改列 missing。成熟主標籤增至 439,750、rights-unknown 降至 7,763、缺個股開盤增至 2,787，尾端未成熟 3,150 不變。ZIP SHA-256：`1ffd1df40d87cd5a4d0e850957fe7447a870dcfde668b2813187aee6b0073247`；ZIP CRC、target sidecar 逐列重算、狀態數、核心特徵與非目標串流讀回通過。因子擷取時間不當成歷史公告時間；TAIEX TRI 開盤仍為 proxy，完整公司行動、歷史市場身份、可成交狀態與成本仍未補。本機研究候選限定 Top-150 gross 資料；未訓練、未上傳 Colab／Drive、未寫正式資料庫、未呼叫 Gemini／AGY。詳[競技場研究資料包與欄位缺口](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。
  - **2026-11-08 Top-150 BFI82U 市場流向旁表 v1**：新增 3,073 個決策日、23 個市場級法人金額特徵，來源日期狀態全為 `observed`；保留 foreign legacy／split 制度與 missingness，不改 v5 主包。ZIP SHA-256：`d25f5eb1cb9da9591d4099eed510650992d57f3da154d1ea5d14335938c54f8b`；封包、manifest 與日期 coverage 讀回通過。旁表尚未併入股票主列，不能代替 T86 個股法人資料。
  - **2026-11-08 全體 observed-symbol 減資標籤候選附件 v2**：35 個因減資因子不可用而留空的全體矩陣標籤中，31 筆以三個 TWSE 數值共識事件重算成熟候選；4 筆缺個股開盤端點仍留空。保留 9 列來源修訂 lineage，3536 事件因參考價不一致而排除。`label_available_at` 取 T+21 09:05 與所用因子最早可得時間較晚值；3 筆因子於出場日 23:59 才可得，時間欄相應延後。獨立讀回重算 31 筆 bp 全一致；v12／Top-150 主包不變。ZIP SHA-256：`285028d89937d8c6845706418351c870cc3cf0fc65baf2b38d0f3bc963312b23`。未訓練、未上傳、未寫正式資料庫；詳[競技場研究資料包與欄位缺口](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。
  - **2026-11-08 TPEx 純無償配股標籤候選附件 v1**：由 114 個 TPEx 權利事件逐欄收窄至 4 個純無償配股事件、60 個樣本；依原始日線、同一套 action resolution 與 TAIEX TRI 開盤代理重算，57 筆成熟 bp 候選、3 筆缺個股開盤端點留空。100 筆既有含公司行動標籤的樣本交叉核對 0 差異，獨立讀回對 57 筆重算 0 差異。只作 target-only 附件，原 v5 主包標籤未改；ZIP 31,224 bytes、SHA-256 `3714aeb8c24a441a069784e23dbfb84120d20f6806e3a3924e17a59639e1b5ed`。仍是受來源範圍限制的 gross 研究候選；未訓練、未上傳、未寫正式資料庫。詳[競技場研究資料包與欄位缺口](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。
  - **2026-11-08 Top-150 公司行動標籤隔離包 v3**：以 v5 為父包，保留 453,450 列與 10 個完整核心特徵；TWSE 面額變更／分割候選有 6 個事件命中 91 個持有窗樣本，85 筆原有成熟標籤因精確轉換率尚未確認而清空隔離，另 6 筆原已缺個股開盤端點。v3 有 439,608 筆成熟 gross 標籤、13,842 筆空目標，`decision_at`／`label_available_at` 原樣保留。ZIP SHA-256 `7ebc850a21e042b6e712e663044ee7f8ed53c21286961458dc2c6b9575ddb684`；矩陣 SHA-256 `8b17a4c998269e3fdfda1c9d4e9b097f12951fec3f6e7b1607657e44a45974c7`。封裝 hash／CRC 與核心特徵串流讀回通過。這是目前較安全的 Top-150 載入候選；時間切分可直接用行內時間欄，並不額外要求 PIT 證據收件門檻。未訓練、未上傳 Colab／Drive、未寫正式資料庫、未呼叫 Gemini／AGY。詳[競技場研究資料包與欄位缺口](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。

#### 3. UI/UX 呈現審查（Rounds 1–101）、Opus 修復（M1–M169）與效能非同步載入
- **UI Presentation Review（Rounds 1–101，截至 2026-11-02）**：
  - 歷經 101 輪逐頁與跨頁窄視窗／DPI／splitter／drawer 響應式審查。
  - **重要里程碑**：Round 99（2026-10-31）已修復先前 Round 77–98 反覆記錄的 `data_module/mops_t164_pdf_disposition_bridge.py` 第 411 行語法阻擋，恢復全庫 `mypy` `1,161` 檔 `0` issues；Round 100（2026-11-01）完成全域側欄抽屜（drawer）隨 viewport 寬度動態收斂與重綁定；Round 101（2026-11-02）完成窄視窗與首屏可讀性複核。完整逐輪紀錄與截圖收據見 [BALDR_UI_PRESENTATION_REVIEW_20261028.md](../06_qa/BALDR_UI_PRESENTATION_REVIEW_20261028.md)（含 [Round 99](../06_qa/BALDR_UI_PRESENTATION_REVIEW_20261028.md#2026-10-31-第九十九輪ui-全域收斂台股紅漲綠跌色系一致性深層版面首屏優化與全庫-mypy-解鎖)、[Round 100](../06_qa/BALDR_UI_PRESENTATION_REVIEW_20261028.md#2026-11-01-第一百輪全域頂部版本與來源控制區收斂向下展開抽屜與視窗縮放寬度跟隨綁定)、[Round 101](../06_qa/BALDR_UI_PRESENTATION_REVIEW_20261028.md#2026-11-02-第一百零一輪窄視窗幾何補查與選股頁最小寬度修正)）。
- **Opus → Antigravity UX 修復切片（M1–M169，2026-10-22 至 2026-10-24）**：
  - 完成 M1–M169 全部介面與語義收斂（含首頁市場廣度 `breadth_ratio_bp`、大盤 Regime 受管背景執行、決策品質 M73 保守整體覆盤契約、覆盤歷史與 Legacy 回測游標分頁、參數最佳化已簽指標契約排序防呆、全頁鍵盤導覽與 splitter 保護；M75 題材有向供應鏈因缺逐邊來源與時鐘證據由 Owner 裁決延後）。完整清單見 [BALDR_OPUS_UX_IMPLEMENTATION_CLOSEOUT_20261023.md](../06_qa/BALDR_OPUS_UX_IMPLEMENTATION_CLOSEOUT_20261023.md)、[BALDR_OPUS_UX_REMEDIATION_QA_20261022.md](../06_qa/BALDR_OPUS_UX_REMEDIATION_QA_20261022.md) 與 [QA_RESULTS.md](../../output/tasks/baldr-opus-ux-implementation/QA_RESULTS.md)。
- **2026-10-27 畫面與非同步載入效能切片（已實作驗證）**：
  - **Smart Money（主力／法人流向）**：範圍快取、單趟計算、本地搜尋、欄位寬度估算、刷新保留快照、可見品質與語義重疊剖析：
    - [BALDR_SMART_MONEY_SCOPE_CACHE_20261027.md](../06_qa/BALDR_SMART_MONEY_SCOPE_CACHE_20261027.md)
    - [BALDR_SMART_MONEY_SCOPE_SEARCH_20261027.md](../06_qa/BALDR_SMART_MONEY_SCOPE_SEARCH_20261027.md)
    - [BALDR_SMART_MONEY_COLUMN_MEASUREMENT_20261027.md](../06_qa/BALDR_SMART_MONEY_COLUMN_MEASUREMENT_20261027.md)
    - [BALDR_SMART_MONEY_REFRESH_RETAINED_SNAPSHOT_20261027.md](../06_qa/BALDR_SMART_MONEY_REFRESH_RETAINED_SNAPSHOT_20261027.md)
    - [BALDR_SMART_MONEY_VISIBLE_QUALITY_20261027.md](../06_qa/BALDR_SMART_MONEY_VISIBLE_QUALITY_20261027.md)
    - [BALDR_SMART_MONEY_SEMANTIC_OVERLAP_PROFILE_20261027.md](../06_qa/BALDR_SMART_MONEY_SEMANTIC_OVERLAP_PROFILE_20261027.md)
    - [BALDR_FLOW_SIGNAL_SINGLE_PASS_20261027.md](../06_qa/BALDR_FLOW_SIGNAL_SINGLE_PASS_20261027.md)
  - **Watchlist（自選清單）**：初始非同步載入、候選池搜尋、版本游標、顯示名稱查詢：
    - [BALDR_WATCHLIST_INITIAL_ASYNC_LOAD_20261027.md](../06_qa/BALDR_WATCHLIST_INITIAL_ASYNC_LOAD_20261027.md)
    - [BALDR_WATCHLIST_CANDIDATE_POOL_SEARCH_20261027.md](../06_qa/BALDR_WATCHLIST_CANDIDATE_POOL_SEARCH_20261027.md)
    - [BALDR_WATCHLIST_REVISION_CURSOR_20261027.md](../06_qa/BALDR_WATCHLIST_REVISION_CURSOR_20261027.md)
    - [BALDR_WATCHLIST_DISPLAY_NAME_QUERY_20261027.md](../06_qa/BALDR_WATCHLIST_DISPLAY_NAME_QUERY_20261027.md)
  - **Strong Stocks（強勢股）**：非同步載入、本地搜尋、單列行情日期標示：
    - [BALDR_STRONG_STOCKS_ASYNC_LOAD_20261027.md](../06_qa/BALDR_STRONG_STOCKS_ASYNC_LOAD_20261027.md)
    - [BALDR_STRONG_STOCKS_LOCAL_SEARCH_20261027.md](../06_qa/BALDR_STRONG_STOCKS_LOCAL_SEARCH_20261027.md)
    - [BALDR_STRONG_STOCKS_ROW_MARKET_DATE_20261027.md](../06_qa/BALDR_STRONG_STOCKS_ROW_MARKET_DATE_20261027.md)
  - **Portfolio、Research Registry、Storage、Decision Desk 與個股研究**：
    - [BALDR_PORTFOLIO_TRADE_HISTORY_ASYNC_20261027.md](../06_qa/BALDR_PORTFOLIO_TRADE_HISTORY_ASYNC_20261027.md)
    - [BALDR_RESEARCH_REGISTRY_ASYNC_LOAD_20261027.md](../06_qa/BALDR_RESEARCH_REGISTRY_ASYNC_LOAD_20261027.md)
    - [BALDR_STORAGE_OVERVIEW_METADATA_REUSE_20261027.md](../06_qa/BALDR_STORAGE_OVERVIEW_METADATA_REUSE_20261027.md)
    - [BALDR_MARKET_REGIME_RESPONSIVE_LAYOUT_20261027.md](../06_qa/BALDR_MARKET_REGIME_RESPONSIVE_LAYOUT_20261027.md)
    - [BALDR_DECISION_DESK_EVIDENCE_FIRST_LAYOUT_20261027.md](../06_qa/BALDR_DECISION_DESK_EVIDENCE_FIRST_LAYOUT_20261027.md)
    - [BALDR_DAILY_MARKET_RESEARCH_FILTER_CLARITY_20261027.md](../06_qa/BALDR_DAILY_MARKET_RESEARCH_FILTER_CLARITY_20261027.md)
    - [BALDR_STOCK_RESEARCH_ALERT_SUMMARY_20261027.md](../06_qa/BALDR_STOCK_RESEARCH_ALERT_SUMMARY_20261027.md)
    - [BALDR_DANNYQUANT_REFERENCE_20261027.md](../06_qa/BALDR_DANNYQUANT_REFERENCE_20261027.md)（外部參考對照）

#### 4. L2 產業與題材地圖、Track A/B 與 V2 歷史交付基線
- **L2 產業與題材地圖**：
  - 獨立查詢模組 [industry_theme_map.py](../../decision_module/industry_theme_map.py)、設計規格 [INDUSTRY_THEME_MAP_DESIGN.md](../02_features/INDUSTRY_THEME_MAP_DESIGN.md)、獨立 QA [INDUSTRY_THEME_MAP_STANDALONE_QA_20261016.md](../06_qa/INDUSTRY_THEME_MAP_STANDALONE_QA_20261016.md) 與產業龍頭卡片 [BALDR_INDUSTRY_LEADER_CARDS_20261025.md](../06_qa/BALDR_INDUSTRY_LEADER_CARDS_20261025.md)。
- **Track A / Track B、視覺化、資料維運與儲存遷移基線**：
  - Track B 六包審查與資料維運：[BALDR_TRACK_B_SIX_PACKAGE_REVIEW_20261023.md](../06_qa/BALDR_TRACK_B_SIX_PACKAGE_REVIEW_20261023.md)、[BALDR_TRACK_B_DATA_OPERATIONS_20261022.md](../06_qa/BALDR_TRACK_B_DATA_OPERATIONS_20261022.md)、[BALDR_DAILY_OPERATIONS_RECOVERY_20261021.md](../06_qa/BALDR_DAILY_OPERATIONS_RECOVERY_20261021.md)、[TPEX_20261019_GUIDE.md](../../output/tasks/baldr-post-completion-execution/TPEX_20261019_GUIDE.md)。
  - 個股研究視覺化與 Track A 卡片體驗：[BALDR_RESEARCH_VISUALIZATION_20261022.md](../06_qa/BALDR_RESEARCH_VISUALIZATION_20261022.md)、[BALDR_V2_CARD_EXPERIENCE_20261022.md](../06_qa/BALDR_V2_CARD_EXPERIENCE_20261022.md)。
  - 儲存遷移（`output`/`dist`/`.t` 外移至 `BaldrStorage` junction）：[BALDR_STORAGE_MIGRATION_20261020.md](../06_qa/BALDR_STORAGE_MIGRATION_20261020.md)。
  - V2 階段性交付與驗收收據（限定候選範圍）：[BALDR_V2_RELEASE_CLOSEOUT_20261021.md](../06_qa/BALDR_V2_RELEASE_CLOSEOUT_20261021.md)、[BALDR_V2_FINAL_COMPLETION_20261021.md](../06_qa/BALDR_V2_FINAL_COMPLETION_20261021.md)、[BALDR_V2_AUTOMATED_ACCEPTANCE_20261021.md](../06_qa/BALDR_V2_AUTOMATED_ACCEPTANCE_20261021.md)、[BALDR_V2_PRODUCT_ACCEPTANCE_20261020.md](../06_qa/BALDR_V2_PRODUCT_ACCEPTANCE_20261020.md)、[baldr_product_completion_plan_20261006.md](../superpowers/plans/baldr_product_completion_plan_20261006.md#03-兩階段交付與v1範圍凍結)。

---

## 現在有哪些入口

- **日常操作與研究主程式**：`ui_qt/main.py`（操作指南見 [QUICK_START.md](../07_guides/QUICK_START.md)、[APPLICATION_MANUAL.md](../07_guides/APPLICATION_MANUAL.md)、[FIRST_INSTALL_PROMPT.md](../07_guides/FIRST_INSTALL_PROMPT.md)、[TRIAL_VERSION_GUIDE.md](../07_guides/TRIAL_VERSION_GUIDE.md)）。
- **固定試用包與每日研究包（存於 `BaldrStorage/repo-output` junction，供具名範圍重現與比對）**：
  - **每日研究與首次設定全新包出口（143）**：[Launch-Baldr.cmd](../../output/trial/Baldr-Daily-Research-143/Launch-Baldr.cmd)（僅接受全新包本機首次設定出口；已用 state、跨機、私人帳與其他 DPI 不外推）。驗證收據見 [BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment143-setup-work-scheduling)（含 [increment138](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment138-first-trial-setup)、[increment139](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment139-quanta-monthly-sales)、[increment140](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment140-archive-byte-reuse)、[increment141](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment141-full-trial-exe)）。
  - **題材研究歷史試用包（02–13）**：
    - 研究13（預設推薦研究包）：[Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-13/Launch-Baldr.cmd)、[TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-13/TRIAL_GUIDE.md)、[KNOWN_ISSUES.md](../../output/trial/Baldr-Theme-Research-13/KNOWN_ISSUES.md)
    - 研究12：[Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-12/Launch-Baldr.cmd)、[TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-12/TRIAL_GUIDE.md)、[KNOWN_ISSUES.md](../../output/trial/Baldr-Theme-Research-12/KNOWN_ISSUES.md)
    - 研究11：[Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-11/Launch-Baldr.cmd)、[TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-11/TRIAL_GUIDE.md)、[KNOWN_ISSUES.md](../../output/trial/Baldr-Theme-Research-11/KNOWN_ISSUES.md)
    - 研究10：[Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-10/Launch-Baldr.cmd)、[TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-10/TRIAL_GUIDE.md)、[KNOWN_ISSUES.md](../../output/trial/Baldr-Theme-Research-10/KNOWN_ISSUES.md)
    - 研究09：[Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-09/Launch-Baldr.cmd)、[TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-09/TRIAL_GUIDE.md)、[KNOWN_ISSUES.md](../../output/trial/Baldr-Theme-Research-09/KNOWN_ISSUES.md)
    - 研究08：[Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-08/Launch-Baldr.cmd)、[TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-08/TRIAL_GUIDE.md)、[KNOWN_ISSUES.md](../../output/trial/Baldr-Theme-Research-08/KNOWN_ISSUES.md)
    - 研究07／05／03／02：[07 TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-07/TRIAL_GUIDE.md)、[05 Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-05/Launch-Baldr.cmd)、[05 TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-05/TRIAL_GUIDE.md)、[03 TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-03/TRIAL_GUIDE.md)、[02 Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-02/Launch-Baldr.cmd)、[02 TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-02/TRIAL_GUIDE.md)
    - 試用包 QA 總表見 [BALDR_THEME_DAILY_QA_20261018.md](../06_qa/BALDR_THEME_DAILY_QA_20261018.md)。
- **使用流程已有成果與限制對照**：

| 使用流程 | 已有成果 | 下一個出口／尚有限制 |
|---|---|---|
| 市場與個股 | 市場狀態、四股價格／技術；三公司五列半年比較，2382 新增同表月營收與增減率 | 正式 `daily_prices` 唯讀讀回截至 2026-11-06（5,384,328 列、2,218 檔、3,133 個日期）；UI／1,951 檔研究樣本有各自資料日，不代表整表最新；1,916 列四個 OHLC 全空，其中 978 列有成交量，涉及 308 個代號及 470 個日期；2025–2026 占 1,193 列（775 列有成交量），2019–2023 無此缺值。來源原因仍未逐鍵判定。2026-09-15 至 11-06 標準 custody 及 2026-05-20 excluded repair archive 共 103 個缺值鍵已匹配到唯一官方 raw 列，hash 均通過，但原件均沒有正值 OHLC，可安全補價數為 0；更早歷史列仍待逐鍵對帳。最新 bundle 有本機收據時鐘，但官方發布時刻為 null，候選本機可得時間不代表 PIT。TWSE 規則不把零股價列入一般日線 OHLC；缺價仍須拆清交易時段與成交量口徑，不能用零股價格補一般 OHLC。詳[日線行情品質盤點](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-05-正式日線行情新鮮度與-ohlc-缺值盤點)、[raw 精確對照](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-daily-price-exact-raw-match)與[最新唯讀重新彙總](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-正式日線表即時唯讀重彙總)。月營收 `719` 筆 `degraded` 明示且不混入 YoY 門檻；`2330/2026-Q2` 正式季報列數仍為 `0` |
| 價格選股與收藏 | 宣告 1,989／處理 1,951／排除 38，可設條件、同源個股、2–5 股比較、收藏及重開 | 5 筆 `UNKNOWN`；公司名錄用途與來源 clock 未接受，不稱正式真 N 或歷史 PIT |
| 清單、持倉與情境 | 持倉在四卡下方，唯一精確代號／名稱互補，回個股可重載；初次情境有隔離證據 | 私人帳／真人及真策略 Paper 同日原件仍待，不以手動成本造 NAV |
| 回測、保存與比較 | 原單股規則、結果、返回及新程序重開；2–5 個同股同窗保存策略可看逐日意圖，附三筆示範 | 研究樣本不等於策略有效（[原推薦結果與保存策略的判讀](../07_guides/TRIAL_VERSION_GUIDE.md#原推薦結果與保存策略的判讀)）。SOP／Baseline FAIL、Walk-forward、成本／來源權威、PIT 及完整雙策略績效未開 |
| 推薦結果追蹤 | 補正式 outcome 建立／取價原因及 P12 歷史時序／修訂限制 | 截至 2026-11-04 有 286 個事件、215 個尚無 outcome row。以 11/05 行情做日期投影後，這 215 個事件的 H5／H10／H20 各有 215 個唯一有效目標收盤（11/06 未重算）；H60 於 11/06 只讀更新為 43/215 個目標已到期且有有效收盤、172 個仍依年度日曆預定在未來，尚未算報酬或建立 outcome。已存 71 個事件共 284 列：140 ready 但全部 degraded、2 missing price、142 insufficient；140 列皆有公司行動與交易限制來源未接入警告，不能作正式 ML 標籤。11/06 原四類候選來源在 19 個 Forward 窗口 0 個候選命中；另次 TWSE 處置／注意補抓在 5/19 窗口找到 14 筆候選列，但 38 個警告仍全開。已存 71 個事件的 H60 有 28 列因缺 2027 官方年曆而維持 calendar-unknown。TWSE OpenAPI 沒有文件化日期參數；UI 日期查詢候選僅在本次 TWSE 窄窗口做了 bounded 擷取，來源完整性與歷史可得時間未知，TPEx 11395／11396 當前資源快照已保存為候選原件；metadata-only 比對為 0/19 窗口命中，但來源完整性、歷史範圍與逐事件可得時間仍未知。詳[TPEx Open Data 當前快照擷取與窗口比對](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-tpex-current-snapshot-window-crosscheck)、[H5/H10/H20 價格投影](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-05-recommendation成熟度新日期投影)、[H60 唯讀成熟度更新](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-h60-maturity-refresh)、[官方市場事件候選補抓](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-official-market-event-candidate-capture)、[TWSE 處置／注意候選窗口補抓](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-twse-disposition-attention-candidate-capture)及[歷史查詢介面預檢](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-event-history-query-preflight)。 |
| 首次設定與搬移 | 143 固定 EXE／自有 runtime 及具名名錄；本機新位置完成驗證，啟動器正反 SHA 已核 | 只接受全新包本機出口；已用 state、跨機、私人帳與其他 DPI 未驗 |

---

## 目前工程狀態與限制

- **環境與驗證基準**：Windows + `.venv\Scripts\python.exe`；變更後須依範圍執行定向 `pytest`、相關 `mypy` 與 `scripts/document_control.py` 檢查（共同硬規則見 [shared_context.md](../agents/shared_context.md)，多代理交接紀錄見 [handoff_log.md](../agents/shared_state/handoff_log.md)）。
- **資料庫與雙軌邊界**：
  - 正式資料根目錄預設為 `F:/Min/Python/Project/FA_Data`（`TWStockConfig`）。
  - 本次工作系列唯一獲 Owner 授權寫入正式庫之項目為 QA 收據具名記錄的 Equal Weight benchmark 六筆 append 與單列具名修補；**未授權全量自動回補或正式排程背景寫入**。
- **下一步工程優先序（Next Steps）**：下表是目前工作項目與下一棒的 Snapshot 權威清冊。`codex` 表示可由 Codex 推進，不代表已派工；`owner` 只用於確實等 Owner 決定的事項；未明定者保持 `unknown`。

| ID | Gate | 階段 | 下一棒 | 狀態 | 工作項目 | 卡點 | 下一步 | 證據 |
|---|---:|---|---|---|---|---|---|---|
| `gate2-runbook-evidence` | 2 | `now` | `codex` | `blocked` | Gate 2 wrapper 修復與逐日 evidence package | 2026-11-04 scheduled wrapper exit 2；缺當日 manual dry-run、day-bound recovery 與逐日具名 Owner review | Codex 可先修復 wrapper、完成唯讀／隔離 dry-run 並整理逐日 evidence；證據備妥後交 Owner 審閱。正式 scheduler 維持 disabled。 | [2026-11-04 Gate 2 工程證據與剩餘界線](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-11-04-gate-2-操作日工程證據與剩餘界線) |
| `gate3-forward-observation` | 3 | `waiting` | `external` | `waiting` | Gate 3 候選來源 forward／shadow 觀察 | 尚未累積至少 15 個自然交易日；候選來源未接受為正式來源 | 等待自然交易日證據累積，再逐來源檢視接受、限制、拒絕或延後。 | [Gate 3 觀察可見度與操作日證據](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md) |
| `q2-2330-semantic-map` | 3 | `later` | `unknown` | `open` | `2330/2026-Q2` 季報 4 筆口徑差異 | T164 XBRL 與官方 PDF 的 4 筆科目差異尚未完成映射；正式季報列仍為 0 | 先完成可追溯的科目映射與來源核對；負責人未在 Snapshot 明定，保持待確認。 | [2026-10-27 季報精確版本重盤](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-10-27-正式月營收與-23302026-q2-季報精確版本重盤) |
| `monthly-revenue-3712-selector` | 3 | `later` | `unknown` | `open` | 月營收 `3712` selector 與剩餘公告事件缺口 | `3712/2026-01..02` 仍 degraded；另有 686 筆缺精確 F22 事件。31 個晚公告 key 已有獨立 observed revision，但舊 snapshot 列仍 degraded。 | 先研究 selector 與缺公告事件；revision 只對應其精確 source version，不回填舊值；負責人未在 Snapshot 明定，保持待確認。 | [2026-11-05 月營收正式讀回](../06_qa/MOPS_MONTHLY_REVENUE_CONFLICT_REAUDIT_20261028.md#2026-11-05-正式月營收讀回與最新候選捕獲) |

**逐項證據評估（供 Dashboard 顯示）**：本表只記錄已有明確範圍與證據的評估。未列出的 Gate Exit Criteria、成熟度條件或版本 closeout 一律顯示 `unknown`；不得由相鄰 Gate、相關 QA 或路線圖存在推定通過。條件文字須與其權威 Roadmap 完全相符，來源文字變更後原評估不再匹配。

| Claim ID | 類型 | 範圍 | 權威條件（原文） | 狀態 | 評估日期 | 範圍／判讀 | 證據 |
|---|---|---|---|---|---|---|---|
| `gate2-opday-capture` | `gate-evidence` | `2` |  | `proven` | `2026-11-04` | 已核對 2026-10-30、11-02、11-04 三個操作日事件；只證明工程 capture 與數量門檻，不給正式 evidence credit。 | [2026-11-04 Gate 2 工程證據與剩餘界線](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-11-04-gate-2-操作日工程證據與剩餘界線) |
| `gate2-history-coverage` | `gate-evidence` | `2` |  | `proven` | `2026-11-04` | 三個歷史週期有 Owner `coverage_only` 覆盤；尚未形成跨週真實 Owner 節奏，不可視為 Gate 2 完成。 | [Gate 2 每週 Owner 覆盤流程](../06_qa/BALDR_GATE2_WEEKLY_OWNER_REVIEW_WORKFLOW_20261026.md) |
| `gate2-operating-loop` | `gate-criterion` | `2` | Evidence loop 可在無 UI 手動補資料下重複運行並接受人工 review。 | `unmet` | `2026-11-04` | wrapper exit 2；缺當日 manual pipeline dry-run、逐日具名 Owner review 與 recovery day binding。 | [2026-11-04 Gate 2 工程證據與剩餘界線](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-11-04-gate-2-操作日工程證據與剩餘界線) |
| `gate2-write-mode` | `gate-criterion` | `2` | Production evidence write-mode 如獲批准，只保存 evidence；不自動交易、不套 lifecycle action。 | `unknown` | `2026-11-04` | write-mode 尚 disabled 且尚無 approval artifact；此條件式行為未啟用／未驗收。 | [Owner 排程核准條件](PRODUCT_ROADMAP_POST_REFACTOR.md#21-owner-decisions-and-remaining-external-dependencies) |
| `gate3-observation-implementation` | `gate-evidence` | `3` |  | `proven` | `2026-11-04` | forward observation chunk cap 與觀察可見度摘要已實作；只代表候選觀察工具，不代表資料來源接受。 | [Gate 3 觀察可見度與操作日證據](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md) |
| `gate3-source-status` | `gate-criterion` | `3` | 每個 P0 source 有可稽核狀態，不再只有「planned / ready」模糊語彙。 | `unmet` | `2026-11-04` | 月營收公告事件、季報版本及來源接受仍有明確缺口；不可將 candidate 提升為 formal。 | [資料品質與來源缺口盤點](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md) |
| `gate3-accepted-feature` | `gate-criterion` | `3` | Accepted Feature 才能供 formal decision layer；未接受來源維持 `research_candidate`。 | `unmet` | `2026-11-04` | 候選來源仍在觀察且未升格為正式來源；formal eligibility 未取得。 | [Gate 3 觀察可見度與操作日證據](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md) |
| `maturity-v22-weekly-review` | `maturity-criterion` | `V2.2` | 真實 weekly periods 與人工 review。 | `unmet` | `2026-11-04` | 已有歷史 `coverage_only` 覆盤，但 Snapshot 明示尚未建立跨週真實 Owner 節奏；未達版本要求。 | [Gate 2 每週 Owner 覆盤流程](../06_qa/BALDR_GATE2_WEEKLY_OWNER_REVIEW_WORKFLOW_20261026.md) |

---

## 產品與系統入口

- **UI 主入口**：`ui_qt/main.py`（PySide6 桌面應用程式）。
- **核心治理與契約入口**：
  - 產品完成度與 Gate 契約：[PRODUCT_ROADMAP_POST_REFACTOR.md](PRODUCT_ROADMAP_POST_REFACTOR.md)
  - 六個月工程路線圖：[ROADMAP_6M_ENGINEERING.md](ROADMAP_6M_ENGINEERING.md)
  - 現行系統架構與模組邊界：[system_architecture.md](../01_architecture/system_architecture.md)、[current/README.md](../01_architecture/current/README.md)
  - 月營收全範圍契約：[MONTHLY_REVENUE_FULL_SCOPE_CONTRACT.md](../03_data/MONTHLY_REVENUE_FULL_SCOPE_CONTRACT.md)
  - 操作手冊與開始使用：[APPLICATION_MANUAL.md](../07_guides/APPLICATION_MANUAL.md)、[QUICK_START.md](../07_guides/QUICK_START.md)

---

## 重要限制

- **嚴禁把工程驗證當作產品或量化驗收**：Historical replay、readiness、dry-run、shadow、Paper、合成資料或測試 `PASS`，均**不能**代替真實來源憑證、有效策略績效、真人 UAT 接受、自然交易日成熟或 production ML 資格。程式碼／EXE 可啟動也不授上述接受。
- **金融精度與防未來函數（PIT）**：金融計算維持 `Decimal`／整數 `bp`；決策當下可得性（`as_of`）、來源用途、原 Baseline `FAIL` 與各 Gate 門檻維持；**缺值、未知與 `degraded` 嚴禁補零或冒充 `0.0`**。
- **外部缺件各自隔離判定**：TPEx 年度日曆授權、TPEx 法人 API、官方文件／單位／用途、歷史 PIT、真 N、完整雙策略績效、Native／EXE 及 Paper／forward 自然成熟分別獨立判定（Owner 已裁決延後之 11 項 P0 外部來源見 [Owner 決策表](PRODUCT_ROADMAP_POST_REFACTOR.md#21-owner-decisions-and-remaining-external-dependencies)）。
- **排程與正式資料保護**：正式 `FA_Data` 的排程寫入執行紀錄仍為 `0`；Task Scheduler 中工程 capture 時間窗的存在，不等於正式 writer 已核准或啟用。未經 Owner 明確授權，禁止啟用無人值守正式寫入排程。
- **冷歸檔與 `output/` 連結邊界**：本檔保留之 `../../output/...` 試用包與任務收據連結全數登記於 `docs/03_data/COLD_ARCHIVE_REFERENCE_REGISTRY.json`，實體位於 `BaldrStorage/repo-output` NTFS junction，僅供具名重現與稽核追溯，不作為日常新增知識的存放處。
