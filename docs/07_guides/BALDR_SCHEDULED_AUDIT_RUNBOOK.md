# baldr 全排程唯讀稽核 Runbook

12/15–12/16 的 Quick／Evidence、Paper、Forward 及資料來源原件位置與續查界線見 [Evidence／Paper 來源查核與接續](../06_qa/EVIDENCE_SOURCE_RECOVERY_HANDOFF_20261216.md)。最新自然排程仍以同次 terminal 與來源收據為準。

### 2026-12-20 Learning、PIT 與 Formal Input

一般 Learning 排程在台北週末回傳 `skipped_non_trading_day` 並保存獨立終態。隔離執行 exit 0，未進入擷取或訓練。四份舊 capture 綁定 D 槽契約，F 槽對應原件均與各自宣告 SHA-256 一致。將四份契約加入既有逐檔雜湊定位清單後，三份仍缺原日曆快取的路徑驗證，10/14 仍缺 scheduled snapshot artifact root。未修改 capture 或降低訓練資格。

12/18 Rule history manifest 已由正式 reader 按原批次時間驗證 `formal_ready=true`。原 Formal Input 終態保留。同日 PIT proof 仍缺 `completion_receipt.json`。隔離執行、唯讀查證及 52 項回歸測試紀錄在 `output/tasks/learning-weekend-20261220/`。

後續深入追查與修復：
- **已修復**：`verify_current_observed_official_calendar_evidence()` 先前以 `resolved_path != requested_path` 直接拒絕專案官方 `output` junction（`<repo_root>/output` → `F:\Min\Python\Project\BaldrStorage\repo-output`）。現僅放行嚴格位於 `repo_output_link` 下且無額外 symlink／junction 之對應實體檔（外部 symlink／junction 仍一律拒絕），並保留 `load_verified_twse_calendar_cache` 與 SHA-256 驗證；四份歷史日曆快取（10/06、10/12、10/14、10/15）於原觀測時間回讀 SHA-256 皆相符。另已將 `BALDR_AUTOMATION_COMMON.md` 舊 `24 項` 清冊文字更正為實際 `25 項（17 啟用／8 停用）`。
- **已查明且不可偽造／不可繞過**：
  - 10/06、10/12、10/14、10/15 四份舊 capture 對應之 `snapshot/source.sqlite` 與 `snapshot/snapshot_receipt.json` 在 `D:` 與 `F:` 皆已不存在（`F:\Min\Python\Project\FA_ML_Research\current_stock_cycles\...` 僅剩 `child_evidence`、`context`、`model` 等檔），且四筆原保存時間均晚於當日 13:30 收盤；10/14 另綁定舊 `snapshot_output_root=D:\Min\Python\Project\FA_Data_Shadow`（其 `recommendation_snapshot.stdout.bin` 57,159B 與 `rec_04110d6467344b4cbee11397d052255a` 在 F 槽雜湊相符）。
  - 12/18 Formal Input stdout 顯示 `formal_rule_history_source_file_missing` 已於同輪 `resolved_preflight_blockers` 解除，剩餘實際阻塞為 `formal_ledger_source_missing`。
  - 12/18 PIT proof 目錄 `6c54c089...`（及另筆 `893c01e0...`）缺 `completion_receipt.json`，依 10/07 規則保留 partial 不補簽；`_proof_file_bytes` 既有 WinError 32/33 有限重讀條件已與 `_read_regular_single_link_file` 的 `{label}_unreadable` 錯誤碼對齊。
  - `ml`、`moomoo-200-risk-lab` 自動化均已 `PAUSED`，`f29ef32b` 已刪除；`575b0731`、`54f70fc3` 保留待 12/21 自然收據驗收後再清理。

### 2026-12-19 週末 TAIEX 基準

12/19 是週六，12/18 是上一交易日。12/19 的 `industry_strength_as_of_fallback:2026-12-18` 記錄正常沿用的行情日，與基準擷取時點缺失是兩個不同狀態。Forward 20 日摘要有 258 筆成熟結果缺公司行動與交易限制的完整來源覆蓋、6 筆缺產業 benchmark，另有 28 筆未到期。保存的 12/15 窗口核對只證明部分事件，ETF 投影只可供該次隔離研究。12/18 兩市分類 bundle 已保存，但設定 proof 目錄仍只有 `config_proof.json` 與 `source_config.json`，缺 `completion_receipt.json`。現況映射仍為研究用途，1228 筆市場範圍排除、3 個未映射類別與 5 個未映射指數應保留原診斷。

完整隔離 Evidence 已以 12/19 原推薦與已保存的 Paper 健康基準重驗，`--sources all`，內外 exit 0、errors 0、blocking gaps 0。child stdout 的 SHA-256 與 bytes 回讀相符，`benchmark_available_at_unrecorded` 已消失。仍有 8 項警告，涵蓋 Forward、產業映射資格及週末採用 12/18 行情日。此輪唯讀使用行情和 Paper 資料庫，隔離目錄只複製小型來源收據與 Watchlist。終態 `output/tasks/weekend-taiex-20261219/full/status.json`，SHA-256 `7550b1d161ae1a7fde17027f795594a5f82f35f6a72442b6c1bab5947c7951da`。

自然 Evidence exit 0，終態 SHA-256 `b5c6b2003519ccf8ef07576970db6e054272cb29f9d70e84750c6e070906342d`。週末 Quick `20261219-41768` 的 `no_explicit_capture` 讓基準時點缺失。產業強度 reader 現於該狀態回讀指定行情日的內容定址收據，沿用原件、CSV、SQLite、收盤值與決策時點驗證。12/18 收據 SHA-256 `f5a13164b0182431319f593d928badab3a4c52e6acf11f1c786b76727e579662` 的實際收盤為 38437.38，首次觀察為台北 20:20:35，historical PIT 為 false。唯讀驗證見 `output/tasks/weekend-taiex-20261219/real/verify.log`，回歸測試 35 項通過。原自然收據保留，完整 Evidence 未重跑。

### 2026-12-18 Quick 月營收研究擷取

自然 Quick `20261218-46884` 核心通過。研究 child 在取得 TPEx HTTP 回應前遇到 `WinError 10054`，exit 2，未產生雙市場候選。原始研究收據 `F:/Min/Python/Project/FA_Data/output/scheduled/data_update_quick/research_capture_receipts/20261218-46884-ae898769ba93435f887c0a1ab1c20959.json` 的 SHA-256 為 `2b1f5c8a00ac5499500b69ca59532ef60e9cf7fd6dde4f35d176c7d349445cd4`。

`data_module/monthly_revenue_research_candidate.py` 現對 TPEx 開啟連線時的重設補試一次，補試 timeout 15 秒，並記錄首次錯誤與實際請求數。測試紀錄 `output/tasks/monthly-revenue-tpex/test/verify.log` 為 13 passed、1 skipped。

隔離候選位於 `output/tasks/monthly-revenue-tpex/isolated/20261218T232914995834Z-3483447790844c828fc9b8bac972105c/`。該次兩市首次請求皆成功，回讀原始檔和候選 manifest 後 SHA-256 與收據相符。

| 檔案 | SHA-256 |
| --- | --- |
| `source/twse.json` | `2b189d647b7f4b910a83b171246efbfb5f93e6c4007092a5eeddeaf43a70a219` |
| `source/tpex.json` | `65de78d852f20d6fc9ee42f5adccb62fa2f10dd3c0b09212d8302759d5ff0d99` |
| `candidate_manifest.json` | `aac593a3746eb00576c961d98d70f3cd18c1ed554aab974de9d929426733faad` |

驗證紀錄在 `output/tasks/monthly-revenue-tpex/live2/verify.log`。隔離候選只供研究。下一次自然 Quick 依原時程核對同次研究 child exit、兩市原件及 manifest 雜湊。

同日官方市場 wrapper `20261218T125001938690Z-3a102ba90c43` 為 `succeeded`，終態 SHA-256 與指標相符。信用研究快照 `output/pit_snapshots/credit_sbl/daily/credit_sbl_snapshot_20261218.json` 的三份原件 SHA-256 均相符，TPEx 11387／11632 的資料日皆為 12/17，TWSE 11680 資料日仍未驗證。G6 最新自然批次仍為 `blocked_source_revision`。

### 2026-12-18 台北盤前排程復原

最終判定 **blocked**。08:22 重用原 bundle 時已通過母體相容性重算，操作權限仍全關閉。設定回讀失敗，`output/qa/pit_cfg_proofs/6c54c08981295f92d045b9917d5d9d416a86b25ea813864f06a15fc49ecac54a` 缺 completion_receipt.json。按 [10/07 復原規則](../06_qa/BALDR_SCHEDULE_REPAIR_20261007.md) 保留 partial，不移除、補簽或重抓。事後同一原件及新建小檔讀取均成功，舊錯誤未記底層代碼，原因未定。後續記錄驗證碼及 Windows 錯誤碼，僅 32／33 分享或鎖定衝突有限重讀，identity 異動仍立即拒絕。測試見 `output/tasks/schedule-check-20261218/qa12/probe.log`，61 passed、1 skipped。

Windows COM 盤點 31 項，23 啟用、8 停用。12/18 08:00 PIT 連線重設，於 08:30 前由原 Task 人工補跑，取得兩市 archive（manifest SHA-256 `be667faf1b8a5b5e24637c1b2b4e4a4e916e62b95129779d6c40a6aa89532da0`）。授權頁與 12/11 存檔僅前端 JS、buildId、動態信箱不同，限定替換後兩份全文 SHA-256 均為 `e15dc96e04bda70bf7d85ab13d41aff102dbd8063d0265c7888ad9c78dfca637`。登錄新版精確指紋，TPEx JSON 逾時補試後取得 `output/formal_daily_publications/pit_denominator/2026-12-18-run-3debba8ff2134ca8/denominator.json`。盤前擷取與 MOPS 首次觀察增加有限傳輸補試，市場狀態 TPEx suspension_events 的 HTTP 525 納入既有補試。驗證與失敗原件在 `output/tasks/schedule-check-20261218/qa1` 至 `qa6`。信用 11387 上次三次逾時，G6 與推薦學習受 2014-01-02 起正式行情修訂阻擋，BankTaiwan 依賴失敗。每日查核僅通知仍需介入的新問題。

12/16 Quick 的 TWSE 臨時休市公告查詢逾時，核心資料更新沒有錯誤，整體仍為 `passed_with_warnings`，使 Paper 健康行情拒用該次狀態。Quick 現在只在公告列表連線失敗、未取得 HTTP 狀態時補試一次，記錄第一次錯誤和合計請求數。回應格式錯誤、HTTP 狀態錯誤及部分公告缺件，仍須依原契約處理；後續查詢成功不回寫原排程收據。

產業強度的 TAIEX 可得時間取自 Quick 同資料日的列級擷取收據。讀取時重驗官方原件、CSV 與 SQLite，並比對實際計算用的收盤值。指定決策時刻時，晚於該時刻的收據維持未記錄。較舊資料日的收據不能替較新資料日背書，擷取時間也不授予歷史 PIT 資格。

