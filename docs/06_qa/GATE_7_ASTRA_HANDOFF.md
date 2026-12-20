# Baldr Gate 7 重新規劃交接

12/18 收尾增量見 [W13 啟動卡與隔離 QA](GATE7_W13_DELIVERY.md)。後文為歷史基準，承接先讀 execution_state `output/tasks/gate7-closure-20261218/execution_state.json`。正式三個檔案缺失、Gate 5 未決，禁止以重播補日。

本文件整理截至 2026-12-16 對話與工作樹的證據，供 Astra 規劃使用。交接時 HEAD 為 `6b6e7ed11`，P0 狀態及 manifest 有未提交內容。請在同一 checkout 先讀回實際檔案。舊對話中的執行目標已由使用者清除。

| 範圍 | 已有文件與界線 |
|---|---|
| 研究 P0 | [執行計畫](../00_core/ML_P0_EXECUTION_PLAN.md)正式列出 Task 01–05、資料救援和真實模型比較。[狀態](ML_P0_EXECUTION_STATUS.md)及 [manifest](ML_P0_MANIFEST.json)索引現有成果與收據。 |
| 研究 P1 | P0 計畫明列跨 runtime 快取、自動排程、UI 與持倉左尾 Model C 等後續方向。產品採用及 Gate 簽核另依各自契約。 |
| P2 | [產品 Roadmap](../00_core/PRODUCT_ROADMAP_POST_REFACTOR.md)記錄資料與模型的 P2 優先項，例如 NLP、替代資料與 ML/DL challenger。這次核對未找到與研究 P0 對等的整合版 P1／P2 執行與驗收計畫。重排時標明既有決議和新提案，避免混用兩套 P0/P1/P2 命名。 |
| 產品 Gate 7 | 以[工程 Roadmap](../00_core/ROADMAP_6M_ENGINEERING.md)和 [Gate 7 取證契約](GATE_7_ML_SHADOW_ENGINEERING.md)為準。另讀[現況](../00_core/PROJECT_SNAPSHOT.md)及 [Gate 2–7 稽核](GATE_2_TO_7_STATUS_AUDIT_20261208.md)，以最新具日期收據驗證。 |

### 研究重排與授權

| 優先序 | 已核准或已列入既有計畫 | 本輪建議與開始條件 |
|---|---|---|
| P0 | Task 01～05 原驗收、價量與欄位分層比較、具名 horizons，以及 12/16 單一探索外折的限定例外 | 先重用 Rule／A0／EW 與可冷載模型，並行做逐次登錄、資格母體、退出、來源權利。比較批次先 H20，再 H5／H60／H120 與 H20+H60；訓練等輸入合格與另批執行授權 |
| P1 | 原計畫已將 Model C、跨 runtime 快取、UI、自動排程及正式推薦等列為後續範圍 | 建議延後快取、UI 與排程。左尾 Model C 等合格部位身分、可靠 downside／exit 標籤及用途契約，再單獨送審 |
| P2 | 產品 Roadmap 有 NLP、替代資料與 ML／DL shadow 候選 | 建議延後到價量基線已能提供同池費後比較，且新特徵有獨立假設、授權及對照。此排序是提案，相關 P2 工作仍待具名立項 |

H20 優先是研究資源排序。Gate 7 的排序、下檔風險或配置用途仍依各自契約和 Gate 5 決議選定。 [P0 原驗收與限定例外](../00_core/ML_P0_EXECUTION_PLAN.md) · [W13 派工](GATE7_W13_DELIVERY.md)

