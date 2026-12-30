# Baldr 排程共用查核流程

先執行 `.\.venv\Scripts\python.exe scripts\inspect_scheduled_task_registration.py` 盤點工具涵蓋的 29 項具名工作，再用 `Get-ScheduledTask` 與 `Get-ScheduledTaskInfo` 補齊主機上名稱含 baldr 的工作。2026-12-23 主機基準為 32 項、24 啟用、8 停用；12/28 已新增 13:20 台北 Paper event source 補試及兩個已到期隔離 QA 任務，實際狀態以當次清冊為準。停用項含 `baldr-credit-candidate-preopen-retry`、Decision Evidence capture、Forward Outcomes、Direct ML 維護、ML Promotion Evidence、ML Promotion Authority、ML Allocation Copilot 與 ML Allocation Forward。已知 `baldr-decision-evidence-capture-daily` 的停用排程格式差異保留原紀錄。台北 12/29 新增獨立快照工作 baldr-decision-snapshot-only-daily，已讀回 Ready、Enabled、22:30 +08:00、30 分鐘重試 2 次；同日 Quick 終態與正式收盤日期核可後才補足研究快照。原 Evidence capture 保持 Disabled，首次自然成功待驗。[快照恢復](../06_qa/DECISION_SNAPSHOT_REFRESH_20261228.md)。若查詢受沙盒限制，記 `UNKNOWN (sandbox_query_restricted)` 並回查不可變收據。

按已啟用任務比較 `NumberOfMissedRuns`、上次執行和同批收據。自上次成功查核起查 System log 的 User32 1074，並用登入紀錄與排程時窗核對。首次發現正值、計數增加、新重啟事件或實質新影響時通知，依任務與計數及重啟 EventRecordID 去重。補查前次晨報或晚報缺席期間。漏跑判定須核資料日與收據，依政策停用的工作保留歷史狀態。

每日查核同時維護上一輪未解除的業務問題。逐項記錄任務名稱、預期交易日、失敗根因、實際上次合格業務收據日期、同次 terminal 與 SHA、修復版本及下一個可驗收時點。Windows exit 0、休市跳過、更新了 latest 或修復測試通過時，未達原業務契約的歷史缺口仍保留列管。必須讀回合格原件與同次下游終態後才能標記恢復；當日尚未到期列為待驗收。晨報與晚報共用未結清單並逐筆續查，包含 A0 持倉及見證、PIT 分母與 split producer/consumer、Paper、週收集各子步驟及正式資格，勿因下一自然日開始而刪除舊問題。

台北 18:35 的 `Baldr-PIT-Credit-SBL-Daily` 須查 `output/pit_snapshots/credit_sbl` 同日 failures、daily 與三份原件 SHA。逐來源核對 `observed_at`、`verified_source_date` 和重試次數，日期落後要另列。TPEx 傳輸中斷或 HTTP 502、503、504、522、524、525 最多四次，間隔 2、5、10 秒。只承認實際觀察時點的候選資料，隔離重驗不可補算既有缺日。

只讀 PROJECT_SNAPSHOT.md 頂部與 BALDR_SCHEDULED_AUDIT_RUNBOOK.md 相關節次，遇設定差異再讀 SCHEDULE_OPERATIONS_AND_MIGRATION.md。受控 Python 檢查使用 `scripts/run_bounded_qa.py`。更新 memory.md 時保留最新基準、上次成功查核時間、告警去重資訊及未解除問題（<4KB）。

12/28 Paper 原凍結推薦已追加 `missed_session_no_fill` 零成交收據（SHA-256 `6650229a75dcac3422ba72ff113eb376f43c9af6d0060271edb6c25b11aa0edf`）。原 ledger 三表零列且整檔 SHA 不變，queue loader 已認列終態。原擷取失敗及 gate 原件保存在 receipt root 的 `pre_gate_evidence/`；下一交易日擷取入口也會對符合相同契約的前日缺日自動結案。仍需查 08:25 持倉快照、下一份合格 frozen recommendation、當日 source capture 與 EOD ledger，維持 12/28 研究缺日註記。驗證 `output/tasks/paper-1228-gap/`。

