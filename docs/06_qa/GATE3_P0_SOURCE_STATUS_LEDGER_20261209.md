# Gate 3 P0 來源狀態清冊（2026-12-09）

> 本文件整理六類 P0 來源的可核對現況、公司行動與交易限制的接線缺口，以及供 Owner 審閱的決議草案。所有來源仍為 `research_candidate`；未核實的資料、PIT、授權與自然成熟度均不推定為通過。

## 判讀與證據界線

- 依 `scripts/run_p0_source_evidence_audit.py` 的單次離線及唯讀 live 執行輸出，來源證據摘要為 13 項、機器驗證 0 項、degraded 0 項、missing 13 項；未授予 source acceptance、formal eligibility 或 production ingestion。這是本次來源探測結果，不等於正式庫所有表都沒有歷史列。
- live 探測的外部端點回報 DNS `NameResolutionError`。沒有再次呼叫任何端點。原始彙總已出現在執行輸出，但 JSON 位於該命令的暫存 namespace，後續讀回回報路徑不存在；因此未生成 intake、readiness、Owner packet 或 Control Center 衍生檔。
- 正式庫只執行一次唯讀 `sqlite_master` table-name 查詢，沒有查列、沒有寫入。`FA_Data/output` 只做一次唯讀檔名掃描；掃描結果有 3 個位於 `current_market_status` 的候選檔案，但 PowerShell 表格截短完整檔名，沒有讀取內容，故不把它們判成公司行動或交易限制資料。
- Snapshot 仍記 Gate 3 source-status 與 accepted-feature 條件未滿足；候選來源未接受前不得進 formal decision layer。參見 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md) 的 `gate3-source-status` 與 `gate3-accepted-feature`，以及 [6M Engineering Roadmap §7](../00_core/ROADMAP_6M_ENGINEERING.md) 的 Gate 3 Exit Criteria。

## 六類 P0 狀態清冊

