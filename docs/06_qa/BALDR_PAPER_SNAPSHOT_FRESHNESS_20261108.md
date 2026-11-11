# Paper snapshot freshness（2026-11-08）

## 範圍

Paper Portfolio readiness read model 增加 snapshot decision-date freshness，並在 Portfolio summary/detail 分開呈現 freshness 與結構 readiness。以台北時區 08:30 cutoff 和離線官方交易日曆計算預期 session；狀態為 `current`、`stale`、`unverified` 或 `candidate_only`。不讀寫正式資料，不啟用排程，不授予 formal credit。snapshot 不保存逐持倉 mark-data session，因此該 freshness 無法獨立核驗。

## 驗證

所有命令由單一 Windows Job 順序執行，已讀回 8 GiB committed-memory 限制、12 個 process 上限；啟動前可用實體記憶體約 21.5 GiB，Job peak committed 約 1.62 GiB。無強制清理，子程序退出後 Job 無存活 PID。

| 檢查 | 結果 |
|---|---:|
| Paper readiness + Portfolio UI focused tests | 130 passed |
| 必要 Workbench UI tests | 109 passed |
| `qa_validate_update_tab.py` | 25 passed、0 failed、4 skipped |
| 變更 Python 檔 `py_compile` | passed |
| Repo-wide mypy | failed：8 errors / 5 files |
| `document_control check --context-metadata` | failed：既有文件含多個越界 output 連結 |

Repo-wide mypy 報錯位於 `app_module/task_scheduler_receipt_binding.py`、`app_module/gate2_operation_day_package.py`、`data_module/portfolio_ml_dataset_assembler.py`、`data_module/ml_arena_forward_capture.py`、`data_module/ml_arena_odl_capture.py`。這些檔案未在本次修改；ML arena 工作檔保持原狀。

Document-control 的 route/context/check 首輪因 Windows cp1252 輸出繁中而退出；修正 runner UTF-8 環境後，最終 check 能完整輸出，列出 `decision_research_portfolio.md`、`DAILY_SOURCE_SNAPSHOT_CONTRACT.md`、`TRIAL_VERSION_GUIDE.md` 等既有 output junction link 越界。定向測試、Workbench UI、Update validator 與編譯結果不受該文件檢查失敗影響。

完整受控執行日誌和機器可讀收據位於 Codex visualizations 工作區的 `paper-freshness-qa` 輸出目錄；本報告保存摘要以供 repo 追蹤。

## 未涵蓋

- 未讀取正式 DB 核對當前 Paper snapshot 或逐持倉報價日。
- 未操作原生 GUI；無 Owner UAT。
- 未證明 Windows Task Scheduler 的自然啟動或正式產品 Gate 狀態。
- 月營收／季報 P1-B 僅完成靜態接線追蹤，尚未逐筆核對正式資料。

## 2026-11-09 後續核對

修正 `paper_scope_relocation` 對 state-head manifest 的路徑比對：head 記錄與 current state DB、seed manifest 都位於 `F:\Min\Python\Project\BaldrStorage\repo-output` 實體落點；驗證器先前錯拿 repo 邏輯 junction 路徑比對。只讀 relocation verifier 現在通過，仍回報 `formal_credit=false`、`scheduler_write_authorized=false`，未執行 scope migration。

接著以明確 `decision_at=2026-11-09T08:30:00+08:00` 執行隔離 Paper candidate。結果 `status=passed`、snapshot `paper-main-20261109`、6 positions、`snapshot_semantics=preopen_t_minus_one_mark_to_market`；六個 mark 都可追到 2026-11-06 收盤價。candidate status 仍是 `candidate_only=true`、`formal_credit=false`、`writes_market_database=false`、`broker_execution=false`、`auto_rebalance_allowed=false`。受控 Job 收據 `single_owned_qa_835e6d152de247008846cd294e25a325/receipt.json` 記錄 exit 0、無殘留 PID、Job／child handles 關閉、mutex 釋放。

Readiness service v3 現在從與 snapshot identity 相符的 producer status 逐一解析持倉代碼的 T-1 價格日期，並以離線官方交易日曆核對預期 session；資料只進 read model，不新增逐持倉 UI 日期欄。11/09 candidate 的 readback 為 snapshot `freshness_status=candidate_only`、mark-data `candidate_only`，expected／observed session 均為 `2026-11-06`；producer receipt 與逐檔行情日期一致。週報仍因隔離 benchmark DB 缺少觀測而 `not_computable`，readiness 為 `partial`，不影響對 snapshot／mark-data session 的日期判讀。

因此 repo 隔離 Paper snapshot freshness 已到 2026-11-09 決策日，且 T-1 資料日是 2026-11-06；正式 `FA_Data` Paper DB 仍停在 2026-09-07、正式排程 status 仍停在 2026-09-07。Health read model 的 2026-11-06 資料與 11/08 blocked status 也尚未變成正式 baseline。未變更正式 Paper DB、正式排程或持倉／成交輸入，仍需各自資格與 Owner review。

新增 regression 之後，Paper relocation、Paper readiness、月營收 backfill、availability、document-control 與 gate tests 共 **135 passed、1 skipped**；相關變更檔 `py_compile` 通過。限定 6 個非 ML Python 檔以 `mypy --follow-imports=skip` 檢查為 0 errors。全 repo mypy 仍有既有 ML arena errors，未修改 ML 檔。

<a id="2026-11-09-官方日曆與paper-readiness複核"></a>

## 2026-11-09 官方日曆與 Paper readiness 複核

### 隔離官方日曆快取