12/29 08:00 PIT company archive 已驗證 2,005 列及 2314 排除，Rule Source 成功；denominator 的 TWSE JSON 兩次 DNS 11001 失敗，split taxonomy 仍阻擋。雙市 JSON 的 DNS、暫時 gateway、逾時與 reset 統一最多四次（2／5／10 秒），其他分母官方端點有限三次，仍受 08:30 截止與原件驗證。盤後實源診斷保留實際時點，不授予盤前資格。12/29 08:05 A0 第17筆遠端見證通過，Paper 08:30 preopen 快照成功建立、6 檔持倉、零交易轉換、ledger SHA 不變。待自然成交與 PIT 完整性驗收。

12/29 隔離全來源重驗遇 data.gov 授權頁指紋變動；拒絕原件與 12/28 保存頁只差單一 Nuxt buildId 和 Cloudflare email 混淆值，限定替換後全文 SHA-256 一致。新增精確核准指紋 `ee5c3223a8bd52be816ff581ebd887cfe97d87a3e8f04035cbcf9f3e91a4e670`，保留既有 producer hash 相容與未知版本阻擋。拒絕原件及 HTTP 收據在 `output/tasks/scheduler-all-recovery-20261228/dns-20261229-isolated-denominator-v2/`，逐位元組比對與回歸在 `dns-20261229-probe/license-registered-qa/`。12/30 08:20 自然驗收續查，12/29 未取得盤前完整 taxonomy 的缺口不消除。

12/29 大型重構整合後複核 27 項具名 Windows 登記，action、工作目錄及 enabled policy 全相符；唯一既知差異為停用的 Decision Evidence 排程格式。Paper 開盤擷取與 EOD 均使用 `paper_frozen_*.json` 固定 queue 範圍，歷史未凍結推薦不參與選取，既有 pending 精確身份 fallback 維持。Windows PowerShell registrar 與 Route B wrapper 採單次程序 RemoteSigned，未變更系統 policy；registrar dry-run 成功且 writes_performed=false，Route B 未啟動。實際 PIT 舊 archive、兩份 denominator、Paper 零成交結案與 A0 35 筆 manifest 由重構後入口唯讀重驗通過。證據 `output/tasks/scheduler-refactor-compat-20261229/`。

12/29 晚間 Quick 雙市及 TAIEX bundle 合格，SQLite 1,980 筆，Recommendation 已建立 12/30 真正凍結推薦。Freshness 四項基本面警告仍未解除，Paper EOD 依原契約可用合格行情繼續。Quick 的月營收研究 candidate 遇 TPEx reset 後 timeout；新增各一次有限開線重試，child 上限120秒；隔離重驗取得11月 TWSE 1,090、TPEx 900列。原自然失敗收據保留，研究原件不授予正式資料寫入或歷史 PIT。證據 `output/tasks/paper-1228-gap/evening-20261229/`。

12/29 基本面四項警告重驗：正式11月營收表及治理映射均零列，當日 MOPS 靜態快照1,876列全部未匹配，正式 dry-run 阻擋；取得數值 candidate 不等於可用公告映射。正式 Q3 財報已有64,977列，仍缺發行人及逐列可得性證據。12/28 weekly 現況 child 已套用84,499列，覆核六份財報及月營收 raw SHA，Q3 現況 TWSE 1,093／TPEx 903、11月現況 TWSE 1,001／TPEx 873；12/29 MOPS 靜態快照新增 TPEx 6599、7762、7881，既有下一次 weekly 1/4 10:00 台北更新。OpenAPI 1,990列和 MOPS 靜態範圍不同，不作完整發行人分母。Freshness 現況排程標籤修正為 weekly child，時間取最新期別的實際最新觀測，明示 issuer denominator 未完成；保留 partial。正式寫入需另行核准來源與精確範圍。證據 `output/tasks/fundamental-warning-audit-20261229/`。

