# baldr 未來六個月工程 Roadmap
> **本頁權責**：工程 Gate、依賴、交付物、驗證及 Exit Criteria。產品問題與產品接受界線見 [PRODUCT_ROADMAP_POST_REFACTOR.md](PRODUCT_ROADMAP_POST_REFACTOR.md)。
> **狀態判讀**：Gate 進度與目前優先事項只看 [PROJECT_SNAPSHOT.md](PROJECT_SNAPSHOT.md) 及最新適用的具名 QA 收據；本頁不記錄逐輪完成度。
> **時間語意**：Month 1–6 是依賴排序的相對月份。Gate 7 有獨立的正式取證前置條件，見下方 [Gate 7](#11-gate-7ml-shadow-layer條件式)。
> **歷史追溯**：日期化工程狀態見[歷史流水帳](../09_archive/ROADMAP_6M_ENGINEERING_STATUS_HISTORY_20260712_TO_20260917.md)，Gate 3／4 的 2026-08 觀測見[補充歷史紀錄](../09_archive/ROADMAP_6M_GATE_STATUS_HISTORY_20260826_TO_20260828.md)。歷史收據不取代本頁 Gate 定義或 Snapshot。


---
## 1. 六個月成果定義

六個月內不追求完成所有長期能力，而要完成一條可日常使用、可驗證、可拒絕輸出的主線：

```text
Gate 0 Safe Refactor Closeout
→ Gate 1 Daily Strategy Advice
→ Gate 2 Real Evidence Operating Loop
→ Gate 3 P0 Data Acceptance
→ Gate 5 Signal Effectiveness & Pruning
→ Gate 6 Position Health & Exit v1
```

Gate 4 先交付 Gate 5／6 共用的 Policy 與 Paper 比較證據。完整 Portfolio Coach 是以使用者手動持倉紀錄為輸入的可選延伸。富邦行情授權供即時觀察使用，持倉資料沿使用者手動紀錄。Gate 1 繼續提供帳戶無關的策略建議。

Gate 7 的四天期工程與 Gate 4、5 同時開工。Gate 5 與具名用途前置一旦滿足，即安排最早合規交易日正式取證。研究、正式觀察及產品採用界線見 [Gate 7](#11-gate-7ml-shadow-layer條件式)。

## 2. 已有工程底座與不得誤讀的邊界

| 已有底座 | 可承接工作 | 不代表 |
|---|---|---|
| SQLite-first、data quality、available-date policies | P0 source governance | P0 sources 已正式接受 |
| Recommendation、Profile、screening matrix、Why / Why Not | Advice Contract | 已有可直接採信的投資建議 |
| Backtest、Replay、Walk-forward、Registry | Experiment / Promotion Gate | historical replay 是 forward evidence |
| Evidence Event / Outcome、weekly review、read-only dashboards | Evidence operating loop | production evidence write-mode 已批准 |
| Workbench read-only operating loop | Advice UI shell / drill-down | Guided Mode 或 Portfolio Advice 已完成 |
| Portfolio tracking / Condition / Chip / sandbox | Portfolio Coach / Health 的基礎 | 已有 target/current/gap 或 thesis-based Exit |
| Score effectiveness / ML readiness engineering candidate | Gate 5/7 read models | signal 有效或 ML production ready |
| Data update / evidence dry-run scheduled tasks | operations scaffold | 自動交易或 production evidence scheduler |

## 3. 時間配置

<a id="q1-launch"></a>

### 2027 Q1 上線倒排

本輪依下表安排工作，日期採台北時間，屬交付目標。交易與啟動日以雙市官方日曆和實際核准時間決定。Owner 要求第一季內上線，首發範圍見[產品 Roadmap](PRODUCT_ROADMAP_POST_REFACTOR.md#1-executive-summary)。

| 期限 | 負責與交付 | 驗收及未達處理 |
|---|---|---|
| 12/24 起，12/28 首次讀回 | 工程同步推進 Paper、185 筆對帳、四天期收集器、2027 雙市年曆。營運沿用 Gate 2 每日收據，Gate 3 只優先處理本批實際使用的來源。 | 185 筆逐列分出成交、確認未成交、受阻與待查，核對現金及缺件。缺當時原件的列保留缺口。若既有梯次無法比較，立即準備下一合格交易日的前瞻批次，先固定規格再收集。 |
| 12/31 前首次 Gate 5 審查，齊件即提前 | 工程交同池 Rule／等權費後對照、可用 OOS 與 forward／Paper 證據、最低樣本及首批去留建議。Owner 裁決產品 Rule 及 Gate 7 啟動。 | 有充分證據才判 yes／no。若仍 inconclusive，列出阻止裁決的具體缺件、責任人及下一個可取得日，齊件當日重審。1/19 僅是 12/18 梯次預定 H20 退出檢查點。 |
| 1/8 前完成整合候選 | 工程交正常入口到隔離帳本的成交、費稅、NAV 對帳及四天期跨年演練。Codex 獨立驗收。 | 以同一決策追到來源、逐筆結果和持倉。核對資料中斷、重跑與回復。具備完整核准才可部署。Gate 5 已給 yes 且 §11 前置齊備時，依原準備期啟動最早合格的新時鐘。 |
| 1/19 檢查，2/26 前完成日用驗收 | 營運與 Owner 核 Gate 2 三個合格操作日、三次真實週覆盤及還原演練。Gate 3 逐來源核適用的 15 日觀察與用途決議。Gate 6 以新 Paper 部位追進場理由、失效條件、狀態及退出。 | 核同日建議、持倉與帳本一致，缺資料能停止受影響輸出。未成熟結果繼續追蹤。必要輸入仍缺時，立即交 Owner 裁決受影響功能及延期風險。 |
| 3/15 目標首發，3/31 最後期限 | Codex 驗正常入口、每日結果、失敗復原及回滾，Owner 依已驗功能清單核准發布。 | 3/15 至月底留作修正與重驗。核心功能未通過即標明上線風險，縮減範圍須經 Owner 同意。 |

**時間限制**　按每日一批、第 T+1 日進場及 T+H+1 日退出，第 20 批 H60 最早在首批決策後第 80 個交易日才退出。即使從 2026/12/24 到 2027/3/31 的每個週一至週五都有交易，也只有 70 天。四天期同步收集，逐日列可用批次、成熟數及雙類別覆蓋。正式樣本自合格時鐘起算，12/28 零權重 H20 研究試跑獨立記錄。依[成熟度契約](../06_qa/GATE_7_ML_SHADOW_ENGINEERING.md)審查後續校準、漂移、回滾和採用。

### 相對月份與依賴

Month 1–6 是依 Gate 依賴排列的相對月份，目前沒有指定日曆起始日；不要從月份標籤推斷現行進度。當前狀態與優先事項只看 [PROJECT_SNAPSHOT.md](PROJECT_SNAPSHOT.md)，本表用來確認 Gate 的計畫順序與預期交付。

Gate 2 的真實營運取證優先使用共用排程、資料源及驗證時間。等待實際交易日與覆盤時，可先做 Gate 3 的逐來源清冊、Gate 4 的隔離 Paper 規格、Gate 5–7 的比較與取證設計，也可照原範圍保存競技場研究收據。後續能力接入 Guided Mode 或 formal decision layer 前，須滿足其正式上游依賴與 Exit Criteria。例行研究會擠占 Gate 2 時，將待辦留在 [Snapshot 下一步工程優先序](PROJECT_SNAPSHOT.md#current-gate-worklist)。

| 月份 | 主要 Gate | 交付結果 |
|---|---|---|
| Month 1 | Gate 0 + Gate 1 Contract | 關閉安全重構；凍結策略 Advice / Mode 契約與 golden baseline。 |
| Month 2 | Gate 1 + Gate 2 | 建立每日 Advice read model 與真實 evidence review / action-item 節奏。 |
| Month 3 | Gate 2 + Gate 3 | 受批准的 evidence write-mode 與 P0 source diagnostics / shadow acceptance。 |
| Month 4 | Gate 4 共用證據與可選延伸 | 先做 Policy、Equal Weight、Paper 與成交可行性對照。有手動持倉紀錄時可延伸 Portfolio Coach v1。 |
| Month 5 | Gate 5 | Score / signal / gate / alert effectiveness、ablation、pruning / retirement 決議。 |
| Month 6 | Gate 6；Gate 7 conditional | Position Health / Exit v1。檢視 Gate 7 已啟動的觀察結果或尚缺的啟動條件。 |

## 4. Gate 0：Safe Refactor Closeout

### Investment Question

現有產品行為是否已被安全鎖定，能停止無止盡重構並回到產品主線？

### Dependencies

- [SAFE_REFACTORING_MASTER_REPORT_2026_07_12.md](../09_archive/SAFE_REFACTORING_MASTER_REPORT_2026_07_12.md)（Gate 0 已完成的歷史執行與 rollback companion）。
- 現行 Recommendation、Backtest、Portfolio、Scheduler、DTO / schema、UI navigation 測試。
- 完整 rollback point 與 known residual list。

### Engineering Deliverables

1. Golden baseline：固定代表性輸入、輸出、排序、warnings、DTO serialization 與主要 UI contract。
2. Recommendation diff：Profile / ranking / screening matrix / Why / Why Not 無非預期差異。
3. Backtest diff：交易、timeline、成本、績效與 OOS contract 無非預期差異。
4. Portfolio diff：持倉、平均成本、PnL、alert 與 source trace 無非預期差異。
5. Scheduler contract diff：market data write、evidence dry-run、production evidence write-mode 三者權限不混淆。
6. DTO / schema diff：向後相容、migration / fallback 清楚。
7. 完整 rollback point、closeout report 與後續不再主動擴張重構的停止規則。

### Verification

- Protected contract / characterization suite。
- Focused pytest、適用 UI QA、mypy、py_compile、quant guard。
- `git diff --check`、工作樹與 rollback artifact 檢查。
- 人工 MainWindow / core flow smoke 依風險執行。

### Exit Criteria

- 所有 protected diff 經確認，未解釋差異為 0。
- 主要 God nodes 已薄化或有保留理由；未完成 residual 有明確 owner / non-blocking 判定。
- 建立可回滾 commit / tag / SHA 紀錄，不修改正式資料或 production scheduler。
- Tech Lead 正式宣告 Gate 0 closeout 後，重構進入 maintenance，不再是產品主線。

### Prohibited

- 不以 LOC 最小化替代行為等價。
- 不在 closeout 同時新增 Advice、資料源或模型功能。
- 不因重構測試通過宣稱投資有效。

## 5. Gate 1：Daily Usable Advice Product

### Investment Question

今天哪些市場／個股策略值得研究，依據、風險、適用條件與失效點是什麼？手動持倉與 sizing 是可選脈絡，不是策略建議的前置條件。

### Dependencies

- Gate 0 closeout。
- 既有 Recommendation / screening / Workbench / Portfolio source trace。
- Product Roadmap 的 Recommendation Strategy Advice Contract。

### Engineering Deliverables

1. Advice action enum：`RESEARCH`、`ADD_CANDIDATE`、`HOLD`、`REDUCE_CANDIDATE`、`EXIT_CANDIDATE`、`AVOID`、`NO_NEW_POSITION`。
2. Recommendation Advice DTO 攜帶 Why、Why Not、Risk、Evidence tier、confidence tier、thesis、invalidation、horizon、liquidity、execution feasibility、strategy/data date；來源未提供時顯示未知並列限制，不以作者契約缺漏作為 Advice 輸出 Gate。
3. 策略 Advice 不依賴 Portfolio：不要求真實帳戶、風險預算或配置權重即可輸出可追溯 Advice；手動持倉可供獨立的選用 overlay 使用。
4. 策略生命週期（candidate／promoted）、參數鎖定、揭露與作者契約是 Advice 的限制提示，不作為人工 Advice 輸出的前置 Gate。
5. Guided／Professional 描述設定與研究工作流程，不把相同的 Advice 結果拆成「正式」與「非正式」建議。
6. 共核驗證：兩種 Mode 使用相同 Recommendation / Portfolio / Evidence engine 與相同 DTO schema。
7. Advice refusal policy：策略／市場證據不足、不可成交或整體風險過高時輸出 `RESEARCH` / `AVOID` / `NO_NEW_POSITION`；個人 risk budget 只限制可選 sizing，不阻擋策略建議。
8. Workbench read model / UI slice：先呈現策略建議、風險、證據與失效條件；不直接在 UI 計算。

### Testing

- Contract / JSON round-trip / legacy compatibility。
- candidate／未 promoted 策略仍可形成 Advice；版本成熟度與作者欄位限制須清楚顯示。
- shadow 或未通過 forward evidence 的結果不得偽稱為已驗證；逐列資料品質與 source trace 仍須 fail closed。
- Missing / degraded / stale / execution unavailable 的 fail-closed matrix。
- `NO_NEW_POSITION` 可被正常輸出且 UI 不視為錯誤。
- Integer bp / Decimal / Look-ahead guard。
- UI 只讀 DTO / application façade 靜態 contract。

### Evidence Gate

- Advice completeness：正式樣本 100% 含必要欄位與 source trace。
- Deterministic replay：相同 frozen data / strategy / policy 產生相同 Advice。
- Human review：Why / Why Not / Risk / Evidence 不暗示保證獲利或自動交易。
- Manual-record review：策略 Advice 可與使用者手動持倉紀錄分開或併列覆盤，不讀取真實帳戶、不建立 broker order。

### Exit Criteria

- 每日流程能回答「哪些策略／候選值得研究，依據與失效條件為何」；沒有手動持倉時仍可完成。
- Advice 可拒絕輸出、可回溯、可重算、可版本化。
- Guided / Professional 共核，沒有第二套 calculation path。
- 目前仍可只在 read-only / paper mode closeout；不要求 production evidence scheduler 或真實交易。

### Prohibited

- 不把 TotalScore 直接映射為買入或權重。
- 不串 broker、不自動下單、不自動平倉。
- 不把 confidence tier 寫成勝率。

## 6. Gate 2：Real Evidence Operating Loop

### Investment Question

Recommendation、Portfolio Advice、Alert 與 Exit 是否被持續、可比較、可回滾地驗證？

### Dependencies

- Gate 1 Advice artifact。
- durable snapshots、Evidence Event / Outcome、weekly review、Decision Quality / lifecycle repositories。
- Production scheduler approval checklist、backup / rollback / recovery 設計。

### Engineering Deliverables

1. 真實 weekly review cadence：固定期間、owner、輸入、結論與 action item。
2. Action Item rhythm：open → reviewed / dismissed → follow-up；append-only history。
3. Manual review note：引用 source trace、quality、blocking / accepted residual，不含買賣命令。
4. Appendix-only Evidence write-mode：只新增 evidence / review artifact，不改策略、Portfolio 或交易。
5. Backup / rollback / recovery：run id、last-good、supersede / archive policy、disable-first recovery。
6. Production Evidence Scheduler approval package：job version、approval id、dry-run result、idempotency、recovery test。
7. Workbench / Evidence Review 顯示 historical replay、dry-run、forward、paper、live evidence tier。

### Testing

- Dry-run zero write、working-copy repeat idempotency、approved write append-only。
- Backup / restore rehearsal 與 scheduler disable-first。
- Duplicate / partial failure / stale input / source outage matrix。
- `production_scheduler_allowed` 只有 explicit approval artifact 才能為 true。
- Scheduler 不能 import broker execution 或 lifecycle mutation command。

### Evidence Gate

- 至少 3 個真實 weekly review period 與 3 個真實操作日 evidence record；historical replay 不計入。
- Action items 有真實 reviewed / dismissed / follow-up 節奏，不是 fixture。
- Approval owner 檢查 diagnostics、backup、rollback、recovery 與安全旗標。

### Exit Criteria

- Evidence loop 可在無 UI 手動補資料下重複運行並接受人工 review。
- Production evidence write-mode 如獲批准，只保存 evidence；不自動交易、不套 lifecycle action。
- Historical / replay / dry-run 不被標成 forward / live。

### Prohibited

- 不把 scheduled dry-run `Last Result=0` 當 production approval。
- 不用 replay 補 weekly / forward gate。
- 不讓 scheduler 自動 Promote / Demote / Retire。

## 7. Gate 3：P0 Data Integration

### Investment Question

回測、Advice、Portfolio 與 Exit 是否使用決策當時可得、可授權、可降級的關鍵資料？

### Dependencies

- Gate 2 可保存 diagnostics / evidence。
- Source Registry / corporate action / candidate readiness 現有底座。
- 官方或授權來源研究、license / rate-limit 決策。

### P0 Scope

1. Corporate Action：除權息、減資、分割、面額變更。
2. 停牌 / 復牌、處置、分盤、全額交割、漲跌停鎖死。
3. 三大法人。
4. 信用交易。
5. TDCC / 集保持股分散。
6. PIT 月營收與季度財報公告日。

### Engineering Deliverables

1. 統一 Source Contract：source id/version、as-of、available-date、quality、missing、license、rate limit、look-ahead、ingestion stage、downstream eligibility。
2. Data Source Control Center read model：freshness、coverage、schema、quarantine、retry、eligibility。
3. Adapter + raw evidence + manifest；不得由 UI 或 domain 直接呼叫 vendor。
4. Diagnostics → Shadow → Evidence Review → Accepted Feature 的逐來源狀態機。
5. Corporate action / restriction 對 execution、Why Not、Health 的 candidate impact report。
6. source outage / stale / revision / duplicate / future-data quarantine。

每日新保存來源依[小時快照契約](../03_data/DAILY_SOURCE_SNAPSHOT_CONTRACT.md)分開履行來源／指定用途一次性接受與每日批次自動驗證。首次成功保存後已驗證的新快照可供已接受的日常研究；完整歷史 PIT 仍是相應歷史用途的證據要求。重用同版本 batch receipt 可簡化重複核驗，不省略錯來源／版本／未來資料／單位／缺值／完整性拒絕、正常 UI／新程序或同版交付。Scrapling 是 P03 限縮工具選項，不新增其他包的全面前置，也不變更本頁 Month 1–6 語意。

### Testing

- `available_date <= decision_date`、修訂 / late arrival、timezone / market-day boundary。
- Missing / stale / rate-limit / schema drift / duplicate / future-data fail-closed。
- Source adapter contract、raw manifest、idempotency、license / version disclosure。
- Candidate source 不可被 `ScoringEngine` / formal Portfolio Advice import 的靜態 boundary test。

### Evidence Gate

每個來源獨立形成：

- Decision use case 與可接受 quality。
- coverage / history / missing / look-ahead report。
- diagnostics / shadow outcome。
- 接受、限制、拒絕或延後決議。
- 正式 downstream eligibility 由人工核准。

清冊逐來源登記版本、觀察範圍、用途、資格與剩餘缺口。具證據的限制、拒絕與延後皆是有效裁決。正式產品使用限於已接受的具名用途與版本，含限定範圍的接受。研究用途的限制或保留決議只授予該範圍的研究資格。

### Exit Criteria

- 每個 P0 source 有可稽核狀態，不再只有「planned / ready」模糊語彙。
- Accepted Feature 才能供 formal decision layer；未接受來源維持 `research_candidate`。
- Corporate action / restriction 至少能影響可信度、execution feasibility 或 risk，不靜默忽略。

### Prohibited

- 不捏造 API、歷史 coverage 或 license。
- 不直接把三大法人、信用、TDCC 單點訊號加進 score。
- 不把 retroactive baseline 當官方 PIT history。

## 8. Gate 4：Portfolio Coach v1

共用交付為版本化的 Portfolio Policy、成交可行性、Equal Weight 與可重現的 Paper ledger／outcomes，供 Gate 5 成本後比較與 Gate 6 部位規則驗證。使用者持倉的 target／current／gap、再平衡建議及完整 Portfolio Coach 屬可選延伸。若要宣告整個 Gate 4 通過，仍依下方完整 Exit Criteria 驗收。

### Investment Question

若使用者已維護手動持倉並明確設定風險政策，在資金、風險、流動性與成本限制下，如何研究配置與再平衡？

### Dependencies

- Gate 1 Strategy Advice；此 Gate 不回頭阻擋或改寫帳戶無關的策略 Advice。
- Gate 3 已接受且適用於該用途的資料，含有明確範圍的接受。未接受來源只用於隔離研究。
- current positions / cash / prices / liquidity / execution assumptions。

### Engineering Deliverables

1. Versioned Portfolio Policy：total exposure、cash reserve、single / sector / concept / correlation / small-cap / liquidity caps、target volatility、drawdown、turnover、cost。
2. Equal Weight benchmark。
3. Candidate sizing：Score Weight、Inverse Volatility、Risk Budgeting、Confidence-adjusted；全部 opt-in、可比較。
4. Rebalance bands：lower / target / upper、minimum trade、turnover budget、cooldown。
5. Portfolio Advice：target/current/gap、action、reason、evidence、feasibility。
6. Paper Portfolio 與 Trade Import / Decision Journal foundation：fill、partial fill、override、reason、execution gap。
7. Scenario & Stress Lab v1：快速下跌、跳空跌停、流動性消失、相關股同跌、集中、source outage。

### Testing

- Integer bp 總和 / cap / residual cash / lot size / Decimal 金額。
- Equal Weight、candidate methods deterministic golden tests。
- Constraint conflict、infeasible allocation、all candidates rejected、cash-only / `NO_NEW_POSITION`。
- Bands / minimum trade / cooldown / turnover tests。
- Paper fill / partial / reject / gap / cost / restriction scenarios。

### Evidence Gate

- 所有 sizing 與 Equal Weight 使用相同的決策日、當時合格的 universe、期間、成本與成交限制比較。
- OOS / forward / paper 層評估成本後 return、drawdown、CVaR、turnover、concentration、exposure stability。
- 若 candidate method 無穩定增益，正式 policy 保持 Equal Weight 或更簡單方法。

### Exit Criteria

- 每次 Advice 有 target/current/gap 與可成交性。
- `ADD_CANDIDATE` 不會突破任何 risk budget；不可行時降級為 HOLD / RESEARCH / NO_NEW_POSITION。
- Paper Portfolio 可重現；仍不串 broker。

### Prohibited

- 不以 unconstrained mean-variance 作早期正式方法。
- 不因 optimizer 有解就視為可交易。
- 不接 production broker API。

<a id="9-gate-5signal-effectiveness-pruning"></a>

## 9. Gate 5：Signal Effectiveness & Pruning

### Investment Question

TotalScore、component、gate、alert 與 Profile 中，哪些真正有貢獻，哪些應限制、降權或退休？

### Dependencies

- Gate 2 真實 evidence cadence。
- Gate 4 共用的 Equal Weight、Paper outcomes 與成交／成本規格。
- frozen Experiment Contract、metric definitions、minimum samples。

### Engineering Deliverables

1. Recommendation metrics：forward / benchmark / industry / concept excess、MAE / MFE、hit、payoff、monotonicity、Precision@K、regime、liquidity、execution。
2. Portfolio metrics：cost-adjusted / excess、Sharpe、Sortino、MDD / duration、CVaR、turnover、cash、concentration、diversification、exposure、research gap。
3. Alert / Exit metrics：lead time、post-alert MAE、false rates、avoided / opportunity loss、early exit、post-exit、Add / Reduce outcome。
4. Model metrics scaffold：ranking、calibration、stability、regime、feature / label drift、OOS decay、live degradation。
5. Score bucket monotonicity、fixed threshold robustness、component ablation 與 factor attribution。
6. Experiment Manager：hypothesis、primary metric、benchmark、success / failure、split、search budget、horizon、execution、fingerprint。
7. Pruning review：每項 feature / signal / gate / alert / Profile 的 retain / restrict / downweight / retire 決議。

### Testing

- Metric formula / window / grouping / sample disclosure golden tests。
- Same-day universe、PIT feature、purged / embargo、benchmark alignment、cost consistency。
- Multiple comparison / search budget / frozen hypothesis guard。
- Missing component payload 不回補舊結論。
- Retirement 不刪歷史 artifact，改用 inactive / superseded / effective date。

### Evidence Gate

- 指標不只報值，必須對應產品決策。
- 任何保留或 promotion 至少有 OOS + forward / paper 可比較證據。
- 任何 pruning 決議保留 evidence、影響範圍、fallback 與 rollback。
- 樣本不足標示 inconclusive，不得硬選 winner。

先凍結可重現的規則對照與同池 Equal Weight，鎖定 eligible universe、決策時間、標籤、期間、成交規格與完整費稅滑價。依 [產品 Roadmap §16.5](PRODUCT_ROADMAP_POST_REFACTOR.md#165-回測與實驗評估標準指標) 比較淨效用，將對照結論對回 TotalScore／bucket、component、gate、alert 與 Profile。A0 與中長線候選可在各自天期提供對照，通過產品證據審查後才可凍結為具名的產品 Rule baseline。

### Exit Criteria

- 回答 TotalScore 是否有排序能力、bucket 是否單調、component / gate / alert / Profile 的真實貢獻。
- 產生第一批 retain / restrict / downweight / retire 決議。
- Gate 7 是否可啟動有明確 yes / no；readiness scaffold 本身不算 yes。

### Prohibited

- 不以單次最佳參數或 dashboard 視覺判斷有效。
- 不只新增 feature；必須允許刪除與退休。
- 不把 ML 作為規則 baseline 不可判讀時的逃生口。

<a id="10-gate-6position-health-exit-engine-v1"></a>

## 10. Gate 6：Position Health & Exit Engine v1

### Investment Question

持倉何時維持、加碼、減碼或退出，且原因是否能回到 entry thesis 與 Portfolio 風險？

### Dependencies

- Gate 1 Advice / thesis / invalidation contract。
- Gate 4 共用的版本化 Policy 與有可驗身分的 Paper portfolio。
- Gate 5 alert / signal effectiveness baseline。
- Gate 3 restriction / corporate action / quality inputs。

### Engineering Deliverables

1. State machine：HEALTHY、WATCH、REDUCE_CANDIDATE、EXIT_CANDIDATE、CLOSED。
2. 判斷分類：Hard Risk、Thesis Invalidated、Relative Deterioration、Time Stop、Portfolio Rebalance、Data Quality、Trading Restriction。
3. Entry thesis / invalidation / expected horizon / review date persistence。
4. Add / Hold / Reduce / Exit Advice Contract 與 transition evidence。
5. Position Health read model、Workbench drill-down、Decision Journal linkage。
6. Portfolio-driven trim 與 Hard Risk 的優先順序、人工 override / reason。

### Testing

- 完整 state transition matrix、recovery / override、invalid transition。
- Hard Risk / restriction / missing data / market / relative / time / portfolio cases。
- Fixed stop、RSI、TotalScore 不得單獨壟斷狀態的 contract test。
- Exit advice 不得呼叫 broker、delete position 或 mutate lifecycle。
- Advice / journal / evidence round-trip 與 effective-date tests。

### Evidence Gate

- Alert lead time、post-alert MAE、false rates、avoided / opportunity loss。
- Early exit rate、post-exit performance、Add / Reduce outcomes。
- 按 regime、liquidity、reason category 與 data quality 分層。

先重用具可驗進場身分與事件時間的 Paper 例證。可適用的舊列依契約標示 `legacy-degraded`。新 Paper 例證自建倉記錄 thesis、invalidation、horizon 與 review date，並驗證狀態轉換、人工覆核與後續結果。A0 的到期出場與槽位收據可供成交／結算對照。

### Exit Criteria

- 每個 active position 有 thesis / invalidation / review state 或明確 legacy-degraded 標示。
- 每次 state transition 可解釋、可追溯、可人工 override。
- Exit 不再只依 fixed SL / TP 或單一 score。
- 仍是 advice candidate，不自動平倉。

### Prohibited

- 不把資料缺失直接解讀為正常。
- 不自動賣出、不自動改 Portfolio。
- 不用 hindsight 填補 entry thesis。

<a id="ml-research-delivery"></a>

## 10A. ML 並行研究交付計畫（2026-12-14）

以下是開發目標窗口，依資料成熟度與前一項驗收調整。Month 6 的正式取證決議仍依原順序。對應[產品用途](PRODUCT_ROADMAP_POST_REFACTOR.md#124-ml-輔助選股與持倉判讀2026-12-14-納入)與[實驗去留](../06_qa/ML_ARENA_INVENTORY_20261214.md)。

| 目標窗口 | 工程工作 | 完成條件 |
|---|---|---|
| 2026/12 | V27 與競技場清冊 | 分開記錄原線和法人觀測臂，逐日驗收過去 20 個交易日來源、六欄覆蓋、缺值原因、Top-5 與固定模型 parity。信用兩欄另驗 T−1／T−21 官方報表日、時鐘、單位與張股換算。不得回填舊收據。 |
| 2026/12 至 2027/01 | Colab CLI 增量訓練試行 | [12/14 首輪](../06_qa/COLAB_INCREMENTAL_IO_20261214.md)已驗 17 日資料、同批去重與跨 VM 統計續跑。[多特徵比較](../06_qa/COLAB_V27_TREES_20261214.md)已完成固定歷史資料重訓。接續驗證月度 SSD 讀寫、未完成分片復原與 24 欄 LightGBM 前瞻排序。未合格不得替換 V27。 |
| 2027/01 | 選股研究投影 | 先用凍結模型驗證同池同日的規則與模型排名、差異與缺件降級。刪除未來標籤後當日名單及分數不變，開關前後正式輸出相同。 |
| 2027/01–02 | 持倉判讀研究 | 綁定部位、決策時間與持有天期，分開記錄未成熟、無成交及未知結果。依同池、同成本與可成交限制驗證替換比較、下檔校準與誤報，缺標籤不展示機率。 |
| 2027/03 起視證據評估 | 配置 Copilot 可行性 | 另行預註冊配置對照，評估回撤、換手、容量、滑價及成本後增益。未達條件維持停用，正式權重影響為零。 |

### Colab CLI 與 SSD 讀寫驗收

1. 每日本機沿用既有來源與決策快照，只追加變更分區、成熟標籤和小型收據。以交易日、版本、雜湊去重，記錄修訂與當時可得時間。每週檢查缺日、漂移、標籤覆蓋及授權。停止沿用舊 H5 自動重訓提案。
2. 每月先比對新增成熟樣本、預先凍結的最低樣本量、資料權利與 CU 預算。未訂門檻、未授權上傳或無增量時記錄跳過。限核准私有位置與必要欄位，排除帳戶、實際持倉、密鑰及未核准原件。首次基底分片串流，後續只傳缺少的內容雜湊。避免本機建立全量 ZIP、複製 SQLite 或同步雲端暫存。
3. 雲端執行特徵展開、purged walk-forward、OOF、訓練與回測。用資料／程式／環境／設定雜湊固定 run ID，保留遠端 checkpoint，失敗時續跑或跳過，禁止自動改成本機全量重訓。按季核對漂移、校準、淨增益與退役。只回傳小型評估摘要、收據及待驗模型，載入前核受信 manifest、版本、SHA-256 與 parity。
4. 同一資料窗分別量測現行流程與增量流程的本機程序樹讀寫 bytes、各實體磁碟寫入差量、暫存峰值、上下載與 CU，涵蓋 CLI、快取、同步及重試。分列首次建庫和穩態月合計。同批重跑新增訓練與分片上傳均為零，穩態 SSD 讀寫量各低於基線才採用。缺硬體計數或有其他工作干擾時標為未驗證。不得把雲端運算直接折算為 SSD 壽命改善。

## 11. Gate 7：ML Shadow Layer（條件式）

### Investment Question

ML challenger 是否能在同一規則基線、成本與成交限制下改善排序、下檔風險或配置，且增益、校準與回滾可稽核？

### Dependencies

- Gate 5 明確的啟動決議與凍結的可判讀產品 Rule baseline。
- 具名用途的合格 PIT 特徵、標籤、來源授權與成本政策。
- 凍結的 challenger、訓練截點、校準與評估政策，以及可重驗的 prospective-only clock。

### Evidence Gate

1. **研究 Shadow**：競技場的離線對照與具名、隔離的前瞻收據可依原研究範圍保留。研究資料、對照基線、績效與工程收據維持其研究資格。
2. **Gate 7 正式取證**：Gate 5 明確決議 `yes` 後，先凍結可判讀的產品 Rule baseline 與 challenger，核對 PIT／授權、標籤、成本、模型與評估政策，並啟用對應的 prospective-only clock。依具名用途中自然累積的成熟交易日和結果計數。排序／下檔風險與 Portfolio Allocation 各用核准的資料與權限。Gate 5 決議 `no` 或尚無合格輸入時，正式取證等待。
3. **正式產品影響**：具備校準、drift、同條件成本後增益、rollback 與完整 promotion review 後，另依獨立核准 artifact 啟用該用途。此前正式 ML 影響維持零。

### Exit Criteria

- 具名 challenger 的 prospective evidence、樣本成熟度與類別覆蓋符合該用途契約。
- 同條件成本後比較、purged OOS、校準、drift 與 rollback 有具名審查收據。
- 正式影響只在獨立核准的用途與範圍內生效。啟動條件不足時記錄等待或延後，維持條件式 Gate。

驗證流程見 [Gate 7 ML Shadow Engineering](../06_qa/GATE_7_ML_SHADOW_ENGINEERING.md)，目前狀態見 [PROJECT_SNAPSHOT.md](PROJECT_SNAPSHOT.md#current-gate-worklist)。

## 12. 跨 Gate 驗證規則

1. **No-look-ahead**：所有 signal、feature、standardization、universe、benchmark、execution、stop / exit 只用 decision-time data。
2. **金融數值**：核心金額、權重、成本、PnL、風險使用 Decimal / 整數；float 只在隔離 analytics / visualization boundary。
3. **狀態誠實**：candidate / dry-run / replay / shadow / paper / live / production 必須是不同狀態。
4. **文件同步**：使用者可見功能實作時才同步 Manual；Target-only 規劃不得提前寫成已可操作。
5. **資料安全**：raw source 不破壞；migration / apply 有 backup / confirm / restore。
6. **Pruning**：任何新增 signal / gate / feature 同時定義 evidence metric 與 retirement path。
7. **自動化**：Production evidence scheduler 與 broker execution 是不同權限；本 Roadmap 不建立 broker execution。

## 13. 六個月 Closeout Definition

六個月 closeout 至少要求：

- Gate 0 關閉，產品主線不再被安全重構佔用。
- Gate 1 Advice Contract 可日常回答投資問題並安全拒絕輸出。
- Gate 2 真實 evidence operating loop 成立；scheduler 狀態無矛盾。
- P0 sources 有逐一接受／限制／拒絕／延後決議，正式使用範圍有具名證據。
- Equal Weight、版本化 Policy 與 Paper 證據可供 Gate 5／6 使用。完整 Portfolio Coach 依手動持倉及 Gate 4 範圍另外驗收。
- Signal effectiveness 產生第一批 pruning / retirement 決議。
- Position Health / Exit 使用 thesis-based state machine。
- ML 依 Gate 5 決議及 Gate 7 前置條件決定是否啟用正式取證，並記錄條件式結果。隔離研究與正式產品影響依各自資格管理。

---

## 歷史追溯

原 roadmap 的日期化狀態、工程 handoff 與逐輪驗收摘錄已保留於[歷史流水帳](../09_archive/ROADMAP_6M_ENGINEERING_STATUS_HISTORY_20260712_TO_20260917.md)、[Gate 3／4 補充歷史](../09_archive/ROADMAP_6M_GATE_STATUS_HISTORY_20260826_TO_20260828.md)及核心文件原 bytes 封存。本文只維護現行工程 Gate 定義。