| P0 類別 | 對應既有 source_id（13 項映射） | 目前實際資料／探測狀態 | 已知缺口與 PIT／授權限制 | 建議 Owner 決議（接受／限制／拒絕／延後） | 決議前提或待補證據 |
|---|---|---|---|---|---|
| 公司行動（除權息、減資、分割、面額變更） | `corporate_action.ex_dividend_timeline`；`corporate_action.reduction_split_par_value` | 本次來源 audit 彙總包含的 2 項均未機器驗證。正式庫 25 張表的名稱查詢未見 `corporate_action_events`；output 檔名掃描只留下 3 個未確認的 `current_market_status` 候選。Repo 有部分 TWSE／TPEx parser 與 fixture，詳下節。 | split／面額變更與 TPEx 公司行動 coverage 不完整；沒有正式庫匯入、完整 available-date／revision lineage 或已完成的授權審查證據。不得把 parser fixture 當成正式歷史 PIT。 | **限制**：只供 research/shadow 的價格完整性與 outcome credibility 診斷；不做正式價格調整或決策特徵。 | 補齊各事件類型與上市／上櫃 coverage；逐版本保存 raw response、source hash、公告／可得時間、修訂 supersedes 關係、missing policy、授權與 rate-limit 審查，再由 Owner 決定限定用途。 |
| 交易限制（停復牌、處置、分盤、全額交割、漲跌停鎖死） | `microstructure.suspended_halt_resume`；`microstructure.disposition_stock`；`microstructure.periodic_call_auction`；`microstructure.full_delivery`；`microstructure.limit_lock` | 本次 audit 彙總中的 5 項均未機器驗證。正式庫 table-name 查詢未見 `microstructure_restriction_events`。三個 `current_market_status` 檔案候選未讀內容，不能據此確認限制資料已匯入。 | 既有官方 parser 只覆蓋部分停復牌歷史；處置、分盤、全額交割與漲跌停鎖死缺 parser／fixture 證據。現有 `check_restrictions()` 在來源缺失時不把診斷轉為拒絕原因，執行可行性尚未 fail-closed。授權與完整區間／可得時間亦未核實。 | **限制**：候選診斷與 execution-risk shadow；unknown／missing 不得顯示成「無限制」。 | 補來源區間、開始／結束與復牌時間、available-date、缺值／stale 行為、授權／rate-limit；Owner 需決定 unknown 是否令 execution feasibility 為不可判定／不可新增部位。 |
| 三大法人 | `institutional_flows` | 本次 audit live probe 未驗證該 source。既有 QA 曾記錄正式 `institutional_flows` 載入至 2026-11-17；本任務只列 schema，沒有讀列或 freshness，所以目前資料量與最新日期 unknown。見 [非 ML 公開資料補齊 QA](NON_ML_PUBLIC_DATA_COMPLETION_QA_20261118.md)。 | 最新 coverage、發布可得時間、單位與 license 尚未由本次 probe 證實。Roadmap 明定不把單點買超訊號直接加進 score。 | **限制（僅診斷／研究顯示，不進正式分數）** | 具名日期／版本的公告證據、可得時間、完整性與授權審查；診斷需避免單日買賣超解讀。 |
| 信用交易 | `credit_transactions` | 本次 live probe 未驗證。正式庫 table-name 查詢看到 `credit_transactions` 表名；既有 QA 曾記錄資料載入至 2026-11-17。未讀取列、日期或來源版本，不能判定目前 freshness／完整性。見 [非 ML 公開資料補齊 QA](NON_ML_PUBLIC_DATA_COMPLETION_QA_20261118.md)。 | 本次未驗證歷史 PIT、缺值政策、資料單位、授權及最新覆蓋。不得因表存在推定 current 或 PIT 通過。 | **限制（僅診斷／研究顯示，不進正式分數）** | source version、available-date、margin／short-sale 欄位與單位、coverage／missing、授權及 risk-only shadow evidence。 |
| TDCC 集保持股分散 | `tdcc_shareholding` | 本次 live probe 未驗證。既有 QA 曾記錄正式資料 10 週至 2026-11-13；本次沒有讀列或更新日期。 | 週頻發布可得日、歷史版本、coverage、缺週政策與授權尚未由本次 probe 證實。 | **限制（僅診斷／研究顯示，不進正式分數）** | 週次與 available-date 對照、歷史版本與 coverage、授權／用途及研究顯示邊界。 |
| PIT 月營收與季度財報公告日 | `twse.monthly_revenue_announcement`；`tpex.monthly_revenue_announcement`；`pit.quarterly_financials` | 本次 audit 彙總中的 3 項均未機器驗證；月營收 live routes 遇 DNS 失敗，季度財報 route 是 file-import 且本次未 probe。Snapshot 顯示 `3712` 有兩筆於 2026-11-10 起可得的 observed 更正版，但 719 個舊 degraded keys 中 684 個仍無 observed 替代列；`2330/2026-Q2` 有 PDF-bound 部分正式列，available_date 為 2026-08-15，T164 同期 body 與 6 列語義仍缺。見 [月營收缺口 Snapshot](BALDR_MONTHLY_REVENUE_STATEMENT_GAPS_20261108.md) 及 [2330 Q2 Snapshot](BALDR_2330_Q2_CURRENT_SNAPSHOT_20261115.md)。 | 不能把公告日、上傳日、現況快照或後來修訂時鐘倒填給舊版本。逐版本 available-date、修訂政策、來源／授權與 coverage 不完整；partial baseline 不等於全範圍 PIT 接受。 | **延後**正式 PIT acceptance；只允許已逐版本驗證 available-date 的研究顯示，仍維持 `research_candidate`。 | 補公告／上傳／可得時間的來源證據、revision lineage、missing／quality／單位、歷史 coverage 與 license；T164 同期 payload 等缺件另列，不以 PDF clock 代替。 |

## 公司行動與交易限制：程式基線與接線評估

### A. Adapter 與官方來源覆蓋

- [`p0_corporate_restriction_shadow_adapters.py`](../../data_module/p0_corporate_restriction_shadow_adapters.py)（L12–24）定義 2 個公司行動與 5 個交易限制 source ID；L29–60 把已提供的 row mapping 轉成 shadow observation。它是契約 adapter，不負責呼叫 TWSE／TPEx 網路 API、解析端點或匯入正式資料。
- [`official_market_event_backfill.py`](../../data_module/official_market_event_backfill.py)（L121–160）另有四個可重用 parser route：TWSE `TWT49U` 除權息結果、TWSE `TWTAUU` 減資結果、TWSE `TWTAWU` 停復牌、TPEx `sprcHis` 停復牌。對應 fixture 位於 `tests/fixtures/official_market_events/`；測試明示 parser／fixture 對照見 [`test_corporate_action_availability_history.py`](../../tests/test_corporate_action_availability_history.py)（L22–62、L530–625、L631–660）。
- 目前可直接重用的是上述 4 種 parser／fixture。未見 split／面額變更的獨立 parser fixture、TPEx 除權息與減資 parser fixture，亦未見處置、分盤、全額交割或漲跌停鎖死的 parser fixture。P0 audit 列出的官方路由候選不等於已有 parser 或成功 probe。
- Parser 參照 TWSE／TPEx license URL 不等於用途已獲法律／Owner 核准；本次 audit 將 `legal_license_review` 列為非自動驗證項，且 live DNS 失敗。付費來源也不在目前 Owner 已選方向內。