同日 23:25 後以隔離 F22 公告原件12個視窗（2,003列）交叉驗證11月 MOPS 數值快照，1,876 筆完整公告日期對應，3323 公告僅有日期，時間欄保持空值。按既有 snapshot session 規則設定數值可得日12/30，guarded recovery preview `ready_for_apply=true`、`formal_apply_eligible=true`、新增映射1,876、衝突0；待 owner 明確核准正式套用，不因預演成功宣稱已寫入。Q3 正式64,977列全為 degraded，1,947個既有發行人，與現況源範圍及原發布資格分開。10月正式表僅三筆既有 F22 detail revision 需保留；另行準備10月缺日候選。11月正式恢復證據 `november-mapping-review-v3.json` 與 `november-mapping-review-only-v3.csv`。

10月 F22 隔離原件12個視窗（2,033列），已完成守護部分範圍預演1,862列、可得日12/11、映射零衝突。原快照1,867列，保留既有6825／7848／7867；2314／6264缺合格 F22 事件排除，範圍 manifest 保存於 `october-scope-review-only.json`。10月正式套用仍須 owner 明確核准。Q3 當期3,894個已存在公司／報表類型鍵，既有驗證公告原件可對應3,886，補抓10/05–10/25十八個查詢（15成功／3官方無資料）再找到6鍵；僅7848兩鍵尚無對應公告證據。公告鍵匹配3,892/3,894 仍未與數值來源版本完成精確綁定，正式 Q3 degraded 不變。1/4 週季度候選、現況及營收更新自然驗收續查。

12/28 TPEx 日行情連線逾時缺日，Quick 單次請求增至四次，缺日再以 30／60 秒間隔補試兩輪。21:00 自然 freshness launcher 對同日已結束且明列 TPEx 缺日的 Quick 自動補試原 producer 一次，保存首次 Quick 收據並重驗原 TWSE 與 TAIEX 證據後重建 freshness。21:10 自然推薦最多等待此補試 30 分鐘，手動 freshness 保持唯讀。Paper dependency gate 允許明確 TPEx 缺日衍生的 freshness blocker 等待重試，其他未知 blocker 停止。A0 保留原 07:50／08:02／08:14 自然補試及 08:30 鎖單截止。12/29 台北 04:39 使用專項授權完成 12/28 TPEx 874 列原件、CSV 與 SQLite publication，A0 追加 settlement 與 decision 至 35 筆。Paper 跨日已無到期可執行推薦，須追蹤 12/28 無成交及下一次正常 frozen recommendation。證據 `output/tasks/tpex-recovery-20261229/`。

### 基本面缺漏自然恢復（台北 19:00）

Owner 已核准未來可驗證的正式缺漏期別持續補回。`baldr-fundamental-recovery-daily` 每日台北 19:00（冬季美西 03:00）獨立執行，有界 60 分鐘，晚於台北 19:15 的 catch-up 延至下一自然日，避免撞入 Quick、推薦與 Paper。`scripts/scheduled/register_fundamental_recovery.ps1 -PlanOnly` 可唯讀檢查固定時區、action 與 principal；正式登記只建立新任務，不能用來啟動或覆寫其他任務。

- 月營收核對已到期雙市官方快照與正式 SQLite 缺少的公司；最新期優先，並追趕最近十二期整期缺日，每次最多三期。保留已取得的數值快照及 F22 各官方原件、雜湊、公告事件與保守數值可得日。暫時性查詢最多兩次，完整日期窗或市場身分不符便保留 pending。僅可確認的缺失公司才由既有 guarded recovery 備份、mapping 合併、交易與逐列讀回；跨檔中斷先辨認原 journal。現況月營收缺失鍵用原件重驗後獨立追加，沒有歷史 PIT credit。
- 財報現況六源 HTTP 暫時失敗最多三次，保留嘗試原件；每日補試依既有最新狀態、六份原件 SHA、季度與 SQLite 實際列數判斷。週公告漏窗有獨立補試及官方成功原件讀回，未成功的日期窗跨日保留。正式財報缺失或 degraded 的公司／報表類型另產生證據清冊，依優先序每日使用既有 T57/T164 candidate builder 擷取一家公司；若官方 XBRL market 不一致且完整、唯一的三種公告原件可驗，使用既有嚴格市場 identity fallback。未有報表數值版本與正式項目語義橋，候選保持研究用途。
- Freshness 以實際台北日期對照正式月營收可得日，並對照可驗證的雙市官方 snapshot 公司鍵，當期存在但缺公司時標 partial。等待、來源拒絕與已驗證補回各自保留，不能靠核心排程 exit 0 推定所有基本面完整。
- 收據：`FA_Data/output/scheduled/fundamental_recovery_driver/<run>/terminal.json`、`fundamental_recovery/<run>/terminal.json`、`current_fundamentals/*.terminal.json`；財報公告與候選來源在 repo `output/research/fundamental_announcement_recovery/<run>/terminal.json`。若 source 仍缺，下一自然日繼續；正式交易、Paper 鎖單與其他策略權限維持既有契約。

