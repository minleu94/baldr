# Windows／Codex 排程運維與搬機指南

信用與估值盤前補試、PIT 盤前、Paper 日報及 Formal input 的原始碼版 wrapper 在主程式前檢查並必要時刷新 repository 的官方年曆快取；刷新失敗仍由各主程式記錄阻擋狀態，不能用舊快取冒充有效。刷新收據位於 `output/v4_ml_forward_scheduler/calendar_cache_refresh/`，新年曆保留實際取得時刻及原始來源 hash。此接線不更改 Windows task 的註冊與時鐘，修復後仍須核對各工作自然執行收據；過期的 Formal runtime config 與其他來源缺口須另行處理。信用舊版補試現明確 blocked，Quick 不再呼叫舊信用擷取器；信用／借券資料改看獨立 OpenAPI 前瞻快照，舊 candidate 的來源用途不因日期齊全而接受。

Formal runtime 候選續期的日期範圍最多到該年度 12/31；下一年度需另以官方雙市場原件續接。若 TWSE OpenAPI 回傳非查詢年度，改查指定年度 RWD 並保存實際原件及核驗年份，不以不同年份回應代用。2026-12-03 實際建立 12/04 候選設定；候選建成不代表五個下游工作自然成功或取得正式資格。 每年 12 月推薦自然排程另外提前刷新次年官方 TWSE 原件並保留 `next_year_prefetch` 結果，暫時失敗次日補試；跨年 Formal runtime 仍以既有官方 TWSE＋TPEx 雙市場候選續鏈核證。2026/12/31 自然結算須驗證 2027/01/04 runtime 與 Paper 下一交易日。

Paper 狀態移機可用 `scripts/scheduled/run_paper_portfolio_daily_isolated.py --verify-scope-relocation` 檢查 F: 來源。驗證先固定唯讀 SQLite 快照，再比對市場主檔、journal 與 WAL 的內容指紋。SQLite 開啟時可能建立空 WAL 與 SHM 作讀取協調。若指紋仍有差異，查核同時執行的市場更新並保留原收據；`verified_read_only_relocation_inputs` 只確認來源核對，排程啟用及自然執行各有獨立收據。

## Direct 昂貴重跑暫停（2026-10-14）

依 owner 明確授權，待10/13 10:00 PDT的Direct流程自然結束後，於10/14 01:07 PDT停用 `\baldr-ml-direct-chain-maintainer`，保留原每日10:00 trigger與action；目前 `Enabled=false`，不再每日自動建置／訓練。其他20個Windows Task與晨晚唯讀稽核automation保留。新機不得把這個owner停用狀態當成缺件而自行重新啟用。

需要重跑時，先核上次失敗原因、正式teacher inputs與自然證據累積資格，再取得另行人類授權；不能僅因前次failed或有新receipt就重跑。資格不足不降低gate、不補造歷史，保留blocked收據。停用不是模型驗收或自然證據累積恢復；本輪完整結果、hash與核對界線見[具名QA報告](../06_qa/BALDR_SCHEDULE_REPORT_REPAIR_20261013.md)。

## 每日營運唯讀狀態（2026-10-21）

10/22 的新自然結果與修訂 custody／Formal 終態增量見 [Track B 觀測](../06_qa/BALDR_TRACK_B_DATA_OPERATIONS_20261022.md)：21項XML無差異，Direct保持停用；Freshness／Evidence終態已自然產生，但Quick仍有新修訂身份失敗，不能沿用昨日修復便宣稱恢復。51份Codex設定與既有after全bytes hash一致；匹配Baldr／repo／資料根者48份（含2 ACTIVE），其他設定亦未改。沒有新增heartbeat或第二個producer。
repo 靜態期望 inventory 為24個具名 Windows task；2026-10-21主機讀回曾為21/21，2026-11-20當次讀回曾為23項，不能把靜態增加推定成目前主機已註冊24項。`baldr-ml-direct-chain-maintainer`、`baldr-decision-evidence-capture-daily`、`baldr-forward-outcomes-daily` 預期維持停用，不可因 inventory 數量推定應啟用。逐機實際 Enabled、LastRun、NextRun 與 DST／時區讀回仍須以該機唯讀稽核為準；未取得可核的執行用量時，記為 `UNOBSERVABLE`，不可推定為零或已完成。