- Task 01 實驗治理已核對固定歷史報告 148 次 fit。全入口逐次登錄與 DSR 試驗家族仍未完成，current-restated 登錄修改因舊模型程式雜湊相容性已撤回。[登錄核對](ML_P0_REGISTRY_AUDIT_20261216.md)
- Task 02–04 有歷史候選覆蓋、17 日信用缺口同池重建與五年價量／法人／信用候選。正式證券身分、來源版本和 PIT、V27 實際建構路徑修復、公司行動與退出結算仍待驗收。17 日結果不外推為全年合格覆蓋。
- Task 05 保有歷史 Colab V27、多天期結果與合成接線測試，尚無新版合格 H20 外折。已同意的探索例外允許有限事後資料與價格情境，仍須證明輸入可外傳。使用者已登入 Colab CLI，重查時優先核對實際資料來源與用途，避免再次要求登入或尋找不存在的個人舊快照。[競技場清冊](ML_ARENA_INVENTORY_20261214.md) · [探索例外](ML_P0_EXPLORATORY_DECISION_20261216.md)
- 前向已有 12/16 官方候選收集收據。正式 Gate 7 取證須核對 Gate 5 明確 yes、凍結 Rule baseline／challenger、具名用途合格輸入及 prospective-only clock。PFS-08 有 20 個真實 Shadow 交易日與各 horizon 成熟觀察等要求，應逐用途驗證適用範圍與成熟尾端。觀測介面、正式取證、晉級與正式順位／配置影響需各有驗收。
- 短線 H5／H20、中長線 H60／H120 與 H20+H60 秩融合已列入 P0。H180／240／360 先沿用舊研究。只有新增有效獨立樣本或明確決策需要時才排重跑。

| P0 研究用途 | 已驗可重用 | 優先重驗與阻塞 |
|---|---|---|
| H5 | 封存報告有 721 OOF／419 DEV 日，可沿用原分母、缺失及 H20 遷移診斷 | 等合格同池與 H5 成交標籤，優先驗短線強弱是否受成本反轉。以 T+1 進場時首筆最早 T+6 |
| H20 | 封存有 706／404 日；V27 HGB 有冷載重播證據，Rule／EW 有同池原件 | 最先重驗新版價量外折與同池費後對照。固定輸入權利、歷史逐股資格與退出先驗。首筆最早 T+21 |
| H60／H120 | 封存分別有 666／364 日、606／304 日，可沿用缺失排查與長窗對照 | 先核公司行動、下市、停牌及真正退出，再安排必要重驗。首筆最早 T+61／121 |
| H20+H60 秩融合 | 已讀回的多天期報告只有逐日逐臂四欄摘要，沒有兩腿逐股分數、完整名次或融合臂 | 有合格同日同池的 H20 與 H60 逐股分數才做推論端融合，先固定方向、權重、同分與缺腿規則，再與單腿同池比較。此步可重用凍結模型與分數；封存摘要無法用來倒推融合名次 |

表列日期是原報告中 2022–2024 OOF 與 2025 DEV 的決策日覆蓋，含未知槽位。四個天期均核讀 `candidate_only=true`、`formal_pit=false`、`net=unassessed`。報告 SHA-256 為 `23ec916c3eb8085cd9b51934b5f31724277608135c63a15175e66bbe94e03d57`。各 horizon 的正式重用仍須依具名用途核對模型實體、cutoff、校準、來源權利及可得時鐘。 [多天期原始報告](../../output/tasks/colab-horizons-20261214/evidence/p0-repaired-20261215-r2/report.json.gz)

## 六項工作接續（2026-12-17）

第一週全項最新進度見 [W13 交付與接續](GATE7_W13_DELIVERY.md)，涵蓋同池 Paper／EW、隔離儲存、資料與 Colab 執行資格。

Owner 已同意優先準備 H20 選股及純價量 HGB／LightGBM 方案。[Gate 5 比較與 Gate 2 人工覆盤](GATE7_COMPARISON_AND_OWNER_REVIEW_20261217.md)保存名單診斷、同池比較缺件與待處置議題。[20 檔來源差異](GATE7_PRICE_DIFF_20261217.md)已拆出 16 檔零成交缺價與 4 檔原件未列。

W07 的[隔離 observation producer](../../data_module/prospective_shadow_observation_producer.py) 已驗決策日、T-1、來源時鐘、實體雜湊、create-only 儲存、重複寫入防護及獨立結算讀回。決策與結算皆為零正式 credit。實際受控來源、正式 adapter 與具名用途演練仍待驗。[16 項 QA 收據](../../output/tasks/gate7-six-20261217/w07-source-time/summary.json)