2026-12-30 工程驗收：官方 12/29 兩市場 1,876 筆月營收與 12 個 F22 日期窗隔離重播，模擬一個 522 後自動補試，正式營收 1,876 筆與現況觀測 3,742 筆精確讀回，重跑零新增。12/28 六份現況季報原件隔離重播 80,763 筆，逐列讀回成功。證據 `output/tasks/fundamental-auto-recovery-20261230/`。2026-Q3 真實正式表仍有 3,894 個 degraded 公司／報表鍵及目前觀測範圍內 2,094 個缺少正式數值鍵，須持續完成精確官方報表版本／語義橋，現況取得成功不代表正式財報已恢復。

### 正式季報原件直接列恢復（台北 15:30）

`baldr-statement-direct-recovery-daily` 每日台北 15:30（冬季美西前一日 23:30）獨立處理現況官方觀測中缺少整張正式季報或已有同一嚴格直接列來源而仍欠完整範圍的公司／期別／報表類型；部分直接列下次仍可追加，既有其他來源的報表保持審核。最多 32 家，遇時間預算則下一自然日續接，晚於台北 15:45 的 catch-up 延至下一自然日。逐家公司保存 T57 正式發布清冊、官方下載 form、生成的同名 PDF 連結、PDF 長度／SHA 與官方 XBRL 原件；依 PDF 原始合併報表之明示期間、幣別與單位，以及 XBRL entity、context、scale、官方 row code 和同值證據，只產生可唯一核對的直接列。現金流量表採年初累計欄，損益表採明示單季欄，資產負債表採期末欄。跨市場歷史身分與現況市場分開保存；個別財報不混入舊合併 schema。來源或欄位未驗證時原缺漏保持，不能當成完整 statement。各日合格候選只建立一次正式 SQLite 備份、交易前核對自然鍵、單一交易追加與逐筆對帳，提交後又讀回。舊正式值、資料日期與歷史決策保持原貌。每個批次 `FA_Data/output/scheduled/statement_direct_recovery/<run>/terminal.json` 記錄實際缺口、來源、待重試及寫入；原件及 mapping 在同一 run，未終態批次會於下一次自然執行辨認提交情況並另建證據。

7848 第三季官網 XBRL 歷史市場為興櫃，目前觀測為上櫃，原 OTC 候選拒絕市場錯配。獨立 T57 清冊確認 2026-11-12 18:09:42 上傳，實得官方原始 PDF `0cfab4f8…` 926,785 bytes。PDF 與官方 XBRL 直接同值驗證共 23 筆現金流量表列，Owner 授權正式補回成功，數值可用日依實際擷取保守取 2026-12-31；既有 34 筆財報與 Paper freeze SHA 維持。其他 26 個 PDF 列仍需唯一語義橋。隔離同原件三表批次共 83 筆（45 資產負債、15 單季損益、23 現金流量）備份、交易及讀回成功。4565 官方 PDF 的 layout mode 回傳空字串，以原 PDF native text 及逐列 printed code/XBRL context 對照恢復 43 項直接現金流量計畫；5864 官方僅個別財報，保留範圍差異。實際證據 `output/tasks/fundamental-auto-recovery-20261230/`。每張報表完整範圍仍需覆核，不能把任何直接列成功當成整季全覆蓋。

正式財報追加讀回合計 452 筆（7848 23、4565 87、5878 72、6015 122、6016 148），均採實際擷取後的 2026-12-31 可得日。6015／6016 的中文年月、六位項目代碼與 PDF 原生文字經官方 XBRL 精確期間及數值核證。既有 degraded 值及尚未可證明的項目仍保留。