2026-11-09 以 repo 既有 `capture_official_trading_calendar_cache.py` 對 TWSE `holidaySchedule` 發出一次有界 GET（queryYear=115、timeout 10 秒、單次嘗試），HTTP 200；完整 365 日年度表保存於 `output/paper_execution_eod_replay/calendar_cache/twse_holiday_schedule_2026_20261109_candidate.json`。原始回應 SHA-256 為 `7644c1a8af784c09f54670fd7413f536b13eb76c54d658058e8873d1aee32117`，快取檔 SHA-256 為 `c744e83f4e073c811e906cb70554c9935eac80da47827899fd734ea7a250117e`；捕獲時間 `2026-11-09T05:06:56Z`，有效至 `2026-11-16T05:06:56Z`。Hash-bound cache 離線讀回確認 2026-11-06 與 11/09 均是年度表預定交易日。年度表只涵蓋預定休市，沒有保存臨時休市公告，因此不把年度表寫成完整 emergency-closure evidence。

受控捕獲收據 `single_owned_qa_3808c2ec16294419acb2413d58b7d706/receipt.json` 記錄 exit 0、8 GiB／12 processes Job limits 讀回通過、無殘留 PID、handles 關閉、mutex 釋放。只新增隔離 output cache；正式日曆／市場 DB、Paper、排程均未寫入。

### Readiness 與正式／候選帳本差異

以新 cache 明確注入 `OfficialTradingCalendar` 重讀 repo 隔離 Paper candidate：readiness=`ready`、`weekly_report_status=ready`、`benchmark_ready=true`、benchmark 47 observations（2026-07-12 至 2026-11-09）。Paper snapshot 仍是 `paper-main-20261109`、6 positions、總值 `487226.11`；六檔預期與實際標記行情日期均為 2026-11-06。Freshness 仍是 `candidate_only`，原因含 producer `candidate_only=true`，不是正式資料資格。只讀受控收據 `single_owned_qa_237f880ae4914a538ae13ea8991263fd/receipt.json` 退出碼 0。

為判斷能否將 freshness 寫回正式 Paper，另以正式 `FA_Data` 的 Paper DB 做 SQLite online backup 至隔離副本，在副本上執行 2026-11-09 append-only writer 預演；正式輸入 DB `quick_check=ok`。預演使用正式 baseline 與正式資料根的預設 ledger 路徑；該正式路徑不存在、`PAPER_EXECUTION_LEDGER_DB` 未設定，故沒有 ledger transition，產生 3 positions、總值 `474600.00`。正式 Paper DB 仍只有 27 snapshots 至 2026-09-07；repo 隔離候選則有 6 positions 和 8 筆候選成交事件。Readiness 對兩軌的狀態／日期不能證明這些候選成交可轉成正式成交。預演只寫隔離 SQLite 副本與暫存 status，不改正式 DB；受控收據 `single_owned_qa_84dfb79ad8464cdb937e03c3cbf5e629/receipt.json` 退出碼 0。

因此本輪**沒有**執行正式 Paper append、沒有複製候選成交至正式 ledger、沒有改 Scheduler 或 formal credit。要安全更新正式 Paper，需先對帳 8 筆隔離成交事件是否屬於正式 Paper 持倉事實，以及正式 ledger 的權威位置／遷移界線；不能以 6-position candidate 覆蓋 3-position formal snapshot。Health 尚無 11/09 正式 baseline。原生 UI／Owner UAT 未執行且不在本項範圍。

#### 2026-11-09 隔離 execution receipt 精確核對

唯讀核對隔離 receipt `output/paper_execution_eod_replay/receipts/paper_execution_2026-09-08_9330c91d89344056_20260908T130006868388Z.json`：它綁定 2026-09-07 決策／推薦 `scheduled_rec_20260907_051003`（來源推薦檔 SHA-256 `9330c91d8934405629d9f4f48d2c1a239741f1d886a71bfc75d4086fa33df165`）、2026-09-08 執行候選與 8 個 fill IDs；候選檔 SHA-256 `a7fb956133cb5af62dc644f5db0a23c9ee2c7ad24cf2def97a1b75efef2ca987`。8 筆結果為 6 filled、1 partially filled、1 rejected，已追加並唯讀讀回隔離 ledger。Receipt 同時明示 `candidate_only=true`、`formal_credit=false`、`execution_event_time_proven=false`、`writes_formal_controlled_paths=false`。因此精確候選事件範圍可辨識，但不能因此認定正式執行時間、正式成交事實或正式 ledger append 已獲證明；正式可安全追加範圍仍為 0 筆。

### 官方 MOPS 公告端點嘗試

另嘗試以 repo bounded fetcher 對 MOPS `t05st01` 取得 2330／民國 115 年公告清單，單次請求因執行環境 DNS 無法解析 `mopsov.twse.com.tw` 而失敗，沒有保存原件，也沒有資料寫入。web 工具亦不能開啟該 MOPS URL；不能以第三方公告時間替代官方原件。這不改變 `2330/2026-Q2` 正式季報列數仍為 0 的狀態。

### 2026-11-09 Task Scheduler 自然執行 readback