本輪以 dev b90b62d1e 及當時工作樹為準。上方 12/16 是歷史交接。接手先依[執行計畫](GATE_7_ML_SHADOW_ENGINEERING.md#防空轉與恢復規則)核對新增事件。每題限兩輪不同方法，時間上限先到即停。有反證立即結束搜尋。記錄來源、缺口、替代、負責人及重啟事件，無新增不輪詢，轉做其他項目。負結果可交付，未達 Gate 不給 credit。正式 clock、排程、上傳、訓練、正式庫及產品順位不動。

### W02　QA／Execution，等待修正後自然收據

Gate 2 操作日補核。12/09、10、11、15 四份 Evidence wrapper 均 exit 0 且 degraded，Paper health source 與 transition 皆 degraded。12/14、16、17 wrapper 均 exit 2，子程序均 exit 0，Paper health source blocked。七份原件均為 dry-run、`writes_evidence_db=false`、`validation_attention_required=true`。12/14～17 已另與 Windows 自然觸發的 107／201 事件同一 instance 配對。事件 RecordId 分別為 197526／197537、200606／200620、203362／203376、206482／206487。12/15 自然動作 exit 0，其餘三日為 2147942402。這些可作工程運行及故障證據。Gate 2 要求的三個真實操作日 evidence record 與三個實際覆盤週期仍按原契約逐筆認列。 [12/14–17 原件目錄](F:/Min/Python/Project/FA_Data/output/scheduled/evidence_pipeline_dry_run/receipts/) · [Gate 2 契約](../00_core/ROADMAP_6M_ENGINEERING.md#6-gate-2real-evidence-operating-loop)

12/18 台北 08:14 A0 自然執行已恢復。Event 107／201 為 207894／207898，同一 instance 執行 08:14:01～09，action exit 0，audit PASS。manifest 與實體 SHA-256 相符。新鎖單是 12/17 決策、12/18 預定執行；同次結算綁定的是 **12/16 決策、12/17 執行**，十筆 A0 研究 Paper 買進。此批未給 Gate 2 或 Gate 7 正式 credit。 [08:14 audit](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/audit/20261218T081409_c144300e.json) · [新決策](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/decision_20261217.json) · [研究結算](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/settlement_20261217.json)

08:20 的既有 witness 自然觸發，Event 107／201 為 207941／207946，同一 instance action exit 0。原始 witness 收據為 `PUSHED_AND_READ_BACK`，只新增一筆，伺服器讀回時間為台北 08:20:04。其鎖單 digest `44d41e08bd8fd12f6fa23be21e3ca55c01bb4f58e1fa6193b91937ca6583e8e3` 與 08:14 保存檔及 manifest 相符，execution date 12/18，收據標記截止前已見證。本輪唯讀既有 witness 的本機收據，該證據支持 A0 研究鎖單時鐘。 [08:20 witness 原件](../../output/tasks/ml-arena-diagnostics-20261130/evidence/a0_witness/witness_20261218T002005Z_b8b97c2f.json)

同一盤前 PIT 另已在截止前留下 12/18 候選 archive，1,999 列且 readback verified。Task 201 事件 207900 為 2147942402，業務狀態 degraded。最新阻塞是政府授權文件指紋與已登錄版本不同，分母待驗，`formal_ready=false`。下批交 Data Audit 核對授權版本與分母，沿用當日封存。 [PIT 最新狀態](../../output/formal_daily_publications/scheduler/pit_preopen_capture/latest_status.json)

台北 08:16 用既有 producer HTTP 請求方式唯讀採樣官方授權頁。HTTP 200、原 URL、484,470 bytes。raw SHA-256 為 `1f42d564a8261d365403d264ee53dde05d98a5b921681c6d0228863bea619921`，依現行單一動態 email 替換所得 SHA-256 為 `805f71215d13ce6276bc545bd59f25f14a785ce834075dcb8f1443168f6babc0`。與本機 12/16 註冊候選比對，指定中文條款區段相同，另正規化 Nuxt JS 資源名及 buildId 後完整頁面 bytes 相同。此為 08:16 原站樣本，只在記憶體比較。08:13 拒絕收據未提供原始回應 bytes，無法把兩次回應證為同一版本。現行指紋、分母、metadata 檢查維持原判定。下批若有具時鐘的原始拒絕回應，再核精確版本註冊及 TWSE metadata provider；不以頁面正規化擴大允許範圍。 [官方授權頁](https://data.gov.tw/license) · [既有 12/16 比對與 metadata 阻擋](ML_P0_WORKING_EVIDENCE_20261215.md)

08:17 補核目前工作樹已有 12/18 的精確指紋 `805f7121…abc0`，舊收據仍保留原終態。兩市場的 metadata 另用現有 producer HTTP 方式在記憶體讀回。TWSE 18419、TPEx 25036 均 HTTP 200、provider `sfb2026`，現行 metadata 驗證器 2/2 通過，回應 SHA-256 分別為 `c7490e9c9b27179d81544bcb4380e85ba2b04f80caf28c63e4d069d75e2415a3` 與 `17983db8eb06613fe0faba83e55a3549d573efa114e60ab4b7a391f1cb385f51`。已登錄 provider 本次可確認通過。下一個驗收點是既有自然執行產生同日雙市場分母、完整 source custody 及 consumer 讀回。 [驗證器](../../data_module/pit_prospective_denominator.py) · [TWSE metadata](https://data.gov.tw/api/v2/rest/dataset/18419) · [TPEx metadata](https://data.gov.tw/api/v2/rest/dataset/25036)

12/18 盤前已有兩個 A0 自然重試。台北 07:50 觸發事件 207781，動作結果事件 207791，audit 在 07:51:10 記 TPEx 公司行動連線重設 10054。08:02 觸發事件 207839，動作結果事件 207849，audit 記 HTTP 525。兩次均 NEEDS_REVIEW，當時 12/17 decision／settlement 都無檔。A0 執行中的來源檔 hash `41924fd8…33c` 已符合既有補試版。此版本只針對暫時 transport 錯誤補試，HTTP 回應仍維持阻擋。audit 未提供逐次內部補試的明細，因此不從終態推定每輪重試數。停止新增同類 retry。待既有下一次自然結果或可驗同日官方備援才恢復。

同一盤前，PIT 08:00 的自然觸發 207820、動作結果 207831，保存收據為 10054 blocked，維持 W07 的 PIT 缺件。這與 A0 是不同任務及來源流程，不能把兩者推定為單一根因。 [A0 07:50 audit](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/audit/20261218T075110_d5bd30c3.json) · [A0 08:02 audit](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/audit/20261218T080214_f588a381.json) · [PIT 狀態](../../output/formal_daily_publications/scheduler/pit_preopen_capture/latest_status.json)

12/17 三條自然觸發均以 Windows Operational Event 107 與相同 instance 的 100／200／201／102 核對，收據時間皆落在該 action 執行窗口。下表時間為台北。Recommendation locator SHA-256 `37e27c97…0f43` 另與 Evidence 內部綁定完全相符。

| 任務 | 起訖 | Event 107／201 RecordId | Action 結果及業務結果 |
|---|---|---|---|
| Quick | 20:20:01–20:31:12 | 206360／206387 | 0，`20261217-26004` 為 passed_with_warnings |
| Recommendation | 21:10:01–21:11:03 | 206469／206474 | 0，`rec_c68499efb9a94c82bb651e1c0db1ea80` passed |
| Evidence | 21:15:01–21:17:09 | 206482／206487 | 2147942402（0x80070002），wrapper 收據 exit 2、pipeline exit 0／degraded，Paper health source blocked |

此為 OS 自然觸發、實例與收據時窗核對。Paper source receipt 指向 Quick locator 但沒有其內容 hash，Evidence 收據也未嵌入上述 Scheduler instance ID；不能延伸為完整機器血緣認列。修正版仍待新自然結果，12/17 的失敗保留原狀。

已對現有工作樹的查詢修正執行 59 項隔離回歸。傳輸失敗後第二次限時 30 秒，成功則保留首次錯誤並採用補試結果。兩次失敗仍 blocked。日曆與 Paper health 市場來源測試均通過，未分類 Quick 警告仍會阻擋。最新自然 Quick 仍為 12/17 的 20261217-26004，Evidence 仍為同日 failed／exit 2。W02 等待新自然收據，停止追加同類重試。 [隔離 QA](../../output/tasks/gate7-six-20261217/w02-closure-recovery/summary.json)

- 12/16、17 同因。12/17 Quick 20261217-26004 的 TWSE newsList 兩次 8 秒失敗，頂層警告不符合 [market lane](../../app_module/position_health_market_source_producer.py#L451) 放行條件。[Evidence 原件](F:/Min/Python/Project/FA_Data/output/scheduled/evidence_pipeline_dry_run/receipts/evidence-20261217T051503291067-c013706f51ed40839d3d63928c9a7caf.json) SHA bd01d4dc…a2b55，quick_status_not_passed，外層 failed、pipeline degraded。工作樹另有第二次 30 秒修正，未重改或觸發。WAIT_NATURAL_DAY，僅核修正版同日 Quick、health、Evidence 終態及 hash。仍失敗則核同日官方替代證據，無證保持 blocked。
- [A0 12/16](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/decision_20261216.json) 已於次晨 07:50 LOCKED，停止追檔。[12/17 另一筆](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/audit/20261217T214704_f719124e.json) 為 TPEx action_right HTTP 522，待次晨自然 audit，分日核截止與鎖單。

### W01　ML，已排除停用身分

V27 attempt_08 身分補核。原研究結果收據載 `models_fit_cutoff=2024-12-31`，run metadata 同日為 OOF 選模截點，開發評估截至 2026-10-05，並載 `final_holdout_used=false`、六份固定輸入 hash。HGB 結果分列 `21_24`、`oof_22_24`、`dev_25_26`。已核 artifact manifest 與 parity 原件，該包提供模型／推論與研究績效驗證。未見可對應 PFS-09 的具名校準 policy、校準 audit、資料集身分與獨立驗證 replay 組合。因而可凍結研究推論，正式 challenger 仍需按具名用途驗來源、校準與評估契約。 [模型研究收據](../../output/tasks/ml-arena-stage2-20261123/results/V27/attempt_08/V27_receipt.json) · [訓練與開發時鐘](../../output/tasks/ml-arena-stage2-20261123/results/V27/attempt_08/run_metadata.json)

補核價量截止。12/17 V27 preview 的個股與市場特徵允許 12/17 行情，較四臂的 T-1 晚一日。已另以 12/16 封存研究決策跑一次既有唯讀 preview，核末日 12/16、原池候選、模型、轉換、非空計數、法人矩陣及 512 列 parity 皆對回原件。用原 300 檔轉換後再取 12/18 進場梯次共同池，145/145 皆有 control 分數，子集前十為 2466、3081、6510、6213、6456、2465、5475、6515、8039、6274。此表才對齊四臂的價量末日，其他欄位的實際版本與可得時鐘、成交及費後結果仍待驗。 [T-1 重播 CSV](C:/Users/archi/.codex/visualizations/2026/12/16/01a28035-4fd9-7402-b61d-fe814d23082e/gate7_w01_v27_hgb_common_pool_t1_signal_20261216.csv) SHA-256 `054da37abda0d26ba3f6f3d4cac26c2e99b2feb5c2a4e953fbeeefb73da1feb6`。

12/17 V27 HGB 隔離 preview 已用固定模型及既有唯讀輸入重播。一次本機運算、無 fit，沿用原 300 檔截面排名轉換後才抽取 W06 共同池。145/145 都有分數，共同池子集前五為 2466、3081、2465、5475、6510。已核與保存原件的原池候選持股、模型 hash、轉換 profile、欄位非空計數及法人觀察矩陣 SHA 一致，512 列模型 parity 最大誤差 0。載入 sklearn 1.6.1 封存於本機 1.8.0 仍有版本警告。CSV 保存的是原 HGB control 分數，法人矩陣只作原件對照。此結果屬保留原 300 檔轉換後的子集排序；同截止的來源正式資格、缺值臂與成交成熟結果另驗。 [145 檔重播 CSV](C:/Users/archi/.codex/visualizations/2026/12/16/01a28035-4fd9-7402-b61d-fe814d23082e/gate7_w01_v27_hgb_common_pool_20261217.csv) SHA-256 `35e3cd1126fddef95e3a413fddc39a522e03352a5ac5805035e7c7df11485225`。

12/17 當日 V2／V27 研究決策原件已核。V27 檔 SHA-256 `acc77ab115841459254e38d922ce4d602d4c381249f426f5b41398642b50748d`，仍綁 HGB `d85798a0…`，記 parity 最大誤差 0。已驗法人六欄各為 299/300，信用為 0，觀察時間台北 21:20:26。Top-5 有 2 檔在 W06 共同池，混合臂 Top-10 有 3 檔在共同池。V2 三臂各有 1/5、1/5、6/10 在共同池。兩份原件保存候選持股與權重，無法由持股重建 145 檔逐股分數。可沿用為同日凍結研究診斷。若要把 V27 納入 W06，需模型接受同一具名母體與固定欄位輸入，於隔離入口產出全共同池分數後再接成熟結果。 [V2 原件](../../output/tasks/arena-shadow-forward-20261122/runs/v2/2026-12-17/decision.json) · [V27 原件](../../output/tasks/arena-shadow-forward-20261122/runs/v27_hgb/2026-12-17/decision.json)

V27 attempt_08 的兩個模型已按歷史 parity receipt 固定 SHA 核對。HGB 以原始 512 列、26 欄重跑，最大絕對誤差 0，沿用既有 SimpleImputer 版本相容處理。現行 sklearn 1.8.0 讀取 1.6.1 封存時有版本警告。LightGBM 模型 hash `31ccf4be…` 與封存吻合，但本機主環境未安裝 lightgbm，重播停在載入階段。兩份各有 512 列的既有 parity 原件仍保留。此 LightGBM 與後續五組特徵比較的模型不可混稱。待有相容且隔離的推論環境再驗，不重找權重。 [本輪隔離收據，保留 LightGBM 失敗](../../output/tasks/gate7-six-20261217/w01-v27-parity/main.log)

[原件](F:/Min/Python/Project/FA_Data/output/formal_prospective/clock-20260828/metadata/candidate_model.json) 的 artifact_hash e0b9256a… 對應 ml_candidate_disabled，training_performed=false。12/09 Rule manifest 沿用該身分。禁止再循此 hash 搜尋權重。[V27 HGB](../../output/tasks/arena-shadow-forward-20261122/runs/v27_hgb/2026-12-16/decision.json) 模型 d85798a0…、parity 誤差 0，原臂八欄缺值，法人臂六欄各 299/300，信用端點未證。保留研究。已查樹模型封存僅見 combined／full，未驗得可直接投入的純價量 challenger。新受信模型清冊或另授權建模後才核實體、cutoff、特徵順序、校準、parity 與用途。不得將缺值臂改稱價量模型。

### W07　Tech Lead，已定位接線缺口

08:30 到期後唯讀核對，最新 PIT 終態仍為 08:22 blocked。另用既有 `validate_daily_pit_taxonomy_bundle` 對 08:20:29 封存的 split bundle 獨立重驗，回報 `preopen_captured_verified`，完整 1,999 列 taxonomy。Rule 的 1,931 檔全在分母內，另有 68 檔只在分母。bundle 實體 SHA-256 `8c466b8d83fb70d69b852def6b3ef7362db4ff46d7ed997ea75042eaa5ceec42`。該驗證器核的是已存在的 bundle，未完成另一路 source-config proof 的驗收。12/18 保留已驗的分母與 taxonomy，正式 PIT 維持 blocked，下一次自然交易日才有新的同日截止窗口。 [12/18 split bundle](../../output/formal_daily_publications/pit_taxonomy_preopen_split_v2/2026-12-18/bundle_manifest.json)

以目前工作樹跑 source-config proof 與同日重用隔離測試，22 項、編譯及量化 guard 通過。測試注入 Windows sharing violation，驗證讀取暫時失敗時可有限補試，檔案身分改變及不完整 cache 仍拒絕。此收據驗證程式分支，未能回溯取得 08:22 的底層 Windows 錯誤。 [隔離 QA 收據](../../output/tasks/gate7-six-20261217/w07-pit-proof-readback-qa/summary.json)

08:27 依 12/18 split bundle 與目前 live config 唯讀重驗 proof cache。對應 cache key `6c54c089…c54a` 只有 `source_config.json`、`config_proof.json`，缺 `completion_receipt.json`。正式讀取器要求三檔齊備，實際回傳 `source config proof cache is partial or has unexpected files`。這與 08:22 終態記錄在 raw proof 讀回前後中止相符，原始作業的底層 Windows 錯誤仍不明。保留該 partial cache，不重試相同唯讀驗證，等具名的新 proof 流程及當次錯誤明細。後續合格收據必須由原流程在當日 cutoff 前完成讀回並產生。 [proof 驗證契約](../../data_module/pit_taxonomy_source_producer.py#L1103)

12/18 08:19:22 同日雙市場分母已保存。以現行 `validate_prospective_pit_denominator` 唯讀重驗為 `verified_prospective_denominator`，manifest 實體 SHA-256 為 `d2047c80064f90804bb04a30082192cb9486d40190df561ddeec142c3a2f85b4`。與 08:13 候選封存相比，1,999 檔的代碼集合及逐股市場歸屬均一致。最新 08:22 盤前終態仍 blocked，Task 201 RecordId 207957、exit 2147942402。它在重用現有 split taxonomy candidate 時，於 source-config raw readback proof 的檔案 custody 驗證停止，收據記 `network_attempted=false`、`new_attempt_created=false`。因此同日分母已驗，下一個阻塞是 split source-config proof 的保管與正式 consumer。保留已驗原件，待具名 proof 與實際執行版本核對。 [12/18 分母](../../output/formal_daily_publications/pit_denominator/2026-12-18-run-3debba8ff2134ca8/denominator.json) · [PIT 最新終態](../../output/formal_daily_publications/scheduler/pit_preopen_capture/latest_status.json)

已用 12/18 08:13:37 原始 capture clock，從 durable archive 獨立執行既有 `_readback_pit_candidate_archive`，回報 `durable_candidate_readback_verified`。manifest 實體 SHA-256 為 `be667faf1b8a5b5e24637c1b2b4e4a4e916e62b95129779d6c40a6aa89532da0`，與當日 status locator 相符。三份 envelope 加兩市原始 JSON 共 5/5 份的長度與來源／封存 SHA 一致。候選 1,999 個代碼皆唯一，TWSE 1,099、TPEx 900。已驗的是候選 custody、同日有效起點與 machine consumer 的封存讀回。正式同日母體仍待獨立雙市場分母及正式 consumer。 [12/18 封存 manifest](../../output/formal_daily_publications/pit_candidate_archive/2026-12-18/d4698afda122a824-a64a6b9dfca0b051/archive_manifest.json)

接件順序以同一批日常發布為準。Data Audit 先交 Ledger 連續邊界、Rule history 與同日 PIT sidecar 的具名原件及 custody。QA 用 [唯讀 PFS-06 inspector](../../scripts/inspect_prospective_capture_readiness.py) 核對來源 hash、T-1 與 lineage。Tech Lead 在這些輸入與實體 challenger 都齊備後，再驗 adapter 能在同日綁定 PIT、Rule、portfolio transition、inference 及 source lineage 五件原始 bytes，並獨立讀回原始決策及結算。隔離測試已覆蓋儲存與時鐘，正式接件仍以這批實體收據為驗收依據。

以第一筆合格觀測日為 T，連續每個開市日都有合格觀測且結算準時可用時，[PFS-08](GATE_7_ML_SHADOW_ENGINEERING.md) 的 H5／H10／H20／H60 首筆最早於 T+6／11／21／61 個交易日成熟，各累積 20 筆最早為 T+25／30／40／80。雙類別覆蓋、來源可得與後續 PFS-09／10 審查皆可能推遲驗收。H120 為研究 horizon，沿相同 T+1 進場假設首筆為 T+121。H20+H60 秩融合若按 H20 出場，交易標籤遵循 H20，若驗證兩腿結果則須等 H60。這些是從首筆合格決策算起的下限。

Ledger 缺口已用同一 Paper SQLite 與官方快取做唯讀定位。main DB hash 與 12/17 preflight 的主檔觀察一致。9/09 起、12/17 之前有 43 個快照邊界，末筆 12/16。帶入官方臨時休市後，首個不連續邊界為 9/14 → 9/18，缺 9/15、16、17。後續合計 23 個已驗開市日無快照邊界，最晚為 12/03。10/23 經官方臨時休市確認為閉市，排除；因此即使休市正確納入，首個缺口仍成立。本地 receipts／terminal_receipts 以首三個日期定向查閱，未見可直接用的當日快照原件。保存原始帳本，等待有來源身分、時鐘及連續性的自然邊界證據，不以後續快照或人工補造歷史覆蓋。 [12/17 來源檢查](../../output/formal_daily_publications/scheduler/receipts/65ed387cd5d34b26a37aaaf640a8e85b.json) · [官方日曆與臨時休市快取](../../output/paper_execution_eod_replay/calendar_cache/)

12/17 現有 formal daily terminal `65ed387cd5d34b26a37aaaf640a8e85b` SHA `7111c4b2…736e` 已讀回並與 locator 一致。三項正式來源只有 Rule 候選可重驗，Manual Rule 原始 1,931 筆分數檔 SHA `8ac5889e…07ce` 符合來源 lineage。Ledger 候選因 Paper snapshots 跨過官方交易日而拒絕，PIT 缺 12/17 preopen archive 與可驗證分母。另讀回台北 12/18 08:00 的 PIT preopen 嘗試為 WinError 10054 blocked。current clock、inference 與 source lineage 仍無可供 W07 正式接線的完整組合。此批只讀候選發布與收據，隔離 producer 不能提升它們的資格。 [12/17 日常發布 terminal](../../output/formal_daily_publications/scheduler/receipts/65ed387cd5d34b26a37aaaf640a8e85b.json) · [PIT 最新狀態](../../output/formal_daily_publications/scheduler/pit_preopen_capture/latest_status.json)

[單日入口](../../scripts/capture_prospective_shadow_observation.py#L62) 僅 fixture，未驗得正式 producer。啟動後才存在的 ledger／history／PIT 狀態依 PFS-06 deferred 契約分流，不尋找未來檔。另驗 strict 非現金狀態、受控 store、簽章、Rule 與實際模型。驗收案例須拒絕 disabled identity、模型與[校準不符](../../data_module/prospective_frozen_oos_evidence.py#L627)、未到 H 就成熟、同日重複及修改舊決策。後到 outcome 須能核對原始預測與成交，不可回填。待具名用途及正式 producer 證據。

### W05　Quant，首輪比較規格草案，尚無 yes

1. 優先現行可重播 active Rule。與 [manual-rule-only-daily-rank-v1](F:/Min/Python/Project/FA_Data/output/formal_prospective/clock-20261209-owner-remove-8183/metadata/owner_acceptance.json) 核對，若相同合併。後者 policy foreground-owner-bound-v1、score 1a11086f…、universe 359f8b03… 共 1,931 股。第三候選 A0 spec fbcac1e9…、Top-150、T-1 Mom20。禁止追加參數搜尋。
2. 提案以 H20 排序為首用途，先固定決策截止與同日可得母體，全部重算同池 Rule、A0 訊號與完整 EW，另列原池覆蓋。T+1 開盤、T+21 預定退出，按 Gate 4 共用限制、費稅、流動性滑價、未成交及未解曝險對帳。原 A0 鎖單不能跨池充當比較結果。
3. 主指標為同池成本後相對 EW 淨報酬，輔以 Precision@K、bucket 單調性、回撤、換手及限制敏感度。比較前鎖 K、日期、最低有效樣本、門檻及搜尋預算。缺 Gate 2 cadence、Gate 4 可重播帳本或可比 OOS 與 forward／Paper 就維持 inconclusive。逐項回到 TotalScore、component、gate、alert、Profile 去留與 rollback，另作 Gate 5 yes／no。

### W04　Data Audit，已對帳 12/17 代碼，資格待驗

以 FA_Data/output/scheduled 下 twse_daily_price_projection、tpex_daily_price_projection 的 20261217 JSON 取 observed_response_rows／rows.stock_code，對照 12/09 [Rule 名單](F:/Min/Python/Project/FA_Data/output/formal_prospective/clock-20261209-owner-remove-8183/metadata/universe_symbols.json)。兩市 CSV 雜湊符合 38468e50…、7ef6e25c…，1,099＋876 共 1,975 唯一代碼，交集 1,911，池外 64，池內未匹配 20。

未匹配代碼：1813 2073 2937 3085 3492 4305 4413 4535 4806 5345 5520 6108 6141 6198 6212 6870 7753 8084 8444 9960。

兩市 source_published_at 空白，TPEx 明列 pit_eligible、training_eligible、formal_source_contract_eligible 為 false。僅證代碼匹配。限查上述差異的掛牌身分、轉板及交易限制，未證不推定退市。全池另核原價、成交金額、逐版本可得時間、公司行動、授權、回看窗與退出。未知留分母，不等法人信用。

### W03　QA／Owner，已覆盤，兩項追蹤中

Archie（Owner）已確認 [12/07–13 人工覆盤結論](GATE7_COMPARISON_AND_OWNER_REVIEW_20261217.md)。Data Audit 追蹤 21 筆缺價及預期母體，QA 追蹤 12/07–08 Paper health／risk prompt。12/09–13 已閱，週末保留診斷。12/16–17 TWSE 移列 12/14–20 週期，由 Execution 核修正版自然收據。原始週報保留收集狀態，weekly history 尚未入庫。Gate 2 仍待核三個真實操作日、三次實際週期、逐日綁定及復原演練。