### 2026-12-14 Evidence 與 Paper

主機查得 Evidence dry run 與 Paper EOD 的 LastTaskResult 均為 2。Quick 20261214-31056 的 TDCC child 已保存來源，輸出中文 JSON 時 cp1252 編碼失敗。下一自然批次依序查同次 TDCC captured、Quick status、Position Health 與 Evidence exit，另核 1104 的 Forward binding。不得用隔離重驗替代正式排程收據。

修復後先做隔離驗收。以同次 manifest 經子程序回傳給 Quick reader，保留其餘步驟與來源時鐘，只在副本重算警告與狀態。複製 Paper 狀態及帳本後比對內容，再將副本 coverage 的資料庫路徑指向副本。Forward 的讀寫目錄也須隔離。用 Evidence wrapper 的 `--validation-decision-date` 與獨立 `--status-path` 走完健康更新、Forward、來源、轉移與退出評估。檢查終態收據 SHA、內外退出碼、錯誤數、各階段 blockers 及寫入邊界。只查 bound 會漏掉下游重驗失敗。

12/14 受控回放收據 SHA-256 `138dc034786b9dbd8a51805db2194378233e1b45aa2b210ec0ef1f7a1f4a6c83`，內外 exit 0，pipeline errors 0，1104 bound，整體 degraded。保留資料新鮮度、缺少持倉身分與人工核准警告。

1435 官方日行情開高低收均缺，三次重試後於台北 12/15 跨日核對帳本、轉移及操作皆零，追加 missed_session_no_fill，formal_credit=false。原收據 SHA-256 以 54d2ba16 開頭，終態以 1e2bc287 開頭。唯讀選中 rec_2a7e007a34824afa95c3ca6f604e978c，後續另驗開盤 capture 與 EOD。

信用舊補試停用，無同次 blocked 收據可驗。估值補試台北 12/14 07:50 結果 0，目標為 12/11。當晚 TWSE 12/11、TPEx 12/14，雙市對齊仍待驗。

### 2026-12-13 台北盤前信用與估值驗收

12/14 主機唯讀複核時兩個收據目錄均存在。兩項 Task 均在根目錄，工作目錄為 `C:\Projects\PythonProjects\technical_analysis`，使用其下的 `.venv\Scripts\pythonw.exe` 執行 `scripts\scheduled\run_scheduled_cmd_hidden.py --task <TaskName>`。下列時間均為台北時間。

- **估值已驗收**。`\baldr-valuation-preopen-retry` 在 12/13 07:50 由時間觸發，Windows Operational 事件 107、201、102 對應實例 `a574d831-c156-4e78-9abd-141cc904def5`，回傳 0。`output/scheduled_launches/baldr-valuation-preopen-retry/20261212T235001415716Z-f72adc08/stdout.bin` 指向 `output/scheduled/valuation_preopen_retry/20261212T235002736338Z-d3ca7f04affa48ffbf99d9dfb7801bda.json`，SHA-256 `410D09C76D9F5D7ED732ADEF39E3C4F0AFD1FB40AAC8016442327EBFF50D48C1`。目標 12/11，TWSE、TPEx 皆 ready，already_current，未連網或寫正式庫。查詢時 Ready，最近執行 12/14 07:50:01，LastTaskResult 0，NextRun 12/15 07:50。
- **信用 Task 政策停用，資料缺口待 Data owner 核對**。`\baldr-credit-candidate-preopen-retry` 為 Disabled，符合清冊。最近執行 12/06 07:45:01，LastTaskResult 2，該次收據為 `legacy_credit_retry_disabled_use_forward_openapi_snapshot`。NextRun 欄位列 12/15 07:45，仍須依 Disabled 判讀。12/13 07:40–08:00 查無該 Task 事件、啟動或業務收據，當日無 blocked 實證。依回報舊候選截至 12/02，另核獨立 OpenAPI 前瞻快照對 12/11 的覆蓋。20:50 official-market 成功另計。

### 2026-12-10 台北盤後驗收與處置

- **Evidence**：21:15 自然乾跑 `evidence-20261210T051502974084-be670ce3d1ae4cda9b384338867b7a42` 為第二個連續交易日 `exit 0`。終態 SHA-256 `e14e3c30dca42c93c5c385e4314a08d3375370d5e1e54bd71f70863f137ca4e8` 與 locator 相符，pipeline 無阻擋、Paper 健康基準刷新通過，整體仍為 `degraded`。跨週人工覆盤與操作日驗收仍依 [Gate 2 QA](../06_qa/GATE2_WEEKLY_SIGNOFF_AND_RISK_PROMPT_20261209.md)。
- **H6d**：21:12 自然 run 已先保存快照，後在 `cp1252` 的 stdout 印中文時失敗。排程 `.cmd` 已固定 `PYTHONIOENCODING=utf-8`。用同一 `.cmd` 模擬 `cp1252` 父程序及管線輸出，讀 12/10 行情並寫入隔離 output，中文與快照均可讀，`exit 0`。下一次台北 21:12 自然收據待驗。
- **Paper EOD**：22:00 run `9659bb53459f4796980f2a55e4b566f3` 的同日依賴已通過，12/08 逾期項目已被辨識為拒絕終態。新 12/10 執行的 `1418` 行情只有 7 股、3 筆，SQLite 兩個開盤價欄均為 NULL。台北 12/11 06:25 核對原 pending 與三張帳本表在該日無列後，追加 `paper_execution_missed_2026-12-10_20261210T222520210630Z.json`，SHA-256 `79172d4f56cd8372ad98de4281a4b5b260280b42f1280a7c68b39b528c9f79e2`。原收據與帳本主檔 hash 維持一致，重讀佇列 `stale_pending=0`、`invalid_pending=0`，新的開盤缺價仍適用原守衛。
- **推薦校準與 BankTaiwan**：固定成本 run `20261210-20261210T134503018891Z-0c8ef0fd8425` 的官方事件與同日推薦快照均通過，兩條 learning run 仍由同一大盤歷史來源修訂守衛拒絕。Bank `2026-12-10-attempt-001-fdd7793e1040` 的 child terminal control 已驗證，明示技術快照失敗、公司行動調整資格缺件。歷史校準須補可證明當時可得的修訂版本及公司行動資格。既有隔離盤後研究入口須從同日 G6 明確選用 `research_post_close_2100_t1` 並依序綁定 G9／Bank，保留研究用途及次日開盤條件。

**2026-12-10 台北盤前排程阻塞處置（Paper EOD 錯過時窗結清與 A0 處置區間解析修正）**：(1) **Paper EOD**：12/08 因 `1418` 僅 6 股零股成交、無整股開盤價（`daily_prices.open:1418 is missing`），使 `paper_execution_2026-12-08_6a80aeec370ad36e_20261208T140004304443Z.json` 滯留 `pending_execution`，12/09 run `501c6bf48c7d4a05a6813b1578855683` 依 `no_historical_backfill_pending_session_missed` 阻擋並報 `pending_execution_session_missed:2026-12-08`。已依 `persist_missed_session_disposition` 追加 `paper_execution_missed_2026-12-08_20261209T225017479576Z.json`（SHA-256 `1a9aff1b34e49cd1aba5c798a70c6bb9885f5c2e54a842d376bcdf99eab9f5cd`，`status=missed_session_no_fill`、`queue_state=rejected`），原 12/08 收據與模擬帳本未改動、無回填成交，唯讀重讀佇列 `stale_pending=0`、`invalid_pending=0`，待 12/10 22:00 台北自然排程驗收。(2) **A0 前瞻收據**：12/08 晚間及 12/09 盤前三次重試因 TPEx `3529` 處置區間為無斜線 7 碼民國年 `DispositionPeriod=1151209~1151215` 觸發 `disposition_window_unknown:2026-12-08:3529`，12/09 21:45 續報 `missing_preopen_decision_with_open_holdings:2026-12-09`。已於本機任務 `a0_sources.status_flags` 擴充無斜線民國／西元、ISO 與中文日期解析並維持未知區間 fail-closed（受控 `run_bounded_qa.py`：`py_compile`、`verify_a0`、A0 測試 11 passed、Paper missed-session 測試 1 passed）。唯讀確認 `settlement_20261208.json` 既有 18 檔／60 腿持倉最早到期日為 `2026-12-30`、`claims=0`，且 12/09 無除權息或減資事件；依契約保留 12/09 缺鎖單稽核收據、不回填 12/09 決策，待 12/10 07:50–08:14 台北自然盤前鎖單與 GitHub 見證驗收。其餘 B07 TPEx Swagger 單次重試維持等 12/10 08:00 自然驗收，`credit_transactions` candidate 維持既有停用政策。