唯讀 Windows Task Scheduler readback 確認 `baldr-paper-portfolio-daily` 位於根工作目錄 `\`、已註冊且 enabled，日觸發時間為台北 08:25。最近自然執行為 2026-11-09 08:25 台北時間（Pacific 2026-11-08 16:25），`LastTaskResult=2`；launcher terminal receipt `output/scheduled_launches/baldr-paper-portfolio-daily/20261109T002501630688Z-066bea62/terminal.json` 同記 exit 2，`stdout.bin` 的 blocker 是 `isolated_paper_preopen_failed:ValueError:paper_scope_relocation_rejected:state_head_target_path_mismatch`。因此該次自然 run 不能作成功證據。

較新的隔離狀態檔已記錄 `paper-main-20261109` candidate snapshot `passed`（6 positions），但未找到新的自然 Task Scheduler 成功 terminal receipt 將此狀態綁定至 task instance。現況的唯讀 relocation verifier 另已成功，proof SHA-256 `sha256:98ecd06748f165dd587d783b0193593f08f562097d33040e29886fad2881429b`；受控 receipt `.codex_task/tasks/nonml/root/single_owned_qa_999a54921a62436cb74e2f04cd64d93e/receipt.json` SHA-256 `17653d245f5e142fe6f1e09122559f3fd90531a00328347eb2df0e617dd1ddca`，欄位 `activation_written=false`、`formal_credit=false`、`scheduler_write_authorized=false`。此證據只說明目前 relocation inputs 可唯讀核實；不重寫歷史 task exit、不做 activation、不授正式信用。

### 2026-11-10 Paper EOD retry 最新自然終態讀回

唯讀讀回 `F:\Min\Python\Project\BaldrStorage\repo-output\paper_execution_eod_replay\terminal_receipts\89c5415b6139497fa9544d69f6d080e8.json`（SHA-256 `baf1c3c742392878a8438fa1cb7c55f4daa7ec87c627ab0dfa3e64ba7aa39859`）：`baldr-paper-execution-eod-replay-daily` 於 `2026-11-09T14:00:03Z` 開始、`14:00:42Z` 結束（台北 22:00），Task 狀態 `failed`、exit 2、`failure_code=paper_execution_failed`。同次 dependency-gate receipt `dependency_gate_20261109T140003099507Z_attempt1.json` 為 `ready_with_warnings`、`ready=true`、無 gate blockers；正式行情日為 2026-11-09。Wrapper 的 catch-all 將執行例外折成通用 `paper_execution_failed`，terminal receipt 沒保留底層 exception，因此無法僅由此收據判定 EOD replay 失敗根因。這是與 08:25 `baldr-paper-portfolio-daily` 不同的自然 task；不代表隔離 `paper-main-20261109` candidate 已發布或正式 Paper 有更新。重查正式 Paper snapshot 檔時間仍為 2026-09-07，candidate 仍為 6 positions；目前沒有新的正式 snapshot 或 execution ledger row。正式 Paper DB 未寫入。

2026-11-10 再唯讀檢查該次 run 可用輸出：EOD `terminal_receipts` 只有上述終態，沒有同 run 的 stdout／stderr 或 candidate run 目錄；EOD `receipts` 最近的檔案時間為 2026-10-20，`scheduled` 下也沒有 EOD 專屬執行輸出目錄。因此 11/09 根因無可供事後擷取的原始日誌；新加入的受限診斷欄位須等待 11/10 22:00 台北自然重試產生新終態才能提供例外類型。未手動執行或觸發排程。

<a id="2026-11-10-paper-launcher-候選終態讀回"></a>

### 2026-11-10 08:25 Paper launcher 候選終態讀回

只讀核對 2026-11-10 08:25 台北自然執行鏈：Task Scheduler Operational events 100／200／201／102 記錄 task `\baldr-paper-portfolio-daily` instance `{64912efd-d154-4790-9764-8396326aceaf}`。事件記錄 ID 89918／89919 於 `00:25:01.5658191Z`／`00:25:01.5658211Z` 啟動 task/action，ID 89940／89941 於 `00:30:24.3001007Z`／`00:30:24.3003455Z` 記錄 action return code 0 並完成 task。對應 launcher `output/scheduled_launches/baldr-paper-portfolio-daily/20261110T002501614340Z-56c6e877/terminal.json` 記錄 `00:25:01.614340Z` 至 `00:30:24.289627Z`、exit 0；開始相差 48.5 ms、完成相差約 10.5 ms，Task Scheduler action 是本機 `.venv\Scripts\pythonw.exe`，因此自然 task instance 到 launcher 終態已由時間、task path、action 與 exit 結果綁定。完整 event XML 與相關收據 digest 保存在 `.codex_task/tasks/nonml/root/paper_task_scheduler_binding_20261110.json`，SHA-256 `20bf6ebd5a40bb4fbab60259837543a6919f37e46758227d7df37bea3fafa61c`。

該次 pipeline status `passed`，決策日 `2026-11-10`，隔離 snapshot `paper-main-20261110` 成功 append，6 positions、總值 `502276.11`，六筆診斷 mark-data 日期均為 2026-11-09；交易日曆驗證為開市。輸出仍明確標記 `candidate_only=true`、`formal_credit=false`、`writes_market_database=false`，寫入範圍為 repository isolated Paper snapshot；正式 Paper DB／市場資料未寫。`pipeline_success_claimed=false` 是 generic launcher 收據契約欄位，不否定 Task Scheduler event 已確認的 action return 0，也不代表 formal freshness 通過。此前 Task Scheduler API／`schtasks` 讀取失敗已由事件紀錄補上自然執行綁定；無手動觸發。此證據關閉「此次是否由自然排程啟動」的不確定性，但不將 candidate 升格為 formal credit、產品 Gate 或 Owner UAT。

另唯讀讀回 Task Scheduler 根目錄定義：`baldr-paper-portfolio-daily` 已啟用，action 為本 repo `.venv\Scripts\pythonw.exe`，arguments 為 `run_scheduled_cmd_hidden.py --task baldr-paper-portfolio-daily`，working directory 是 repo；`LastRunTime=2026-11-10 08:25:01 台北`、`LastTaskResult=0`，下一次為 2026-11-11 08:25 台北。定義讀回保存於 `.codex_task/tasks/nonml/root/paper_task_scheduler_definition_20261110.json`，SHA-256 `096f3b953dec603a22a67a8de67bbd2bd61b19a6f8f7a7111810a729c9053c38`。這與 Operational event instance 和 launcher receipt 相互吻合；仍只證明自然 candidate pipeline 執行，不授予正式資料／freshness credit。
#### 2026-11-10 EOD retry 失敗診斷補強

修正 `scripts/scheduled/paper_execution_retry_runner.py` 的最外層 catch-all：後續 failed terminal receipt 與 status payload 會新增受限的 `failure_diagnostics`，只保留例外類型與整數 `errno`／`winerror`；不保存例外訊息、檔案路徑或 traceback。同步修正 `app_module/daily_operations_receipts.py` 的精確收據契約，僅接受 `failed` 狀態下同時出現在外層與 status payload 的這組欄位，並讓唯讀轉接器回傳診斷。既有 11/09 收據仍是通用失敗碼，不能追溯還原根因；本次程式變更也沒有執行 EOD replay、沒有觸發排程或寫入 Paper 資料。

定向驗證：兩個變更 Python 檔 `py_compile` 通過；`tests/test_paper_execution_retry_runner.py` 與 `tests/test_daily_operations_receipts.py` 共 **40 passed**。受控 Job 收據 `.codex_task/tasks/nonml/root/single_owned_qa_251b891b0b6e4ce8b8e7de0f2f1efaf2/receipt.json` SHA-256 `1c2afa3a557197ddfdb9dc301f2d1b15a439563fecea3eacff0907ada2f2db4f` 記錄 exit 0、8 GiB／12 process 上限 readback 通過、剩餘 PID 為 0、handles 關閉及 mutex 釋放。限定 `mypy --follow-imports=skip --no-incremental` 對兩個變更來源檔為 0 errors；收據 `.codex_task/tasks/nonml/root/single_owned_qa_953a378c3822460c96044023bfbb5947/receipt.json` SHA-256 `e9da9fa38cd6dd28d032efed6832cc3c5d00d46efb2289332ecc2ba8cd10a1d0`。`tests/test_daily_operations_status.py` 有 54 passed、22 failed；失敗均在受限測試暫存根上 `Path.resolve(strict=True)` 遭 Windows 沙盒回 `WinError 5`，包括單一 Paper terminal projection 案例；直接讀回的失敗原因是 `receipt_unverified` 路徑權限錯誤，故該套件本輪未能驗證。首次測試 runner suite 另有 17 個同類暫存路徑權限失敗；將 basetemp 固定在可寫區後，舊版 runner suite 21 passed，之後以 40-case 組合收據作為最終相關驗證。這只改善下次失敗診斷；該紀錄當時仍待 08:25 收據，後續已由前述 Task Scheduler Operational events 綁定自然執行；輸出仍是 candidate-only，正式 freshness credit 未取得。

2026-11-10 再單獨重跑 `tests/test_daily_operations_status.py`，並分別將 pytest `--basetemp` 指向 repo `.codex_task` 與授權的 Codex visualization writable root，兩次結果均為 **14 passed／22 failed**；22 個失敗仍是 `scripts/audit_daily_operations.py::_resolve_receipt` 對 pytest 建立的 `tmp_path` 呼叫 `Path.resolve(strict=True)` 時收到 `PermissionError [WinError 5]`，不是放寬測試即可解決的斷言差異。受控 Job receipts：`.codex_task/tasks/nonml/root/single_owned_qa_f0accdd87b50410d9b40414251af5e24/receipt.json` SHA-256 `6de0bd653897a952d58f5202769ac1d4359d3b9cbcc5e1668024ed4e37e3c9d9`；`.codex_task/tasks/nonml/root/single_owned_qa_d523087252d4485cbed9502c9b2b2014/receipt.json` SHA-256 `b94aa9bdb8180acc42ac340b4b6d6b6f05d7a80a55d260d9e8c03e3e1ee08426`。兩輪皆無殘留 Job PID、未強制清理；因此只確認錯誤可在兩個允許寫入根重現，整合套件仍未通過。

為區分測試本身與沙盒路徑限制，之後以同一 root-owned Job／8 GiB／12-process 上限在檔案系統沙盒外重跑 `tests/test_daily_operations_status.py` 與 `tests/test_daily_operations_receipts.py`，合計 **55 passed**。受控收據 `.codex_task/tasks/nonml/root/single_owned_qa_06ad4c5a13594bddbc21ac88aa008181/receipt.json` SHA-256 `8c48e1e11ca5dc841b91dcf7b7fd3088dda2234a140cd54213b287386373dea8` 記錄 exit 0、Job 無殘留 PID、未強制清理；故前述 22 個失敗確認為沙盒 `tmp_path.resolve(strict=True)` 的環境限制，不是這兩個測試檔的程式斷言失敗。


#### 2026-11-10 EOD retry Task Scheduler definition readback

唯讀讀回根目錄 task `baldr-paper-execution-eod-replay-daily`：`enabled=true`，action 為 `cmd.exe /c scripts/scheduled/run_paper_execution_daily_isolated.cmd`；最近執行為台北 2026-11-09 22:00、結果 2，下一次自然執行為台北 2026-11-10 22:00。Task definition 證據 `.codex_task/tasks/nonml/root/paper_eod_scheduler_definition_20261110.json`，SHA-256 `40b116a3766f98bf518ffd686c4035eb0f7aab80ca6c3cc9c510200f5be2a41b`。這只確認預定自然重試已啟用；沒有手動觸發，也不能預判今晚的終態。
### 2026-11-09 Paper snapshot／ledger 唯讀正式對帳

受控唯讀對帳於 `2026-11-09T19:47:42Z` 重新檢查正式 Paper DB 與隔離 candidate ledger，兩者在查詢前後 hash 均未變。正式 DB 的持久最新快照為 `paper-main-20260907`（決策日 2026-09-07、現金 `341000.00`、總值 `487600.00`、3 個持倉：1418／1536／1615）。此前 `474600.00` 是在正式 DB online backup 隔離副本上執行 11/09 append-only writer 的模擬輸出，沒有 ledger transition，不是已保存的正式 snapshot。

### 2026-11-10 非 ML mypy 重新核對

針對本任務非 ML 範圍重新執行 repo mypy 命令（`ui_qt app_module data_module analysis_module backtest_module decision_module portfolio_module runtime`）：檢查 1,171 個 source files，剩餘 **6 個錯誤全落在 3 個 ML 檔案**（`data_module/ml_arena_forward_capture.py` 3 個、`data_module/ml_arena_odl_capture.py` 2 個、`data_module/portfolio_ml_dataset_assembler.py` 1 個），本任務排除 ML，未修改這些檔案。前一輪報告的 `app_module/task_scheduler_receipt_binding.py` 與 `app_module/gate2_operation_day_package.py` 兩個非 ML mypy errors 現在以 `--follow-imports=skip --no-incremental` 對兩檔獨立重驗為 **0 errors**；相應的 `tests/test_task_scheduler_receipt_binding.py` 與 `tests/test_gate2_operation_day_package.py` 共 **33 passed**。全 repo 命令仍以 ML errors exit 1；受控 Job receipt `.codex_task/tasks/nonml/root/single_owned_qa_fc70d9a176d7488fa31e871a20d66733/receipt.json` SHA-256 `bfe5195b81b0eb41ddaa86d0988452ab3fdedbbf29abe9c52b02eac01f1a70d9`，聚焦非 ML receipt `.codex_task/tasks/nonml/root/single_owned_qa_1bfc506521774e9db985ccdfa6e9f290/receipt.json` SHA-256 `91d84d465c88d3f46a9235303377881f0f502f1280dd56a50c2166fb4d0e5f31`，定向測試 receipt `.codex_task/tasks/nonml/root/single_owned_qa_b686b02f6c9542998a5864249a0173da/receipt.json` SHA-256 `058267c1c84f075653a0f41d0c0f5b2bfc61a234dc5dc5fdb68ef464efec0a9f`。三次均讀回 8 GiB／12-process 上限、Job 無殘留 PID、無強制清理；此項未代表產品 Gate 通過。

隔離 ledger 的 8 筆 2026-09-08 事件全屬 `paper_daily_execution_delayed_eod_replay_v1`，`research_only=1`、`broker_order_allowed=0`、`auto_rebalance_allowed=0`；包含 6 filled、1 partially filled、1 rejected。執行收據明示 `execution_event_time_proven=false`、`candidate_only=true`，正式 DB schema 也沒有 trade ledger table。因此可安全追加至正式帳本的成交事件仍是 **0**；不能從候選事件推出正式 6-position 持倉。

完整 SQL、查詢模式、正式／候選資料庫 hash、8 列狀態及來源檔案 hash 見 [唯讀對帳收據](../../.codex_task/tasks/nonml/root/paper_snapshot_ledger_reconciliation_20261109.json)，SHA-256 `cf9ade2e0861d3ed31ac5cd785f6ad6ed13b561cbbb03c299a056243993a98b9`。

### 2026-11-10 10:00 台北 Paper event source capture queue readback

唯讀讀回 `output/paper_execution_eod_replay/scheduled/paper_event_source_capture/latest_status.json`：8,542 bytes、SHA-256 `c93eaf45cd93d01ff3643fcfb5db70ce3cde6482254a40c8f296038269a66005`，狀態為 `waiting_for_frozen_recommendation`、`selected_path=null`。狀態列出 `pending_execution_receipt_invalid`：兩筆 2026-09-07 收據因 `execution_date_missing` 無法驗證；一筆 2026-10-02 收據因 `recommendation_source_unreadable:FileNotFoundError` 無法讀取原 frozen recommendation。這證明當次 event source capture 尚未選到可用來源；**不證明**這是前一晚 EOD `paper_execution_failed` 的根因，因 EOD terminal 仍只保留 generic failure code。

同一候選管線的 2026-11-10 `paper-main-20261110` 雖已自然 append 到 repo 隔離 Paper DB，狀態仍為 `candidate_only=true`、`formal_credit=false`、`writes_market_database=false`；正式 `F:\Min\Python\Project\FA_Data\output\paper_portfolio\paper_portfolio.sqlite` 唯讀檔案核對仍是 28,672 bytes、SHA-256 `a5ba36e358d2634084a271719acc042a4b0d9e8efe0ea52617086ce4aebf6afb`，最後寫入時間 2026-09-07。故隔離候選新鮮度沒有更新正式 Paper freshness。沒有修改正式 DB、ledger、queue receipt 或 Scheduler；未手動觸發 EOD。

#### 2026-11-10 queue source relocation 候選核對

對上述 2026-10-02 invalid receipt 另做唯讀逐檔核對：收據綁定的推薦來源原路徑為 `D:\Min\Python\Project\FA_Data\output\recommendation\runs\paper_frozen_rec_ddd9c16019c84afd990498f5cb2ecc6d.json`，預期 source SHA-256 `d53328408b4cc9d737b5faf8a1651c144c4abc26a9d98a228cca1afef36432ab`。同名檔目前存在 F 槽推薦目錄，3,857 bytes，實際 SHA-256 與收據完全相同；但 `data_module/legacy_recommendation_run_locators_20261022.json` 的受釘選 relocation profile 未列這個 result ID，而 queue resolver 對缺失原路徑只接受有 pinned locator 及 runs DB row 驗證的搬遷來源。這是可追的 source-path/custody 缺口，不是正式成交證據；本次尚未驗 runs DB row 綁定，也未更動 locator、queue 或正式 ledger。兩筆 2026-09-07 calendar-blocked receipts 仍無 `execution_date`；其執行 session 已過，不可補造歷史成交。此路徑發現只提供下一步驗證線索，不能推定已解除 11/10 event source capture 等待狀態或解釋 11/09 EOD generic failure。

#### 2026-11-10 relocation DB 身分複核

唯讀查詢 `recommendation_runs.db` 的 `runs` 表，對 `rec_ddd9c16019c84afd990498f5cb2ecc6d` 精確查無 row，因此沒有可用的 runs-row `data_path` 或 row hash。DB 的 `result_artifact_index` 雖有同一 result ID，但指向不同的 canonical execution artifact；`result_artifact_metadata` 也只有該 artifact 的標籤、時間與 payload hash。這些記錄不等於 frozen JSON 的 `runs` row 綁定。另查 locator profile 與 2026-10-20 migration receipt，均找不到 target result ID 或該 frozen source hash。故目前 F 槽檔案與收據 hash 相符，只能證明當前副本 bytes 相同；缺少搬遷前 custody／row evidence，不能建立受釘選 relocation locator，也不能解除 queue invalid 狀態。未修改 locator、DB、queue、程式或正式 Paper 資料，未跑測試。

#### 2026-11-10 EOD generic failure 可觀測性核對

再讀 2026-11-09 22:00 台北終態原件：dependency gate `ready_with_warnings`、`ready=true`、blocker count 0；終態只有 `failure_code=paper_execution_failed`／exit 2，沒有 `failure_diagnostics` 或 adapter status。`paper_execution_retry_runner.py` 的 `run_scheduled()` 會把 adapter status 放在記憶體結果的 `scheduled_retry.attempts[].adapter_status`，但 `_build_terminal_receipt()` 落盤時只抽取 gate attempt 摘要；只有外層捕捉到未處理例外時才另外保存有限的 exception type／OS code。指定 operational receipt 根目前可見的 EOD execution receipt 最新日期仍為 2026-10-20，未找到 2026-11-09 對應 producer receipt。故現存終態不足以區分 queue、source custody、writer 或其他 adapter failure；10/02 source invalid 仍只是 queue blocker 線索，不能認定為 11/09 EOD 根因。此核對為唯讀，沒有手動重跑或改排程。

#### 2026-11-10 Paper EOD terminal adapter 診斷保留修正

為讓後續自然排程可區分 adapter failure 類型，`paper_execution_retry_runner.py` 現在會在 retry attempt 與 terminal status payload 中保留 `adapter_status`，並從 blocker／queue reason 抽取最多 16 個代碼 token（每個最多 64 字元）。只接受識別字／例外類別 token，不落盤自由文字、檔案路徑或原始例外訊息；既有 terminal 欄位保持不變，新增內容為 optional summary 欄位。`py_compile` 通過；本輪未執行 pytest。這只改善下一輪診斷，**不**補回 2026-11-09 已遺失的 adapter 結果，也不證明 10/02 queue source 是失敗根因。要驗證新欄位實際出現在終態，仍須讀取下一次自然 EOD receipt；沒有手動觸發排程。

#### 2026-11-10 Paper 持倉身份與原始推薦來源鏈複核

唯讀讀回 repo 隔離 Paper snapshot DB：`paper-main-20261110` 的 `source_result_id=scheduled_rec_20260712_051002`；六筆持倉為 1325、1326、1418、1435、1569、1721。原始推薦檔目前存在於 F 槽，實際 SHA-256 `6ea6f50fdbb8c8f82c4e66395fb88b9dd37be704c2bac804f10a98ae1300e5ee`，與 locator manifest 記載的 relocated-file hash 相符；但 locator 的 custody tier 是 `tier3_pre_migration_db_index_only_no_independent_file_sha256`，並無搬遷前獨立檔案 hash。該 7/12 推薦檔只列出 1615、1536、1418，單獨不足以解釋目前六檔。

另以唯讀方式核對 2026-09-08 候選執行收據 `output/paper_execution_eod_replay/receipts/paper_execution_2026-09-08_9330c91d89344056_20260908T130006868388Z.json`（SHA-256 `3db985e85b4ce42c9dd1b795d839f1eaf01ca6b061ad3ddc98d8f7fb90be51eb`）：收據綁定 `scheduled_rec_20260907_051003`，其 F 槽推薦原件 SHA-256 `9330c91d8934405629d9f4f48d2c1a239741f1d886a71bfc75d4086fa33df165` 與收據相符。候選 ledger 的五筆買入代碼／成交數量，分別與 11/10 snapshot 的 1325／2,000 股、1326／1,000 股、1435／1,000 股（3,000 股委託的部分成交）、1569／1,000 股及 1721／3,000 股一致。1418 的當日 3,000 股賣單為 rejected、成交量 0；7/12 推薦原件曾列 1418，但不是其實際入場成交紀錄。因此候選事件能解釋五筆數量快照並指出 1418 仍沿用研究 seed 的線索，不能證明任何正式成交：收據／ledger 標示 candidate-only、research-only，`execution_event_time_proven=false`，也沒有獨立正式 ledger。

候選 Paper DB 的持倉 schema 只有 snapshot、股票代碼、數量、標記價格、市值與權重，沒有穩定 `position_id`、entry date、fill ID 或逐筆來源欄位。正式 Position Health `baseline_20261109.json` 讀回為六筆 `entry_lineage_status=unproven`、`position_id=null`，並逐檔帶有 `paper_position_identity_unproven` 警告；`formal_credit=false`。因此 11/10 自然候選快照成功及五筆候選 fill 數量相符，均不能解除正式持倉身份或 entry lineage 警告。沒有推造 position ID、成交日期或成本，也沒有修改正式 Paper DB、正式 Health baseline、ledger、locator 或排程；此缺口仍需可驗證的逐筆來源／entry 事件及其 custody 才能收斂。

#### 2026-11-10 隔離 Health builder coverage 路徑修正與當日讀回

追查一次候選 Health 刷新時發現 `scripts/run_position_health_daily.py` 將 daily `--status-path` 同時餵給 `PaperPositionIdentityProvider` 當 snapshot coverage status；但 identity contract 要求 `scripts.scheduled.run_paper_portfolio_daily_isolated` producer。daily producer 與隔離 coverage producer 分工不同，因此原 CLI 得到 `paper_position_identity_coverage_producer_invalid`。修正後 CLI 新增 `--coverage-status-path`，預設與 `PositionHealthDailyRefreshService` 一致，並將同一路徑傳給 service 與 identity provider。變更檔 `py_compile` 退出 0；`--help` 顯示新參數；本輪未執行 pytest。

修正後以 repo 隔離 Paper DB、daily status、isolated coverage status 與 research-only ledger 產生當日候選 Health，輸出放在 `.codex_task/tasks/nonml/root/position_health_candidate_20261110/`（避免寫入 F 槽 junction）。Status 為 `passed`，baseline 為 `fresh`、as-of `2026-11-10`、snapshot `paper-main-20261110`、blockers 0；baseline SHA-256 `004f18d99aeb69736a88b4d58a19a8f992894956b7cecbefd49f4ecb1483e6ae`，status receipt SHA-256 `63cee73ead6d43fbb62fd37a4f5e8ae03fe16e176df7fcd689aa3f10c80fd2a8`。安全界線仍為 `research_only=true`、`formal_credit=false`、`writes_positions_db=false`。六檔的 `position_id` 均未證明，`position_identity_verified_codes=[]`；另有 `previous_health_baseline_missing`，且 daily refresh 不評估 transition。這補出 repo 隔離軌的 11/10 Health baseline，不會更新正式 `F:\Min\Python\Project\FA_Data\output\position_health`，也不滿足 Gate 2 的正式 Health 前置條件。

#### 2026-11-10 候選 Health 前序基線連續性讀回

再以唯讀 formal `baseline_20261109.json`（SHA-256 `36b523968acd2621d60925b78e407af1eb15979b0c2886efc557669dc5ff4379`）作為隔離刷新唯一的 `--previous-baseline`，輸出至 `.codex_task/tasks/nonml/root/position_health_candidate_20261110_continuity/`。候選 baseline `baseline_20261110.json` SHA-256 `f9c1f8e3824910755e5d0bb3c8ba110333fd296ea064fd170d2a81d259b3a9bf`；`latest_status.json` SHA-256 `73c9f6c0697d2d5db8fb8d2ff624fa37bb175fb586a120486b2ab86ef6337937`。Status=`passed`、as-of `2026-11-10`、snapshot `paper-main-20261110`、blockers 0，並在 baseline 內綁定前序 hash；status warning 已不再有 `previous_health_baseline_missing`。baseline 本身仍逐列列出六筆 `paper_position_identity_unproven` 及 `paper_position_entry_lineage_not_verified`，`position_identity_verified_codes=[]`、`formal_credit=false`、`writes_positions_db=false`。這只建立具前序 hash 的隔離日健康檢視，不能解除身份警告、不能評估 transition，也不更新正式 Health status/baseline。

#### 2026-11-10 Candidate Paper snapshot/ledger 全期間重播

新增唯讀稽核腳本 `.codex_task/tasks/nonml/root/audit_paper_identity_candidate_20261110.py`，並產生 `.codex_task/tasks/nonml/root/paper_identity_candidate_replay_20261110.json`。稽核成功確認隔離 snapshot DB 共 48 個快照、候選 ledger 共 8 筆事件；2026-09-08 事件前快照均符合三檔研究 seed（1418／3,000、1536／1,000、1615／1,000），事件後 20 個快照直到 2026-11-10 均可由候選 ledger 重播對上六檔數量：1325／2,000、1326／1,000、1418／3,000、1435／1,000、1569／1,000、1721／3,000。腳本亦核對五筆買入代碼及數量、推薦來源雜湊與候選收據綁定。

身份限制仍未收斂：48 個 snapshot 的 `source_result_id` 指向 2026-07-12 推薦，候選執行收據則綁定 2026-09-07 推薦。核對 `scripts/run_paper_portfolio_daily.py` 後確認每日估值會沿用 `prior.source_result_id`；因此前者是快照層沿用的來源欄位，不是逐持倉 entry source，兩個日期不同本身不能判定來源錯配，反而顯示 snapshot schema 無法單獨表達各持倉入場鏈。候選收據與 ledger 均為 `candidate_only=true`、`research_only=true`、`execution_event_time_proven=false`、`formal_credit=false`；此重播只證明隔離資料內部可對帳，不證明正式成交或持倉 entry identity，不能解除正式 Position Health 警告。重播 JSON SHA-256 為 `55d600d222470279ab41a2b98a5148b77b662a36583917f6093045bca1dc97be`。沒有修改正式 Paper DB、Health baseline/status、ledger、locator 或排程。

#### 2026-11-10 Paper queue 舊收據阻擋診斷與窄幅驗證修正

唯讀讀回 2026-11-10 10:00 台北時間的 `output/paper_execution_eod_replay/scheduled/paper_event_source_capture/latest_status.json`：`waiting_for_frozen_recommendation`，`formal_ready=false`；queue resolver 將兩筆 2026-09-07 日曆未證明收據（均缺 `execution_date`）及一筆 2026-10-02 收據來源路徑失效列為 `pending_execution_receipt_invalid`。兩筆 9/7 收據 SHA-256 分別為 `c1fc9daeab601cdc27cf64248751c98b53bc8c6c30ce6899d40b58cc26beac3c` 與 `48acecf1d4c16be3508e78396b00dbd835fe2b920e11d592525b77e216426014`；同一來源在 9/8 有較晚 `processed` 候選收據，SHA-256 `3db985e85b4ce42c9dd1b795d839f1eaf01ca6b061ad3ddc98d8f7fb90be51eb`。9/7 frozen recommendation 現存 F 槽 bytes 與來源 hash 相符，且 pinned locator 為 Tier 1、綁定搬遷前獨立檔案 SHA；因此可由既有 locator contract 唯讀重驗來源，再由較晚 processed receipt 結案舊 calendar-only issue。這只清理 queue 的歷史錯誤狀態，不為 9/8 candidate 交易增加 formal credit。

10/2 收據 SHA-256 `3dd3589d676e7d3dc8117499b418ba4f4dd5e14086bd619e2239ab936ae06059`；候選檔現存且 hash 與收據相符，收據明示 `late_replay_policy=no_historical_backfill_pending_session_missed`、`retryable=false`、`ledger=null`，blockers 僅為已辨識的 sector archive policy rejection 與 missing capture manifest。其來源 F 槽副本雖與 receipt source hash 相符，locator profile 沒有該 result ID／Tier 1 搬遷證據，故不能以副本修補來源 custody。修正只在原 recommendation path 確實不存在且沒有可用 Tier 1 relocation 時，才允許此精確的無 fill／不可重試／禁止歷史回補終態以 receipt/result projection、日期及 candidate hashes 結案；若原件可讀，仍走完整來源 hash、內容與 schema 驗證。

修正 `data_module/paper_daily_execution_producer.py`：calendar-only legacy receipt recovery 在原路徑不存在時只嘗試既有 Tier 1 pinned relocation；nonretryable no-fill policy rejection 僅在原件缺失且沒有可用 Tier 1 relocation 時，以已驗證的 receipt/result/source identity projection、決策日／執行日與 candidate hashes 結案。原件可讀時仍執行完整來源 hash、內容與 schema 驗證；其他未知失敗、來源 hash 不符、candidate hash 不符、可重試失敗與有 ledger 的收據仍維持 fail-closed。`py_compile` 通過；本輪未執行 pytest。未改任何 receipt、queue、locator、正式 Paper DB、Position Health、ledger 或 Scheduler 設定。此修正尚未由下一次自然排程終態驗證；F 槽 Position Health 輸出目前仍是 2026-11-09，且明列 `research_only=true`、`formal_credit=false`；來源是 repo-output candidate Paper DB，不是已驗收正式持倉資料。六檔 identity 均未證明。

#### 2026-11-10 nonretryable policy receipt 候選身分複核

重新讀取實際 10/2 receipt 與其候選檔。兩者候選 hash 相符；候選內層 recommendation 的 `result_id`、`file_hash`、`content_hash`、`decision_date`、`portfolio_id` 亦與 receipt 的來源與 result recommendation 一致。靜態複核發現原 missing-source terminal 分支此前只驗 candidate bytes/hash，沒有驗候選內嵌 recommendation 身分，因此只要重建一份 hash 自洽但與 receipt identity 不同的 candidate，也可能被當成歷史 policy rejection 結案。

已收窄該分支：當且僅當原來源檔缺失、無 Tier 1 relocation、且符合精確 nonretryable/no-fill policy rejection 時，必須有 candidate 與 result 的 recommendation identity 一致，並同時符合 receipt 的 `source_result_id`、`source_file_hash`、決策日與 portfolio；候選及 result 的 status、execution date、retryability、late-replay policy、formal-credit 與 broker-execution 欄位也需一致。此路徑仍不授予成交或 formal credit。程式 `py_compile` 與 document-control 檢查通過；未執行測試，尚待下一次自然排程驗證。

### 2026-11-10 EOD 自然重試的隔離 scope 驗證失敗

台北 2026-11-10 22:00 自然執行終態為 `907ea2c1f70a4dc5b5f84cb13c7d3cc6.json`（SHA-256 `b5b2edb4f9024dae0e30b4c84fab663bfc28b5232b286505ded7d81f59cebc2c`），狀態 `failed`、exit 2；dependency gate `ready=true`、`blockers=[]`。新增的 adapter 診斷為 `adapter_status=failed`，`adapter_blocker_codes=[isolated_scope_manifest_validation_failed, RuntimeError]`。未產生當次 candidate，正式信用仍為 false；這不是前一輪僅有通用 `paper_execution_failed` 的診斷狀態。

唯讀載入目前 `output/paper_execution_eod_replay/scope_manifest_v3.json`（SHA-256 `d7e7869fa320cdb3e4036a28f992ceb50744bcfabaacd0aa51fd689d9d2793e4`），以執行中的 `_expected_scope()` 與 `_scope_value_matches_relocated()` 比較，結果 `overall_matches=false`。現存 manifest 記錄 source `data_root=D:\Min\Python\Project\FA_Data`，而目前程式常數解析為 `F:\Min\Python\Project\FA_Data`；它亦保留舊 C: repository-output 拼法，現行 `output` 掛載解析至 F: `BaldrStorage\repo-output`。逐欄比較共見 14 項 scope 路徑差異，涵蓋 source、read-only state 及 repository-output 欄位。這與 adapter 的 scope-validation failure 相符；終態只保留 `RuntimeError` 類別與 blocker code，沒有保存原始錯誤文字，故不能聲稱已取得更精確的例外內容。未找到同次獨立 scope-failure detail receipt。

將 D: source 路徑自動改綁 F: 會改變讀取來源根，現有 continuity evidence 不足以將它當成普通 output mount relocation。故本輪沒有改寫／遷移 v3 manifest、沒有新增 v4 scope、沒有改 Scheduler、候選 Paper DB 或正式 Paper DB。要恢復 EOD 候選執行，仍需先明確裁定 repo-isolated EOD 的 source root rebind 與不可變 manifest migration 契約，再以 append-only 新版本及可追溯 receipt 實作；不得覆寫舊 scope 原件。

#### 2026-11-10 EOD scope 根目錄現況與 v4 遷移候選

重查本機路徑後，舊 `D:\Min\Python\Project\FA_Data` 及其中 `sqlite/twstock.db` 均不存在；目前 `F:\Min\Python\Project\FA_Data` 存在，`sqlite/twstock.db` 大小為 4,215,517,184 bytes，排程程式常數亦指定 F:。這證明目前執行環境的根目錄選擇，不證明 D: 與 F: 的行情／baseline bytes 連續。已整理 v3→v4 proposal，固定舊 v3 manifest SHA、預定 16 個欄位差異（14 個路徑欄位、schema 與 scope ID）、新檔 create-only 路徑及 migration receipt；Paper state seed 到目前 F: source 的既有搬遷證據需在實作時重驗，而 market DB 與 baseline 的 D→F continuity 明確維持 `unproven`。proposal SHA-256 `8819b54fdf9b222e7111b00427c6887893dd66602b8dacdf42ce1254604bb94c`，見 [v3-to-v4 migration plan](../../.codex_task/tasks/nonml/root/paper_scope_v3_to_v4_migration_plan_20261110.json)。

目前只產生 proposal，沒有建立 scope v4、改程式、改 Scheduler 或觸發排程；下一步需 Owner 明確授權 D:→F: source-root rebind 與 append-only manifest migration。授權後只保留舊 v3 bytes、create-only 建立 v4 與 migration receipt，不宣稱市場資料／baseline 的歷史 bytes 連續，並以自然排程終態驗證。
