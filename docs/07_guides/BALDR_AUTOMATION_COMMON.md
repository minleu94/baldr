# Baldr 排程共用查核流程

先執行 `.\.venv\Scripts\python.exe scripts\inspect_scheduled_task_registration.py` 盤點工具涵蓋的 27 項具名工作，再用 `Get-ScheduledTask` 與 `Get-ScheduledTaskInfo` 補齊主機上名稱含 baldr 的工作。2026-12-23 主機基準為 32 項、24 啟用、8 停用；12/28 已新增 13:20 台北 Paper event source 補試及兩個已到期隔離 QA 任務，實際狀態以當次清冊為準。停用項含 `baldr-credit-candidate-preopen-retry`、Decision Evidence capture、Forward Outcomes、Direct ML 維護、ML Promotion Evidence、ML Promotion Authority、ML Allocation Copilot 與 ML Allocation Forward。已知 `baldr-decision-evidence-capture-daily` 的停用排程格式差異保留原紀錄。台北 12/29 新增獨立快照工作 baldr-decision-snapshot-only-daily，已讀回 Ready、Enabled、22:30 +08:00、30 分鐘重試 2 次；同日 Quick 終態與正式收盤日期核可後才補足研究快照。原 Evidence capture 保持 Disabled，首次自然成功待驗。[快照恢復](../06_qa/DECISION_SNAPSHOT_REFRESH_20261228.md)。若查詢受沙盒限制，記 `UNKNOWN (sandbox_query_restricted)` 並回查不可變收據。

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