2026-12-03 本機已讀回清冊 24 項。Decision Evidence capture 曾偏離停用政策，已恢復停用並讀回確認。現有 17 項啟用、7 項停用。保留既有研究快照與事件收據，查核異動來源和下游消費範圍，詳見[排程復原追蹤](BALDR_SCHEDULED_AUDIT_RUNBOOK.md#2026-12-03-排程復原追蹤)。

`scripts/audit_daily_operations.py <manifest> --snapshot-sha256 <外部固定SHA-256> --receipt-root <收據根目錄>` 是每日六狀態觀察 CLI。它只對雜湊固定的 manifest 和有界收據唯讀分類，狀態為 `HEALTHY`、`DEGRADED`、`BLOCKED_SOURCE`、`STALE`、`EXECUTION_FAILED`、`UNKNOWN`；沒有可驗證輸入時維持 `UNKNOWN`，不代表 task 已缺失或執行成功。CLI 不讀回 Windows task 設定，也不建立排程證據；輸出不能代替 exact task、自然 run、DST／offset 或下游 readback 核對。

狀態分類不授權重跑 writer。失敗、來源阻擋、過期或未知時先核同一 run 的 task、producer、收據、產物與 consumer；不可重播舊 task、重建歷史或藉新 receipt 補自然 credit。正式金融資料、Paper 帳本、正式評分／回測、Promotion 與交易均受各自來源、PIT、金融精度與用途 Gate 限制；本 CLI 的健康狀態不放寬任何 Gate，也不構成正式金融驗收。

每日狀態採六軌：WindowsExecution、Application、SourceFreshness、FinancialQualification、DependencyReadiness、Observability。只在同一 run 的明確 schema、run ID、started/completed、terminal、來源／cutoff、artifact 與 hash 均能核對時才連結證據；缺欄位為 UNKNOWN，舊 receipt adapter 不補時鐘或身份。Freshness 與 Evidence 新終態收據記錄 run 時鐘、code version、failure code 與 payload SHA，latest 只負責定位。舊 payload 不改寫；必要工程QA已完成、自然驗證待觀測，細節及本次 readback 見[2026-10-21 recovery 摘要](../06_qa/BALDR_DAILY_OPERATIONS_RECOVERY_20261021.md)。

2026-10-21 Windows readback 為 21/21，query error 0、XML definition delta 0；Direct maintainer 預期停用。唯一新 natural run 是 formal-input：blocked/result 2、runtime config expired、formal write=false、無 immutable run receipt。Quick custody actual readback 與 21-task CLI readback 各自成功，但工程 QA 尚未 pass；總體 `PARTIAL_RECOVERY`，修復後自然 run 均待驗。Paper 輸出邊界、Forward PIT 缺件、Quick、BankTaiwan、DST 等分支的實際原因與 QA003–QA007 原結果依[recovery 摘要](../06_qa/BALDR_DAILY_OPERATIONS_RECOVERY_20261021.md)逐項判讀；程式或設定候選不等於修復後自然 run。Source-contract closure 定位修復由 C 核完整依賴中，未全核前不能標記完成。兩個 Codex heartbeat 仍 ACTIVE 且 config SHA 與 previous-after 相同；TOML 未提供模型欄位。

## 2026-10-25 Formal runtime binding 修復狀態

10/21–23 Formal 工作日失敗根因與 10/24 roll-forward D 槽 baseline 卡點，已依 Owner 授權處理：建立 10/27 date-scoped candidate config 與版本化 binding `output/v4_next_formal/formal_runtime_environment_binding_20261025.json`；Rule preopen、PIT preopen、PIT sidecar、Formal input、Paper EOD 五個 canonical CMD wrapper 均在 process boundary 指向此 binding。舊 binding 保留，未重註冊或修改 Task Scheduler、帳戶、trigger 或 NextRun。五個 runtime role 的 preflight 已 verified，source path 指向 F 槽，狀態為 `waiting_for_activation`，candidate-only、formal OOS=false。

此狀態只證明新 runtime config／wrapper contract 已讀回，不證明 Task Scheduler 已觸發，也不證明 Rule、PIT、Formal 或 Paper producer 成功。等台北 2026-10-27 開市週期後，依 exact task→producer→receipt→artifact→consumer identity 驗收；Strict Formal inputs、Paper 成交成本與 ML 自然成熟證據仍須逐項過其 Gate。舊工作日失敗與新 binding hash、preflight 收據及未驗界線見[Formal runtime QA](../06_qa/BALDR_FORMAL_OWNER_CLEARANCE_20261025.md#2026-10-25-formal-runtime-binding-與續期根因)。

本指南說明 baldr 排程的種類、日常核對入口與移機界線。它是操作文件，不是註冊、啟用、手動觸發、改帳戶或切換 portable executable 的授權。若目標是新機或 owner 移交，從[機器啟動 Runbook](MACHINE_BOOTSTRAP_RUNBOOK.md)開始；唯讀查證看[全排程唯讀稽核 Runbook](BALDR_SCHEDULED_AUDIT_RUNBOOK.md)。

## 排程種類與權威

| 類型 | 由什麼執行 | 移機時要核對 |
|---|---|---|
| Windows Task Scheduler | baldr canonical CMD wrapper 或固定隱藏 dispatcher | Task identity、action／argv、working directory、principal、timezone／trigger、enabled、retry／timeout、依賴和同次產物 |
| 本機 Codex cron | 保存的 automation prompt 加 execution model／effort／project／working directory | 原 owner、目標 project、實際 execution model、effort、通知、cadence、timezone、paused／active |
| 本機 Codex heartbeat | 喚回既有 Codex 對話；保存目標 thread 與週期 | 目標 thread 是否可用、對話真正 model、週期、timezone、通知和狀態；不可搬 session database |
| 雲端排程 | 雲端服務自己的 automation | 需在雲端排程頁另行盤點；本機找不到不代表沒有，也不應新增重複工作 |

Prompt 文字寫著某模型不代表實際 execution model；heartbeat 對話 metadata 也不是下一輪已接受模型的證據。變更使用該平台支援的 UI／API，保留 owner、timezone、通知、effort、cwd 與 enabled 狀態。不得直接修改 Codex 對話資料庫或執行中的 turn。

## Windows 24 個任務的文件化基準

下表逐項對照 `scripts/inspect_scheduled_task_registration.py` 的 `EXPECTED_TASKS`（24 個完整 ID 與預期 trigger）及 `TASK_WRAPPER_PATHS`（24 個 canonical CMD 路徑）。這是 repo 靜態契約／文件基準，不是任何 Windows 主機的 scheduler readback。20項 trigger 明列固定台北 `+08:00`；另4項使用主機 local time（3個預期停用的每日 task 與1個 Pacific 週日收集）。新機仍須讀 XML、principal、trigger、timezone／offset 與實際 UTC／本地 `NextRun`，不可由此表推定已註冊或自然 run 通過。

| 完整 Task ID | 預期 trigger／timezone | canonical wrapper | Lane／用途 |
|---|---:|---|---|
| `baldr-data-update-quick-daily` | DAILY 20:20 +08:00 · Asia/Taipei | `scripts/scheduled/run_daily_data_update_quick.cmd` | Quick 行情與 SQLite 增量、近期研究資料 child |
| `baldr-credit-candidate-preopen-retry` | DAILY 07:45 +08:00 · Asia/Taipei | `scripts/scheduled/run_credit_preopen_retry.cmd` | 舊信用網頁來源停用；保留 blocked 收據，改看獨立 OpenAPI 前瞻快照 |
| `baldr-valuation-preopen-retry` | DAILY 07:50 +08:00 · Asia/Taipei | `scripts/scheduled/run_valuation_preopen_retry.cmd` | 只對前一交易日估值缺口補試；已有同日 coverage 時保持 `already_current` |
| `baldr-ml-arena-odl-forward-capture` | WEEKLY MON–FRI 17:20 +08:00 · Asia/Taipei | `scripts/scheduled/run_ml_arena_odl_forward_capture.cmd` | ODL 原始來源 candidate capture，不啟動 Colab |
| `baldr-official-market-events-daily` | DAILY 20:50 +08:00 · Asia/Taipei | `scripts/scheduled/run_official_market_event_backfill.cmd` | 官方事件 append-only 回填 |
| `baldr-data-freshness-check-daily` | DAILY 21:00 +08:00 · Asia/Taipei | `scripts/scheduled/run_daily_data_freshness_check.cmd` | 唯讀檢查行情與來源新鮮度 |
| `baldr-ml-raw-pit-refresh-daily` | DAILY 21:05 +08:00 · Asia/Taipei | `scripts/scheduled/run_ml_raw_pit_refresh.cmd` | 通過 freshness／revision gate 後更新 PIT |
| `baldr-recommendation-snapshot-daily` | DAILY 21:10 +08:00 · Asia/Taipei | `scripts/scheduled/run_recommendation_snapshot.cmd` | 必要時刷新過期的 repo 官方日曆快取，再保存推薦研究與候選快照 |
| `baldr-evidence-pipeline-dry-run-daily` | DAILY 21:15 +08:00 · Asia/Taipei | `scripts/scheduled/run_evidence_pipeline_dry_run.cmd` | 唯讀 Evidence dry-run |
| `baldr-ml-promotion-evidence-daily` | DAILY 21:17 +08:00 · Asia/Taipei | `scripts/scheduled/run_ml_promotion_evidence.cmd` | 核 promotion evidence 與同源 lineage |
| `baldr-ml-promotion-authority-daily` | DAILY 21:18 +08:00 · Asia/Taipei | `scripts/scheduled/run_ml_promotion_authority.cmd` | 讀相容 evidence／本機 authority |
| `baldr-ml-allocation-copilot-daily` | DAILY 21:20 +08:00 · Asia/Taipei | `scripts/scheduled/run_ml_allocation_copilot.cmd` | 缺資格時維持 rule-only 的配置研究 |
| `baldr-decision-evidence-capture-daily` | DAILY 05:25 · Pacific local | `scripts/scheduled/run_decision_evidence_capture.cmd` | 保存決策摘要與 evidence event |
| aldr-decision-snapshot-only-daily | DAILY 22:30 +08:00 · Asia/Taipei | scripts/scheduled/run_decision_snapshot_only.cmd | 同日 Quick 完成後僅追加缺少的研究快照 |
| `baldr-ml-direct-chain-maintainer` | DAILY 10:00 · Pacific local | `scripts/scheduled/run_ml_direct_chain_maintenance.cmd` | Direct／OOC／release custody chain |
| `baldr-forward-outcomes-daily` | DAILY 05:40 · Pacific local | `scripts/scheduled/run_forward_outcomes_daily.cmd` | 有界 forward outcomes writer |
| `baldr-recommendation-calibration-learning-daily` | DAILY 21:45 +08:00 · Asia/Taipei | `scripts/scheduled/run_recommendation_calibration_learning.cmd` | 推薦 capture／outcome／learning shadow |
| `baldr-recommendation-calibration-learning-banktaiwan-shadow-daily` | DAILY 21:50 +08:00 · Asia/Taipei | `scripts/scheduled/run_banktaiwan_recommendation_learning_daily.cmd` | 同源 BankTaiwan 成本 shadow lane |
| `baldr-paper-execution-eod-replay-daily` | DAILY 22:00 +08:00 · Asia/Taipei | `scripts/scheduled/run_paper_execution_daily_isolated.cmd` | EOD Paper replay 與 bounded dependency gate |
| `baldr-pit-sector-membership-preopen-capture-daily` | DAILY 08:00 +08:00 · Asia/Taipei | `scripts/scheduled/run_pit_sector_membership_preopen_capture.cmd` | PIT 產業成分盤前 capture |
| `baldr-paper-portfolio-daily` | DAILY 08:25 +08:00 · Asia/Taipei | `scripts/scheduled/run_paper_portfolio_daily.cmd` | Paper preopen snapshot；08:30 guard |
| `baldr-ml-allocation-forward-daily` | DAILY 08:25 +08:00 · Asia/Taipei | `scripts/scheduled/run_ml_allocation_forward_daily.cmd` | Forward candidate-only shadow；08:30 cutoff／08:35 deadline |
| `baldr-formal-pit-sidecar-postcutoff-daily` | DAILY 10:00 +08:00 · Asia/Taipei | `scripts/scheduled/run_formal_pit_sidecar_postcutoff.cmd` | cutoff 後 PIT sidecar／Paper event capture |
| `baldr-paper-event-source-capture-retry-daily` | DAILY 13:20 +08:00 · Asia/Taipei | `scripts/scheduled/run_paper_event_source_capture_retry.cmd` | Paper 盤中開盤來源第二次機會，13:30 截止；重用已驗證收據 |
| `baldr-formal-input-producer-daily` | DAILY 13:25 +08:00 · Asia/Taipei | `scripts/scheduled/run_formal_input_producer_daily.cmd` | Rule、Paper、PIT candidate handoff |
| `baldr-v2-2-weekly-collection` | WEEKLY SUN 18:00 · Pacific local | `scripts/scheduled/run_v2_2_weekly_collection.cmd` | Weekly collection、有界研究 children 及唯讀週報候選 |

2026-11-20 將 15 個啟用中的每日資料鏈 trigger 固定為台北時間，保留原冬令下一次觸發瞬間、執行順序、action 與其他設定；Pacific 夏令時間因此會比舊本地 trigger 晚一小時。原三個停用 task 及每週收集未變更。原 XML 與逐項回讀見 output/tasks/schedule-readiness-20261120/timezone-before-20261120/；自然執行另驗。

Weekly controller 的摘要寫入專案 output，唯讀來源收據；同次 `terminal.json` 的 `weekly_evidence_review` 保存結果、路徑與 hash 或失敗原因。摘要失敗不改既有 collection core exit；CMD 後續的現況基本面工作亦可能影響 Task 最終 exit，因此應另檢查摘要欄，不以 Windows exit 0 代替週報讀回。新機須確認專案 output 與資料來源 output 相互分離且可寫；詳細判讀見[每週 Review Runbook](V2_2_WEEKLY_REVIEW_RUNBOOK.md)。此接線不重設 trigger 或啟用正式 Evidence writer，首次自然週報仍待觀察。

信用交易盤前補試由 `scripts/scheduled/register_credit_preopen_retry.ps1` 獨立 create-only 註冊，不覆蓋同名 task；使用互動登入、有限權限、IgnoreNew、10 分鐘上限及 hidden launcher。觸發固定台北 07:45，Pacific 冬令為前日 15:45、夏令為前日 16:45；Windows XML 的 offset 可能以主機本地 offset 表示，須依實際瞬間換算。2026-11-20 手動啟動同次業務 receipt 為 `already_current`、無網路擷取；首次自然觸發及資料缺口分支仍須分別驗證。作業僅更新指定 candidate DB，不寫正式行情 DB。

PIT preopen task 先執行 Rule source，再擷取產業候選；Rule exit 0 仍須另核 PIT terminal 與 task 最終 exit。PIT 分母在開啟 TPEx official Swagger 時若遇到 `URLError` 包裝的 connection reset，最多等待一秒後重試一次；成功回應仍依實際完成時間及原 cutoff／來源契約驗證。其他來源的同類錯誤、HTTP 錯誤及內容驗證失敗不適用該重試。12/09 自然 run 的 Rule 已成功，但當次 Swagger 連線中斷致 denominator 未驗證、task exit 2；修正後自然結果仍待查。詳見 [B07 收據](../06_qa/B07_OWNER_UNIVERSE_8183_20261208.md#1208-quick-與-1209-盤前自然讀回)。

每日 Quick Update 與 freshness probe 必須以同一官方交易日證據判定最近交易日：例行 probe 會同時讀取年度休市表及共置的 TWSE 臨時休市 sidecar。若 freshness 顯示行情過舊，先對照兩份 status 的 `calendar_resolution`／`official_calendar` 與 sidecar 證據；不要因單一 freshness 狀態就重抓或回補正式行情。正式更新與 SQLite 寫入仍只由 Quick Update 的既有 writer 負責，freshness probe 本身唯讀。

年度快取擷取與前瞻 refresh 在 TWSE OpenAPI 回傳其他年度時，改用官方 RWD 查詢指定年度。請在 refresh 終態核對所選快取的年度、來源網址、雜湊、擷取及到期時間。OpenAPI 格式錯誤或 RWD 驗證失敗時維持 blocked。Paper 仍須使用在該次 cutoff 前已擷取的證據。

Paper 盤前讀取以決策時間重驗日曆快取並選擇當時有效的最新版本。若決策前沒有有效快取，狀態維持未知，須查當日 cutoff 前的來源收據；後來擷取的快取不能補成當時證據。

歷史事件的 TWT49U 年度查詢迄日、原件內列序可隨擷取改變。同一事件的名稱變動須核對兩次官方查詢均涵蓋事件日期、經濟欄位一致，且新版有較晚的原件觀測時間。可接受的名稱修訂以新版觀測時間追加，兩份原件各保留自身網址、列序及雜湊。若事件經濟欄位變動或原件證據不足，歷史發布仍維持阻擋。

Windows task 啟動順序不代表上游成功或來源已完成。`IgnoreNew` 僅限制同一 task；跨 task 需沿 immutable receipt、run／date、lock、source identity 及 consumer readback 確認依賴，不以時間間隔替代。

排錯先核[10/13晨間／晚間查核](../06_qa/BALDR_SCHEDULE_REPORT_REPAIR_20261013.md)及[唯讀稽核](BALDR_SCHEDULED_AUDIT_RUNBOOK.md)。現行consumer把刷新前inspection與刷新終態分開，Evidence把identity與not-passed分開；H20每日及manifest只在同一read operation共用完整binding，終態重驗後才發布reference，不跨operation保存快取。期限、Task配置與automation通知規則不因此改變。Paper 過窗缺價及已入帳後的綁定失敗，可依現有排程入口追加結案。移機帶上原收據、結案收據及對應帳本，讓新環境能重驗佇列。[Paper 缺價與佇列結案](BALDR_SCHEDULED_AUDIT_RUNBOOK.md#paper-缺價與佇列結案)

## Codex operational heartbeats

文件化的兩個本機唯讀 heartbeat 為：

| 用途 | 文件化週期 | 時區 | 操作界線 |
|---|---:|---|---|
| 晨間 report | 每日 06:30 | `America/Los_Angeles` | 彙整已存在 evidence；不啟動 producer 或修復來源 |
| 晚間／Paper report | 每日 07:20 | `America/Los_Angeles` | 核對已存在 Paper／排程 evidence；不寫帳本、不啟動排程 |

這是文件化基準，不表示目標 thread 或本機 automation 現況已讀回。Heartbeat 對話通常保存 cadence／target，而 prompt 的模型文字不是實際模型設定。兩份 report 都不能代替 Windows producer trigger 或自然執行期限。

10/22後續已由native `read_thread`讀回兩個既有target的具名heartbeat終態：兩者均在18:09 UTC開始，分別18:18:20／18:19:31完成，turn status completed、error=null且automation ID吻合。這是當次監測執行證據；當時基準為05:30／06:20 Pacific，平台未暴露dispatch原因，不能據此聲稱準時或推定producer成功。2026-11-20 為避免夏令早於已固定台北時間的工作而改為06:30／07:20，保留目標對話及 ACTIVE；配置已讀回，自然執行仍待驗證。具名turn／config pins與原始監測結果見[Track B驗收](../06_qa/BALDR_TRACK_B_DATA_OPERATIONS_20261022.md)。

## 時區、offset 與 DST

有4項 Windows task 使用主機 local time，其餘20項明列固定台北 `+08:00`；不要把 fixed-offset trigger 換算成 Pacific 鐘點來寫回設定。Paper Portfolio 與 ML forward 兩者於 Taipei 08:25（UTC 00:25）喚醒；其時區換算是 PDT 前一日 17:25／PST 前一日 16:25。這是鐘點換算，不是 seasonal Task QA 或自然 run 證據。Registrar 遇到沒有 offset 的 local-time task，僅允許在 Pacific 主機套用；實際讀回仍由唯讀 inspector 核對。

2026-10-21 的兩份 XML 有界模擬分類為 `CONFIG_SIMULATION_VERIFIED; NATURAL_POST_DST_UNOBSERVED`。它確認 StartBoundary 帶固定 `-07:00` 的配置模擬仍映射 UTC 00:25，但 2026-11-01 後自然 NextRun 尚未觀察；先前 COM late-bound `GetRunTimes` 的 `MissingMemberException` 原樣保留，不當作成功查詢。切換後須唯讀確認 Task Scheduler UI 的「Synchronize across time zones」和實際 Last／NextRun，不改 trigger。

Paper 流程再等真實台北 08:30 guard；ML forward 在 08:30 cutoff 前不消費並有 08:35 deadline。移機或 DST 變換後須讀新機 Task XML offset、trigger 與實際 UTC／本地 `NextRun`，再核台北時鐘、日曆和 lane status。若實際時區不同、offset 缺失或查詢權限不足，標示 drift／unknown 並停在 plan；不可手工換算後宣稱驗收通過。

## 登記器範圍與 runtime

`register_baldr_scheduled_tasks.ps1` 的 aggregate plan 直接由 `inspect_scheduled_task_registration.py --registration-plan-json` 輸出完整24項靜態 inventory，包含 ML forward、BankTaiwan shadow、07:45 credit 與07:50 valuation。`Register` 選22項非 weekly task，`WeeklyRegister` 選2項 weekly task，`RegisterAll` 選24項；這些是套用範圍，不是目前主機狀態。Paper Portfolio、PIT sector capture 與部分 Direct／Forward 入口仍有專屬 wrapper、preflight 或 dispatcher 契約，排程業務狀態須沿各自 lane 核對，不能以 registrar 成功代替。

Aggregate registrar 已改為安全 create/update。預設 `-Mode DryRun` 先以唯讀 inspector 讀回所選 task，再顯示 `unchanged`／`update`／`create`／blocked 計畫；`-PlanOnly` 僅讀 repo 靜態 inventory、不查詢 Scheduler、不寫入。H6d 週 Colab 另有強制 plan-only 的 `ColabWeeklyPlan`，只列未完成提案，不併入既有 inventory，亦不能套用；操作與資料限制見 [Colab 預檢](../../colab_distribution/README_COLAB.md#h6d-週資料包唯讀預檢尚未完成)。台北 trigger 使用含 `+08:00` 的 boundary；沒有 offset 的 local-time task 要求 Pacific 主機。更新沿用既有 principal 與 settings，只替換 canonical action／trigger；啟用狀態原則上保留，三個預期停用 task 會強制維持 disabled。新增 task 必須明示數字 Windows SID 並使用互動登入；未知 readback、非 Pacific local-time host、缺 SID 或 password-capable principal 均在寫入前阻擋。套用後再由唯讀 inspector readback，核 action、schedule、working directory 與三項停用狀態。

在已有明確 owner 核准的變更清冊後，才使用 `register`、`weekly-register` 或 `register-all` 套用；不要把預設 `DryRun` 的 readback 或 `-PlanOnly` 的靜態計畫當寫入驗收。離線檢視24項計畫可用 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\scheduled\register_baldr_scheduled_tasks.ps1 -Mode DryRun -PlanOnly`。本次 Registrar 驗收只跑 plan-only 與隔離測試（44 passed），沒有修改主機 Task Scheduler；新機仍需另核配置 readback、自然 run 及下游 consumer。

在 2026-10-09 具名設定 QA 的回讀範圍內，Direct、Paper Portfolio、PIT sector preopen 和 ML Allocation Forward 四項使用 `pythonw.exe → run_scheduled_cmd_hidden.py --task <exact task> → canonical CMD`；另外 17 項使用 canonical CMD action。這是該次 QA 記錄，不是新機讀回結果。source GUI 和 portable GUI 都有各自設定流程；更換 GUI 不會自動將排程 wrapper 從 CMD／Python 換成 EXE。

移植 wrapper 時不可複製 venv。先依目標 runtime 建立相容 Python／portable environment，核 wrapper 的 interpreter、展開 argv、working directory、timeout、flags 和環境根。個別 `BALDR_PYTHON`、fallback 或子命令是否可用，需按原 wrapper source 和該機 readback 確認。可攜版要搬整個包，但 Task Scheduler replacement 必須逐項另行審核。

## 帳戶、資料根與模型權限

- 每個 task 核 Windows principal、登入／電源情境、必要檔案 ACL、可讀寫 roots、timeout 與 retry。Task XML 備份不等於新機可直接沿用原 principal 或 HighestAvailable。
- `DATA_ROOT`、`OUTPUT_ROOT`、Shadow、BankTaiwan、repository Paper、私人持倉與 model/research root 各自盤點，不以 `OUTPUT_ROOT` 或檔案存在推斷其他 root。
- 使用者帳戶、Paper／私人資料與 model lineage 需要 owner 的來源／帳本／manifest／hash pins；模型權重單檔不足以證明 source/account、PIT、cutoff 或使用資格。
- DPAPI/native credential 綁定機器與帳戶，舊機狀態不能靠複製檔案搬移。新機需由可信流程重新註冊／授權；不可複製密碼、token、broker credential 或 Codex auth/session 檔。
- 查詢拒絕或可見範圍不足時記 `unknown`；不要降低 gate、改 ACL 或把私人資產置換成空資料庫。

## 搬機順序與差異處理

逐步執行[機器啟動 Runbook](MACHINE_BOOTSTRAP_RUNBOOK.md)：

1. 舊機匯出清冊與 task XML 備份，記錄 assets、clock、model pins、Codex cron／heartbeat 的實際狀態。
2. 停止要移交的舊機 writer 並取得可核證據；manifest 的 `old_machine_writer_stopped` 是布林欄位，設為 false 或缺少證據時不要在新機啟用同 lane。
3. 新機選 source／portable GUI，設定自己的 `repo_root`、roots、timezone，依 owner 授權移交資產；不搬 venv 或 credentials。
4. 將 manifest 的 `schedules[]` 作為 desired、`observed_schedules[]` 作為新機實際讀回，逐項比較 task identity、platform、wrapper／argv、working directory、timezone、principal 和 enabled state。
5. `scripts/document_control.py bootstrap-plan` 只唯讀檢查／輸出 JSON 計畫，不能安裝、搬資料、寫設定或註冊排程。差異、pending 和 error 修正後可再產生計畫；plan 可重複讀取，不表示 schedule writer 已證明冪等。
6. 操作前核對 owner 是否已授權這份完整、具體的變更清冊。清冊逐項列 before／after、owner、停舊／啟新順序、風險及回滾；一份授權可涵蓋清冊列出的完整範圍，不必每個 task 重複詢問。尚未授權時先交付可審查 plan；超出清冊或出現高風險新差異才另行確認。一個 writer/lane 一次切換，不可雙機同時寫入。
7. 排程設定 readback、第一次自然 run 和下游 consumer readback 分開驗收；自然 run 前不能宣稱該季節、時區或 lane 已驗收。

Manifest 公版欄位與範例見 [`examples/machine_bootstrap_manifest.example.json`](../../examples/machine_bootstrap_manifest.example.json)。私有本機 manifest、帳戶、絕對私人路徑和 credential 不得提交進 repository；task 狀態和計畫位置由工具實際回報的 `output/tasks/` 任務目錄核對。

## 日常核對與自然 run 驗收

唯讀 audit 用 [`scripts/inspect_scheduled_task_registration.py`](../../scripts/inspect_scheduled_task_registration.py) 核對完整 task name/path、State、Enabled、LastRun／LastResult、NextRun、action、argv、working directory、trigger、timeout、電源／retry 及 dispatcher mapping。CIM、COM、schtasks 權限錯誤代表查詢環境失敗，不代表 task missing；能讀幾項也不代表全表完整。細節見[全排程唯讀稽核 Runbook](BALDR_SCHEDULED_AUDIT_RUNBOOK.md)。

每次驗收沿同一 identity 建立 `task → producer → status → immutable terminal/receipt → artifact → consumer readback` 路徑。latest status 只用來定位；核 exact run/date、parent/hash、terminal 和下游 readback。`Task Ready`、`LastResult=0`、exit 0、heartbeat 回報、status receipt 存在或檔案時間更新都不足以單獨宣稱自然成功。

後續開發來源版可在「系統狀態」明選「決策證據擷取」展開詳細；Runtime 與 Workbench 共用同 run 收據／原件核驗，缺件或孤立 passed 不計成功。逾時的保存結果若未知，須先核原 DB／receipt，不能由狀態文字推定沒有寫入而重跑。操作與診斷見[手冊§11](APPLICATION_MANUAL.md#11-系統狀態與決策擷取終態)。Increment56 當時只驗隔離終態、模擬逾時事件與正常畫面新程序讀回；迄今未實跑120秒超時，也尚未驗收正式自然 Task 的完整出口。原期限、重試授權、共用鎖與已停用 maintainer 狀態保留。

開發來源的詳細欄位另會顯示「時間用途」與「共用資源等待」。即使同次 `passed`、snapshot 已保存、Evidence 已寫入，若顯示「收盤後研究；不具開盤前或自然證據資格」，這份結果只能依研究用途閱讀；等候時間用來定位排程衝突，不能改寫結果的可得時間或成熟資格。10/15 的唯讀核對正是此情形：05:25 啟動的擷取等鎖約70分鐘，06:35 以 `eod_research` 完成；同時段 Raw/PIT 的 current-stock cycle 用相同共用鎖，Raw/PIT 父 run 最終仍被歷史來源版本守衛擋下。兩個 Task 的 LastResult=0 均不取代各自終態。具名來源 SHA、收據與受影響驗證見[Increment91 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md)；固定試用版90尚未包含此開發來源畫面，正式 Task 未更動。

對 Paper／Forward，保留其共同 08:25 wakeup 與 08:30 readiness/cutoff 的不同角色；未到 cutoff、holiday、`waiting_for_taipei_cutoff` 或 `completed_with_pending` 不能結案成成功或自然成熟。對 recommendation learning、Forward outcome、promotion 與 model shadow，source／樣本不完整或未到 maturity 保持 pending，不從工程試跑、舊 latest 或離線 replay 增授自然 credit。Forward horizon 若只缺少晚於 calendar cache as-of 年度的官方市場行事曆，應標成等待未來官方行事曆／`insufficient_future_data`；不得推測該年度休市或交易日，亦不得當作 matured outcome。當前或過去年份行事曆缺失仍 fail closed，須查明來源。

G9 recommendation snapshot 在完整篩選非空 cohort 且 `eligible_symbols=[]` 時，可記錄 `recommendation_learning.status=no_work`：需同時驗證 requested／eligible／missing／degraded／excluded 的名單與計數、canonical cohort hash、當次 stdout SHA、result ID、決策日期及既有 G6 terminal pin。這是無候選時不啟動 learning child 的正常終態，G9 parent 以 `passed_with_warnings` 收尾；空名單缺乏完整 cohort／hash／同次 identity 證據仍維持失敗，非空 cohort 仍走原 learning 與 readback 路徑。

### 精確重算既有 Forward outcome

`scripts/scheduled/run_scheduled_forward_outcomes.py` 可重複帶入 `--event-id <exact-id>`，把計算限定在明列事件；最多 800 IDs，明確 allowlist 不可被 `--max-events` 截斷。可再用 `--windows` 限定期限，日期參數依 event 的 `decision_date` 篩選。先在隔離 output root 做 dry-run，確認 `events_scanned` 等於指定且仍存在的事件數、期限與 warning；正式 production DB 更新只能走此排程 writer、共用 reservation lock、明確 `--confirm --allow-production-db-confirm`，不得用一般 calculator 或直接 SQL 寫表。寫入前建立可還原副本並驗證其完整性；完成後比較 before／after，確認只有 allowlist × 指定 window 的 outcome 自然鍵改變。狀態為 `ready` 不代表來源品質合格：缺企業行動、交易限制、PIT／時間證據等 warning 仍須保留，不能藉重算授予 Gate、ML 或正式來源資格。

## lane 操作入口

| Lane | 使用者入口 |
|---|---|
| Quick 更新與 freshness | [資料與市場研究手冊](manuals/DATA_AND_MARKET_RESEARCH.md) |
| Recommendation、forward outcome 與 calibration shadow | [推薦與 Research Lab 手冊](manuals/RECOMMENDATION_AND_RESEARCH_LAB.md)及[排程唯讀稽核](BALDR_SCHEDULED_AUDIT_RUNBOOK.md) |
| Paper EOD／Portfolio、持倉與成本 | [觀察清單與持倉手冊](manuals/WATCHLIST_AND_PORTFOLIO.md) |
| ML shadow／自然 evidence | [ML Shadow 推論操作 Runbook](ML_SHADOW_INFERENCE_OPERATIONS_RUNBOOK.md)及[歷史 ML Shadow Runbook](HISTORICAL_ML_SHADOW_RUNBOOK.md) |
| PIT、正式 sidecar／repair | [PIT 歷史資料修復 Runbook](PIT_HISTORICAL_DATA_REPAIR_RUNBOOK.md) |
| Weekly collection | [V2.2 Weekly Review Runbook](V2_2_WEEKLY_REVIEW_RUNBOOK.md) |

舊排程日記、逐次 error、特定 QA 時點和全部私有路徑已移入[歷史封存](../09_archive/README.md)，以原件追溯時不可取代當前主機讀回。回滾前先停止新機 writer、保存本輪 XML／diff／產物，再逐項撤回本次變更；確認新機停止後才能另行授權恢復舊機 writer，避免雙寫。

2026-12-30 基本面獨立恢復工作以固定台北 `15:30 +08:00`（正式季報直接列）與 `19:00 +08:00`（月營收、現況財報、公告漏窗）觸發，皆採 Interactive／Limited、StartWhenAvailable、IgnoreNew、1 小時上限；逾 safe window 補啟動會延後至下一自然日。新主機可由 guarded registrar 整合清冊建立，個別補登記使用 `scripts/scheduled/register_fundamental_recovery.ps1 -PlanOnly -Kind DirectStatements` 或 `MonthlyAndSources` 先查計畫。確認清冊及實際受控自然收據，不強制啟動。正式缺漏追加僅限 Owner 核准、官方原件及報表語義／時間證據完整的缺失鍵；其他資料維持既有權限。詳 [基本面恢復工作](BALDR_AUTOMATION_COMMON.md#基本面缺漏自然恢復台北-1900)。