H6d 週 Colab 工作目前僅有獨立預覽，未加入原有工作清冊或註冊；操作與阻擋條件見 [Colab 唯讀預檢](../../colab_distribution/README_COLAB.md#h6d-週資料包唯讀預檢尚未完成)。2026-12-08 台北唯讀查詢確認提案工作 `baldr-h6d-weekly-colab-bundle` 不存在；既有週收集工作觸發器為週日主機本地 18:00、未寫 offset。該主機為 Pacific 時區，下一次既有週收集顯示 2026-12-13 18:00 Pacific（台北 12/14 10:00）；提案週日 19:00 +08:00 在當週為 Pacific 12/13 03:00。本次只查這兩個名稱，沒有全面檢查其他排程，也未修改任何工作。

2026-12-03 排程修復：盤前信用／估值、PIT、Paper 與 Formal input wrapper 先檢查並必要時刷新官方年曆。推薦母體先綁執行前 Quick 的兩市同日來源，再逐股重驗同次來源。Formal runtime 年曆續期限制在當年度；TWSE OpenAPI 回應年份不符時，另抓指定年份官方 RWD，保留其原 bytes、來源與 hash，並重驗年份。當日實際刷新官方快取及建立 12/04 candidate config 均成功；定向測試 48、29、54 項通過。Windows 自然任務及下游鏈仍待同次收據，未提升 PIT／正式資格。11/30 Shadow 指數原件實際取得時間已過次日截止，不能補稱自然決策。

同日人工補試曾錯誤執行舊信用擷取路徑：查詢 TWSE 與 TPEx 歷史網頁，向獨立 candidate DB 新增 2026-12-02 信用 2,240 筆、checkpoint 更新為 SUCCESS；實際首次取得為 12/03，不是歷史 PIT。此途徑與 Owner 改採 OpenAPI 前瞻累積的決議不符，收據及候選列保留稽核，不得視為來源用途已接受。後續 Quick 已移除舊信用擷取、盤前舊補試改為 blocked，freshness 對舊信用 candidate 保持 partial；隔離回歸 95 passed／1 skipped。信用／借券前瞻 OpenAPI 快照是另一條獨立線。

## 2026-12-03 排程復原追蹤

以下日期均為台北交易日。營運負責人沿既有收據逐項驗收。12/04 盤前之後先看 Paper 與 Formal，盤後再對 Quick、推薦與 Evidence 的同日收據。各工作採用自己的資料日、來源身份與結果。

12/03 取得 Windows Task Scheduler 即時讀回。查詢的十項均為 Enabled。Quick、推薦、Shadow 與 A0 最近結果為 0，Evidence、盤前 PIT、Paper 日報、PIT sidecar、Formal 與估值最近結果為 2。依實際 NextRun，下一輪依序為台北 12/04 07:50 估值與 A0、08:00 PIT、08:25 Paper、10:00 sidecar、13:25 Formal，盤後再看 20:20 Quick、21:10 推薦、21:15 Evidence、21:20 Shadow。Pacific 對應 12/03 15:50、16:00、16:25、18:00、21:25，以及 12/04 04:20、05:10、05:15、05:20。讀回範圍限這十項。

同日擴查靜態清冊的 24 個具名工作，全部已註冊。Decision Evidence capture 原為 Enabled，與既有停用政策不符。依既有政策只將該項恢復為 Disabled，已讀回確認。排除 `Settings.Enabled` 後，前後 XML 的 SHA-256 均為 `3c72c610239689418f44aff73f2bc57b99c3d1ea277f7c82c076dda4c7888a10`。該清冊現有 17 項啟用、7 項停用。其餘六個停用項目為 Direct、Forward Outcomes、ML Allocation Forward、ML Allocation Copilot、ML Promotion Evidence、ML Promotion Authority。後四項停用的依據及權責尚待查證，維持讀回狀態。

Decision Evidence capture 的 12/03 原始收據 `20261203T132502179043Z-cee0d0ea704e` 已照原件重驗 SHA-256 `503385b466728fbf68802e0f8085a96f0bd0855f142e74799612c9e8edd0c24f`。收據記載已保存快照並新增 2,137 筆研究事件，模式為 `eod_research`，`preopen_authority` 與 `natural_authority` 均為 false。盤點 10/26 停用紀錄之後目前留存的收據，10/27 起共有 16 次回報事件新增、4 次非交易日跳過。此數量為收據盤點，歷史啟用來源與下游消費範圍待查。保留寫入與原收據供稽核；21:15 Evidence dry-run 是另一項仍啟用的工作。

| 項目 | 已核對的結果 | 下一個驗收條件 |
|---|---|---|
| Quick、價格及技術 | 12/03 Quick `passed`。上市與上櫃原件合計 1,969 筆，正式日價庫同日代碼及列數相符。技術指標 1,960 筆，覆蓋 1,960 個合格代號。大盤、產業指數和券商分點均到 12/03。 | 後續交易日繼續對兩市原件、正式庫與技術覆蓋，並核查 Quick 同次終態。 |
| 推薦與 Evidence | 12/03 自然推薦成功，入選 6 檔，核對同日 Quick 200 股及大盤來源。Evidence 已綁定相同推薦 ID，子程序 exit 0 且有報告，外層仍 exit 2。直接原因是一般 Paper 快照 `degraded_calendar_unknown`，導致 health baseline、狀態評估與 forward binding 缺件。 | 以同日一般 Paper 自然快照重驗 health baseline，再核對 Evidence 綁定與外層終態。保留個別資料資格告警。 |
| 一般 Paper、PIT、Formal 與估值 | 12/03 盤前及 13:25 Formal 收據早於年曆刷新。PIT sidecar 另報 runtime 設定已過期。12/04 候選設定通過五角色唯讀 preflight，等待自然啟用。估值最近一份盤前補試仍因日曆缺件阻擋。 | 查下次具名任務的自然收據與 runtime 檔案身份。估值另核上市與上櫃的實際報表日期。Paper 與 Formal 的下游各自核對，不以 preflight 代替。 |
| 收盤後 Paper 成交重播 | 12/03 run `df742402be494bb699c92a949552887c` 的行情依賴檢查通過。adapter 因 `runtime_config_invalid`／`runtime_config_expired` 中止，外層 exit 2。 | 台北 12/04 22:00（Pacific 06:00）核對 adapter 使用當日 candidate runtime，再逐項核對成交重播終態。 |
| 常態基本面與籌碼 | 12/03 freshness 整體仍 `degraded`。月營收期別 2026-10 符合預期。2026-Q3 季報及現況月、季觀測的覆蓋或公告可得性未完整，季報 availability map 缺檔。法人候選已補齊 12/02 並到 12/03，當日 21,195 列。集保 11/27 符合最近完成週。 | 每期核公告原件、公司覆蓋、版本及可得時間。法人和集保持續按各自頻率核對，不因日期齊全提升資格。 |
| 信用／借券 | 誤抓的 12/02 批次已在個股目前觀測讀取端隔離。正式庫該日信用為 0 列。既有 candidate DB 仍保留原列、receipt 與 SUCCESS checkpoint 供盤點。12/01–03 的九份 OpenAPI 原件均已核對 hash、列數及全列日期。兩份 TPEx 來源逐日落後一個交易日，TWSE 回應無可核對資料日。 | 依三個 OpenAPI 原件與報表日期判讀。新快照記錄完成時鐘及逐來源期別核驗結果，不能以快照檔名代替資料日。使用舊 SQL 直接匯出時須排除該批。 |
| Shadow V2／V27 與 A0 | Shadow 12/03 自然執行成功，V2 與 V27 皆 exit 0。11/30 TAIEX 於 12/01 13:35 台北時間取得，晚於 08:30 截止，當日缺口保留。A0 12/03 鎖定 12/04 模擬，且已結算 12/02 決策的 10 筆模擬買進。 | Shadow 在 2026 最後一輪前需確認跨年下一交易日來源。現行 Shadow runner 的固定 pin 只涵蓋 2026，更新須核兩年度原件、去年最後一個決策日及下一年首個交易日。V27 籌碼須核對逐版實際可得時間及特徵口徑。績效仍等原定樣本成熟。 |
| 研究來源與 ML 原料 | 12/03 ODL 成功取得候選原件。MOPS 有當日快照，首見與更正計數皆為 0。12/03 盤前美股時鐘三指數均在 08:00 前取得。ML raw PIT refresh 另報 `blocked_source_revision`。 | 保留各候選原件與時鐘。ML raw PIT 鏈先核對版本修訂及用途，再判斷是否可進各下游。 |
| 推薦校準與 BankTaiwan 研究 | 校準 run `20261203-20261203T134502847591Z-31153648fc93` 的官方事件及推薦子步驟通過，learning 因 challenger 成本方案指標指向無法讀取的候選 metadata 而失敗。BankTaiwan run `2026-12-03-attempt-001-6bdc0b9532a2` 因日價修訂阻擋技術快照，公司行動調整來源亦未完成資格驗證。 | 校準先核對 challenger 的來源根目錄、不可變候選 metadata 及成本 hash，再核 learning 自然收據。BankTaiwan 以同源日價修訂與公司行動憑證重驗，保留原 Gate。 |

核對入口為正式輸出中的 `scheduled/data_update_quick/latest_status.json`、`scheduled/data_freshness/latest_status.json`、`scheduled/recommendation_snapshot/latest_status.json` 和 `scheduled/evidence_pipeline_dry_run/latest_status.json`。12/03 推薦 ID 為 `rec_6e0b171a789d42fc861c06dd8b7af32b`，Evidence run 為 `evidence-20261203T051502890219-23972026bcf24b7f8e1c53f7c71436fe`。Shadow 自然收據位於 `output/tasks/arena-shadow-forward-20261122/logs/2026-12-03/20261203T132001.048743Z_5db103a2/run_receipt.json`。A0 鎖定及結算收據位於 `output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/`。信用隔離身份及讀回記錄見[資料品質盤點](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-12-03-信用-candidate-來源例外)。

2026-10-14 owner 已在自然退出後停用 Direct 每日重跑，保留原 10:00 trigger/action。2026-11-20 當次主機讀回 23 項具名工作。12/03 清冊讀回與 Decision Evidence capture 處置見上方，另可參照[排程運維指南](SCHEDULE_OPERATIONS_AND_MIGRATION.md)。

人類另行授權的修正重跑應獨立列 producer 收據與資料寫入範圍；手動執行不代表 Scheduler Last／Result 恢復。Forward／Decision 的手動 `--reservation-wait-seconds` 僅限定等待，不豁免鎖或來源资格；唯讀 audit 不使用它啟動 producer。台北10/14盤前具名重跑、恢复及未解除阻塞見[10/13修復報告](../06_qa/BALDR_SCHEDULE_REPORT_REPAIR_20261013.md)。

本 Runbook 核對既有排程設定與同次執行證據；它不註冊、啟用、停用、手動觸發任務，不啟動 producer、訓練、重建資料或寫入 Task／Codex automation。完整具名基準見[排程運維與搬機指南](SCHEDULE_OPERATIONS_AND_MIGRATION.md)，新機接手見[機器啟動 Runbook](MACHINE_BOOTSTRAP_RUNBOOK.md)。

本機兩個 operational heartbeat 的文件化時間為 America/Los_Angeles 06:30 晨報與 07:20 晚間／Paper 報告。它們僅彙整已有證據，不等於 Windows producer trigger、完成期限或自然執行證據；實際 automation／thread 狀態需另行唯讀讀回。

**2026-11-20 排程與資料鏈工程修復**：Recommendation 的 typed-date status identity 已正規化，Evidence 仍要求上游通過後才保存；Paper EOD 已修復隔離 seed 的內容驗證搬遷 scope；Quick／Freshness 已修復允許的 repo/output junction 與 research observation manifest status 綁定。相關隔離測試分別為 84 passed／1 skipped、39 passed、92 passed／2 skipped。未重跑或改寫舊失敗收據；Evidence、Paper EOD、Quick/Freshness 修復後自然消費仍待下次排程收據，Quick 11/20 的 credit、Q3 與 availability unknown 警告維持原狀。

同次 G6→G9→Bank 查核確認 2026-09-23 大盤 revision 仍阻擋歷史 PIT，2026-05-20 個股 revision 缺少可驗證的當時 `available_at`；同次 G6 raw capture 不符合 formal contract，既有 G9 未 pin 該 G6，Bank 另有技術來源與公司行動資格缺口。未接線或降低 gate，須由 Owner 選定 revision-aware PIT、隔離 current-observed T+1 研究契約，或提供逐版本可得證據。

**2026-11-20 隔離盤後研究契約 `research_post_close_2100_t1`**：Owner 已核准以台北當日 21:00（`+08:00`）作為當日資料可得截止，涵蓋 Quick 約 20:20 完成後的保守窗口。G6 只在明確傳入 `--source-policy research_post_close_2100_t1`、prospective capture 與 `--project-daily-source-rows` 時啟用研究側路；G6 同次 terminal 必須保留 2026-09-23 大盤 revision 與 2026-05-20 個股修訂的 custody receipt、run ID 與 SHA，並固定 `formal_pit=false`、`promotion_eligible=false`。未驗證當時 `available_at`，亦不回填該時點。G9 pipeline 同樣須明確帶 `--source-policy research_post_close_2100_t1`，再將精確 G6 raw run／terminal path／SHA 傳入 learning child；此 lane 僅規劃次一官方交易日 09:00 開盤入場，且需次日 Quick 原件後才可計算開盤至收盤毛報酬，不查當日收盤作 entry、不執行 formal PIT replay 或 training。Bank shadow wrapper 明確帶相同 `--source-policy`，核對 G9 immutable research receipt、相同 G6 terminal pin 及決策 cutoff；完成只標示 `completed_with_advisories`，`gross_return_no_cost=true`，並保留技術來源與公司行動調整未完整驗證警告，不得解讀為正式淨報酬。

隔離 CLI 入口如下，三者須同決策日依序使用；G6、G9、Bank 的正式 PIT／Promotion Gate 沒有改動，未帶 source policy 的舊路徑仍 fail-closed：

```powershell
.\.venv\Scripts\python.exe scripts\scheduled\run_ml_raw_pit_refresh.py --capture-prospective-daily-price-candidate --project-daily-source-rows --source-policy research_post_close_2100_t1
.\.venv\Scripts\python.exe scripts\scheduled\run_daily_recommendation_learning_pipeline.py --source-policy research_post_close_2100_t1
.\.venv\Scripts\python.exe scripts\scheduled\run_banktaiwan_recommendation_learning_daily.py --source-policy research_post_close_2100_t1
```

這是明確 opt-in 的隔離研究入口，並非已更新的 Windows Task Scheduler 設定或自然執行證據。只能在台北 21:00 後啟動；錯過當日 G6 同次 terminal、G9 snapshot／receipt、精確日期或 SHA 時阻擋，不以舊失敗收據或不同手動 run 替代。Bank 的研究 outcome 尚不含成本、完整技術來源資格或完整公司行動調整資格；自然排程及正式用途仍待各自證據與 owner gate。

**2026-11-21 G9 零入選 no-work 終態**：Recommendation snapshot 若完整篩選了非空 requested cohort、`eligible_symbols=[]`，分類集合與計數完整分割 requested symbols，且 canonical `cohort_hash`、result ID、當次 stdout SHA、決策日期及 G6 terminal pin 均核對通過，G9 將 learning step 記為 `no_work` 並以 `passed_with_warnings` 結束，不啟動無候選的 learning child。空名單本身不構成成功證據；缺少篩選 cohort、計數不一致、hash 不符或當次綁定缺件仍 fail-closed。非空名單照常進入既有同次 snapshot identity／hash 驗證與 learning 流程。

Registrar 現依唯讀 inspector 的24項靜態 inventory 產生 plan，20項明示固定台北 `+08:00`，三個既定停用任務為 required-disabled。預設 `DryRun` 會讀回主機；`-PlanOnly` 只輸出靜態計畫、不查 Scheduler、不寫入。Item 5 只完成 plan-only／隔離測試，未改主機 Task Scheduler；實際移機仍須 owner 授權、逐項讀回與寫入後驗證。1341 缺價讀取與指標重暖機防線及唯讀來源診斷共54項測試通過，正式歷史價格未回填。Item 1–6 修改 Python 檔與對應回歸的最終 bounded QA 為 `py_compile` 通過、313 passed／3 skipped；document-control check 通過。這是工程／隔離驗證，不代表自然排程驗收或來源資格升格。

## 1. 查詢範圍與限制

推薦排程的 `market_calendar_refresh` 記錄所需年份、使用的快取及有界刷新結果。Windows wrapper 在 Quick 來源已就緒後，由 `--refresh-official-calendar` 更新缺件或過期的 repo 日曆快取。外部設定的其他日曆路徑由其提供者維護，排程以唯讀方式核對。若顯示 `recommendation_calendar_refresh_blocked`，先查該次 `latest_status.json` 的年份及錯誤明細，再比對 `captured_at`、`expires_at` 與當次決策時鐘。較早成功名單只供綜合選股回訪，日曆缺件依當次收據判讀。

每日推薦校準掃描既有擷取時，先在本地 JSON 核對候選模型、決策日、指定的成本情境及標的是否重疊。符合範圍的擷取須經完整雜湊及來源原件核驗，才可列為已有擷取、特徵衝突或來源衝突。重用既有目的檔時，仍會完整核驗該檔及原件。

10/22 新自然觀測與工程修復見 [Track B 驗收](../06_qa/BALDR_TRACK_B_DATA_OPERATIONS_20261022.md)。Freshness／Evidence 的 create-only 終態已自然產生；Quick 本輪仍在另一份 excluded revision 的舊資料庫身份拒絕，不能宣稱上游恢復。新三-family custody profile 只定位精確原 hash 鏈及18份來源；原件沒有逐檔搬遷 SHA PASS，不得以新語義核驗冒稱該證據。原 revision、歷史 PIT、用途與寫入守衛保持。

Formal input 新終態為 `formal-input-producer-terminal-receipt.v1`，latest 的 `terminal_receipt` 只定位原 bytes。核相同 UUID、task、UTC started/completed、code SHA、nested 原 producer schema/status/exit、blockers 與外部 receipt SHA；attempts 的前置 phase 不代表 terminal 已持久化，必須另核 final phase。收據或 log 持久化失敗仍非零；金融資格不由該 envelope 升格。舊 run 不補造新終態；新的自然 run 另行核驗。CLI manifest 的 receipt path 必須在明示 root 內且為相對路徑，SHA 使用不含前綴的64位hex，不能直接把latest的絕對 locator當接受。
既有唯讀檢查器 `scripts/inspect_scheduled_task_registration.py` 預設 stdout 模式一次盤點預期的 24 個 baldr tasks，包括完整 task path、State、Enabled、LastRun、LastTaskResult、NextRun、action、arguments、working directory、trigger、timeout、IgnoreNew／retry 與電源條件。使用前核對當下程式入口和其設定的 EXPECTED_TASKS；不要拿本文件表格代替主機查詢。

一般 sandbox 的 CIM access denied、COM unknown、schtasks network／path 錯誤只代表查詢受限。保留錯誤並將相應欄位標為 `unknown`；不得改 ACL、principal、系統服務或權限，也不能把 query failure 推成 task missing。`confirmed_missing=0` 也不表示所有 task 已存在。

每日營運可另以唯讀 CLI 對已固定 SHA-256 的 observation snapshot 和收據分類：`scripts/audit_daily_operations.py <manifest> --snapshot-sha256 <外部固定SHA-256> --receipt-root <收據根目錄>`。輸出六種 component 狀態：`HEALTHY`、`DEGRADED`、`BLOCKED_SOURCE`、`STALE`、`EXECUTION_FAILED`、`UNKNOWN`。輸入無法核實、收據缺失或格式不支援時保留 `UNKNOWN` 或相應阻塞狀態；這不是 task 設定讀回，也不替代 scheduler inspector、同次 producer terminal 或 consumer readback。沒有可核實的執行用量記錄為 `UNOBSERVABLE`，不可當成零用量或已完成。

本輪 recovery CLI 採六軌：WindowsExecution、Application、SourceFreshness、FinancialQualification、DependencyReadiness、Observability。只有同一 run 的精確 schema、run ID、開始／完成時鐘、terminal、來源／cutoff、artifact 與 hash 可互相綁定；舊 adapter 不補缺失時間或 run identity，未知欄位留 `UNKNOWN`。Freshness／Evidence 新終態 receipt含實際 run 時鐘、code version、failure code 與 payload SHA；latest 是 locator，不是結果證據。root-owned CLI integration 已驗，修復後自然驗證待觀測，詳見[2026-10-21 recovery 觀測](../06_qa/BALDR_DAILY_OPERATIONS_RECOVERY_20261021.md)。

2026-10-21 主機讀回 21/21，query error 0、XML definition delta 0。唯一新增自然執行是 formal-input 21:25 PDT，blocked/result 2，原因為 2026-09-09 runtime config 對 2026-10-22 已過期；formal write=false 且沒有 immutable run receipt。Paper 08:25 Taipei 同次 terminal 的輸出越界與 Forward 同次 PIT archive 缺件各自保留失敗。Direct maintainer 的 `Enabled=false` 是預期狀態，不列為告警。Quick custody 的實際 readback 與 21-task CLI readback 分開記錄；必要工程 QA 已驗，整體 `DAILY_OPERATIONS_PARTIAL_RECOVERY`；修復分支等自然 run，ML raw 原失敗不可觀測與Owner外部動作另列。精確 21-row branch 狀態、QA003–QA007 原結果與具名依賴鏈見[recovery 摘要](../06_qa/BALDR_DAILY_OPERATIONS_RECOVERY_20261021.md)。這些是當日證據，不代表修復後自然驗收。

2026-10-09 具名設定 QA 的 readback 範圍記錄 Direct、Paper Portfolio、PIT sector preopen 和 ML Allocation Forward 四項透過 `pythonw.exe → run_scheduled_cmd_hidden.py --task <exact task> → canonical CMD`；另 17 項使用 canonical CMD action。這是該次主機 QA 的設定描述，不是本次或新機驗收。核 hidden dispatcher 時逐項比對 interpreter、exact argv、cwd 和固定 mapping。

Direct maintainer 文件化 trigger 是 Pacific 10:00；05:30 是舊預期。舊 trigger expectation 不能用來判斷目前 drift；仍應以該輪 scheduler readback 為準。

## 2. 先確認同一執行身份

依實際 action、wrapper、TWStockConfig 與有效環境整理以下鏈：

`task → producer → status → immutable terminal/receipt → artifact → consumer readback`

每一環記錄 task identity、execution run／parent ID、實際日期與時區、source/data date、status、hash、輸出根和 consumer。`latest`／locator 只用來找到候選結果；必須核 typed schema、exact parent/run/date、receipt SHA 和原始 bytes。Hash 欄位若定義為 canonical content hash，就不能和 file-byte SHA 混稱。

先依實際設定確認來源根；source mode 常見預設 `DATA_ROOT=F:/Min/Python/Project/FA_Data`，`OUTPUT_ROOT` 預設相對於 DATA_ROOT，但環境與 runtime 可能覆蓋。研究 active root、Paper、Shadow、BankTaiwan、私人持倉和模型根各別解析，不用 repository／`OUTPUT_ROOT` 假定全部寫在一處，也不從檔案 mtime 推導有效性。

有幾個容易誤讀的 status 位置：

- 官方市場 wrapper 應追 wrapper 自己的同次 immutable status，再分別核三個 children；舊 `historical_events` status 不能代表整條 wrapper。
- ML Allocation Forward 的 holiday/config preflight receipt 在 repository `output/v4_ml_forward_scheduler/latest_status.json`；已載入 config 的 child 才沿該 config 的 `output_root/scheduled/ml_allocation_forward/latest_status.json`。先確認本輪 launcher／config identity，不借舊 child status 結案。
- Quick、weekly research acquisition 要同時核 parent／child、開始與 terminal、日期／hash及 artifacts；task exit 0 不能補齊缺少的 parent binding。
- H20 natural lane 若由同次 G6／G9 research chain 生產，核母體與 source pin 一致、exact run／hash、activation lineage；`completed_with_pending` 代表仍有條件未到或缺件，不是成熟成功。唯讀 audit 不啟動該 producer。

`refreshed` 日曆使用刷新終態而非preinspection；新檔缺件、hash錯誤或時鐘不合仍blocked。Evidence先區分身份與aggregate status未passed，不以persisted result替代passed gate。Paper NULL open同日retry與跨日missed分開；1435／10月12日舊缺價收據不能由audit改期。ML Forward lock preflight `not_started`不等於恢復，Bank task query unknown不等於upstream stopped；保留最後Task observation。G9 child timeout須核原期限與全母體manifest終態，不能拿部分predictions當完成。具名修正及未解除的來源見[10/13雙報告QA](../06_qa/BALDR_SCHEDULE_REPORT_REPAIR_20261013.md)。

## 3. 時鐘與 lane 依賴

逐項列「文件基準 cadence」「主機實際 trigger」「查核時點」「Scheduler 結果」「producer／consumer 結果」。Pacific execution date、Asia/Taipei decision date、market session／`data_as_of` 可能不是同一天；日期字串需連時區一起記錄。

Paper Portfolio 與 ML forward 於台北 08:25（UTC 00:25）offset 喚醒，PDT 前一日 17:25／PST 前一日 16:25 是同一時刻的時區換算，不代表當季 Task 已自然驗收。前者等真實 08:30 guard；後者等 08:30 cutoff 並有 08:35 deadline。新機必須讀 Task XML offset 和實際 UTC／本地 `NextRun`。台北 cutoff 尚未到、holiday、`waiting_for_taipei_cutoff` 或 `completed_with_pending` 都不能當成完整成功或自然 maturity。

Pacific Task 隨 DST 改變本地鐘點所代表的 UTC 時間；台北 offset lane 則依固定 UTC offset 執行。每次 DST 切換、搬機或時區設定改動後，必須以該機 Task XML 和實際 UTC／本地 `NextRun` 確認；沒有讀回資料時記 `UNOBSERVABLE`，不可用手算換算填成已驗收。

06:30 Pacific 晨報與 07:20 Pacific Paper 報告在夏令及冬令均晚於各自主要 Windows 工作的預定啟動時刻，但不保證長時間 G6／G9 chain 已完成；timeout、仍活躍 child 或 heartbeat 過期分別報告。timeout、retry、電源條件及 cutoff 以當次實際 argv／Task XML 為準；新的 heartbeat 自然執行仍待驗證。

跨 task 依賴透過同次 source identity、receipt、lock、terminal 和 consumer readback 來判斷，不能因排程時間前後相接就推定上游完成。`Task Ready`、`LastTaskResult=0`、process exit 0、單一 status file 存在、heartbeat 回報和人工執行成功各是不同證據。

## 4. 產出與結果解讀

| 候選結果 | 必要核對 | 不足以單獨證明 |
|---|---|---|
| Window Task 已啟動 | exact task path、action／argv／cwd、trigger、principal、last／next run | task ready 或 action 字串相似 |
| Producer 完成 | 同一 run ID 的 terminal／exit、source/date、結果 status、輸出 hash | exit 0、舊 latest 或 output mtime |
| Artifact 可讀 | typed manifest、bytes hash、lineage、source/account、日期／cutoff、coverage | 檔案存在或 model 權重有大小 |
| Consumer 接受 | 同一 parent/run/date/hash 的唯讀 consumer readback 與 warnings | 上游 status 顯示 complete |
| 自然成熟 | 自然 trigger 發生於正確時區／cutoff，等待期滿，完成同次 terminal、lineage 與 consumer 核驗 | 手動 replay、離線 QA、未到期資料或 engineer trial |

遇到 `failed`、`blocked`、`unknown`、`partial`、`degraded`、`pending` 或空結果，保留原 status 和原因。工程程式修復、人工手動執行、來源恢復、自然 trigger 和下游讀回要分開記錄；程式修正不追溯改寫舊 run 成功。樣本不足、合法等待和缺證據也要分開，不把未成熟值補成平盤或零報酬。

有代表性的 lane 限制：

- Evidence 的 `dry_run`、`confirm`、寫入旗標和 production permission 分別讀；`INSUFFICIENT_SAMPLE` 或 `pending_human_review` 不代表已正式接受。
- Paper seed／機器模擬資料不是使用者真實持倉。Paper snapshot、成交 ledger、EOD replay 和 Paper Portfolio schedule 也不是同一資料。
- 推薦候選與 cohort 先列 result／decision date、data date、requested／eligible／missing／degraded 和 why-not；空候選與來源失敗分開。
- Forward outcomes 必須按 official calendar 的 planned maturity date 和可得價格查核。尚未成熟保持 null；不能拿近期價格、row offset 或其他交易日補成熟結果。
- 正式 PIT、current-observed、shadow 和歷史 replay 的資格分開列。candidate／shadow 狀態不會因排程成功自動升格為 Formal、promotion 或 broker authority。

### Paper 缺價與佇列結案

- 台北 09:00 至 13:30 前，開盤來源抓價沿用同一份凍結推薦，最多三次，預設間隔 30 秒。缺回傳標的、缺價與可辨認的暫時來源錯誤可重試。排程不跨收盤啟動下一次抓價。盤後 `daily_prices` 開盤列缺失或開盤值為 NULL 時，EOD wrapper 預設同日最多三次，間隔 15 分鐘。
- EOD 確認盤中來源仍缺 manifest 或缺應綁標的時，先保存原嘗試收據，再結案。若 `daily_prices` 仍缺當日開盤價，保留同日重試資格，等跨過台北自然日，由下次 Paper 開盤或 EOD 入口先處理逾期收據。自動結案透過同一個 SQLite 唯讀快照證明該帳戶、該執行日的成交、轉移及操作表均無列，才追加 `queue_state=rejected`、`status=missed_session_no_fill`。原嘗試、推薦與帳本保留，`formal_credit=false`。若原件或帳本有異常，保留阻擋並查原始收據。
- 若已入帳後產出綁定證據失敗，先留 `failed` 收據，再以原收據、候選雜湊及隔離帳本讀回追加 `appended_event_binding_blocked_disposition`。可由下一次 Paper 入口接續未完成的結案。它使用 `queue_state=processed` 關閉已入帳項目，`paper_event_source_binding.status=blocked` 與 `formal_credit=false` 保留在結案收據，當次排程仍顯示來源失敗。Paper 入口輸出的 `queue_dispositions` 列出新增或重讀的結案路徑，可由 `prior_receipt` 追到原件。自然排程驗收需讀回同次收據。

## 5. 彙報與不變事項

稽核時將Task真正`LastRunTime`／result與producer run／時間／外部SHA交叉核對；可變latest的裸`passed`缺乏同次身分時保持unknown，不當自然恢復。PowerShell讀JSON日期須保留字串或轉為同型別ticks比較，避免DateTime反序列化造成假差異。測試pipeline必須在fixture及外層runner隔離DATA_ROOT、OUTPUT_ROOT、CURRENT_OBSERVED_SOURCE_OUTPUT_ROOT；若發現正式metadata受測試污染，先保存原貌與SHA、定位非自然run及影響，不刪改history或藉新測試重播正式writer。人工cache修復需另有精確授權、不可變原件SHA與無活writer的前置核驗，另存修復收據且不當自然執行；具名案例見[Track B驗收](../06_qa/BALDR_TRACK_B_DATA_OPERATIONS_20261022.md#1320-後續唯讀核對與-qa-隔離修復)。

每份 audit 至少包含日期／時區、24 項 repo inventory 的查詢覆蓋、read failure／unknown、兩個 heartbeat 讀回狀態（若有）、新增／恢復／持續 blocker、exact run／receipt／hash、下游結果和下一步 owner。只對新失敗、恢復、完成、超期或需要人處理的差異詳報；例行休市、正常週頻等待、自然成熟等待和既有人工待審依 notification 契約處理。

這項稽核不得自行 HTTP 抓資料、執行 writer／producer／訓練、修改 DB／sidecar／repo output、改 Task／Codex automation／credentials／ACL、交易、promotion、commit 或 push。發現需要修正時，留下具體 affected run、原始 blocker、驗收條件與所需 owner；若另獲明確授權再以獨立 scope 修正。

Read-only 狀態或失敗收據不授權重跑 writer、補跑錯過的自然排程或重建歷史；先保留原始 failure、查同一 run 的終態與下游讀回，待來源及期限資格明確後再依獨立人類授權處理。正式金融資料、正式評分／回測、Paper／Forward、ML Promotion 與交易仍各受正式來源、PIT、金融精度與用途 Gate 約束；`HEALTHY` 只表示本 CLI 核過的同次收據符合其輸入契約，不等於任何正式金融接受或績效證明。

失敗分支的修復後條件各自獨立：Quick add-only binding、BankTaiwan 精確 D→F candidate/manifest/artifact hash 與 receipt gate、Paper 隔離 output 邊界、Forward PIT/cutoff、Formal runtime config、Freshness/Evidence same-run terminal。已核的 Quick 868 rows／14,756 cells 只證明該次唯讀 scope；Bank F counterpart 的 candidate 等 identity hashes 相符，但 migration receipt 缺 candidate.json／manifest.json 精確 PASS。這些工程分支已經必要QA，仍待新自然 run；不得降低 guard 或把一個分支的 PASS 外推到其他 lane。

過往逐日診斷、工程假設與 named QA 時點見[歷史封存區](../09_archive/README.md)，不可用來推定目前排程已存在或已自然執行。現行排程基準與 lane 入口見[排程運維與搬機指南](SCHEDULE_OPERATIONS_AND_MIGRATION.md)。

ML raw 每run診斷位於有效 OUTPUT_ROOT 的 scheduled/ml_raw_pit_refresh/launcher_logs；核有效roots、Python、UTC／timezone、兩streams與child exit。這不是producer receipt；建log失敗73且不啟動child，不能據此補回10/21舊失敗原因。Freshness／Evidence收據明示receipt_root，拒絕內層junction與reparse，repo/output僅沿既有核准mountpoint resolver。

BankTaiwan 的大型 child stdout 仍受 16 MiB artifact 上限約束，不截取前綴冒充原件。Wrapper 可從最後 64 KiB 的唯一 `BALDR-CHILD-TERMINAL-V1` locator，驗證固定 lane 路徑下、不超過 512 KiB 的 `banktaiwan-child-terminal-control.v1` create-only 收據：外部 SHA、invocation nonce、parent run、日期、cost、DB／output root 與 snapshot result／cohort／invocation bytes 必須同次相符；還須通過原 child immutable run receipt 讀回及分類器。完整 stdout／stderr 診斷仍在該次日誌，不能以控制投影或 Task result 授金融資格。沒有 marker、錯路徑、hash／nonce 不符或 child exit 非零均保持拒絕。

Bank 讀回 child 收據時，依 learning runner 的同一規則計算當日 scope 目錄；路徑過長時可能是 scope 雜湊目錄。除正式 run receipt 外，亦可讀取該目錄下身分相符的不可變 attempt receipt；目錄、attempt ID、日期、成本與 receipt 內容不符仍拒絕。驗證通過只代表正確辨識 child 結果，資料依賴失敗仍不得訓練。

Forward 新 run 的實際 fetch 觀測位於 `scheduled/forward_outcomes/source_observations/runs/<run_id>/manifest.json`，相對路徑與 SHA 見同次收據的 `source_observation`。超限或保存失敗會在 outcome upsert 前拒絕；不清理舊產物、不替舊 outcome 補 lineage。觀測時間不是官方 availability，PIT／training 仍為 false；格式與有界保留條件見 [Track B 交付契約](../03_data/BALDR_TRACK_B_DATA_READINESS_CONTRACT.md)。

Quick後續會另保存本輪`daily_price_source_bundle`，只引用當次sync的captured publication；核`scheduled/daily_price_source_bundles/runs/<quick_run_id>/<SHA>.json`及收據reference，不把latest locator或`quick_execution_passed`當自然執行證明。Forward讀來源根仍是config設定，artifact output root可獨立；逐列來源身份binding存在時收據為v2，須同時核rows與bindings各自SHA及chunk位置。缺件回unknown、PIT／training=false；仍須原Quick／Raw PIT／金融Gate，不能因來源身份吻合放行下游或追補舊結果。

Paper EOD retry wrapper 的新自然 run 另產 `paper-execution-retry-terminal-receipt.v1`，預設位於 repo output 的 `paper_execution_eod_replay/terminal_receipts/<UUID>.json`，同目錄 `latest_terminal.json` 只作 locator。自訂 `--gate-output-root` 時，terminal 置於該 gate 目錄同父的 `terminal_receipts`，不落回正式預設根。核 terminal 的外部 SHA、同 UUID／UTC start/end／task／exit、scheduler 時窗及精確 schema，再依原 gate 引用核內容；adapter 對 gate ref 僅作 `shape_only_producer_asserted`，不冒稱已讀原 gate。原大型 blockers 仍在各次 immutable gate，terminal 只留有界摘要與計數；financial 永遠 unknown，保存或 locator 失敗均非零，不新增 retry。

季報有本期資料但 issuer coverage、逐列可得日期或 PIT 尚未驗證時，Freshness 保留 `partial`，並在總警告列出 `source_freshness_degraded:fundamental.quarterly_statements`。Paper EOD 以此識別季報屬非 EOD 來源，仍須核對兩市原始日行情、SQLite 行情及其他同日檢查。若遇到 `freshness_lane_noncurrent_source_unattributed`，查當次 Freshness 原件是否有對應來源警告，再用新自然收據驗證修復。

每日行情候選的 `output` 若為指向 F 槽的 junction，候選驗證與逐列投影使用該既定根的實際路徑讀取，並以 `output/ml_prospective_daily_price_candidates/...` 保存可重現的相對身分；仍逐檔核對範圍、連結、SHA、兩市場收據與取得時間。當日收盤資料只能在實際收件與驗證之後用於相應決策，不回推為當日盤前資料。歷史版本缺少當時原件的部分仍依來源資格獨立判讀。

盤前 G6 研究依賴以已驗官方日曆判定上一交易日。前一交易日啟動的工作可沿用同次完成收據，必須核對 run ID、行情日、SHA 與有時區的完成時間。完成時間晚於查核時刻或無法證明時保留阻塞。資料原件收件時間和研究產物完成時間分別記錄。晚間排程仍由現行入口的觸發時間與原件可得時間共同決定。

PIT 盤前分母抓取的單一 HTTP 請求若因 DNS 查詢失敗（`URLError` 包含 `gaierror`），間隔一秒最多重試一次；HTTP 錯誤、其他連線錯誤和來源驗證失敗不在此策略重試。成功回應仍以完整讀取後的真實時間記錄並通過原有驗證，失敗保留錯誤與重試次數；不同市場來源不補造或合併。此變更已做隔離測試，下一次自然排程仍須確認，並不能改寫 2026-11-20 的失敗收據。

2026-11-19 Quick 的 TWSE SQLite 來源收據為 `no_unambiguous_readback_rows`；以同次來源及現存 CSV 重建發現，多日合併將買賣量整數轉成等值 float，使型別敏感的 projection hash 全部不符。修正後先重驗原 CSV 與原 projection hash，再對合併資料逐欄比較精確數值，最後仍核 SQLite readback；值不同、文字型別混用、來源重複與不明資料持續拒絕。隔離複製資料庫重建 1,099 列收據，1341／2330 讀回 attested；這份收據的產生時間是修正後，不能冒稱原 Quick 同次成功或授予歷史 PIT。需驗下一次自然 Quick 的同次 terminal 與來源收據。

`data_module/odd_lot_structural_evidence.py` 提供離線候選核對：逐日比對 TWSE 全市場日線、盤中及盤後零股的來源日期、股數、筆數、金額、body hash 與實際取得時間，且三個來源都須在決策前取得；失敗維持 unknown。它本身不驗證呼叫端的 capture receipt 權威、未連接推薦資料流程，也不授予正式或歷史 PIT 資格。1341 的七日共 21 份來源已重新擷取並保存於隔離 custody，驗證收據和 raw hash 後，七筆均只在實際擷取之後為候選、在更早決策時保持 unknown；來源擷取與 consumer 驗證尚未接入正式排程。要啟用仍須安全綁定來源收據、足夠歷史視窗、正式整合與回歸，不可直接填補缺價或改寫舊推薦。

2026-11-20 Bank 隔離執行中的 `source_preflight_failed:DailyPriceSourceRevisionError`，其「formal market source revision」訊息對應大盤指數修訂守衛，不是單指 2026-05-20 個股行情修訂。大盤修訂 receipt 位於資料根目錄 `output/scheduled/formal_market_repair_receipts/20260923_run01/receipt.json`，SHA-256 `c3b7625f10f7a7a4c4784ce6d385911f86f8a4fb2762b66253ff81294f10a58e`；計畫範圍是 2014-01-02 至 2026-09-23，來源政策為僅採實際擷取時點，未授歷史 PIT。修復或查核時需分別核對大盤與個股來源版本、決策時點和 Bank 的其他來源合約；不可只因某個 producer exit 0 就判定 Bank 恢復。

大盤逐日原件現在另可用 `read_observed_taiex_capture` 按外部 manifest SHA、來源日期與帶時區的決策時間讀回：重新檢查兩份原始報表、來源內容及時間，不依賴後續變更的整份 CSV。這只返回原件觀測值，並非證明過去某次決策已使用該值、當時 SQLite 已核可或歷史 PIT 合格；既有 current-row reader 的 CSV／SQLite drift 驗證不變。11/18、11/19 真實原件隔日讀回與早於擷取時間拒絕已通過隔離驗證；這條新讀取路徑尚未接入 Bank 或其正式來源合約。

`read_observed_taiex_window` 進一步要求明確逐日 pin 與各自決策時間，缺日期、重複或任何一日驗證失敗均不輸出部分區間。11/09–11/19 九個指定來源日的隔離盤點中，11/16 原件到台北 11/18 06:21 才取得，晚於隔日 11/17 08:30；其餘八個在「次一曆日 08:30」之前取得且原文與 manifest 自身雜湊可核，但並未核官方交易日及當時外部 pin／實際消費，不能據此授歷史 PIT 或判 Bank 恢復。

11/16 欠抓的原因可追至當日 Quick log（資料根目錄 `output/scheduled/data_update_quick/20261116_data_update_quick.log`，SHA-256 `c66c0fee5ba23911f0dbc5dd8f305d443ac0c34f09f46ab0b4a082d4f8d16988`）：官方年度日曆來源返回 2027，但 2026 快取已過期，排程在進入更新前失敗。年度日曆 RWD 備援修正及 11/16、11/17 事後補入見[非 ML 公開資料補齊 QA](../06_qa/NON_ML_PUBLIC_DATA_COMPLETION_QA_20261118.md)。後補資料保留真實取得時間；日曆修正不改寫 11/16 原始失敗。

2026-11-20 台北 10:00 自然 sidecar task exit 2，當次 status 為缺少正式位置的當日 denominator。同 task 的 Paper 開盤來源子程序另回 `waiting_for_frozen_recommendation`，原因包括三份舊 pending receipt，不能把整個 exit 2 歸給 Paper。隔離測試使用 08:00 archive 與 08:11 手動分母可產生 1,996 列候選 sidecar，但 preopen taxonomy 缺失使整體仍 blocked，不是自然成功。Paper queue 的兩份 9/7 舊日曆失敗已查到 tier-1 原件，修正缺檔例外包裝造成 pin fallback 未執行的程式錯誤；兩份實際收據現在可進入原有後續 processed 證據核對，10/12 來源搬遷與完整 queue 仍待驗。

後續以 10/12 前已提交的 QA 文件所固定 receipt SHA 與其來源 hash，對該唯一 frozen recommendation 新增窄幅 D→F 定位；不建立通用磁碟別名。隔離複本實測 9/7 兩份收據與 9/8 已處理結果、來源及 ledger readback 相符；10/12 receipt 亦通過來源驗證。無來源的舊「錯過 session」診斷不再衍生虛假缺 source blocker，原 10/12 待處理事件仍被保留並回報 `pending_execution_session_missed:2026-10-12`，不能補造成交或直接宣稱 queue 已恢復。共 88 個定向測試通過；自然 Paper source capture 尚未重新驗收。

2026-11-20 唯讀隔離帳本核對：`paper_trade_ledger.sqlite` 的 `paper_trade_ledger`、`paper_trade_transitions`、`paper_trade_daily_operations` 三表，10/12 均沒有列。此範圍只證明該隔離 Paper 帳本的現況，不證券商或其他帳本；舊 10/12 blocker 為當日 1435 開盤價缺值。下一步需設計可重驗、具原來源身分且明示 no-fill 的過期結案收據，讓未來 session 可繼續，並保留舊 pending、無正式成交與不回填邊界；不得將零列本身當成已完成結案。

上述 no-fill 機制已完成：結案 receipt 每次讀回都重驗原 pending receipt、推薦身分與日程，並以 SQLite 唯讀交易確認對應 portfolio/session 的 ledger、transition、daily operation 均無列；已過執行日、無 ledger append／broker／formal credit 才可作 rejected 終態。10/12 收據已按此追加於 repo Paper receipt root，檔案 SHA-256 `e73f5ea16d7620fd6247ef9ddf80e6104c793c484ee4382408c1e38ee7be3458`，原收據與帳本主檔 hash 不變。89 個測試與隔離 queue 讀回通過。11/20 台北 10:16 手動 source capture 以原 frozen recommendation 成功保存官方來源，manifest SHA-256 `615d4e3fe299c8a02a80c24433f30cd45aa9db2590affaa731b76071bb8b63ff`，且 durable readback 成功；這是 10:16 實際擷取、不是 09:00 成交或自然 10:00 run 成功。PIT sidecar 及後續 EOD 同次驗收仍各自待處理。

TDCC candidate 過去只在週一抓最新週，若週一 Quick 在來源步驟之前失敗，本週後續不會自動補試。Quick 現在仍保留週一例行擷取；其他日子在已驗官方日曆能識別前週最後交易日、且既有 candidate DB 的最新 TDCC 日期落後時才補試，缺 DB／無法判斷日曆時保留原因，不猜日期。11/20 台北 10:24 將官方最新 11/13 snapshot 的 4,125 筆補入獨立 candidate DB，逐筆 reconciliation、unique keys、SUCCESS checkpoint 及 observation 讀回通過；可得時間為本次實際取得，不是 11/13 歷史 PIT。dry-run 亦由既有工具建立一份 candidate backfill summary，未寫正式行情 DB。99 測試通過、1 skipped；下一次自然 Quick 與 freshness 尚待核對。

11/19 信用交易在 Quick 執行時雙市場來源尚未就緒；11/20 台北 10:28 手動補入 candidate DB，上市 1,311、上櫃 923，共 2,234 唯一鍵，兩市場來源、checkpoint 與 observation 已讀回，實際取得時間保留在 11/20。已新增固定台北 07:45 的 `baldr-credit-candidate-preopen-retry`：只在前一官方 session 的 candidate 缺漏時補試；已齊不連網，資料來源不齊或 checkpoint 與列數不符不報成功。手動 Scheduler 同次 terminal exit 0、業務 receipt `already_current`；非自然觸發，下一自然 run 另驗。當次唯讀 registration checker 含 ODL 與 credit 任務，23 項 action／trigger 可讀且符合；後續 repo 靜態期望已增至24項，valuation retry 主機狀態須另行唯讀 readback。這不代表業務狀態全部通過。

ODL 總報酬指數若 HTTP 200 但 JSON 解析失敗，正式候選收集可保存不超過 4096 bytes 的同次錯誤回應，檔名與 SHA 見 source receipt；寫入失敗或超限仍保留失敗，不以錯誤內容作行情。11/19 當次沒有原文，不能事後補稱已查驗。此新診斷行為尚待自然 run 驗證。

MOPS 每日人工研究查詢的來源狀態 `fail` 通常仍阻擋。只有官方 URL、HTTP 200、完整原文及 hash、空 data、「查無公告資料」訊息和查詢日期均吻合，才記錄為該 market/item 的已驗證無公告；原始 status 保持 `fail`，原文與 hash 保存於隔離診斷，不表示該公司未申報或財報數值可用。2026-11-20 單項實測得到此回應；先前完整矩陣另遇 ReadTimeout，後續手動獨立重跑 11/19 單日 16 組 query 全數核對、24 公告且 8 組官方無公告。該輪缺多日 baseline，仍不得進正式 PIT 或 production scheduler。

依使用者授權，11/20 台北 11:19 將上市／上櫃官方估值重新擷取並以 create-only 追加到 `FA_Data/output/current_valuation`；兩市場資料日皆為 11/19，分別 1,087／894 個唯一代碼。現況 provider 以 2330、6488 真實讀回兩市場 coverage ready；逐欄缺值仍保留。此為手動追加，實際可得時點是 11/20 11:19，不改寫 11/19 自然 wrapper 的收據、不表示歷史 PIT，後續自然擷取仍須另驗。

新增 `baldr-valuation-preopen-retry` 固定台北 07:50：由已驗官方日曆決定前一交易日，以現況 provider 檢查上市與上櫃來源日期；雙市場已齊即不連網，缺少或落後才補試官方來源。來源損壞、日期超前、日曆不明或補試後未同時符合目標日皆 blocked；補試保留原件、實際取得時間及獨立收據，不改正式 SQLite 或回填歷史 PIT。手動測試為 `already_current`，自然觸發及來源延遲時的真實補試仍待驗證。

`data_module/odd_lot_custody_binding.py` 可用外部提供的清單 hash 重驗隔離候選的收據、原件、來源身分與完成時刻，完成時間晚於決策時拒絕。這個外部 pin 必須由未來接入的可信執行收據提供；自行即時計算清單 hash 的探針只驗證內部一致性，不能證明正式綁定。該讀回尚未接到推薦排程。

隔離零股研究候選現在也套用共用的台北 20:20 日行情時間邊界：當天更早的決策不得使用當日行情。到達該時間只解除時鐘限制，仍不證明個別來源已取得；原件的真實取得時間及外部 pin 仍須另驗。這項保護不改寫正式行情、不消除既有 cohort partial，也不代表推薦排程已接入候選。

已觀測大盤原件的研究讀取器也套用相同時間邊界，即使官方資料更早取得也不得於當日 20:20 前使用；仍需逐份驗證原件 hash 與實際取得時間。此讀取器尚未接入 Bank 的歷史回放或解除其來源修訂阻擋。

Bank 的 current-observed 研究輸入改從同次 G9 的 terminal receipt 取得 G6 run、來源根與 terminal SHA；來源日期及 snapshot 綁定不符、收據缺失或等待未完成時不提供 pin，也不改用可變的 latest 身分。下游仍重新核 raw 狀態、原件、日期與實際可得時間；輸入指紋記錄此 pin，避免不同輸入誤用同日既有結果。這不解除歷史來源修訂或正式 PIT 阻擋，須另驗自然排程的 G6→G9→Bank 同次收據。

舊 current-observed 研究使用當日收盤價作為起算價，但 10/06、10/12、10/14、10/15 四份本機輸入分別在當日台北 21:37、21:42、21:40、21:37 才保存，晚於當日 13:30 收盤；不能視為當時已凍結的自然決策或可成交績效。排程 learning 路徑現拒絕將收盤後輸入配當日收盤價建立新 capture，也會在該路徑產生 outcome／hook／fit 前拒絕舊不合時序輸入；原件保留。這項檢查尚未覆蓋所有獨立 consumer，亦尚未完成盤後決策使用下一交易日入場的新契約。先前相關測試失敗已釐清：日曆改以觀測當時時鐘讀既有離線 cache，測試修正台北 20:20 的 UTC 換算與 personal 中央 lane 呼叫，並確認觀測後才取得的日曆被拒；本輪三個相關測試檔 127 passed、1 skipped，初次失敗記錄仍保留。這不是整條自然鏈的驗收。

同一時序檢查已延伸到獨立 current-observed outcome 建立、既有 outcome 讀回與 personal H20 input port；原始 input capture 的 custody reader 仍可供稽核，不能因讀到檔案就授自然績效。相關六個測試檔 129 passed、1 skipped；其中 source batching／SQLite 複本 fixture 僅為測試其獨立責任而明示隔離時序檢查，另以未繞過的測試驗收 outcome 建立、outcome 讀回與 personal input 的盤後拒絕。完整 consumer 清冊、次交易日 entry／label 與自然鏈仍待驗收。

`data_module/after_close_research_entry_plan.py` 是未接線的研究候選：按台北 20:20 邊界、來源可得時鐘及決策當時離線官方日曆，規劃下一官方 session；未知中間日期不跳過，需後續重驗臨時休市與成交能力。單一大盤來源入口會以外部給定 manifest SHA 重讀兩份官方原件並核來源取得時間，不自動授予其他來源資格。11/19 真實推薦決策與單一大盤來源探針，原件可在決策時間讀回，預定 11/20 09:00；未證明推薦實際消費該來源、無成交價格或訓練資格，亦未接 Bank／排程。隔離與真實日曆探針通過，不等同次日成交。

2026-11-20 工程接線更新：Quick bundle 現在可同次固定 TWSE、TPEx 與 TAIEX 的來源 publication 身分；推薦排程在執行前要求同次已完成且三來源齊備，並在 postprocess 將推薦 cohort 實際 SQLite 行情與 TAIEX readback 對回該 bundle，結果設定保存消費證明。Learning 的盤後 current-observed capture 在台北 20:20 後可依同次 Quick TAIEX 原件及當時離線官方日曆建立 T+1 研究計畫；到計畫交易日再要求新 Quick 三來源齊備，驗證個股與大盤當日開盤至收盤毛報酬並保存不可覆寫 outcome。以上均為工程／研究證據，不證明可成交或真實填單，不授歷史 PIT、正式訓練資格或自然排程驗收；報酬不含成本，須另以後續自然收據驗證。

11/19 Quick 同次行情 bundle 經正式唯讀 loader 驗證可讀，但該 bundle 只有 TPEx publication，沒有 TWSE publication；它在推薦執行前完成，不足以單憑時間證明推薦消費該 bundle。當次推薦 canonical artifact 紀錄 `DefaultRecommendationMarketDataProvider` 的行情日及 frame fingerprint，未包含該 bundle hash，亦未綁定已核對的 TAIEX manifest；目前不能把單一來源探針升格為推薦 cohort 的完整來源證據。Quick 的 TWSE 證據產生器後續修正仍須自然執行驗收。

推薦排程新增 `quick_bundle_observation`：在呼叫推薦前以嚴格 loader 讀取當時來源 root 的 Quick bundle，記錄 bundle 身分、來源種類、完成與實際讀取時鐘；若不存在、驗證失敗或 bundle 完成時間晚於 invocation 起始則為 unknown。此欄只表示讀到索引，固定 `source_consumption_proven=false`，不保證推薦 frame 與 bundle 相同，也不改 cohort 品質或授歷史 PIT／訓練。11/20 用 11/19 的決策時鐘事後探針只讀到 TPEx；讀取時刻為 11/20，不能補稱 11/19 有這份觀測記錄。後續自然 run 須核同次 receipt，完整來源／frame 綁定仍待完成。

11/19 唯一推薦標的 1521 的收盤價 24.45，與保留的同日 TWSE 原始回應及隔離複本核對一致；原始回應於台北 20:20:23 取得，早於當次推薦 21:10。列級 publication 是 11/20 才在隔離環境重建，不能回填成 11/19 當次證據；一致的單一價格也不能證明全部歷史資料、指標或整批來源均在決策前可得。

`app_module/recommendation/odd_lot_candidate_history.py` 為隔離研究建立證據綁定的行情 prefix：每一缺價列須完整匹配三來源及本地股數／筆數／金額，部分缺價、未證實缺口、錯誤預期行情日或異常 OHLC 均拒絕。對 1341 的真實 80 列，以同次收據核對後保留 73 個有效價格，使用排程策略設定隔離試算可產生五項指標及有限分數；它不是正式推薦，原行情歷史來源可得時間尚未完整驗證，亦未接入排程。

2026-11-20 09:27 Asia/Taipei 後查 TWSE `STOCK_DAY` 的 1341 逐月資料，完整保存五份來源與取得時間；與目前 SQLite 最後 80 列的 OHLC、股數、筆數及金額逐欄比較 80/80 一致。此結果證明新擷取資料與當前 DB 一致，不能證明各列當年或擷取以前已可得；來源候選清單的受信 pin、決策綁定及推薦產品接線仍待完成。

同日 09:30 Asia/Taipei 隔離 probe 使用固定來源清單 hash 重驗兩組來源，在來源完成後凍結當次候選時間，重讀並比對同一批 DB 列，再用排程策略測試：80/80 與官方來源一致，排除七個有零股證據的缺價候選後保留 73 筆，五個必要指標及 score 均可產生。此僅驗單一 symbol 的現在時候選，不能替代同次全 cohort、自然排程、歷史 PIT 或正式 consumer 的來源綁定。

同日 200 檔隔離對照以既有基準與候選各跑一次；候選保留原股票順序，只替換 1341 的已核對歷史。兩次各 200 檔，cohort coverage 從 partial 變 complete，篩選狀態僅 1341 改變。首次候選 probe 把 1341 移至名單尾部，導致母體改變並被判失敗；修正順序後才使用新結果。這是獨立 research 檢查，不是自然排程、正式建議、歷史 PIT 或訓練驗收；其他股票的數值或完整輸出並未因篩選狀態相同而被宣稱逐欄相等。

決策所用的市場日邊界固定為台北時間 20:20，夏令與冬令時間均相同；當日資料仍要在原件實際取得、驗證完成後才可使用。Freshness 報告另有 Pacific 04:30 的排程稽核時限，不能將它當作資料實際可得時間或決策市場日邊界。重述研究 raw-source scan 使用逐列讀取，年度原件解壓總量上限為 4 GiB，逐列、筆數、壓縮檔與 SHA 限制仍適用；舊版 2 GiB 收據依其自身上限驗證。

盤前 Rule source 首建時，日線視窗最後日期還須等於離線官方日曆確認的上一交易日；過舊或日曆不明仍阻擋。2026-11-20 盤前原固定名單中的 5371 因官方股份轉換停止交易，實測為唯一不足 20 筆的成員。使用者已確認未來以 3718 接替，新版 1,932 檔名單、原 parent 與官方公告 SHA 留在 `FA_Data/output/formal_prospective/clock-20261123-owner-5371-to-3718`，依 clock 契約自 2026-11-23 起生效；原名單不覆寫，兩代碼歷史價格不拼接。模擬讀回不代表自然盤前 producer 已成功，當天若上一交易日行情尚未完成仍須阻擋。

Rule source 若因固定名單歷史不足而阻擋，新的同次 status 會在 `rule_universe_diagnostics` 列出缺口總數、最近來源日及最多 50 筆代碼／原因；`sample_truncated=true` 表示清單未列全。沒有來源列、有效觀測不足與已觀測值不合法分開記錄，不能把缺列直接判為停牌或下市；必須查官方事件原件。既有 blocker 和 fail-closed 行為不變，舊收據不會被回填。

2026-12-07 盤前 Rule source status 為 `blocked`：固定 1,932 檔中 8183 在截至 12/04 的視窗只有 12 筆有效觀測，最後觀測日為 09/22；該 status 的 SHA-256 為 `6d789ce596810356be1dc54b3f56c217728b1a8a4bd9e5dfc1edb681f9ef147d`，與當日 Evidence transition 收據所記政策來源 SHA 相同。既有[官方事件核對](../06_qa/ASTRA_ENGINEERING_CLOSEOUT_20261003.md)記錄 8183 於 10/01 終止上櫃；最新候選 baseline 的固定名單仍含該代碼。這是來源與固定母體的具體缺口，須由母體 owner 決定合法的新版本及生效日，不可覆寫舊名單、拼接行情或放寬完整歷史驗證。當日 health market source 另因身分未核實而 blocked，這兩個阻擋須分別檢查；修正候選不代表自然 Evidence 已通過。

2026-12-08 Owner 已決定只移除 8183、採用 1,931 檔；新版本 `clock-20261209-owner-remove-8183` 已建立並讀回，依官方年度日曆自 12/09 生效，舊版與歷史未改。排程操作仍應查看生效日的自然 Rule source receipt、同次 Evidence 與 health source 身分；發布新名單及模擬選擇器不等於自然 producer 已成功。[新版本與核對](../06_qa/B07_OWNER_UNIVERSE_8183_20261208.md)

12/08 08:00 自然 Rule source 仍沿生效前舊名單執行，為 blocked、exit 2；截至 12/07 的未截斷缺口只有 8183，11 筆有效觀測。status SHA-256 為 `2a4b7004fd5ac1063a28c9307136b64972b9fc57a96075ab59c92abd3b451d2d`。不要重跑或回填為當日已過的盤前證據；12/09 的 source window 仍須以當日自然收據核對。

G6 研究索引中的舊 D 槽路徑保留原貌；現行讀取只對既定舊研究根下的項目核 F 槽同相對路徑與原始 terminal SHA，缺檔、連結或雜湊不符仍拒絕。日價修訂收據的搬遷核對使用既有固定證據；收據或搬遷身分不符時不能以路徑替換繞過。這些檢查不賦予歷史 PIT 資格。

重述研究的缺價聲明與該批來源一樣，以完成來源驗證的時間作為可得時間；缺價窗口仍阻止對應報酬計算。檢查結果 artifact 時須同時核原始資料與缺價證據，不能將當次處理時間回填成歷史決策時間。

10/22 舊 Paper gate 沒有 producer run ID／起訖時間。Reader 可在固定 raw SHA、exact schema、來源 stale、write=false 及 scheduler 五分鐘時間關聯成立時，顯示具名 BLOCKED_SOURCE；明示 `scheduler_time_correlated_not_producer_run_id` 與 blockers 未逐條驗證。整體仍 EXECUTION_FAILED，financial／observability仍UNKNOWN；不將這項舊 gate 投影當新 terminal 自然驗收。

校準 official child 不再以可變 latest 當本次輸出；以 `scheduled/recommendation_calibration_learning/runs/<aggregate_run_id>/official_market_events.stdout.bin` 的有界原件／SHA及publication pins傳給真正source-contract reader核 expected／observed。`last_good_fallback` 明示非同 invocation，不能把先執行過官方 Task 當 downstream 已使用同版本。詳見 [Track B 契約](../03_data/BALDR_TRACK_B_DATA_READINESS_CONTRACT.md)。

核Codex heartbeat執行時，由原automation TOML的target thread定位，再以native `read_thread`核具名turn的heartbeat automation ID、aware dispatch時間、started/completed、status與error；只保存必要摘要，勿將整段歷史／工具輸出載入報告。`completed`只表示本輪監測完成，監測內的producer成功仍須精確原件；名義查核時點與實際dispatch不同時分別列出，原因未暴露就UNKNOWN，不改排程或假設漏跑。10/22兩輪已如此讀回，見[具名證據](../06_qa/BALDR_TRACK_B_DATA_OPERATIONS_20261022.md)。

### R7 資格、Legacy 與期別查核

Forward新資格入口須整組提供外部binding path/SHA、temporal role/cutoff與exact bundle run/path/SHA；部分配置直接拒絕。未配置沿原identity-only，不授PIT/training。以完整本機publication inventory重播raw/custody/projection建立ledger；集合完整只指本機保存版本，不能外推官方歷史。依role分開核決策基期與事後outcome cutoff；available_at必須不早於實際觀測與收盤下界，written_at不是官方發布證明。

R8 scheduled入口可接`decision_baseline`，但必須驗事件canonical hash、有效research capture context及capture/decision不晚於本輪cutoff，並先登記政策供讀回；缺件逐事件unknown，不從任意metadata或收據自帶cutoff建立信任。結果價明確使用`outcome_realization`，不得沿用baseline政策。這不授自然盤前證據或正式金融PIT。相同來源／完整列hash相同的多份publication，只有exact bundle primary明確選中一份才讀回；ledger仍檢查所有已保存修訂，真正數值更正及跨來源歧義不放行。

Weekly遷移讀回僅接受固定10/19 run/terminal與封閉D/F mapping，逐次核Root、Relative、bytes及SHA；同根新收據、原件漂移或proof替換重新拒絕，不快取永久可信。當前5/6 partial及human review保持，詳見[六包複核](../06_qa/BALDR_TRACK_B_SIX_PACKAGE_REVIEW_20261023.md)。

`qualification_proof_sha256`僅校驗內文完整性，不能當簽章或獨立授權。Consumer必須提供可信resolver/policy/ledger重驗接受來源、用途、版本和時間。Observation reader逐項核schema、相對路徑、count/hash、row/binding位置與有界regular-file讀取；原件改動、根外路徑、連結、壞schema均拒絕。

Legacy清冊16/28/44僅聲明分層，不要求查詢總121以湊成功。普通reader須逐筆獨立原SHA證明（固定Git原文或外部精確pin）及DB row/current raw核對；弱證據限顯式audit envelope，不能丟掉research_only/custody_verified。讀回不得改推薦DB；未完整恢復時全量維持失敗，不把partial清單當完整。

搬遷不得用D→F文字替換授來源身份。repo/output既有掛載點的別名僅限同實體、具名路徑欄位且下層無新連結；不存在的舊D來源需獨立遷移custody，不能以F檔存在替代。Formal taxonomy同日有多來源時必須明選root，禁止默選第一個。

PIT 分母的政府授權文件只接受已逐一核對並登記的完整文件指紋；2026-11-20 已核對新增的網頁建置版本，條款正文與舊版一致。新產物記錄當次實際匹配的指紋及原始回應 SHA；未知版本、條款改動、來源 metadata 或 URL 不符仍拒絕。舊分母收據可依既定前版 producer 雜湊驗證，不回寫原收據。當日隔離重抓可用來查錯，不代表自然盤前排程成功。

Weekly除了raw bytes／sidecar核對，core stdout、record、payload、monthly status selected dates、artifact query dates及每query manifest必須完全相同期別。原10/19真區間10/12..18，舊Gemini package文字10/09..15不作事實。sii/F26逾時無raw，仍5/6partial；月營收parity不能替代公告query。保留原件，另建修正審核包，不重跑producer偽造自然成功。

2026-11-20：Quick、Evidence、G6／G9／Bank 及盤前／盤後交接等 15 個啟用中的每日排程已固定台北時間；Quick 為 20:20，Evidence 為 21:15。Windows 在 Pacific 夏令時間會顯示不同本地時刻，應依含 offset 的 trigger 換算；排程註冊相符不等於自然業務成功，須核同次收據。原三個停用項及週收集未變更。
