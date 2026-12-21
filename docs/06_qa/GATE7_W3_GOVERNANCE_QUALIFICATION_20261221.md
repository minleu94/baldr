# Gate 7 Worker 3 治理、PIT、Gate 5 與研究資格工程交接（2026-12-21）

## 1. 交付總覽與安全邊界

本交付為 Gate 7 全面工程收斂之 **Worker 3** 隔離工程工作包。所有模組均為隔離稽核與契約驗證工具，嚴格維持：

- `production_scheduler_allowed=False`、`formal_credit=False`、`promotion_eligible=False`；
- 嚴禁寫入正式資料庫（`F:/Min/Python/Project/FA_Data`）；
- 所有金融／報酬／費用計算一律使用 `Decimal` 與整數 `bp`，零裸 `float`；
- 保留 `W08–W12`、Colab 與 LightGBM 之暫停（`DEFERRED_RESEARCH`）狀態。

| 模組／測試檔案 | 核心職責 |
|---|---|
| [gate2_rehearsal_audit.py](../../data_module/gate2_rehearsal_audit.py) | 逐日收據鏈 SHA-256／交易日與週末分流／排程實例綁定核對；真實 `ActionItemRegistry` 狀態機（禁止 0 筆 `coverage_only` 冒充覆盤）；`disable-first -> backup -> controlled_mutation -> restore -> rollback` SQLite 隔離演練 |
| [gate5_comparison_ledger.py](../../data_module/gate5_comparison_ledger.py) | `CommonPoolComparisonLedger` 跨臂契約（7 欄）一致化 fail-closed 驗證、費後淨報酬／相對 EW 超額報酬／換手率（`Decimal` + `bp`）、未解分母保留與 H20 成熟度（`2027-01-19`）及 Gate 5 `inconclusive`／`ready_for_owner_review` 判定 |
| [gate7_pfs08_horizon_bridge.py](../../data_module/gate7_pfs08_horizon_bridge.py) | Route B `[20]` vs PFS-08 `(5, 10, 20, 60)` 天期差距與最早成熟日（T+6/11/21/61、T+25/30/40/80）稽核；多天期 `MultiHorizonObservationRecord` 雙類別與防提前成熟評估；V27 HGB sklearn `1.6.1`／`1.8.0` 相容契約與隔離版本鎖定規格 |
| [test_gate2_rehearsal_audit.py](../../tests/test_gate2_rehearsal_audit.py) | Gate 2 收據鏈、Action Items 與 SQLite 隔離演練單元測試 |
| [test_gate5_comparison_ledger.py](../../tests/test_gate5_comparison_ledger.py) | Gate 5 跨臂契約 fail-closed、分母保留、H20 成熟度與零裸 float 單元測試 |
| [test_gate7_pfs08_horizon_bridge.py](../../tests/test_gate7_pfs08_horizon_bridge.py) | PFS-08 天期差距、多天期雙類別與提前成熟防線、V27 HGB 相容規格單元測試 |

---

## 2. 12/22 自然收據追蹤清單

新自然交易日（2026-12-22）收據到達後，依「同批 trigger、exit、終態、來源日、digest、三檔 proof 及 witness」核對，**嚴禁事後補簽或人工重播計日**。

| 序號 | 追蹤項目 | 核對欄位與原件 | 合格判準 | 責任角色 |
|---:|---|---|---|---|
| 1 | 盤前 Witness（台北 08:30 前） | 三檔 proof SHA-256、當日唯一 witness 檔、來源末日 | 缺件、過時或雜湊異動即停；`production_scheduler_allowed=False` | Execution / QA |
| 2 | Quick 12 步自然觸發 | Task Instance ID、action exit code、業務終態、日價血緣 | `exit_code == 0` 且 12 步全部 `passed` | Execution / QA |
| 3 | Evidence 自然收據 | `evidence-*.json` 終態、freshness 欄位、Paper health 來源狀態 | 不得僅以 `exit 0` 認定通過；需確認非業務 `degraded` 且 freshness 合格 | QA |
| 4 | 兩市日價與盤中零股原件 | TWSE `TWTC7U`、TPEx `oddQuote`、日價 CSV SHA-256 | 145 檔共同池全數唯一命中；若具時點撮合量則寫入逐列對帳，否則維持 `pending` | Data Audit / Quant |
| 5 | 同池比較臂同步截止 | `Rule`（scheduled 與 manual 區分）、`A0`、`EW`、`V27_HGB` | 7 項契約（`decision_date`、`cutoff_at`、`universe_hash`、`matching_contract`、`commission_rate`、`sell_tax_rate`、`slippage_bp`）完全一致，否則 fail-closed | Quant / QA |
| 6 | 週報 Action Items 真實覆盤 | `ActionItemRegistry` 具名項目、狀態遷移與結案證據路徑 | 至少 1 筆真實 action item；0 筆 `coverage_only` 禁止列入真實覆盤 | QA / Owner |

---

## 3. 歷史 PIT Proof 盤點表