### B. `source_not_ingested` 診斷的產生位置與資料介面

- source-specific warnings 在 [`forward_performance_service.py`](../../app_module/forward_performance_service.py) 的 `_source_qualified_warnings()`（L56–66）把 provider 的通用 `source_not_ingested` 轉成 `corporate_action_source_not_ingested` 或 `trading_restriction_source_not_ingested`；計算流程分別在 L810–821 呼叫兩個 policy，L824 將有 warnings 的 outcome 標為 `DEGRADED`。因此目前實際能影響的是 Forward outcome 的資料可信度／品質標記。
- [`corporate_action_policy.py`](../../app_module/corporate_action_policy.py)（L15–24、L32–54）查 `corporate_action_events`，使用 `stock_code`、`event_type`、`event_date`；缺 DB／表或 `OperationalError` 時回傳通用 `source_not_ingested`。
- [`trading_restriction_policy.py`](../../app_module/trading_restriction_policy.py)（L16–24、L33–54）查 `microstructure_restriction_events`，使用 `stock_code`、`restriction_type`、`effective_date`。`check_restrictions()`（L105–122）明確不把 `source_not_ingested` 當 rejection reason；缺來源時現有 execution check 不會拒絕候選。

### C. 最小可執行工程接線（選擇 credibility 路徑；共 2 個檔案）

Gate 3 Exit Criteria 要求公司行動／交易限制至少能影響可信度、execution feasibility 或 risk。現有 Forward service 已有可信度降級 consumer；最小下一步是把候選事件接到該路徑，不改正式決策層：

1. **新增** `data_module/p0_corporate_restriction_shadow_ingest.py`：接收既有 official parser output／shadow observations，驗證 source ID 與來源版本，保留 raw hash、available-date、事件時間及 missing 狀態，寫入明確隔離的 candidate SQLite store，供既有兩個 provider 的表契約讀取。禁止以 `FA_Data` 為輸出根目錄，禁止改寫 `ScoringEngine` 或 formal Portfolio Advice。
2. **新增** `tests/test_p0_corporate_restriction_shadow_ingest.py`：使用既有 TWSE／TPEx fixture 與 pytest `tmp_path`，端到端核對 parser → candidate store → `ForwardPerformanceService`；確認公司行動／限制事件可使 outcome quality 降級、unknown／missing 保留診斷、available-date／版本 lineage 可追溯，且沒有 formal decision import。

此最小範圍只主張 credibility effect。若 Owner 要求 execution feasibility effect，尚需另接 `TradingRestrictionPolicy.check_restrictions()` 到明確 feasibility consumer；目前 repository search 未見此方法在 decision／portfolio 呼叫端使用，應另行定義 unknown 的 fail-closed 行為與驗收測試，不混入本次候選接線。

### D. Fixture／parser 可用性與缺來源／授權項

| 類型 | 現有 parser／fixture 證據 | 尚缺／限制 |
|---|---|---|
| TWSE 除權息 | `twse_twt49u.v1`；`twse_twt49u_2024.json`、explicit no-data fixture | 本次 live DNS 失敗；使用權、rate-limit 與全歷史 PIT 未核准／未驗證。 |
| TWSE 減資 | `twse_twtauu.v1`；2024、2014 revision、2015 same-availability fixtures | split／面額變更未由這個減資 parser 證明；授權／完整歷史 coverage 未驗證。 |
| TWSE 停復牌 | `twse_twtawu.v1`；2024 與 2016 跨年 fixtures | 不代表處置、分盤、全額交割或漲跌停 parser 已存在； live probe DNS 失敗。 |
| TPEx 停復牌 | `tpex_sprcHis.v1`；2014、2024 fixtures | 舊 schema／盤中有效時間有測試，但近期 availability、授權與完整歷史仍未驗證。 |
| 處置、分盤、全額交割、漲跌停鎖死，以及 TPEx 公司行動 | P0 source contract／audit 有 source ID 或 route candidate | 未見這些類型的現成 parser＋fixture 配對；不可猜端點或把 route candidate 當接線完成。 |

