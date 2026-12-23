# Gate 7 Worker 3 治理、PIT、Gate 5 與研究資格工程交接（2026-12-21）

## 排程前交付與後續證據

截至台北 2026-12-23 盤前，工程回歸已覆蓋 Gate 2、Paper、PIT、PFS-08、PFS-09、PFS-10 及 purged walk-forward。QA 保存於 `output/tasks/gate7-engineering-convergence-20261221/qa_gate7_schedule_handoff/`（284 passed）與 `qa_gate7_handoff_readback/`（實體來源讀回、mypy 及行情來源 33 passed）。首輪 mypy 找到既有測試未收窄的型別，已修正並重驗。

| 項目 | 排程前已核實 | 後續驗收 |
|---|---|---|
| Gate 2 | 市場來源可辨識同次 Quick 的 TDCC 候選擷取缺件。必要行情步驟、錯誤、來源及 freshness 繼續驗證。週報已列七份收據，12/10 工作副本還原演練原件回查通過。 | 先讀下一份自然收據核對 Quick、Evidence 與同日來源。再以具可驗身分的營運日資料完成綁定復原與跨週人工覆盤。 |
| Gate 3 | V27 26 欄輸入契約與隔離相容回歸已核。籌碼 8 欄固定 NaN。現有前瞻公司行動、處置與注意解析器及 15 日完整視窗規則已回歸。 | 價量與市場指數保存決策前版本及雜湊，財報核原發布與修訂可得日，母體核兩市身分與納排。事件與交易限制核完整查詢窗口及有效期，標籤核到期、雙類別與來源。各家族另核用途權利，缺件維持受限。 |
| Gate 4、5 | 已鎖定隔離比較的 scheduled Rule 候選排序、同池 145 檔及五臂 185 筆目標權重，全數 pending。A0、EW、兩種 Rule 身分和 V27 分開保存。核對權重與目標時鐘通過。逐筆 Paper 商業規則、交易原子性與持久化冪等隔離回歸。 | 對帳同截止的實際 Rule、A0、EW 與共用撮合與費稅契約，逐筆核原始報價、可成交量、限制、成本、淨現金與 NAV。再核 H20 退出及成熟梯次來源。正式 Paper 接線與 Gate 5 去留需依實證審查。 |
| Gate 6 | V27 欄位契約未使用 thesis、Exit 或部位風險狀態。 | Gate 2 的部位流程仍須按自身日曆和入場身分驗收。若後續模型加入這類輸入，再驗狀態轉換與血緣。 |
| Gate 7 | 12/28 零權重 H20 已有日期綁定核准與 runtime pins。PFS-08～10 的隔離防線回歸。 | 12/24 核自然前置，合格後註冊。12/28 啟動依當日 strict readiness。H20 不能補滿 H5、H10、H60，完整前瞻驗收另需四天期自然成熟及雙類別。成熟後以固定候選跑 PFS-09/10，實際影響排序／配置另經晉升審查。 |

共同池、目標檔案與回復原件的 SHA-256 見 `gate7_upstream_handoff_readback.json`。其中 2027-01-19 為 12/18 梯次的預定退出日。這批收據保留零正式 credit。

## 2026-12-23 台北盤前上游覆核

工作目錄為 `output/tasks/gate7-engineering-convergence-20261221/`。以下為待追蹤事項，未代簽週報、未授正式資格，未更動正式 DB、排程或 Paper 接線。

1. **Gate 2 營運**。以週收集 `ewc_eb643af89182ce24` 及七份原件產出隔離版 `gate2_week_1220_review.md` 與逐日 SHA-256 明細 `gate2_week_1220_review.json`。12/14、16、17 均 exit 2，Quick log 均為 `passed_with_warnings`，Paper source 均為 `quick_status_not_passed`。12/14 有 TDCC capture 警告，12/16、17 不以網路重試日志推定最終警告來源。12/17 另有 `forward_machine_thesis_review_calendar_day_unknown`。其餘四天 degraded，含週末。七份內嵌排程綁定皆未驗證。12/22 晚間漏跑另見 [Runbook](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md)。
   - 工程追蹤一：下一批封存同次 Quick steps、warnings 與 Evidence 來源，再對照 required steps 和官方覆盤日曆。缺日不得代入平日。12/22 漏跑的共同條件已查明。Windows 更新重啟後直到晚間批次結束都沒有排程帳號登入，13 項任務皆要求互動登入且無逾時補跑。後續追蹤防止重演，事件核對限制見 Runbook。
   - 工程追蹤二：以具可驗身分的自然 capture、同日事件列及資料庫來源綁定還原演練。既有 SQLite fixture 不抵操作日。Owner 需人工覆盤並跨週追蹤處置，這兩項為建議，尚未登錄為已簽 action items。
2. **Gate 3、6 輸入**。依 `receipts/v27_hgb_sklearn_compat_probe.json` 的 V27 契約，26 欄含價量 10、籌碼 8（固定 NaN）、財報 4、市場 4。無 thesis、Exit 或部位狀態欄位。仍須驗價量與市場截止、財報當時版本、母體、交易限制、事件、標籤及使用權。禁止以推估 T+1 法人資料填入。Gate 6 仍影響營運流程。
3. **Gate 4、5 比較**。先固定共同池與 Rule 版本，核對 Rule、A0、EW 相同截止、撮合、費稅、滑價及本金。EW 須由外部原件證明完整，選股臂只可取其子集。新增缺臂、池外標的、超配、未配置現金檢核。尚缺真實成交、資金、費後 NAV 與逐梯次退出對帳。外部傳入的成熟梯次計數不能獨立證明歷史資格。2027-01-19 僅為 12/18 梯次預定退出日。維持 inconclusive。
4. **Route B**。12/28 候選包八個檔案 SHA-256 與 registration_plan 相符。12/24 自然收據、註冊前複驗與啟動日 strict readiness 尚待，零權重觀察不列正式樣本。

隔離 QA 見 `qa_upstream_1223_v4/summary.json`（237 passed、Windows symlink 1 skipped、五檔 mypy 及量化檢查通過）與 `qa_market_1223/summary.json`（57 passed）。原週報不覆寫。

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