| 期間／對象 | 現有可核原件 | 已確認覆蓋／證據 | 缺口與未解項目 | 恢復／補驗條件 |
|---|---|---|---|---|
| 12/07–12/08 歷史排程與缺價 | 12/07–08 讀回結果；12/08／11 各 1,998 檔獨立分母；21 筆缺價原件（18 筆正量事後合三源零股） | 單日分母與事後零股合計已核 | 缺週報原定義全市場預期母體、當時交易別 custody、歷史 locator、12/07–08 封存排程 EVTX 日誌 | 取得原始 EVTX 封存、當時交易別清冊與歷史 locator 後逐項補核，禁止事後重建冒充當時 proof |
| 12/16–12/17 Rule / A0 同池收據 | 12/16 Manual Rule（1,931 候選，147/147 一致）、A0 鎖單 SHA `f831b695…`、12/17 兩市零股日檔 SHA | 145 檔共同子集權重與價格覆蓋已核 | 缺首撮時點與當時可用股數；TPEx 公司行動 12/17 晚間 HTTP 522；scheduled Rule 當時完整產業版本缺件 | 收到具時點撮合原件、處置預收條件及公司行動原件後再結算；未解部位永久保留分母 |
| 12/18 Split PIT 候選與 Ledger | 12/18 PIT 候選封存與同日分母讀回（1,999 檔代碼與市場相符）；145 檔五臂目標權重（預定 H20 退出日 `2027-01-19`） | 單日母體代碼與市場吻合；隔離 adapter 16 項驗證通過 | 歷史 Ledger 共缺 **23 個開市邊界**；12/18 split bundle 收取截止已過；盤前 completion 缺件 | 以新自然交易日連續累積無斷點 Ledger 與 split PIT source-config proof，不得回補歷史開市邊界 |
| V27 HGB 封存控制模型（`attempt_08`） | `model.joblib` SHA `d85798a0…`、cutoff `2024-12-31`、512 列 `max_abs_diff == 0` | 26 欄固定順序、籌碼 8 欄留空（NaN） | sklearn 1.6.1 搭配 NumPy 2.2.6、SciPy 1.16.3、joblib 1.5.2 隔離重播，512 列逐值一致且無警告 | 保留已重播的版本規格與收據，正式執行環境另依啟動規格核對 |

---

## 4. 未映射產業類別與月營收／`quarterly_openapi` 下週驗收條件

### 4.1 未映射產業類別（`文化創意業`、`農業科技`）

現有產業對照表若出現 `文化創意業`、`農業科技` 等未映射產業代碼，不得靜默丟棄標的或以事後產業別回填歷史交易日。下週驗收必須同時滿足：

1. **明確對照或獨立桶位**：在官方產業分類映射表中明示 `文化創意業`、`農業科技` 之正規化鍵值與來源版本（TWSE／TPEx 官方分類表與抓取日 SHA-256）。
2. **分母零流失（Denominator Preservation）**：未映射標的進入共同池時，必須保留於母體分母並顯式標記 `industry_mapping_status="unmapped"`（不得從 EW 或母體剔除）。
3. **Fail-Closed 策略切換測試**：當策略啟用產業中性或產業權重上限而遇未映射類別時，必須有正反例單元測試確認不會以預設值靜默放行，亦不得發生 look-ahead bias。

### 4.2 月營收與 `quarterly_openapi` 下週驗收條件

1. **PIT 可得時鐘（As-Of / Available-At）**：
   - 月營收須記錄官方公告日（次月 10 日前法定截止與實際公告時間戳），決策日 `T` 僅能讀取 `available_at <= cutoff_at(T)` 之已公告資料；
   - `quarterly_openapi` 季報資料須記錄法定申報日／公告可得日，嚴禁以會計期間結束日（如 3/31、6/30、9/30、12/31）充當可得日。
2. **數值精度與單位一致性**：
   - 營收金額、營業毛利、營業利益、稅後淨利及 YoY 比率均須明確註記單位（千元／元）並以 `Decimal` 驗證轉換精度，不得混用不同單位來源。
3. **缺值與重編（Restatement）處理**：
   - 歷史快照須保留首次可得版本（as-reported），若 `quarterly_openapi` 僅提供最新版而無法區分重編版本，必須於資料血緣標記 `pit_restatement_unverified` 並禁止計入正式研究 credit。
4. **隔離回歸驗收**：
   - 須附帶至少 1 組未來日期滲漏負向測試（確認 `available_at > cutoff_at` 時直接 fail-closed 拒絕）及 1 組缺值留空測試（確認缺失欄位維持 `None`/`NaN` 而非補 0）。

---

## 5. 待 Root 執行之有界驗證清單

依多 Agent 硬規則，本子任務未執行任何 pytest／compile／Python 子程序。請 Root 透過 `run_bounded_qa.py` 依序執行以下驗證：

1. 語法與型別編譯檢查：
   - `data_module/gate2_rehearsal_audit.py`
   - `data_module/gate5_comparison_ledger.py`
   - `data_module/gate7_pfs08_horizon_bridge.py`
2. 單元測試：
   - `pytest tests/test_gate2_rehearsal_audit.py tests/test_gate5_comparison_ledger.py tests/test_gate7_pfs08_horizon_bridge.py -q`
3. 量化精度與靜態安全檢查（quant guard）：確認三個新建模組無裸 `float` 金融計算、無正式 `FA_Data` 寫入路徑、`formal_credit=False` 與 `production_scheduler_allowed=False` 鎖定完整。