## 執行收據與缺漏登記

| 項目 | 嘗試目標／指令或路徑 | 錯誤或缺失原因 | 狀態 | 建議下一步 |
|---|---|---|---|---|
| 本任務 output 目錄與 blockers 檔 | `output/gate3_p0_audit_20261209/` | 建目錄回報 Access denied；該 `output` junction 的 BaldrStorage 目標不在可寫範圍。本任務 `BLOCKERS_AND_MISSING.md`、Step 2 gap report 及指定 QA/artifact 輸出無法建立。沒有重試。 | blocked | 由環境管理者修復這個指定輸出目標的寫入權限；不要改寫正式資料或換寫未授權位置。 |
| 多階段 task.json | `document_control.py init-task --task-id gate3-p0-preflight-20261209-5eace63b` | 單次 init 回報 WinError 5，拒絕建立 `BaldrStorage/repo-output/tasks/...`。 | not_created | 權限修復後由任務 owner 依既有 task ID 流程建立；本次沒有覆寫任何 singleton。 |
| TWStockConfig context tool | `mcp__twstock_context.get_twstock_config_status()` | 單次呼叫超過約 2 分鐘未回傳；未重試。隨後唯讀讀取 `$env:DATA_ROOT` 得 `F:\Min\Python\Project\FA_Data`，與 Snapshot 預設一致。 | resolved_by_env | 不需重查路徑；正式資料仍只讀。 |
| live source endpoints | `run_p0_source_evidence_audit.py --decision-date 2026-12-09 --live --confirm-live-readonly` | 多個 TWSE／TPEx／TDCC／MOPS host 回報 DNS `NameResolutionError`；audit aggregate 13 missing／0 verified。依 fail-fast 未重試端點。 | failed_probe | 等外部網路／DNS 恢復後，須由 Owner 明確安排新的單次有界 probe。 |
| audit JSON 後續讀回 | 該次命令 `$env:TEMP\baldr_gate3_20261209\p0_audit_live.json` | 後續工具命令落在另一 sandbox TEMP namespace，`Get-Content` 回報 Cannot find path。沒有再讀取、也沒有重跑 audit。 | unavailable | 未執行 intake/readiness/Owner packet/Control Center 產生器；未宣稱輸出存在。若要再產生，將 audit 與所有下游 CLI 放在同一命令 session 並使用持久核准位置。 |
| Step 2 bounded QA | `run_bounded_qa.py` corporate-action／restriction pytest 命令 | runner 在啟動 pytest 前，開啟 `C:\t\technical_analysis_owned_python_validation.lock` 回報 `PermissionError [Errno 13]`。 | not_run | 先由環境 owner 修復受控 runner mutex 權限；本次 0 tests executed，不直接改跑 pytest。 |
| Step 3 bounded QA | `run_bounded_qa.py` P0 Control Center／Intake pytest 命令 | 同一 runner lock permission error，發生於 pytest 啟動前。 | not_run | 同上；本次 0 tests executed，不直接改跑 pytest。 |
| 正式庫 `sqlite_master` | 唯讀單次 `SELECT name FROM sqlite_master WHERE type='table'` | 成功：25 個 table names；與公司行動／交易限制相關的名稱比對未見 `corporate_action_events` 或 `microstructure_restriction_events`；`credit_transactions` 表名存在，未查 rows。 | read_only_pass | 不推定 row count、freshness 或 PIT；需要這些證據時另立有界唯讀稽核。 |
| 正式 `FA_Data/output` | 單次遞迴檔名檢查 | 164,843 個檔案；3 個檔名比對候選位於 `current_market_status`，但終端表格截短完整路徑，內容未讀。 | unknown | 不將候選檔宣稱為公司行動／限制資料；後續需另有精確路徑清冊再檢視。 |

> **註（初始唯讀盤點階段狀態，補測與實作前）**：上表為 Codex 沙盒唯讀盤點階段之原始阻塞紀錄；該階段未修改程式、QA runner 尚未執行測試。後續由本機權限環境完成的補測、Owner 拍板與接線修正見下方「Owner 拍板決議與本機補測收據」。

## Owner 拍板決議與本機補測收據（2026-12-09 / 12-10 台北）

