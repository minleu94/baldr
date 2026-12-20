# Gate 7 ML Shadow Engineering

12/18 新增 [H20 隔離 adapter](../../scripts/capture_gate7_hgb.py)，盤前只讀既有 split proof，決策時重驗 strict 與受控三路來源，依 activation 版本停止。既有 fixture-only CLI 限制不變。操作、真實來源缺口與回滾見 [W13](GATE7_W13_DELIVERY.md)。

## Gate 7 執行計畫（2026-12-17）

依[工程 Roadmap §9–11](../00_core/ROADMAP_6M_ENGINEERING.md#9-gate-5signal-effectiveness-pruning)驗收。[交接清單](GATE_7_ASTRA_HANDOFF.md)逐項記錄結果與恢復事件。資源衝突依 W02、W01、W07、W05、W04、W03 排序。營運、模型與資料可並行，Gate 2 真實營運優先。當前授權排除正式 clock、排程、上傳、訓練、正式庫寫入及產品影響。

## 防空轉與恢復規則

1. 先列待回答的問題與可接受證據。首輪查權威清冊與原件，次輪改查 producer、替代來源或反證。連續兩輪無增量即停，禁止換關鍵字重掃。每批記新增列、完成產物、修復、解除依賴或排除路線。重讀相同內容不計進展。
2. 純搜尋時間上限按問題累計。單檔 10 分鐘，模型與收據、欄位來源或外部錯誤各 30 分鐘，單一歷史 PIT 或權利 45 分鐘，契約依賴 60 分鐘。時間或輪次先到即收斂，已得反證立即停止。有效開發與驗證另計。
3. 記錄已查位置、版本與結果，區分確認不存在、尚未建立、無權存取、未能驗證、尚未成熟。列明受影響用途、替代方案、負責人和重啟證據。hash 不保證模型存在，不追查已確認沒有的個人舊快照。
4. 依事件標記 WAIT_NATURAL_DAY、WAIT_WEEKLY_REVIEW、WAIT_EXTERNAL、WAIT_OWNER。停止輪詢，切換獨立工作。有新收據、版本、權利或決議才恢復。外部同因連續兩個自然執行日失敗即審來源與依賴，不追加同類重試或放寬安全判定。
5. 缺欄只隔離依賴它的股票日與回看窗口。先驗最小價量路徑，身分、版本、可得時鐘、事件、交易限制、成本與未解退出仍必查。保留完整分母及曝險。禁止事後選樣、補零或回填正式日。
6. 負結果、不可恢復或 inconclusive 可結束本輪調查。缺件的 Task 或 Gate 維持未通過。Owner 決策集中交付，不能以等待為由擴大授權。

### 各階段的交付與停止點

| 階段 | 驗收及邊界 |
|---|---|
| 啟動前 | W02／03 核 Gate 2 真實 cadence，W04 核具名來源，W05 依 Gate 4 共用 Paper／EW 成果完成 Gate 5 決議。W01 核可載入模型與 parity。W07 做來源唯讀查核與隔離 producer 驗證。PFS-06 的 [deferred staging](../../data_module/prospective_capture_readiness.py#L103) 僅限未啟動，零 credit，不能代替 strict。 |
| 啟動 | Gate 5 明確 yes、具名 Rule 與實體 challenger、cutoff、政策、輸入與 producer 合格後，另依授權核 PFS-07 或對應用途契約。保留完整準備日及未來共同交易日。不得要求此時已有未來 outcomes。 |
| 自然累積 | 先不可變保存當日決策與 lineage，成熟後追加綁定原決策的 outcome。驗同日唯一、T-1、實際交易日距離及未解狀態。拒絕提前成熟、重覆、回播、改寫和合成。fixture-only 入口不能給正式 credit。 |
| 審查 | PFS-08 各 H5／10／20／60 至少 20 筆成熟且雙類別，另須 20 真實日。再做 PFS-09／10 與成本後比較、purged OOS、校準、drift、rollback。選股或 H120 另核具名門檻，正式影響另批。 |

## 取證範圍與研究收據

### Gate 2～6 依賴與可先派工項

| Gate | 阻擋正式取證的條件 | 目前可並行與驗收原件 |
|---|---|---|
| 2 | 經 Gate 5 間接依賴真實 evidence cadence。按 Gate 2 原門檻核日運行、週覆盤、同日綁定及復原證據 | QA／Execution 繼續讀回自然終態與跨週原件。12/17 Evidence exit 2 是阻塞證據。模型冷載與隔離驗證可先做 |
| 3 | 具名用途採用的特徵、母體、交易限制、事件及標籤，須具備相應的 PIT 版本、來源及權利。依實際所用資料逐項驗收 | Data Audit 先驗價量、可交易性與退出來源。法人、信用及其他未採用欄位繼續隔離查核 |
| 4 | 經 Gate 5 依賴共用 Policy、同池 Equal Weight、可重現 Paper outcomes、成交與成本。配置用途另需符合自身的因果 Ledger 契約 | Quant／QA 已核同池目標權重與開盤觀察。共同行情、成交與淨值待證。完整 Portfolio Coach 可依持倉需求另行驗收 |
| 5 | **直接硬前置**。明確 yes、已凍結產品 Rule baseline 及可重驗的規則去留證據。現況 inconclusive | Quant 可先鎖 Experiment Contract，並補 scheduled Rule 的原始輸入及可比較的 OOS／forward／Paper。Manual Rule 同日重播已驗，仍待決議 |
| 6 | 單純排序可並行。有採用 thesis、Exit 或部位風險狀態的用途，須先取得所用欄位、交易時鐘及狀態轉換的合格證據 | 先核新 Paper 部位的進場身分與事件。既有六筆舊列依契約保留降級處理 |

[Gate 2～7 契約](../00_core/ROADMAP_6M_ENGINEERING.md#6-gate-2real-evidence-operating-loop) · [當前收據與阻塞](GATE7_W13_DELIVERY.md)

研究 Shadow 的 A0 Paper、V2、V27 與離線對照各保留原候選資格。產品 Gate 7 取證由 Gate 5 的 `yes`、凍結的產品 Rule baseline、具名用途的合格輸入及已啟動的 prospective-only clock 共同成立。此後符合對應契約的成熟觀察才計入 Gate 7。PFS-08 的 20 個真實 Shadow 交易日與各 horizon 至少 20 筆成熟觀察、class coverage 等條件沿該契約驗證。正式排序或配置影響另須 promotion／rollback 與獨立核准。[六個月工程 Roadmap](../00_core/ROADMAP_6M_ENGINEERING.md#11-gate-7ml-shadow-layer條件式)

2026-12-09 的 V2／V27 `20261209T132001.496657Z_a022cef1` 收據為 `completed`、`candidate_only=true`、`formal_pit=false`、`promotion_eligible=false`。本機原件 `output/tasks/arena-shadow-forward-20261122/logs/2026-12-09/<run_id>/run_receipt.json` 的 SHA-256 為 `b6e1ff71788764edd26ace1e2a8c81093b65012d0d347dd4d49715e9cd2aea41`。同日 V27 `runs/v27_hgb/2026-12-09/decision.json` 顯示訓練／推論對齊後的 `feature_transform.profile=stage2_midrank_non_market_raw_market_v1`。比較該調整前後時，按 profile 分列模型收據。影響仍限於研究。正式現況見 [Snapshot 工作清單](../00_core/PROJECT_SNAPSHOT.md#current-gate-worklist)。

> **2026-08-30 歷史檢查點**：當時 Gate 7 仍是 shadow-only；strict validator 以
> cutoff=`2026-08-28T00:00:00+08:00` 重驗且完整 manifest scan 的
> Formal inputs=`0/3`，`formal_oos_allowed=false`、production alpha=`0`、broker／promotion
> disabled。2026-07-30 的「Production Co-pilot／V4.0 覆寫」是當日 engineering freeze 的
> 歷史命名，只表示管線與 fail-closed lane 可日常檢查，不授予正式 OOS 或 V4 product
> closeout。以上是該次驗證結果，不代表目前狀態；目前狀態以
> [Project Snapshot](../00_core/PROJECT_SNAPSHOT.md) 為準，近期收據由
> [QA 主題地圖](README.md) 導覽。
>
> **歷史 engineering overlay（2026-07-30）**：Gate 7 當時由「價格／技術 shadow challenger」擴充為「全欄位配置型 Production Co-pilot」。該詞只表示資料、訓練、推論、shadow sidecar 與 promotion/rollback lane 的工程入口可執行；不表示已有非零配置權重。截至該次 freeze，reference v2 與逐 horizon metrics artifact 已存在，但 machine gate 仍缺正式 OOS、實際因果投組 replay 及 20 個真實成熟 shadow days，因此 ECE／Brier／PSI 為 `null / NOT EVALUATED`，並輸出 `alpha=0`、`formal_oos_allowed=false`。下方原 shadow 文件保留作歷史底座。

> **Prospective-only 決議（2026-08-14）**：Owner 已確認現有 Portfolio 是測試資料，沒有可追溯的歷史 Formal transitions／Rule snapshots；後續依 [Prospective Formal Simulated Portfolio Execution Plan](PROSPECTIVE_FORMAL_SIMULATED_PORTFOLIO_EXECUTION_PLAN_2026_08_14.md) 建立從未來交易日起算、`real_money=false`／`broker_execution=false` 的正式模擬持倉 clock。既有 model 只能作 frozen research-trained challenger；model／training cutoff／calibration／evaluation identities 必須在 activation 前凍結，同一 clock 禁止以已消費的 Formal OOS period 重訓。此決議不回填 `2014–2026`、不讓新契約靜默通過舊 full-history v1 Gate，也不改變 calibration、20 日、class coverage、promotion authority、alpha 0 或 broker disabled 邊界。

## 2026-07-30 release_v4 全欄位配置工程架構（歷史命名）

資料治理先為每個 SQLite `table.column` 與 file-backed source field 登錄 source、dtype、unit/scale、event/announced/available/first-seen/effective/revision、missing/staleness/quality/license/hash。正式 dataset 契約只允許 `formal_backfill` 與已完成來源／授權驗證的 `first_seen_only`；本次 freeze 的 disposition summary 為 `formal_backfill=52`、`first_seen_only=0`、`research_shadow=32`，shadow 特徵獨立發布。identifier、leakage、blocked provenance 與 unreviewed 全部 fail closed，Wildcard 不得自動進模型。

Feature packs：

1. `price_liquidity_technical`
2. `market_sector_cross_section`
3. `fundamental_growth_quality`
4. `valuation`
5. `flow_chip`
6. `corporate_microstructure`
7. `rule_portfolio_health`
8. `data_quality`

`core_long_history` 保留十年以上正式長歷史；`all_field_enriched` 使用欄位聯集與 missing masks，不因短歷史來源截短；`research_shadow_all_fields` 永遠不進正式 fit。年度 shard 是 deterministic gzip JSONL，不新增 Parquet dependency；SQLite 固定 `mode=ro/query_only`。

### 全種類 Research Challenger（與 Formal 永久隔離）

為避免「沒有正式來源接受」被誤解成「欄位完全沒有進模型」，另設 `research_shadow_challenger_all_fields`。`scripts/build_ml_research_shadow_union.py` 讀取已發布的 `all_field_enriched`、`research_shadow_all_fields` 與正式配置 training manifest；沿用正式列的 T-1 features、causal portfolio state、Teacher targets、horizon labels 與 purge/embargo folds，再按相同 `symbol + decision_at` 追加 `available_at <= decision_at` 的 Shadow feature。所有欄位均有明確 observed／missing／stale／quality-blocked mask；current snapshot 只能從可證明的 `first_seen_at` 往後使用，不能用事件期末日倒灌。

專用訓練入口是 `scripts/train_ml_research_shadow_challenger.py`。union publication 與訓練 manifest 固定：

- `dataset_id=research_shadow_challenger_all_fields`
- `research_only=true`
- `formal_oos_allowed=false`
- `production_alpha_bp=0`
- `promotion_eligible=false`
- `formal_consumer_compatible=false`

Research 訓練 manifest 使用 `allocation-research-training-manifest-v1`，正式 daily orchestrator 只接受正式 training schema 與 `all_field_enriched` identity，因此不能誤載這個 artifact。這條 lane 可以回答 feature-family 增量研究問題，但不能提供 Formal OOS credit、20 日 shadow credit、非零 alpha、Recommendation／Portfolio mutation 或 broker action。

最終 research publication 使用 22,093 筆 official-event post-policy 配置列、2014–2026 年度 shards、150 個顯式 features／8 packs與 4 個 expanding folds。官方事件 manifest hash=`sha256:c6dfdb60a09292452e4fcaa53bc07a7939e7869419ed8d80ce416a9f350dcf17`；`corporate_microstructure` 僅使用 publication-time 可證明且 `result_only=false` 的停復牌／交易限制事件，44,186／88,372 個 feature values observed、coverage=`5,000 bp`，其餘維持 explicit missing。除權息／減資等 result-only 事件不會反推成當時已知。

`research-ledger-769c4d1d3f829df5c7f7c044` 以 T-1 價格 prefix 與前一日 state 遞迴 Rule／Risk Budget／Inverse Volatility baseline；2,533 個決策日中 2,493 日為非現金 state，累積 792 次 add、754 次 reduce，未讀同日 Advice，也未把 Teacher target 餵回 state。其 manifest hash=`sha256:5035af12d40163fb9ddbeeec0539244b39daa20118fedfc841de5e091b73f8cc`、ledger chain hash=`sha256:6aa57a1087bfbfe1e1d018dd6484219c4471468c7510be9db03adb12f150bc6e`。

Final A/B 兩次獨立訓練的 model、audit、manifest bytes 均相同：model hash=`sha256:dd512d6d32d853db151e971e816d514cd81c6b1cbf143289fc719ae41009a705`、audit file hash=`sha256:8a95519bd0f20b2cfabe119f0b91d3a160262f9f02b307ab13d114f370b6eefa`、training manifest file hash=`sha256:ae511983a486317bd8c412934f280ed09e6df0aa3278e9d8ab1183d5d8337d19`、replay hash=`sha256:b7dce1751da79b2269228f6c16b93615a309b3b6b4d173087de3e08392b9764a`。完成 1,137,664 筆 base OOF 與 12,984 筆 meta OOF；family weights 為 `corporate_microstructure=123`、`data_quality=2,893`、`flow_chip=123`、`fundamental_growth_quality=0`、`market_sector_cross_section=2,118`、`price_liquidity_technical=1,771`、`rule_portfolio_health=2,972`、`valuation=0 bp`，嚴格合計 10,000 bp。全資料都沒有 observed 值的 fundamental／valuation pack 權重自動為 0，不以 missing pattern 假造訊號。Canonical research artifact 位於 `ml_research_shadow_challenger_causal_official_events_a`；B 只保留 deterministic 證據。這仍是 research-only 權重學習，不是 Formal OOS、投資有效性或 Promotion 證據；有效 production alpha 仍為 `0`。

歷史產業歸屬只能透過 `pit-sector-membership-sidecar-v1` 進入 assembler：每列必須明確為 `status=accepted`，並帶非空 `source_id`、`license_id` 與合法 `source_hash`；sidecar manifest 必須通過 row count、canonical rows hash 與 canonical manifest hash 重算。`research_shadow`／`rejected`／`unknown`、缺欄、hash tamper、training cutoff 後才 first-seen 的 mapping，以及現行 `companies.csv` 當期快照一律 fail closed，不得倒灌為歷史產業歸屬。

## 模型與 Teacher

- 訓練器輸出 schema 固定為 `allocation-model-artifact-v2`。每個 pack／5、10、20、60 日 horizon／Ridge-Logistic 或 HistGradientBoosting expert 均有 9 個 head：`expected_excess_return_bp`、`expected_sector_excess_return_bp`、`downside_probability_bp`、`predicted_mae_bp`、`predicted_mfe_bp`、`predicted_realized_volatility_bp`、`predicted_max_drawdown_bp`、`predicted_tail_loss_bp`、`fill_feasibility_probability_bp`。
- 每個 expert 送入 Meta Allocator 的固定向量為 19 維：9 個 head、1 個 benchmark `rank_bp`、9 個逐 head missing masks。Artifact base payload 保存 `regression_models`、`classification_models`、`head_fit_row_ids` 與 `head_missing_reasons`；例如缺 PIT-safe 產業 benchmark label 時，sector head 必須是 `model=None` 加明確 reason/mask，不得以 0 假裝已觀測。
- imputer、normalizer 與 calibration 只 fit train fold；HGB 保留 NaN/missing masks。Meta Allocator 只看 base expert 的 OOF prediction。
- Teacher 以 100 bp 格點先滿足硬限制，再比較 20 日成本後 benchmark excess；10 bp 同分依 CVaR、MDD、turnover、集中度排序。
- Paper ledger 按 T-1 因果逐日遞推；未來結果只作 supervised label。驗證至少四個 decision-date expanding folds、purge 60 trading days、embargo 5 days。
- 正式 holdout 只可由 freeze 後第一個交易日開始；已看過的歷史期間不得改名 Formal OOS。

公開 contract 為 `PITFeatureValue`、`PortfolioMLDatasetRow`、`AllocationTargets`、`MLAllocationSignalRow`、`MLAllocationProposal`、`AllocationWeightContract` 與 `PortfolioAllocationResultV2`。公開／持久化／金融決策全部使用 int bp、縮放整數、股數或 `Decimal`；float 只存在 sklearn 邊界。

### 真實模型證據狀態

目前 canonical official-event post-policy training 涵蓋 11 symbols、22,093 rows 與 4 個 expanding outer folds，並產生 426,624 筆 base OOF predictions、12,984 筆 meta OOF predictions。這證明 `allocation-model-artifact-v2` 的 training／OOF／Meta 管線實際執行完成，不等於 Formal OOS lane 已評估。正式 compact model artifact hash 為 `sha256:92668aa574967990fa560aef8a48e595296eb22f3fef2a4264cff08210d78b6d`，replay hash 為 `sha256:ba0eb2456569d55d5981d97b612f109818c4acc01881e07ca9d1d6bf2042092d`。

| Promotion 證據 | 本次 freeze 狀態 |
|---|---|
| Calibration ECE／calibrated Brier | `NOT EVALUATED` |
| PSI drift | `NOT EVALUATED` |
| 四個以上 Formal OOS folds／成本後勝 Rule fold 數 | `NOT EVALUATED`（engineering training 的 4 folds 不是此項 promotion 結論） |
| Block-bootstrap 95% 超額報酬下界 | `NOT EVALUATED` |
| core／enriched／feasible-fill coverage | `NOT EVALUATED` |
| MDD／CVaR／weekly turnover | `NOT EVALUATED` |
| 20 個真實 shadow trading days | `NOT EVALUATED` |

`allocation-model-artifact-v2`、head masks、OOF 隔離與上述 bounded actual training 是工程／訓練管線證據，不是表內投資或 promotion 指標。沒有一組完整、可信 custody 下的正式證據前，Formal ECE／Brier、PSI 與 alpha OOS lane comparison 均維持 `NOT EVALUATED`，`formal_oos_allowed=false`、有效 alpha 為 0。

### Formal replay semantic gate

OOS replay producer／consumer 已能從 hash-bound execution ledger 逐日重算現金、持股、買賣成本、turnover、隔夜報酬、closing value 與 state chain；缺決策日、持倉股票缺實際 bar、價格或 lineage tamper 都會 fail closed。這只證明帳務 replay 可重算，不自動證明該持倉是當時正式部署語意的輸出。

目前每份完成的 engineering replay 都明確保存：

- `formal_semantic_validation.schema_version=allocation-oos-semantic-verification.v1`
- `formal_semantic_validation.verifier_id=allocation-oos-semantic-verifier-v1`
- `formal_semantic_validation.verified=false`
- `promotion_eligible_input=false`

其 blockers 固定揭露尚未由獨立 verifier 完成的四件事：官方交易日曆 custody、production Rule Champion replay、完整六頭 Meta OOF 投影，以及 promotion consumer 對 retro raw derivation 的獨立重算。Promotion Builder 還會重驗 Meta OOF artifact 的六個 target fields、shape／dtype／byte count 與 fold identities，且有效 Meta OOF folds 少於 4 個即拒絕。Cash-only 訓練 portfolio state 不得在 replay 階段事後重建成非現金狀態；舊資料若缺這項語意證據只能重訓，不能靠 sidecar 升格。

Daily Shadow observation 仍可 append 與 idempotent 重跑，但目前因正式 Rule weight snapshot 及 sector／thesis／health context custody 不完整，保存 `promotion_day_credit_allowed=false`；彙總器只計算明確為 true 的 observation/outcome。這避免以 current holdings 冒充 Rule baseline，或用成功執行的工程 observation 灌滿 20 日門檻。

## Rule/ML 混合與硬風控

每個 symbol 與 cash 使用：

```text
numerator = (10000 - alpha) * rule_weight_bp + alpha * ml_weight_bp
```

先整數商，再用 largest remainder 配完剩餘 bp；同餘數按股票代碼排序。混合後依序投影 Health/Exit、cash `>=2000 bp`、最多 8 檔、單檔 `<=1500 bp`、產業 `<=3000 bp`、買量 `<=T-1 20日中位量 5%`、weekly turnover `<=2000 bp`、band `300 bp`、minimum trade `200 bp`、cooldown 5 日、整張 1,000 股與買/賣成本 25/55 bp。不可行時依 `all_field_enriched → core_long_history → Rule/Risk Budget/Inverse Volatility → 100% cash` fail closed。

`CausalPortfolioState` 是可執行配置前置條件，不是可選提示。它必須由 T-1 Paper ledger 建立，包含嚴格早於 decision date 的 `as_of_date`、總和 10,000 bp 的 `AllocationWeightContract`、完整且 canonical sort 的現有持倉 symbol universe，以及內容 hash。Portfolio consumer 會逐檔比對 context `current_weight_bp`、state weight 與 cash；缺 state、漏掉既有持倉、日期不嚴格在前、cash／context 不一致或 10,000 bp 不守恆時，仍可產生唯讀 target 診斷，但 `executable_weights=null` 且 Advice 固定 `NO_NEW_POSITION`。

## Promotion 與每日 runner

`scripts/build_ml_revalidation_runbook.py --trigger production_promotion` 產生 12-step runbook。正式每日鏈固定為 05:17 `run_ml_promotion_evidence_pipeline.py`（unsigned evidence）→ 05:18 `run_ml_promotion_authority.py`（DPAPI-protected independent authorization）→ 05:20 `run_daily_ml_allocation_orchestration.py`（四 lane inference／consumer revalidation）。Builder 不簽章、Authority 不訓練模型、Co-pilot 不接受人工作業環境變數繞過固定 custody。

### 凍結 Promotion Reference 與每日 Evidence Collector

`scripts/build_ml_allocation_promotion_reference.py` 會從 hash-bound frozen training dataset 與 model 產生 versioned calibration／PSI reference。2026-07-30 canonical reference v2 使用 22,093 rows、62 features／3 formal families，reference hash=`sha256:8ee81ae9c5691c6e10d95f14eac293b2ecd121a53877f0d0de73e20b514dd5b0`、file hash=`sha256:d02ab09f8cfa19449b7524d4ca12139a9e27e55b2f4d78f70cbc1be15821800f`，並綁定 model `92668a…`、dataset identity `f7ed2f…`、promotion policy `b19636…` 與 outcome contract `sha256:95172f7d8678fd6ecde83c1c166b56878b0d3b769750290acb5b0b3753c96a11`。Reference 分別保存 5／10／20／60 日 calibrated／uncalibrated downside probability baseline、逐 feature frozen bins 與 family coverage bins；current observation 不能回寫或取代 frozen reference，hash／schema／custody 任一不符即 fail closed。

Daily orchestrator 以 strict T-1 post-freeze rows、當日 proposal 與同一 frozen model 建立 promotion observation；每列分別保存 5／10／20／60 日 calibrated／uncalibrated downside probability 與 current feature/family distribution。Outcome 只採每檔下一可交易 OPEN 至第 h 個 session CLOSE、同區間 TAIEX，並扣買入 25 bp／賣出 55 bp；價格列、availability、revision、calendar 與公司行動 publication 均納入 hash，缺一即 fail closed。四條 `0 / 2000 / 3500 / 5000 bp` lane、Paper ledger current state、風控投影結果及完整 Why／Why Not Advice 另存於 `shadow_evidence_collector` 的 append-only SQLite／immutable JSON。相同 decision date + custody 為 idempotent；custody 修訂會 append 新 revision，但成熟日數與 outcome denominator 只取每個 decision date 的最新 revision，不會因重跑灌水。

2026-07-31 canonical run 在 reference v2 下重驗後，最新 observation revision=7；reference metrics hash=`sha256:607adf7b48f4210809ee2f31d355d3adfef56027cb0d7d6322db3fd02dda750d`、shadow evidence hash=`sha256:82332fb24eb62dcf2018e8d940d9f7e4faa21dd83a5e9bd48990dbd2d6d36669`。Latest observation 明確為 `promotion_day_credit_allowed=false`，fully matured outcome=0；5／10／20／60 日可計入 promotion 的天數各為 `0/20`。

成熟後 evaluator 才逐 horizon 使用 post-decision actual downside 計算 ECE、calibrated Brier、uncalibrated Brier、feature PSI 與 family PSI。任一 horizon 未滿 20 個唯一成熟交易日時，這些 metrics 固定為 `null / NOT EVALUATED`，reference 狀態仍為 `ready`，blocker 格式為 `matured_shadow_days_insufficient:h<horizon>:<n>/20`；不能用 0 冒充指標。20 日後仍須和 PIT、兩次獨立 formal OOS replay、lane 成本後比較、drawdown/CVaR、coverage、turnover 等其餘 machine gates 一起通過，才可能選出非零 alpha。

非零 alpha 的 consumer 驗證必須同時通過：

1. 05:18 Authority 由 Windows user-scope DPAPI secret 載入 issuer key，05:20 consumer 只讀固定 authority pointer；trusted custody roots 與 `custody_id` 必須符合固定 release policy。顯式部署 trust 設定只可縮小或替換受信任邊界，不能注入 promotion artifact 或繞過 fixed pointer。
2. authorization 簽章、artifact hash、registry revision id/hash 與 decision window；`issued_at` 不得晚於 decision，`frozen_at` 不得晚於 issuance 或 decision，有效窗不得超過 verifier 上限。
3. evidence、model artifact、dataset manifest、OOF bundle、shadow evidence 與 registry revision 實體檔都位於可信 root，路徑互異，且重新計算的 SHA-256 與 authorization/evidence identity 完全一致。
4. `AllocationPromotionEvaluator` 重新計算後選出的 lane 必須等於 request alpha；request 的非零 `alpha_bp` 本身不具授權力。缺少 decision/model/dataset context 的低階 blend API 永遠回 Rule-only。
5. Authorization 的 model／dataset 必須與當次真正執行 inference 的 release 完全相同；其他模型即使取得完整 evidence 也不能授權目前 proposal。

可正常解析但缺件，或簽章、路徑、時效、freeze、registry、identity、policy、實體 hash、threshold 任一驗證不通過時，runner 安全完成為 `passed_rule_only`，有效 alpha 原子回退 0。若部署端信任設定本身格式錯誤或 custody root 無效，task 可明確失敗，但仍不得產生非零 alpha、portfolio mutation 或 broker action。禁止手動設定 `formal_oos_allowed` 或繞過 consumer re-verification。

> **2026-07-30 歷史 engineering snapshot**：當時稱 Production Co-pilot 的資料、訓練器、推論、四 lane、unsigned builder、DPAPI Authority、consumer custody 與 rollback 工程路徑可日常執行；canonical 11-symbol official-event training 已完成 22,093 rows／4 folds／426,624 base OOF／12,984 meta OOF。這是 Rule／ML shadow engineering 能力，不是 current production maturity。Current truth 固定回到本文件頂部：Formal inputs=`0/3`、Formal ECE／PSI／OOS lane=`NOT EVALUATED`、`formal_oos_allowed=false`、alpha 0、promotion／broker disabled。

2026-08-14 以現有 test fixtures 完成 formal downstream wiring 回歸：OOS replay／promotion pipeline `30 passed`、promotion evidence/reference/validation `53 passed`、copilot／portfolio consumer `31 passed`。三項正式 custody 到位後，正式執行順序固定為 `build_allocation_oos_replay_inputs()`、primary／verification identical result hash，再進入 promotion evidence；測試 fixture 不會被發布為正式 evidence。

> **Agent 接手導覽**：工程切片與驗證證據見 [Pure Engineering Closeout](GATE_2_TO_7_PURE_ENGINEERING_CLOSEOUT_2026_07_12.md)；待辦狀態以 [External Validation Register](GATE_2_TO_7_EXTERNAL_VALIDATION_REGISTER.md) 為準；append-only 更新方式見 [Engineering Control Center](GATE_2_TO_7_ENGINEERING_CONTROL_CENTER.md)。

Gate 7 使用隔離的 `ml_module/` 建立結構化傳統 ML challenger。此工程不取代 rule-generated signals、不修改推薦 threshold、不接 production scheduler、不產生交易建議，也不具有 production eligibility。

## Frozen dataset manifest

每個訓練資料集必須先建立 immutable manifest，記錄 dataset id、決策日期範圍、row count、feature/label schema、source versions、content hash 與 manifest hash。所有 feature 與 label 欄位都必須具有 available-date contract。Manifest registry 採 append-only；相同 dataset id 不可覆寫。

## Available-date boundary

Feature 必須滿足 `feature.available_date <= row.decision_date`。Label 可以在決策日之後成熟，但訓練時必須是 `ready` 且 `label.available_date <= training_as_of`。Future decision rows、future features、pending labels 與 cutoff 後才可得的 labels 全部隔離並保留 diagnostics。

價格標籤的 `available_date` 應涵蓋產生該標籤時實際使用的所有價格列。股票整段 horizon 路徑與 benchmark 完整性路徑的每列都必須不晚於 `training_as_of`，超時即不輸出該 label row；sector benchmark 端點超時則 sector excess 標為缺值，只有端點皆合格並實際用於計算時，才把其時鐘納入 `available_date`。該欄位取所有實際使用數值列的記錄可得時間最大值。缺價契約若有明確可得時間，只有 cutoff 前已可得的契約能影響該次樣本；時鐘未知時 fail closed。這項程式限制不驗證來源時鐘是否為真實歷史發布時間，也不提供按 cutoff 選取價格修訂版本的能力；未完成這兩項證據前，不得將結果視為歷史 PIT 合格標籤。

## Purged walk-forward

模型驗證使用 expanding walk-forward，不使用 random shuffle/K-fold。每個 fold 的 train decision dates 早於 test，且 train label end 不得跨入 test start；test blocks 之間保留明確 embargo。Fold 生成對未來資料保持 prefix invariance。

## Boosted challengers

第一組完整 challenger 使用 scikit-learn histogram gradient boosting：regressor 同時提供 future return bp prediction 與 ranking score，classifier 提供 downside probability。訓練要求 feature shape 一致、有限值、至少十列及 downside 兩類樣本。Bundle 固定 `shadow_only=true`、`production_eligible=false`；float 僅存在 `ml_module` 模型邊界。

## Probability calibration

Downside probability 使用 isotonic calibration，且 calibration input 必須來自至少兩個 walk-forward out-of-fold blocks。校準拒絕樣本不足、單一 label class、非有限值或超出 0..1 的 raw probability。Calibrator 固定 shadow-only，不提供 production eligibility。

既有 OOC run 可用 `scripts/audit_existing_ooc_calibration.py --training-manifest <training-manifest> --output <shadow-audit.json>` 做完整 artifact hash 重驗與 cross-fitted calibration 重算；此命令為唯讀診斷，不改寫 training manifest、不寫入正式 SQLite，也不建立 promotion-compatible pointer。`quality_pass` 或 calibration 通過不會單獨解除 formal OOS、alpha 或 broker gate。

2026-08-14 起 audit report 的每個 calibration horizon 另保存 `horizon_trading_days`（5／10／20／60），不再依賴陣列順序判讀 ECE／Brier；此為觀測契約修正，不改變 calibration 數值、training artifact 或 promotion gate。

2026-08-15 的 PFS-05 另建立 `prospective-formal-inference-calibration-policy.v1` 與 shadow audit：正式 inference calibration 必須並列 `identity`／`isotonic_integer_bp`，每個 target fold 只能使用完整 prior validation folds，5／10／20／60 日採 conservative max，ECE 門檻固定 `500 bp`，且 `rebalance_worthwhile` 必須自然具備 class 0／1。policy hash 綁定 clock／model／dataset identity；isotonic 若 ECE／Brier 不優於 identity、任何 horizon 缺 class coverage 或 only class 0，audit 維持 blocked，不可事後改選 method、attach calibrator、產生非零 alpha 或解除 Formal Gate。

2026-08-15 的 PFS-06 capture-only readiness 只驗證 clock-bound policy、prospective ledger wrapper、Rule history 與 PIT sidecar 的完整 custody；即使三項均 ready，readiness 仍固定 `capture_only=true`、`heavy_rebuild_launch_allowed=false`，不會自動呼叫 Direct/OOC。未經 PFS-07 owner activation 與未來交易日選定，不設定正式 Windows paths、不計 elapsed day、不產生 Formal OOS 或 promotion credit。

2026-08-15 的 PFS-07 activation contract 將 PFS-06 readiness hash、candidate／feature／training cutoff、calibration／evaluation／universe／source／seed identities 與三個 controlled path 的 file hash 綁成 create-only manifest；只接受 owner activation timestamp 已發生、activation trading day 仍在未來、controlled store id 與 secret-store configured flag 已就緒的 schedule。低 CPU daily start record 只固定蒐證順序與 zero-credit flags，仍不設定 Windows paths、不讀 HMAC secret、不啟動 watcher／Direct／OOC；下一個 Gate 是 PFS-08 的真實 elapsed trading days 與 matured outcomes。

2026-08-15 的 PFS-08 shadow maturity gate 只接受 activation 後的 complete observation 與已成熟 integer-bp outcomes，重新驗證 T-1 input、clock／activation／source lineage hashes、unique sorted capture dates 與 no-replay／no-backfill flags。至少 20 個 shadow days、每個 5／10／20／60 horizon 至少 20 個 matured observations 且 `rebalance_worthwhile` 雙類別自然覆蓋後，才回報 `maturity_gate_ready_shadow_only`；這仍不授權 Formal OOS、promotion、alpha 或 broker，下一步才是 PFS-09 frozen-candidate replay／calibration／PSI。

單日 observation 的受控入口為 `scripts/capture_prospective_shadow_observation.py --fixture-only`；它只組合 activation-bound producer hashes、T-1 與 caller 已提供的 matured outcome rows，沿用同一 PFS-08 validator 並 create-only 寫出，不能用來回填 2014–2026 或補足缺失日期。

2026-08-15 的 PFS-09 frozen-candidate OOS evidence 只綁定外部完成的 primary／verification replay、inference calibration audit 與 integer-bp PSI report；兩次 replay 的 identity／result hash 必須一致，且 fit／retrain／post-outcome method selection 全為 false。缺件、identity mismatch 或 quality failure 都只留下 blockers；即使 package `ready_for_formal_review`，仍固定 `formal_oos_allowed=false`、alpha=`0`、promotion=`false`，下一步才是 PFS-10 review authority。

2026-08-15 的 PFS-10 promotion review package 只聚合 machine gates 與 owner-review metadata；10 個 machine gates 全 true 時最多回報 `ready_for_owner_review`，仍固定 owner authorization false、`promotion_eligible=false`、`formal_oos_allowed=false`、alpha=`0`、broker disabled。程式面 PFS-01～PFS-10 已完成，執行面不會自行選 activation date、設定正式 path 或啟動 watcher，等待 owner 的受控 prospective decision。

Execution handoff 另由 `scripts/inspect_prospective_activation_environment.py` 唯讀檢查
Windows user/system registry：目前三個 formal path 都 missing；controlled store／HMAC
configured flag 只以布林值回報，secret 不會出現在 stdout、JSON、repo、command line 或
log。未來 paths 尚未全部存在前，不能執行 activation CLI，也不能把既有 research／
fixture artifacts 放入 formal path。Owner 設定 paths 後，
`scripts/inspect_prospective_capture_readiness.py --controlled-environment` 可用明確
opt-in 把同一 controlled reader 的三條路徑交給 PFS-06 schema／hash／T-1／lineage
驗證；這個命令仍只做 capture-only preflight，不寫環境、不讀 HMAC secret、不啟動
watcher／Direct／OOC，任何 missing／invalid 都維持 formal OOS blocked。PFS-07
activation CLI 也支援 `--fixture-only --controlled-environment`，只取非秘密 store
identity 與 HMAC configured flag，並把 path/file hash 再交給 immutable activation
validator；它不自行選日期、不建立歷史 credit，也不啟動 ML。

2026-08-14 起 `maintain_ml_direct_v3_refresh_chain.py --watch-formal-inputs` 會在 polling
時重新讀取 Windows 使用者／系統環境的受控 formal path、PIT sector path、Rule HMAC key
與 store id，補足
長駐 process 的啟動時 environment snapshot 限制。刷新只存在目前 process memory，變數 value
不會寫入檔案、command line、status 或 log；移除 watcher 自己採用的 registry value 會清除
該 process 內的 adopted value，並維持 schema／hash／cutoff／HMAC／formal gate 的原有
fail-closed 驗證。此為 custody handoff observability／runtime contract，未放寬任何 promotion、
alpha 或 broker 條件。

獨立 readiness inspector 也共用這個受控 Windows environment handoff：它可接收 watcher 啟動後才出現的 owner deposit，但只更新當前 read-only process memory，仍不會寫入 artifact、source DB 或任何 secret-bearing status。

2026-08-14 另完成既有 OOC calibration 的唯讀 scope split：984 個 base OOF experts 分成
492 個 `ridge_logistic` 與 492 個 `hist_gradient_boosting` 後，兩組在 5／10／20／60 日
horizon 仍全部 `quality_pass=false`；combined 最大 ECE=`2,627 bp`，ridge 最大
ECE=`2,668 bp`，HGB 最大 ECE=`2,683 bp`，均高於 `500 bp`。因此高 ECE 不是單純由
跨模型混合造成的 indexing／reporting 假象；calibration 仍是 shadow diagnostic，
不放寬 threshold，也不把未 attached 的 calibrator 當成 production evidence。

## Model and prediction registries

Model registry append-only 保存 model/dataset id、feature list、artifact path/hash、calibration id 與固定 `shadow_candidate` lifecycle。Prediction registry append-only 保存 symbol、decision/available date、return/ranking/downside outputs；future-available 或非有限值會被拒絕。兩者皆無 production action eligibility。

## Drift and champion comparison

Feature drift 使用 frozen baseline quantile bins 計算 PSI，分成 stable、moderate 與 major drift；任何狀態都不會自動 retrain。Champion comparison 強制使用同一組 unique matured samples，比較 Precision@K、challenger return MAE 與 downside Brier；結果只提供 direction review，`auto_promotion_allowed=false`。

## Rollback and promotion review

`scripts/build_ml_promotion_review.py` 產生非套用型 review package。需要最低 shadow days、可審查 comparison、無 major drift、calibration passed、rollback artifact 與 verification artifacts；否則 `defer`。最高狀態只有 `eligible_for_human_review`，固定 `apply_promotion=false`、`auto_promotion_allowed=false`、`production_scheduler_allowed=false`。

## Static shadow boundary

`scripts/check_ml_shadow_boundary.py` 以 AST 檢查 production packages 不得 import `ml_module`，`ml_module` 不得 import Advice/Decision/Portfolio/UI/runtime/backtest 路徑，且不得把 production/promotion/trading flags 設為 true。違反時 CLI exit 1。