### 年度交易日曆銜接

每年 12 月自然推薦的正式當日資料日曆通過後，另以既有官方年曆刷新機制提前取得次年度候選原件。次年度來源暫時不可用會留在 `market_calendar_refresh.next_year_prefetch`，當期日曆資格仍依既有條件；下一自然日重試。A0 未來最多 21 個交易日、Paper 下一交易日及 Formal runtime 雙市日曆候選各自保留原有官方證據及截止約束。12/31 至 1/4 例行工作依官方交易日判定：假日 Paper/PIT/A0 應保留明確不交易終態，Quick/Freshness 最近行情日期仍為 12/31，1/4 才期待 1/4 行情與成交收據。假日程式例外、未知來源、無自然收據或應有交易日漏跑仍須追蹤。

2026-12-30 已用當時官方 TWSE 2026/2027 兩年度 hash-bound 原件唯讀驗證，新增 immutable operational cache，均有效至台北 2027-01-06。TPEx 官方 116 年 PDF 及正式 runtime 既有雙市場候選入口的 2027/01/01–01/31 隔離擷取同樣通過。Paper 下一交易日及 Formal runtime 後繼選擇均為 2027-01-04，A0 21 個後繼交易日為 1/4–2/1，Quick/Freshness 在 1/1–1/3 共同判定 12/31；自然 12/31 EOD runtime 必須實際產出 1/4 設定，禁止以隔離候選替代。回歸 139 項通過，證據 `output/tasks/calendar-year-boundary-20261230/`。29 項註冊已讀回，唯一 schedule mismatch 為既有停用 Decision Evidence 任務的 Pacific aware start boundary 與 legacy local 格式差異，維持原停用。

12/30 盤前唯讀稽核補記：29 項 repo inventory 全部存在，19 項目前 Enabled 的 wrapper、action、時間及工作目錄均相符；`enabled_configuration_ready=true`。完整 `configuration_ready=false` 仍保留停用 Decision Evidence 任務 05:25 的 legacy local 與固定 offset 差異，夏令時間下兩者可能相差一小時；既有 Disabled 狀態符合政策，registrar 驗收仍採完整嚴格設定核對。全主機 38 項 Baldr 工作中 28 Ready、10 Disabled，3 項已到期 one-shot 無下次時間（Gate7 12/21 中斷、12/28 board/odd QA 分別 exit 0）。自然週期工作 25 項；PIT 盤前與 Formal sidecar 上次 exit 2 仍待 12/30 自然收據驗證。H20 研究原型 3f97a7f4a 的開關預設 False，既有 caller 沒有啟用，相關兩支學習 Windows 排程仍 Disabled。

12/30 08:00 PIT 自然任務：Rule source 成功及當日 runtime active，TPEx 官方公司清冊端點連續四次 timeout，08:03:47 終態 blocked；沒有公司 archive、denominator 或 split taxonomy，不授盤前 consumer 資格。08:23 隔離同端點診斷 curl 連線 reset（HTTP 000），佐證來源仍有暫時傳輸異常。新增自然 wrapper 對可明確認定的公司清冊及 denominator 暫時性傳輸故障最多再補試兩輪，間隔 120／240 秒，補試不得晚於台北 08:20 啟動，保留原 08:30 完成／custody 截止；每次結果在 `scheduler/pit_preopen_capture/natural_attempts/<date>/<run>/attempt-N.json` create-only 保存，終態綁定每次 SHA。來源身分、raw、授權或 schema 問題不重試；既有當日合格 archive 沿原入口復用。公司端點內部加入 DNS 及 HTTP 429 有界補試。12/30 原自然失敗收據不覆寫、不補造歷史盤前資格。A0 37 鏈、18 遠端決策第 18 筆 12/29 21:58:04 台北 commit、12/30 08:21:49 伺服器讀回，以及 US close 三份 raw 均已核。證據 `output/tasks/scheduler-all-recovery-20261228/natural-pit-20261230/`；回歸 80 pass/1 skip，另 13 項 focused 及棘輪通過，12/31 自然續驗。