Owner（Archie）已針對上述四項問題明確拍板，維持所有 P0 來源為 `research_candidate`、不進正式決策分數：

1. **公司行動**：採 **「限制：僅研究／可信度診斷」**，以現有官方 parser 優先推進隔離 candidate store 可信度接線。
2. **交易限制**：來源為 `unknown／missing` 時採 **「僅降級可信度並顯示診斷（不阻止新增部位）」**，已知停復牌事件標記限制提示。
3. **三大法人、信用交易、TDCC**：一律採 **「限制：僅診斷／研究顯示，不進正式分數」**。
4. **PIT 月營收與季度財報公告日**：**允許已逐版本驗證 `available-date` 的子集限研究用途**，整類正式 PIT acceptance 暫緩。

### 本機受控驗證與最小接線交付（解除先前沙盒限制）

- **既有 Gate 3 基線測試補跑**：透過 `run_bounded_qa.py` 執行 9 組既有測試（公司行動／交易限制政策、調整保管、可得時間歷史、shadow adapters、P0 Control Center、Intake readiness、Owner packet、audit→intake builder），結果 **120 passed**。
- **P0 離線稽核與投影產出**：已成功產生 `output/gate3_p0_audit_20261209/p0_intake_readiness.md`、`p0_owner_decision_packet.md` 與 `p0_control_center.md`（皆為候選唯讀投影，`formal_eligible=false`）。
- **公司行動＋交易限制隔離可信度接線已實作並完成審查補強**：
  - 新增 [`data_module/p0_corporate_restriction_shadow_ingest.py`](../../data_module/p0_corporate_restriction_shadow_ingest.py) 與 [`tests/test_p0_corporate_restriction_shadow_ingest.py`](../../tests/test_p0_corporate_restriction_shadow_ingest.py)，並強化 [`app_module/corporate_action_policy.py`](../../app_module/corporate_action_policy.py)、[`app_module/trading_restriction_policy.py`](../../app_module/trading_restriction_policy.py) 與 [`app_module/forward_performance_service.py`](../../app_module/forward_performance_service.py)。
  - **已修復 5 項審查問題（P1/P2）**：
    1. **不建立空事件表＋明示覆蓋表**：無合法列時不建立空事件表，並寫入 `p0_shadow_source_coverage`；缺來源維持 `source_not_ingested`，未覆蓋標的／區間回傳 `source_coverage_incomplete`，不再將缺資料誤判為無事件。
    2. **查詢時 PIT `as_of_date` 過濾＋append-only 修訂保留**：兩個 provider 查詢時依 `available_date <= as_of_date` 過濾，寫入改採含 `available_date`／`raw_payload_sha256` 主鍵之 `INSERT OR IGNORE`，不覆蓋既有修訂。
    3. **獨立候選庫注入與真實官方 fixture 端到端驗證**：`ForwardPerformanceService` 支援獨立注入 `candidate_events_db_path`；端到端測試驗證官方 `twse_twt49u_2024.json`／`twse_twtawu_2024.json` → `parse_official_market_events` → 隔離候選庫 → `ForwardPerformanceService` 產出 `DEGRADED` outcome 與 `corporate_action_gap_detected`／`source_coverage_incomplete`。
    4. **交易限制有效區間重疊**：`TradingRestrictionProvider` 支援以 `effective_to` 判定跨日區間重疊，並對未定結束日（`NULL`／空字串）保守判定為持續有效。
    5. **稽核表最終狀態一致**：所有白名單／欄位檢查在寫入 `p0_shadow_ingest_audit` 前完成，被拒絕列一律記為 `blocked` 與具體原因。
  - **受控驗證結果**：`py_compile` 通過、5 組測試（含 `test_p0_corporate_restriction_shadow_ingest.py`、`test_corporate_action_policy.py`、`test_trading_restriction_policy.py`、`test_p0_corporate_restriction_shadow_adapters.py`、`test_forward_performance_service.py`）**47 passed**、5 檔定向 `mypy` 通過（0 errors）；Control Center 13 項仍維持 `research_candidate`／`blocked_provenance`，未授正式接受。

## 文件同步與驗證狀態

- 已新增本日期化 QA ledger，並更新 [QA 證據導覽](README.md) 與 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md)。
- `scripts/document_control.py check`：passed，0 errors；僅代表結構與連結檢查，不代表 Gate 3 正式接受或全歷史 PIT 通過。
