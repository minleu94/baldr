# baldr Post-Refactor 產品 Roadmap
> **本頁權責**：產品問題、能力演進、來源優先序與產品 Gate；不保存完成度或逐輪工程狀態。
> **閱讀順序**：目前狀態看 [PROJECT_SNAPSHOT.md](PROJECT_SNAPSHOT.md)；未來六個月工程順序、交付與 Exit Criteria 看 [ROADMAP_6M_ENGINEERING.md](ROADMAP_6M_ENGINEERING.md)。V2.1–V4.0 長期成熟度另見 [VERSION_ROADMAP_V2_1_TO_V4_0.md](VERSION_ROADMAP_V2_1_TO_V4_0.md)。
> **Gate 判讀**：本文 Gate 定義產品問題與產品證據，不是版本號或完成宣告。6M Roadmap 的 Month 1–6 是相對工程順序，沒有起始日便不能換算成日曆進度。
> **歷史追溯**：日期化狀態與 handoff 分別見[狀態歷史](../09_archive/PRODUCT_ROADMAP_STATUS_HISTORY_20260712_TO_20260917.md)及[交接歷史](../09_archive/PRODUCT_ROADMAP_HANDOFF_HISTORY_20260914_TO_20260921.md)；不可從歷史段落推定目前 Gate。
> **安全邊界**：Investment Advice 不等於 Broker Execution；本 Roadmap 不授權自動下單、保證獲利、production ML 或自動策略升降級。


---
## 1. Executive Summary

**2027 Q1 上線目標**　以 3/15 首發、3/31 最後期限倒排。首發範圍按每日規則建議、Paper 模擬成交與費後資產、持倉健康及可追溯的拒絕原因規劃。使用者每天可核對建議依據、成交與未成交、扣費後相對等權的表現及持倉變化。未獲認可的策略只顯示研究結果。上線前由 Owner 確認範圍及放行，依[工程里程碑](ROADMAP_6M_ENGINEERING.md#q1-launch)驗收。

**Gate 7 提前準備**　立即開發四天期收集與比較，條件一到就啟動正式 Shadow。ML 在觀察期權重為零，研究結果單列。Gate 5 決議、各天期成熟及正式採用依既有契約審查。若 Q1 僅完成規則與 Paper 上線，Gate 7 按當時實際進展列為待啟動或取證中。

baldr 沒有走錯技術方向；SQLite-first、資料可得日治理、Research Run Registry、Recommendation、Backtest、Evidence、Portfolio 來源追溯與 Workbench 都是可延續的資產。問題在於工程完成度已跑在日常產品價值與投資有效性之前：使用者看得到 readiness、dry-run、scheduler、gate 與 closeout，卻還不能穩定取得「今天研究誰、是否建立部位、配置多少、持倉該加碼／持有／減碼／退出」的結構化答案。

本產品的主要使用方式是手動維護持倉／交易紀錄，由 baldr 依市場資料與可追溯策略證據給出可解釋的策略研究建議，並以經授權的富邦行情提供即時市場觀察。行情授權、帳戶同步及券商執行各自有獨立用途與權限。配置金額與帳戶風險預算不是日常策略建議的必要輸入。手動紀錄可選擇性用於持倉健康與 paper 研究，須標明資料來源與日期。

Post-Refactor 主線改為：

```text
受治理資料
→ 有來源與版本的策略 Recommendation
→ Why / Why Not / Risk / Evidence 與失效條件
→ 使用者手動紀錄與覆盤
→ Forward / Paper Evidence
→ 保留、降權、限制或退休
```

Portfolio sizing／風險預算是以手動紀錄為輸入的可選進階分析，不是核心策略建議流程的前置條件；不得因沒有真實帳戶連線而拒絕顯示有證據支持的策略候選。

產品成功不以功能數量或勝率單點判定，而以「可驗證的決策品質、成本後風險調整表現、重大回撤控制、可解釋的 research-to-live gap，以及能主動淘汰無效訊號」判定。

## 2. 問題定義

### 2.1 使用者每天仍缺少的答案

1. 今天哪些市場狀態與策略值得留意？
2. 哪些股票符合有證據支持的策略條件，哪些應觀望或避免？
3. 為什麼選它、為什麼不選其他股票？依據哪些資料、策略版本及失效條件？
4. 使用者手動記錄的持倉有沒有觸發策略 review／風險提示？
5. Recommendation、Alert 與手動覆盤是否真的有用？
6. 哪些資料、訊號、Profile 與工具應保留、降權、限制或退休？

真實帳戶同步、個人資金配置及券商交易不是此產品的核心問題；沒有手動持倉時仍應能提供獨立於個人帳戶的策略研究建議。

### 2.2 產品資格判讀

以下界線是產品判斷規則，不是目前功能清單；實際接線與 Gate 狀態看 Snapshot 及具名 QA：

- 市場摘要、候選排序與 Workbench read model 不自動構成完整 Advice operating loop。
- Recommendation 入選、Historical replay、OOS、shadow、forward、paper、live 彼此有不同證據用途，不能互相代替。
- Portfolio tracking、研究用 sizing、Paper trade 與正式成交是不同資料身份；不得從畫面相似推論正式 Portfolio Advice 已成立。
- Source candidate、readiness、diagnostics 或 scheduled dry-run 不等於 Accepted Feature、正式資料資格或 production scheduler approval。
- ML package、模型 artifact、訓練結果或可讀 projection 不等於正式推薦已使用模型。

### 2.3 Gap 矩陣

| Gap | 對產品的影響 | 優先處置 | Done Definition |
|---|---|---|---|
| Advice 證據／作者欄位不完整 | 可提供建議但判讀依據或限制資訊不足 | Gate 1 完整度 | 逐列呈現 action、Why、Why Not、Risk、Evidence、資料日期與可成交性；來源缺件可拒絕／降級，作者論點等缺漏保留未知並提示，不得因此隱藏 Advice |
| 手動紀錄上的 Portfolio Coach 尚未成立 | 有手動持倉時尚不能提供經 policy 與 evidence 驗證的配置／再平衡輔助 | 可選 Gate 4：配置政策、sizing、成本後 evidence | 以手動紀錄為明確輸入，建立版本化 risk budget、rebalance bands 與 candidate sizing，使用 paper portfolio 做成本後比較；缺少此能力不阻擋核心策略建議 |
| Evidence operating loop 仍偏 read-only / dry-run | 無法持續驗證與修正 | Gate 2 | 形成 weekly review、action item、append-only evidence、backup/rollback/recovery 的真實節奏 |
| P0 資料未正式接受 | 回測與持倉可信度受限 | Gate 3 | 逐來源核對 available-date、quality、license、missing 與 shadow 證據，記錄接受、限制、拒絕或延後及其可用範圍 |
| Signal / Gate / Alert 未做淘汰決策 | 系統只增不減、噪音累積 | Gate 5 | 有保留／限制／降權／退休決議與 evidence |
| Position Health / Exit 只具局部監控 | 無法以 thesis 管理部位 | Gate 6 | 狀態機、entry thesis、invalidation、time stop、relative deterioration 與 exit evidence 可用 |
| ML 仍在研究與取證準備 | 正式增益及風險證據不足 | Gate 7 | 依 Gate 5 的 baseline 與啟動決議進正式 Shadow 取證。正式影響另須通過校準、漂移與 promotion review |

## 3. 方案取捨與採用決策

| 方案 | 作法 | 優點 | 主要風險 | 決議 |
|---|---|---|---|---|
| A. 繼續功能擴張 | 優先加入更多資料、模型與 Dashboard | 可快速增加表面能力 | 產品問題更分散，未驗證功能持續堆積 | 不採用 |
| B. Evidence-only | 停止產品能力，只累積 evidence | 風險低、治理清楚 | 使用者仍得不到日常建議，無法驗證 Advice 產品 | 不採用 |
| C. Bounded Advice + Evidence Gate | 先建立受限建議契約，與 evidence、Portfolio、Exit 同步演進 | 直接回答每日問題，且每一步有驗收與降級機制 | 需嚴格控制建議語意與 production 邊界 | **採用** |

採用方案 C，但日常核心先交付可重算、可追溯、能拒絕不充分證據的策略建議；Portfolio sizing 是建立在使用者手動紀錄上的選用能力，不要求帳戶連線。正式輸出可用 `RESEARCH`、`AVOID` 或 `NO_NEW_POSITION` 表達限制，不得把排名分數直接寫成下單或個人配置指令。

## 4. 產品北極星

baldr 的核心定位是：

> 一套可以觀察台股市場、依據具名策略篩選候選股票、解釋建議成立與失效條件，並透過使用者手動紀錄持續覆盤策略效果的研究與決策系統。

持倉健康與配置研究可使用手動記錄延伸；它們不要求真實帳戶連線，也不取代核心策略建議。

baldr 可以輸出：

- `RESEARCH`
- `ADD_CANDIDATE`
- `HOLD`
- `REDUCE_CANDIDATE`
- `EXIT_CANDIDATE`
- `AVOID`
- `NO_NEW_POSITION`

這些輸出是有條件、有證據、有風險揭露的 bounded structured advice（有界結構化建議），不是券商委託、保證獲利或自然語言信心。

## 5. 每日必須回答的投資問題

| 決策層 | 每日答案 | 最低證據 |
|---|---|---|
| 市場 | 現在可積極研究、保守研究或不新增部位？ | Regime、Breadth、流動性、資料品質、風險事件 |
| 股票 | 哪些股票為研究／建立部位候選，哪些應避免？ | Recommendation、Why / Why Not、Risk、Evidence tier |
| 手動持倉（可選） | 手動紀錄中的持倉是否觸發策略 review／風險提示？ | 明確手動紀錄、entry thesis、health state、invalidation、relative deterioration |
| Portfolio 配置（可選） | 在明確手動紀錄及風險設定下，如何做研究 sizing？ | 使用者設定的 risk budget、target weights、constraints、execution feasibility；不要求真實帳戶同步 |
| 改善 | 哪些訊號／警示／Profile 有效或應退休？ | Forward、paper、live、OOS、regime 與成本後 evidence |

## 6. Guided Mode 與 Professional Mode

### 6.1 Guided Mode（引導模式／無腦模式）

定位：讓使用者以較少設定取得市場／個股策略 Advice，並可選用個人手動持倉紀錄。Advice 是供使用者判斷與自行記錄的建議，不會自動下單；策略是否 promoted、參數是否鎖定、揭露是否完整，作為版本生命週期限制顯示，不作為 Advice 輸出的資格門檻。

使用者可選：投資週期、風險容忍度、是否接受小型股及低流動性等策略篩選條件。資金規模、持倉與現金不是策略建議的必要欄位；若啟用 sizing，須由使用者明確提供或手動紀錄。

系統負責：市場狀態、Profile 建議、候選篩選、Why / Why Not / Risk、證據、資料日期與來源追溯。可選手動持倉分析另行提供持倉提示；不接券商、不送委託。作者未提供的策略論點、失效條件、持有期間或檢視頻率須明示未知／未提供，不得假稱作者已聲明，也不得以此阻止其他可核驗欄位形成 Advice。

策略建議可使用已保存且可精確追溯的 candidate Profile；其狀態與證據成熟度須在 Advice 中揭露。尚未通過 forward evidence 的實驗結果或 ML shadow output 不得包裝成已驗證結論；仍可顯示有界 Advice 與明確的不確定性。

### 6.2 Professional Mode（專業模式）

允許建立 Candidate Profile、調整 factor / threshold / holding horizon / SLTP / sizing，執行 ablation、robustness、walk-forward、execution realism 與 shadow testing。Professional 是設定與實驗工作流程，不代表其輸出不是 Advice。

實驗 Promotion 流程固定為：

```text
Hypothesis
→ Candidate Profile
→ Train
→ Validation
→ Test
→ Walk-forward
→ Execution Realism
→ Shadow Recommendation
→ Forward Evidence
→ Promotion Review
→ Guided Mode
```

兩種模式共用同一 Recommendation、Portfolio、Evidence 與 Advice Policy 核心；每筆可核驗結果都是 Advice。Promotion 僅標示策略生命週期及驗證成熟度，不改變 Advice 的產品身份；差別只在設定面與實驗工具，不得形成兩套漂移引擎。

## 7. Recommendation Advice Contract

每筆 Advice 至少包含：

| 欄位 | 契約 |
|---|---|
| `stock_code` | 正式股票代碼。 |
| `advice_action` | 七種 bounded action 之一。 |
| `why_reasons` / `why_not_reasons` | 結構化理由 token 與來源。 |
| `risk_reasons` | 市場、個股、資料、流動性、Portfolio 風險。 |
| `confidence_tier` | 產品信心層級；不得等同勝率。 |
| `evidence_tier` | insufficient / directional / forward-reviewed / paper-validated / live-reviewed。 |
| `holding_horizon` | 預期持有期間與 review cadence。 |
| `entry_thesis` | 可驗證的進場假設。 |
| `invalidation_conditions` | 可判定的失效條件。 |
| `market_regime` | 決策當下市場狀態。 |
| `strategy_version` | 鎖定的正式或 candidate 版本。 |
| `liquidity_state` | 成交能力與限制。 |
| `execution_feasibility` | 可成交、受限、不可成交或資料不足。 |
| `data_quality` | OBSERVED / ESTIMATED / DEGRADED / MISSING 與 warnings。 |
| `decision_date` / `data_as_of_date` | 決策與資料截止日。 |

Advice Policy 必須能按逐列資料品質、來源可追溯性、資料時點與可成交性拒絕或降級。缺行情、過期／未來日期、資料降級、來源身份不符或不可成交時，輸出對應限制、`RESEARCH`、`AVOID` 或 `NO_NEW_POSITION`，不得硬湊結論。Promotion、作者契約、參數鎖定及揭露完整度只作為可見的策略限制，不阻擋使用者取得 Advice。Portfolio risk budget 只限制可選的個人化 sizing／配置，不得阻擋帳戶無關的策略 Advice。

## 8. 可選的手動紀錄 Portfolio Advice Contract

此能力僅供使用者明確選用。輸入來自使用者自行維護的手動紀錄與明示風險政策；不連接、同步或推斷真實帳戶，也不要求它先於核心策略建議完成。

每次 Portfolio Advice 至少輸出：

```text
stock_code
advice_action
target_weight_bp
current_weight_bp
weight_gap_bp
confidence_tier
evidence_tier
holding_horizon
entry_thesis
invalidation_conditions
market_regime
strategy_version
liquidity_state
execution_feasibility
risk_reasons
data_quality
review_date
```

### 8.1 Portfolio Risk Budget

必須治理：最大總曝險、現金保留、單股上限、產業／題材上限、高相關股票合計上限、小型股／低流動性上限、目標波動、最大可接受回撤、turnover budget 與交易成本限制。

### 8.2 Position Sizing

按下列順序比較，不假設分數高就應配置更多：

1. Equal Weight：正式 benchmark。
2. Score Weight：需證明 score bucket 單調性。
3. Inverse Volatility：需穩定波動估計。
4. Risk Budgeting：需可靠 covariance / exposure。
5. Confidence-adjusted Weight：需經校準的 confidence，不得使用自然語言信心。

任何候選方法必須在相同 universe、成本、限制與 OOS / forward 期間下相對 Equal Weight 比較。

### 8.3 Rebalance Bands

每個 policy 定義 lower band、target band、upper band、minimum trade threshold、turnover budget 與 cooldown。小幅偏離不觸發交易建議；若成本或流動性使調整不合理，保持 `HOLD`。

## 9. Position Health 與 Exit Engine

### 9.1 狀態機

```text
HEALTHY
→ WATCH
→ REDUCE_CANDIDATE
→ EXIT_CANDIDATE
→ CLOSED
```

狀態可降級或恢復，但每次轉移都必須保存 evidence、原因與 review date。

### 9.2 判斷來源

1. Hard Risk：停牌、交易限制、重大資料或風控事件。
2. Entry Thesis Invalidated：原始假設明確失效。
3. Relative Deterioration：相對 benchmark / industry / concept 惡化。
4. Time Stop：超過預期 horizon 且 thesis 未實現。
5. Portfolio-level Rebalance：集中度、相關性、risk budget 或現金政策要求。
6. Data Quality Degradation：關鍵資料失真或來源中斷。
7. Trading Restriction：處置、分盤、全額交割、漲跌停鎖死等。

固定停損、RSI 或 TotalScore 下降只能作輸入之一，不能單獨定義完整 Exit。

## 10. Evidence 與持續改善閉環

```mermaid
flowchart LR
    Advice["Recommendation / Portfolio / Exit Advice"] --> Outcome["Forward / Paper / Live Outcome"]
    Outcome --> Review["Weekly Review / Attribution"]
    Review --> Decision{"保留、限制、降權或退休？"}
    Decision -->|保留| Registry["Champion Registry"]
    Decision -->|限制或降權| Policy["Advice Policy / Profile Boundary"]
    Decision -->|退休| Retire["Feature / Signal / Profile Retirement"]
    Registry --> Advice
    Policy --> Advice
```

Evidence 分層：

- Historical replay：研究與缺口診斷，不計 forward gate。
- OOS / walk-forward：研究可信度，不等同實盤。
- Shadow recommendation：不影響正式建議。
- Forward evidence：真實決策日後 outcome。
- Paper Portfolio：納入配置、成本與 execution feasibility。
- Live review：需實際成交、override 與 decision journal 才能成立。

### 10.1 Product maturity boundaries

> 2026-09-14 至 09-21 的具體工程觀測、驗收結果與當時 next 已移至[歷史交接紀錄](../09_archive/PRODUCT_ROADMAP_HANDOFF_HISTORY_20260914_TO_20260921.md)；它們不控制目前狀態或工程優先序。

- V5 的唯讀日常決策體驗可與 V4 formal evidence 累積並行；唯讀 UX 交付不會滿足 V4.0 投資有效性成熟度 Gate。
- V6 的 contract、population baseline、歷史回放與離線研究設計可先行；效果宣稱與 user-level 採用仍須真實 user decision／outcome evidence，並與 population baseline、sample、calibration、negative evidence、drift 及 rollback 一起判讀。V6 不授權自動調倉或下單。

## 11. Data Source Roadmap

### 11.1 共通資料契約

每個來源必須登錄：Decision use case、official / licensed / `research_candidate` 狀態、expected fields、historical availability、`as_of_date`、`available_date`、source version、data quality、rate limit、license note、missing policy、look-ahead risk、ingestion stage，以及是否允許進 `ScoringEngine` / Portfolio Advice。

所有新來源一律依序：

```text
Diagnostics → Shadow Layer → Evidence Review → Accepted Feature → Formal Decision Layer
```

### 11.2 優先序

日常研究的新保存来源采用[每日版本快照與小時可用性契約](../03_data/DAILY_SOURCE_SNAPSHOT_CONTRACT.md)：來源／用途一次接受、成功批次每日自動驗證，對應版本官方時間與批次完成時間取不提前的台北小時。缺官方小時採具名成功批次依據；缺完整歷史 PIT 不永久阻擋首次保存後已驗證的指定研究用途。歷史版本、單位／完整性、forward／paper 自然成熟及 formal downstream eligibility 仍各自履行。本次補完先依功能需要取得法人、營收、財報／前期及注意／處置公告；下表的長期 P0 登錄不擴張成信用／TDCC 全市場全歷史回補。

| Priority | 來源 | 主要用途 | 初始資格 | 正式接受 Gate |
|---|---|---|---|---|
| P0 | Corporate Action：除權息、減資、分割、面額變更 | 價格、回測、持倉可信度 | official / licensed / candidate | PIT timeline、調整政策、raw/adjusted 可追溯 |
| P0 | 停牌復牌、處置、分盤、全額交割、漲跌停鎖死 | execution / Why Not / Position Health | official / candidate | 日期區間、missing fail-closed、replay/paper 驗證 |
| P0 | 三大法人 | 市場／籌碼 diagnostics | `research_candidate` | available-date、授權、coverage、非單日買超解讀 |
| P0 | 信用交易 | 槓桿／擁擠／斷頭風險 | `research_candidate` | PIT、缺失政策、risk-only shadow evidence |
| P0 | TDCC / 集保分散 | 持股結構與集中度 | `research_candidate` | 週頻可得日、歷史版本、coverage |
| P0 | PIT 月營收與季度財報公告日 | 基本面 Look-ahead bias（未來函數）防禦 | 部分 baseline、正式 PIT 仍候選 | 官方／授權公告日、修訂政策、quality |
| P1 | Concept Basket / 題材籃子 | 產業外輪動與 exposure | candidate | 成分版本、effective / available date |
| P1 | ETF 持股與指數成分調整 | 被動資金與 exposure | candidate | 官方／授權成分歷史與公告日 |
| P1 | 借券／證券出借 | short / squeeze risk | candidate | 欄位、coverage、available-date policy |
| P1 | 重大訊息、法說會、股利事件 | thesis / event risk | candidate | 官方事件 id、時間戳、文本／結構化品質 |
| P1 | 市場波動與衍生品風險 | Portfolio risk budget | candidate | 穩定歷史與決策日可得性 |
| P2 | 新聞 NLP、公告／法說文字模型 | 事件分類與摘要 | `research_candidate` | governed corpus、label、baseline、OOS |
| P2 | 分析師預估、替代資料 | research features | licensed candidate | license、PIT snapshot、survivorship gate |
| P2 | ML ranking / DL temporal features | challenger features | shadow only | Rule baseline 可判讀、drift/rollback 完整 |

在通過 Accepted Feature Gate 前，所有新資料皆不得進 `ScoringEngine` 或正式 Portfolio Advice。

## 12. ML、DL 與金融模型導入順序

### 12.1 模型選型矩陣

| Technique | Use Case | Required Data | Baseline | Validation | Main Risk | Earliest Phase |
|---|---|---|---|---|---|---|
| Cross-sectional ranking | 同日候選排序 | PIT factor snapshot、固定 universe | 現行 rule score / equal bucket | OOS monotonicity、Precision@K | universe leakage | Gate 5 |
| Quantile portfolio | 分組驗證排名能力 | ranking + forward returns | Equal Weight | bucket monotonicity、cost-adjusted excess | turnover / crowding | Gate 5 |
| Factor attribution | 解釋績效來源 | factor snapshot、holdings、returns | component ablation | OOS / regime attribution | multicollinearity | Gate 5 |
| Regime-conditioned policy | 風險與策略適用範圍 | stable regime labels | static policy | purged walk-forward | regime instability | Gate 5 |
| Robustness matrix | 判斷參數脆弱性 | frozen experiment registry | single config | neighborhood stability | search overfit | Gate 5 |
| Bayesian / bootstrap uncertainty | confidence interval | adequate independent samples | point estimate | resampling / calibration | dependence ignored | Gate 5 |
| Change-point / decay detection | 訊號退化 | long forward evidence history | rolling threshold | delayed OOS confirmation | false alarms | Gate 5-6 |
| Equal Weight | Portfolio benchmark | eligible candidates | N/A | OOS / forward / paper | concentration | Gate 4 |
| Inverse Volatility | 降低高波動曝險 | stable volatility | Equal Weight | cost / drawdown / turnover | volatility regime shift | Gate 4 |
| Risk Parity / Risk Budgeting | 分配風險 | covariance / exposure | Inverse Volatility | stress / OOS | estimation error | Gate 4+ |
| Covariance shrinkage | 穩定 covariance | 足夠同步歷史 | sample covariance | OOS risk forecast | structural break | Gate 4+ |
| Hierarchical Risk Parity | 相關群組配置 | reliable correlations | Equal / inverse vol | OOS / stability | cluster instability | Gate 4+ |
| Maximum diversification | 提升分散 | vol + covariance | Equal Weight | OOS diversification ratio | unstable covariance | Gate 4+ |
| Constrained mean-variance | 有限制最佳化 | reliable expected returns + covariance | Equal Weight | nested OOS | return estimate error | 延後；V3+ |
| CVaR optimization | 尾端風險配置 | 足夠尾端情境 | risk budgeting | scenario / OOS CVaR | sample scarcity | 延後；V3+ |
| Scenario stress testing | 測試集中與流動性 | holdings、exposure、scenario | static limits | historical + hypothetical | false precision | Gate 4 |
| Exposure / factor risk model | 管理共同風險 | factor exposures | sector caps | OOS exposure stability | factor misspecification | Gate 4+ |
| Gradient Boosting | ranking / downside challenger | governed feature / label registry | rule score | purged walk-forward、calibration | overfit / drift | Gate 7 |
| Learning-to-rank | 同日相對排序 | query groups by decision date | rule ranking | NDCG、Precision@K、OOS | leakage / unstable labels | Gate 7 |
| Meta-labeling | 過濾 rule signal | rule signals + outcomes | unfiltered rule signals | precision / recall / cost | selection bias | Gate 7 |
| Probability calibration | 信心校準 | OOS probabilities / labels | raw score buckets | Brier / reliability | non-stationarity | Gate 7 |
| Positive excess classification | benchmark-relative outcome | PIT features + excess labels | rule score | AUC + calibration + utility | class imbalance | Gate 7 |
| Downside-risk prediction | 避免重大不利變動 | MAE / drawdown labels | rule risk gates | tail recall / calibration | rare events | Gate 7 |
| Drift / anomaly detection | 資料與模型監控 | feature / label / score history | static thresholds | false-alert review | alert fatigue | Gate 7 |
| DL NLP | 公告、法說、新聞分類／摘要 | governed text corpus | rules / classical NLP | OOS task metrics + citation audit | hallucination / cost | P2 shadow |
| DL temporal embedding | 多來源時序 representation | 大量穩定樣本 | boosting / linear baseline | purged walk-forward | opaque overfit | 長期 shadow |

Expected Return 不可靠時，不得過早使用 unconstrained mean-variance；DL 不作目前核心推薦引擎。

### 12.2 ML Governance

必須具備 Feature Registry、Label Registry、Dataset Fingerprint、Purged / Embargo Split、Model Registry、Calibration Report、Feature Importance、Drift Monitor、Shadow Prediction Storage、Champion / Challenger、Promotion Gate 與 Rollback。

正式推薦與 Portfolio Advice 的 ML 影響各依具名用途獨立通過 promotion 與 rollback 審查，核准前正式 ML 權重為零。研究與正式 Shadow 只產出各自的證據，禁止改寫 Strategy Lifecycle、正式排程、正式參數及交易。

Owner 已選擇以 prospective-only 的受治理模擬持倉建立後續 Formal clock：它固定 `real_money=false`、`broker_execution=false`，只計 clock 啟動後真實經過的交易日，不能把既有測試持倉、research ledger、replay 或 `2014–2026` Direct／OOC 回填成 Formal。歷史資料繼續服務研究與比較；既有 model 只能作 frozen research-trained challenger，training cutoff、model、calibration 與 evaluation policy 必須在 activation 前凍結，同一 clock 不得以已消費的 Formal OOS 日期重訓。Prospective PIT 仍須來源、授權、publication／available time 與 canonical hash lineage。詳細工程順序由 [Prospective Formal Simulated Portfolio Execution Plan](../06_qa/PROSPECTIVE_FORMAL_SIMULATED_PORTFOLIO_EXECUTION_PLAN_2026_08_14.md) 管理；此選擇不降低 calibration、class coverage、shadow maturity、promotion authority 或 rollback 門檻。

### 12.3 候選實驗：異質工作流競技場與動態路由（Candidate Specification）

競技場用同一輸入／輸出契約、巢狀 walk-forward、OOF cross-fitting 與分盤勢記分板，研究動態路由與模型混用的效益。隔離的離線比較及前瞻收據依研究資格管理。可把來源缺口、Paper 結算方法、規則基線假說及風險衡量帶入 Gate 3–6 的設計。產品基線、訊號裁決與 Gate 7 正式取證，分別依其工程條件及合格證據審查。[競技場研究規格](../01_architecture/RESEARCH_ML_WORKFLOW_ROUTING_ARENA_SPECIFICATION.md) · [Gate 7 取證條件](ROADMAP_6M_ENGINEERING.md#11-gate-7ml-shadow-layer條件式)

### 12.4 ML 輔助選股與持倉判讀（2026-12-14 納入）

以降低本機 SSD 讀寫和驗證額外判讀價值為兩個可分別驗收的目標。依[競技場盤點](../06_qa/ML_ARENA_INVENTORY_20261214.md)先修復特徵與建立固定對照，再推進 [Colab CLI 持續訓練與研究介面](ROADMAP_6M_ENGINEERING.md#ml-research-delivery)。研究開發可和 Gate 2–6 並行，保留日常資料更新與 Paper 取證優先序。

研究工程的五項交付與復工條件見 [ML P0 執行路線（待審）](ML_P0_EXECUTION_PLAN.md)。

| 研究交付 | 使用者能回答的問題 | 驗收邊界 |
|---|---|---|
| 選股 | 同一候選池中，ML 與規則在哪些股票意見不同？ | 並列相對排名、天期、分歧、資料覆蓋及模型版本。下檔風險須有獨立標籤與校準，未具備時顯示不可用。維持規則排序與原名單。 |
| 持倉 | 既有部位的風險或相對表現是否轉弱？ | 依具名部位對齊 5／20／60 交易日，並列續抱、同池替換與成本後比較。標示缺值、成熟度與原 thesis 的規則證據，模型不能改寫 thesis 或觸發出場。 |
| 配置研究 | 加入 ML 後，扣除換手成本的風險與效用是否改善？ | 只做獨立 Paper 比較，保留原權重、現金與風控約束。選股通過不授予配置權。 |

研究介面需清楚區隔於正式 Advice。資料過期、資格不符或模型不可用時保留規則結果並顯示原因。正式採用依 Gate 5、Gate 7 與各用途核准程序。

## 13. 輔助工具 Roadmap

| 工具 | 產品目的 | 最早 Gate | 邊界 |
|---|---|---|---|
| Data Source Control Center | 顯示 freshness、coverage、schema、version、available-date、missing、quarantine、retry、downstream eligibility | Gate 3 | 不自動接受新 feature |
| Experiment Manager | 保存 hypothesis、metric、benchmark、success/failure、split、search budget、horizon、execution、fingerprint | Gate 5 | 不自動找最佳參數並 promotion |
| Portfolio Policy Builder | 管理 risk budget、caps、cash、bands、turnover、Add/Reduce/Exit rules | Gate 4 | policy 變更需版本化與 review |
| Trade Import & Decision Journal | Broker CSV、paper portfolio、fill、partial fill、override、reason、execution gap、notes | Gate 4-6 | 不串自動下單 API |
| Scenario & Stress Lab | 快跌、跳空跌停、流動性消失、輪動失敗、相關股同跌、單股事件、集中、source outage | Gate 4 | 情境不是預測 |
| AI Research Copilot | 摘要建議、解釋 Portfolio、研究問題、Profile 比較、weekly review、evidence gap | Gate 2+ | 只讀受治理資料；不重算核心、不改策略、不下單 |

## 14. 歷史執行草案

原 30／60／90 日時程已由 6M Roadmap 承接；僅供歷史追溯，見[狀態歷史](../09_archive/PRODUCT_ROADMAP_STATUS_HISTORY_20260712_TO_20260917.md)。目前交付順序只看 [ROADMAP_6M_ENGINEERING.md](ROADMAP_6M_ENGINEERING.md)。

## 15. 六個月產品 Gate

此表維護產品問題、能力、產品證據與安全邊界。各 Gate 的工程交付、測試、依賴及 Exit Criteria 見 [6M Engineering Roadmap](ROADMAP_6M_ENGINEERING.md)。Month 1–6 是依賴排序。Gate 7 正式 Shadow 取證依 Gate 5 決議及具名用途的前置條件啟動。V2.1 以後的成熟度依 [長期版本路線圖](VERSION_ROADMAP_V2_1_TO_V4_0.md) 判讀。

| Gate | 產品問題與能力 | 產品證據／退出條件 | 產品邊界 | 工程規格 |
|---|---|---|---|---|
| 0 | 現有行為能否安全延續？建立可回滾的穩定底座。 | 受保護契約沒有未解釋差異。 | 不藉 closeout 同時擴功能或宣稱投資有效。 | [6M Gate 0](ROADMAP_6M_ENGINEERING.md#4-gate-0safe-refactor-closeout) |
| 1 | 今天研究誰、能否新增部位、配置多少？建立 Guided／Professional 共核的 Advice 契約。 | 建議完整、可拒絕、可解釋、可追溯，並可進 read-only／paper dry-run。 | 不下單、不以分數直接當成買進建議。 | [6M Gate 1](ROADMAP_6M_ENGINEERING.md#5-gate-1daily-usable-advice-product) |
| 2 | 建議與警示能否持續比較與改善？建立人工 review 及 append-only evidence loop。 | 真實 review period、操作日 evidence、備份與 recovery 可重複。 | Replay 不代替 forward；不自動改策略或交易。 | [6M Gate 2](ROADMAP_6M_ENGINEERING.md#6-gate-2real-evidence-operating-loop) |
| 3 | 決策是否使用當時可得、可授權的 P0 資料？ | 每個來源逐一接受、限制、拒絕或延後，且保留證據。 | Candidate 未接受前不進 formal decision layer。 | [6M Gate 3](ROADMAP_6M_ENGINEERING.md#7-gate-3p0-data-integration) |
| 4 | 資金如何在風險、流動性與成本限制下配置？先備好共用 Policy 與 Paper 證據，再按手動持倉需求延伸 Portfolio Coach。 | Paper outcome 與 Equal Weight 同條件比較。完整 Coach 另驗 target／current／gap 與可成交性。 | Paper 採有交易限制及成本的模擬成交，broker execution 關閉。 | [6M Gate 4](ROADMAP_6M_ENGINEERING.md#8-gate-4portfolio-coach-v1) |
| 5 | 哪些 signal、gate、alert 或 Profile 有可重複的貢獻？建立 ablation 與 pruning 決議。 | 有樣本、OOS／forward／paper 對照，結果可為 retain、restrict、downweight、retire 或 inconclusive。 | 不以單次最佳參數或 dashboard 判定有效。 | [6M Gate 5](ROADMAP_6M_ENGINEERING.md#9-gate-5signal-effectiveness-pruning) |
| 6 | 持倉何時維持、加碼、減碼或退出？建立 thesis-based Health／Exit。 | State transition、reason 與 outcome 可解釋、可追溯、可人工覆核。 | 不自動平倉，不以單一停損或分數定義完整 Exit。 | [6M Gate 6](ROADMAP_6M_ENGINEERING.md#10-gate-6position-health-exit-engine-v1) |
| 7 | ML 是否能在可判讀 rule baseline 上提供增益？依 Gate 5 決議進正式 challenger Shadow 取證。 | 具名用途有合格的 prospective 證據、purged OOS、校準、淨效用、drift 與 rollback。 | 研究候選及 readiness 各依原資格保存。正式影響另須獨立核准。 | [條件式 6M Gate 7](ROADMAP_6M_ENGINEERING.md#11-gate-7ml-shadow-layer條件式) |

## 16. 投資有效性指標與產品決策

### 16.1 Recommendation 層

| 指標 | 影響的產品決策 |
|---|---|
| Forward return | 判斷候選是否具方向性觀察價值。 |
| Benchmark excess return | 決定 Recommendation 是否優於被動市場暴露。 |
| Industry / concept excess return | 區分選股能力與產業／題材 Beta。 |
| MAE / MFE | 設計 risk、holding horizon、entry / exit policy。 |
| Hit rate / Payoff ratio | 決定策略是否依賴高勝率或高賠率。 |
| Score bucket monotonicity | 決定 TotalScore 能否用於 ranking / sizing。 |
| Precision at K | 決定第一屏候選數與 top-K policy。 |
| Regime stability | 決定 Profile 適用範圍與 `NO_NEW_POSITION`。 |
| Liquidity-adjusted performance | 決定低流動性限制與容量。 |
| Execution feasibility | 決定 Advice 是否降級為 `RESEARCH` / `AVOID`。 |

### 16.2 Portfolio 層

| 指標 | 影響的產品決策 |
|---|---|
| Cost-adjusted / excess return | 決定 sizing 方法是否優於 Equal Weight。 |
| Sharpe / Sortino | 決定風險調整後配置政策。 |
| Maximum drawdown / duration | 決定總曝險、現金與 rebalance policy。 |
| CVaR | 決定尾端風險 budget 與 stress Gate。 |
| Turnover | 決定 minimum trade、band 與 cooldown。 |
| Cash utilization | 決定現金保留與 sizing 可行性。 |
| Concentration / diversification | 決定單股、產業、題材與 correlation cap。 |
| Exposure stability | 決定 Portfolio policy 是否過度跳動。 |
| Paper / Live vs Research Gap | 決定模型是否可 promotion 或需降級。 |

### 16.3 Alert / Exit 層

| 指標 | 影響的產品決策 |
|---|---|
| Alert lead time | 決定警示是否足以提前行動。 |
| Alert 後 MAE | 決定 risk severity 與 escalation。 |
| False-positive / false-negative rate | 決定保留、降權或退休 alert。 |
| Avoided loss / opportunity loss | 比較風控收益與過早退出成本。 |
| Early exit rate / exit 後續表現 | 調整 time stop、invalidation 與 exit policy。 |
| Add / Reduce 後續結果 | 驗證部位調整建議。 |

### 16.4 Model 層

| 指標 | 影響的產品決策 |
|---|---|
| Ranking quality | 是否採用 challenger ranking。 |
| Calibration | confidence tier 與 confidence-adjusted sizing 是否可用。 |
| Stability / regime performance | 模型適用範圍與 fallback。 |
| Feature / label drift | 是否停止模型、重訓或降級。 |
| OOS decay | 是否進入 watch / demote review。 |
| Research-to-live degradation | 是否可 promotion 或需 rollback。 |

### 16.5 回測與實驗評估標準指標

為避免不同實驗各自挑選指標或被重疊視窗、右尾極端值誤導，所有策略回測與投資實驗（於動態流動性池、已還原權息、去重疊或每日等權重投組淨值口徑下）**必須並列呈現並以以下核心指標作為 Go / No-Go 判斷依據**：

| 指標 | 定義與口徑 | 判讀用途與門檻參考 |
|---|---|---|
| **扣費淨超額報酬與 Information Ratio（IR）** | 扣除證交稅（0.30%）、手續費與滑價後，投組年化淨報酬相對同期間基準（如 TAIEX 或同母體等權）之年化超額 ÷ 追蹤誤差（`std(日超額) × √252`） | 確認策略不是靠市場多頭 Beta 撐起報酬；`IR >= 0.5` 始具顯著選股優勢，`>= 1.0` 屬優秀；`IR <= 0` 不得宣稱有效 |
| **Sortino Ratio 與 Calmar Ratio** | Sortino = 年化淨報酬 ÷ 下行標準差；Calmar = 年化淨報酬 ÷ `\|MDD\|` | 相較純 Sharpe，更能反映承擔實際下跌波動與最大回撤所換取的報酬效率 |
| **MDD 與最長水下天數（Max Underwater Days）** | 投組淨值曲線之最大歷史回撤百分比，以及連續未創淨值新高之最大交易日數 | 檢視實務持有期間可承受之帳面最大虧損與「熬過幾個月／幾年不創新高」的資金時間成本 |
| **單筆交易淨期望值（扣費與滑價後）** | 去重疊後每筆獨立交易扣除稅、手續費與滑價之算術平均淨報酬 | 確認單筆平均獲利空間足以覆蓋實際滑價與極端市況執行誤差 |
| **中位數報酬與盈虧比（Profit Factor）** | 去重疊交易之單筆淨報酬中位數，與 `總獲利 ÷ \|總虧損\|`；並輔以移除前 1～2 大貢獻個股之敏感度測試 | 區分策略是穩定收割（多數交易賺錢），還是過度依賴少數右尾飆股（平均正、中位數負） |
| **多空分期表現（牛市／熊市／盤整）** | 依市場狀態（如 `TAIEX > MA60` 且 20 日漲幅 ≥ 3% 為牛市、`TAIEX <= MA60` 為熊市、其餘為盤整）分別統計筆數、淨平均、中位數、相對基準超額與 Profit Factor | 確認策略不是在單邊多頭年賺飽，一進入空頭或轉弱震盪期即全數吐回 |

> 實驗口徑防線：任何事件層統計必須先做**同股持有期去重疊**（同一檔標的在持有窗未結束前不重複計入樣本），或直接建立**固定槽位／等權重每日再平衡投組淨值曲線**；未納入交易成本與除權息調整的結果只能標示為探索診斷，不能作為策略有效結論。

## 17. 長期成功指標

1. Advice 完整率：每筆正式建議具理由、反對理由、風險、資料品質、evidence、權重與失效條件。
2. 可拒絕率健康：系統能在不適合時輸出 `NO_NEW_POSITION`，而非每日硬湊股票。
3. Portfolio 成本後穩定性：相對 Equal Weight 與合理 benchmark 可比較。
4. 重大回撤與 CVaR 在已聲明 risk budget 內。
5. Alert / Exit 有可量化 lead time 與 avoided-loss / opportunity-loss 取捨。
6. Research-to-paper/live gap 可解釋、可追蹤、可改善。
7. 無效 signal、gate、feature、Profile 可被降權或退休。
8. ML challenger 無增益時能被拒絕，不因模型複雜度取得特權。

## 18. 明確非目標

- 保證獲利或持續提高勝率。
- 預測明日收盤價的黑箱。
- AI 報明牌。
- 高頻交易與逐筆撮合平台。
- 自動下單、券商帳戶控制或自動平倉。
- 用單一分數取代風險、Portfolio 與 Evidence。
- 用 dashboard、scheduler 或 ML 工程完成度宣告 V4.0。

## 19. 現在應停止做的事情

1. 停止沒有產品問題與 Evidence Gate 的功能擴張。
2. Gate 0 完成後停止無止盡安全重構，回到產品主線。
3. 停止把 dry-run、read-only、candidate、replay、readiness 寫成正式完成。
4. 停止把新資料直接塞進 `ScoringEngine`。
5. 停止只找最佳參數；必須先做 robustness、ablation 與 OOS。
6. 停止只加 signal / alert；每個能力都要有 pruning / retirement 路徑。
7. 停止用自然語言信心代替統計校準。

## 20. 文件責任與導航

各文件的權威邊界與同步要求由 [DOC_COVERAGE_MAP](DOC_COVERAGE_MAP.md) 集中維護；閱讀路線由 [DEVELOPMENT_ROADMAP](DEVELOPMENT_ROADMAP.md) 導覽，文件位置以 [DOCUMENTATION_INDEX](DOCUMENTATION_INDEX.md) 查找。本文件只維護 Post-Refactor 產品方向、投資問題、能力演進與產品 Gate；目前進度看 [PROJECT_SNAPSHOT](PROJECT_SNAPSHOT.md)，工程交付與 Exit Criteria 看 [ROADMAP_6M_ENGINEERING](ROADMAP_6M_ENGINEERING.md)。

已完成行為不變重構的執行與 rollback companion 保存在[歷史報告](../09_archive/SAFE_REFACTORING_MASTER_REPORT_2026_07_12.md)，只供追溯，不作目前工程計畫或狀態依據。

## 21. Owner Decisions and Remaining External Dependencies

2026-10-24，Owner 明確授權總負責者以可回退的保守預設解除既有產品選擇阻塞。選定方向如下；未取得相應資料或驗收證據時仍 fail-closed，政策決定不等於 Gate 接受：

1. **Guided Mode 預設風險**：預設採保守級別，沿用現行 `AdvicePolicyConfig` 控制值：現金保留至少 2,000 bp、最多 8 檔、單檔上限 1,500 bp。它們是產品預設上限／底線，不代表已知使用者帳戶餘額或個人風險承受度；現金、持倉與風險預算未由同一可信 snapshot 核實時，Advice 必須拒絕配置並顯示缺件。
2. **手動交易紀錄／Paper CSV**：使用者手動維護持倉與交易紀錄；Paper 成交可使用既有 `paper-trade-import.v1` 完整 fill 欄位與可核對別名，預覽檢查檔案 hash 及全部列，明確確認後才 append 到 Paper Trade Ledger。券商原生 CSV adapter 不在目前產品範圍內；不連接真實帳戶／券商 API，也不送委託。
3. **Gate 2 evidence write-mode scheduler**：不以日期自動啟用。須先滿足至少 3 個真實 weekly review period、3 個真實操作日 evidence record，完成 backup／restore 與 disable-first recovery rehearsal，再以明確 approval artifact 啟用；在此之前保持 disabled／dry-run。
4. **P0 資料來源成本**：先採可取得且可核驗的官方來源。未接受來源只進 diagnostics／shadow，不能進 formal decision layer；不採購付費資料。若官方來源留下 Gate 缺口，先列出欄位、覆蓋與報價，再另作具體預算決策。
5. **ML 正式影響**：Gate 5 判定可啟動並滿足 Gate 7 前置條件後，具名 challenger 方可開始正式 Shadow 取證。正式排序或配置影響另須完整 promotion 證據、rollback 與獨立 approval artifact。隔離競技場收據沿各自的研究契約保存。

其餘未明示事項仍採保守 fail-closed。以上決策可供工程按順序推進，不代替來源授權、PIT／品質證據、成熟樣本或正式排程收據。

---

## 更新記錄
> 日期化產品 Roadmap 更新記錄已移至[歸檔](../09_archive/PRODUCT_ROADMAP_STATUS_HISTORY_20260712_TO_20260917.md)；目前狀態以 [PROJECT_SNAPSHOT.md](PROJECT_SNAPSHOT.md) 為準.
