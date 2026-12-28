# Baldr 本機資料品質唯讀盤點（2026-10-25）

### 2026-12-28 排程來源複核

台北 18:35 信用快照在 TPEx 11387 第三次遇 HTTP 525 失敗。19:34 至 19:36 隔離重驗第四次取得 11387，三份原件 SHA 相符，共 3,193 列。11387、11632 來源日均為 12/24，TWSE 11680 無可核日期，12/28 仍缺合格證據。見 `output/tasks/scheduler-all-recovery-20261228/credit-live-isolated/credit_sbl/`。

09:00 前 PIT 公司 archive 2,005 列及 2314 排除通過，但 TPEx denominator 逾時，split taxonomy 受阻。10:00 週基本面更新的 current statement 正規化 84,499 列、1,995 檔，收據 `formal_statement_items_written=false`、`issuer_denominator_complete=false`；正式月營收及歷史可得性缺口仍須獨立核對。盤後隔離 denominator 與季度 OpenAPI 候選實源重驗通過，觀察時間保留原實際時點。見[排程稽核](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md#2026-12-28-全排程未解問題與實源修復)。

### 2026-12-03 信用 candidate 來源例外

本次排程修復人工誤用舊版信用補試，向隔離 candidate DB 追加 `2026-12-02` 的 2,240 列並將 checkpoint 更新為 SUCCESS；TWSE 與 TPEx 歷史網頁不是 Owner 核准的 OpenAPI 前瞻擷取方式，來源用途未接受。原列及收據保留稽核，首次觀察為 12/03，不能視為歷史 PIT。Quick 與盤前補試已阻擋舊信用擷取，freshness 保留 partial；不刪列、不寫正式行情庫。完整收據與處置見[排程稽核](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md)。

唯讀核對 candidate DB 的 2,240 筆全為 `degraded`，`available_date` 全空。TWSE 1,315 筆的 `first_observed_at` 為 `2026-12-03T10:19:51.484812+00:00`，TPEx 925 筆為 `2026-12-03T10:19:56.518019+00:00`。正規化觀測 SHA-256 為 `e8199e7f1b0fbe03b2c20f47972dde51da1c6d76d48c9bf9f2f2f90a2f8d8f21`。原補試收據 SHA-256 為 `5c41e1678060cc88a3cd5bacc8198c80f302e4f85b94ce52dee462d7c9445e92`。

個股「目前觀測」允許讀部分降級候選，修正前已用 2330 確認可讀到本批。現在該讀取端按觀測 hash 或逐列來源版本、資料日及首次觀測時刻封鎖本批。真庫唯讀複核 2330 及 6488 均回報隔離，明選 12/01 的舊日期與 12/03 法人讀取仍有各自結果。Source Candidate Readiness 依可得日期及品質排除本批；Paper EOD 不以信用候選為必要資料。Freshness 與 Update 狀態可以列出舊庫物理資料日或列數，僅供稽核。曾保存的報告及外部自行匯出的副本未逐份改寫，若有衍生物應以本批 hash 與逐列身份查核。

### 2026-11-23 綜合選股的月營收逐列品質

正式表唯讀 as-of 診斷以 2026-11-23 為決策日，1,870 個代碼中 1,835 個當期及去年同期可計算、7 個當期或比較期為 degraded、28 個未知；期別與分母限定於該次診斷，不代表全部歷史 degraded 股票數。綜合選股以正式 `available_date` 選期、排除 degraded，並分開呈現保存研究快照與正式來源；Owner 核准技術資料 T+1 09:00 可得為研究假設，日曆未核實或時間未到不套用。全量指定 pytest 218 passed，更新頁 QA 24 passed／4 skipped；歷史 PIT、真人 UAT 與訓練母體排除尚未完成。正式資料無回寫。詳細原始證據與狀態見本機 `output/tasks/screener-lenses-20261123/`。

隔離研究訓練現可明選逐日 T+1 母體，單月口徑的同次唯讀診斷為 1,863 observed 可用、7 degraded、0 unknown；這與上段要求去年同期的 YoY 診斷分母相同、計算資格不同。交易日判定使用 `OfficialTradingCalendar` 的市場指數 DB 證據及週末規則；年度官方日曆證據本次未提供，trace 如實保留。合成收據搭配實際研究 learner 已驗來源時間、排除與 lineage；不等於正式 ML 訓練、歷史 PIT 或真實資料模型驗收。

正式月營收唯讀多日 session 的限域診斷涵蓋 1,870 檔、200 個曆日，因來源變化僅需 11 次完整投影，另對 5 個日期在同一交易內逐日重讀一致，耗時 11.1 秒；合成 WAL 並發測試確認讀取期間外部更新不會混入同批。此效能與一致性結果不證明當時數值版本可用或歷史 PIT。另查 `observed` 列有 3,688 筆本機建立日期晚於 `available_date`；Owner 已授權 `available_date` 作研究口徑，這個授權不等於正式歷史 PIT 實證。

<a id="2026-10-26-mops-q2-announcement-event-pit-projection"></a>

### 2026-10-26 MOPS Q2 公告事件到季報候選 PIT 日期投影

依 Owner 已確認可把 MOPS 顯示的公告日期／時間作為該公告 timestamp，新增隔離候選橋接：以同公司、同期間及 F26/F27/F28 報表類型精確配對 MOPS EZSearch 事件與 T164 數值列，保留原始 numeric capture timestamp／date，另將 date-only `available_date` 投影為台北公告日的次一日並標示 `mops_announcement_next_taipei_calendar_date`。候選 adapter 會驗證 MOPS source/version、event hash 格式與報表類型對應，拒絕仍沿用較晚 numeric capture date 的候選；無公告事件的舊候選仍以 numeric capture 的次一日為可得日。

受控 focused QA：公告事件 date-only cutoff、新舊日期差異、舊 numeric capture date 拒絕、既有 capture date cutoff，以及 bridge 的三表精確事件配對、原始 T164 bytes 防竄改與錯期間拒絕 **6 passed／19 deselected**；四個 Python 檔 `py_compile` 通過。Focused receipt SHA-256 `7f9c0df9664596053818fce9e3c1d9ce5cb48021873531e34b0382cce02cf6a0`，8 GiB／12-process／kill-on-close 限制讀回、剩餘 PID 0、無強制清理。另以原始 2330／2026-Q2 172 列輸入重新生成隔離候選：172 列均為 `available_date=2026-08-15`、`numeric_available_date=2026-09-08`；candidate SHA-256 `abb1b6ba2d496600d6155b70cf9aba99ccd8d50eafe957de72a8ad42535f19f9`。真實候選經 adapter／provider 隔離 sidecar 讀回：2026-08-14 可見 0、08-15 可見 172，品質仍全為 degraded；readback receipt SHA-256 `d770114bff9f423cebdd148ca41b9c8f5aa2c47c984da9af110c8056dfe90f8f`，Job 自然歸零。完整 adapter／bridge 兩檔 suite 在 sandbox 外的受控 Windows Job **24 passed／1 skipped**；略過項是此 Windows 環境無法建立 symlink 的案例。完整 suite receipt SHA-256 `ce8547715365db029f378fb402010feef9340c7caa35ff75d3f671871b42c817`，8 GiB／12-process／kill-on-close 限制讀回、剩餘 PID 0、無強制清理。先前 sandbox 內 9 個 CLI `Path.resolve(strict=True)` 失敗由 sandbox temp-path 權限造成，sandbox 外同套測試已通過。此投影仍只存在研究候選／隔離 sidecar，沒有寫正式 DB、沒有把品質從 degraded 改 observed，也沒有接受版本、PIT、Gate 3 或 ML credit。官方 PDF bytes／列語義／單一正式 source-version 唯一橋及 4 個 unresolved 列仍待處理。

<a id="2026-10-26-monthly-revenue-quality-verification-details"></a>

### 2026-10-26 月營收公告日缺漏／報表日期核對明細

Research Console 的月營收品質明細現在同時列出 `announced_date` 空白列與來源為 `mops.monthly_revenue_static_report`／`mops.monthly_revenue_static_snapshot` 且日期非空的報表層級列，並排顯示公司、來源、版本、SQLite 現存日期、MOPS 公告日期及核對狀態。頁面分頁上限 100；SQLite 以 `mode=ro`、`query_only=ON` 讀取，不回傳營收值、不寫正式資料。摘要只在 `(stock_code, period, source_version)` 精確對應且 mapping 日期等於 SQLite 現存日期時，才從報表日期待核實數扣除；只有版本 mapping 但日期不同會保留待核實。

以正式資料庫與正式 availability mapping 做逐頁唯讀回讀：

| 資料月份 | 正式列 | 缺公告日 | 報表日期待核實 | 品質明細列 | 精確日期相符 | 無精確版本 mapping | 2330 對照 |
|---|---:|---:|---:|---:|---:|---:|---|
| 2026-04 | 1,848 | 1,847 | 0 | 1,848 | 1 | 1,847 | `mops-static-snapshot-monthly-revenue-2026-06-16`，正式日期／mapping 均為 2026-05-08 |
| 2026-05 | 1,848 | 0 | 1,847 | 1,848 | 1 | 1,847 | `mops-static-snapshot-monthly-revenue-2026-07-14`，兩日期均為 2026-06-10 |
| 2026-06 | 1,832 | 0 | 1,831 | 1,832 | 1 | 1,831 | `mops-static-snapshot-monthly-revenue-2026-08-15`，兩日期均為 2026-07-13 |

三期各有一列精確日期相符；其餘列沒有精確公司／月份／版本 mapping，仍待官方證據。2026-04 的 1,847 筆公告日缺漏沒有因此解除；2026-05／06 各剩 1,847／1,831 筆報表日期待核實。這次只改明細與摘要判斷並增加日期一致性條件，正式資料寫入 **0 列**、品質／degraded 解除 **0 列**，Gate／PIT／ML 資格不變。頁面測試覆蓋按待核實月份啟用、精確相符、日期不一致、無 mapping、unknown 及 unavailable；Owner 原生 GUI UAT 未執行。

QA：monthly reader／Research Console service／view **103 passed**；必要 Update Workbench UI **97 passed**；`scripts/qa_validate_update_tab.py` **25 passed／0 failed／4 skipped**；全域 mypy **1,157 source files、無 issues**；3 個修改 Python 檔 `py_compile` 通過。正式資料逐頁讀回與上述測試在受控 Windows Job 下自然結束，limit 8 GiB／12 processes、剩餘 PID 0、無強制清理。Focused receipt SHA-256 `82941f948db1735dfc81fe76f839c47063ebbece1fb7de8f2459e9927ce8424e`；正式資料唯讀回讀 receipt SHA-256 `92312a32cc987ac4146a4157fbd0bb3e9b1dc5ed3ac9dbfeaa9933180a164653`；合併驗證 receipt SHA-256 `030848ce7d713ff5d90bdd14f2ddd88fe744a59fa31e1e3167b591fc6052d5f7`。Feature Map／UI Features／本 QA inventory 的 scoped document-control **12 features／3 link sources／0 errors**。包含 Snapshot 與 Manual 的廣域檢查因既有 `output/` junction 對 29 個舊 trial/task links 回報 `WinError 5`；未修改該 junction，也不記為通過。

<a id="2026-10-27-mops-f22-2330-q2-monthly-exact-version-backfill"></a>

### 2026-10-27 MOPS F22 2330／2026-05、2026-06 精確版本回填

依 Owner 已授權的公告時間語義，對 2330 的 F22 2026-05、2026-06 各自保存 MOPS EZSearch 與官方明細原件，逐一核對公司、月份、單位及營收值，再綁定 SQLite 的精確來源版本。2026-05 公告時間為 2026-06-10 14:36:51（台北），金額新台幣仟元 416,975,163；EZSearch SHA-256 `f23f73cb73d059df681c5b0bc9615ef20578727e62826831e7482bdb06079fea`、明細 SHA-256 `4904f8b57a20f58e731f3300dea990cf5e7fad0def78ea7009a13ee6ad97fc80e`。2026-06 公告時間為 2026-07-13 14:29:56，金額 442,679,969；EZSearch SHA-256 `f1219831bbe92b2532c4d2896f290ac371d63e378f703643559e3f7e36fc506a`、明細 SHA-256 `07d89502f8a48951958cd9341fcae0c113b4c5410174868f69e9fef3817efced`。兩份 EZSearch 查詢都小於 1,000 列上限，且各只有一筆精確匹配。

正式 availability mapping 新增 2 列、保留 1 列既有紀錄，衝突／診斷皆 0；2026-06 保留原 TWSE revision 1，新增 MOPS revision 2 並以 `parent_revision=1` 延續歷史。兩筆 `formal-availability.v2` mapping 分別綁定 `mops-static-snapshot-monthly-revenue-2026-07-14` 與 `mops-static-snapshot-monthly-revenue-2026-08-15`，hash 對應 EZSearch 原件；正式 mapping SHA-256 `287A443526D7299915C85C2B607E6AC23F19E00CB2A11BEE2EDB89D210D12076`。正式 SQLite 備份 4,111,114,240 bytes；複製前後來源大小、mtime 相同，WAL／journal 為空，備份 SHA-256 `f33b05b9c66183f08331614305f40083ae3b226e9e2582b2a1e44c4d0ff153e2`，更新前後 `quick_check=ok`。

以公司、期間、as-of date、營收值、原 source/source_version、舊 announced/available date 及 `observed` 品質作條件，正式庫精確更新 **2 列**：5 月 `2026-06-16 → 2026-06-10`、available `2026-06-17 → 2026-06-11`；6 月 `2026-07-14 → 2026-07-13`、available `2026-07-15 → 2026-07-14`。營收值、品質、來源、數值版本、as-of date 及 created_at 保留。回查確認兩筆值與版本無誤，availability loader 診斷 0；由於兩列原本已是 `observed`，本次 degraded／missing 正式解除 **0 列**，Gate／ML 資格不變。

研究台摘要已接上正式月營收 availability mapping：只有 `mops.monthly_revenue_announcement`、`formal-availability.v2`、官方公告證據 hash 完整，且 stock／period／announced_date／target source version 全相符的列，才會自靜態日期待核實計數扣除。唯讀摘要回讀 2026-05 為 1,848 列、公告日缺漏 0、待核實 1,847；2026-06 為 1,832 列、公告日缺漏 0、待核實 1,831。其餘列仍明確待核實，沒有擴大套用。此修改只改研究台摘要判讀，不授予 Gate／ML 資格。bounded Job 讀回 payload 成功、剩餘 PID 0；三個修改 Python 檔 `py_compile` 通過，未執行測試套件，也未做 Owner 原生 GUI UAT。

富邦 API 的前一輪缺值核對也無候選可補：Gate 2 OHLC 為 0/16 精確命中，Forward 19 筆為 0/19；富邦不提供 MOPS 公告時間或季報數值版本橋。此次不呼叫帳務、持倉、委託或交易端點。

### 2026-10-26 MOPS F22 2330／2026-04 單列正式回補

依 Owner 已授權的 MOPS 公告時間語義，對 2330 的 F22／2026-04 做單筆官方查詢並保存原件。EZSearch 回應 HTTP 200、241,086 bytes、SHA-256 `d7570f52177dab08192d58e79a84f478ca706b1268fc5ec7d6a39532bbae82a0`；唯一對應列為 `115年4月營業收入`、公告時間 2026-05-08 14:40:12（台北）。官方明細 HTTP 200、6,444 bytes、SHA-256 `e064e4d2fb662078e9b198a7ca4c951370421f4bee0057fb67cb2cada19b6f3a`，列示民國115年04月、單位新台幣仟元、本月營收 410,725,118。正式 SQLite 唯一同公司／期間列的營收完全相同，source version 為 `mops-static-snapshot-monthly-revenue-2026-06-16`；mapping 明確綁定這個 target version。

正式 mapping 以 `formal-availability.v2` 保存公告日期 `2026-05-08`、timestamp `2026-05-08T14:40:12+08:00` 和公告原件 hash。revision 1 保留，revision 2 將錯標的擷取日期標籤改成穩定事件識別 `mops-ezsearch-f22-2330-2026-04`；候選 merge 無診斷、無衝突，新增 1 列。正式 DB 在已驗證的 4.11 GB SQLite backup 後，依公司、期間、as-of date、舊值、來源、target source version 與 `degraded` 狀態完整條件精確更新 1 列：`announced_date=NULL → 2026-05-08`、`available_date=2026-06-17 → 2026-05-09`、`quality=degraded → observed`。營收值、原始來源、target source version、as-of date、created_at 均保留。更新 available date 是依公告日翌日回補的歷史 PIT 校正；未把 6/17 靜態快照抓取日誤當公司可知日。

正式 provider 讀回結果：2026-05-08 決策日不載入此列；2026-05-09 起載入 2026-04、410,725,118、`observed`，source version 精確為上述 target。正式資料 aggregate 為 246,331 列，`observed` 3,681、缺公告日／degraded 242,650；2026-04 缺公告日由 1,848 降至 1,847（其中 1 列仍是報表層級日期待核實），本次正式解除 **1 列**。正式 DB `quick_check=ok`；mapping loader diagnostics 為 0。回補後正式 DB SHA-256 `f33b05b9c66183f08331614305f40083ae3b226e9e2582b2a1e44c4d0ff153e2`，正式 mapping SHA-256 `0d2d9622e066dea928a214a8ff5837a0f3a781f0a520ca24e7fb788c3f7113e3`。DB backup 位於隔離工作區 `owned-validation/mops-f22-2330-202604-20261027/formal-db-backup.sqlite`，4,111,114,240 bytes，SHA-256 `5e9b987d9b0ae8f72e66bb7dba388affaf1d16b9f9e1059ac1d38629e3de2e04`；首次 mapping 備份 SHA-256 `ea6c0c5651e94f605dc10ac8f4cc36803193e8d3aad0db63a7b9f31d72728f7e`，revision 2 前 mapping 備份 SHA-256 `c126a156d42db0f0ad16ee69a88b976e19e6c88125a191ab9239d606dce9b4a0`。單筆 receipts、候選及明細原件同在該隔離目錄。

這是具體單列的公司、期間、F22 報表及 target source version 對應；不外推至其他公司／月份、不啟動批次抓取，也不表示 MOPS 批次採集條款已完成審查。這筆 row 現可由正式 date-only PIT provider 按 5/9 起使用；不代表其他來源、季報、Gate 或 ML 資格通過。原先本節所述「沒有 F22 原件、解除 0 列」是回補前狀態，已由本段新證據取代。

### 2026-10-26 月營收 availability mapping 保留公告 timestamp

月營收候選 mapping 新增可選 `announced_at` 欄，接收已驗證事件原件提供的 ISO-8601 時區時間；投影器要求其台北日期與 `announced_date` 一致，loader 拒絕無時區或日期不符的值。merge fingerprint／serializer 會保留此欄，舊 date-only CSV 仍可讀；沒有事件 timestamp 的來源保持空白。這只保存與核驗公告時間證據，正式 fundamental runtime 和策略 PIT 仍以日精度 `announced_date`／`available_date` 判斷，不能宣稱具盤中 PIT。

該次 timestamp contract review 當時沒有 F22 公司／月份原始事件可提供 `announced_at`，正式月營收解除仍為 **0 列**；靜態報表 `出表日期` 繼續被拒絕作公告時間。受控 Windows Job 驗證涵蓋 timestamp 保留、台北日期一致、時區缺失、同 revision 時間變更衝突及舊 CSV 相容：五組來源／history／merge／builder／fundamental 測試 **58 passed**，4 個來源模組 mypy clean，7 個修改 Python 檔 `py_compile` 通過。Job啟動前可用 RAM 28,391,813,120 bytes；上限 8 GiB／12 processes，累計 9 個程序、剩餘 0、handles closed、無強制清理；receipt SHA-256 `d9e95302bcbb51b6910ebb547702146350d78ad34bc3321bcbd3b7424ff2de00`，log 位於隔離工作區 `owned-validation/monthly-timestamp-contract-final-20261026/stdout.log`。pytest 暫存目錄使用 repo 內受控臨時路徑，結束後已移除。scoped document-control **12 features／4 link sources／0 errors**，receipt SHA-256 `eb0b1b755a9dfda5d398e4bce681d635f2571e3e18db6355ec4daa0cbd30a0e3`；包含 Snapshot 的廣域檢查受既有 `output/` junction `WinError 5` 阻擋，未記為通過。該次紀錄時正式 DB 未改寫；後續單列結果見本文件上方 MOPS F22 回補段。

### 2026-10-26 MOPS F22 monthly version binding and Q2 probe

月營收 availability mapping 增加可選 `target_source_version`；新的 `mops.monthly_revenue_announcement` mapping 必須明填它，formal provider 只會把日期套用到 SQLite `source_version` 完全相同的月營收列。merge fingerprint／serializer 保留目標版，舊 CSV 與既有非 MOPS mapping 可讀。這修正「只憑公司＋月份＋日期就套版」的程式缺口，但不會自行證明公告事件與數值快照是同一報表版本，也不會改動正式資料。

以官方 MOPS EZSearch 頁面人工唯讀查得 2330 的 2026-Q2 三筆 F22 公告，結果列時間與月營收明細如下；MOPS 明細的表頭單位為新台幣仟元。這是瀏覽器頁面檢視，沒有保存 EZSearch HTTP response bytes／header 或建立正式 availability candidate。

| 月份 | EZSearch 公告時間（台北） | MOPS 明細本月數值 | 正式庫列 | MOPS 明細 |
|---|---|---:|---|---|
| 2026-04 | 2026-05-08 14:40:12 | 410,725,118 | 數值相同；`announced_date=NULL`、`degraded`、`available_date=2026-06-17`、source version `mops-static-snapshot-monthly-revenue-2026-06-16` | [2330／115 年 4 月](https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs?encodeURIComponent=1&step=1&firstin=1&off=1&keyword4=&code1=&TYPEK2=&checkbtn=&queryName=co_id&inpuType=co_id&TYPEK=all&isnew=false&co_id=2330&year=115&month=04) |
| 2026-05 | 2026-06-10 14:36:51 | 416,975,163 | 數值相同；目前 `observed`，公告日為靜態快照日期 2026-06-16 | [2330／115 年 5 月](https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs?encodeURIComponent=1&step=1&firstin=1&off=1&keyword4=&code1=&TYPEK2=&checkbtn=&queryName=co_id&inpuType=co_id&TYPEK=all&isnew=false&co_id=2330&year=115&month=05) |
| 2026-06 | 2026-07-13 14:29:56 | 442,679,969 | 數值相同；目前 `observed`，公告日為靜態快照日期 2026-07-14 | [2330／115 年 6 月](https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs?encodeURIComponent=1&step=1&firstin=1&off=1&keyword4=&code1=&TYPEK2=&checkbtn=&queryName=co_id&inpuType=co_id&TYPEK=all&isnew=false&co_id=2330&year=115&month=06) |

因此 3/3 個月份的公司、期間與單一營收數字相符；只有 4 月是目前缺公告日的 degraded 目標。其 SQLite `source_version` 是後來的靜態快照版，事件頁也尚無不可變 response hash／修訂識別碼可證明 event→snapshot version bridge；5、6 月則是公告日來源校正候選，不能當作缺值解除。這三列目前正式解除仍為 **0**，available date、quality、DB／mapping 都未改寫。MOPS EZSearch 自動擷取的端點用途條款在既有審查中仍未裁定，因此本次只做單案頁面核對，沒有擴大自動下載。

目標版本護欄受控 Windows Job QA：`py_compile` 5 個修改 Python 檔、三組 availability source／SQLite provider／merge tests **59 passed**、3 個 production modules scoped mypy clean。首輪 pytest 暫存位置造成 sandbox rename 權限失敗；第二輪 basetemp 路徑過長；改用 repo 內短隔離路徑後相同測試通過，未放寬斷言。最終 Job：開始前可用 RAM 23,926,648,832 bytes、8 GiB／12 process limits 讀回成功、kill-on-close Job 已附加、child exit 0 且關閉後 PID 不存在。Raw log `C:\Users\archi\.codex\visualizations\2026\10\23\01a16afa-5b3f-7692-a5db-8881433773e9\mops-monthly-target-source-version-20261026\stdout.log` SHA-256 `6b372c23384c283357aba05d98f1f0e9a2784557c549adc135a4b70bcfd19555`；QA receipt `receipt.json` SHA-256 `30eb0b6ae23597947690d3fda481ca5ad94f8d4454fd3c1d6dd5e54e685cbb10`。

## 目的與範圍

釐清受控 Evidence replay 顯示的 fundamental source qualification gaps：本機正式資料庫是否完全沒有相關資料，或是資料存在但品質／來源資格尚不足。這是一次唯讀盤點，不改資料、不接受來源、不提供 Gate credit，也不代表完整市場覆蓋。

來源為 `F:/Min/Python/Project/FA_Data/sqlite/twstock.db`。以 SQLite `mode=ro`、`PRAGMA query_only=ON` 開啟；在 Windows Job Object 中執行，8 GiB 記憶體上限、12 個 process 上限、單一驗證 lock。資料庫大小約 4.11 GB。此次盤點只輸出 schema、列數、日期範圍、quality/source/version 分布，沒有匯出公司資料列。

## 發現

### 2026-10-26 MOPS 季報公告時間的數值來源版本綁定

季度 availability mapping 新增可選 `target_source_version`；舊 CSV／非 MOPS mapping 可不提供，但 MOPS EZSearch 公告映射必須明確填入數值財報的 `source_version`。MOPS 公告 evidence 的 `source_version` 仍保留原有語義，不充當數值版；同一公司／報表／期間的 MOPS 修訂若綁到不同數值版，loader 拒絕猜測。Parser 僅在 target 與當次數值輸入 `source_version` 完全相等時才套用日期，否則輸出可定位的版本診斷並阻止 backfill apply。這是防止自然鍵誤貼時間的程式護欄，不證明 target 本身的 row-level filing identity，也不填造 MOPS event→財報內容 hash 橋。

受控 Windows Job 驗證：`py_compile` 四個修改後季報 Python 模組通過；`tests/test_fundamental_statement_availability_sources.py`、`tests/test_fundamental_statement_data.py`、`tests/test_fundamental_statement_backfill.py`、`tests/test_fundamental_statement_availability_entrypoint.py` 共 **29 passed**。啟動前可用 RAM 28,814,909,440 bytes；Job 上限 8 GiB／12 processes、kill-on-close；7 個累計程序自然退出、Job active processes 0、exit 0，無強制回收。pytest basetemp 使用本任務隔離可寫路徑，沒有改測試斷言。完整 pytest console log 保存在隔離工作目錄 `C:\Users\archi\.codex\visualizations\2026\10\23\01a16afa-5b3f-7692-a5db-8881433773e9\statement_tests.log`。首輪 temp-root 被 sandbox 拒絕的單一 rename 失敗以指定可寫 basetemp 重跑後消除；測試本身未放寬。

對 2330／2026-Q2，正式 `fundamental_statement_items` 仍為 0 個目標列；公告事件、官方 PDF 與本機 numeric snapshot 的內容 hash custody 尚未唯一橋接，因此本次不產生可解除列數、不改正式 DB、不授予 Gate／PIT 資格。版本字串相等只驗明確綁定契約，不能取代 row-level filing identity／內容 hash 對照。

| Table | Rows | 日期範圍／最新值 | Quality 與來源摘要 |
|---|---:|---|---|
| `fundamental_monthly_revenues` | 246,331 | available date 2026-06-17 至 2026-07-15；as-of date 最晚 2026-06-30 | `degraded` 242,651（98.5%）、`observed` 3,680；單一來源 `mops.monthly_revenue_static_snapshot`；3 個 source versions。degraded 242,651 列全都缺 `announced_date`，集中在 2026-06-16 snapshot；3,680 個 observed 列都有公告日。 |
| `fundamental_statement_items` | 1,645,555 | available date 僅 2026-06-17；as-of date 最晚 2024-03-31 | 1,645,555 全為 `degraded`，公告日全缺；3 個 CSV source families；單一 source version `financial-data-statements-2026-06-17` |
| `fundamental_current_observations` | 319,893 | as-of date 最晚 2026-06-30；觀測時間最晚 2026-10-04 | 多個 MOPS／TWSE／TPEx endpoint 及靜態快照來源；`aggregate_feature_eligible=1` 為 0 列。`basis_verified=1` 有 140,300 列、其餘 179,593 列未驗證；此表沒有 `quality` 欄，不能由 row count 推定 qualified。 |
| `fundamental_valuation_metrics` | 1,671 | available/as-of date 最晚 2026-08-06 | 1,671 筆均為 `observed`，來源為 `daily_prices.pe`；僅此欄位概況不能證明授權、覆蓋或 PIT 合格 |
| `decision_desk_snapshots` | 58 | 2026-07-30 至 2026-10-23 | 有近期保存的 Decision Desk snapshots；本次未解讀 snapshot 內容或對其品質重新評分 |

資料庫內本次篩選到 5 張表，沒有名稱符合 `%watchlist%` 的表。`meta_data/fundamental_statement_availability.csv` 不存在。這只表示這個 SQLite 與指定路徑沒有該表／檔案；Watchlist 可能由獨立個人資料庫供應，不能據此宣稱產品 Watchlist 為空。

根因已能由程式與資料交叉核對：月營收與季報的舊 quality projector 都只在 `announced_date` 存在時標 `observed`，缺失就標 `degraded`。本機月營收可用日檔只有 1,832 個 key，與 242,651 個 degraded 月營收 key 沒有重疊；它只覆蓋已有公告日的新版本。舊財報 CSV 最後修改在 2024-04-17 UTC，季報 availability 對照檔不存在。不能用 period end、batch date 或 current `available_date` 偽造公告日。

另以當前 Decision Desk snapshot 的品質／狀態分組，只讀讀回 active snapshots：49 個 `degraded`、7 個 `estimated`（日期截至 2026-10-23）；這佐證資料資格缺漏已影響每日結果呈現。此項只讀 group count，未重算 snapshot 的 underlying inputs。

## 判讀與下一步

實際原始資料量不為零；目前真正問題是大量資料被標記為 `degraded`、可核對的來源可用日期偏舊，且來源接受所需的授權、來源契約、PIT 語義與市場／期間 coverage 證據尚未完成。Evidence Review 顯示「qualification gap」並不等於資料表空白；反過來，資料表有列也不等於來源可以進入策略或 Gate。

Decision Desk 的季報列現可把公告日缺漏筆數直接列出；月營收來源列也會顯示公告日缺漏數。這是根因揭露，不是把日期補成 observed。`fundamental_current_observations` 現有 319,893 列也全部未標 aggregate eligible，代表「目前有觀測值」與「已可進入 aggregate factors」是兩件事。

建議依序完成：

1. 對每個 source version 追查 `degraded` 的原始原因與其建立流程，先找出可安全重建的欄位／批次；不要批次改標成 `observed`。
2. 補上來源、授權／使用條款、可用日與 PIT、coverage 的可核驗原件，分來源、分用途接受。
3. 對更新後的資料重算 freshness、缺漏、唯一鍵衝突及各市場／期間 coverage；本次盤點未做完整鍵衝突或覆蓋分析。
4. 從產品目前實際使用的 Watchlist store 獨立盤點 pool 與欄位品質，並確認 Risk Prompt 各輸入的品質來源。
5. 在 Evidence Review 產品卡上分清「無原始資料」「資料存在但 degraded／stale」「資格證據未齊」三種狀態，再讓真人 reviewer 依 gate policy 判斷。

### 限制

- 日期與列數是 2026-10-25 當次本機資料庫的觀察，不保證此後未變。
- 未驗證來源授權、原始公告／價格原件、逐市場 universe coverage、資料數值正確性或每個下游用途的 eligibility。
- 本次沒有做完整 duplicate/key-collision、欄位缺漏與跨表 join 分析；schema 的 primary key 宣告不等於資料事實已獨立檢核。
- 伴隨的 notebook `baldr_data_quality_inventory_20261025.ipynb` 保存在本機 visualization 工作區；因專案 `.venv` 沒有 `nbconvert`／`nbclient`／`nbformat`，notebook 尚未由 Jupyter 執行。上表來自同一唯讀資料源、以受限 runner 執行的 SQL profile，查詢記錄保存在本機 scratch；notebook JSON 已讀回，但不視為已執行 notebook。

## Follow-up：決策台季財報可見性

Decision Desk 現有的唯讀市場資料可見性列新增 `fundamental_statement_items` 摘要：以 `available_date <= as_of_date` 且 `as_of_date <= as_of_date` 的資料列做 SQL aggregate，顯示列數、股票數、最新期間與最新可用日，並依原列 `quality` 標成 OBSERVED／DEGRADED。資格固定仍是 `research_only`，PIT 顯示未驗證，並明示 license／coverage／PIT 未由這個摘要驗收。此查詢不載入 164 萬列的數值 payload、不回填資料、不改下游決策。

- Market Data Visibility service 與 Decision Desk offscreen UI focused tests：公告日缺漏顯示切片 **61 passed**（3.69 秒），受 bounded Windows Job Object 執行。
- QA runner 啟動前可用記憶體 29.63 GiB；child 使用 8 GiB Job memory cap、12 process cap，正常退出，未強制清理。
- 正式本機 DB 的季報 SQL aggregate 讀回 1,645,555 列／1,567 檔、判為 `DEGRADED`／`research_only`，查詢耗時 0.607 秒；整個既有資料可見性 service 的當次 read 耗時 6.33 秒，沒有舊版基準，故不能把全部耗時歸因於這次新增查詢。
- 正式設定初始化因 sandbox 不允許建立 `output/application_state/logs/config.log`，退回 console-only；資料庫本身以唯讀方式成功開啟。
- 原生 GUI／正式資料庫互動耗時／Owner UAT：尚未執行。

### 2026-10-26 來源缺口呈現易讀性

Decision Desk「完整市場資料 → 資料可見性與擴充因子」改為每個來源分層顯示品質與列數、觀測／可得日期、PIT 可得時間狀態、資格，以及來源 warnings。已知 `historical_pit_unverified`、`observation_date_only`、`missing` 與 `research_only` 轉成繁體中文白話；未知狀態仍保留原值。下一步提示明列逐來源核對缺漏、可得時間、授權及覆蓋，並說明未核清前不拿來做歷史回測或 ML。呈現只讀既有 DTO，不新增資料或改 eligibility。

- `tests/test_ui_qt_decision_desk_view.py`：**53 passed**（3.54 秒）。
- `tests/test_ui_qt_update_view_workbench.py`：**93 passed**（3.87 秒）。
- `scripts/qa_validate_update_tab.py`：**25 passed／0 failed／4 skipped**；第一次預設輸出至 `output/qa/update_tab/RUN_LOG.txt` 被 Windows sandbox 拒絕，使用既有 `BALDR_UPDATE_TAB_QA_LOG_DIR` 改寫到隔離 scratch 後正常完成。跳過項目仍不計為通過。
- 修改的 view／test `py_compile` 通過；全域 mypy **1,145 個來源檔無錯**。pytest、validator、mypy 與 py_compile 均以 Windows Job 執行，readback 為 kill-on-close、8 GiB memory cap、12 process cap，執行後正常退出。
- `git diff --check` 通過。原生 GUI 目視與 Owner UAT 尚未執行；因此只確認 offscreen 回歸和程式靜態檢查，不能宣稱正常桌面視窗尺寸或真人操作已接受。
- Feature Map `change_patterns` 與 targeted document-control check（Feature Map、Snapshot、Operations index、output navigation registry／scope doc）通過，12 個功能入口映射無錯，目標文件 0 錨點／連結錯誤。舊 Snapshot 的精確 QA_RESULTS output 導航已加到既有 registry；只驗目標存在及路徑 metadata，未讀原件內容。其他文件的 output link 與全域 check 尚未清完。

## Official announcement evidence capture attempt

以既有唯讀 MOPS announcement collector 查詢 2026-Q2 TWSE／TPEx F26–F28 公告，分別保留原始成功 response custody 與 mapping，所有產物都在使用者 visualization scratch；沒有寫正式資料庫、沒有來源接受或 Gate credit。

- 初次 sandbox 擷取因 DNS `NameResolutionError` 產生 `unavailable` 收據；單一 31 天查詢則碰到 MOPS 1,000 列上限，因此不採用該次結果。
- 2026-07-01..31 以 7 天窗口擷取，24 個成功查詢、6 個官方明確無資料，產生 288 筆公告事件／projection row；0 failed、0 invalid，30 個 custody component 並完成 readback。候選目錄：`mops_statement_availability_q2_2026_jul_candidate_20261025`。
- 2026-08-01..31 以 7 天窗口、一次 retry 重跑後 30/30 查詢成功，產生 5,724 筆公告事件／projection row；0 failed、0 invalid、0 duplicate，30 個 custody component 並完成 readback。候選目錄：`mops_statement_availability_q2_2026_retry1_20261025`。
- 2026-09-01..30 同樣以 7 天窗口擷取，27 個成功查詢、3 個官方明確無資料，取得 123 筆事件／projection row；0 failed、0 invalid，30 個 custody component 並完成 readback。候選目錄：`mops_statement_availability_q2_2026_sep_candidate_20261025`。
- 2026-10-01..05 六個查詢均為官方明確無資料，沒有公告事件；工具依來源狀態輸出 `unavailable` 候選，不能解讀為查詢失敗或缺漏資料。候選目錄：`mops_statement_availability_q2_2026_oct_candidate_20261025`。

以上仍是隔離研究候選：`formal_oos_allowed=false`、`formal_credit_authorized=false`、`production_blend_alpha_bp=0`。公告候選不能單獨證明舊報表內容正確、完整 coverage 或授權，也未執行正式回填。將 8、9 月 mapping 按 response hash 回連 query manifest 的市場，再按市場／股票／報表種類對照本機 `fundamental_current_observations` 的 2026-Q2 current statement keys，唯讀結果如下：

| Market | Statement type | Current keys | Candidate keys | Matched | Current without event | Candidate without current row |
|---|---|---:|---:|---:|---:|---:|
| TWSE | balance sheet / income / cash flows（各類相同） | 1,084 | 1,096 | 1,084 | 0 | 12 |
| TPEx | balance sheet / income / cash flows（各類相同） | 891 | 888 | 885 | 6 | 3 |

合計 1,975 個 MOPS current HTML 子集股票身份中，1,969 檔有 7–9 月候選公告，仍有 6 檔 TPEx 股票未命中；TWSE 1,084 檔全數命中。另有 15 個候選股票代碼（TWSE 12、TPEx 3）沒有該子集的本機 Q2 對應列。差異對三種報表類型一致。這個比對只涵蓋 2026-07-01..09-30 公告查詢窗及 2026-06-30 的 MOPS current HTML 子集，不代表 MOPS 全市場／其他期間完整 coverage，也未驗證報表值、授權、歷史 PIT 或正式 `fundamental_statement_items` 的逐列正確性。這些結果應留在研究／Gate 3 人工審查，不得因公告匹配就批次補回正式資料。

### 來源授權邊界與後續採集路徑

2026-10-25 重新查核官方條款後，現有 MOPS EZSearch 自動採集路徑的授權範圍仍未證實。證交所網站使用條款第 6 節限制未經同意的自動化下載，第 8 節將已授權政府資料開放平台提供的資料列為例外；條款文字是否適用到獨立的 `mopsov.twse.com.tw` EZSearch 端點，現有證據不能裁定。因此：

- 當時的處置是先不擴大自動擷取，直到取得明確授權或官方文件。此「條款未裁定即停止研究取用」的工程阻擋，已由 2026-10-28 Owner 指示覆寫；不得再將授權未核單獨作為停止其明確要求之公開資料研究取用的理由。歷史決策保留作為當時狀態，不改寫其時序。
- 政府資料開放平台逐一列出的資料集具有自己的授權與下載資源。2026-10-25 查到下列四個一般業季度資料集皆列政府資料開放授權條款第 1 版、免費，並從各自的「資料資源下載網址」核出明列 CSV URL：

| 市場／報表 | 開放資料集 | 目錄列出的 CSV 資源 |
|---|---|---|
| TWSE 資產負債表 | [94831](https://data.gov.tw/dataset/94831) | `https://mopsfin.twse.com.tw/opendata/t187ap07_L_ci.csv` |
| TWSE 綜合損益表 | [91998](https://data.gov.tw/dataset/91998) | `https://mopsfin.twse.com.tw/opendata/t187ap06_L_ci.csv` |
| TPEx 資產負債表 | [91967](https://data.gov.tw/dataset/91967) | `https://mopsfin.twse.com.tw/opendata/t187ap07_O_ci.csv` |
| TPEx 綜合損益表 | [94853](https://data.gov.tw/dataset/94853) | `https://mopsfin.twse.com.tw/opendata/t187ap06_O_ci.csv` |

這項明列授權只支援以上資料集及其目錄資源的評估／採集，不能推廣成所有 MOPS／OpenAPI 端點的通用授權。這四份資源只代表一般業，不能代表其他產業或全市場財報；欄位雖有「出表日期」，官方目錄沒有說明它等同逐筆首次公告或可得時間，一般金額單位亦未確認。因此下一步可從這四個明列 CSV 做隔離候選並保留原始 bytes／hash／response metadata，再逐項核 schema、更新時點、單位、coverage 和修訂語意；它們仍不得自動進正式 DB、PIT 或 Gate。
- 既有季度 OpenAPI collector 曾完成 24 個數值 endpoint 的隔離研究擷取，原始回應與 review items 已有 2026-10-01 QA 紀錄。該批資料標記一般金額 `unit_unknown`、`available_at=null`，含 8 個未納入 preview 的 key/schema review 列，且不含現金流量表／權益變動表；不能因此視為完整季度來源或正式可用。不得將 OpenAPI 端點改名或合併成 MOPS EZSearch。

本節記錄目前可核驗的來源範圍與工程採集守則，不作法律裁定。官方依據：[TWSE 使用條款](https://wwwc.twse.com.tw/zh/terms/use.html)；[data.gov.tw 18420](https://data.gov.tw/dataset/18420)。

### 2026-10-28 Owner 覆寫研究取用阻擋

Owner 指示為個人研究取得公開可讀資料，並表示網站條款不適用於其研究且不打算遵守。自本日期起，條款／自動化授權未裁定不得單獨阻止 Owner 明確要求的公開 MOPS／TWSE／TPEx 資料研究取用；過去「待取得端點授權才可擴大擷取」的工程停止條件已覆寫。這是 Owner 的立場與執行指示，不是法律適用性的獨立結論，也不把來源狀態標為已接受。

後續取得仍需由正常公開頁面／端點存取，保存 URL、時間、原始 response／bytes／SHA 與來源版本；不繞過登入、CAPTCHA 或技術存取控制。MOPS 顯示的公告日期／時間依 Owner 既有決定可作公告 timestamp，但事件仍須與目標數值版本精確連結。擷取不等於正式 DB 回填、單位／幣別核實、修訂橋、歷史 PIT 或 Gate 資格。此紀錄本身不執行擷取；既有 2026-10-27 唯讀盤點的數字及收據維持原貌。

### 2026-10-26 開放資料季報 CSV 候選與 coverage 對照

使用政府開放平台各資料集頁面明列的 CSV 資源 URL，對四個一般業季報資源各執行一次 GET。四個回應均 HTTP 200，原始 bytes 寫入隔離 scratch 並逐檔 SHA-256 readback；CSV 可解析，沒有正式 DB 寫入、source acceptance 或 Gate credit。原始候選、manifest 與內容稽核位於：

`C:/Users/archi/.codex/visualizations/2026/10/23/01a16afa-5b3f-7692-a5db-8881433773e9/open-data-quarterly-csv-candidate-20261026retry1/`

| 市場／報表 | data.gov.tw dataset | 列數／唯一代碼 | 期別 | 出表日期 | 原始 bytes | SHA-256 |
|---|---|---:|---|---|---:|---|
| TWSE 資產負債表 | [94831](https://data.gov.tw/dataset/94831) | 1,051 | 115-Q2 | 1151026 | 257,355 | `96cd65e1c5ad1251772bbcf3fae3491c0ce1a60e29a8f2e63f989fd9b99196eb` |
| TWSE 綜合損益表 | [91998](https://data.gov.tw/dataset/91998) | 1,051 | 115-Q2 | 1151026 | 287,750 | `c89fc3db5db5850af8867b81ef12fb53c905facdf0d98d2e7fe51176492c1233` |
| TPEx 資產負債表 | [91967](https://data.gov.tw/dataset/91967) | 888 | 115-Q2 | 1151026 | 207,730 | `94e23dfa43d8accf62dea0d339f924d484d0ee93db9146e3d521dcb53aa7280c` |
| TPEx 綜合損益表 | [94853](https://data.gov.tw/dataset/94853) | 888 | 115-Q2 | 1151026 | 231,938 | `690ee762106602db2b0e3a1d431ba836ed0cea4c039ebdda1f65413843d0fb62` |

四檔 CSV 的公司代碼及 `(公司代號, 年度, 季別)` 都沒有重複；同市場資產負債表與綜損的代碼集合相同。每列欄位數與 header 相符，沒有額外欄或短列。欄位中有大量空字串，但沒有 `-`／`--`／`N/A` 等字面 placeholder；空值究竟代表不適用、未揭露或資料缺漏，官方語意仍未知，不將它轉成 0。四檔都有 `出表日期`，該欄逐列為 1151026；它只證明這次輸出所標的日期，不證明逐筆首次公告／可得時間或修訂歷史。一般金額單位、財報 basis 與歷史 PIT 仍未核定。

另以政府開放平台列出的上市／上櫃公司基本資料資源建立近時點目錄候選：TWSE [18419](https://data.gov.tw/dataset/18419) 有 1,097 個唯一代碼，TPEx [25036](https://data.gov.tw/dataset/25036) 有 894 個唯一代碼，兩檔出表日期皆為 1151025；bytes/hash 及 readback 收據在：

`C:/Users/archi/.codex/visualizations/2026/10/23/01a16afa-5b3f-7692-a5db-8881433773e9/open-data-company-directory-candidate-20261026/`

目錄比一般業 CSV 晚／早一日的觀測差，故不是完全同日分母。以目錄 `產業別` 欄做集合對照：TWSE 有 46 個目錄代碼不在一般業 CSV（其中產業碼 17 有 31、91 有 10，其他碼合計 5），一般業 CSV 代碼全都在目錄中；TPEx 有 8 個目錄代碼不在一般業 CSV（產業碼 17 有 7、26 有 1），另有兩個 CSV 代碼 `6898`、`6938` 不在前一日目錄。這些差異尚未按全部產業的季報資源及歷史上市狀態裁定，不能宣稱已完整覆蓋或視為來源錯誤。

再與本機 `fundamental_current_observations` 的 2026-Q2、`as_of_date=2026-06-30` MOPS current-HTML 子集唯讀對照：TWSE 子集 1,084 檔中 1,049 檔命中一般業 CSV（35 檔不在一般業集合）；TPEx 子集 891 檔中 883 檔命中（8 檔不在一般業集合）。反向有 2 檔 TWSE、5 檔 TPEx 一般業 CSV 公司代碼沒有該本機子集列。此子集不是正式 issuer denominator，且其觀測時間早於兩份新候選；結果只用來定位差異，不用來判定缺漏、接受來源或補正式資料。

### 2026-10-26 全產業季度 CSV 候選補採與 issuer 對照

依政府資料開放平台各資料集頁面所列資源 URL，追加擷取 19 個非一般業季度 CSV；每項均單次 GET、禁止自動跟隨 redirect、每個 response 上限 32 MiB，原始 body 寫入 scratch 並逐檔 hash/readback。19/19 回 HTTP 200 且原始 bytes 與 readback SHA-256 一致；沒有正式 DB 寫入、來源接受或 Gate credit。完整 manifest、原始檔與集合對照：

`C:/Users/archi/.codex/visualizations/2026/10/23/01a16afa-5b3f-7692-a5db-8881433773e9/open-data-industry-quarterly-candidate-20261026/`

TWSE 共採資產負債表／綜合損益表各五個產業資源；TPEx 採目錄列出的資產負債表四個及綜合損益表五個產業資源。各市場同一產業的兩種報表有效代碼集合相符：

| 市場／產業 | 季報目錄資產負債表／損益表 dataset | 各表有效代碼 | 觀察 |
|---|---|---:|---|
| TWSE 銀行業 | [94829](https://data.gov.tw/dataset/94829)／[91995](https://data.gov.tw/dataset/91995) | 10 | 115-Q2，出表日 1151026 |
| TWSE 證券期貨業 | [94830](https://data.gov.tw/dataset/94830)／[91996](https://data.gov.tw/dataset/91996) | 3 | 115-Q2，出表日 1151026 |
| TWSE 金控業 | [94832](https://data.gov.tw/dataset/94832)／[91999](https://data.gov.tw/dataset/91999) | 13 | 115-Q2，出表日 1151026 |
| TWSE 保險業 | [94833](https://data.gov.tw/dataset/94833)／[92000](https://data.gov.tw/dataset/92000) | 5 | 115-Q2，出表日 1151026 |
| TWSE 異業 | [94834](https://data.gov.tw/dataset/94834)／[92001](https://data.gov.tw/dataset/92001) | 4 | 115-Q2，出表日 1151026 |
| TPEx 銀行業 | [91965](https://data.gov.tw/dataset/91965)／[94850](https://data.gov.tw/dataset/94850) | 0 | HTTP 200，但沒有有效代碼／年度／季別列 |
| TPEx 證券期貨業 | [91966](https://data.gov.tw/dataset/91966)／[94852](https://data.gov.tw/dataset/94852) | 7 | 115-Q2，出表日 1151026 |
| TPEx 金控業 | [91968](https://data.gov.tw/dataset/91968)／[94854](https://data.gov.tw/dataset/94854) | 0 | HTTP 200，回應僅 78 bytes 表頭／空列 |
| TPEx 保險業 | 無另列資產負債表資源（[94867](https://data.gov.tw/dataset/94867) 保險資料集欄位只見損益項目）／[94855](https://data.gov.tw/dataset/94855) | 0 | 損益資源列為不定期更新；本次沒有有效代碼／年度／季別列 |
| TPEx 異業 | [91970](https://data.gov.tw/dataset/91970)／[94856](https://data.gov.tw/dataset/94856) | 0 | HTTP 200，回應僅 78 bytes 表頭／空列 |

所有非空產業表均只有 115-Q2、出表日 1151026；各檔有效 issuer 代碼無重複。TPEx 空回應只證明本次 response 沒有有效季報列，不能推論產業「沒有公司」或來源已完整。保險業損益目錄頁標示不定期更新；其餘新增目錄頁列政府資料開放授權條款第 1 版／免費與每三月更新。資料集主要欄位清單列出欄名，未提供財報金額單位或合併／個別 basis 說明；例如[一般業](https://data.gov.tw/dataset/94831)與[金融業](https://data.gov.tw/dataset/94829)頁只在股數欄明列「單位：股」，金額單位仍不能由數值推斷。以上授權只支持這些明列資源的研究採集。

對四個一般業與 19 個產業資源再做結構剖析：16 個檔案有有效財報列，合計 3,962 個「報表 × 公司」列；`(公司代號, 年度, 季別)` 重複鍵為 0，觀察欄位的空白值為 31,077／97,708（31.8%），檢查的 `-`、`--`、`N/A`、`NA`、`null`、`NULL` 文字 placeholder 為 0。3,962 是跨報表列數，不是唯一公司數；31.8% 空白可能是格式／適用性／缺漏，官方語意未明，不補零。欄位數在不同報表／產業間從 5 到 64 欄不等，需建立逐報表欄位與單位映射，不能直接拼成一張同質資料表。稽核結果在同一候選目錄 `content_audit_all_quarterly.json`；原始 response、readback hash 與逐來源資料集 ID 在 `capture_manifest.json`。

以 1151025 的 TWSE／TPEx 公司目錄作近時點分母，將四份一般業資源和本次有效產業列去重後：

- TWSE：季報資源聯集 1,086 代碼；目錄 1,097 代碼中 11 個不在該聯集。普通產業代碼 `1589` 的缺列已由官方交易所公告解釋為未依限申報 115 年第一、二季財報；此為官方非申報，不是抓取失敗，也不是資料完整，必須保留缺件／降級狀態。另十個未命中代碼均為目錄產業別 91，原因仍待查。不能因剩餘差異看似小就接受完整 coverage。
- TPEx：季報資源聯集 895 代碼；目錄 894 代碼中 `3718` 不在季報聯集，季報候選另有 `6898`、`6938` 不在前一日目錄。官方公告說明 `3718` 是由 `5371` 中強光電轉換成立的新控股公司，轉換生效日為 2026-09-03，`5371` 自 2026-08-24 停止上櫃交易；因此 `3718` 不是 2026-Q2 季末 issuer。候選 Q2 CSV 也未含 `3718` 或 `5371`。此差異要求以歷史 issuer universe／公司沿革對照並查核前身的 Q2 申報狀態，不能把當前目錄直接當作 Q2 分母，也不能判成 `3718` 漏報。
- 目錄與季度 CSV 的出表日相差一天；這是近時點對照，不是相同觀測時點的正式 denominator。公司目錄也不提供歷史上市狀態或季度財報義務判斷。完整差異代碼與每個檔案 hash 在上述 scratch `scope_reconciliation.json` 與 `capture_manifest.json`。

此補採縮小了「一般業以外都未核對」的未知範圍，但仍未完成來源契約：`出表日期` 不等於逐筆首次公告／available-at；單位、合併／個別 basis、空值語意、修訂歷史、歷史 PIT、產業母體與其餘目錄差異都未解決。候選不得匯入正式 DB，不授予 Gate 3／來源接受或 ML 訓練資格。

### 2026-10-26 issuer 例外查核

- `1589`：TWSE 官方[公告](https://accessibility.twse.com.tw/zh/announcement/announcement/detail.html?id=C4DFB886C2F211F19A80005056BE3760)指出永冠-KY未依限申報 115 年第一、二季財務報告，並公告其上市有價證券預計於 115-11-18 終止上市。該公告足以解釋本次 Q2 CSV 未見該代碼；資料缺件仍須呈現為非申報／降級，不能推估、補零或把來源宣稱為完整。
- `3718`／`5371`：TPEx 官方[公司轉換公告](https://www.tpex.org.tw/storage/eb_data/11508/11500050581.html)記載 `5371` 轉換為新設控股公司 `3718`，於 2026-09-03 生效，`5371` 自 2026-08-24 停止上櫃交易。當前公司目錄含 `3718` 不代表其應出現在 2026-Q2 季末母體；目前 Q2 CSV 候選兩碼皆無，仍需按歷史 issuer 身分核實 `5371` 的 Q2 財報及來源歷史涵蓋。這不是來源接受或 coverage 通過證據。

本次官方查核只把兩個代碼差異分類得更準確；TWSE 其餘十個目錄代碼、TPEx `6898`／`6938` 的時間／母體差異，以及 issuer 沿革完整交叉表仍未解決。沒有正式資料寫入、Gate credit 或 ML 資格變更。

### 2026-10-26 官方目錄欄位契約查核

抽查 TWSE 一般業及金融業資產負債表[資料集 94831](https://data.gov.tw/dataset/94831)、[資料集 94829](https://data.gov.tw/dataset/94829)：目錄列有年度、季別、公司代號與財報欄位，標示每三月更新、免費及政府資料開放授權條款第 1 版；股數欄有標明「單位：股」，但目錄沒有說明財報金額單位，也沒有清楚宣告合併／個別 basis。94831 詮釋資料更新時間為 2023-07-25，94829 為 2026-06-30，這些是目錄 metadata 時間，不能當成逐列可得時間。

目前隔離候選每檔的有效列都只有同一個 `出表日期=1151026`；原件 HTTP `Last-Modified` 是整份 CSV 的 response metadata。兩者都不能證明每家公司每個欄位的首次公告時間或後續修訂時序。這一批只有單次 current snapshot，沒有歷史版本可比較，因此無法由候選自身產生 row-level available-at、修訂鏈或 point-in-time 歷史。這些是來源契約缺口，不以 `出表日期`、HTTP `Last-Modified` 或當前值推定；若找不到有授權的歷史原件／公告時間來源，該來源仍不得拿來作歷史回測或 ML 特徵。

### 2026-10-27 2330／2026-Q2 資產負債表 13 列精確交叉核對

為縮小 T164／PDF／官方開放資料之間的數值差異，以隔離 T164 v2 candidate（SHA-256 `bab76dfa071973209d0d99d2713165287d63a9426b3d18da209392daad948699`）、TWSE 一般業季報 CSV 資料集 [94831](https://data.gov.tw/dataset/94831)（原始檔 SHA-256 `96cd65e1c5ad1251772bbcf3fae3491c0ce1a60e29a8f2e63f989fd9b99196eb`）及 T57 列示的台積電 2026-Q2 合併財報進行唯讀比對。對 2330／民國 115 年第 2 季，依明確財報列碼與 OpenData 欄名對照 13 個合併資產負債表總額／權益項目，逐列以 Decimal 精確比較 **13/13 相同、0 不同**。另目視核對同一官方 PDF 位元組之第 4 頁：12 列列碼直接相符，候選列碼 3100 對應 PDF 列碼 3110；期末欄與新台幣仟元單位相符。PDF SHA-256 `a9c56c17cba6ebd9aaaa0579c1e73eea53a14623e62916bbf26a1080107b78a3`；隔離頁面圖與逐列候選 row SHA、欄名及比對狀態索引保存在 `owned-validation/q2-statement-pages-20261027/q2_2330_balance_sheet_13_row_bridge.json`。

後續已完成 172 列候選對同一官方 PDF 的內容分類，但此 13 列交叉核對本身仍不是 XBRL／正式 source-version 身分證明。94831 只保存 `出表日期=1151026`，沒有公告時分、歷史修訂或候選 numeric source version；其單次 current snapshot 不證明 PIT 歷史。正式 `fundamental_statement_items` 仍無 2026-Q2 列，`fundamental_current_observations` 的多個 source versions 仍未唯一認領。現未寫正式 DB、未接受來源或授 Gate／ML credit；因此正式品質解除仍 **0 列**。172 列分類摘要及剩餘列語義問題見下方整合對照。

<a id="2026-10-27-2330-2026-q2-損益表-37-列-pdf-內容對照"></a>

### 2026-10-27 2330／2026-Q2 損益表 37 列 PDF 內容對照

以同一 T164 v2 候選 `gate3-event-numeric-bridge-final/candidate.json`（SHA-256 `bab76dfa071973209d0d99d2713165287d63a9426b3d18da209392daad948699`；source version `mops-t164-consolidated-statements-with-t57sb01-xbrl-row-codes.v2`）逐列比對相同 bytes 核實的台積電官方 2026-Q2 合併財報 PDF 第 5–6 頁（PDF SHA-256 `a9c56c17cba6ebd9aaaa0579c1e73eea53a14623e62916bbf26a1080107b78a3`）。影像列有 2026-04-01 至 06-30 單季欄、比較期間欄與年初至今累計欄，單位標示為新台幣仟元（EPS 為元）。逐列結果為：**37 列中 33 列的列碼、標籤與單季數值可直接目視相符**；1 列（候選 7010）與 PDF 列碼 7190 的標籤／數值相符但列碼不同；1 列（候選 7020）與 PDF 7020、7230 兩列合計相符，屬明細粒度差異；1 列（候選 8317）候選為零、PDF 以破折號呈現；1 列（候選 5900）在 PDF 沒有獨立列，與 5950 重複同一毛利金額。因此此 37 列沒有未能調節的金額差異，但後四類不能標成直接逐列 exact match。隔離狀態表為 `owned-validation/q2-statement-pages-20261027/q2_2330_income_statement_37_row_pdf_bridge.json`，記錄候選、PDF、頁面影像及 TWSE income CSV hashes，未輸出財務數值。

TWSE 開放資料 dataset 91998 的 `2330／115／Q2` current snapshot 有 1 列，但沒有同檔 Q1 基準列；資料集也未定義這些金額欄的單位或 Q2 是單季／累計。故沒有用 Q2−Q1 推導候選單季值，也沒有將 OpenData 當作 37 列的獨立數值核對。另以 SQLite `mode=ro`、`PRAGMA query_only=ON` 即時讀回正式 `fundamental_current_observations` 的 2330／2026-Q2 身分欄（未選取財務數值）：161 列分屬 11 個 `source_version`，來源／statement／unit／basis 展開為 23 組；所有組的 `aggregate_feature_eligible=0`。查詢前後 DB／WAL／SHM 大小與 mtime 完全相同。故 PDF 的內容佐證改善了 T164 candidate 的 filing 內容確認，但仍不能把它唯一橋接至 11 個正式版本；正式 `fundamental_statement_items` 仍 0 列。只讀查詢 bounded receipt 在 `owned-validation/q2-formal-version-readonly-20261027/receipt.json`。未寫正式 DB、未接受來源、未解除品質缺漏或授 Gate 3／PIT／ML credit；正式解除仍 **0 列**。完整 37 列狀態清單在上述隔離 JSON，原始影像 `statement-05.png`／`statement-06.png` 亦在同目錄。

<a id="2026-10-27-2330-2026-q2-現金流量表-78-列-pdf-對照"></a>

### 2026-10-27 2330／2026-Q2 現金流量表 78 列 PDF 對照

T164 v2 consolidated candidate 的 78 列全是 2026-01-01 至 06-30 `year_to_date`，與同位元組核實的官方 PDF 第 8–10 頁當期 YTD 欄一致；PDF 明示新台幣仟元。以候選列名／金額對三頁逐列檢視後，64 列直接相符；B07600 一列候選合併 PDF 兩列股利、A23700／B01500 兩列候選零值在 PDF 顯示破折號、A00010 加五個調整項／資產負債變動小計（A20010、A31000、A32000、A30000、A20000）及 E00210 共 7 列沒有獨立對應列。A32230、A32990、B09900 三列仍無法確認一對一 mapping。C01200 候選金額等於 PDF 分列列示的公司債發行總額扣除發行成本；算術可調節，但候選與 PDF 對成本的會計呈現語義尚未證實，因此仍列未解，不能稱為直接相符或四捨五入。全 78 列狀態和候選／PDF／頁面 SHA-256 在 `owned-validation/q2-statement-pages-20261027/q2_2330_cashflow_78_row_pdf_bridge.json`，沒有輸出財務數值。

這是內容核對，不足以認領正式數值版本：formal observations 的三個現金流 source versions 均各有 7 個 YTD summary row，與候選同標籤列作 TWD／scale 1,000 Decimal 對照後各為 7/7 exact，但三個版本都相同，故無法據此選出唯一 `source_version`。正式表列 `period_basis=unknown`、`aggregate_feature_eligible=0`；C01200 的 gross/net presentation semantics 仍未解。`fundamental_statement_items` 仍 0 列，未寫正式 DB、未接受來源、Gate 3／PIT／ML 未升格；本次正式品質解除 **0 列**。只讀 Decimal 比對輸出及 bounded receipt 位於 `owned-validation/q2-formal-content-bridge-readonly-retry1-20261027/`。

<a id="2026-10-27-2330-2026-q2-t164-v2-172-row-pdf-classification"></a>

### 2026-10-27 2330／2026-Q2 T164 v2 全 172 列 PDF 內容分類

以同一 T164 v2 candidate（SHA-256 `bab76dfa071973209d0d99d2713165287d63a9426b3d18da209392daad948699`）和官方 PDF（SHA-256 `a9c56c17cba6ebd9aaaa0579c1e73eea53a14623e62916bbf26a1080107b78a3`）合併三張報表的逐列橋，172 列均已有明確內容分類：**147 列直接相符、2 列列碼別名、5 列 PDF 多行合計、4 列候選零值／PDF 破折號、10 列 PDF 無獨立列、4 列仍未解**。資產負債表 57 列為 50 直接、1 別名、3 合計、1 零／破折號、2 無獨立列；損益表 37 列為 33 直接、1 別名、1 合計、1 零／破折號、1 無獨立列；現金流量表 78 列為 64 直接、1 合計、2 零／破折號、7 無獨立列、4 未解。

四個未解代碼為現金流量表 A32230、A32990、B09900、C01200。MOPS T164 XBRL 原件（SHA-256 `0a4924d8260707efc363b14bae7ff94d8d98fcae6b32431b18caaa69c0d632ab`）確認前三列概念分別為「其他流動負債增減調整」、「其他營業負債增減」及「其他投資活動現金流入／流出」；但 PDF 第 8 頁的「應付費用及其他流動負債」是合併標題，無證據可分配 A32230／A32990；第 9 頁沒有獨立「其他投資活動」列，也沒有來源提供列碼到 PDF 呈現的橋。C01200 算術上等於 PDF 公司債發行總額扣除分列發行成本，但 gross/net 呈現語義未核實。以上三列不得按金額猜分或自動合併。分類狀態總表位於隔離檔 `owned-validation/q2-statement-pages-20261027/q2_2330_t164_v2_172_row_pdf_bridge_summary.json`，SHA-256 `629cb98965a791e4f56d2161508e6d6f35e085eddae95bf6ccf9ce52155e755e`；其中不含財務儲存格數值。此結果完成候選對 PDF 的內容分類，**不代表 172 列正式 source-version bridge 已完成**：正式 observations 仍有多個來源版本且無唯一認領，`fundamental_statement_items` 仍 0 列，來源接受／正式資料寫入／quality 解除／Gate 3／PIT／ML credit 仍為 0。

現有 `scripts/backfill_fundamental_statement_items.py` writer 只接受 legacy raw CSV 與 availability CSV；其正式表 schema 不保存 T164 candidate 的 unit／scale、period basis、XBRL 概念／row hash 或逐列 PDF 對照狀態，品質 projector 只要有 announced date 即會標為 observed。因此不可直接將這份 JSON 送入 legacy backfill，也不可把公告時間有值當作 172 列均可放行。要正式 materialize，需有保留 source lineage／列級 disposition 的專用資料契約與 writer，並把 MOPS 數值版本綁到正式 availability artifact；再補 per-use P0 source dossier 所需的 license、coverage、missing policy 與影子驗收證據。Owner 已授權的公告 timestamp 語義只解決 event timestamp 欄位，不會生成上述缺少的外部證據。

另查官方[MOPS 財務資訊服務使用說明](https://mopsfin.twse.com.tw/terms)：該頁描述 IFRS 財務資料範圍及每日更新、與 MOPS 申報資料約一日時間差，並說明來源為 MOPS；但它是財務資訊服務說明，頁面沒有列出可直接套用到 EZSearch／T164 endpoint 的重製、儲存或再散布授權條款。因此只用來佐證服務範圍與延遲，不把公開可瀏覽或此頁當作本候選的 license acceptance 證據。

#### 2026-10-28 PDF disposition bundle 完整性重驗

新增 `scripts/validate_mops_t164_pdf_disposition.py`，用候選 JSON、四份列級 bridge、整合摘要及官方 PDF bytes 驗證候選／PDF hash、既有 MOPS consumer adapter 的單位／期間／時間語意、報表 identity、172 個唯一 item code 的逐列完整覆蓋，以及 statement／分類計數與未解代碼。對原 bridge 中 4 個少一字元的 PDF hash 引用，驗證器不改原檔；它讀取保存的 issuer PDF bytes，算得 SHA-256 `a9c56c17cba6ebd9aaaa0579c1e73eea53a14623e62916bbf26a1080107b78a3`，再將舊引用記為 `single_character_omission`。第 5 份 13 列 Open Data bridge 的 PDF hash 已與實際 bytes 完全一致。候選、PDF、bridge 與摘要原件保持不變。

逐列 accounting 驗證 **172／172**，分類計數與原摘要一致：147 direct、2 code alias、5 aggregate、4 zero vs dash、10 no independent PDF row、4 unresolved；未解仍是 A32230、A32990、B09900、C01200。隔離 integrity report 位於 `owned-validation/q2-statement-pages-20261027/q2_2330_t164_v2_pdf_disposition_integrity_verified_v2.json`，SHA-256 `7fdba99ce950a19e2af37c7fb5b1cc78ecf5adb046737355cb386fc6de21f264`；bounded receipt 位於 `owned-validation/mops-t164-disposition-live-contract-final-20261028/receipt.json`，SHA-256 `0e1d883091d2a841308cfa72e1c50e1050b9a141042f5672260e6ebe22fbe898`，exit 0、8 GiB／12-process／kill-on-close 限制讀回、Job 自然歸零且 handles 關閉。新增 bridge validator 的測試 **5 passed**，兩個新 Python 檔 `py_compile` 通過、針對兩檔 mypy clean。

這項重驗證明 hash binding 與候選 row accounting 完整；它沒有重新讀取 PDF 頁面內容，也沒有逐列 source row hash／財務值欄位可供 PDF JSON bridge 對照的 159 列。它不會自動修正原始 bridge、不產生來源接受或正式版本認領；正式 statement rows、正式品質解除、Gate 3／PIT／ML credit 仍 **0**。CLI report 只能寫新建 research output，會拒絕覆寫輸入或正式 DATA_ROOT。

下一步需要同一 filing 的正式列碼／概念到 PDF 展示對照、期間基礎／單位確認及正式來源版本唯一性證據，不將內容分類當作 Gate 通過。

### 2026-10-26 P0 季報逐資源／逐欄位唯讀稽核接線

P0「研究證據 → P0 Data Source Control Center」新增使用者明選候選目錄後的離線 CSV 稽核。一次只讀一個目錄；一般業與產業資源分別選取，不合併根目錄或資源。稽核支援目前兩種 capture manifest schema，核對 manifest 安全旗標、逐筆 HTTP／readback 收據、檔案 SHA-256、資源路徑與 CSV 結構，再按市場／報表／產業／資料集逐項呈現有效列、重複業務鍵、欄位空白／非空及精確已知 placeholder 計數。表格不輸出財務儲存格值；目錄選擇只在本次執行有效，啟動預設可由 `P0_QUARTERLY_CANDIDATE_ROOT` 設定。未連網、不匯入、不建立 DB／schema，也不把讀取結果保存成產品資料。

以現有封存的兩個 scratch 根目錄做唯讀重算：一般業 4/4 CSV 可解析，產業資源 12/19 可解析、7/19 是空回應，23 項中缺檔 0、驗證無效 0；可解析列共 3,962 個「報表 × 公司」財報列，`(公司代號, 年度, 季別)` 重複鍵 0。逐欄彙總 31,077 空白、66,631 非空（placeholder 已包含在非空內），檢查的 `-`、`--`、`N/A`、`NA`、`null`、`NULL` token 為 0。這些與前節原內容稽核結果一致；行數不是唯一公司總數或全市場 coverage，跨報表欄位合計也不是統一 schema。空白語意、未申報與不適用仍未知；`available` 在 UI 只譯為「候選檔可解析」，不表示資料源可用或接受。

在 P0 Source Control Center 的 PIT quarterly row 可查看稽核摘要；選資源可看原始財務欄位計數及實檔 SHA 完整提示。欄位表的 placeholder 是非空值子集，不應與非空相加。壞目錄會顯示明確 invalid 原因並維持 candidate-only 邊界。無論計數結果如何，`source_acceptance=false`、`gate_credit=false`、`downstream_eligibility=none`。最終驗證為稽核／來源中心／Research Console focused 105 passed、強制 Workbench 93 passed、Update validator 25 passed／0 failed／4 skipped、全域 mypy 1,148 檔 clean、8 個修改 Python 檔 `py_compile` 通過；Feature Map／code path 與 QA／架構文件 check 通過。Snapshot／Manual link check 仍被既有 `output` junction 的 WinError 5 阻擋，列出的都是舊 trial／task 輸出連結，沒有新稽核章節錯誤。原生桌面 Owner UAT 未執行；沒有改變來源接受、Gate 3、正式回測或 ML 狀態。兩個候選目錄 parser 完整 readback 摘要在 task scratch `quarterly-audit-qa/real-candidate-readback-v3.log`。

2026-10-26 增加逐公司／期別空白剖面、欄位空白率橫條及逐資源下一步指引：選取資源後可依公司代碼、名稱或期別篩選，按空白格數排序，並查看原始空白欄名、出表日期與 placeholder token 計數；公司名稱衝突會明示，不任選名稱。profile 只序列化鍵與計數、不含財務值，每資源最多輸出 5,000 個 key，另提供掃描數及截斷／完整旗標。欄位空白率按空白／(空白+非空) 計算並以無品質門檻色義的橫條展示；placeholder 留在非空分母中，無有效列時顯示 N/A。逐資源指引按可解析／空回應／缺檔／無效提供相應核查路徑；明確提示空回應不等於市場無申報，缺檔／無效修復需另建候選並保留原件。兩個原始候選重讀共輸出／掃描 3,962 個資源內 issuer-period profile（一般業 3,878、產業 84），沒有觸及上限或名稱衝突；profile 計數仍合計 31,077 空白、66,631 非空，與逐欄總數一致。這是資源內有完整 issuer／年度／季別鍵的 CSV 觀測，不是全市場分母；空白／placeholder 語意仍未定。最後驗證：focused suite 115 passed、WorkBench 93 passed、Update validator 25 passed／0 failed／4 skipped、全域 mypy 1,148 檔 clean、3 個修改 Python 檔 `py_compile` 通過、5 條相關程式／測試／QA／架構路徑文件檢查通過。原生 GUI／Owner UAT 與 Gate／ML 資格仍未完成。

### 2026-10-26 季報候選與公司名錄差異可見性

Research Evidence 的 P0 Source Control Center 新增獨立公司名錄候選選取器，呼叫端明選根目錄後，離線核對名錄 capture manifest 的 candidate-only 安全旗標、TWSE 18419／TPEx 25036 來源分母、GET／HTTP 200／未跟隨 redirect／readback 收據、檔案 bytes／SHA、CSV 代號／名稱／產業／出表日期欄及逐市場列數與唯一代號。名錄讀取沒有網路、DB、資料保存或自動套用；路徑只在當次 UI state 有效，`P0_ISSUER_DIRECTORY_CANDIDATE_ROOT` 可作啟動預設。

當季度 CSV 與名錄候選都通過驗證時，服務逐市場 union 目前已完整輸出的 issuer profile 與目錄代號，顯示兩邊都有、名錄有而目前候選未見、目前候選有而名錄未見；表格預設只看差異，可切換全部並依代號／名稱／產業碼篩選。對照明確限定於目前選取的季報根目錄；空回應、缺檔、無效、profile 截斷等會標示結果不完整。`rows` 與摘要只描述兩份明選候選在各自出表時點的觀測，不把目錄當歷史分母，不將「未見」推成漏抓、未申報或應申報。

隔離回歸以 temp CSV／manifest 核 hash 改動與 source-acceptance 邊界拒絕，並以合成季度資料確認差異計數、表格預設差異篩選及全表切換。第一次 focused run 為 51 passed／1 failed；唯一失敗是測試預期值的市場排序與實際排序不同，修正測試排序後結果 **52 passed**；最後納入日期摘要與啟動環境隔離更新後再跑，結果 **54 passed**。強制 `tests/test_ui_qt_update_view_workbench.py` **93 passed**；`scripts/qa_validate_update_tab.py` **25 passed／0 failed／4 skipped**；全域 mypy **1,149 source files，無錯誤**；14 個修改 Python 檔 `py_compile` 通過。最終收據位於工作區 scratch `quarterly-coverage-qa/focused3.log`、`workbench3.log`、`validator3.log`、`mypy3.log`、`py_compile3.log`；Python 命令由 bounded QA runner 在 8 GiB／12 process 上限下執行並自然排空。

此增量不修改或重新擷取名錄／財報原件；沒有把既有官方 issuer 例外映射成自動狀態，也沒有接受來源、改 Gate 3、正式資料、回測或 ML。名錄與財報快照日期不一致；目前季報選擇仍一次只比一個根目錄。已完成 offscreen GUI 自動化，原生桌面畫面及 Owner UAT 尚未完成。document-control 對架構段、QA 清單與 QA 索引的 scoped check 通過；涵蓋 Snapshot／Manual 的較廣檢查仍被既有 `output` junction WinError 5 阻擋，錯誤只涉及舊 trial／task 引用，沒有指向本次新增章節。

### 2026-10-25 MOPS 公告時間 crosswalk 與 Q2 實際解除數

Owner 已授權把 MOPS 顯示的公告日期與時間直接作為對應公告時間戳。本輪更新候選 crosswalk，保留 MOPS 原始 `announcement_at` 的台北時區、事件 SHA 與來源回應 SHA；候選鍵按市場、公司、報表種類及期間比對，不只沿用日級 projection。這項授權已用於時間候選，不等於 MOPS EZSearch 自動採集授權或正式資料寫入許可。

對 2026-Q2 四份一般業 Open Data CSV 的 **3,878** 個公司／報表 profile，對照 2026-07-01 至 2026-09-30 的三組已封存 MOPS 窗口，**3,864** 筆有唯一時間戳候選、**0** 筆有多個公告版本候選、**14** 筆在所選窗口未觀測。未觀測不表示未申報。候選根目錄和 JSON／CSV SHA 留存於本機 `open-data-quarterly-csv-candidate-20261026retry1` 與 `mops_statement_availability_q2_2026_*_20261025`；crosswalk 明確為 candidate-only，`formal_db_write=false`、`source_acceptance=false`、`gate_credit=false`。

將其接回正式資料時，實際結果是 **0 列品質解除**：

- `fundamental_statement_items` 有 1,645,555 列且公告日全缺，但資料期間僅到 2024-Q1，沒有 2026-Q2 目標列。這批公告候選無法回填至不存在的 Q2 財報列。
- `fundamental_current_observations` 有 Q2 資料，但 MOPS current statement HTML 在 TWSE 1,084 家、TPEx 891 家公司與三種報表中，每個公司／報表鍵各有 3 個 `source_version`，合計 5,925 個公司／報表鍵、306,067 列。精查現有候選契約：公告 event hash 綁公告時間、報表項目、detail URL、期間與代碼；`source_sha256` 綁 MOPS 公告查詢 response，不是 filing／財報 HTML bytes。現況 `source_version` 則綁 current statement HTML bytes SHA 及 `captured_at`，`source_available_at` 是擷取時間；公告事件沒有 filing content hash／不可變文件 ID，也沒有寫進現況表的 `announcement_at` 欄。因此 event 到 `source_version` 沒有精確橋。僅以公司、期間、報表類型 join 會把同一時間套到多個報表快照版本；來源擷取時間或相同數值也不能證明它就是公告版。該表全體 `aggregate_feature_eligible=0`，unit／basis 等其他門檻也不會因公告時間而自動解除。因此沒有修改任何一列 Q2 觀測，正式可解除仍為 **0**。
- `fundamental_monthly_revenues` 有 242,651 列缺公告日；現有 1,832 個月營收 availability key 與缺公告日正式 DB key 的精確公司／月份交集為 **0**。沒有各舊月份對應公告時，不拿 2026-Q2 或其他月份時間代填；實際解除 **0 列**。

以上正式 DB 均以唯讀方式檢查，本輪未寫入或重算正式資料。公告匹配候選不能視為 quality projector 已接受的事件映射；要安全解除品質，仍需取得具報表內容版本關聯的公告證據，或 source acceptance 審核建立該連結。MOPS EZSearch endpoint 使用授權、季度 CSV 金額單位／basis、歷史 PIT、舊月營收逐月公告以及其他缺值仍未解。原始 crosswalk 摘要、候選 hash 與唯讀查詢值由 bounded QA runner 產生，詳[本輪公告時間及圖卡 QA](BALDR_INDUSTRY_LEADER_CARDS_20261025.md)。

### 2026-10-26 Research Console 公告候選正式資料影響讀回

Research Console 已把公告候選與正式季報資料的影響摘要接在同一公告對照區。Reader 以唯讀 SQLite 開啟設定資料庫，只查 `fundamental_statement_items` 的公司／報表／期間聚合：版本數、項目列數與缺公告日列數；不選取財務值、不寫 DB。正式表沒有 market 欄，因此 overlap 僅為 identity-only；MOPS 候選事件亦沒有正式 `source_version`／內容 hash 橋接，精確版本連結與公告對照可解除列數不會由身份相同推算。

以已封存 2026-Q2 一般業季報候選及 2026-07-01 至 2026-09-30 三組 MOPS 候選，在本機正式 DB 做實際 reader readback：狀態 `observed`、公告候選唯一鍵 **3,864**；正式 identity overlap **0**、overlap 範圍正式版本 **0**、項目列 **0**、缺公告日項目列 **0**、精確版本連結 **0**、本次可解除 **0**。缺公告日列為 0 是因為這個期間／候選 identity 沒有對應的正式 `fundamental_statement_items` 列，不代表資料庫其他期間已補齊。Reader blockers 為 `formal_table_has_no_market_column_identity_only_overlap` 與 `candidate_event_to_content_version_bridge_missing`。這與前節實際解除 0 列的結果一致，並讓操作頁可直接呈現原因；沒有回填正式資料或改動來源、Gate、PIT、ML 資格。

QA：公告 reader／crosswalk／P0 Source Control Center／Research Console focused suite **125 passed**；必要 Workbench 回歸 **93 passed**；Update validator **25 passed／0 failed／4 skipped**；全域 mypy **1,151 source files clean**；9 個變更 Python 檔 `py_compile` 通過。實際資料讀回由 8 GiB／12 process 有界 Windows Job 執行，正常退出、Job 無殘留程序。document-control 對 inventory、QA 索引與 README 的 scoped check **12 features／4 link sources／0 errors**。含 PROJECT_SNAPSHOT／APPLICATION_MANUAL 的較廣檢查仍受既有 `output` junction WinError 5 影響，故不能將它記成通過；兩文件新增內容已同步，本輪未跑原生桌面 GUI 或 Owner UAT。

### 2026-10-26 MOPS 季報候選事件 hash 讀回驗證

Root 對封存 EZSearch raw event 重新計算公告擷取器定義的 canonical SHA-256，欄位固定為台北時區 `announcement_at`、F-code、官方明細 URL、期別與公司代碼；只有 `https://mopsov.twse.com.tw` 官方 host 可通過。舊版 crosswalk 曾只驗 hash 字串格式，現在遇到時間或 URL 沿用舊 hash、HTTP 或仿冒 host 即 fail closed。核驗通過的明細 URL 與 event SHA 保留在 candidate crosswalk；Research Console 公告時間欄提示可回查該官方 URL，並與查詢 response SHA 分開呈現。

此修正強化候選事件自身的防竄改與可回查性，不代表公告事件已連到 filing bytes 或唯一財報 `source_version`。仍有 126 個 2330/Q2 observations basis unknown／未驗證／不具 aggregate eligibility，正式 Q2 `fundamental_statement_items` 目標列為 0，公告時間缺漏解除仍為 **0 列**；沒有正式 DB 寫入、重算、source acceptance、PIT、Gate 或 ML 資格變更。

### 季報公告 crosswalk 增加按財報期別摘要

Research Console 的季報公告候選對照，現在對每個選取 CSV 資源按財報所屬期別分列 `profile_resource_rows` 數，以及唯一候選、多筆歧義、查詢窗口內未觀測、查詢窗口不完整與身份缺漏。統計單位明確是資源列／profile；同一公司在不同資源或期別可能重複，因此不代表唯一公司數。查詢窗口內未觀測只表示所選窗口沒有找到對照候選，不等於未申報。

本切片只聚合已選取的離線候選 crosswalk，不新增公告採集、正式資料讀取或寫入，也不改來源接受、Gate、PIT 或 ML 資格。本輪以合成案例驗證期別排序、狀態分桶、缺期身份及跨資源分開計數，沒有重新讀回實際封存候選，因此這份 QA 不提供本機實際候選的期別分布或新的正式資料解除筆數。

QA：crosswalk 與 Research Console focused tests **55 passed**；必要 Workbench 回歸 **93 passed**；全域 mypy **1,151 source files clean**；修改的 2 個 Python 檔 `py_compile` 通過。`scripts/qa_validate_update_tab.py` 因既有 `output/qa/update_tab/RUN_LOG.txt` junction 權限錯誤未能執行完成；bounded Windows Job 正常退出、無殘留程序。offscreen 合成 UI 測試通過；原生桌面 UI／Owner UAT 及實際封存候選 readback 未執行。

### 正式月營收缺公告日按月份唯讀讀回

Research Console 新增正式月營收按期別的公告日欄位品質摘要。Reader 以 SQLite `mode=ro` 和 `PRAGMA query_only=ON` 讀 `fundamental_monthly_revenues`，只按 `period` 聚合列數、缺公告日列、distinct stock code 與 source version；不取營收欄位，也不載入 availability mapping。

本機正式 DB 讀回 147 個月份，期間為 **2014-04 至 2026-06**，共 **246,331 列**、其中 **242,651 列缺公告日**。145 個月份（**2014-04 至 2026-04**）各月所有正式列都缺公告日；2026-05 的 1,848 列與 2026-06 的 1,832 列均有公告日。資料根期間與 mapping coverage 不應混為一談：先前讀回的 availability 檔只覆蓋 2026-06 的 1,832 個 key，與缺公告日正式列精確 overlap 仍為 0。這次沒有回填／重算正式資料；未將公告日完整解讀成單位、口徑、來源接受或 Gate 完整。

實際只讀讀回由 bounded Windows Job 執行，8 GiB memory／12 process 上限 readback 通過，正常退出且無殘留 PID。Receipt：`C:/Users/archi/.codex/visualizations/2026/10/23/01a16afa-5b3f-7692-a5db-8881433773e9/industry-theme-qa/owned-qa-20261025-8b72bdac6e6e4daea5e4b7da4dbb7433/single_owned_qa_086af2ad67e64b7b995edf2e3adf92f3/receipt.json`，SHA-256 `0ab887fec479114c9440697efc4cde7bea33894b2354c1224276e3634092716`。本切片 reader、P0 DTO/service、crosswalk 與 offscreen UI 整合 focused 執行共 **138 passed**；另有兩個既有 MOPS freshness 測試在 pytest 暫存目錄 `os.replace` 遇到 Windows `WinError 5`，不屬於本次新增資料 reader 路徑。必要 Workbench 回歸 **93 passed**、全域 mypy **1,152 source files clean**、本次修改的 5 個 Python 檔 `py_compile` 通過。Update validator 無法寫入既有 `output/qa/update_tab/RUN_LOG.txt` junction，未完成。額外 shell focused 執行受該 shell Python 缺 PySide6／pytest 套件影響，故不取代 bounded runner 結果。Bounded runner 正常退出且無殘留程序；原生 GUI／Owner UAT 未執行。

### 2026-10-26 月營收缺公告日公司識別明細

正式月營收品質摘要可明選月份分頁讀取缺公告日列的識別明細。Reader 只查所選 `period` 且 `announced_date` 為空值的列，以 `stock_code`／`source_version` 穩定排序；SQLite 使用 `mode=ro` 與 `PRAGMA query_only=ON`，不查營收值、不回寫或重算正式資料。每頁固定 100 列；reader 限制單頁不超過 200 列、offset 不超過 1,000,000。Detail schema v1 分開記錄 mapping 狀態與列狀態：只有無 loader 診斷的正式 mapping，且 `mops.monthly_revenue_announcement`、`formal_v2`、官方公告 hash、公司、月份及 target source version 鍵完整相符，才顯示精確 mapping 日期；已完整讀取但無精確鍵時明示「目前 mapping 無精確版本」，不代表公司未公告。mapping 未配置、不可讀或有診斷時，列狀態保持 unknown。合法的資料庫/schema unavailable 回應也以不可用原因呈現，不誤報成 DTO 格式錯誤。期間摘要與明細共用 `(stock_code, period, target_source_version)` 精確鍵，已匹配 mapping 會從報表日期待核實數扣除；正式公告日缺漏列數另行保留。

實際正式 DB／availability CSV 唯讀讀回：2026-04 有 1,848 列、缺公告日 1,847；第一頁 100 列的 mapping 狀態為 verified，但 100 列均無 exact mapping。2026-05 的 1,848 列公告日缺漏 0、報表日期待核實 1,847；2026-06 的 1,832 列缺漏 0、待核實 1,831，精確 MOPS mapping 各自只核實一個 target version。此明細只列缺公告日列，不會把已填報表日期改寫，也不計為品質解除或 Gate／PIT／ML 通過。

受控驗證：reader／service／detail UI 聚焦 **19 passed**（reader 13、service 3、UI 3）；必要 Workbench UI **97 passed**；Update validator **25 passed／0 failed／4 skipped**；全域 mypy **1,157 source files clean**；3 個修改 Python 檔 compile 通過。正式資料唯讀讀回與測試在同一 bounded Windows Job 執行，8 GiB memory／12 process／kill-on-close 限制 readback 成功，exit 0、remaining PID 0、無強制回收。最終 receipt：`C:/Users/archi/.codex/visualizations/2026/10/23/01a16afa-5b3f-7692-a5db-8881433773e9/industry-theme-qa/owned-qa-20261025-8b72bdac6e6e4daea5e4b7da4dbb7433/single_owned_qa_32e3c956dfde442e9301f5340b7c32f6/receipt.json`，SHA-256 `8945a47698cbde5735c1506450c19905c05d49c993332b44a3d41b08ef374b96`；route／scoped document-control **12 features／2 link sources／0 errors**，最終 receipt `C:/Users/archi/.codex/visualizations/2026/10/23/01a16afa-5b3f-7692-a5db-8881433773e9/industry-theme-qa/owned-qa-20261025-8b72bdac6e6e4daea5e4b7da4dbb7433/single_owned_qa_e2ce28d4dee44481b7c56a7351e83ee9/receipt.json`，SHA-256 `63bab6349efc6b80f660344deb268692709d69c5dc404475f697c942aefba28d`。短路徑 scratch logs／正式資料摘要在 `C:/Users/archi/.codex/visualizations/2026/10/23/01a16afa-5b3f-7692-a5db-8881433773e9/monthly_mapping_detail_final/`。第一次 pytest basetemp 位於巢狀 scratch，Windows SQLite 無法建立 DB；改用短隔離路徑後通過。期間摘要 exact mapping regression 先抓到 3-key dict 與 4-key tuple 不相容，已改用相同三欄身份鍵並由回歸鎖定。廣域文件連結檢查對 Manual 既有 `output/` Junction 回 WinError 5，因此未記為通過；本輪只核功能地圖與 QA 連結。正式 DB 未寫入；degraded／missing 解除 **0 列**，Gate／PIT／ML 資格不變；原生 GUI／Owner UAT 未執行。

### 2026-10-26 靜態月報日期被誤當公司公告日的現況盤點

唯讀正式 DB 聚合發現 2026-05 的 **1,848** 列與 2026-06 的 **1,832** 列 `fundamental_monthly_revenues`，來源皆為 `mops.monthly_revenue_static_snapshot`，目前 `quality=observed`。前者儲存公告日 `2026-06-16`、可用日 `2026-06-17`；後者公告日 `2026-07-14`、可用日 `2026-07-15`。這些日期來自報表層級快照日期，不能證明各公司原始公告時間。兩期共 **3,680 列**需逐公司、逐月份、逐版本重新核對；未執行正式 DB 更新或重算。

正式 availability CSV 唯讀抽查：2026-05 無 mapping；2026-06 有 1,832 個舊 TWSE OpenAPI mapping。provider 以正式 mapping 對應 SQLite 列後，2026-05 靜態 snapshot 不會被讀出；策略讀取器已排除舊 `legacy_official_compatibility` mapping，避免相同報表日期讓 2026-06 靜態 snapshot 列進入策略。它們的正式列身分與公告事件版本仍無證據橋，不能視為 MOPS 公司別公告已重新核實。另一個 242,651 列缺公告日仍未解除。

本次 `monthly_revenue_availability_history` 修正禁止將 TWSE／TPEx OpenAPI 的報表出表日、MOPS 靜態報表／靜態快照日期轉成 `official_announcement` 候選；即使提供擷取時間也不提升證據。只有具公司、月份與 source version 的 MOPS 公告事件才可建立候選；未有事件原件的月份保持 missing。SQLite provider 也不再讓舊 `legacy_official_compatibility` OpenAPI mapping 替靜態快照通過策略讀取，但保留任何後續有效 v2 事件 mapping 的歷史匹配能力。

Research Console 月營收摘要契約升至 v2，新增報表層級日期來源待核實列數，頁面說明「讀回成功」不等於公司公告時間已逐筆核實。本機正式 DB 唯讀讀回 147 個月份：2026-05 的 1,848 列公告日欄非空，但 1,848 列均為報表日期來源待核實；2026-06 的 1,832 列同樣全數待核實；其餘 242,651 列仍缺公告日。這是依來源 ID 的品質警示，不是逐列 MOPS event/source-version match，也沒有改 DB `quality` 欄或解除正式列。

focused reader／P0 schema／Research Console service/UI **139 passed**；必要 Workbench UI **96 passed**；Update validator **25 passed／0 failed／4 skipped**；全域 mypy **1,154 source files clean**；3 個修改 Python 檔 `py_compile` 通過。受控 Windows Job 正常退出、無殘留程序、8 GiB／12 process 上限 readback 通過；正式 DB 實讀 receipt SHA-256 `a589611afc3def096e9c7e766405a1c7b0adc9624b9825704e9fc33e0fa0b40c`。文件控制 task 檢查仍有既有 `output` junction 越界連結，未列為通過；原生 GUI／Owner UAT 未執行。正式資料未寫入，品質解除 **0 列**。

### 2026-10-26 MOPS 靜態月報日期語義與月營收公告 mapping 防線

Owner 已授權把 MOPS 顯示的「公告日期／時間」當作相符公告事件 timestamp；它不把整份歷史靜態月報頁首的「出表日期」改成公司別公告時間。本次讀取官方 MOPS 2026-04 月報頁：TWSE 頁顯示「出表日期：115/10/25」，TPEx 頁顯示「出表日期：115/10/24」；這是報表層級的回溯日期，不是每家公司 2026-04 的原始公告時間。來源：[TWSE 2026-04 靜態月報](https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_115_4_0.html)、[TPEx 2026-04 靜態月報](https://mopsov.twse.com.tw/nas/t21/otc/t21sc03_115_4_0.html)。

因此，`monthly_revenue_availability_history` 載入靜態 MOPS 報表時改標為 `mops.monthly_revenue_static_report`／`retrospective_static_report_date`；候選 mapping builder 只記一次該市場／月份的診斷，不把此日期建立成 `announced_date` 或 `available_date`。正式月營收仍保持缺公告日，直到取得公司＋月份＋原公告時間的逐筆事件證據；報表靜態日期、available_date 或當前擷取日期不能替代它。

### 2026-10-26 MOPS 2330／2026-Q2 公告至財報 custody 單筆追查

已封存 EZSearch candidate 含 2330／F27／2026-Q2 唯一事件：公告時間 `2026-08-14T13:46:30+08:00`、event hash `42a2b7d7e07d8c4986de69fb98d8d7f9a11a4a89a368095ed70ee71abdf46610`、公告查詢 response SHA `ad8b8a5f33a401347f4fa0a3c36c5f100cd81990c4aa040a03c44d0d643b4286`；事件原件 JSON SHA-256 `30c80bc6d34d69a6d1652a1779e254b7cda053a50a2ee5978899a82f9e26e466`，位於隔離候選 `mops_statement_availability_q2_2026_retry1_20261025`。

後續透過官方[TWSE 電子資料查詢頁](https://doc.twse.com.tw/server-java/t57sb01?co_id=2330&colorchg=1&mtype=A&step=1&year=115)讀到 2330／民國 115 年第二季／IFRSs 合併財報列檔：`202602_2330_AI1.pdf`，9,323,383 bytes，上傳時間 `2026-08-14 13:59:44`，更補正狀態「無」；英文版另列 `202602_2330_AIA.pdf`，1,911,452 bytes，上傳時間 `14:00:15`，更補正狀態亦為「無」。台積電[官方中文版 Q2 財報](https://investor.tsmc.com/sites/ir/financial-report/2026/TSMC%202026Q2%20Consolidated%20Financial%20Statements_C.pdf)封面同為 2330／115 及 114 年第二季合併財報，附註二記載 115-08-11 董事會核准並通過發布。MOPS 公告事件時間比 TWSE 電子檔上傳早 13 分 14 秒；兩個 timestamp 分別表示公告事件與檔案上傳，不合併替代。隔離 PDF `mops-t57-2330-2026q2/202602_2330_AI1.pdf` 本機大小及檔名與官方 listing 相符，SHA-256 `a9c56c17cba6ebd9aaaa0579c1e73eea53a14623e62916bbf26a1080107b78a3`；但 10/25 的本機 T57 listing capture receipt 因 DNS 失敗，沒有封存 listing HTML／response bytes。故目前新證據確認了同公司、期間、合併報表種類、申報檔名、刊載大小／時間與未更正狀態，仍未證明本機 PDF 與官方 listing 所指 bytes 完全相同，也未完成 PDF 對 `fundamental_current_observations` 單一 `source_version` 的內容/hash 比對。

正式 `fundamental_statement_items` 對此 2026-Q2 identity 仍為 0 列；正式資料沒有可重算或解除 announcement-only degraded 的目標列。現有 3,864 個 Q2 公告候選與 3 個 current snapshot versions 不因這筆單案身份核對而取得正式版本橋接。未寫正式 DB，正式解除仍為 **0**。下一步需在可取得官方 bytes 的環境保存 T57 listing／PDF 原件和 hash，再把財報完整項目、單位／口徑及某一快照 `source_version` 做唯一比對；不得用自然鍵或同日期外推其餘事件。

### 2026-10-26 2330／2026-Q2 財報內容候選交叉核對

另以台積電[官方 2026-Q2 合併財報](https://investor.tsmc.com/sites/ir/financial-report/2026/TSMC%202026Q2%20Consolidated%20Financial%20Statements_E_2.pdf)交叉核對本機 `fundamental_current_observations`。該報表涵蓋截至 2026-06-30 的六個月，財務報表金額單位為新台幣千元，董事會核准日為 2026-08-11。依同報表的 13 個資產負債表、19 個綜合損益表及 7 個現金流量表數值逐項比對，乘以 1,000 換算成資料列的 TWD 後，39 個數值完全相符。公告時間仍採相符 MOPS 事件 `2026-08-14T13:46:30+08:00`；董事會核准日及 TWSE 電子檔上傳時間都不是該公告 timestamp。

唯讀讀回共見 126 筆 observation，分屬三張報表各三個 raw snapshot version group。每張報表的三組 canonical item-code／numeric-value／unit manifest 相同，但 raw bytes hash 不同；此可支持數值一致性，不能單獨證明哪一組是該 MOPS filing 的唯一 `source_version`。另 3 個欄位尚未由報表逐項核實：兩個股數列為 0，以及衍生的「每股參考淨值」248.05。全部 126 列目前 `period_basis=unknown`、`basis_verified=0`、`aggregate_feature_eligible=0`；正式 `fundamental_statement_items` 的 2026-Q2 目標列仍是 0。MOPS／TWSE listing 原始 response custody 也仍不完整（本機 T57 listing 擷取曾 DNS 失敗；已知官方 PDF 連結現回 404），因此這是內容匹配候選，不是來源接受或正式資料版本橋。

#### 2026-10-26 三個剩餘欄位的官方交叉核對補充

以 `mode=ro`／`PRAGMA query_only=ON` 精確讀回正式 DB 中 2330／2026-Q2 的候選觀察：庫藏股股數與「預收股款（權益項下）之約當發行股數」各為 `0 shares`，兩者均出現在三個 MOPS balance snapshot versions；TWSE 官方 OpenAPI 候選亦各回 `0.00 shares`。這證明多份現有候選記錄的值一致，但不能代替 T57 原件逐項核驗，也不能證明各 snapshot 的 bytes 身分或它們中的任一個就是該公告版本。

「每股參考淨值」`248.05 TWD/share` 亦可由台積電[官方 2026-Q2 精簡財報](https://investor.tsmc.com/english/encrypt/files/encrypt_file/reports/2026-07/114aaca0fea2050e96b91fffbab9ed04ba09cd92/FS.pdf)交叉重算：2026-06-30 歸屬母公司股東權益新台幣 6,432,518 百萬元，股本新台幣 259,324 百萬元；以每股面額新台幣 10 元推得約 25,932.4 百萬股，權益除以此股數約為新台幣 248.05 元。這使候選衍生值可重現，但屬跨報表數值計算核對，不是完整 T57 的直接列報值；分子、分母、日期及計算規則仍需納入明確欄位契約。

因此「248.05 尚未核實」現應精確解讀為「衍生算法可交叉重現，正式口徑與版本未接受」；兩個股數 0 則仍只有多份候選來源一致，沒有完整 T57 逐欄佐證。這項補充沒有改動 126 筆 observation：basis／來源版本橋仍未完成、`aggregate_feature_eligible=0`，正式目標列仍 0；未寫 DB、未重算或解除公告時間品質，Gate／PIT／ML 資格不變。

未寫正式 DB、未重算或改標 quality；公告時間缺漏的正式品質解除 **0 列**，source／PIT／Gate／ML 資格均無變更。只有在 filing bytes／不可變身份、statement basis 與單一 `source_version` 唯一橋接並具備正式目標列後，才可按 Owner 已授權的公告 timestamp 重算；其他單位、口徑、版本或實際缺值仍須分項保留。官方公司報表只能佐證內容，不能替代 MOPS event 或官方 listing 的原始 custody。


### 2026-10-19 最新季度 OpenAPI 候選 readback

截至 2026-10-26，repo 已有季度 OpenAPI 最新候選為 `quarterly-openapi-20261019T010111865027Z-19cecc8bee1f483493329969f441c91b`（2026-10-19 UTC 擷取），位於 `output/mops_quarterly_openapi_research/`。終端狀態為 `completed_with_review_items`；唯讀 terminal readback 驗證 26 份 request receipt、3,962 筆數值原始列與 3,954 筆 preview 列。24 個 endpoint 中，16 個為 `observed_row_array`、6 個為 `key_review_required`、2 個為 `schema_review_required`；8 筆待審列未進 preview。16 個可解析 endpoint 的報表期別均為 2026-Q2。preview 的欄位空值計數合計 31,001（欄位值缺漏數，不是公司列數）；這是候選觀測，不代表正式品質清除或全市場 coverage。

該 run 將 `available_at` 留空、`formal_pit_eligible=false`、`issuer_coverage_complete=false`；endpoint 的 `Date`／`出表日期` 不被視為逐列公告時間。官方 OpenAPI catalog 與 Open Data 季報頁提供路由、欄位與季度期別資訊，但不足以確認一般金額單位、合併／個別報表 basis、逐列首次可得時間或修訂版本歷史。相關證據與限制見[季度 OpenAPI 擷取 QA](SCHEDULER_QUARTERLY_OPENAPI_RESEARCH_CAPTURE_20261001.md)及[來源採用與季度目錄 QA](FUNDAMENTAL_SOURCE_ACCEPTANCE_AND_QUARTERLY_CATALOG_20261001.md)；官方來源包括 [TWSE OpenAPI catalog](https://openapi.twse.com.tw/v1/swagger.json)、[TPEx OpenAPI catalog](https://www.tpex.org.tw/openapi/swagger.json)、[TWSE 季報資料集 94831](https://data.gov.tw/dataset/94831)與[TPEx 季報資料集 91967](https://data.gov.tw/dataset/91967)。因此該批資料仍為隔離研究候選，沒有正式 DB 寫入、source acceptance、Gate credit 或 ML 資格變更。

### 2026-10-26 F22 與富邦 API 來源可用性盤點

為確認能否補到正式月營收公告日，查核 [MOPS 官方公告快易查](https://mopsov.twse.com.tw/mops/web/ezsearch)：頁面列有 F22「月營業收入」，並標示資料區間自民國 102 年起；這個頁面資訊表示歷史範圍可能涵蓋正式資料庫 2014-04 起的缺公告日月份，但尚未證實其查詢 API 回應如何標示公司、月別與時間，也未建立可用候選。既有 `mops_ezsearch_statement_availability` adapter 只接受季度財報 F26–F29。依上方「來源授權邊界」，EZSearch 自動擷取授權未被證實，不得以這項功能列表擴大自動採集。

本次僅作一次無登入、單一公司（2330）、單一日期的 F22 查詢探測；本機 DNS 無法解析 `mopsov.twse.com.tw`，HTTP request 未建立，沒有 response body、receipt 或資料候選。沒有因此建立正式公告日期 mapping。

<a id="mops-f22-2330-2026-05-08-single-day-retry"></a>

### 2026-10-26 F22／2330 單日公告查詢重試

2026-10-26 重新限縮到 2330／F22／2026-05-08 的單日唯讀查詢（POST `ezsearch_query`，最多 8 秒、回應上限 8 MiB，無登入）。請求仍在 DNS 階段失敗，沒有 HTTP status、response body、公告列或正式候選；因此這次也沒有重算／解除。Bounded Job 使用 8 GiB／12 process／kill-on-close，exit 2 表示單筆 probe 未取得資料，Job active processes 0、handles closed、無殘留程序。receipt SHA-256 `c1c73cee4925651e2e5110b6edf36770c0929d16ac31bd22264e1809bf215742`，stdout SHA-256 `bd2e83fcfc6f20b038b5c3caf588a89d5e43fcd6aba0c17e815b29bdaA373e3c`，收據位於隔離 visualization scratch `owned-validation/f22-2330-20260508-20261026/`。瀏覽器可開啟 EZSearch 首頁只證明查詢表單可顯示，沒有提交後的 F22 結果，不作公告或版本證據。

#### 官方開放資料替代來源核對

另核對 TWSE 在政府資料開放平台的[上市公司每月營業收入彙總表（dataset 18420）](https://data.gov.tw/dataset/18420)與[公開發行公司每月營業收入 OpenAPI](https://openapi.twse.com.tw/)。這兩個官方路徑可提供月營收彙總資料；dataset 18420 標示政府資料開放授權條款第 1 版，欄位包含「出表日期」、「資料年月」、「公司代號」及營收數值，但未提供逐公司 F22 公告事件及其原始公告時分。依既有月營收契約及靜態出表日判讀，不能把 dataset 的「出表日期」推定為每家公司的公告時間；它可供數值／當期彙總交叉核對，不能解除 `announced_date` 缺漏。F22 逐筆事件證據目前仍無候選，正式月營收公告日解除 **0 列**。

另查核[富邦歷史 K 線文件](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/historical/candles/)：其市場行情 API 文件列出上市櫃日線最遠可回溯至 2010 年，單次查詢小於一年。它可能提供缺漏日的行情候選，但不是 MOPS 公告時間、公司財報月份或 filing version 的證據。工作區安裝 `fubon-neo` **2.2.8**；不帶任何憑證初始化 `FubonSDK()` 時收到 `ValueError: No such host is known (os error 11001)`，無登入、無歷史 candles endpoint 回應。當時的 2330／2026-10-23 查詢尚未送出，且自動審查曾拒絕讀取 Windows Credential Manager 並登入券商 API。此段記錄的是初次試查前狀態；後續依 Owner 要求完成的兩筆行情查詢見下節，該節為較新結果。

結論：F22 與富邦文件各自提供候選路徑；F22 仍受 EZSearch 自動採集授權與 DNS 限制。富邦歷史 K 線後續已完成單筆試查，但沒有解除正式資料；2.4.0 盤後籌碼端點則尚未實測。正式資料、Gate／PIT／ML 資格不變。

### 2026-10-26 富邦唯讀歷史 K 線單筆試查

依 Owner 要求，只在程式外用既有唯讀行情憑證做兩筆歷史 K 線查詢；沒有讀取或呼叫帳戶、持倉、委託或交易 API，也沒有把券商 API 接入 Baldr。正式 DB、daily CSV、Gate 與 ML 均未寫入或改變。

- 目標查詢 2330／2026-10-23／日 K：API 回 **HTTP 404 Resource Not Found**，沒有行情 payload。既有[TWSE 10/23 單股重核](BALDR_LIVE_MARKET_FRESHNESS_RECHECK_20261024.md#2026-10-26-twse-1023-單股來源重核)也記錄 2330 查詢無資料、月成交頁最新列為 10/22；兩個來源都沒有提供 10/23 行情，尚無證據把它判成可補的交易日缺列。錯誤原始 response body 未留存。
- 控制查詢 2330／2026-10-22／日 K：成功取得一列，`open=2435`、`high=2435`、`low=2385`、`close=2385`、`volume=29,796,590`、`turnover=71,536,783,195`、`change=-35`。富邦文件說明一般上市櫃日 K 的 volume 單位是股，turnover 單位是元；此控制列只證明 API 對該日期有回應，未與正式 DB 或 TWSE 逐欄對帳。
- 隔離候選檔：`C:\Users\archi\.codex\visualizations\2026\10\23\01a16afa-5b3f-7692-a5db-8881433773e9\fubon_2330_20261022_control.json`；canonical payload SHA-256 `1a7718812a6aa5612738ebf03511662300247dfff1d06259edc361226a432a99`。10/23 404 沒有被改造成資料列，也沒有保存為原始 response artifact。
- Fubon 歷史行情 endpoint 因 10/22 控制查詢成功而確認可連線；對 10/23 查詢回 404，正式解除筆數 **0**。後續核對到官方 TWSE 臨時休市公告及已驗證 calendar cache：2026-10-23 因薔琵颱風休市，故這不是應有行情列的交易日缺值，富邦 404 不構成資料源缺漏或可補資料。10/22 控制列仍未與正式 DB／TWSE 逐欄對帳。富邦行情可作 OHLCV／turnover 候選來源，不能填月營收或季報 `announced_date`、公告時間、申報版本、PIT 或授權證據；上述 fundamental 缺口與 Gate／ML 資格不變。休市證據見[TWSE 臨時休市公告與資料日重判](BALDR_PROGRAM_READINESS_LIVE_UI_20261025.md#2026-10-25-twse-臨時休市公告接線與資料日重判)。

### 2026-10-26 富邦 2.4.0 盤後籌碼端點能力盤點（未實測）

補查富邦[三大法人買賣超](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/ownership/institutional-trades/)、[集保戶股權分散](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/ownership/tdcc-distribution/)及[董監持股](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/ownership/director-holdings/)官方 API 文件：這些端點分別提供個股日法人買賣、每週（早期每月）集保級距分布、每月董監持股；文件列出的歷史起點分別為 2013 年、2013-07、2017-01，資料來源為 TWSE／TPEx、TDCC 或 MOPS 公開資訊整理。它們不是月營收或財報數值 API。**這些也不是 Baldr 的新 transport 缺口**：repo 已有 TWSE T86／TPEx 三大法人及 TDCC CSV／OpenAPI 路由，另有正式來源 parser／candidate capture（[`p0_source_acquisition_routes.py`](../../data_module/p0_source_acquisition_routes.py)、[`capture_tdcc_shareholding_candidate.py`](../../scripts/capture_tdcc_shareholding_candidate.py)）。Gate blocker 在 available-date／PIT provenance、license／用途、coverage 與 source acceptance，不是沒有下載端點。富邦文件標註上述盤後籌碼方法自 SDK **2.4.0** 起提供；本工作區版本為 **2.2.8**，套件原始檔內沒有這三個方法；官方範例要求登入取得行情權限，故本輪沒有為重複來源升級／登入。

這次沒有升級套件、讀取券商憑證或登入呼叫新端點，遵守 Owner 指定產品不連真實券商帳戶的邊界；因此這只是文件能力盤點，未取得任何新 response／候選列，正式解除仍為 **0 列**。即使未來取得回應，法人 `date` 是交易日、TDCC `date` 是公布基準日、董監 `date` 是資料年月，文件沒有逐列首次公告 timestamp；因此仍須另外核對捕獲／可得時間與正式欄位契約，不能直接消除歷史 PIT、Gate 或 ML blocker。既有 2330／10-23 candles 404 與 10-22 控制查詢結果維持前節記錄。

### 2026-10-27 富邦唯讀行情連線重試

依 Owner 要求，以既有隔離的 `scripts/test_fubon_readonly_marketdata.py` 執行一次 bounded probe。使用專供行情讀取的 API Key／憑證登入，僅呼叫 OTC quote snapshot；連線成功並收到 `dict` response。探測程式只記錄 response type，未保存或檢查 payload 列數／欄位，因此這是 transport 成功證據，不是資料內容完整性或正式來源接受證據。未呼叫帳戶、持倉、委託或交易 API；未升級 SDK、寫正式 DB、回填行情或改 Gate／PIT／ML 資格。執行 receipt SHA-256：`E1DD1B719E406869BC7700CA5A525A35E5370E98AA19BD00FF7C4D85BAA5810F`（本機 owned-validation receipt；原始憑證未寫入輸出）。

富邦官方行情文件列有歷史 K 線、公司行動及盤後籌碼 API，但沒有 MOPS F22 月營收公告事件、F26–F29 季報 filing identity 或報表版本橋。此前已成功的 2330／2026-10-22 歷史 K 線仍只屬未與正式 DB／TWSE 逐欄核對的行情候選；2026-10-23 404 對應官方休市，不是缺列。此連線重試沒有新增可套用到缺值的行情列，正式缺口解除仍 **0 列**；19 筆 Forward 的公司行動／交易限制 source warnings、13 筆待收盤項目，以及 MOPS 公告／版本缺口均未改變。

### 2026-10-27 富邦公司行動對 Forward 19 筆 warning 的唯讀候選比對

依 Owner 要求，使用現有唯讀行情憑證呼叫富邦 market-data API，僅取 2330 當前 ticker／quote 及 2026-08-01 至 2026-10-26 的 dividends、capital-changes 候選；未呼叫帳戶、持倉、委託或交易端點。隔離投影共有 703 observations，其中 702 筆公司行動列、1 筆 2330 漲停狀態觀測；另有 1 列公司行動因必要日期欄不合投影契約而拒收。投影會保留逐列 payload hash，但不保留完整 API response bytes；診斷仍標示 `research_only_not_official_announcement` 及沒有完整交付指標。

以正式 `latest_status.json` 的 run `20261026T175624162476Z` 所列精確 19 個 event IDs，唯讀讀取各事件股票、Forward window-20 的 event/outcome 價格日期及警告，再按股票代碼與 `(event_price_date, outcome_price_date]` 比對富邦公司行動候選。**19 筆均無代碼及日期區間同時命中的候選，來源警告解除 0 筆。** 無命中不能證明歷史期間沒有事件；富邦 intraday ticker 是當前狀態，沒有足以回建歷史交易限制有效期間的端點。19 筆仍為 `ready`／`degraded`，每筆保留企業行動與交易限制兩項來源警告，共 38 項；未改正式 DB、Forward 結果、Gate／PIT／ML 資格。

隔離輸出 `owned-validation/fubon-outcome-gap-probe-20261027/candidate.json` SHA-256 `325407DC68EFBF2CFBAB803E3D69A933A36FBD957895CD1C5EFD416342E3D3EC`；exact-19 比對 `exact19_match_audit.json` SHA-256 `D6503D86C06213FEB2D975B296A037C2C441223F8D9A539AEBC4A5ABE3C2205B`。官方端點範圍見[富邦除權息](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/corporate-actions/dividends/)、[資本變動](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/corporate-actions/captital-changes/)及[個股即時 ticker](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/intraday/ticker/)；上述候選沒有公告／首次可得時間或足以接受為完整歷史事件來源的證據。

### 2026-10-26 EZSearch 季報事件候選與數值重播限制

重新讀回 2026-10-26 的 2330／2026-Q2 EZSearch F26–F28 原始回應，三份 HTTP response hash 均與 capture evidence 一致：F26 `257663262d452f05dc8b27d446b770cee12abae6b0e388c1e01d7b56272788b7`、F27 `c11f94270d2a19a3a55e2155918f46899724bf04b0fe5e69f8441a0eea844785`、F28 `1b74777fe725a09cf2669822fb98373f9725fe3d85d6a91d8375e13921e6fd20`；per-company evidence SHA-256 `9c7356686c3c298833aefdb953a07b4fbb6963641be03cb57683363554648f1b`。F27 列指向同公司、同期間的官方 `ajax_t164sb04` detail URL，公告 timestamp 為 `2026-08-14T13:46:30+08:00`。原 7/31–8/29 查詢三項各回 **1,000 列**，因此仍不能由該批次宣稱搜尋範圍完整或唯一。後續把查詢縮至 8/14 單日重抓，擷取器在 TEMP 產生的 manifest `raw_files` 為空，沒有保存到任何 response body；唯一性與未截斷仍未驗證。受控 Job 收據 SHA-256：`f9191fe2e72b7bdab84989248ff31d79c570e7b5cd0acfebb7aecb185342e285`。

以 broad-window EZSearch evidence 搭配 r8 保存的 MOPS T164／XBRL raw 重播，官方 candidate builder 的證據驗證通過並產生 172 列隔離候選；輸出位於本機 visualization 工作區 `mops_2330_q2_ezsearch_candidates_20261026/mops-ezsearch-2330-q2-v2-20261026/`，candidate SHA-256 `7d9627b11f091ab554c1806fdd67de6236943dbad72d33c95a4869f1b1710e46`、run manifest SHA-256 `c6988d829331c1aacc16f7231876404ecaeee676e6b444987edd38debedaf8cf`，Job receipt SHA-256 `d315f2bddab050e38527441afea5e21fcb073f0767c922b446d5813c633e5be5`。與 r8 原候選對照，172 列的整數值、單位、scale 及數值來源列 hash 全相同；但 172 列的 candidate `content_hash` 全部改變，其中 45 列 `xbrl_reported_value` 符號改變，source version 從 `...t57sb01...v2` 變為 `...ezsearch...v3`，`numeric_available_at` 也從 2026-09-07 重設成 2026-10-26。故這份重播候選不能當作只補公告時間的回填，也不能把新的 parser/version 當成既有數值版本。

另一個唯讀核對找到原 candidate 所引用的 canonical manifest／dataset，hash 均符合 batch manifest：manifest `0a9f0a4890b04ff573cf264346e98790065e955a3437c2be7076743870ddb726`、dataset `6afe51a64abc50626cfd411b84e57d8637dec9a50a35985d2724413764ab9777`；該 dataset 自身標記 `research_only_degraded`、`formal_oos_allowed=false`、`zero_formal_write=true`，只作 lineage 錨定，不代表財報版本證據。F22／2330／2026-06（查詢窗 7/1–7/31）的單次無登入探測則在 DNS 階段失敗，沒有 response body 或 F22 evidence；Job receipt SHA-256 `e2db57e255c961fc2b36e347d2b59d2a0290beafa00346fa9077b4da22c71300`。

目前只能確認 MOPS 公告事件與 r8 數值候選有相同自然鍵及 detail endpoint；尚缺未截斷的事件查詢原件，以及公告 filing bytes／唯一版本識別碼到 r8 數值列的內容橋。季報正式表的 2026-Q2 目標仍為 0 列，月營收逐公司／月份 F22 事件仍無候選；本輪未寫正式 DB、未重算或解除列數 **0**，Gate／PIT／ML 資格不變。下一步先取得成功的窄窗 F26–F28 原件，再以同一 filing 的原始 bytes 或可核驗版本識別，逐列比對 numeric source version；未完成前維持 candidate-only。

### 2026-10-26 T57 清單 custody 更正與 PDF 身分探測

更正前述「T57 listing 原始 response custody 不完整」的概括描述：r8 原始候選其實已封存 2026-09-07 的官方 T57 清單 response，路徑 `output/v4_data_recovery_2026-09-07/quarterly/v4-quarterly-statement-2026q2-twse-2330-r8/raw/mops_t57sb01_2330_115.html`，5,058 bytes，SHA-256 `dc8d533ea747f62164aa452d4009cfe1477783145ec2db63d38672b7b8e77daa`，且與 r8 `run-manifest.json` 引用 hash 相符。清單原件列出 2330／民國 115 年第二季／IFRSs 合併、`202602_2330_AI1.pdf`、9,323,383 bytes、上傳 `115/08/14 13:59:44`、更正狀態「無」。因此 listing 原件 custody 完整；先前 10/25 再擷取失敗只表示沒有第二份較新 listing response，不會抹除 r8 原件。

為補上 listing 到 PDF bytes 的精確橋，於 2026-10-26 14:03:57 UTC 按原表單 `step=9`、`kind=A`、`co_id=2330`、`filename=202602_2330_AI1.pdf` 對官方 T57 endpoint 發出一次無登入、唯讀、無 redirect 的單檔 POST，response 上限 11,000,000 bytes。請求在 DNS 階段失敗（`doc.twse.com.tw` WinError 11001），故沒有 response body／PDF hash。受控 Windows Job exit 0、8 GiB／12 process 限制讀回通過、剩餘 PID 0、無強制清理；Job receipt SHA-256 `26780cbfe12aace1b3270ebc447ecf1ece7aeb07d89c0fd3dcc7361fdcacd22b`。此狀態更新 receipt 位於隔離 visualization scratch，正式資料未動。

scratch 中候選 PDF 仍為 9,323,383 bytes、SHA-256 `a9c56c17cba6ebd9aaaa0579c1e73eea53a14623e62916bbf26a1080107b78a3`；檔名／大小與 r8 T57 清單一致，但 DNS 失敗使官方 bytes 比對未完成。39 個官方財報數值核對仍僅證明內容交叉比對結果，不足以證明 PDF byte identity 或唯一對應三個 current snapshot source versions。正式 Q2 statement target 仍 0 列，正式品質解除 **0**，未寫 DB、未重算，Gate／PIT／ML 資格不變。安全下一步是當官方 T57 DNS 可用時重試這一個精確 listing row 的單檔下載並比對 SHA；若相符，再核完 item／basis／source-version 唯一橋，不擴成批次回填。

### 2026-10-26 T57 單檔下載 sandbox 外重試

為排除 sandbox 網路限制，Root 又在有界 Windows Job 中對同一官方 T57 `step=9` 表單、同一檔名與相同上限做一次 sandbox 外無登入唯讀 POST；請求仍在 DNS 階段失敗（`doc.twse.com.tw` WinError 11001），沒有 response body 或 PDF hash。Job receipt SHA-256 `4cff2ad51d63265a98d78c6bf4060109ce005587a7329ff9b1fb213d43122874`；exit 0、剩餘 PID 0，kill-on-close／8 GiB／12 程序限制讀回成功，無強制清理。正式資料及 r8 原件不變；PDF bytes identity、唯一數值版本橋與正式資料品質解除仍未完成，維持 **0 列**。此後不再盲目重試相同 DNS 請求；等官方主機解析恢復或可用的官方 bytes 路徑再續。

### 2026-10-27 台積電官方 IR PDF 與 T57 候選 bytes 比對

沿用同一 2330／2026-Q2 精確文件，改從[台積電投資人關係官方財報 PDF](https://investor.tsmc.com/sites/ir/financial-report/2026/TSMC%202026Q2%20Consolidated%20Financial%20Statements_C.pdf)唯讀 GET；HTTP 200、`application/pdf`、9,323,383 bytes。隔離保存後 readback SHA-256 `a9c56c17cba6ebd9aaaa0579c1e73eea53a14623e62916bbf26a1080107b78a3`，與既有 `202602_2330_AI1.pdf` 候選 bytes **完全相同**；T57 官方清單原件列出的檔名與大小亦一致。這為候選文件提供了官方 issuer bytes 的來源佐證，但沒有把候選 JSON 的 `document_bytes_verification` 改成已直接下載 T57，也不代表 172 筆 T164 數值已與該 PDF 完成逐列版本橋。

正式 Q2 `fundamental_statement_items` 仍為 0 列；`fundamental_current_observations` 有 161 列、11 個 source versions，無法唯一認領 172 列 research candidate。公告 timestamp 雖已由 MOPS 事件核對，仍須完成數值內容／版本唯一性及來源接受證據；正式資料寫入與品質解除 **0 列**，Gate／PIT／ML 不變。隔離 PDF 與 manifest 位於 `owned-validation/issuer-q2-pdf-version-check-20261027/`；manifest SHA-256 `DF0D8A15D6E68581FF74ECE91F016E347EF05A78E92BF576219A6B259F7C6B3B`，bounded receipt SHA-256 `219384F1EE81D67CD37BFB0297CDDA21D67DB7ACC22BE362FBCCB4F43B46CD2D`；Job exit 0、8 GiB／12-process／kill-on-close 限制讀回、程序歸零且 handles 關閉。粗略 PDF text label／數字掃描未能建立完整列級 mapping，summary SHA-256 `E5D352744DFF58285DF105E8A96B261548073967794203E7417B020AA6878869`，故不作為版本比對或回填依據。

<a id="2026-10-26-q2-formal-observation-version-crosswalk"></a>

### 2026-10-26 Q2 正式觀察列直接版本鍵比對

對正式 `fundamental_current_observations` 以 `mode=ro`／`query_only=ON` 重做直接鍵比對：2330／2026-Q2 有 161 列、11 個 source versions；對 172 列 T164 候選逐版本比較後，**11 個版本的 exact `item_code` overlap 均為 0**，exact item-name／value／unit match 亦均為 0。正式列 basis 混有 unknown、period-end 與 year-to-date-cumulative；不能用同公司／期間或裸數值相似性挑一個版本。這只排除直接鍵相等，並未判定不同碼名之間是否存在可審核語義映射；建立 mapping 仍須逐列保存別名、單位、period basis 與 PDF/XBRL lineage 證據。唯讀 audit bounded receipt SHA-256 `8f785c6d5bcb3c71c2f08e170ca11cd4a8937b1c1be21a79643a2d61d0caa413`，exit 0、8 GiB／12-process／kill-on-close 限制讀回、正式 DB 未寫入、Job 自然歸零。正式來源版本橋、quality release、Gate 3／PIT／ML credit 仍為 0。

<a id="monthly-2330-2026-04-readonly-audit"></a>

### 2026-10-26 2330／2026-04 正式月營收列唯讀核對

用正式 DB `mode=ro`、`PRAGMA query_only=1` 僅查 `stock_code=2330`、`period=2026-04` 的身份與可用日期欄位（未讀營收數值）：唯一一列為 `source=mops.monthly_revenue_static_snapshot`、`source_version=mops-static-snapshot-monthly-revenue-2026-06-16`、`as_of_date=2026-04-30`、`announced_date=NULL`、`available_date=2026-06-17`、`quality=degraded`。這確認了最窄候選列及其精確數值來源版本，未寫正式 DB。

台積電官方[2026 年 4 月營收報告](https://pr.tsmc.com/chinese/news/3305)及[營運報告行事曆](https://investor.tsmc.com/chinese/financial-calendar)均支持報告於 2026-05-08 發布；issuer release 只提供日期，沒有本次核到的 MOPS 公告時分與原始公告 response。因 Owner 授權指定使用 MOPS 顯示的公告日期／時間，不能以 issuer 頁面或當前靜態快照日期假作 MOPS event timestamp，也不能只憑相同公司與月份將事件綁至 2026-06-16 數值版。正式公告 mapping、品質重算及解除仍 **0 列**；該列目前是精確追查候選，不是已解缺口。

唯讀查核輸出 SHA-256 `ad5d1c62176c1c7ffc5e0b51db7312bf7d8bf2c2096fde3aa16475fc99b14847`；bounded Job receipt SHA-256 `d7176288abc69805f5489694382c3d5a337dc1d2d76a04aec756f47d44e74ae3`，exit 0、8 GiB／12-process／kill-on-close 限制讀回、Job 自然歸零及 handles 關閉。輸出保留於 visualization scratch `owned-validation/monthly-2330-202604-audit/`。

<a id="2026-10-27-fubon-historical-candles-for-weekly-ohlc-gaps"></a>

### 2026-10-27 富邦歷史 K 線對週報 OHLC 缺值做精確候選比對

針對 Gate 2 週 collection `ewc_58409a20689d74be` 已經同日 TWSE custody 原件核實為 `--` 的 16 筆 OHLC 缺值，使用行情唯讀 API 逐股票查詢 2026-10-19 至 2026-10-22 日 K，共 11 檔、11 次歷史行情請求。富邦回傳 28 根 K 線；與 16 個缺值 row 的股票代碼及日期做精確比對後 **0/16 命中**。1538 在該區間沒有 K 線；其餘回應日期也未對上各自缺值日。故本次沒有可供替代核對的候選行情，官方 `--` 仍是已核實的來源事實，正式 OHLC、degraded 狀態、週 collection 與 Gate credit 均未變，解除 **0 列**。

此 probe 僅使用既有行情唯讀 API 身分及歷史 K 線端點，未呼叫帳務、持倉、委託或交易 API，未寫正式 DB／CSV／sidecar。候選摘要位於隔離 visualization scratch `owned-validation/fubon-weekly-ohcl-probe-20261026/candidate.json`，SHA-256 `6B577868570210899725EC8E576E6F1E703CE32FCC6C7E90D1D467432F8DF0C6`；bounded Job receipt SHA-256 `273D3BB4B6CBDBE2B1DC709D400C1E3E3A8BA7609B9414C24A87B40E87FFDEF9`，exit 0、8 GiB／12-process／kill-on-close 限制讀回、Job 自然歸零及 handles 關閉。回應 hash 是 SDK 正規化物件的 canonical JSON hash，不是原始 HTTP bytes；本候選僅用來記錄精確查詢與結果，沒有任何正式資料套用。

### 2026-10-26 2330／2026-Q2 MOPS 公告時間與 T57 季報候選接線

修正 `build_mops_quarterly_pit_artifact.py` 將 T57 上傳時間誤寫成公告時間的問題。builder 現在必須提供同公司、同期間的 MOPS F26–F29 公告 artifact，確認匹配事件時間一致後，才會輸出；`announcement_date` 保留 MOPS 公告 timestamp，`available_date`／`t57_upload_at` 保留 T57 文件上傳 timestamp。另支援由 source manifest 補入存檔 HTML 未嵌入的 T57 查詢 URL，並按主 PDF 檔名選取多季頁面中的唯一列。輸出明確標示本機 PDF bytes 尚未驗證，不代表已核准來源版本。

使用既有 2330／2026-Q2 T57 清單與 MOPS availability artifact 產生隔離候選：公告時間 `2026-08-14T13:46:30+08:00`、T57 上傳／可得時間 `2026-08-14T13:59:44+08:00`，候選列 1 筆。schema validator 通過；P0 candidate audit 將此列列為 `observed_candidate`，剩餘 blocker 為 `research_only_not_source_accepted`／license、Owner written acceptance 與正式升格。PDF bytes 狀態仍 `unverified`，既有多個數值來源版本歧義及單位／口徑等缺項也未解除；正式 DB 寫入、品質解除、Gate 3 與 ML credit 均為 0。

候選 artifact SHA-256 `E33F9B489259AF8701ED21BB9D49E2AAAA7AC1A9CEAAE276B40B8CC4CCA7BDCC`；normalized validator output SHA-256 `16C88F4F9F118BEDA8CC81EDEB772A6D5D1FEDC4C870E2B8A463A886688177C7`；P0 audit SHA-256 `55A622770B0E345139BB464FEDAEFCC482C3DF92CBCCBFCAB046DD8FF11A3BA6`。產物在隔離 visualization scratch `gate3-mops-q2-candidate-verified/` 與 `gate3-mops-q2-p0-audit/`。builder／validator tests 9 passed；三個 bounded Jobs 均讀回 8 GiB／12-process／kill-on-close 限制，Job 自然歸零且 handles 關閉。這只確認候選欄位與 artifact schema 可用，未確認 PDF 官方 bytes 或數值來源 version bridge。

同日再建立 candidate-only numeric bridge：F26／F27／F28 分別接到 r8 保存的 T164 balance sheet／income statement／cash flow，逐一重驗 run-manifest artifact SHA、5 個 raw response SHA、T57 availability row SHA、MOPS event hash、公司／季別／期末日及 endpoint。唯一 r8 numeric candidate version `mops-t164-consolidated-statements-with-t57sb01-xbrl-row-codes.v2` 共 172 列（57／37／78），每列保留原 numeric source row SHA；衍生副本將 `announcement_date`／`publication_timestamp`／event timestamp 改用 MOPS `2026-08-14T13:46:30+08:00`，`numeric_available_at` 與 `available_date` 保持原捕獲時間語義。P0 audit 讀回 172／172 candidate rows，`timestamp_evidence=official_mops_announcement_timestamp`，仍為 `observed_candidate` 且 blocker `research_only_not_source_accepted`。T57 PDF bytes 未驗證，PDF 與 T164 數值是否同一報表版本、原始公告時的數值 response body、正式 observations 的三個 source_version 分組均未解；正式 DB 寫入／品質解除／Gate 3／ML credit 仍 0。

bridge SHA-256 `BA553522C514FE5049414B4A94A05CF60D84650C9CCF09DC44D5883C309A4629`；linked candidate SHA-256 `BAB76DFA071973209D0D99D2713165287D63A9426B3D18DA209392DAAD948699`；重新 validator 後的 P0 audit SHA-256 `20878DC7B173D53AED135657C89D92F7AB11982011B45CE2C3587A2AAC788165`。輸出位於隔離 scratch `gate3-event-numeric-bridge-final/` 與 `gate3-event-numeric-bridge-final-audit/`。bridge、原季度 builder、artifact validator 及 P0 audit 聚焦 **40 passed**；原始 r8 run 與正式 DB 未改動。

### 2026-10-26 富邦唯讀 API live probe：即時候選可取、既有缺口未解除

使用既有唯讀憑證，對 2330、1538、2881 取得 intraday ticker／quote，並查詢 2026-10-01 至 2026-10-26 公司行動。bounded Job exit 0，8 GiB／12-process／kill-on-close 限制讀回，Job 歸零且 handles 關閉。候選投影共 135 列：公司行動 133 列、`microstructure.limit_lock` 2 列（2330、2881）；沒有 disposition、分盤或停牌觀測。兩筆 quote 的 ticker `observation_date` 都是 2026-10-22，比 2026-10-26 capture 早 4 個日曆日，不能當作當日即時狀態。公司行動列沒有 `action_type`／公告時間，另有 1 列因欄位不合 contract 被拒；diagnostics 同時指出富邦沒有 documented full-delivery indicator，部分 quote 不足以產生 limit-lock。

所有候選均標為 `quality=degraded`、`availability_evidence_kind=first_observed_only`、`publication_at=null`、`downstream_eligibility=none`。因此這次確認富邦端點確能回傳研究候選，但沒有任何候選可以當作官方發布／歷史 PIT 證據；週報 16 筆 OHLC 缺值仍為先前精確比對 0/16，Forward 19 筆歷史事件警告仍為先前精確比對 0/19。MOPS 月營收公告時間、季報 PDF／T164 版本一致性、正式 source acceptance 與 Gate／ML 資格也不屬於這些 API 回應可解除的問題。正式資料解除 **0 列**，未寫正式 DB／CSV／sidecar，沒有提升 Gate 或 ML credit。

隔離候選 JSON SHA-256 `E144E0229997D59E068655A40B619168FF0DA89D0E921BAD1DCEF51C8D086539`；bounded Job receipt SHA-256 `C6D211896E836281A778D6FDCE7238D76E4D82249E69A37E78275E63A954B0E5`。輸出位於 visualization scratch `fubon-gap-probe-20261026-elevated/`；回應只保存正規化 candidate，不是原始 HTTP bytes，亦不構成 source acceptance。

<a id="2026-10-27-forward-official-market-event-source-audit"></a>

### 2026-10-27 Forward 企業行動／交易限制官方來源查核

依正式 `latest_status.json` 的 run `20261026T175624162476Z` 唯讀對回 19 個成熟 event/outcome：2026-09-18 的 7 檔（1103、1436、1437、1438、1529、1560、1569；目標行情日 10-21），以及 2026-09-21 的 12 檔（1314、1338、1528、1529、1560、1568、1569、1598、1611、1617、1709、1721；目標行情日 10-22）。19/19 outcome 均為 `ready`，但仍各有 `corporate_action_source_not_ingested` 與 `trading_restriction_source_not_ingested`，共 38 個來源警告。

現有官方 immutable sidecar 的涵蓋止於目標區間之前：manifest 觀測日 2026-09-14；TWSE TWT49U 最晚 09-14、TWTAUU 最晚 09-07、TWSE 暫停／復牌最晚 08-14、TPEx 暫停／復牌最晚 08-03。因此不能用這批 sidecar 證明 09-18 至 10-22 期間沒有企業行動或交易限制。先前富邦公司行動候選與 19 筆 event 的代碼／日期窗精確比對為 0/19；無命中不代表期間無事件，且候選沒有足以供下游使用的公告時間或完整類型。

官方可查路徑包括[TWSE OpenAPI](https://openapi.twse.com.tw/)（含 `TWTAWU` 暫停交易、`TWT85U` 變更交易、`TWT48U_ALL` 除權息預告）及[TPEx OpenAPI](https://www.tpex.org.tw/openapi/)；不過本批候選為上市股票，TPEx 資料不能代替 TWSE。對 TWSE 的 `TWTAWU`、`TWT85U`、`TWT48U_ALL` 以 2026-09-18、09-21、10-21、10-22 做 12 次唯讀日期查詢，全部在 DNS `getaddrinfo failed` 階段終止，沒有 HTTP response，也沒有可計算的命中數。故匹配狀態是**未知**，不是 0 命中；正式資料與現有 sidecar 未變。

TWSE 官方歷史 TWT85U 另有自 2017-08-11 起的每日檔，但資料商店標示內部使用 NT$500/月並限制僅供訂購者內部使用，須先核清實際用途／授權；本次沒有購買或訂閱。[TWSE TWT85U 資料商店說明](https://eshop.twse.com.tw/zh/product/detail/036982f02fbb4d1a805024d5e72d7e17)。解除警告仍須取得可用且授權明確、涵蓋完整期間的官方來源，逐一核對股票與有效日期；本次新增候選 0、來源警告解除 0、正式 DB 寫入 0、Gate／PIT／ML 資格不變。探查收據位於隔離 visualization scratch `owned-validation/restriction-source-audit-20261027/`，有界 Job 自然歸零、8 GiB／12-process 限制讀回且 handles 關閉。

### 2026-10-26 Recommendation 兩筆 score missing 追查與指標重算邊界

讀回同日 200 筆推薦 screening cohort 後，`1516` 與 `1541` 是僅有的 2 筆 `quality=missing`、`stage=strategy_evaluation`、`reason=total_score_missing_or_nonfinite`；另外 194 筆 Why Not 為流動性政策排除或策略無訊號，不能當成缺資料。策略快照啟用 RSI、MACD、ADX 與 MA5/10/20/60。

修正 `decision_module.indicator_reuse` 的重用判定：一般推薦只有在每個預設指標欄位的最新列都存在且為有限數值時才重用；若最新列缺值，保持計算器啟用，讓其依輸入 OHLC 重算。`causal-score-input.v1` 保留原有未知值政策，不因後續資料是否出現而選擇重用。新增尾列 NaN 與 Infinity 的回歸案例；`tests/test_indicator_reuse.py` 為 11 passed，兩個變更 Python 檔 `py_compile` 通過。此修補不填值，也不會把重算後仍缺的指標改成中性分數。

唯讀、記憶體內重播同一策略參數與截至 2026-10-22 的行情後，`1516` 最近一列為 2026-10-14，因 TWSE 公告舊股交易於 2026-10-15 至 2026-10-23 停止、2026-10-27 新股恢復交易，故 10/22 無行情是停牌期間預期結果；參見 [TWSE 停止舊股交易公告](https://www.twse.com.tw/en/announcement/announcement/list.html) 及 [減資參考價／恢復交易日期](https://www.twse.com.tw/en/announcement/reduction/twtauu.html)。其截至 10/14 的 60 列窗口只有 59 列 OHLC 完整，最近連續有效段 38 列；當時仍不能算 MA60，不應補造停牌日價格。

`1541` 於 2026-07-28 至 10-22 的 60 列輸入有 2 列全 OHLC 缺值（9/16、9/24），最近連續有效段只有 17 列。重算仍得到 MA5、MA10、RSI，但 MA20、MA60、MACD、ADX 仍為空，因此總分仍缺。修補後的 read-only 診斷未寫正式 DB／推薦紀錄，兩筆缺分實際解除仍為 **0**。後續逐日來源追查與富邦歷史日線結果見下節。

#### 2026-10-27 富邦歷史 K 線精確日期重查

依富邦官方 Historical Candles 文件定義的 `from`／`to` 參數，重查 1541 的 2026-09-15 至 09-17 日 K：回傳 2 根（09-15、09-17），仍無 09-16。第一次探測使用 SDK 不識別的 `from_date`／`to_date`，API 回傳預設近期區間，該回應已作廢、不納入缺值判定；修正參數後才得到上述精確範圍結果。更正後候選摘要 SHA-256 `719D09A892434AD13F643204505C6BB0D45FB8DA5C40B199772BC8CB96169A22`；payload canonical SHA-256 `23315ada5739de60ee278fdfa5ab60d3e77660aa52e4997e239b9c2a38305dce`；bounded receipt 位於 `owned-validation/fubon-gap-recheck-20261027/job-corrected/receipt.json`，exit 0、8 GiB／12-process／kill-on-close 限制讀回、Job 歸零且 handles 關閉。這次未讀帳戶／持倉／委託、未呼叫交易 API，亦未寫正式資料。1541 9/16 OHLC 缺值仍無候選可補；此前週報 16 筆精確比對 0/16、Forward 19 筆事件候選比對 0/19 的結論不變，正式品質解除 0 列，Gate／PIT／ML 不變。

### 2026-10-26 1541 缺 OHLC 日確認與富邦歷史 Candles 探測

唯讀檢查 1541 `daily_prices` 的兩個全 OHLC 空列：2026-09-16 `成交筆數=1`、`成交股數=8,000`，這是有成交但 OHLC 缺值的實際資料品質缺口；2026-09-24 `成交筆數=0`、`成交股數=0`，是無成交列，不應當成 OHLC 漏採。這兩列最近窗口因此仍只有 17 根連續有效 OHLC bar。

更正前一節對富邦能力的概括：富邦官方 [Historical Candles 文件](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/historical/candles/) 確實提供上市／上櫃日線歷史行情；前次 API probe 沒有查詢這個歷史 endpoint。此次以已授權唯讀行情連線查 1541／2026-09-15 至 09-17，取得 09/15 與 09/17 bar，但回應沒有 09/16 bar，故無法補回本地的 8,000 股成交列。SDK 回應 canonical SHA-256 `03ce0a133e75b9b46485e3cf801d3d3a1bf73128bb7cdc822eeb5d2b2cee7306`；bounded receipt 位於 visualization scratch `owned-validation/fubon-historical-1541-elevated-retry2-20261026/receipt.json`，8 GiB／12-process 限制讀回、Job 自然歸零、handles 關閉。未要求帳務資料，未呼叫下單 API。

唯讀查詢 TWSE 官方 `MI_INDEX` 2026-09-16 JSON 成功：HTTP 200、`stat=OK`，1541 官方列為成交股數 8,000、成交筆數 1、成交金額 166,000，但開盤、最高、最低、收盤均為 `--`。原始回應 244,822 bytes，SHA-256 `afbe5d3c9220a4e14c08105e3f0d5843b7dff86385c75f1091e4f7cd752f8e29`，保存於隔離 scratch `owned-validation/twse_1541_20260916_response.json`。因此已確認官方行情本身沒有提供這日 OHLC；不能把成交金額除以股數自行推成四種 OHLC，也沒有可安全回填的官方價格。9/16 應保留 missing；本地不是漏掉一筆官方有提供的 OHLC。沒有正式 DB／CSV／sidecar 寫入或 score missing 解決。

### 2026-10-26 富邦行情 API 對財報與歷史警示缺口的可用範圍

依[富邦行情 API 官方功能清單](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/getting-started/)，Web API 範圍為日內、快照、歷史、技術指標、公司行動與盤後籌碼；清單沒有財務報表申報、MOPS F26/F27/F28、T164/XBRL 或報表修訂版本端點。這是依官方端點清單作的範圍判讀，不代表其他資料服務不存在。故富邦行情 API 不能為 Gate 3 補財報內容、MOPS 公告 timestamp 或歷史 PIT／版本橋。[Historical Candles](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/historical/candles/) 可提供歷史 OHLCV，但 1541／2026-09-16 的精確查詢沒有該日 bar，且 TWSE 原件四個 OHLC 皆為 `--`，不能補造價格。

富邦有[依日期查詢的除權息端點](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/corporate-actions/dividends/)及資本變更類端點，故不概括為「完全沒有歷史公司行動」；但這些端點欄位描述的是除權息日期／股務資訊，不能直接替代目前未命中的暫停交易、變更交易與歷史處置警示公告。`intraday/ticker` 提供 `isAttention`、`isDisposition`、`securityStatus` 等股票狀態欄位，官方契約未提供這些狀態的逐日公告時間線，僅能做帶擷取時間的當前觀測。[Intraday Ticker 欄位](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/intraday/ticker/) 富邦 API 此輪未解除 OHLC、Forward 警告或財報缺件；無正式資料寫入，Gate／PIT／ML 不變。

<a id="2026-10-26-recommendation-缺分原因呈現"></a>

### 2026-10-26 Recommendation 缺分原因呈現

為免使用者只看到泛用 `total_score_missing_or_nonfinite`，`ScoringEngine` 現共用計分所需欄位定義診斷最新列缺少的已啟用輸入；Recommendation 將結果以 `score_input_missing:<欄位>` 寫入既有 typed warnings，若不能精確辨識則用 `score_inputs_not_identified`。UI 在篩選列「備註」將已知指標轉成中文，未知欄位／警告照原文保留。狀態仍 `missing`、原原因碼不變，不補值、不放行；沒有改 negative-evidence schema 或正式資料。

驗證：`tests/test_indicator_reuse.py`＋缺分警告 UI regression **13 passed**；必要 Update Workbench UI **97 passed**；全域 mypy **1,159 source files clean**；6 個變更 Python 檔 `py_compile` 通過。較大的 Recommendation regression **28 passed／31 failed**：候選多數在本工作樹現有的 valuation gate 以 `valuation_pe_missing` 提前結束，另 3 個保存測試在 sandbox temporary path rename 得 `WinError 3`，因此 service 分數分支的完整回歸尚未通過。`scripts/qa_validate_update_tab.py` 因 sandbox 拒絕寫入 `output/qa/update_tab/RUN_LOG.txt`（PermissionError）未能執行。上述結果均以 scratch 的受限 Windows Job 執行，Job 自然歸零、handles 關閉。

### 2026-10-26 富邦 v2.4 盤後籌碼端點唯讀實測

依 Owner 要求，使用富邦既有行情唯讀憑證，對 2330 查詢官方文件列出的三大法人買賣超與集保戶股權分散端點，期間 2026-10-01 至 2026-10-26。第一輪只帶 API Key 直接呼叫收到 HTTP 401；改用既有文件化流程 `apikey_login` → `init_realtime` 取得 SDK 行情權限後，兩個端點均成功回應。三大法人回傳 15 個交易日列（2026-10-01 至 10-22），欄位為 `date/foreign/trust/dealer/total`；集保回傳 4 期（2026-10-02 至 10-22），欄位為 `date/distributions`。這證實富邦可供應這兩類最新歷史觀測，不能推論全市場或完整歷史覆蓋。

本機行情 SDK 是 `fubon-neo` 2.2.8 與 `fugle-marketdata` 2.4.1；盤後籌碼路徑經通用唯讀 REST request 呼叫，舊包沒有對應的便利方法。回應摘要與 SDK 正規化 payload SHA-256 位於隔離 scratch `owned-validation/fubon-v24-ownership-probe-20261026/result.json`（檔案 SHA-256 `2DA2FD069FCE84092DCDB39BABE7908AF1D68F7503E3A465E66E206D9F53D58C`）；bounded Job receipt SHA-256 `6BE57423FAE1EF335328B4E35344B510E037E4907B99D6FD1B7576125369119F`，exit 0、8 GiB／12-process／kill-on-close 限制讀回、Job 自然歸零且 handles 關閉。只保存列數、日期範圍、欄位與 hash，未保存完整 response body；未讀帳戶／持倉／委託，未呼叫交易 API，未寫正式 DB／CSV／sidecar。

這是新增盤後籌碼的**資料可達性證據**，不是既有缺口解除。端點的歷史列提供資料日期，但本次回應未證明每列首次可得時間；因此不能把資料日期當 `available_date`／公告時間，也不能用現在回傳的歷史內容回填過去決策時點。P0 登錄仍要求明確可得時間、來源條款與用途審查、覆蓋量測及 Owner 接受；目前 Formal downstream eligibility 仍為 `none`，可作隔離 candidate/shadow 審查，正式品質解除 0 列、Gate／PIT／ML credit 仍為 0。富邦仍無 MOPS 公告 timestamp、財報數值／報表版本橋或官方交易日曆端點，故這次不能解除上述缺口或 `market_breadth_cadence:unverified`。

<a id="2026-10-27-正式月營收與-2330-2026-q2-季報精確版本重盤"></a>

### 2026-10-27 正式月營收與 2330／2026-Q2 季報精確版本重盤

在 Windows Job 中以正式 SQLite `mode=ro`、`PRAGMA query_only=ON` 及唯讀 availability loader 重查現況。正式 mapping 載入 1,834 筆且 diagnostics 為 0；SQLite 有 242,650 筆 `quality=degraded` 且 `announced_date` 為空的月營收列。以 MOPS 正式公告證據、公司／期間、`as_of_date` 與 `target_source_version` 精確連接後，這批缺公告日列目前 **0 筆**有可套用的精確 mapping；資料庫與 mapping CSV 的大小及 mtime 前後一致。另唯讀確認先前修復的 2330／2026-04 列仍為 `announced_date=2026-05-08`、`available_date=2026-05-09`、`quality=observed`、source version `mops-static-snapshot-monthly-revenue-2026-06-16`。因此本次重盤後累計可確認的正式解除為 **1 列**，沒有其他可安全解除的精確月營收列；不能擴用相近日期、公司或 snapshot 版本。

同次唯讀核對 2330／2026-Q2：正式 `fundamental_statement_items` **0 列**；`fundamental_current_observations` 有 **161 列、11 個 source_version**，aggregate feature eligibility **161/161 為 0**。因此雖已有 MOPS 公告 timestamp 與 172 列 T164／PDF 候選內容分類，目前沒有正式季報列可因補公告時間而重算。後續官方完整財報已將原先 4 個現金流差異橋接為合計／淨額；另 14 個候選列仍無獨立 PDF 對應或維持 zero-versus-dash 未決。來源接受與公告／數值版本唯一綁定仍未完成，不能把公告事件時間當成財報內容版本或授予 Gate 3／PIT 資格。

兩項受控讀回的 receipts／原始輸出位於 scratch `owned-validation/mops-monthly-current-audit-20261027/` 與 `owned-validation/mops-q2-formal-current-audit-20261027/`；Jobs 讀回 8 GiB／12 process／kill-on-close，剩餘程序 0。兩次都沒有正式資料寫入。本次盤點把下一步鎖定為取得精確的數值版本認領證據；不再重試不能提供公告或財報版本橋的富邦行情 API。

### 2026-11-05 正式日線行情新鮮度與 OHLC 缺值盤點

透過 SQLite 唯讀 inspector 讀回 `daily_prices` schema 與聚合結果：正式表共 **5,382,354 列**、**2,218 個證券代號**、**3,132 個日期**，範圍為 **2014-01-02 至 2026-11-05**。因此 Snapshot 舊文中的 2026-09-23 是 UI／研究樣本的資料日描述，不是正式日線表的最新日期。

全表有 **1,914 列**四個 OHLC（開、高、低、收）皆為 NULL；其中 **977 列成交股數大於 0**、**937 列成交股數為 0**，有成交量的缺 OHLC 列分布於 **120 個代號**。2026-10-01 至 2026-11-05 的窗口內有 **49 列**「成交量大於 0、四 OHLC 全空」，涉及 **23 個代號**。2026-11-05 當日有 1,981 列，其中兩列四 OHLC 全空：1538 正峰成交 2 股／2 筆、成交金額 14；5906 台南-KY 成交量與筆數皆為 0。零成交列不應與有成交卻缺價列混成同一缺漏類別。

1538 正峰另有 2026-09-17 與 2026-09-24 正式列：成交量分別為 790 與 1，但兩日四 OHLC 均為 NULL。對應推薦事件的 H5／H10 目標日不能由成交量、成交金額、買賣揭示價或之後日期的收盤價推算／代填；結果應維持缺價。此讀回確認正式表的缺值狀態，不證明缺值源自哪一端，也沒有取得可補入的官方 OHLC 原件。

`daily_prices` schema 沒有逐列 `source_version` 或 `available_at` 欄位；最新資料日不能單獨證明歷史版本在各決策 cutoff 已可得，也不能提供修訂鏈。程式已有以 TWSE／TPEx 原件、capture receipt 和 row-evidence publication 綁定新捕獲列的候選證據路徑，但它不會替沒有對應歷史收據的正式列補出可得時間，也不等於整張正式表已具逐列 PIT lineage。日行情映射亦未做公司行動還原；若實驗衡量持有報酬，尚須明確區分市場原始成交價與衍生的公司行動調整／總報酬價格層。可研究的當前日線候選來源包括 [TWSE 開放資料集 11549](https://data.gov.tw/dataset/11549) 與 [TPEx 開放資料集 11370](https://data.gov.tw/dataset/11370)；兩者是每日行情來源，不能替代已驗證的歷史逐列 PIT。政府資料平台的[歷史精確查詢需求 136936](https://data.gov.tw/suggests/136936) 仍是需求提案，不是已交付的歷史服務。若接續更新，先在隔離候選保留來源、請求／捕獲時鐘與原件 hash，再做逐列對照；本次沒有抓取來源、回填正式表、執行測試或授予 PIT／ML 資格。

<a id="2026-11-06-daily-price-exact-raw-match"></a>

#### 2026-11-06 有成交缺 OHLC 鍵的 raw 精確對照

對 2026-10-01 至 2026-11-05 的 49 個「成交股數大於 0、四 OHLC 全空」鍵，以唯讀方式逐鍵查找已保存的同日 TWSE／TPEx source raw：49/49 均找到唯一同日代碼列，涵蓋 19 個日期與 38 份 raw；38 份原件的 SHA-256 都符合各自 receipt。進一步只解析這 49 列的 OHLC 欄位後，**0 列有完整數值 OHLC**，所以可精確連接到原件並不等於取得可修復價格。沒有估算、跨日替代或正式 DB 寫入；49 個鍵仍維持缺價，之後若要補值需另有精確的官方數值候選與來源版本證據。

**交易時段／零股解讀**：TWSE 規則明示零股成交價格不列入當日一般行情的開、高、低、收；TWSE 另有獨立的盤中零股 `TWTC7U`（資料起始日 2021-01-01，內部訂閱 NT$1,500／月）與盤後零股 `TWT53U`（資料起始日 2013-01-04，內部訂閱 NT$500／月）產品。[交易制度](https://wwwc.twse.com.tw/zh/products/system/trading.html)、[TWTC7U 商品](https://eshop.twse.com.tw/zh/product/detail/0000000076a82f740176b1af54b5001c)、[TWT53U 商品](https://eshop.twse.com.tw/zh/product/detail/86889c8977ba4cee861077e18b4eea29)。TWSE A05 每日收盤行情又區分 14:00 的 `TWT62U`（一般交易）、15:30 的 `TWT69U`（一般交易、零股、盤後定價）與 17:30 的 `TWTA5U`（再含鉅額交易）版本。[A05 商品說明](https://eshop.twse.com.tw/zh/product/detail/cfec9a1470e448ec91bfde006db361e8)。repo 日線更新程式對同一來源列分別正規化成交股數與 OHLC，沒有跨來源加總；但這 49 個鍵所用 raw 的精確交易時段口徑仍未確認，不能假設它們是零股-only。TPEx 正規化器也由單一來源列取得 `TradingShares` 與 OHLC，該來源是否涵蓋額外交易時段仍待確認。故目前分類維持「一般 OHLC 缺值、交易時段／來源版本待核」；不得以零股價格補入一般 OHLC。

#### 2026-11-06 日線可得時間與價格基礎契約核對

程式路徑確認 TWSE 日線抓取使用日期型 `MI_INDEX` 回應，再投影原始成交欄位；正式 `daily_prices` 的既有 schema 只有日期、證券代號、行情與成交欄位，沒有來源 ID／版本、首次觀測時間、可得時間或調整狀態。`daily_price_qualification_binding.py` 對 TWSE `MI_INDEX` 與 TPEx `daily_close_quotes` 明確將官方簽章發布時刻保留為 `null`，只有來源原件與收據鏈完整時，才依 `first_observed_at`／`written_at` 推導候選 `available_at`。因此，候選收據能證明其涵蓋的捕獲版本，不能回填舊正式列的歷史 availability，也不能由日期本身反推當年首次可得時刻。

價格基礎方面，現行日行情投影不做除權息或其他公司行動還原。TWSE 與 TPEx 的官方說明均將除權息參考價定義為依前收盤與現金股利、配股等條件計算的交易參考價；這種市場參考價規則不等同於連續的總報酬調整序列。[TWSE 除權息說明](https://investoredu.twse.com.tw/FileSystem/eBook/%E9%99%A4%E6%AC%8A%E9%99%A4%E6%81%AF%E6%89%8B%E5%86%8A.pdf)、[TPEx 除權除息計算結果說明](https://www.tpex.org.tw/zh-tw/announce/market/ex/cal.html)。repo 已有 `corporate_action_adjustment_custody.py`，能從官方結果事件保存調整因子候選；既有[研究輸入稽核](DERIVED_H5_RUN02_RESEARCH_INPUT_AUDIT_2026_09_23.md)記錄的 sidecar 宣告 12,869 個 adjustment rows／28,714 個 canonical events，但明示 `prospective_only=true`、historical PIT 與 formal eligibility 為 false，且未綁定該次新標籤資料集。該次稽核只核路徑、大小與 manifest 宣告 hash，沒有重算完整資料檔 hash 或逐列驗證 exclusion，因此這些候選因子不能視為完整歷史調整序列、已驗證總報酬標籤或已完成的公司行動排除。若目標是持有報酬標籤，仍需確認事件覆蓋、逐列 custody、調整公式／現金流語義及其生效、可得時間，再綁定實驗資料集。原始 OHLC 應保留為市場成交價來源；調整價格或總報酬標籤應作為有版本、有公式、可重算的衍生層，並與交易執行模擬使用的原始價分開。這是契約缺口判讀，不是已完成的價格校正或資料寫入。

本次只讀程式、既有來源契約及官方規則說明；沒有重新抓行情、沒有回填正式表或生成調整價，也未授予 PIT／ML 資格。

#### 2026-11-06 正式資料庫資料表 schema metadata 唯讀盤點

透過受管唯讀 SQLite schema inspector 取得 `twstock.db` 的欄位型別與宣告主鍵；未查詢任何資料列。正式 `daily_prices` 有 39 欄，宣告複合主鍵為 `(證券代號, 日期)`，schema 沒有 source ID／version、公告／首次觀測／available clock 或 adjustment status 欄。`market_indices` 有 11 欄、`industry_indices` 有 6 欄，兩表都未宣告主鍵，且欄位中只有交易日期，沒有來源版本或可得時鐘。

其他特徵域的 schema 已有候選時鐘欄位：`institutional_flows`、`credit_transactions`、`tdcc_shareholding` 各有 `available_date`、`source_version`、`observed_at` 與 `(stock_code, decision_date)` 主鍵；`fundamental_monthly_revenues` 與 `fundamental_statement_items` 有 `as_of_date`、`announced_date`、`available_date`、source／version 欄位及版本化複合主鍵；`fundamental_valuation_metrics` 有 `as_of_date`、`available_date`、source／version 欄位。`broker_flows` 的主鍵含分點／代碼／日期／交易型態，但沒有明示公告、可得或版本欄。這些欄位存在只證明 schema 能承載資訊，**不證明欄位值已填、來源時鐘可信、歷史修訂完整或資料覆蓋合格**。資料表名稱清單亦沒有 `official_market_events`、`corporate_actions`、`trading_calendar`、`market_sessions`；這只代表沒有同名正式表，不能推論其他表沒有相關證據。

本次未讀取列值、未計算重複率／null rate／日期 coverage，亦未寫入正式 DB。沒有宣告主鍵表示資料可能重複，並非已觀察到重複；有 available/version 欄位也仍須逐列核驗值與來源。

#### 2026-11-06 日線 publication receipt 覆蓋盤點

只讀盤點正式資料根目錄 `F:\Min\Python\Project\FA_Data\output\scheduled` 下 TWSE／TPEx 日線 projection 與 SQLite publication metadata。TWSE 有 26 個 projection 日期（2026-09-29 至 2026-11-06），其中 24 個日期有 SQLite publication，合計 26,314 個 row-evidence descriptor；2026-10-21、10-22 各有 1,096 列 TWSE projection 並附 custody／observation receipt hashes，卻沒有相應 SQLite publication；對應 source-bundle run 均缺席，現存 runs 自 10-27 才開始，故無法從 metadata 證明缺件原因。TPEx 有 9 個 projection 日期及 9 個 SQLite publication（2026-10-27 至 2026-11-06），合計 7,858 個 row-evidence descriptor。

33 個 publication 指向的 projection manifest 檔案均存在，且 33/33 SHA-256 與 publication reference 相符。publication 的 `source_published_at` 均為 `null`；TWSE 的 26,314 個列描述都有 `first_observed_at`／`written_at`，TPEx 的 7,858 個列描述都有 `observed_at`，TPEx publication envelope 有 `written_at`。這些是本機觀測／publication 時鐘，不能替代交易所發布時間；此盤點沒有逐列重算候選 `available_at`。

日期化營運收據補足了失敗脈絡：10/21 Quick run `20261021-46208` 為 failed，當時正式 `daily_prices` 最新日仍是 10/20；已查到的當日文件沒有保留可確認確切根因的 run payload。10/22 Quick run `20261022-29800` 回傳 result 1；TWSE 1,096／TPEx 868 列原行情捕獲後，SQLite sync 因 excluded revision 的 D/F DB 身分不符而拒絕，當時正式表仍停在 10/20。Quick source-bundle 綁定程式於 commit `142b0107f`（10/22 14:15 PDT）才加入，晚於該日 04:20 的捕獲；這提供流程時序背景，但沒有逐次 run 收據把兩份 projection 綁到該程式版本，因此 10/21 的根因仍 unknown。詳[10/21 營運恢復觀測](BALDR_DAILY_OPERATIONS_RECOVERY_20261021.md)與[10/22 Track B 資料作業](BALDR_TRACK_B_DATA_OPERATIONS_20261022.md)。

本次只核對 publication 至 projection manifest 的引用雜湊與日期／列數 metadata；沒有讀原始 response、CSV 或正式 SQLite，也沒有逐列比對 publication 與正式表。故這只能說明上述候選收據集合的覆蓋，不證明整個 `daily_prices` 歷史已有收據或 PIT lineage。正式表現有範圍為 2014-01-02 至 2026-11-06；本收據集合從 2026-09-29 才開始，無法替更早資料建立歷史可得時間。10/22 已知當日 SQLite sync 因 D/F 身分不符遭拒；10/21 根因仍未證實。兩天都不得以日期推定 publication 或補造歷史可得時間。

本次未連網、未讀 raw response／正式 DB、未寫正式資料或產生標籤，也未授予 source、PIT 或 ML 資格。

<a id="2026-11-06-official-daily-price-history-availability-audit"></a>

#### 2026-11-06 TWSE／TPEx 官方日線歷史查詢與發布時鐘查核

本次只查閱交易所與政府資料開放平台的規格／產品頁，確認目前免費查詢、歷史查詢與付費歷史檔案能否證明原始發布版本及逐列可得時間；沒有下載行情原件、採購資料或讀寫正式 DB。

| 官方來源 | 文件可確認的範圍 | 歷史版本／時間證據 |
|---|---|---|
| [TWSE OpenAPI `STOCK_DAY_ALL`](https://openapi.twse.com.tw/v1/swagger.json) 與[政府資料集 11549](https://data.gov.tw/dataset/11549) | 提供上市個股日成交資訊，欄位含資料日期、代號、成交量及 OHLC；政府資料集標示每日更新、免費，資源連至 TWSE `STOCK_DAY_ALL`。 | 規格列資料日期與行情欄位，未列 `published_at`／`available_at`、歷史版本識別或可查詢的歷史 as-of 時鐘。 |
| [TWSE E-Shop 每日收盤行情](https://eshop.twse.com.tw/zh/product/detail/cfec9a1470e448ec91bfde006db361e8) | 產品起始日為 2003-12-01；約於每交易日 14:00、15:30、17:30 產製三個交易範圍不同的檔案版本。 | 頁面列產製時程與檔案範圍，但未說明過去版本是否不可變保存，也未提供逐列發布／可得時間。付費產品未採購；產製時程不可直接當歷史發布收據。 |
| [TPEx OpenAPI `tpex_mainboard_daily_close_quotes`](https://www.tpex.org.tw/openapi/swagger.json) 與[政府資料集 11370](https://data.gov.tw/api/front/dataset/detail?nid=11370) | OpenAPI 欄位含資料日期、代號、名稱、OHLC 及成交資訊；政府資料集標示每日更新、免費。 | 規格與詮釋資料沒有逐列發布／可得時間或歷史版本 lineage；OpenAPI 文件未提供此行情操作的歷史 as-of 時鐘。 |
| [TPEx 每日收盤行情查詢](https://www.tpex.org.tw/zh-tw/mainboard/trading/info/mi-pricing.html) 與[2007 年上半年歷史頁](https://www.tpex.org.tw/zh-tw/mainboard/trading/info/mi-pricing/historical.html) | 官網提供按資料日期查詢／匯出；現行頁說明自民國 96 年 7 月起提供，另有民國 96 年 1–6 月歷史頁。 | 查詢可回看市場日期與價格，但頁面未說明當時原始版本是否保留、是否曾修訂或每筆何時首次發布。 |
| [TPEx E-Shop 上櫃股票基本資料](https://eshop.tpex.org.tw/zh/product/detail/BCDDCDFD315841EC011ED99B91DD528E) | 個股日行情資料起始日為 2015-11-16，可訂購過去月份；列出 13:50、14:55、17:45 等日檔產製時間。 | 產品說明未承諾不可變歷史版本或逐列可得時間。付費產品未採購；過去月份可訂購不等同可取得當時版本。 |

**判讀與後續：**官方文件證明兩市場有長期歷史行情查詢或歷史月份產品，但目前找到的公開規格沒有證明舊檔保留當時原版，也沒有逐列 `published_at`／`available_at`。這是依已查閱文件作的證據範圍判讀，不推論交易所內部一定沒有版本封存。正式 `daily_prices` 的歷史可得時間仍為未知；不得以交易日、目前重查時間或產品排程反推歷史 PIT。往後只可按現有 candidate receipt 契約保存每次實際觀測版本與本機時鐘，官方發布時間保持 `null`，直到來源方提供可稽核版本／時鐘證明。若要解除歷史缺口，下一步需取得兩交易所對舊檔版本保留、修訂與研究用途授權的書面說明；本次沒有取得採購或正式來源接受授權。


<a id="2026-11-06-price-label-calendar-semantics-audit"></a>

#### 2026-11-06 價格標籤時間、交易日曆與 cutoff 核對

**決策與標籤日期語義（靜態檢查）：**`data_module/portfolio_ml_dataset_assembler.py` 將 `decision_at` 固定在決策日台北時間 08:30，並以 `available_at <= decision_at` 建立當時特徵；價格標籤由該日開盤價進場，`horizon_end_date` 取 benchmark 日期序列的 `index + horizon - 1` 收盤。這與 Gate 7 所述「下一可交易開盤至第 h 個交易日收盤」的日期慣例相符，前提是決策時點維持盤前、且 session 日期序列完整。本次靜態檢查未發現單純的 horizon off-by-one，但日期慣例本身不能證明來源價格版本有歷史可得時鐘。

**交易日曆覆蓋：**價格標籤建構器直接以 cutoff 前已可得的 TAIEX benchmark `event_date` 建立排序後的 session 序列，沒有呼叫 `OfficialTradingCalendar`。因此，如果 benchmark 漏掉一個實際開市日，後續觀測日會遞補成下一個 index，horizon 可能比指定 session 數短；這是程式路徑的條件式風險，尚未證明已發布標籤實際發生位移。正式資料庫沒有獨立交易日曆表。現存 hash-bound 年度 cache 僅涵蓋 2026，且年度表明示範圍為 planned closures、臨時休市覆蓋為 `not_covered`；另有 2026-07-10 與 2026-10-23 兩個正向臨時休市事件 sidecar。以 2026-01-02 至 2026-11-06 唯讀比較，年度表的 205 個預定開市日扣除這兩個事件後，與 `market_indices` 觀測日期 **203/203 完全相符**。這是單一年度、單一市場指數的日期集合核對，不證明負向休市事件完整。

另有一份已保存的 **2026-10 TWSE／TPEx 候選日曆證據包**：`output/tasks/baldr-completion-resume-20261014-01a13cf9/calendar_annual_acquisition_observation_01/`，兩市場各記錄 20 個預期交易日，原始 transport 為 HTTP 200。證據明確標示 `candidate_only=true`、`formal_clock_eligible=false`、`historical_pit_eligible=false`、`performance_eligible=false`，僅能作候選研究；`output/tasks/baldr-data-intake-20261020/raw/` 另有 TPEx 2026-10 月曆及 TWSE 2026 年表原件。它們補充了 2026 年候選來源，仍沒有補上 2014–2025 年原件。

歷史來源範圍也不支持以單一端點直接補齊兩市場。TWSE 帶 `queryYear` 的 OpenAPI 在本批 2014–2025 逐年查詢中，每次都回傳相同的 2026 年 JSON；年度 RWD 查詢 2014–2020 均為空資料，2021–2025 才有年度列。2014–2020 仍需從[官方資料商店年度行事曆公告](https://eshop.twse.com.tw/news/list?lang=zh&max=10&offset=30)逐年找回原件。TPEx 年度 POST 查詢可重現，2014–2025 的 HTML 標題年份均符合請求年份；不過這是本次看到的歷史年度表，不含當年發布版本／可得時間。TPEx 年度公告及修訂附件仍須逐年保存，例如[2024 年度公告](https://www.tpex.org.tw/storage/eb_data/11211/11200746051.html)及[2025 年度下半年修正版公告](https://www.tpex.org.tw/storage/eb_data/11407/11403017391.html)和[附件](https://www.tpex.org.tw/storage/eb_data/11407/114030173911-1.pdf)。年度表中可能混有最後交易日、交割或特定交易系統註記，不能把每個列出的日期直接當成所有股票市場的休市日；TWSE、TPEx 應各自保存公告，再比較日期。臨時颱風等休市與年度表修訂也需要另查[交易所休市說明](https://www.twse.com.tw/zh/clearing/suspended.html)及[TPEx 公告查詢](https://www.tpex.org.tw/zh-tw/announce/market/announce.html)。詳見下方試收集紀錄。

<a id="2026-11-06-historical-trading-calendar-source-capture-pilot"></a>

##### 2026-11-06 歷史交易日曆來源試收集

依 Owner 核准範圍，在隔離目錄 `output/historical_trading_calendar_research/2014-2025-pilot/run_20261106T172427Z_e0154f15/` 共保存 **64 個** TWSE／TPEx 官方來源回應，涵蓋 2014–2025 年度端點、公告／修訂、休市線索與查詢契約。63 個回應為 HTTP 200；另 1 個 HTTP 302 的本文與 metadata 已保存，未跟隨重新導向。64/64 原件均讀至 EOF，逐檔 byte length 與 SHA-256 readback 相符，總回應 **1,191,640 bytes**，低於每件 10 MiB、總量 128 MiB 上限；64 個來源項目額度已用完，總 bytes 尚餘 133,026,088。沒有自動傳輸重試；但最初 TPEx 日期格式錯誤後，我手動送出一次同一查詢意圖的修正格式請求，因此 **嚴格零重試條件未完全符合**。後續不再送出本批擷取請求。原始位元組、request 方法／URL／POST body、response metadata、擷取時鐘、雜湊及上限摘要都保存在該 run 的 `raw/`、`manifest.jsonl` 與 `run_summary.json`。

| 來源 | 本次觀測 | 可用判讀 |
|---|---|---|
| [TWSE OpenAPI 年度端點](https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule)，逐年送 `queryYear` 2014–2025 | 12 次回應的長度與 SHA-256 完全相同；內容日期標為民國 115 年（2026） | 參數未使回應切換到指定年份，這 12 份不算歷史年度原件 |
| [TWSE RWD 年度查詢](https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?date=2025&response=json) | 2014–2020 每年 `stat=ok` 但 `total=0`；2021–2025 分別 27、20、26、20、24 列 | 只取得 2021–2025 可見年度表；較早年度原件仍缺 |
| [TPEx 年度交易日端點](https://www.tpex.org.tw/www/zh-tw/bulletin/tradingDate) | 2014–2025 共 12 次年度 POST 均 HTTP 200，回傳表格抬頭的民國年份逐年符合請求年；response `endDate` 均為 `20260101` | 可作各年度的當前候選表；不能證明年度表當時發布版本、歷史可得時間或所有市場欄位的意義 |
| TWSE E-Shop 年度公告 | 官方索引頁及 2019、2020、2021、2022、2024、2025 年公告頁均已保存；頁面發布日期依序為 2018-11-22、2019-12-01、2020-12-04、2022-02-09、2024-01-02、2025-01-01。2019 公告另引用[官方 JPG](https://eshop.twse.com.tw/uploadFile/upload/00000000672ee29f01673a7c965c0026.JPG)，已保存為 49,249 bytes、SHA-256 `976b6550612ccdb0d0cc5f90b8e2dc072281d3674ee3d58d4481295d69fb077d`，視讀標題為「Holiday Schedule of 2019」，含月份／日期／星期／說明欄 | 2019 年附件是年度日曆原件候選；欄位中同時有非交易與僅辦理交割的日期，仍須按市場與用途核對。其餘已檢視公告頁連到共用即時日曆，不能據此推論未檢視年份皆無附件。另存 2019 年 LEKIMA 颱風公告，但用語仍是可能全天休市，不能當作最終休市證明 |
| 年度公告與已定位的休市事件 | 保存 TWSE 2025 年度公告頁、2023-08-03／2024-10-02／2024-10-31 三份 TWSE 休市 PDF、TPEx 2024 年度公告及附件、TPEx 2025 下半年修正版公告及附件，另存兩個交易所年度頁面 | 尚未取得 TPEx 臨時休市公告原件；本批也未證明 2014–2025 各年所有修訂／休市事件齊全 |
| TPEx 公告查詢契約 | 保存 TPEx 公告查詢頁、表格／全域／主程式、搜尋索引與舊公告結果 URL 回應；舊結果 URL 回傳 HTTP 302，本文保留且沒有追蹤。首筆 `cate=9` 查詢送民國日期，回 HTTP 200／日期參數錯誤；檢查已保存的官方日期 formatter 後，手動以西元格式再送同一日期範圍，回 HTTP 200、`stat=ok`，查詢結果 `totalCount=0` | 查詢欄位是「發文日期」；7/24–25 沒有同日發文的查詢結果，不涵蓋 7/23 發布、內容指向 7/24 的公告。這是同一查詢意圖的第二次手動請求，故嚴格零重試限制未符合；已用完 64 個來源項目且不再重送。尚未取得 TPEx 臨時休市原件 |

本批僅證明擷取當下來源回覆與檔案完整性，不證明 2014–2025 年公告歷史完整、當時可得時間、兩市場行事曆語義等價，或市場完整交易 session。TWSE OpenAPI 的 `queryYear` 未切換年度；TWSE RWD 2014–2020 空結果不是不存在歷史公告的證明。TPEx 年度表雖逐年回傳所請民國年份，回應仍標有 `endDate=20260101`，不能證明歷史發布版本或可得時間。2019 TWSE JPG 可作年度原件候選，仍不能直接授予完整 session 或 PIT 資格。不得寫入正式 DB、正式交易日曆或 outcome，也不授予 PIT／ML 資格。64 個擷取名額已用完；若要再抓 TWSE 2014–2020 其他年度原件、TPEx 臨時休市原件或公告日 7/23 的 TPEx 查詢結果，須另核定來源名額；再依市場拆開年度表中的交易、結算及市場別項目並與指數日期核對。本次只做來源擷取與文件更新，未跑測試。

**價格路徑的訓練 cutoff 風險與程式修正（2026-11-06）：**靜態複核確認 assembler 允許 `training_as_of` 早於 raw manifest `decision_at`，而價格 spool 每個代碼／日期只保留一列；舊程式會用股票 horizon 中間列計算 MAE、MFE、實現波動、最大回撤與 tail loss，卻只用端點時計算 `label.available_at`。因此存在中間行情可晚於 training cutoff、仍影響路徑標籤的可行路徑；沒有讀取已發布 raw manifest、逐列原件或已生成標籤，**未證明任何既有資料集已實際洩漏**。本輪 assembler 修正已在計算標籤前檢查整段股票路徑列；benchmark 使用的整段完整性路徑亦納入最大記錄時鐘及來源 hash；sector label 僅在 entry／exit 兩列均不晚於 cutoff 時使用，並把其時鐘納入 maturity。缺價契約現在保存自身的可得時間：明確晚於 cutoff 的契約不改變較早 cutoff，時鐘未知的契約則 fail closed。Exporter 的工作樹修正現在只把明示 `available_at`、公告時間或首次觀測時間傳入缺價契約，不以 `event_at` 回退；若來源沒有這些欄位，仍保留未知並 fail closed。既有 raw artifacts 未重建，且本次未執行 exporter，因此不能宣稱任何原件已帶入可信時鐘；目前 daily_prices eligibility 沒有這三類 clock 欄位，現行來源的 gap 時鐘預期仍為 unknown，明確晚到時鐘的分支尚無實際 exporter 原件驗證。dataset-level gap 摘要仍涵蓋全部時鐘、沒有 cutoff 投影；逐標籤也沒有 gap 排除收據。程式與獨立 subagent 均完成靜態檢視；`data_module/portfolio_ml_dataset_assembler.py` 與 `data_module/ml_pit_year_shard_exporter.py` 兩檔 `py_compile` exit 0，未執行 assembler、未產生資料集、未寫正式 DB、未跑 pytest。

此修正只處理記錄時鐘的使用界線，**不補足來源資格**：價格 spool 仍無法保留並按 cutoff 選取同一日期的多個修訂版本；Exporter 沒有明確來源／公告／首次觀測時鐘時仍可能以 `event_at` 回退。正式 `daily_prices` 也沒有逐列歷史 source version／`available_at`。所以輸出 safety flags 只描述程式如何限制已記錄的價格時鐘，不代表來源時鐘真實、修訂版本完整，亦不授予歷史 PIT 或 ML 資格。所有結果仍待受影響驗證與來源時間契約核實。

**價格基礎與完成門檻：**目前價格投影是未還原的原始 OHLC；遇到已知公司行動會排除整段 horizon，並非總報酬標籤。既有調整因子 sidecar 仍只涵蓋 TWSE 除權息／減資、缺 TPEx，含可得時間歧義修訂鏈，且未綁定此標籤資料集。故任何新 label dataset 前仍需先選定「原始成交價格結果」或「含現金分配／減資等事件的總報酬」，固定可得版本與 event cutoff，補齊兩市場的適用事件及 session 日期證據，再做隔離 coverage preview。此次未執行 assembler、未寫正式 DB／outcome、未新抓行情、未訓練或授予 PIT／ML 資格，未跑測試。

#### 2026-11-06 公司行動 adjustment sidecar 全檔重算查核

對 `F:\Min\Python\Project\FA_Data\output\release_v4\corporate_action_adjustments\runs\corporate-action-adjustments-e065361f9911cf1e831a0abe\adjustments.jsonl` 做唯讀全檔查核。root 讀回確認原件 20,623,461 bytes、SHA-256 `e0897c7a97d5b5648fd47458d3cdf94bdbb6437ba05f8f7b1b20822724d45ffb`；manifest 為 1,181 bytes、SHA-256 `49fb6619337f5e2abed0e07a16fc9664e86773fd282b540b7bdb56b16344ac61`；`latest_manifest.json` 的 571 bytes 與 SHA-256 `5724a80270c096f3feab1a1265f17a9fad8fd176c50dd73e4a1178fde23556d5` 指向此 run。來源 canonical `events.jsonl` 為 57,540,145 bytes、SHA-256 `dc7bb50708c908e44573d3244c4756af0cb461baa58b066b71e131772b5b41be`。這些是已保存本機原件的校驗，不是新來源抓取。

Sidecar 實際與 manifest／coverage 一致，含 **12,956 列、1,294 個代碼**：12,617 個除權息結果與 339 個減資結果。既有 loader 對 raw index、canonical 與索引內保存的 raw response hashes 驗證通過，canonical source-record hash 不符為 0；以 canonical events 經現有純 `_adjustment_row` 全量重建，12,956/12,956 因子列完全一致。必要值缺漏、重複 `(source_event_id, source_revision_id)`、sidecar content hash 錯誤與重建 factor mismatch 均為 0。此前 QA 所記 12,869 列／28,714 個 canonical event 是舊 run 數，應以此新 run 的 12,956／28,801 讀值取代作現況描述。

完整性仍有限：sidecar 只含 TWSE 除權息及減資兩類，沒有 TPEx 調整結果；事件日期 2014-01-13 至 2026-10-23 期間 154 個月皆有列，但本 run 的來源完整年度聲明只涵蓋 2025–2026，不能從較早年份有列就推定歷史完整。另有 21 個 `(symbol,event_type,event_date)` 多版本群組（20 組各 2 個 revision、1 組 3 個，共多 22 列），群內因子相同；canonical 有 2 條 revision chain、4 列 `revision_availability_ambiguous=true`，sidecar 未保留此旗標。套用標籤前須保留／重新 join 該旗標並明定版本選取，或明確排除這兩條歧義鏈。manifest 仍為 `prospective_only=true`、`historical_pit_eligible=false`、`formal_source_contract_eligible=false`；因子逐列正確不代表來源覆蓋完整、歷史 PIT 成立或已符合總報酬語義。

無需重抓來源。下一步只對**已選定**的隔離 label dataset 做限定 readback：先固定 dataset/version、universe／代碼、horizon、availability cutoff 及是否需要 TPEx，再核對因子 join 與 revision 規則。還要先決定因子代表調整價格還是總報酬；不對全庫廣泛套用，也不更新正式 DB。此查核未寫檔、未呼叫網路、未查詢或寫入正式 DB、未跑測試，亦未授予 PIT／ML 資格。

#### 2026-11-06 正式日線表即時唯讀重彙總

使用專案 SQLite 唯讀 inspector 重新讀取目前 `prod` 設定下的正式 `daily_prices`。全表為 **5,384,328 列、2,218 個證券代號、3,133 個日期**，日期範圍 **2014-01-02 至 2026-11-06**。四個 OHLC 全空 **1,916 列**，其中 **978 列成交股數大於 0**、**938 列成交股數為 0**；部分 OHLC 缺漏為 0。2026-11-06 當日有 **1,974 列**，其中 2 列 OHLC 全空（1 列有成交量、1 列成交股數為 0）。相較 2026-11-05 的前次讀回，新增列數正好是該日的 1,974 列；新增 OHLC 全空列 2 列。這只是表內讀回差異，不證明新增列已有逐列來源版本或可得時間。

本次有限的數值一致性檢查中，所有非空 OHLC 均為正值，未見 High/Low 邊界違反、負成交股數／成交金額，或中英文字段 Open／High／Low／Close 同列不一致；這些聚合檢查不取代官方原件逐列驗證。正式表 schema 仍無逐列來源版本／`available_at`；公司行動調整 sidecar 的覆蓋與 PIT 限制未因日線新增而改變。本次未抓來源、未改正式資料庫、未重建調整價格、未跑測試，也未授予 PIT／ML 資格。

另用現存 2026-11-06 日線 source bundle 及 repo loader 做唯讀原件鏈核對：run `20261106-38684` 的 TWSE MI_INDEX publication、projection manifest、CSV hash、custody／observation receipts 與原始回應 hash 均通過。全空 OHLC 的兩個新鍵各自只匹配到一列，兩列原件投影的開、高、低、收都沒有數值；共用 raw response SHA-256 為 `814daf92e7001e631fffab809fcb99fe9d8ef139345fd7f82a13e0b0853129f0`。官方 `source_published_at` 仍為 null；本機 `first_observed_at=2026-11-06T12:20:39.668604Z`、`written_at=2026-11-06T12:20:46.327210Z` 按 `daily-hour.v1` 只能推得**候選本機可得時間** `2026-11-06T13:00:00Z`（台北時間 21:00），不能當官方發布時間或歷史 PIT 時鐘。此 bundle 的來源／PIT／training eligibility 仍為 false，quick run 為 `passed_with_warnings`；兩列仍不能安全補價。

#### 2026-11-06 OHLC 全空列的時間分布唯讀檢查

以同一唯讀 SQLite inspector 將四個 OHLC 全空列依年份及月份分組；只讀日期、代號、成交股數並輸出聚合數量，沒有讀出價格值或明細列。年度合計為：2014 年 283 列（113 列成交股數非零）、2016 年 126 列（9）、2017 年 102 列（14）、2018 年 123 列（10）、2024 年 89 列（57）、2025 年 783 列（505）、2026 年截至 11-06 為 410 列（270）。2015 年及 2019–2023 年沒有符合條件的列；2025–2026 年合計 1,193 列，其中 775 列成交股數非零。全期間缺值涉及 308 個代號、470 個日期；有成交量的缺值涉及 120 個代號。2025-07 為單月最高，共 143 列、87 列成交股數非零。

標準 `daily_price_source_custody` 路徑目前各有 34 個 TWSE／TPEx 來源日期目錄，範圍為 2026-09-15 至 2026-11-06。只在這個已存在的收據覆蓋窗內，對正式表四個 OHLC 全空的 99 個 `(日期, 代號)` 鍵逐一查詢兩市場同日原件：涵蓋 28 個日期、35 個代號；69 鍵成交股數非零、30 鍵為零／空。兩市場共 56 組 receipt／raw response 的 SHA-256 全數相符；99/99 都在原件找到唯一代號列，沒有跨市場重複鍵或找不到鍵；99 列均沒有正值 OHLC 欄，完整正值 OHLC 為 0 列。這擴大了近期逐鍵 raw 對照，但只涵蓋 2026-09-15 至 11-06 的現存標準 custody 日期；不表示更早歷史列或未涵蓋來源也已對帳。

另外只列出既有 `excluded_daily_price_repair_sources/20260923_run01` 的檔案清單，不開啟同目錄的大型 SQLite 備份，也未讀取 2016、2024、2025 三個日期的原始 response。正式表在這三個已列名日期沒有四個 OHLC 全空鍵；`20260520` 有 4 鍵（1538、2321、5906 有成交股數，6955 無成交股數）。僅對 `20260520` 的 TWSE／TPEx receipt 與原件重算 SHA-256，兩組均相符；4/4 鍵只在 TWSE 原件找到唯一代號列，TPEx 無相同代號列；四個鍵都沒有正值 OHLC。這些原件於 2026-09-23 擷取且 receipt 明示 `historical_pit=false`，又位於 excluded repair archive；hash／鍵匹配只證明候選原件內容，不代表來源接受、歷史 PIT 或可回填。與標準 custody 窗分開計，已逐鍵對照的缺價鍵累計至少 103 筆，均無可安全回填的正值 OHLC。

此分布顯示缺值並非只集中在少數公司：大部分列位於 2025–2026，且多檔代號反覆出現；同時，若干 2014、2016–2018 年的列集中在單一日期。分布本身不能判定這些列源自交易所原始行情、非交易日資料、歷史載入批次或公司個別缺料。2026-09-15 至 11-06 標準 custody 與 2026-05-20 excluded repair archive 已逐鍵對照 103 個鍵，原件均沒有正值 OHLC，可安全補價為 0。下一步應盤點其他已存在的修復／封存收據，優先檢查 2025–2026 成交量非零鍵與單日群集；只列出明確無對應官方數值原件的鍵作例外，不能按其他日期、成交金額或揭示價推填。

本次讀取正式 `daily_prices` 只限唯讀聚合與精確鍵查詢；另對上述 28 個日期及 2026-05-20 的既有 receipt/raw 做唯讀雜湊及單列比對，沒有新增擷取、正式 DB／CSV／sidecar 寫入、跑測試，也沒有授予 source acceptance、PIT 或 ML 資格。

### 2026-11-05 Forward 推薦標籤成熟度與缺價現況

以 evidence-only 唯讀查詢讀取 `recommendation_included` 事件（2026-07-30 至 2026-11-04）：共 **286 個事件**、已有 **284 筆 outcome**。其中 **215 個事件尚無任何 outcome row**，事件日為 2026-07-30 至 2026-09-09；這代表結果列尚未建立，不能統稱為缺價。另 **71 個事件各有 H5／H10／H20／H60 四列**，共 284 列：H5 有 55 ready、15 insufficient_future_data、1 missing_price；H10 有 42 ready、28 insufficient_future_data、1 missing_price；H20 有 43 ready、28 insufficient_future_data；H60 的 71 列全為 insufficient_future_data。

唯一 `missing_price` 事件是 **1538 正峰／2026-09-10**：H5 目標日 2026-09-17、H10 目標日 2026-09-24 的 `daily_prices` 收盤價皆為 NULL，雖有成交量／成交筆數。H20 在 2026-10-13 有收盤價 9.27，狀態為 ready 但 data_quality 為 degraded，warning 指出公司行動與交易限制來源尚未接入；它不能替代前兩個目標日的價格。這是 1538 這個證券代號的缺價案例，不是 1,538 筆缺價。

截至 2026-11-04 的 outcome invocation，最早 H60 官方目標日為 2026-12-10，故 71 個 H60 標籤尚未成熟。這些事件的 evidence tier 為 forward，不能直接當成已驗收的正式 ML 標籤；215 個無結果列應先按各自計畫目標日核對是否已到期、日線是否有唯一有效收盤價及缺列原因。此次只讀取已保存 evidence 與正式日線列，未重算 outcome、回填價格或授予正式／ML 資格。

#### 2026-11-06 已保存 forward evidence 唯讀重查

使用 evidence-only summary 對 2026-07-30 至 2026-11-06 的已保存 `recommendation_included` evidence，唯讀彙總 H5／H10／H20／H60；此工具只摘要既有 rows，沒有重跑 outcome 或讀取、補入新行情。回讀與前次保存狀態一致：H5 有 55 個 sample、15 pending、1 missing；H10 有 42 個 sample、28 pending、1 missing；H20 有 43 個 sample、28 pending；H60 尚無 sample，71 個都 pending，其中 28 個 warning 為 `future_official_calendar_not_yet_published`、43 個為 `insufficient_future_data`。已保存事件日期仍為 2026-09-10 至 2026-11-04，工具未提供下一成熟日期。既有 sample 全為 degraded，warning 仍包括未接入公司行動與交易限制來源；因此本次唯讀 refresh 沒有解除標籤品質或 PIT 缺口，也未將新取得的 2026-11-06 行情寫入／重算 outcomes。

後續只讀 coverage check 已針對這 **215 個無 outcome row 的事件**逐一套用 `official_maturity_calendar` 的診斷語義：從 event date 往後數第 N 個官方預定 session 作 H5／H10／H20／H60 planned target；以 cutoff 2026-11-04 核對 `daily_prices` 同代號、同目標日恰有一列且 `收盤價` 為數值並大於 0。日曆使用 cutoff 時可用且完整涵蓋 2026 年的已保存 TWSE annual schedule cache，並核對 temporary-closure cache 中的 2026-10-23；未把尚未公告的未來年度休市日當成已知。此判定只衡量機械候選可計算性，不代表重新執行正式 outcome 的 row-offset／報酬算法。結果為 H5 **215/215**、H10 **215/215**、H20 **215/215** 的 planned target 均已成熟且有唯一有效收盤；H60 有 **33/215** 已成熟且均有唯一有效收盤，另 **182/215** 的 planned target 在 cutoff 後（2026-11-05 至 2026-12-09），仍屬 pending。215/215 事件日基準收盤也各有唯一有效列。故目前共 **678 個已成熟的機械候選目標價**（H5／H10／H20 各 215，加 H60 33），可作隔離候選 outcome 建立的覆蓋證據；本次沒有計算報酬、建立或回填 outcome、改 DB，亦未授予正式標籤或 ML 資格。目標價存在仍不能解除歷史逐列 PIT、公司行動／交易限制及其他來源資格限制。

<a id="2026-11-05-全市場季報coverage與pit缺口"></a>

### 2026-11-05 全市場季報 coverage 與 PIT 缺口

本節依正式 SQLite `mode=ro`／`query_only=ON` 結果彙整正式表與已保存 candidate observation 的結構、期間及來源資格；沒有讀取或抄錄財務數值，也未改資料。

| 範圍 | 正式表／候選現況 | 判讀 |
|---|---|---|
| 2014-Q2–2024-Q1 | `fundamental_statement_items` 共 1,645,555 列、1,567 檔、40 季；57,433 個代碼－季別中，56,069 個有資產負債表、損益表、現金流量表三類，1,364 個至少缺一類 | 正式列全部 `degraded`；`announced_date` 全空；`available_date` 僅為批次日期 2026-06-17；只有一個 `source_version`。批次匯入時間不能當公告時點或 PIT 可得時間。正式 schema 無市場欄，不能將歷史 denominator 擅自拆成 TWSE／TPEx。 |
| 2024-Q2–2026-Q1 | 正式季報沒有列 | 期間有 8 季，但沒有可用的完整歷史 issuer／市場分母，因此目前只能標記正式 coverage 缺列且母體未知，不能推算成全市場缺報率。 |
| 2026-Q2 | 正式季報 0 列；候選涵蓋 TWSE 1,084、TPEx 892 個市場／代碼 identity，共 306,067 列 `statement_item` observation | 全部 `aggregate_feature_eligible=0`。候選數不是完整市場分母或已合格財報；公告事件匹配與數值版本認領仍須逐版本完成。 |
| 2026-Q3 | 尚未到法定申報期限 | 證交法第 36 條規定第一季及第三季財務報告於每季終了後 45 日內公告申報；以 2026-11-05 為盤點日，Q3 尚未到期，不能列為逾期缺報。[法規原文](https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=G0400001) |

歷史部分報表的最小安全處理是保留原列和缺表狀態；需要三表的研究只納入三表齊全且 cutoff 合格的代碼－季別。對 2024-Q2–2026-Q1，先建立逐季 issuer／市場名錄與申報證據分母；分母不可證明時維持未知。對 Q2 候選，需先確認季末身份、公告事件、同一來源版本的原件 hash、單位、母合併／個別口徑與單季／累計 period basis；目前 observation 繼續保持 candidate-only。

`2330/2026-Q2` 已知 172 列 T164 候選仍與官方 PDF 有 4 項語義／口徑差異；此單一 issuer 的 unresolved mapping 不應阻止其他公司各自被獨立稽核，也不能把其候選值先寫成正式列。只有公告時點與 exact source version 綁定、單位與報表 basis 確認且來源用途獲接受的列，才可進入正式 availability mapping／backfill 評估；本次沒有新增正式列或授予 PIT／ML 資格。

<a id="2026-11-05-2024-q2-mops-candidate-capture"></a>

#### 2026-11-05 2024-Q2 MOPS 候選原件擷取

以 `scripts/update_current_mops_statements.py --period 2024-Q2` 將 TWSE／TPEx 損益表、資產負債表及現金流量表共 6 個官方 MOPS 端點的回覆隔離保存於 `%TEMP%\baldr-quarterly-candidate-2024-Q2-20261106\current-mops-statements-6328a41b81714887ac36db3cab523db0`。擷取時刻為 2026-11-05（Pacific）／2026-11-06（UTC）；6/6 回應 HTTP 200 並完成正規化，共 79,203 列、1,962 個市場／代碼 identity，原始回應共 6,311,743 bytes。逐檔讀回的長度與 SHA-256 均符合 receipt：

| 市場／報表 | 正規化列數 | 原始 bytes | 原始 SHA-256 | 口徑判讀 |
|---|---:|---:|---|---|
| TWSE 損益表 | 18,505 | 1,616,302 | `ef4a8b390484d5f6c5c8c85bfaf07113b915869d210f0e14b4bf161c95cafda8` | YTD 累計，已確認 |
| TWSE 資產負債表 | 18,234 | 1,353,603 | `7a4fc0b4eac8e0495209424afce0c70bd861d9a055bb24ee677a2312bd79e74f` | 期末值，已確認 |
| TWSE 現金流量表 | 7,356 | 534,793 | `92dd679a64c02fb550001953a616654bc21da57af3fbf98e4f34b18f9f5d9ab1` | period basis 未知，未確認 |
| TPEx 損益表 | 14,873 | 1,322,633 | `8ee90e51b79f0ea98ef594138929f47c49fb389e1d7838b3e16745a26382edd8` | YTD 累計，已確認 |
| TPEx 資產負債表 | 14,229 | 1,052,824 | `5c0919c60cad6857692dadef334a79b68e410fbf0fd292f68f2e9fea8f0b2f0b` | 期末值，已確認 |
| TPEx 現金流量表 | 6,006 | 431,588 | `4ed0c38c90a9de60cf151b2768760475dd4391400315abf8f3f70013e1a4ae6b` | period basis 未知，未確認 |

`normalized_rows.json` 為 57,275,207 bytes，SHA-256 `060b6719cdbe621ed75c2c170d107d30a7eb72942c0f632ea9a76ddb36bcdb72`；`receipt.json` SHA-256 為 `f340f65cb49c1652cd70611d039b6c783bcd02f35e17310961a01b3a24a87f41`。所有產物僅在本機 TEMP，沒有寫正式 DB；receipt 明示 `formal_statement_items_written=false`、`historical_pit_eligible=false`、`issuer_denominator_complete=false`。這只證明擷取當下端點可回覆並可重現檔案完整性；不是 2024 年公告時點的 PIT 原件，也不能用列數推定歷史 issuer coverage。現金流量表 basis 仍未知。下一步應取得 2024-06-30 季末市場／issuer 分母及逐公司官方申報事件，按市場、代碼、報表、期間與來源版本核對；在此之前維持 candidate-only，不納入正式表或 ML 標籤。

<a id="2026-11-06-quarterly-openapi-latest-candidate"></a>

#### 2026-11-06 最新季度 OpenAPI 候選擷取

依固定季度 collector 執行 2 份官方 catalog 加 24 個 TWSE／TPEx 損益表與資產負債表端點，共 26 GET、0 retry；擷取於 2026-11-05（Pacific）／2026-11-06（UTC）完成。候選 run 位於 `output/mops_quarterly_openapi_research/quarterly-openapi-20261106T053741503931Z-22dc759ca55e4a2e8ddf0e19a5899a74/`，terminal 為 `completed_with_review_items`。collector readback 驗證 55 個 artifacts、26 份 request receipts、2 份 catalog contract、514 列 numeric raw observation；raw entity 共 126,393 bytes。preview 為 496 列、1,567,091 bytes，SHA-256 `6e56e28007a8b65011470fd57cdbf34a407b1f7d23202491bf7e0e09e8d111c1`；`run_summary.json` SHA-256 `ae34b22fd0260ce3616230ec71d02409b89d191d252b1e8ceec53751c16c6ebd`，`collector_terminal.json` SHA-256 `47a5d80ca00bfbd31bb5439981a3561e621ecf2602b203d4e44a6eb62250d7ed`。

| 收據分類 | Endpoints | raw observation | preview |
|---|---:|---:|---:|
| `observed_row_array` | 6 | 496 | 496 |
| `key_review_required` | 16 | 16 | 0 |
| `schema_review_required` | 2 | 2 | 0 |

496 列 preview 都標示期別為 `2026-Q3`，其中一般業損益表／資產負債表為 TWSE 各 158 列、TPEx 各 89 列；TPEx 證券期貨業損益表與資產負債表各有 1 列。對 16 個 key-review endpoint 的 raw 只檢查結構與識別欄是否為空：每個端點各有 1 列，雖存在公司代號／名稱、年度、季別欄位，但這些欄值皆空；出表日期欄有值。這 16 筆都維持 `reported_key_or_period_pending`，不能當作官方無資料或零值。Metadata readback 另確認 18 個 review receipts 都是 HTTP 200、完整 JSON 且解析成功；所有 numeric endpoints 的 `official_no_data=false`，回應空陣列數為 0，所以目前沒有官方無資料表示的證據。TPEx `balance_ins` 與 `balance_mim` 各有 1 列因 schema review 留在 raw；兩列 `non_string_values` 均為空。兩端點共有的 catalog-unmatched keys 為 `CompanyName`、`Date`、`Season`、`SecuritiesCompanyCode`、`Year`；`balance_ins` 另有 `保險負債`、`具金融商品性質之保險契約準備`、`分離帳戶保險商品負債`、`外匯價格變動準備`、`投資` 5 個 catalog 未列項目標籤。這些 key 仍是 schema drift 候選，尚未修改 pinned catalog contract 或接受 endpoint。此結果顯示最新 OpenAPI 當下已有 Q3 候選回應，但 Q3 尚未到法定申報期限；數值端點沒有逐列公告／available-at，不能把 capture clock 當歷史公告時間。

與先前 `2026-10-19` Q2 run `quarterly-openapi-20261019T010111865027Z-19cecc8bee1f483493329969f441c91b` 的收據／field-shape 對照：當時 TPEx 6 個 key-review endpoint 也各有 1 列，代號／名稱／年度／季別欄位皆空；TPEx balance `ins`、`mim` 兩個 schema-review endpoint 也再次出現。這證明 placeholder／schema pattern 至少跨兩次 candidate capture 重現；它仍不證明空白列的官方語義或 `official_no_data`，因此維持 unknown／review，不據此填 0 或接受 endpoint。

2026-11-06 的 metadata-only schema 複核確認：16 個 key-review 回應列的欄位名稱／型別均與 catalog 相符，沒有 parser 缺少欄位別名；問題是識別與期別欄位本身為空。這些列不是可用 parser mapping 修正的資料，也沒有依據可判定為官方無資料。另兩個 TPEx balance schema-review 原件的欄位數分別為 `balance_ins` 51 對 catalog 57、`balance_mim` 24 對 25；原件含英文識別欄位別名，但另有其他欄位集合差異，因此只加識別別名不足以證明 schema 相容。18 筆仍須隔離：前 16 筆待來源說明空識別列語義，後 2 筆待確認實際 TPEx response schema 與 pinned catalog 的契約；不得將其轉為零值、接受端點或用於特徵。

此次 catalog contract 通過、24 個 numeric routes 均有嘗試，但沒有 issuer denominator binding 或跨 route 去重；故 496 列不代表完整 Q3 母體。receipt 明示 `candidate_available_at=null`、`historical_pit_eligible=false`、`issuer_coverage_complete=false`、`formal_credit=false`、`training_eligible=false`；正式 DB 未寫入。只核對收據、分類、列數、期間與 hash，沒有讀取或抄錄財務數值。此批只包含損益表／資產負債表，不包括現金流量表、權益變動表、公開發行／興櫃完整 scope；16 個 key review 與 2 個 schema review 仍待處理。

<a id="2026-11-05-其他市場資料域覆蓋與來源資格"></a>

### 2026-11-05 其他市場資料域覆蓋與來源資格

以下是正式 SQLite 的唯讀聚合讀回與既有來源登錄檢查。列數和最新觀測日描述目前保存狀態；不代表歷史完整、官方發布時間已確認或 PIT／ML 資格已通過。

| 資料域 | 保存覆蓋 | 目前可用範圍與限制 |
|---|---|---|
| `market_indices` | 3,132 列、3,132 個日期、1 個指數，2014-01-02–2026-11-05；日期重複數 0 | 已供 UI／Core Lane 使用；表無逐列來源版本與 availability clock，不能由最新日期推論完整歷史 PIT。 |
| `industry_indices` | 214,458 列、3,138 個日期、79 個名稱，2014-01-02–2026-11-13；`日期 × 指數名稱` 重複數 0 | 曾有 2017-05-01 的 67 列；官方 TWSE MI_INDEX 當日回應為空、TPEx 官方年曆列為勞動節休市，已按精確備份與候選收據清理。全表仍無逐列來源時鐘與 PIT 成分名稱版本；其他日期／名稱完整性未由此校正推定。詳[產業指數對帳與異常日校正](BALDR_INDUSTRY_INDEX_69DAY_RECONCILIATION_20261115.md)。 |
| `broker_flows` | 1,285,752 列、2,256 檔、258 個日期、51 個分點，2025-10-24–2026-11-05 | 現有約一年短史可供隔離研究；不能當成長期 ML panel。來源須按分點資料路徑獨立重新驗證，不能因可讀取就視為 source accepted。 |
| `institutional_flows` | 229,472 列、37,519 個代碼－日鍵、10 個日期，2026-08-26–2026-09-08 | 全列 `degraded` 且 `available_date` 為 NULL；`observed_at` 只有一次批次捕獲時間，並非官方發布時間。資料仍為 candidate-only。 |
| `credit_transactions` | 22,163 列、2,219 個代碼－日鍵、10 個日期，2026-08-26–2026-09-08 | 全列 `degraded` 且 `available_date` 為 NULL；同批 `observed_at` 是捕獲時間，不是官方發布時鐘。舊 source register 的 PIT 標記與現有列 evidence 不一致，須先核對登錄與收據。 |
| `tdcc_shareholding` | 4,047 列、4,047 個代碼，只有 2026-09-04 一期，資料於 2026-09-10 可用 | 是單期候選且目前已舊；決策期別與首次可見日期不同。沒有歷史 endpoint 證據時只能自現有可得時間起累積，不得倒填更早 PIT。 |
| 公司行動、停復牌及交易限制 | 正式 SQLite 無 `corporate_action_events` 表 | UI 與部分 adapter 有 fail-closed 診斷，但除權息、減資／分割、停復牌、處置／分盤等歷史公告與生效時間沒有可量測的正式 coverage。推薦標籤和回測須保留限制或排除，不能由缺價推斷停牌。 |

#### 2026-11-10 大盤與產業指數最新日及原件對帳

2026-11-10 以唯讀 SQLite Inspector 重新聚合：`industry_indices` 最新資料日為 `20261109`，當日 75 rows／75 個序列；`market_indices` 最新亦為 `20261109`，但只有 1 row。此前 Snapshot 將兩表最新日寫為 2026-11-06，已由此讀回更正。11/09 產業列可綁定本機 TWSE `MI_INDEX?date=20261109&type=IND` 原件：HTTP 200，capture `2026-11-09T12:36:19.828006Z`，raw 28,536 bytes、SHA-256 `4d6feebda5120370ca6dd70c249eae92554bc923499888d7aeefa7a899ece559`；75 列 rowset SHA-256 `28320f51a1cb38f13837deba229abeccb73242dddde5b78538601ef254a24d63`，與 CSV 及 SQLite projection hash 相符，projection marker `9eb4f5425b3812b19396dce6b8c5e9e36937438144acd0d4f6ea867e45ea837d` 綁定上述收據與 rowset。可是 receipt 的 `available_at`／`published_at` 為 null、official availability unknown、formal source eligibility 與 historical PIT 均 false，且來源範圍不含 TPEx／興櫃；此只證明指定日的本機原件與投影一致，不能推論正式欄逐列有可得時鐘或全市場完整。`market_indices` 雖已到同一資料日，仍無相同原件收據綁定。正式資料只讀，沒有回填或變更來源資格。

`industry_indices` 的孤立日期須待 session／來源驗證，不能逕自刪除或補值。三大法人、信用交易、集保與分點資料如要擴充研究，先逐域取得來源用途／條款、官方 publication 或明確觀測 clock、market identity、coverage receipt，再決定是否准入 research-only；在此之前維持 candidate-only。公司行動與交易限制則是推薦標籤及回測的重要前置輸入，先建立事件類型、公告／生效／可得時間契約和來源覆蓋，再重新評估成熟 outcome。

本輪只讀正式表與既有 source register／程式路徑；未呼叫外部來源、未寫入 DB、未回填缺口、未改 source acceptance 或 ML credit。

UI 目前已明確把三大法人與信用資料標成 Candidate Data，並禁止進入 Scoring、Recommendation、Advice 或 Portfolio；TDCC 更新狀態也標明 OpenAPI 只有最新單週、不支援歷史回補。這些畫面可見性不代表資料已具備來源資格或可用作歷史 feature。`industry_indices` 的 UI 另使用目前版本的 `meta_data/companies.csv` 連接公司分類；若要歷史 PIT 分組，還需具有效日與可得日的分類版本。

#### 2026-11-06 大盤與產業指數明細狀態範圍

`market_indices` 與 `industry_indices` 明細中的 `正常` 狀態來自 SQLite 有資料列；服務另以本機日線最新日期作相對新鮮度基準，落後時標為待更新。明細現在直接說明這兩層判讀，並提示官方來源資格及逐列可得時鐘未核實。此 UI 說明沒有改變新鮮度計算，也沒有授予來源或 PIT／ML 資格。

受控 QA：`tests/test_update_view_formatters.py::test_format_index_source_detail_discloses_source_qualification_boundary` **1 passed**；`tests/test_ui_qt_update_view_workbench.py::test_index_source_detail_keeps_qualification_boundary_for_current_and_lagging` **4 passed**；完整 Update View Workbench **109 passed**；`scripts/qa_validate_update_tab.py` **25 passed／4 skipped**；三個修改 Python 檔 `py_compile` 通過。Repo-wide mypy 檢查 1,167 個 source files，仍有 3 個既有錯誤，分別在未修改的 `app_module/task_scheduler_receipt_binding.py:314`、`app_module/gate2_operation_day_package.py:278`、`data_module/portfolio_ml_dataset_assembler.py:3642`。QA 使用 8 GiB／12-process Windows Job 與隔離資料／輸出根；首輪在可用 RAM 低於 8 GiB 時被 guard 拒絕後續 case，記錄保留，記憶體回升後重跑通過，沒有放寬限制；所有已啟動 Job 程序樹及 handles 均關閉。原始收據位於忽略路徑 `.pytest-owned-temp/tasks/baldr-pre-ml-data-readiness-20261105-01/ui_index_detail_20261107/` 與 `ui_index_detail_retry_20261107/`。

MoneyDJ `broker_flows` 使用啟用追蹤的分點；E／B 是兩個獨立 Top 50 榜的 union，榜外欄位為 NULL 表示未觀測，不能補成 0。若安排短期研究，資料集需保留追蹤範圍、觀測遮罩與短歷史標記，不能代表全市場每日籌碼母體。

<a id="2026-11-06-pre-ml-data-readiness"></a>

### 2026-11-06 離線 ML 前置資料優先序與排除規則

以下以第一個離線實驗資料集為「每個決策日 × 證券」的時序 panel；這是資料準備順序，不代表開始訓練、資料完整或取得正式 ML 資格。

| 優先 | 資料域 | 現況與需要達成的出口 |
|---|---|---|
| P0 | 歷史證券 universe 與身份沿革 | 現有公司名錄契約為 `current_classification_only`、`pit_eligible=false`；現況名錄、終止清單和近期停復牌資料尚未串成完整歷史上市期間／代碼沿革。來源線索包括列有上市／上櫃日期的 [TWSE 公司名錄](https://data.gov.tw/dataset/18419)、[TPEx 公司名錄](https://data.gov.tw/dataset/25036)、[TWSE 終止上市查詢](https://www.twse.com.tw/zh/listed/suspend-listing.html)及[TPEx 終止上櫃查詢](https://www.tpex.org.tw/zh-tw/mainboard/listed/delisted.html)；這些只能支持候選重建，不能證明完整身份沿革、當時可得時間或法定季報申報義務分母。2024-Q2 一季名錄試收集已完成，結果與限制見[2024-Q2 歷史證券名錄試收集](#2026-11-06-historical-issuer-denominator-pilot)；該候選表不能視為完整可交易名錄。下一步按轉市場、合併與代碼承接逐筆核對；資格生效日與來源當時可得時間分開保存。 |
| P0 | 日線行情、交易日曆與價格基礎 | 2026-11-06 唯讀讀回的正式 `daily_prices` 有 5,384,328 列，但無逐列 source version／availability；候選 publication receipt 只證明有原件與收據鏈的捕獲版本，不足以替正式舊列補歷史可得時間。1,916 列 OHLC 全空；既有 49 個近期有成交缺價鍵與 11-06 新增 2 鍵已匹配到 raw，但所有對應原件都沒有數值 OHLC。一般交易與零股交易時段口徑尚待逐源確認。repo 有公司行動調整 factor sidecar 候選，但為 prospective-only，未完成全覆蓋／逐列驗證或綁定新標籤；現行行情投影不做公司行動還原。尚需明確定義原始成交價、調整／總報酬層、可得時間、交易日曆與缺價分類。詳[日線行情與 raw 對照](#2026-11-05-正式日線行情新鮮度與-ohlc-缺值盤點)、[日線可得時間與價格基礎契約核對](#2026-11-06-日線可得時間與價格基礎契約核對)及[日線最新唯讀重新彙總](#2026-11-06-正式日線表即時唯讀重彙總)。 |
| P0 | 公司行動、停復牌、處置／分盤與標籤 | 現有 official event collector 只有 TWSE 停復牌、TPEx 停復牌、TWSE 除權息結果與 TWSE 減資結果四類；不含處置／變更交易。2026-11-06 已隔離補抓 2025–2026 四類候選原件，原 19 個警告窗口 0 命中；另以 TWSE 處置／注意 UI 日期區間補抓 2026-09-18 至 10-22，找到 5/19 窗口、14 筆代碼日期候選。兩批合計的 38 個來源警告仍全數開啟；TPEx 尚未採集，且來源歷史完整性與逐筆可得時間未知。286 個推薦事件中 215 個沒有 outcome row，已存 284 列包含 140 `ready`（全部 degraded）、2 `missing_price`、142 `insufficient_future_data`；price projection 的 681 個候選目標價不是 accepted labels。仍須取得涵蓋完整事件類型與日期窗的官方證據，再建立隔離 outcome 候選。詳[Forward 官方事件來源查核](#2026-10-27-forward-official-market-event-source-audit)、[2026-11-06 候選事件補抓與警告比對](#2026-11-06-official-market-event-candidate-capture)、[TWSE 處置／注意候選窗口補抓](#2026-11-06-twse-disposition-attention-candidate-capture)及[標籤成熟度](#2026-11-05-recommendation成熟度新日期投影)。 |
| P1（依模型特徵） | 月營收、季報／基本面 | 若實驗含基本面，須按首次公告／修訂版本與決策日建立 PIT。月營收 719 列 `degraded` 分為 686 筆缺精確 F22 事件、31 筆舊 snapshot 不可借用較新 revision clock、2 筆子公司 selector 邊界；季報 2014-Q2–2024-Q1 全部 `degraded`，2024-Q2–2026-Q1 正式列為 0 且 issuer 分母未知，2026-Q2/Q3 目前僅為候選。Price-only baseline 不依賴這些欄位，但不能把它們當作已備齊。詳[月營收剩餘缺口](../06_qa/MOPS_MONTHLY_REVENUE_CONFLICT_REAUDIT_20261028.md#2026-10-30-剩餘-719-筆-degraded-盤點裁決ui-清楚顯示與推薦排除驗證)及[季報 coverage 與 PIT 缺口](#2026-11-05-全市場季報coverage與pit缺口)。 |
| P2（選用特徵） | 三大法人、信用、分點、TDCC、產業／市場指數 | 三大法人／信用僅 10 個日期、TDCC 僅 2026-09-04 一期、分點約一年且只追蹤 51 個分點；market／industry indices 有長序列但缺逐列來源時鐘。只有在預先選定模型問題確實使用時才納入該版資料集，並先完成各自來源與 clock 檢查；未選用只代表不進該次實驗，不代表該資料域已補齊。保留未觀測遮罩、來源範圍與觀測時鐘，不把短期或榜單子集當全市場面板。 |
| 離線 ML 外 | Paper 持倉、Position Health、投資教練與 UI 工作流 | 這些支援真人／Paper 操作，不是離線價格預測資料集的必要輸入；要做持倉決策模型時再另訂資料契約。其正式 Paper／Health freshness 仍須各自修復，不能因與 ML 無關而宣稱已完成。 |

**排除證券的規則：**不能用 2026 年現況名錄回頭裁切全部歷史樣本，也不能看到資料缺口或結果不好後才挑掉個股。先定義每個決策日可執行的資格條件（例如當時上市身份、最低歷史長度、必要價格欄位與只用當時已知資料計算的流動性），保存每筆排除代碼、有效日期與理由；歷史下市公司仍要留在可重建的過去 universe。缺資料只讓該筆／該特徵在預設規則下 excluded 或 unknown，不刪原始歷史、不補零。

<a id="2026-11-06-mops-existing-candidate-targeted-followups"></a>

#### 2026-11-06 MOPS 既有候選指定代碼只讀追查

本次只檢視已保存的候選表、公告事件 mapping 與 `3712` selector 表單 metadata；沒有新網路請求、沒有讀取或抄錄月營收／季報財務值，也沒有查詢或寫入正式 DB。

- **`5371/2026-Q2` 季報**：目前保存的 `statement_current_observations.csv`、`statement_availability_q2_mapping.csv` 及 2026-07 至 09 的 Q2 公告事件候選 mapping 都沒有 `5371` 列。三批事件候選 manifest 沒有失敗／無效事件，且各查詢未達 1,000 列截斷上限；2026-10-19 與 2026-11-06 OpenAPI run 是 Q3，不能替代 Q2 證據。候選資料未命中不代表公司未申報，也不證明其申報義務或市場母體。現階段不重抓相同窗口；任何新增指定公司查詢仍需先定義精確候選範圍與回應大小上限。
- **`3712/2026-01..02` 月營收**：2026-10-28 已保存的兩份 F22 HTTP 200 頁面都是 selector shell（各 11,812 bytes、`period_match=false`），不是單一 issuer／period 明細；表單 metadata 顯示母代碼 `3712` 與 33 個子公司 `co_id` 選項。原表單以 POST 送到 `/mops/web/ajax_t05st10_ifrs`，hidden `step=0`、`co_id` 空白；母代碼按鈕呼叫未隨原件保存的外部 `openWindow` 函式，沒有直接提交表單或修改 step。因而無法從現有原件確認手工指定 `co_id=3712` 的 POST 會回母公司明細還是 selector，請求行為仍為 unknown。原件與 manifest 的 SHA-256 已記在本機稽核紀錄，但 capture 目錄沒有專屬 receipt，manifest 也未綁定該目錄。此檢視沒有重抓來源、讀取或輸出營收值，亦未建立新 mapping；不應掃過全部 33 個子公司。

<a id="2026-11-06-monthly-revenue-version-key-crosscheck"></a>

### 2026-11-06 2026-09 月營收來源版本鍵只讀核對

只讀比較正式 `fundamental_monthly_revenues` 的代碼、期間、來源與品質欄位，以及既有 `output/fundamental_research_candidates/20261105T125109675019Z-5abfaba66b1a4a60bd5c908495c4d2d1/twse_tpex_monthly_revenue_202609_full.csv`。候選 CSV 為 1,981 列，SHA-256 `66ac960e1ce6d05d84e825e72d76f7a62fff5015f3dee4bdb7c86d7cdea78d52`；沒有讀取或輸出營收數值，也沒有網路請求、正式資料寫入或測試。

- `3390`、`4426`、`4577`、`4739`、`6441` 的 2026-09 代碼－期間鍵，在正式表標示為 MOPS static snapshot／`observed`，在最新 OpenAPI 候選中也有列。這五個鍵列為來源版本待核項，不表示已裁決版本先後、數值差異或歷史 PIT。
- 先前 QA 提到的 `6825`、`7867`，不在這份候選 CSV，也沒有相應正式資料列；目前無法證明它們有可查的候選來源版本，不應把兩個代碼當成已驗證新增鍵或擴大本批查詢範圍。
- 後續若需補證，先以這五個已對上的鍵界定請求；其他代碼須先補來源版本與期間證據。此次交叉核對未改變任何正式資料或 eligibility。

<a id="2026-11-06-monthly-revenue-f22-five-key-capture"></a>

### 2026-11-06 2026-09 五鍵 MOPS F22 候選原件

依前節已核對的五個代碼－期間鍵，各對公開 MOPS `ajax_t05st10_ifrs` endpoint 發出一次 GET，請求 `year=115, month=09`；上限為每份 8 MiB、全批 40 MiB、timeout 30 秒、零重試。五筆均 HTTP 200，合計 32,433 bytes。Raw 與 manifest 保存在 ignored 的 `output/fundamental_research_candidates/mops_f22_202609_key_review/f22-202609-keys-20261106T120245Z/`；manifest 狀態為 `captured_unparsed_candidates`，明示不寫正式 DB、PIT／ML eligibility 為 false。擷取程式為 [capture_mops_f22_202609_key_candidates.py](../../scripts/capture_mops_f22_202609_key_candidates.py)。

| 代碼 | 市場 | bytes | raw SHA-256 |
|---|---|---:|---|
| 3390 | TPEx | 6,441 | `c4c489faa0062df2f73377bdd4367bdbc79fc3473c5aec74ff7a7336ac9ac2cb` |
| 4426 | TWSE | 6,453 | `92537d5e4aa3aaa224221e11f81b595f87949fe59237f8a6f0656c6bd0741104` |
| 4577 | TPEx | 6,453 | `c9d1a474cfdccf3b48a71309d74304f3d1796a3bcac1a660d851e7153a173e47` |
| 4739 | TWSE | 6,531 | `c600b6f65946235c8d387da25d34f6cdfd08452cd9d7a3f9130232f959444043` |
| 6441 | TPEx | 6,555 | `ccfe6dba3cc7b0a29e787857fba046d7b9ee9214b646e01a88b1aa315d07c7ea` |

擷取後 metadata-only readback 確認五頁的 `compID` 都與請求代碼一致；正文期別均為民國 115 年 9 月；TWSE／TPEx 頁面市場標示符合各代碼；並顯示「單位：新台幣仟元」及營收明細欄名。Raw bytes、receipt bytes 與 SHA-256 逐檔吻合。獨立唯讀複核確認相同限制。此段記錄只涵蓋頁面 metadata；後續數值欄位比對另見下節。

這只確認目前取得頁面的代碼／期別／市場／顯示單位 metadata，不證明公告時間、當時可得時間、正式來源資格、PIT、ML 或交易 universe 資格。原始 manifest 的 `content_identity_verified=false` 保持不變；上述檢查是另行記錄的後續 metadata readback。收據記錄原始 request URL，但沒有保存最終 URL／redirect chain，故傳輸最終落點仍未核實。未改變任何正式資料／eligibility。

<a id="2026-11-06-monthly-revenue-f22-five-key-value-crosscheck"></a>

#### 2026-11-06 五鍵 F22 parser selector 與跨來源值核對

先對五份固定 raw 做結構核對：每頁只有一個二欄營收表，其表頭精確為 `項目／營業收入淨額`，且該表只有一列第一格精確為 `本月`、第二格符合數字格式；公司代碼、期別、市場標籤、顯示單位與原件 SHA 均逐頁吻合。因此 F22 parser selector 可定位此頁面當期「本月／營業收入淨額」欄位。此項只驗證頁面欄位定位，不認證數值或時間資格。

以 `Decimal` 讀取該唯一欄位，與 2026-11-05 OpenAPI 候選 CSV 的 `current_month_revenue` 比對：五個代碼 **5/5 不相等**。唯讀 SQLite inspector 對正式 `fundamental_monthly_revenues` 讀回則每個鍵各有 1 列，正式值 **5/5 與該 OpenAPI 候選相等**。原始數值未寫入本 QA 摘要；只保存相等判定。這個結果不能直接定義成已裁決的資料衝突：F22 page 是 2026-11-06 目前頁面，OpenAPI CSV 是 2026-11-05 捕獲版本，正式表連結的是 2026-10-29 static snapshot；沒有精確 F22 修訂版本或公告時點值來證明三者同版。

跨來源單位仍未核實。F22 明細頁標示「新台幣仟元」；官方資料集 metadata 將上市／上櫃每月營收欄列為當月營收等金額欄，但詮釋資料沒有列出金額單位（[上市公司月營收資料集](https://data.gov.tw/dataset/18420)、[上櫃公司月營收資料集](https://data.gov.tw/dataset/56510)）。OpenAPI 候選 CSV 亦沒有單位欄，因此 `Decimal` 數值比較尚未證明同單位；不能判定五筆差異來自單位、後續修訂或其他來源差異，也不能選定哪一邊作為修正值。正式 DB、來源 registry、PIT／ML eligibility 均未變更。下一步須先找到 OpenAPI 金額欄位的一手單位契約，並取得可綁定到精確 F22 數值版本的修訂／時間證據。

<a id="2026-11-06-historical-issuer-denominator-pilot"></a>

### 2026-11-06 2024-Q2 歷史證券名錄試收集

依核准範圍擷取 TWSE、TPEx 現況公司名錄各 1 份，以及兩市場 2024、2025、2026 年終止上市／上櫃查詢。TWSE 年度表分別解析到 3、3、4 列；TPEx 回應分別為 8、6、7 列，且每年 `totalCount` 與該次回應列數一致。2026 是截至本次擷取時的年度累計，並非完整年度。兩份現況名錄分別解析到 TWSE 1,099 列、TPEx 897 列。來源 raw 共 9 個檔案、3,175,275 bytes；含後續驗證重查的累計下載量為 3,186,428 bytes，低於核准的 256,000,000 bytes 上限。每個原件 SHA-256、列數與檢核狀態保存在 ignored 的 `output/historical_issuer_denominator_research/2024-Q2-pilot/20261106T064007121Z-6e018d97/validation_and_candidate_summary.json`；傳輸重查收據另見同目錄 `transport_verification.json`，候選列在 `candidate_listing_status_rows_2024-06-30.csv`。

試建規則以現況名錄的上市／上櫃日期與 2024–2026 終止日期重建 2024-06-30 市場上市狀態：當前名錄中起始日期不晚於 cutoff、且未找到 cutoff 前終止事件者列為候選；僅在 cutoff 後終止的舊名錄列，依連續身份假設加入；現況名錄列若上市日期晚於 cutoff 且沒有終止事件衝突，或僅有 cutoff 前終止而沒有後續身份證據，列為排除；日期缺漏或身份事件互相衝突時應列 unknown。原始試建共 2,027 個市場－代碼列：1,852 candidate、175 excluded、0 per-row unknown。後續嚴格複核確認 1,852 個 candidate 中有 27 筆其實沒有起始掛牌日、只依 cutoff 後終止紀錄作連續性推定；嚴格狀態應為 1,825 筆有現況名錄掛牌日支持的候選、27 筆 `unknown/continuity-unverified`、175 筆排除。原始 `unknown=0` 只代表當時的推定規則沒有產生未解析列，不代表歷史成員身分已完整驗證。

另由 [build_historical_issuer_strict_candidate_table.py](../../scripts/build_historical_issuer_strict_candidate_table.py) 對原候選 CSV 產生一份嚴格狀態衍生版本；原始 CSV 與九份來源 raw 均未改寫。嚴格 CSV 位於 ignored 的 `output/historical_issuer_denominator_research/2024-Q2-pilot/strict-runs/20261106T114052Z-1c35e14e/strict_candidate_listing_status_rows_2024-06-30.csv`，共 2,027 列，TWSE 1,017 個日期支持候選／10 個 continuity unknown／82 個排除，TPEx 808／17／93；合計 `candidate_date_backed=1,825`、`unknown_continuity=27`、`excluded=175`。輸入 SHA-256 為 `1c35e14ecedac7d783a1db8031a244ce0656576915e55dcd926bab7116837b33`；696,721-byte 輸出 CSV SHA-256 為 `4bbbcc8cbb0622c31c5b6bdb536bdf6d6c6831ec2ef9fbac24ac4632737472c9`，摘要與兩個雜湊同 run 的 `strict_candidate_summary.json`。此轉換沒有網路請求或正式 DB 寫入，也不授予法定申報分母、PIT、ML 或實際可交易資格。程式只接受核准的原始候選 CSV 路徑與 SHA，會拒絕覆寫既有 run，且會解析 junction／symlink 後確認輸出仍在核准 pilot 的 `strict-runs/` 子目錄。

原始第一份 TPEx 現況名錄回應在 JSON 字串中途截斷，已保留並排除於試建；同一端點重抓後 HTTP 200、宣告與實收 Content-Length 均為 1,079,417 bytes，JSON 解析有效，共 897 列。六個年度終止查詢另以 HTTP 200 重抓，回應 SHA-256 全部與首輪原件相同；這六份重查沒有提供 Content-Length 標頭。TWSE 現況名錄重查收到 947-byte HTML 而非 JSON；檔案已保留於 run 的 `verification/`，但驗證器在解析前未保存 HTTP 狀態，因此原始 TWSE 名錄本文雖可解析為 1,099 列，首輪與重查的 HTTP 狀態仍未知。收據中的六個年度本文有重查狀態與雜湊佐證；TWSE 現況名錄的傳輸資格仍較弱。

此產物只是基於現況名錄與 2024–2026 終止清單的**候選上市狀態表**。它沒有歷史轉市場、合併、代碼重用、前後身關係、cutoff 時的公司名稱、停牌／處置／分盤狀態或法律申報義務分母，因此不能稱為已確認可交易 universe；也沒有正式 DB 寫入、PIT 時鐘證明或 ML 資格。若把它用於正式資料集，仍須逐項補身份沿革與來源當時可得時間，並另外取得歷史交易限制證據。

<a id="2026-11-06-issuer-candidate-recapture"></a>

#### 2026-11-06 2024-Q2 名錄候選重新擷取與試建

使用者核准範圍內另建一批新 run，保留前一批檔案不覆寫。擷取現況名錄與年度終止查詢時，每份回應上限 16 MiB、合計上限 256,000,000 bytes、30 秒 timeout、零重試。11 次 GET 全部 HTTP 200，合計 2,446,947 bytes；8 份原件用於試建，另 3 份 TWSE RWD `date=2024/2025/2026&response=csv` 回應各 8,312 bytes 且 SHA-256 完全相同，因此不作年度篩選輸入。後續改用 TWSE 官方終止上市頁的 `selectYear=YYYY` 查詢取得年別 HTML 原件。獨立 read-only audit 與 root 逐檔核對 11 份 body、manifest 及 receipt 的 bytes／SHA-256 相符。

| 採用原件 | 回應 bytes | SHA-256 | 解析結果 |
|---|---:|---|---|
| TWSE 現況名錄 `t187ap03_L` | 1,332,380 | `9fa10d2ac58d12749559e87c05d8945b881e7338d267a3205b0817ea99784caf` | 1,099 列，代號唯一、掛牌日期有效 |
| TPEx 現況名錄 `mopsfin_t187ap03_O` | 1,079,425 | `31969a2b85c68a2be9709d0a5cf8cf326d9f75b331117c1666c1290f0dc31491` | 897 列，代號唯一、掛牌日期有效 |
| TWSE 終止上市 2024／2025／2026 | 1,850／1,862／2,053 | `fa3afab867fc18a3f5bcbbfaddaa798232de732edb14a0a7cc5cbac3db53f600`／`1fb135585d5a64524c5f4842cf6ef16e2bcf310261e335df380de6c00239ccc3`／`b42467ae93dc97c3230e58d571b7e6aadbba20e8ac9d51a237ce43466fdbeaf3` | 各年 3／3／4 列，日期均符合查詢年 |
| TPEx 終止上櫃 2024／2025／2026 | 1,630／1,287／1,524 | `49e42e87c6355828ab8ab7b974a07d02f36abceaf918efbb6c0ea68776cf6f22`／`5a9fa7ded68777ea68e0bf6ac09142374325c8c56dd9079f85ee296370127ebf`／`1baa7b38a0a0803ea485b51e671d3c80fe4d46f0552f3082d0ea68b12eebeacb` | 各年 8／6／7 列；請求指定 CSV，但實際 Content-Type 與 body 是 JSON；按原格式解析且日期均符合查詢年 |

原件分別位於 ignored 的 `output/historical_issuer_denominator_research/2024-Q2-pilot/issuer-candidate-20261106T131810Z-15a7db67/` 與 `twse-termination-ui-20261106T132045Z-6e40ae8b/`。TWSE 官方 RWD 三份同內容回應的 SHA-256 為 `bae57d5fd7f2a17050f4c69b78c488b76a29d915098653174824b3b91eb8f1ca`，只保留作不採用證據。來源—原件對照、capture run manifest／budget receipt 雜湊，以及採用與排除清單見同一試點的 `issuer-candidate-20261106T131810Z-15a7db67/analysis/source_provenance_index.json`（SHA-256 `bf29f0c648b29b8d53b5a6cf4b62bcc919215fcce54cdd80910f00bd4756ccb5`）。官方頁面與目錄：[TWSE 公司基本資料 OpenAPI](https://openapi.twse.com.tw/)、[TWSE 終止上市查詢](https://www.twse.com.tw/zh/listed/suspend-listing.html)、[TPEx 上櫃公司基本資料 OpenAPI](https://www.tpex.org.tw/openapi/)及[TPEx 終止上櫃查詢](https://www.tpex.org.tw/zh-tw/mainboard/listed/delisted.html)。

依 cutoff `2024-06-30` 試建 2,027 個市場－代號列，沒有重複鍵：1,825 個 `candidate_date_backed`、171 個現況名錄掛牌日晚於 cutoff 的排除、4 個 cutoff 前已終止的排除，以及 27 個 `unknown_continuity`。TWSE 為 1,017／82／10（日期支持候選／掛牌日晚於 cutoff／身份未知）；TPEx 為 808／89／4／17（日期支持候選／掛牌日晚於 cutoff／cutoff 前已終止／身份未知）。27 筆 unknown 都是 cutoff 後終止、但缺初次掛牌日的 term-only 列，未納入日期支持候選。候選 CSV 為 487,217 bytes，SHA-256 `b8e1db020864e77f58f4e26a9496db9a4522bf690e5c430c30b4885327874905`；同資料夾有 `analysis/candidate_summary.json`、`analysis/README.md` 與來源 provenance index。

這仍不是完整的 2024-Q2 universe：只查 2024–2026 終止資料會漏掉更早下市的證券；現況名錄日期與有限終止事件也不能證明 cutoff 時的身份連續、轉市場／合併／代碼承接、實際交易限制或 MOPS 法定申報義務。cutoff 是季末日，本批沒有驗證交易日曆或當日是否可交易。source available-at、正式 DB、PIT、ML 與實際可交易資格均未授予，正式資料沒有寫入。

#### 既有原件離線季度展開（候選集合，非分母）

只以本試點已保存的 TWSE／TPEx 現況名錄與 2024–2026 終止清單，在記憶體依 cutoff 重算季度集合；沒有網路請求、正式 DB 寫入、原件／候選檔寫入或測試。2024-Q2 的 TWSE／TPEx 分組與既有 CSV 完全相符（1,027／825，共 1,852）；1,996 個現況名錄上市日期均可解析並與既有候選表一致，終止列數也與試點摘要一致。下表是候選集合數量變化，不能解讀為已核實的 IPO／下市事件：

| 季度末 | TWSE | TPEx | 合計 | 相較前季候選集合增／減 | 僅有終止記錄、需連續性假設的列 |
|---|---:|---:|---:|---:|---:|
| 2024-Q2 | 1,027 | 825 | 1,852 | — | 27 |
| 2024-Q3 | 1,032 | 830 | 1,862 | +13／−3 | 24 |
| 2024-Q4 | 1,041 | 838 | 1,879 | +21／−4 | 20 |
| 2025-Q1 | 1,049 | 847 | 1,896 | +18／−1 | 19 |
| 2025-Q2 | 1,055 | 853 | 1,908 | +13／−1 | 18 |
| 2025-Q3 | 1,064 | 855 | 1,919 | +16／−5 | 13 |
| 2025-Q4 | 1,073 | 874 | 1,947 | +30／−2 | 11 |
| 2026-Q1 | 1,080 | 881 | 1,961 | +16／−2 | 9 |
| 2026-Q2 | 1,089 | 891 | 1,980 | +22／−3 | 6 |
| 2026-Q3 | 1,095 | 893 | 1,988 | +12／−4 | 2 |

在嚴格解讀下，每季「候選合計」中扣除「連續性假設列」才是有現況名錄掛牌日支持的候選列；連續性假設列應標為 `unknown/continuity-unverified`，不能當作已確認成員或直接排除。2024-Q2 的 27 筆（TPEx 17、TWSE 10）均無 `listing_date_from_current_roster` 與 `listing_date_raw`，各自都有 `initial_listing_date_not_present_in_termination_source`。TPEx 17 筆終止原因只有交易規則條文引用，TWSE 終止原件只有終止日、公司名、代號，均沒有明示初次掛牌日或前後身關係。

對這 27 個代碼另以正式 `daily_prices` 唯讀按代碼聚合，27/27 在 2024-06-30 前有正成交量日行情列；最早觀測日範圍為 2014-01-02 至 2024-05-15，每個代碼最後一筆 cutoff 前行情日期落於 2024-02-05 至 2024-06-28。這支持「曾有交易觀測」，但 `daily_prices` 沒有市場欄、逐列來源版本或歷史可得時間，也不能證明指定季度末的上市狀態或同碼公司的身份連續性；不能因此把 27 筆由 unknown 改為確認成員。

對四個同代碼且新市場掛牌日與舊市場終止日相同的記錄，現行另一市場名錄給出 `5236` TPEx→TWSE（2026-07-16，同名）、`6589` TPEx→TWSE（2025-07-21，同名）、`8908` TPEx→TWSE（2026-10-16，同名）、`6423` TWSE→TPEx（2026-01-22，名稱不同）等轉市場線索；原始欄位沒有直接聲明公司身份連續，故只標 `transfer-suspected`。另有 `1701`→`3716`、`6288`→`3717` 同日掛牌／終止的名稱關聯線索，也未證明前後身。這些都是候選身份線索，不得作為已核實的歷史沿革。

僅靠終止記錄納入的列沒有原始上市日；方法假設它們在各季度末之前已上市，因此可能把季度末之後才上市、其後已終止的代碼納入較早季度。這些原件仍無法處理市場轉換、合併、代碼重用、前後身、停牌／實際可交易資格、歷史公告可得時間或法定申報義務。最初的季度表只有記憶體重算；2026-11-06 已新增可重現的離線候選產生器，具名輸出及限制見下節。這些季度數仍是有限原件的候選重建，不能視為完整歷史 universe。

<a id="2026-11-06-offline-issuer-quarter-candidate-builder"></a>
##### 2026-11-06 可重現離線季度候選產生器

[build_historical_issuer_quarter_candidates.py](../../scripts/build_historical_issuer_quarter_candidates.py) 固定使用本 pilot 的 provenance index，先核對兩份捕獲 manifest、兩份 budget receipt、11 個 response body 的 URL／HTTP 200／bytes／SHA-256，再解析兩份現況名錄與 2024–2026 六份終止查詢。TWSE 與 TPEx 現況名錄各有 1,099／897 列，來源出表日為 2026-11-05／2026-11-06；三份內容完全相同、沒有年別篩選效果的 TWSE RWD 回應排除不用。全部採用原件及排除原件的 bytes／hash 均與 provenance index、manifest 相符。

執行命令：`.\.venv\Scripts\python.exe scripts\build_historical_issuer_quarter_candidates.py`（從 repo 根目錄執行）。最新 run `quarterly-candidate-20261106T152043Z-bf29f0c6` 以零網路請求、零正式 DB 寫入，產生 2024-Q2 至 2026-Q3 共 10 季、20,270 列；`(quarter, market, code)` 皆唯一，2024-Q2 的 2,027 個市場－代碼均與重新擷取 CSV 相符，候選／非候選分類差異為 0，且將原來源分類中 171 筆晚掛牌 episode 排除及 4 筆 cutoff 前終止 episode 排除全部提升為歷史身份未知。輸出 CSV 為 6,539,567 bytes，SHA-256 `f11677dbde49d815df62b8523b00b468df3fc1a9beff778f3f33e35e5007882d`；summary 與 manifest 讀回 hash 一致，formal DB／PIT／ML／實際可交易／既往掛牌歷史旗標均為 false。summary 另列每季 observed market-code key count，並明確標示這是來源可觀測鍵數、不是實際歷史分母。產生器確認 `quarterly-runs` 位於核准的 BaldrStorage 實體 pilot 目錄，拒絕路徑逃逸並以 create-only 建立新 run。忽略目錄輸出位於 `output/historical_issuer_denominator_research/2024-Q2-pilot/quarterly-runs/quarterly-candidate-20261106T152043Z-bf29f0c6/`。

2024-Q2 有 1,825 筆 `candidate_date_supported`、202 筆 `unknown_continuity`、0 筆可按代碼確定排除；捕獲的 2,027 個代碼鍵全列為候選或未知。原始來源分類中的 171 筆晚掛牌 episode 排除及 4 筆 cutoff 前終止 episode 排除均提升為身份未知。2026-Q3 有 1,986 筆日期支持候選、41 筆身份連續性未知，捕獲的 2,027 個代碼鍵同樣全列為候選或未知。表格每列標示 `retrospective_reconstruction=true`、來源擷取觀測日與 formal DB／PIT／ML／實際可交易／`prior_listing_history_verified` 旗標為 false。晚於 cutoff 的現況掛牌日，以及只有 cutoff 前終止事件而缺掛牌／重掛歷史的列，均保留為未知；有限來源不能證明同市場代碼在 cutoff 時沒有其他 episode。日期支持只表示現況名錄日期和有限終止查詢符合候選規則；2026-11-06 的現況資料回看歷史季度，並非當時可得資料。季度末沒有核對是否為交易日；2024 年以前下市證券、轉市場、合併、代碼重用、歷史交易限制與法定申報分母仍未解，不能把此表直接當 ML universe 或標籤資料。

因此，開始任何 ML 前仍須先完成 P0 的歷史 universe、價格／日曆來源時鐘、公司行動／交易限制與可用標籤流程；是否補完 P1/P2 取決於先定義的特徵範圍。這個分層只讓阻塞與可延期項目清楚可追，不把候選或有限樣本升格為資料接受。

<a id="2026-11-05-recommendation成熟度新日期投影"></a>

### 2026-11-05 Recommendation outcome 成熟度新日期投影

本節是在既有 2026-11-04 outcome receipt 之後，以 2026-11-05 `daily_prices` 進行唯讀日期成熟度投影；不代表 outcome 資料庫已重算。正式庫仍有 286 個推薦事件，其中 215 個完全沒有 outcome row，71 個事件各有 H5／H10／H20／H60 四列，共 284 列。已存列狀態為 140 `ready`、2 `missing_price`、142 `insufficient_future_data`；140 個 ready 列全部為 `data_quality=degraded`，且帶有 `corporate_action_source_not_ingested` 與 `trading_restriction_source_not_ingested` 警告。兩個 missing-price row 的精確目標日行情列存在，但收盤價為 NULL／無效，不能以其他日期或成交欄位代替。

對 215 個尚未建立 outcome 的事件，以已保存 2026 年 TWSE 年曆與 2026-10-23 臨時休市證據按官方計畫 session 對齊目標日，並以 2026-11-05 正式日線逐鍵確認唯一、數值且大於零的收盤價：H5、H10、H20 各 215/215；H60 為 36/215，另 179 筆目標日在 2026-11-06–12-09。事件日基準價為 215/215 唯一有效，因此有 **681 個 horizon 目標價**具備進入隔離候選標籤流程的基本價格條件；這不是已計算的報酬或已建立標籤。

<a id="2026-11-06-h60-maturity-refresh"></a>

#### 2026-11-06 H60 已保存事件唯讀成熟度更新

以 `query_evidence_events` 重新確認 2026-07-30 至 2026-09-09 的 `recommendation_included` 事件仍有 **215 個且 0 個 outcome row**；使用現有 TWSE 2026 annual calendar cache、`network_fetch=false`，依 `OfficialMaturityCalendar` 只更新 H60 預定目標成熟度。結果為 **43/215 `planned_reached`**、**172/215 `planned`**，沒有 annual-calendar `waiting_for_calendar`；已到期目標日期為 2026-10-29 至 2026-11-06，待到期預定日期為 2026-11-09 至 2026-12-09。唯讀 SQLite 對 43 個事件－目標配對確認 **43/43** 都連到唯一的正式日線鍵且收盤價大於 0；這 43 個配對包含 **39 個不同代碼／日期鍵**，因不同事件可指向同一日線鍵。這只是日期與價格鍵覆蓋，不是 outcome 報酬計算或標籤建立。

日曆狀態仍是 `annual_plan_only`；臨時休市快取對未來事件的涵蓋未知，所以 2026-11-09 之後日期是依 annual plan 排定，若有新增臨時休市公告可能改變。H5／H10／H20 的價格覆蓋仍沿用上方 2026-11-05 讀回數字，這次沒有重算它們。215 個 outcome row 仍未建立，本次未寫 DB、重算 outcome、回填價格或授予正式／ML 資格。

71 個已存事件的 outcome `data_as_of_date` 仍停在 2026-11-04。以 11-05 價格讀回的 maturity projection 為：H5 有 56 個有效目標價、1 個無效、14 個未到期；H10 為 42 個有效、1 個無效、28 個未到期；H20 為 43 個有效、28 個未到期；H60 全部未到期。H60 中 43 個計畫日落在 2026 年、28 個因本機沒有 2027 官方年度交易日曆而維持 calendar-unknown。此投影只驗證價格鍵與日期狀態，沒有計算 return、建立／回填 outcome 或授予正式 ML 資格；`daily_prices` 仍無逐列 `source_version`／`available_at`。

<a id="2026-11-06-official-market-event-candidate-capture"></a>

### 2026-11-06 官方市場事件候選補抓與 Forward 警告窗口比對

依核准範圍，以候選-only、prospective bounded publication 擷取 TWSE `TWTAWU` 停復牌、`TWT49U` 除權息結果、`TWTAUU` 減資結果，以及 TPEx `sprcHis` 停復牌；每類各查 2025、2026 年，合計 8/8 個 HTTP 200 回應、6,222 個 canonical event candidates、raw response 共 678,564 bytes，低於 64,000,000-byte 上限。2026 查詢截至本次擷取截止日。補充收據記錄 stream cap guard 已啟用；root postcapture readback 核對 raw 原件 hash／長度及索引／manifest hash 鏈結通過，獨立 metadata audit 未重讀 payload。postcapture assertion 曾把合法 classification `ok` 誤判為錯誤，故 retry-inclusive 傳輸總 bytes 未持久保存，不能以 raw bytes 代替累計下載量。收據與候選原件位於 ignored `output/official_market_event_research/label-window-2026-09-to-10-22/runs/official-market-events-aeab03ab7b3fa11eb4aac2f1/`。

只以 canonical event metadata（未讀 raw response 內容）比對既有 19 個 Forward 警告列：2026-09-18 的 7 個代碼，窗口至 10-21；2026-09-21 的 12 個代碼，窗口至 10-22。以同代碼且 `event_at` 或 `effective_at` 落在訊號日到目標日（含首尾）為候選規則，四類來源共 0 個窗口命中；矩陣列出 19 列、16 個不同代碼，摘要與 CSV hash 見同 run 目錄的 `candidate_label_warning_match_summary.json` 與 `candidate_label_warning_match_matrix.csv`。這表示**本批四類來源的這些日期窗口沒有找到候選事件**，不證明窗口內沒有事件；處置／變更交易、全額交割、漲跌停鎖死等類別未擷取，TPEx 來源也不能代替 TWSE 來源。19/19 outcome 的 `corporate_action_source_not_ingested` 與 `trading_restriction_source_not_ingested` 共 38 個警告仍開啟，警告解除 0；未寫正式 SQLite、未改 outcome、未取得 PIT／ML 資格。獨立稽核僅核對 metadata、檔案長度及 manifest／索引 hash 鏈結，未呼叫網路、讀 raw payload 或碰 DB。

<a id="2026-11-06-event-history-query-preflight"></a>

#### 2026-11-06 官方市場事件歷史查詢介面預檢

本次只查官方 OpenAPI schema、政府資料開放平台 metadata、交易所查詢頁與網站條款；沒有呼叫新資料 endpoint、送出日期查詢、匯出或下載候選原件。

- **TWSE OpenAPI schema**：官方 Swagger 對 `/announcement/punish`、`/announcement/notice`、`/announcement/notetrans`、`/exchangeReport/TWT85U`、`/exchangeReport/TWT84U` 均列 `No parameters`。因此這些文件化 endpoint 沒有日期或代碼篩選參數；schema 也未列歷史保留範圍或更新時鐘，不能據此對 2026-09-18..2026-10-22 發出有界歷史請求或證明歷史完整。[TWSE OpenAPI Swagger](https://openapi.twse.com.tw/v1/swagger.json)
- **TWSE 網頁查詢候選**：公布處置及公布注意頁提供日期區間與 CSV 匯出，頁面標示資料自 2001-01 起；變更交易頁提供資料日期查詢，標示自 2004-12-24 起。這些是 UI 查詢能力，不表示 OpenAPI 有相同參數，也不證明來源公告時間或歷史 PIT。[公布處置](https://www.twse.com.tw/zh/announcement/punish.html)、[公布注意](https://www.twse.com.tw/zh/announcement/notice.html)、[變更交易](https://wwwc.twse.com.tw/zh/trading/twt85u.html)
- **TPEx OpenAPI 與網頁查詢候選**：官方目錄列出 `tpex_cmode`、`tpex_disposal_information`、`tpex_trading_warning_information` 及 `tpex_spendi_history`；本次查詢端無法讀取 OpenAPI Swagger（403），故其精確參數、歷史保留與更新時鐘仍未知。官方網頁顯示：上櫃處置可查日期區間（2003-09 起，2002-02..2003-08 另有歷史查詢）、注意股票可查日期區間（2002-02 起）、變更交易／分盤／管理／停止交易按資料日期查詢（2008-04-09 起，2005-06..2008-04-08 另有歷史查詢），暫停／恢復交易歷史頁按年份查詢。這些只證明 UI 提供查詢入口，不證明每期原件完整或可得時鐘。[TPEx 處置](https://www.tpex.org.tw/zh-tw/announce/market/disposal.html)、[TPEx 注意](https://www.tpex.org.tw/zh-tw/announce/market/attention.html)、[TPEx 變更交易等資訊](https://www.tpex.org.tw/zh-tw/mainboard/trading/info/altered.html)、[TPEx 暫停／恢復交易歷史](https://www.tpex.org.tw/zh-tw/announce/market/halt/historical.html)
- **Open Data 與下載方法界線**：政府資料開放平台將 TWSE `29082`（處置）、`11760`（變更交易）、`33999`（注意累計異常），以及 TPEx `11396`（處置）、`11395`（注意）、`11736`（變更交易等）、`48665`（歷史暫停／恢復交易）列為免費且採政府資料開放授權條款第 1 版的候選資料集。[TWSE 29082](https://data.gov.tw/dataset/29082)、[TWSE 11760](https://data.gov.tw/dataset/11760)、[TWSE 33999](https://data.gov.tw/dataset/33999)、[TPEx 11396](https://data.gov.tw/dataset/11396)、[TPEx 11395](https://data.gov.tw/dataset/11395)、[TPEx 11736](https://data.gov.tw/dataset/11736)、[TPEx 48665](https://data.gov.tw/dataset/48665)。但這些 metadata 沒有核實歷史保留、可得時鐘、回應大小，亦不能單獨證明交易所網頁的日期篩選 CSV 與 Open Data 資源完全相同。TWSE 與 TPEx 網站條款均限制未經同意的自動程式／爬蟲下載；兩交易所條款均對授權由政府資料開放平台提供公眾使用的資料列有例外。此例外支持平台授權的精確資料資源，不足以推定未登錄的頁面端點、額外查詢參數或歷史範圍也已授權；須逐一對照資料集與擷取方法。[TWSE 網站條款](https://www.twse.com.tw/zh/terms/use.html)、[TPEx 網站條款](https://www.tpex.org.tw/zh-tw/gtsm_disclaimer.html?l=zh-tw)

因此目前可確認存在目標日期範圍內的官方 UI 查詢入口，但尚未核定合法的批次擷取方式、實際回應大小與完整性，也沒有新資料原件。後續若要補這批事件，需另定精確來源／日期／byte cap，並只存隔離的 candidate 原件；不能因 Open Data 標記就把未知的 UI 批次下載方法視為已核准。

官方 E-Shop 歷史產品是可能的付費替代線索：TWSE `TWT85U`「變更交易」自 2017-08-11 起、每日 22:30 產製，內用 NT$500／月；TWSE `T97`「漲跌幅度表檔」自 2014-01-06 起、每日 23:30，含漲跌停價、交易方式及注意／處置欄位，頁面標為次一交易日參考，內用 NT$1,500／月；TPEx `DISPOSAL_INFORMATION.CSV` 自 2019-02-14 起、每日 22:00，內用 NT$3,000／月；TPEx `T30_FULL_DELIVERY.CSV` 自 2026-06-26 起、每日 07:50，內用 NT$500／月。[TWSE TWT85U 商品頁](https://eshop.twse.com.tw/zh/product/detail/036982f02fbb4d1a805024d5e72d7e17)、[TWSE T97 商品頁](https://eshop.twse.com.tw/zh/product/detail/75ce5fd1ad574df49ad9ff82209ca837)、[TPEx 處置資訊商品頁](https://eshop.tpex.org.tw/en/product/detail/2c92e013922929930192b2923ce703fd)、[TPEx T30 商品頁](https://eshop.tpex.org.tw/en/product/detail/2c92e0139ebeb951019f0365eae50015)。商品頁均列訂購費用與內部使用限制；T97 的每日參考狀態不能當成逐筆漲跌停鎖死事件。這些付費產品仍在 Owner Deferred 範圍，本任務沒有訂購或下載，也未確認其完整條款、所需訂購月數或總費用；即使 UI 頁面提供日期查詢，實際回應大小、完整性與獲准的批次擷取方法仍待核，不能據此啟動新批次。

<a id="2026-11-06-tpex-open-data-event-preflight"></a>

#### 2026-11-06 TPEx Open Data 事件資源與查詢參數後續核對

政府資料開放平台的 TPEx 注意資訊資料集 [11395](https://data.gov.tw/dataset/11395) 與處置資訊資料集 [11396](https://data.gov.tw/dataset/11396) 都標示為每日更新、免費、CSV 原始資料及政府資料開放授權條款第 1 版；[授權條款](https://data.gov.tw/license)允許不限目的、免授權金利用，但要求標示提供機關與資料來源。TPEx [網站使用條款](https://www.tpex.org.tw/zh-tw/gtsm_disclaimer.html?l=zh-tw)也將經授權由政府資料開放平台提供公眾使用的資料列為網站自動下載限制的例外。這支持使用平台登錄的精確資源，不自動延伸至其他 URL 或擴充參數。

平台的注意資料資源連結指向 `/www/zh-tw/bulletin/attention?response=data`，處置資料資源連結指向 `/web/bulletin/disposal_information/disposal_information_result.php?l=zh-tw&o=data`。資料集 metadata 未列歷史日期範圍或可得時鐘，這些資源 URL 也沒有日期區間參數。交易所 UI 頁雖有日期起訖欄、全市場選項與 CSV 匯出按鈕，但全市場選項的實際 query value 未確認；已索引的 `type=code` 只證明個股查詢，不可推定全市場值。兩個資源端點是否接受起訖日期、`data` 回應格式及歷史涵蓋皆為 **unknown**，本次沒有呼叫端點或下載原件。故 TPEx 日期篩選歷史事件候選仍未採集；11395／11396 後續只補抓當前快照，未回填日期區間；付費 E-Shop 產品維持 Owner Deferred。

<a id="2026-11-06-tpex-open-data-event-candidate-capture"></a>

#### 2026-11-06 TPEx Open Data 當前快照候選擷取

依這批 candidate-only 範圍，對政府資料開放平台登錄的 TPEx 注意 `11395` 與處置 `11396` 資源各發出一次 GET；沒有附加日期、全市場或其他 UI 參數。每份回應上限 16 MiB、全批上限 32 MiB、timeout 30 秒、零重試。兩份均 HTTP 200，回應 Content-Type 為 `application/csv;charset=utf-8`，最終 URL 與登錄資源 URL 相同；合計保存 19,054 bytes，低於上限。

| 資料集 | bytes | raw SHA-256 |
|---|---:|---|
| TPEx 注意 `11395` | 11,305 | `46867e92e8748e49b232c68ee47a616539d99c56bb54e9df868d9768990d67e5` |
| TPEx 處置 `11396` | 7,749 | `93252424908d76d44f20102b427213ae9a7a366eff02ab909b0b9e8f5e27c5bc` |

原件、逐來源 receipt、manifest 與總量收據保存在 ignored 的 `output/official_market_event_research/label-window-2026-09-to-10-22/runs/tpex-open-data-20261106T124612Z-b06d6e7a/`。Root 與獨立唯讀稽核逐檔重算 bytes／SHA-256，並確認兩個來源、請求次數、零重試及總量都與 receipt 一致。初始 `capture_budget_receipt.json` 的 `sum_curl_size_download` 數值是以落盤 bytes 聚合；兩份個別 receipt 的 curl `size_download` 也分別記錄 11,305 與 7,749，總和同為 19,054。`capture_budget_receipt_correction.json`（SHA-256 `bf7fb2488803eab2cec924ad1f56a37922698eb9f2c0e53e29c6912b82d3d335`）說明這項計算基礎；初始總量 receipt SHA-256 為 `4f0cc6c7cf7f540c7499f69b867ded58742d18860c1a369be526e74dd89c824a`；初始 receipt 與 raw bytes 均未改寫。

這是 2026-11-06 取得的目前資源快照，不是日期篩選的歷史事件資料。雖然資料集 metadata 標示每日更新，仍沒有核實歷史保留或逐事件首次可得時間；擷取當下尚未解析 payload。後續的[metadata-only 窗口比對](#2026-11-06-tpex-current-snapshot-window-crosscheck)沒有找到候選命中，但不構成歷史事件缺席證據。故既有 19 個 outcome 的 38 個公司行動／交易限制警告仍全部開啟，警告解除 0；正式 SQLite／outcome 寫入 0，`source_available_at`、歷史完整性、PIT 與 ML eligibility 均維持 unknown／false。付費 E-Shop 產品仍為 Owner Deferred。

<a id="2026-11-06-tpex-current-snapshot-window-crosscheck"></a>

#### 2026-11-06 TPEx 當前快照 metadata-only 窗口比對

只讀取兩份候選 CSV 的代號、公告日期與處置期間欄位，未檢視或輸出價格、本益比、事件原因或處置內容。注意快照有 52 列、41 個唯一代號；代號與公告日期均有效，公告日期範圍為 2026-11-05 至 2026-11-06。處置快照有 8 列、7 個唯一代號；代號、公告日期與 8 組處置期間均有效，公告日期為 2026-10-28 至 2026-11-04，處置期間端點範圍為 2026-10-29 至 2026-11-11。

依同代號、公告日期落在含首尾訊號日至目標日，或處置期間與窗口重疊的規則，比對原有 19 個有效 Forward warning windows，結果為 **0/19 個窗口命中、0 組事件－窗口配對**。這僅表示 2026-11-06 的現況快照無符合候選；不能推論過去窗口沒有事件，也不解除任何既有 warning。38 個來源警告仍全數開啟，來源歷史完整性與逐事件可得時間仍 unknown；正式 DB、outcome、PIT 與 ML eligibility 均未變。

<a id="2026-11-06-twse-disposition-attention-candidate-capture"></a>

#### 2026-11-06 TWSE 處置與注意資訊候選窗口補抓

依已核准的候選-only 範圍，使用 TWSE 公布處置與公布注意查詢端點，各查 2026-09-18 至 2026-10-22 一個日期區間；每個回應上限 16 MiB、全批上限 64 MiB、零重試，原件只存 ignored 候選目錄。兩個請求均 HTTP 200，合計 **169,783 bytes**：處置資訊 41 列、注意資訊 438 列。原件 SHA-256 分別為 `4bb909f71dbf5c644afc756c78791c5385dee58de51ff7dc3b547c2da7505525` 與 `ae3767a846cb97acd17c4e326496f16be4b59a351e19d956680500a9565150a0`；capture receipt SHA-256 為 `2973778b2b4d7cad214e73de1b2af5ddd155b248221519aa0ccbe8ee64e578f4`。readback 逐檔核對 bytes 與 SHA-256 均相符。收據與原件位於 `output/official_market_event_research/label-window-2026-09-to-10-22/runs/twse-ui-window-20260918-20261022-20261106T093038Z-331d937e/`；本次使用限量隔離採集，不使用預設 `formal_historical` 且無 response byte cap 的既有正式事件 collector。

以同代碼為條件，比對原有 19 個 Forward warning windows；公布日／注意資訊日期落在訊號日至目標日的含首尾區間，或處置有效期間與該區間重疊，即列為候選。479 列原件中找到 **5/19 個窗口、14 筆候選列**（13 筆注意資訊、1 筆處置資訊），涉及 4 個代碼。這只是代碼與日期的候選相符；注意資訊不等於處置或標籤因果證據，也沒有驗證其對價格結果的影響。比對矩陣 SHA-256 為 `6ba65a40e595e4ce14dde4afaaa8100cbf1eb306d5f3fd9db21195564e28668f`，摘要 SHA-256 為 `ffaa92cfd9a916b4a46372d737dcbcd500783c9262269e83534bd36025fd8040`，兩者在上述 run 目錄。

原有 19 個 warning windows 的 `corporate_action_source_not_ingested` 與 `trading_restriction_source_not_ingested` 共 **38 個警告仍全數開啟**；警告解除 0、正式 SQLite 寫入 0、outcome 未改、正式來源未接受，PIT／ML 資格不變。receipt 只記錄 2026-11-06 的首次觀測時間，不能回推事件歷史首次可得時間；來源完整性仍未知。本段 TWSE 窄窗口補抓完成時，TPEx 日期篩選窗口仍未採集；其 11395／11396 當前快照在後續批次才保存，不能代替歷史窗口資料。變更交易、全額交割、漲跌停鎖死及其他來源類型仍未完整覆蓋。

### 2026-11-09 TPEx 當前處置快照對正式 outcome windows 交叉核對

重用既有官方 TPEx 政府開放資料 11396 擷取原件（不另發 HTTP 請求），把 8 筆當前處置列與正式 Evidence DB 中 645 筆 H5／H10／H20 outcome target windows 比對。target 覆蓋 215 個事件、日期 2026-08-06 至 2026-10-12；快照列有效期間最早自 2026-10-29 開始、最晚至 2026-11-11。按相同代碼且有效期間與 outcome window 重疊的規則，結果是 **0/645 列、0/215 事件命中**。原件 SHA-256 `93252424908d76d44f20102b427213ae9a7a366eff02ab909b0b9e8f5e27c5bc`，HTTP 200／Date `2026-11-06 12:46:16 GMT`；metadata 為[政府資料開放平台 dataset 11396](https://data.gov.tw/dataset/11396)，請求 URL 為 TPEx 官方處置資訊 CSV。資料集是目前資源快照；歷史涵蓋與逐事件首次可得時間皆未核實。交叉表 `.codex_task/tasks/nonml/root/tpex_disposition_outcome_window_crosswalk_20261109.json` SHA-256 `54d09c9c92351af970f4de2be62ae000625cdd66a34d8aa0c88ed0c62671a197`，並保留目前命中列和比對區間。

**判讀界線**：0 命中只代表目前快照的有效期間晚於 645 列的目標窗口；不能推論歷史窗口沒有事件。原 645 列的公司行動／交易限制來源警告仍保留，38 個來源警告仍全數開啟；本次沒有修改 outcome、正式 DB、PIT 或 ML 資格。TPEx UI 日期區間查詢是另一來源路徑，歷史保留、授權及可得時鐘仍待核，沒有用它或第三方來源替代目前證據。

#### 2026-11-10 TPEx 官方歷史處置頁候選窗口對照

為補足上述「當前 11396 快照 0 命中」不代表歷史無事件的限制，另將 TPEx 官方日期區間頁查詢 `2026-08-06` 至 `2026-10-12` 的完整 rendered text（95,182 UTF-8 bytes）保存在 `.codex_task/tasks/nonml/root/tpex_disposal_outcome_window_candidate_20261110/source_page_complete_rendered.md`，SHA-256 `37d9357380faf35c74ac054c22ff35836d8ea4eea31e581827f87ab08b0f5a04`；官方頁聲明自民國 92/09 起提供處置資料，擷取 `extract_99b4c3c7f34daa62bc92169648a157c2`，日期粒度 UTC 2026-11-09。直接 HTTP 再取原件於 2026-11-09T20:11:16Z 因 DNS 失敗，沒有 status／headers/raw response bytes；該頁文字只作候選歷史證據，不是原始 HTTP custody，也沒有逐事件 contemporaneous available_at。

精確比對 645 個正式 H5／H10／H20 視窗（215 事件、`2026-08-06` 至 `2026-10-12`）後，178 列來源事件中有 **5 個窗口／2 個推薦事件**落入 TPEx 處置有效期間：`3490`（公告 08-19、處置 08-20 至 08-26）命中 H5/H10/H20；`3234`（公告 08-25、處置 08-26 至 09-01）命中 H10/H20，H5 target 08-25 不命中。細節、逐列 outcome ID 與限制見 candidate [crosswalk receipt](../../.codex_task/tasks/nonml/root/tpex_disposal_outcome_window_candidate_20261110/crosswalk_receipt.json)，SHA-256 `5095f6eb1671a0aa25bdd440990b3ac63f4abb97368fadfdb72f41570b1244f19`；HTTP 限制收據 SHA-256 `0ca13f0ff83221f4c5e8baa097457f41a20c9011770545f04f938b0a243ac386`。這只涵蓋 TPEx 處置事件類別，無法證明其他 TPEx 限制、TWSE 限制、停復牌或公司行動的存在／不存在；5 個命中列仍 `ready/degraded` 且公司行動／交易限制警告保持開啟。未更新正式 outcome、未解除警告、未授予 source acceptance 或 PIT。

<a id="2026-11-06-paper與持倉健康coverage"></a>

### 2026-11-06 Paper 與持倉健康 coverage

這是截至台灣決策日 2026-11-06 的本機 artifact 與正式 F: Paper DB 唯讀盤點；沒有讀取真實券商帳戶、沒有抓取來源或改寫 DB。

| artifact | 最新 coverage | 狀態與限制 |
|---|---|---|
| 正式 F: `paper_portfolio.sqlite` | 27 snapshots（2026-07-12–2026-09-07）、81 position rows；最新 snapshot 3 positions | `source_result_id`、cash、total value 和位置數量／標記價／市值／權重欄位缺值均為 0；但資料停在 9/07。 |
| Repo 隔離 candidate trade ledger | 8 個候選事件，2026-09-08 單日：6 filled、1 partially-filled、1 rejected | 8 個 `fill_id` 與 8 個 `source_event_id` 唯一；receipt 明示 `candidate_only=true`、`formal_credit=false`、`execution_event_time_proven=false`。唯一缺值在 rejected row 的 `fill_price` 與 `execution_gap_bp`；不能當作正式成交帳本。 |
| Position-health read model | 最新 `as_of_date=2026-10-20`、6 positions | status=`fresh` 只表示該次 10/20 refresh；`source_available_at=null`，仍有身份未證明、entry lineage 未驗證警告，沒有 11/06 baseline。 |
| Repo 隔離 Paper candidate | 台北決策日 2026-11-06；repo 副本 46 snapshots、192 position rows，最新 snapshot 6 positions | producer status=`passed`、preopen coverage 與 calendar validation 通過，但 `candidate_only=true`、`formal_credit=false`、`broker_execution=false`、`auto_rebalance_allowed=false`、`writes_D_source=false`。seed source 與現有 F source 的 hash 相符；較早 D source continuity 未證明。 |

此 11/06 candidate 的 snapshot semantics 為 `preopen_t_minus_one_mark_to_market`，T-1 資格診斷日期是 2026-11-05。狀態 artifact 未包含相同 Scheduler instance 的 PID、trigger、time window 與 exit receipt，因此自然排程歸因為 unknown；不能只憑 `status=passed` 宣稱排程已驗收。repo candidate ledger 僅有 2026-09-08 的 8 個隔離候選事件。後續正式 Paper DB 讀回確認預設 execution ledger 路徑不存在且 `PAPER_EXECUTION_LEDGER_DB` 未設定；故不得把這 8 個事件描述為 formal ledger rows，詳見下方 2026-11-09 正式資料讀回。

目前 Position Health 不能隨新 Paper snapshot 一起視為更新。契約要求同一 stable `position_id` 的 snapshot 與 bounded filled-buy evidence、具名 thesis／invalidation contract、決策日以前可得的 PIT condition／Decimal metric artifact，以及驗證過的官方交易日曆；任一缺件都要保留 `unknown`／`degraded`。新版 Paper candidate 沒有同日 Health baseline，也沒有補出缺失的成交 lineage 或 thesis。

這些是 Paper／持倉 UI 與操作流程的來源新鮮度缺口，與正式 ML dataset 是不同資料域；日線／財報 PIT 限制分別見本 inventory 前述章節。後續若建立 Health proposal，限定在隔離 candidate output，先對齊 snapshot hash、position identity、成交 lineage、thesis、來源可得時鐘與 calendar。正式 F: Paper DB 與正式 Health 本次未更新，production scheduler 證據仍不完整，也未讀取或連接真實帳戶資料。

#### 2026-11-07 Paper Portfolio 摘要狀態與新鮮度文案

- Readiness `ready`／`partial` 由 blocker／warning 檢查決定，不判斷資料是否更新至今日。Paper 摘要標籤改為「資料核對（新鮮度請看日期）」，手冊同步要求依 snapshot、benchmark 與成本帳各自日期區間判讀；沒有新增 freshness 推論或改動資料讀取範圍。
- 受控 Windows Job 最終驗收：Paper readiness 摘要測試 **1 passed**、Update Workbench regression **105 passed**、Update validator **25 passed／4 skipped**、`portfolio_view.py` `py_compile` **passed**。Job limits 讀回為 8 GiB／12 processes；程序樹、child handles 均關閉，Job peak 最高約 1.60 GiB。第一輪的 Paper 測試斷言誤預期 `ready`，但 fixture 因缺 benchmark／成本帳而正確回傳 `partial`；同輪另有一筆 Update test 因暫存路徑過深觸發 Windows 路徑錯誤，validator 預設 log 路徑也遇到權限拒絕。修正斷言並改用系統 temp 與隔離 validator log 位置後完成重跑。原始輸出留在 ignored `.pytest-owned-temp/tasks/baldr-pre-ml-data-readiness-20261105-01/ui_copy_clarity_20261107/`。
- Repo-scope mypy 檢查 1,167 個來源檔，仍有 3 個既有錯誤：`app_module/task_scheduler_receipt_binding.py:314`、`app_module/gate2_operation_day_package.py:278`、`data_module/portfolio_ml_dataset_assembler.py:3642`；沒有修改上述檔案，也沒有 scoped diagnostic。此文案修正不更新正式 snapshot、ledger 或 Health freshness；既有資料日期與 candidate-only 限制維持不變。

#### 2026-11-09 3712 官方更正版本正式讀回

對 2026-10-12 MOPS 更正公告取得並驗證 `t05st01` 清單／詳頁原件後，使用精確 raw SHA 綁定的 `formal-availability.v2` mapping，追加 `3712/2026-01` 與 `2026-02` 兩列新來源版本。正式讀回分別為 864,154、424,909（新台幣仟元），公告日 2026-10-12、保守可得日 2026-11-10，品質 `observed`；舊 static snapshot 來源列未覆寫，仍保留原數值與 `degraded`。新版本不授予 2026-11-10 前 PIT 可見性，也沒有把 MOPS 更正詳頁稱為 F22 明細核驗。mapping 備份與 SQLite online backup 已保留；writer 驗證 SQLite 備份 `quick_check=ok`，正式 mapping／DB 逐筆讀回與 Job 收據見 [2026-11-09 月營收／季報缺件呈現](BALDR_MONTHLY_REVENUE_STATEMENT_GAPS_20261108.md#2026-11-09-3712-官方更正版本回填)。

<a id="2026-11-08-2330-q2-官方完整財報數值橋"></a>

#### 2026-11-08 2330／2026-Q2 官方完整財報數值橋

2330/2026-Q2 的 172 列候選曾有四項現金流差異。2026-11-08 改以 TSMC IR 官方完整英文合併財報（65 頁）逐行核對後，四列都找到精確的多行合計／淨額橋：A32230 = 應計費用及其他流動負債 −28,028,952 + 薪資及獎金應付款 +6,087,882 = −21,941,070；A32990 = 應計員工分紅及董事酬勞 +70,327,983 + 其他非流動負債 +102,502,167 = +172,830,150；B09900 = 衍生工具除列 −4,344,665 + PPE 政府補助 +590,398 = −3,754,267；C01200 = 公司債發行 +35,600,000 + 發行交易成本 −36,448 = +35,563,552。以上均為新台幣仟元、2026 上半年累計，與 T164 候選值相等；報表相關現金流明細在官方 PDF 第 7–8 頁。[完整官方財報](https://investor.tsmc.com/sites/ir/financial-report/2026/TSMC%202026Q2%20Consolidated%20Financial%20Statements_E_2.pdf)

此結果將四列的「內容數值差異」由未解更新為 exact aggregate/net reconciliation；它們不是 PDF 單列同名直接對應。特別是 C01200 必須保留交易成本扣除後的淨額語義。後續核對到台積電官方[財報目錄](https://investor.tsmc.com/english/financial-reports) 的 `2026 Six Months` 連至同一份完整英文合併財報（65 頁），且官方[財務日曆](https://investor.tsmc.com/english/financial-calendar)列出 2026-07-16 第二季結果說明會；官方[第二季發布稿](https://investor.tsmc.com/english/encrypt/files/encrypt_file/qr/phase4_reports/2026-07/887682617ea280c69ee0bbec7665804756464837/2Q26%2BEarningsRelease_WoG.pdf)亦標示 2026-07-16。這些網頁證據補強官方來源身分與日期，但 65 頁 PDF bytes／hash 尚未進入本機候選 custody。另有一份官方 IR 四頁財務報表 PDF 的固定下載收據（SHA-256 `a55d6aca73ba6246385d885fbb41a4efa55c92033cb644b48fda671814e0754f`；receipt SHA-256 `ffa03fef8a4dff69e152ee76b7a1ff74d7a3a1a14bb685c625e426be5affaab9`；Last-Modified `2026-07-15T03:22:12Z`），但該四頁候選仍標記 `candidate_only=true`、`source_use_accepted=false`，不能替代完整報表 bytes 或來源接受。完整報表 bytes/hash 與橋接公式／頁碼已於 2026-11-09 後續保存至本機 candidate receipt；candidate disposition、單一 numeric source-version／公告可得時間鏈及來源接受審查仍未完成；正式 `fundamental_statement_items` 不回填，仍為 0，PIT／Gate／ML 資格不變。Paper freshness 仍維持正式 DB 停在 2026-09-07、自然排程證據待核；不可用 candidate snapshot 抵正式資料。

<a id="2026-11-10-2330-q2-current-observations"></a>

#### 2026-11-10 2330／2026-Q2 current-observations 最新版本讀回

以 SQLite Inspector 唯讀重查 `fundamental_current_observations` 的 2330／2026-Q2 rows。歷史版本總計仍為 161 列、11 個來源版本；最新官方 MOPS current-HTML v3 捕獲提供 42 個不同項目：

| 報表 | 最新項目數 | period basis | basis_verified | aggregate_feature_eligible |
|---|---:|---|---:|---:|
| 資產負債表 | 16 | `period_end` | 1 | 0/16 |
| 綜合損益表 | 19 | `year_to_date_cumulative` | 1 | 0/19 |
| 現金流量表 | 7 | `unknown` | 0 | 0/7 |

最新各來源捕獲時間為 2026-10-05 01:03–01:05 UTC。這 42 個項目可作 current-only 呈現資料的存在證據，但現金流量報表基礎未核，全部 42 列均不具 aggregate feature eligibility；它們不是 172 列 T164 candidate 的逐列版本橋，不能替代正式 `fundamental_statement_items`、歷史 available-at 或 source acceptance。沒有寫入任何資料。

<a id="2026-11-09-formal-non-ml-gap-readback"></a>

### 2026-11-09 正式 SQLite 非 ML 缺口唯讀複核

依 `TWStockConfig` 設定（`DATA_ROOT` 未覆蓋，使用預設 `F:/Min/Python/Project/FA_Data`），以 `mode=ro` 開啟 `F:/Min/Python/Project/FA_Data/sqlite/twstock.db` 並設定 `PRAGMA query_only=ON`。本次讀回為 5,384,328 筆 `daily_prices`，最新日期 `20261106`；其中 1,916 筆四個 OHLC 全空，978 筆另有正成交股數，分布於 308 個代號／470 個日期。`fundamental_monthly_revenues` 有 251,232 筆 observed、719 筆 degraded；719 筆公告日全空。`2330/2026-Q2` 在正式 `fundamental_statement_items` 仍為 0 列、0 個 source version。這些數字與 Snapshot 相符，沒有新增可安全回填的逐鍵原件證據；本次未寫正式產品資料。

以同一受控唯讀腳本續查正式 Paper DB `F:/Min/Python/Project/FA_Data/output/paper_portfolio/paper_portfolio.sqlite`：27 snapshots，最新 `paper-main-20260907` 有 3 筆持倉，`cash=341000.00`、`total_value=487600.00`；預設 ledger `F:/Min/Python/Project/FA_Data/output/paper_execution_eod_replay/paper_trade_ledger.sqlite` 不存在，`PAPER_EXECUTION_LEDGER_DB` 未設定。這支持「正式 Paper 缺新鮮 snapshot 與 formal ledger path」的判讀，但不證明任何排程狀態。第一版擴充查詢因 scratch 腳本未設定 Paper connection 的 row factory 而退出 1，正式資料未變；原收據 `.codex_task/tasks/nonml/root/single_owned_qa_9fa1a6b4d7004cc080f451a0bfb6bd26/receipt.json` SHA-256 `83e85a1586479b6dd3704255ac8070b084e43825fb920a3073253389ce09c0b6` 保留。修正後最新版受控 Job receipt：`.codex_task/tasks/nonml/root/single_owned_qa_a33801e4f35c4ae1ab5b4fb36bae2f0b/receipt.json`，SHA-256 `76dd6d23a7836357fdb6ea91c66f7edac83ce7d487be0dd87db892e745c6d5df`；8 GiB／12 processes 上限讀回通過、剩餘 PID 0、handles 關閉。唯讀 SQL 腳本位於 `.codex_task/tasks/nonml/root/audit_formal_nonml_gaps.py`。本機 `HttpClient` 嘗試取得 TSMC IR PDF 時 DNS 回報 `No such host is known`；網頁 PDF 文字可供人工核值，但未取得本機 PDF bytes／SHA，不能完成 hash-addressed custody 或將候選列升為正式季報。

#### 2026-11-09 OHLC 全空鍵與既存月別原件交叉核對

在上述正式 SQLite 1,916 個四 OHLC 全空鍵之外，另核對既存候選目錄 `output/arena_missing_stock_open_recovery_20261108_v3/`。Root 以唯讀 SQLite Inspector 分兩頁讀回全部 1,916 個 `(日期, 證券代號)` 鍵（第一頁 1,000、第二頁 916；邊界分別從 `20140102/0058` 到 `20261106/5906`），並核對目錄 manifest／計畫原件：`query_plan_v3.csv` SHA-256 `a95810e18873e25b4eb192927bf796165852eafa1f4140f46463cc7ab6424e18`，`run_manifest_v3.json` SHA-256 `baf9b76d9d260af71222f5624485106aa0b08b8fb024e6c2fec525ef237457c1`；完整計畫有 5,184 個 symbol-month query groups。第一版只解析 7 個 JSONL 中 412 個 completed groups，曾報精確鍵交集 0；**該零命中結果已撤回**，因為解析器不支援 TWSE payload 使用的 top-level `fields/data` 結構。故此早期 412-group crosswalk 不能證明無命中或無正值；正確解析的全量結果待下方重算。候選原件採 2026-11-08／09 捕獲時間。

這些回應是 TWSE／TPEx 官方 afterTrading 月表候選，用於查歷史日與代號 OHLC；候選原件不是 formal daily-price custody，捕獲時鐘也不是歷史首次可得時間，尚未核實一般盤／零股 session 語義，故即使日後找到正值也須先做來源與價格口徑審查。本段為當時 412/5,184 groups 的進度紀錄；其餘 4,772 個 group 後續已完成擷取，結果與修正後解析狀態見下方 v3 追查。正式 SQLite 未寫入，產品資料與候選封包未修改。

2026-11-09 的初版 JSONL crosswalk 曾將可解析 response 與正式 1,916 個缺值鍵比對為 0 個精確鍵；**此零命中結論已撤回**：TWSE payload 使用 top-level `fields/data`，舊解析器只支援 `tables[].data`，因此該解析器不能證明無命中或無正 OHLC。用正確 payload shape 重做後，crosswalk `.codex_task/tasks/nonml/root/ohlc_month_query_crosswalk_20261109.json` SHA-256 `69e192121c69247126d56d35df012704c01c958de690e4bda6ee20f89f672a05` 驗證 2,583 個 unique raw response hash，mismatch 0；全部 5,184 query groups 均完成，但這個 query plan 只涵蓋 1,916 正式缺值鍵中的 **6 鍵／12 個 TWSE+TPEx market groups**。這 6 鍵的四 OHLC 原文全為 `--`，沒有正值，且已包含在 1,663 個本機日線 CSV 命中鍵中；相對該 CSV 封存交叉表的新增命中為 0。其餘 1,910 鍵不在此歷史月表 query plan 內，不能據此推論查無來源。正式 SQLite 未寫入。

#### 2026-11-09 推薦 outcome dry-run 嘗試

沿既有 `scripts/calculate_forward_outcomes.py --dry-run --windows 5,10,20,60` 唯讀試算全部推薦事件。受控 Job 在 600 秒期限到達時以 exit `124` 終止；receipt `.codex_task/tasks/nonml/root/single_owned_qa_a8567626c9054dc0a81673ea832b225e/receipt.json` 記錄 Job 剩餘程序為 0、Job／process handles 關閉、mutex 釋放，正式產品未寫入。因子程序未完成，沒有 outcome 計算結果可採用，也沒有新 outcome row。這次範圍包含全部推薦事件與四個 horizons；下一輪應以唯讀查出的 215 個無 outcome event IDs 限定至已成熟 H5/H10/H20，再評估是否可完成候選輸出。此試算不補足公司行動、交易限制或逐列行情來源時鐘；即使候選算出也須保留相應 degraded／unknown，不能當成正式可用績效。

#### 2026-11-09 缺件 recommendation outcomes 隔離候選預覽

以唯讀 Evidence tool 重讀 `recommendation_included`：286 個事件、71 個已有事件含 284 筆 outcome，另有 215 個事件沒有 outcome row。將這 215 個精確 event IDs（allowlist SHA-256 `8bb99f51f59f2e2162ddbe0f45e5477dfd8449cfb5ad1332f9381804a75a8043`）傳入現有 `ForwardPerformanceService`，只試算已成熟 H5／H10／H20；`EvidenceEventRepository(read_only=True)`、`dry_run=True`，沒有 upsert 正式 SQLite。候選 JSON 位於 `.codex_task/tasks/nonml/root/missing_recommendation_outcome_preview_20261109.json`，SHA-256 `c277a333ded111bc832fee657c209f600afb6517daf99d65239f835d857556dc`；受控 Job receipt `.codex_task/tasks/nonml/root/single_owned_qa_db089501c836448f8b12c5e87704a715/receipt.json` SHA-256 `9edb468067c869a2aa9022499c514eee515d71d8707661697a16cd5a953be25f`，內層工作 exit 0、Job PID 清空、handles 關閉、mutex 釋放。Runner 在把中文診斷輸出到 CP1252 主控台時另報 `UnicodeEncodeError`，不影響已完成的內層 receipt 或候選檔；主控台退出碼不作成功證據。

逐列 readback 確認 645 個 `(event_id, window_days)` 唯一組合（H5/H10/H20 各 215），全部有事件收盤與目標收盤、目標日期不晚於 2026-11-09、狀態 `ready`，價格缺失／未成熟／無事件價均為 0。**645 列品質全為 `degraded`**：每列皆警告 `corporate_action_source_not_ingested` 與 `trading_restriction_source_not_ingested`；另 18 列警告缺產業 benchmark。官方成熟日曆是年曆 `annual_plan_only`，未涵蓋臨時休市事件。故這批候選可用於隔離檢查，不等同來源完整、PIT 合格、正式接受或已修復績效標籤。2026-11-09 已依 Owner 對精確 645 列的授權，以 INSERT-only 追加正式 Evidence DB；精確數量與逐列獨立唯讀回讀見[正式 append 收據](../../.codex_task/tasks/nonml/root/recommendation_outcome_append_645_receipt_20261109.json)。追加沒有清除任何來源警告或給予 ML credit。

同日再以相同 215 event ID allowlist 對 H60 單獨執行唯讀 dry-run（資料截點仍為 2026-11-09）。215 筆皆有完整 identity／事件行情，但 outcome 狀態為 `43 ready`、`167 insufficient_future_data`、`5 missing_price`；43 筆品質全部 `degraded` 並同時帶公司行動／交易限制來源未接入警告，其中 4 筆另缺產業基準。H60 隔離候選 `.codex_task/tasks/nonml/root/missing_recommendation_h60_preview_20261109.json` SHA-256 `431ca3c240f663f12bccf1033661433fd06a9099bc49f47dd1e2c8307c675093`；受控 Job 收據 `.codex_task/tasks/nonml/root/single_owned_qa_1d95e6d9e4b041e4b029bd30d8e9973a/receipt.json` SHA-256 `688a5fd292a908d2c07d382a09ffbe92c8e1d2844782861d3d573ebba41ed082`。Job 8 GiB／12-process limits readback 通過、無殘留 process、未強制清理。此 dry-run 沒有寫 Evidence DB、沒有改 outcome、沒有授予 source acceptance 或 ML credit；僅 43 筆 H60 可計算不代表其績效品質已足夠。

#### 2026-11-10 H60 成熟度重新試算（資料截點 2026-11-09）

由於台北日期已進入 2026-11-10，但正式 `daily_prices` 最新日期仍為 2026-11-09，本次以顯式 `data_as_of_date=2026-11-09` 對相同 215 個事件重做只讀 H60 dry-run，避免把尚未有行情的 11/10 當成資料日。結果為 `48 ready`、`167 insufficient_future_data`、`0 missing_price`；48 列全為 `degraded`，皆保留公司行動／交易限制來源未接入警告，其中 4 列缺產業基準。相較 11/09 預覽，事件成熟及可取價格的候選數增加 5 列；這不是正式 outcome 更新，也不代表 source acceptance 或 ML credit。隔離候選 `.codex_task/tasks/nonml/root/missing_recommendation_h60_preview_20261110.json` SHA-256 `a90977cf85e97e8a5059ab7d1905909f5fdd6dd99e723cc3fec20ff10a446f0a`；`formal_database_written=false`、`pit_eligible=false`。本次僅 dry-run，正式 Evidence DB 未寫入。

#### 2026-11-10 H60 成熟度重算（資料截點 2026-11-10）

正式日線已更新至 2026-11-10，故以同一份凍結的 215 個 `recommendation_included` event ID allowlist 執行 H60 唯讀 calculator dry-run，資料截點採 2026-11-10。215 個事件全部掃描，結果為 **63 `ready`、152 `insufficient_future_data`、0 `missing_price`**；63 個 ready 全為 `degraded`，仍各帶 `corporate_action_source_not_ingested` 與 `trading_restriction_source_not_ingested`，另有 5 列缺產業 benchmark。相較 11/09 資料截點的 48 個 ready，新增 15 個已成熟候選；這只更新成熟度／可計算性，沒有清除來源警告、接受來源或授予 ML 資格。隔離候選 `.codex_task/tasks/nonml/root/missing_recommendation_h60_preview_20261110_asof_latest.json` SHA-256 `eaab0ce0b9453334057c71e2cf4003c8741c0a2d6b57ec61ce751e97473bca46`；事件 ID 清單 SHA-256 `8bb99f51f59f2e2162ddbe0f45e5477dfd8449cfb5ad1332f9381804a75a8043`。受控 Job 收據 `.codex_task/tasks/nonml/root/single_owned_qa_6c05797e9daf4eae9da3f583c20f8001/receipt.json` SHA-256 `4171c1b16a64ff0118b93f1a195f78a9fd3f18b904fc0069376e2d20f38b824a`，exit 0、8 GiB／12-process limits readback 通過、Job 無殘留程序且未強制清理。`formal_database_written=false`、`source_acceptance_granted=false`、`pit_eligible=false`；未寫正式 Evidence DB。

<a id="2026-11-09-missing-outcome-official-action-candidate-crosswalk"></a>

#### 2026-11-09 缺件 outcome 與官方公司行動候選窗口對照

以相同 215 event IDs 與 H5/H10/H20/H60 隔離 preview 對照本機官方事件 candidate `events.jsonl` 共 6,222 列，嚴格按相同證券、`event_date < Asia/Taipei(effective_at).date() <= outcome target date` 比對。根據 canonical event／manifest SHA-256（`events.jsonl`：`c506024a48d0fe8f1c143bd6fa21af40ede4df347bade57e6ab6820750495d49`；manifest file：`bea58eb7da141f000fe7c10e2031d69685fb3e71addd140dd1c23e8be8eea45b`），符合窗口共 86 個 event-window candidate rows、涉及 35 個 recommendation events：H5 12、H10 18、H20 21（其中 20 筆 TWT49U、1 筆 TWTAUU）、H60 35（其中 34 筆 TWT49U、1 筆 TWTAUU；H60 為 13 ready、22 insufficient-future-data）。另有 12 個同日生效的候選列（`1339/2026-08-27`、`1453/2026-08-28`、`1709/2026-08-28` 各命中 H5/H10/H20/H60）依現有 `CorporateActionPolicy` 的 start-exclusive 窗口排除；它們不計入 86。

候選交叉表只記錄公司行動候選與 outcome 窗口的日期重疊，不確認收益應如何調整，也不表示候選 source 已被正式接受。這 86 列只涉及 35/215 事件，候選 source 只有 TWSE TWT49U 除權息結果與 TWTAUU 減資結果；本批沒有 disposition／periodic-call-auction／full-delivery／limit-lock 等交易限制證據。事件候選 `available_at` 使用生效日台北日終保守時鐘，捕獲時間晚於多數研究事件；不能回推 source 在歷史 decision time 已可得。故 645 個 H5/H10/H20 outcome 上的 `corporate_action_source_not_ingested`、`trading_restriction_source_not_ingested` 等警告均不解除。645 列已依明確授權 INSERT-only 追加至正式 Evidence DB，獨立唯讀回讀 645/645 筆身份、品質與警告均核實；詳見[正式 append 收據](../../.codex_task/tasks/nonml/root/recommendation_outcome_append_645_receipt_20261109.json)。沒有改變 PIT／正式來源接受或 ML 資格。唯讀 candidate crosswalk `.codex_task/tasks/nonml/root/recommendation_outcome_candidate_action_crosswalk_20261109.json` SHA-256 `b2cab5d30c6f15bdb27fe33b4e444b9784665f019b5709227048710ad73b2cb2`；受控 Job 收據 `.codex_task/tasks/nonml/root/single_owned_qa_8bd282f9337a48019cd6327608b3ac36/receipt.json` SHA-256 `8ebbea29c0db0c5dc26722da3aab635e99fedce69de63f9d1add2b831e56b9cb`。Job 8 GiB／12-process limits readback 通過、無殘留 process、未強制清理。

#### 2026-11-09 正式 SQLite 即時缺口讀回

使用唯讀 SQLite Inspector 重查正式資料：`daily_prices` 有 **1,916** 列四個 OHLC 全為 NULL，其中成交股數大於 0 的 **978** 列；`evidence_events` 中 `recommendation_included` 有 **215** 個事件尚無任何 `evidence_outcomes` row。與既有隔離候選預覽的事件清單一致；本次只核對 aggregate counts，未寫資料、未重算 outcomes，也未改變來源警告。這是 2026-11-09 即時讀回，不能用來推斷 1,916 個鍵都能由本機原件修復；先前已精確核對的 103 鍵仍全無正值 OHLC，另 1,813 鍵尚未在已檢來源中匹配；此數字為正確解析交叉表完成前的狀態，不代表全部可用來源已查無。歷史月表 query groups 後續已全部完成，見下方 v3 記錄。

#### 2026-11-09 duplicated OHLC field check

同日再以唯讀 SQLite 查詢檢查 `daily_prices` 的英文字段 `Open/High/Low/Close/Volume`，四個中文 OHLC 全空的 1,916 列中，英文字段完整 OHLC、任何 OHLC 或 Volume 有值均為 **0**。再以相同日期／證券代號精確連接 `technical_indicators`，1,916 個鍵全數有投影列，但完整 OHLC 與任何 OHLC 值均為 **0**。因此這兩組表內別名／投影沒有可直接恢復的價格；正式行情表未更新。

#### 2026-11-09 歷史月表來源完成查詢 v3

後續受控唯讀 capture 已完成全部 **5,184/5,184** 個歷史月表 query groups；最後 batch receipt `output/arena_missing_stock_open_recovery_20261108_v3/batch_receipts/batch_20261109T075115030811Z.json` SHA-256 `9af02e8f0afb03979d7b0f4ff3f95e357232512cf8a4c2d8e816cccc09aace16` 記錄本批新增 4,772 groups、剩餘 0、正式資料庫未寫入。Query plan `output/arena_missing_stock_open_recovery_20261108_v3/query_plan_v3.csv` SHA-256 `a95810e18873e25b4eb192927bf796165852eafa1f4140f46463cc7ab6424e18`；run manifest `output/arena_missing_stock_open_recovery_20261108_v3/run_manifest_v3.json` SHA-256 `baf9b76d9d260af71222f5624485106aa0b08b8fb024e6c2fec525ef237457c1`。正確解析後的隔離 crosswalk 見上方同日重做結果：2,583 unique raw response hashes 全通過、精確鍵 6、正值 0；6 鍵均已存在於日線 CSV 交叉表，沒有增量回復值。計畫只涵蓋 1,916 個正式缺值鍵中的 6 鍵，其他 1,910 鍵不在該計畫查詢範圍。此 capture 沒有寫正式 DB 或取得歷史 PIT／來源接受資格。

#### 2026-11-09 官方每日行情候選原件交叉核對

再將正式 1,916 個空 OHLC 鍵與 23 組官方 prospectively captured daily source manifests（TWSE／TPEx 共 46 組 raw／receipt）逐列對照。隔離 crosswalk `.codex_task/tasks/nonml/root/ohlc_daily_candidate_crosswalk_20261109.json`（SHA-256 `e582af3b023870095b9679a140f7acaa53d9ab0868427a145ad6ee9c4b51a166`）記錄 46 組 raw 與 46 組 receipt-file hashes 全部吻合、hash mismatch 為 0，並命中 **69 個唯一正式缺值鍵**；69 鍵全來自 TWSE「每日收盤行情（全部）」原件，四個原始欄 `開盤價／最高價／最低價／收盤價` 均為字面 `--`，不是可回填數值；TPEx 此批精確鍵命中為 0。這 69 鍵是既有 99-key 標準 custody 對照範圍的子集，不是新增可修復鍵。candidate 的 `available_at` 只代表抓取／完成時鐘，`historical_pit_eligible=false`、`formal_credit=false`；故它能證明該次官方回應沒有價格，不能代替歷史首次可得時間或正式來源接受。此輪正式 OHLC 可安全回填數仍為 **0**，未寫正式 DB。

#### 2026-11-09 零股時段分流樣本

為釐清「成交量大於 0、一般 OHLC 卻全空」是否為欄位錯漏，透過官方 TWSE 端點做兩鍵研究性核對。`2438/2014-01-02` 的[每日收盤行情（全部）](https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date=20140102&type=ALL&response=json)列成交股數 `964`、四個一般 OHLC 欄均為 `--`；同日[盤後零股交易行情](https://www.twse.com.tw/rwd/zh/afterTrading/TWT53U?date=20140102&response=json)列成交股數同為 `964`、零股成交價 `2.45`。`1541/2026-09-16` 的一般行情列成交股數 `8,000`、四 OHLC 為 `--`；同日盤後零股列成交股數 `8,000`、零股成交價 `20.65`。這兩個精確鍵證明：至少部分有量缺 OHLC 列其實對應零股成交，價格存在於獨立時段來源；零股單一成交價不是一般盤的 Open／High／Low／Close，不可填入正式一般 OHLC 欄位。此為網頁擷取摘要，未保存原始 response bytes／HTTP receipt，亦未取得可寫入正式庫的來源授權；依既有來源目錄，TWTC7U／TWT53U 屬訂閱型資料產品，故此結果只可收窄根因，不構成 formal source custody、PIT 或正式回填。

#### 2026-11-09 正式日線 CSV 封存交叉核對

再依正式 1,916 個缺值鍵所屬的 **470 個日期**唯讀掃描本機 `FA_Data/daily_price/` 與 `FA_Data/daily_price_tpex/` 日期分片：預期 TWSE／TPEx 共 940 個 date/venue files，現存 929 個，缺 11 個（全為週六 TPEx 檔）。隔離 crosswalk `.codex_task/tasks/nonml/root/ohlc_daily_csv_archive_crosswalk_20261109.json` SHA-256 `52acc7b56e1529b0076d4a26d368f5672b92b572121f71d745b880cc27d25abb` 記錄 929 個已讀 CSV 的 SHA-256 與逐鍵來源欄值；精確 row 命中 **1,663 鍵**、跨市場重複鍵 0，均在 TWSE CSV，TPEx 命中 0。這 1,663 列中 **978 列成交量為正、685 列為零量**；但 1,537 列四 OHLC 欄都是空字串，126 列四欄都是 `--`，任何正值 OHLC 命中與四 OHLC 全正命中均為 0。其餘 253 個正式缺值鍵在可讀同日 CSV 中沒有代碼列；後續以 18 份官方歷史 session 原件逐鍵比對補足這 253 鍵，raw／receipt hash 18/18 一致，但四價仍全無正值。隔離覆蓋摘要 `.codex_task/tasks/nonml/root/ohlc_null_key_source_coverage_summary_20261109.json` SHA-256 `afad884f3dbdee43916a9e24add65c17ad2dff76cf3eefb9192e02a3cf62c6e6` 記錄 CSV 1,663 鍵＋官方 session raw 253 鍵＝正式 allowlist 1,916/1,916；253 鍵都落在 9 個週六日期且正式成交量為零。覆蓋完整不等於正式 source acceptance、upstream custody 或 historical PIT 資格；也不授權刪列或改判休市。


<a id="2026-11-10-ohlc-market-index-source-readback"></a>

#### 2026-11-10 OHLC 與市場指數來源讀回

SQLite Inspector 重新唯讀聚合正式 `daily_prices`：**5,386,310 列、2,218 檔，日期範圍 2014-01-02 至 2026-11-09**。四個 OHLC 全為 NULL 的鍵仍為 **1,916**，其中成交股數大於 0 的為 **978**。此為目前正式表的更新截面，較 11/09 記錄的 5,384,328 列／最新日 11/06 新增了後續日線資料；本次只讀、沒有改資料。

對既有來源候選的範圍重核結果：

| 已檢來源 | 精確缺值鍵命中 | 非空 OHLC 可補值 | 限制 |
|---|---:|---:|---|
| 本機逐日 CSV 封存 crosswalk | 1,663 | 0 | 全數四價為空字串或 `--` |
| 官方歷史 session raw／receipt crosswalk | 253 | 0 | 18/18 raw hash 對 receipt；253 鍵皆零量、落在 9 個週六日期；不具 source acceptance／historical PIT 資格 |
| 官方每日行情候選（46 組 raw／receipt） | 69 | 0 | 69 鍵原始 OHLC 均為 `--`，hash mismatch 0 |
| 官方歷史月行情 query plan | 6 | 0 | 5,184/5,184 groups 完成、2,583 個 unique raw hashes 驗證；只涵蓋這 6 個缺值鍵 |
| `technical_indicators` 同日期／代碼精確鍵交叉核對 | 1,916 | 0 | 1,916 鍵皆有對應列，但沒有一列具備完整四價；不能作為 OHLC 回填來源 |

上述本機證據聯集已逐鍵涵蓋 **1,916/1,916** 正式四 OHLC 全空鍵；官方歷史月行情 query plan 命中的 6 鍵已包含在 CSV 集合內，沒有新增覆蓋或正值。此結論只表示目前核過的候選來源都沒有可安全補入的一般 OHLC，並不等於全部官方來源都已查無，也不授權修改正式列。正值零股價、字面 `--`、週六零量及缺檔都不自行轉成價格、休市或刪除決定。

#### 2026-11-10 最新日線截面兩筆全空 OHLC

正式 SQLite 最新資料日已前進至 `2026-11-10`。唯讀 Inspector 聚合為 **5,388,277 列、2,218 檔**；四個 OHLC 全為 NULL 的鍵 **1,918**，其中 **979** 列成交股數大於 0。按資料日切分，2026-11-09 以前仍是 1,916 鍵／978 個正成交量鍵；11/10 日線新增兩鍵：

| 鍵 | 正式日線欄值 | 來源核對／處置 |
|---|---|---|
| `1538/2026-11-10` | 成交股數 8、成交筆數 3、成交金額 57；四 OHLC NULL | 本機當日日線 CSV 也為四欄空值，該檔 97,888 bytes、SHA-256 `5D67BC1451B3E43A7312F23272CF1BAE8724F2E712C277453D2EC7EA46EC7BE9`。[TWSE 當日 MI_INDEX 報表](https://www.twse.com.tw/exchangeReport/MI_INDEX?date=20261110&response=html&type=ALLBUT0999)網頁搜尋讀回列出相同成交欄位及 OHLC `--`；但本次沒有保存該次官方 response bytes／receipt，因此只作來源值交叉核對，不能補造一般盤 OHLC。 |
| `2314/2026-11-10` | 成交股數、成交筆數、成交金額皆為 0；四 OHLC NULL | [TWSE 官方市場公告](https://wwwc.twse.com.tw/IIH2/zh/announce/)（115/11/09，字號 `臺證上一字第1151804570號`）明載台揚普通股自 115/11/10 起暫停交易；[當日 MI_INDEX 報表](https://www.twse.com.tw/exchangeReport/MI_INDEX?date=20261110&response=html&type=ALLBUT0999)搜尋讀回亦為 0/0/0、OHLC `--`。此為暫停交易／零成交，沒有應可回填的成交 OHLC。 |

因此新增兩鍵都沒有可安全回填的四價；1538 保留為「有成交但來源 OHLC 未提供」待處置，2314 保留為官方暫停交易的零成交／無價格觀測。兩者未改正式列、品質或 Universe。報告中截至 11/09 的 1,916 鍵候選來源聯集，不代表涵蓋新資料日；11/10 的兩筆尚未納入 1,916 鍵 historical crosswalk。

另以 [TWSE 盤後零股交易官方頁](https://wwwc.twse.com.tw/en/trading/historical/twt53u.html)查詢 2026-11-10，該頁列出 1538 盤後零股成交股數／筆數／成交金額皆為 0，成交價 `--`。這只排除「盤後零股」作為這 8 股成交的來源解釋；不涵蓋一般盤零股撮合，也不是當日日線原件／收據，故不變更 1538 的待處置狀態或回填判定。

#### 2026-11-10 價格選股五筆 UNKNOWN 名錄與行情來源複核

隔離 P01 價格快照的五筆未知鍵均為 2026-10-16，代碼 `1470`、`1538`、`2321`、`2910`、`5906`；逐列原因是 `price_current_session_missing` 且 `source_close=None`。具名唯讀結果 `output/tasks/baldr-completion-resume-20261014-01a13cf9/p01_full_price_lineage_readonly_v4_result.json` SHA-256 `c1dca8a015cb4e8d74f8d0a7533ea95ae8d1baff06022ceaa1d26f376f5191ff`；結果雖為 `status=pass`，仍明示 `source_use_accepted=false`、`historical_pit_eligible=false`，只驗證 1,951 列研究 cohort 及已知價值的一致性，不裁定五個缺價是否為零成交或當日不可交易。

候選名錄 `output/historical_issuer_denominator_research/2024-Q2-pilot/20261106T064007121Z-6e018d97/candidate_listing_status_rows_2024-06-30.csv` SHA-256 `1c35e14ecedac7d783a1db8031a244ce0656576915e55dcd926bab7116837b33` 以 2026-11-05 現況名錄回推 2024-06-30，將五碼列為 `candidate`，其上市日分別為 1470 `1999-05-21`、1538 `2002-08-26`、2321 `1991-11-08`、2910 `1996-12-30`、5906 `2011-10-24`；同一列均標 `actual_tradability_verified=false`、`formal_database_eligible=false`、`pit_eligible=false`。

另找到非 ML 資料接收任務保存的 TWSE [MI_INDEX 全市場日報原件](https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?response=json&date=20261016&type=ALL)：`output/tasks/baldr-data-intake-20261020/raw/twse_mi_index_20261016.json`，5,306,402 bytes、SHA-256 `716a167a1a26ab40ecb16acf08b0355e604b0f9d1f0f8ff9f73c738544110be2`，HTTP 200；metadata manifest SHA-256 `d9f5b6001116c38c28f3975a79ed350e667c5dfa55cf0d559df6713fa0d34fe3`。它列出該日四個上市代碼：1470 與 2910 成交股數皆為 0；1538 成交股數 1、成交金額 8；2321 成交股數 1,496、成交金額 37,662；四碼的開高低收均為 `--`。Manifest 將捕獲時間記為 `download_timestamp_taipei=2026-10-20T11:23:47.290355-07:00`（欄位名稱與時區 offset 不一致），只能採精確字串作為本機首次觀測時鐘；捕獲晚於 10/16 決策日，不能當作當日 PIT 或發行前可得證據。

進一步讀回正式根的 TPEx [10/16 官方日行情原件](https://www.tpex.org.tw/www/zh-tw/afterTrading/otc?date=2026%2F10%2F16&type=EW&response=json)：`F:\Min\Python\Project\FA_Data\output\scheduled\daily_price_source_custody\tpex\20261016\aca991ce5dfa76c7\raw_response.bin`，146,092 bytes、SHA-256 `aca991ce5dfa76c73c97bea3072b22dd85842f9c975930f4de686188bc6958fd`；同目錄 `receipt.json` SHA-256 `8935ba95b0aad652cb954ac9c3eaeffb0900cfe2727afcdc6d901225a8628368`，HTTP 200、`row_count=865`、source date `2026-10-16`、`available_at=2026-10-16T11:20:42.151874+00:00`（台北 19:20:42）。Receipt 明列 `historical_pit_status=prospective_capture_only`、`formal_source_contract_eligible=false`、`decision_cutoff_comparison=not_declared`。原始 response body 不含 `5906` 或 `台南-KY`；同日正式 TPEx CSV `F:\Min\Python\Project\FA_Data\daily_price_tpex\20261016.csv` 為 79,222 bytes、SHA-256 `f3943c901daf58597f85b834315f790a023d7f14da6403d01aee83f487d2f403`，也沒有 `20261016,5906,` 精確列。相對地，正式 `daily_prices` SQLite 唯讀查詢有 `5906/20261016` 列，成交股數 405、OHLC 均 NULL。這是一個尚未調和的來源鏈差異；現有原件對 5906 的缺列不能證明零成交或不可交易，正式列的 405 也不能反向替代原始行情憑證。其餘四個 TWSE 代碼與官方原件的成交量／空 OHLC 相符。來源接受、成交類別與無價語義仍未裁決，五筆 UNKNOWN 保持原狀，沒有修改正式資料或 Universe。

#### 2026-11-10 CSV 缺 OHLC 鍵與官方日行情收據候選交集

將 CSV 封存 crosswalk 的 1,663 個 `(date, symbol)` 精確鍵與官方日行情候選 crosswalk 的 69 個 raw／receipt hash 已核對鍵做集合交叉：69/69 全包含於 CSV 集合，CSV-only 剩餘 1,594 鍵，官方候選集合沒有新增鍵。前者每列在官方原件的四個一般 OHLC 欄仍為 `--`，故可補值數仍為 0；原件與收據 hash mismatch 均為 0。這修正了「1,663 列全數沒有官方收據」的過寬描述：實際上是 69 鍵有隔離官方 raw／receipt 候選，1,594 鍵只有本機 CSV 證據。

對這 1,594 個 CSV-only 鍵再依年份／日期／成交量分組：分布於 451 個日期，929 列成交量為正、665 列為零或空；OHLC 原文字面為空字串的有 1,468 列，四欄皆為 `--` 的有 126 列。年度鍵數為 2014 年 267、2016 年 37、2017 年 40、2018 年 37、2024 年 89、2025 年 783、2026 年 341；其中 2025 年是最大待查批次。這個分布只協助排序後續官方原件查找，不能由數量推定任一列的市場狀態或可得時間。

交叉來源：`.codex_task/tasks/nonml/root/ohlc_daily_csv_archive_crosswalk_20261109.json`（SHA-256 `52acc7b56e1529b0076d4a26d368f5672b92b572121f71d745b880cc27d25abb`）及 `.codex_task/tasks/nonml/root/ohlc_daily_candidate_crosswalk_20261109.json`（SHA-256 `e582af3b023870095b9679a140f7acaa53d9ab0868427a145ad6ee9c4b51a166`）。這 69 組候選收據的 `available_at` 是本機 response-read 時鐘，不是官方初始公告時鐘；其餘 1,594 鍵還未建立官方原件／收據對應。所有 1,663 列均仍無正值一般 OHLC；正式來源接受、PIT 和資料品質處置未變，未修改正式表。

對 253 個 residual keys 的 9 個日期作精確官方來源核對：`2014-12-27`、`2016-01-30`、`2016-06-04`、`2016-09-10`、`2017-02-18`、`2017-06-03`、`2017-09-30`、`2018-03-31`、`2018-12-22` 全為星期六。更正 TPEx 年度日曆 HTML 列解析後，確認其中 7 日列為補行上班日。進一步逐份讀取隔離 crosswalk 指向的 TWSE／TPEx 歷史日行情原件及收據：兩市場各 9 份，共 **18/18** 原件 SHA-256 與收據宣告值相符，回應日期與請求日期一致，回應狀態均為 `OK`（TPEx JSON 使用小寫 `ok`）；TWSE 九份原件均含當日大盤加權指數、一般股票成交股數及每日收盤行情表。因此九日都有官方市場交易資料，2016-01-30 與 2017-02-18 的直接證據缺口也已閉合。這些原件於 `2026-09-23` 才擷取，明確標記 `historical_pit=false`，可證明歷史市場日期與當日市場統計，不能證明任何更早決策時點已取得該版本。253 個 residual rows 逐列核對均為正式成交量 0；TWSE 16 列的官方 OHLC 為 `--`，TPEx 237 列為 `----`，沒有正 OHLC 候選。故這些是**有效交易日上的零成交／無價格觀測**，不可當休市列刪除，也不可由前後日補造價格；正式來源接受、PIT 及零成交列的品質 disposition 仍待閉合。本次沒有修改 `daily_prices`；253 鍵未回填、未刪除。原件索引與逐鍵 crosswalk：`.codex_task/tasks/nonml/root/ohlc_historical_session_raw_crosswalk_20261109.json`；該試收集的涵蓋邊界見[歷史交易日曆來源試收集](#2026-11-06-historical-trading-calendar-source-capture-pilot)。

另唯讀查詢 `market_indices` 的 2026-11-09 TAIEX row：開盤 40,347.28、最高 42,349.36、最低 40,347.28、收盤 41,661.70、成交量 12,160,730,783；它與正式資料根 `meta_data/market_index.csv` 的同日列相同，該 CSV SHA-256 為 `0339155370D869845A0B5A08D30DAE59B6F4BF0976676781E5B5209B63FDAF8`。之後找到同日 TWSE `MI_INDEX type=ALL` 的 prospective 原始 response 與 HTTP 200 收據：raw 5,562,451 bytes、SHA-256 `2e05ae9b86d1003297a703a4fd8fc6df0f824becf9e382f42fd3888c07c665ad`，擷取完成時間 `2026-11-09T12:20:14.806080Z`。原件的 TAIEX「發行量加權股價指數」收盤值 `41,661.70` 與正式 `收盤指數`、`收盤價` 精確相符；同一原件大盤統計「總計(1~15)」股數也與正式 `成交量` 數字相同，但這是全市場成交股數，與指數專屬成交量的語義尚未裁定。該 type=ALL 指數表沒有 TAIEX 開、高、低欄位，因此只能建立收盤值部分候選綁定，不能解釋正式列完整 OHLC。候選逐欄對照 `.codex_task/tasks/nonml/root/taiex_20261109_type_all_projection_binding_candidate.json` 明確標記 `candidate_partial_binding`、不具 historical PIT／formal source eligibility；未寫 market index DB／CSV 或正式 mapping。11/09 `industry_indices type=IND` 仍是不同 query，不能替代其他指數資料來源憑證。

本專案既有官方大盤月報路徑將 TAIEX 開高低收定義為 TWSE `MI_5MINS_HIST`、成交量定義為 `FMTQIK` 成交股數（見 `data_module/official_market_daily.py`）。Root 使用 `.codex_task/tasks/nonml/root/capture_taiex_20261109_monthly_source_candidate.py` 呼叫 bounded `fetch_official_market_daily` 僅查 2026-11-09 的兩個官方月報，候選輸出根指向 repo output，正式 CSV／DB 寫入路徑未呼叫；請求在 `www.twse.com.tw` DNS 解析階段失敗，因此沒有新增 raw 或 receipt。受控 Job receipt `.codex_task/tasks/nonml/root/single_owned_qa_d87db9211a29448dba64593d762841e4/receipt.json`（1,507 bytes，SHA-256 `f8ed79d07d52cc861bf07f78a2f9b52664954e44f5493870f69f7fe502e02a86`）記錄 exit 1、8 GiB／12-process 限制 readback 通過、剩餘 Job PID 0、未強制清理。重新取得該兩份官方 raw bytes／receipt 仍是完整候選欄位綁定前置條件；本輪不從第三方報價推算／填入 OHLC。

後續以 TWSE 官方頁面的 web readback 讀到 `MI_5MINS_HIST` 115/11/09 row：開 `40,347.28`、高 `42,349.36`、低 `40,347.28`、收 `41,661.70`；同日 `FMTQIK` row 成交股數 `12,160,730,783`、指數收盤 `41,661.70`，五項數值均與正式 TAIEX row 相符。來源頁：[MI_5MINS_HIST 官方歷史月報](https://www.twse.com.tw/indicesReport/MI_5MINS_HIST?date=20261106&response=html)、[FMTQIK 官方市場成交月報](https://www.twse.com.tw/exchangeReport/FMTQIK?response=html)。這讓值層級的候選欄位對照完整，但頁面 readback 不是本機保存的 raw HTTP bytes／receipt，故候選仍標 `candidate_values_confirmed_custody_incomplete`；正式來源接受、正式 mapping 與 DB／CSV 寫入仍未進行。逐欄清單見 `.codex_task/tasks/nonml/root/taiex_20261109_type_all_projection_binding_candidate.json`。

#### 2026-11-10 TAIEX 月報原件與 HTTP 收據補捕

重試本機 bounded capture 後，TWSE `FMTQIK` 與 `MI_5MINS_HIST` 均回 HTTP 200；以隔離 capture manifest／HTTP 收據雜湊重驗原始 response bytes，分別為 1,050 bytes／SHA-256 `d8575f5acf7f51363b1ea9e48144b82d2491f268f289bcd926a22dc612f29dd2` 與 564 bytes／SHA-256 `1ce3e5b50b9311337ba199505a89116426d10a87b6431c22142d4a0c7d5cf83b`。capture manifest SHA-256 `35869183e0ce03d9621da85db167d6861960fe661441ea767098c3cfd9559767`，HTTP 收據 SHA-256 `d068a70012272f676486ef0273fd70a79c7a4feff94f1c3faa125f353d910ccc`，隔離比對 JSON SHA-256 `42ff09f73befbe9ca96a4c40ea3b5f11107eea4418c7ff77c1949dc467b0bc6e`。Decimal 語義比對確認開、高、低、收、成交量 **5/5 數值匹配**正式 `market_indices` 2026-11-09 row；先前字串比較把 `41661.70`／`41661.7` 及整數成交量／浮點呈現誤報成 2 個不匹配，現以新 numeric recheck 保留修正結果。

原件在 2026-11-10 取得（台北時間約 11:50），因此只證明該來源版本至遲此時已可取得；不能回推到 2026-11-09 決策日，也未取得正式 source acceptance、mapping 或 historical PIT eligibility。只新增隔離候選原件／收據與比對結果，未寫正式 CSV／SQLite 或授予 formal credit。

#### 2026-11-10 官方來源缺口調查可重現性複核

針對 TWSE 處置與 2330／2026-Q2 SEC Exhibit 候選，重算原件及收據的檔案大小／SHA-256，並以唯讀正式 SQLite 重現必要列數：TWSE 官方 bounded 回應為 67 筆公告，對 215 個推薦事件的 H5/H10/H20 共 645 列比對，區間內 TWSE 處置命中 0 列；此結論僅限 2026-07-30 至 2026-09-17 的 TWSE 處置來源，不涵蓋 TPEx（已知 5 個命中）或其他交易限制。SEC Exhibit 99.1 對 172 列 T164 候選的分類為 direct 147、code alias 2、aggregates 9、zero-vs-dash 4、no independent row 10；78 列現金流皆為半年累計。SEC 申報日 2026-08-14 證明報告最遲該日公開，不證明 2026-09-07 T164 payload 當時已存在或版本一致。正式 DB 唯讀複核確認 2330／2026-Q2 statement rows 仍為 0，月營收 quality 為 719 degraded／251,232 observed，正式 warnings 未變；候選仍未 source-accepted、未正式回填。

可重現腳本 `.codex_task/tasks/nonml/root/audit_reproducibility_20261109.py`；機器可讀結果 `.codex_task/tasks/nonml/root/audit_reproducibility_manifest_20261109.json`。本次逐一將 manifest 所列 19 個 artifact path 的實際大小與 SHA-256 對照目前磁碟，19/19 相符、0 mismatch；manifest `audit_status=audit_passed_clean`。該 manifest 本身目前為 8,756 bytes，SHA-256 `8e9649d1e95ed1a8ac97864bf4ce2fca4cbc00dee8d0ead0a17a2febfe27ad34`；先前 Gemini 回覆所列 manifest 大小／雜湊已不代表目前檔案，引用時應以本次讀回為準。正式來源接受、季報 mapping／寫入、TPEx 處置來源接線及全域警告解除仍未完成；正式資料未寫入。

#### 2026-11-10 ETF 產業基準缺件唯讀核對

正式 `evidence_outcomes` 與 `evidence_events` 精確連接既有 6 個 ETF 推薦事件，涵蓋 0050（1）、0052（1）、0053（1）、0055（2）、0061（1）共 18 個 H5/H10/H20 outcome。18 列的 `industry_return_bp`、`industry_excess_bp` 均為 NULL，仍保留 `missing_industry_benchmark`、公司行動及交易限制來源警告，品質為 `degraded`。ETF 身分候選 `.codex_task/tasks/nonml/root/industry_benchmark_etf_identity_candidate_20261110.json` 只描述現行 TWSE profile，不構成事件日歷史 benchmark 身分或可得時間證據。

正式 `industry_indices` 表有電子類指數 1,307 列（至 2026-05-11）及金融保險類指數 3,101 列、其中報酬指數 3,097 列（至 2026-11-09）；表內沒有完整來源版本 provenance。現有 ETF underlying index 與這些歷史序列名稱並非全數精確相符，故不能把 0053 的可能相近序列或金融類序列直接推作正式 benchmark；0050、0052、0055、0061 亦缺已核定的歷史精確序列綁定。18 列仍未補值，未變更正式 DB、warnings 或來源接受狀態。

#### 2026-11-10 ETF 指數官方頁面線索唯讀複核

補查發行人及 TWSE 公開頁面後，6 個事件的**目前**指數描述可進一步列為候選對照：0050 為 FTSE TWSE Taiwan 50 Index；0052 為 TWSE Information Technology Index；0053 為 TWSE Electronics Index；0055 為 MSCI Taiwan Financials Index（元大頁列示 2026-09-01 成分調整生效）；0061 透過香港掛牌 2827HK 連結 CSI 300。官方候選頁面：元大 0050 `https://yuantaetfs.com/product/detail/0050/Basic_information`、富邦 0052 `https://www.fubon.com/asset-management/ph/0052/index.html`、元大 0053 `https://www.yuantaetfs.com/product/detail/0053/Basic_information`、元大 0055 `https://www.yuantaetfs.com/product/detail/0055/Basic_information`、元大 0061 `https://www.yuantaetfs.com/product/detail/0061/Basic_information`；TWSE ETF 商品清單 `https://www.twse.com.tw/zh/products/securities/etf/products/list.html` 亦列 0052／0053 標的指數。

TWSE 官方「電子類報酬指數及金融保險類報酬指數」頁 `https://www.twse.com.tw/zh/indices/taiex/eftri.html` 表示歷史資料自 2006-01-02 提供，並有 CSV 下載；這讓 TWSE 類股**報酬指數**成為 0053 的數值調查線索，但不自動等於基金契約在事件日採用的精確 benchmark，也未取得其 raw bytes、HTTP 收據、事件窗完整版本或核准綁定。0050、0052、0055、0061 的指數供應商歷史值／回報版本和可得時鐘亦尚未取得。搜尋引擎擷取內容只用來定位官方候選頁，沒有作為原始資料或正式來源證據。

因此，此輪只縮小了待查指數名稱和候選官方端點，沒有證明 2026-08-03、2026-08-11、2026-09-03 事件日的歷史合約身分、可得時鐘、完整 H5/H10/H20 報酬序列或來源修訂鏈。18 列 `industry_return_bp`／`industry_excess_bp` 仍為 NULL；沒有寫入 DB、產生 mapping、清除 warning、給予 source acceptance 或 PIT 資格。

#### 2026-11-10 reproducibility verifier 強化與輸入雜湊差異

重查原調查 verifier 後發現，舊版只會重新計算 artifact 雜湊並覆寫 manifest，沒有拿既存 manifest 作期望值，也沒有將重建矩陣與已保存 CSV 逐列比較。現已修正 `.codex_task/tasks/nonml/root/audit_reproducibility_20261109.py`：預設對照舊 manifest 的 19 個 artifact 大小／SHA-256、逐列重建 TWSE 645-row matrix 並與保存 CSV 比對、檢查 crosswalk receipt 一致性、比較 SEC 172-row JSON/CSV 全列內容；新 recheck 另存，不覆寫原始 baseline。`py_compile` 與整份唯讀 recheck 均在受控 Windows Job 中通過；recheck JSON 為 `.codex_task/tasks/nonml/root/audit_reproducibility_recheck_20261110T022008Z.json`（10,203 bytes，SHA-256 `c0c0d573369af434fe8666b840d81ef175d664510294183c420f65b856d3af70`），Job receipt `.codex_task/tasks/nonml/root/single_owned_qa_b3bfbf56d3e3482c87820490b5b323d2/receipt.json`（SHA-256 `b488f400cf927364171c36e7136242e26fe2763ad9d3c7417242d13d03af6bcc`）。19/19 artifact 與 baseline 相符；645 列矩陣逐列重建相符；SEC CSV/JSON 172 列亦逐欄相符。

TWSE 對照的當前輸入 preview SHA-256 是 `c277a333ded111bc832fee657c209f600afb6517daf99d65239f835d857556dc`，與前次回報的 `6e07fc545a9caeebad3c2992982d6270929bfbb5b7a70198031d2c659e51c828` 不同；舊 baseline 沒有收錄 preview 雜湊，無法證明兩次使用同一輸入版本。雖然目前 preview 可精確重建已保存的 645 列矩陣，這只證明現有輸入到現有輸出的對應一致，不能補回原始輸入版本鏈。SEC verifier 僅證明分類標籤、期間欄位及 JSON/CSV 內部一致，沒有獨立重算 172 個數值與官方 PDF 的會計對應；仍是候選待審。

本次正式 SQLite 唯讀查詢另確認 645 列全為 `degraded`，645 列仍各帶 `corporate_action_source_not_ingested` 與 `trading_restriction_source_not_ingested`，其中 18 列另帶 `missing_industry_benchmark`；2330／2026-Q2 正式 statement rows 仍為 0，月營收仍為 719 degraded／251,232 observed。故 TWSE 0 命中只限該份 TWSE 處置原件及其日期範圍，不能解除全來源警告；TPEx 5 個已知命中與其他限制來源仍需分別處理。以上僅修正 candidate artifact verifier 與文件，沒有寫入正式資料、mapping 或改變 source acceptance／warnings。

#### 2026-11-10 季報公告來源 loader 修訂鏈保護

`fundamental_statement_availability_sources.py` 現將 MOPS document-listing、T57 與 EZSearch 列為受治理的季報公告可得日來源；每筆都必須綁定精確 `target_source_version`。root 複核補上跨修訂 numeric target-version 衝突拒絕，避免新增來源只通過單筆識別、卻漏掉修訂鏈的同版約束。隔離受控測試 `tests/test_fundamental_statement_availability_sources.py` 為 **16 passed**；來源與測試 `py_compile` 通過，修改來源檔 scoped mypy clean。這只修正候選 loader 契約：2330／2026-Q2 正式季報仍為 0 列，PDF／數值版本 custody、正式 mapping 與 Owner source acceptance 未因此完成，未寫正式資料或解除任何品質狀態。
#### 2026-11-10 Recommendation outcome warning source audit

對已 append 的 645 個 H5/H10/H20 outcomes，依相同 215 個 recommendation event IDs 唯讀複核公司行動、交易限制與產業 benchmark 警告。結論是目前沒有任何一類全域警告可安全清除；正式 Evidence DB、mapping、`degraded` 品質與 645 列的警告均維持原樣。

- **公司行動**：本機官方候選 `events.jsonl` 共 6,222 列（SHA-256 `c506024a48d0fe8f1c143bd6fa21af40ede4df347bade57e6ab6820750495d49`；manifest SHA-256 `bea58eb7da141f000fe7c10e2031d69685fb3e71addd140dd1c23e8be8eea45b`）。TWT49U 除權息結果對上 50 個 H5/H10/H20 windows，另 9 個同日生效 windows 依 start-exclusive 規則排除；TWTAUU 減資對上 1 個 window。兩者為 result-only 候選，採生效日台北日終作保守時鐘，不能證明公告當時可得或同期版本。
- **交易限制**：TWSE 2026-07-30 至 09-17 處置查詢取得 67 筆、對 645 windows 為 0 命中；原始回應 SHA-256 `8f6b07b7eed7a0e188d978a74a9a3dbad97172ec9fe75b9e359be3058688ef08`，capture receipt SHA-256 `17352bcf62b57e6ad6b2c37367d8e58a8a1891b3f73729a83e5ad8df30e8383c`，crosswalk summary SHA-256 `6d30f8ccc80ec0b6a216e5e2c9d4b1f7c2cf99a94fbbecd1310a3876aea94abc`。此為 11/09 首次擷取的窄範圍候選，無來源公告時鐘，僅限 TWSE listed disposition 與該日期範圍。TPEx disposal rendered page 候選對上 5 個 windows（3490 三窗、3234 兩窗），頁面文字 SHA-256 `37d9357380faf35c74ac054c22ff35836d8ea4eea31e581827f87ab08b0f5a04`，但非 raw HTTP bytes，沒有同期可得時鐘。TPEx Open Data 11395／11396 11/06 快照 SHA-256 分別為 `46867e92e8748e49b232c68ee47a616539d99c56bb54e9df868d9768990d67e5` 與 `93252424908d76d44f20102b427213ae9a7a366eff02ab909b0b9e8f5e27c5bc`，歷史完整性與逐筆可得時間未驗。停復牌候選覆蓋不完整：TWSE 最晚有效日 2026-08-14，TPEx 最晚 2026-08-03；其後部分 windows 未覆蓋。其他限制類別亦缺完整歷史覆蓋與來源時鐘，故不能由局部零命中推成全域零命中。
- **產業 benchmark（18 列）**：這 18 列是 6 個事件各自的 H5/H10/H20 視窗：`0050/2026-08-03`（`evt_9bd9051db81e4f6aa43de68f061b8370`）、`0052/2026-08-03`（`evt_6c6a493397b54bcab924444cccc65e0e`）、`0053/2026-08-11`（`evt_c81c94f9183b4725bf43b810126e865a`）、`0055/2026-08-03`（`evt_989e80499ce94b6a9962f57ffb1e68fd`）、`0055/2026-09-03`（`evt_0c0df81d7375479390d7c674353016de`）、`0061/2026-08-03`（`evt_e62048d66cae476296b7f47240ef4422`）。本機 ETF 身分候選 `.codex_task/tasks/nonml/root/industry_benchmark_etf_identity_candidate_20261110.json` SHA-256 `129708d9926d490634e55b42f1f939aab5fa26c28be707b378a30590279290d4` 只記錄目前 TWSE profiles：0050→FTSE TWSE Taiwan 50、0052→TWSE Taiwan Information Technology、0053→Electronic sector index、0055→MSCI Taiwan Financials、0061→CSI 300。現行 profile 不能證明這些標的在事件日的歷史身分、事件日決策可取得的 benchmark 歷史序列或其 source clock；0061 追蹤海外指數，將五檔 ETF 一概當作產業 benchmark 也還需要語義裁決。正式 `industry_indices` 沒有完整精確對應序列。安全關缺至少需要每個事件日有效的標的身分證據、覆蓋 H5/H10/H20 所需交易日的官方 benchmark 原件／完整性清單，以及精確版本在決策時可得的時鐘和已接受的 benchmark 定義；在此之前 18 列缺件維持。

警告解除前置條件：逐類取得完整官方原件與日期覆蓋、核實修訂鏈和可得時鐘、完成來源授權／接受，再依正式規則重算與獨立複核。此輪只讀稽核，未修改 Evidence DB、mapping 或正式資料；645 列仍為 `degraded`，公司行動／交易限制警告全數保留，18 列 benchmark 缺件仍保留，也不取得 PIT 或 ML 資格。

#### 2026-11-10 Evidence outcomes 全體品質總數讀回

SQLite Inspector 以唯讀聚合正式 `evidence_outcomes`：`data_quality=degraded` 共 **785 列**，不是整張表只有先前 append 的 645 列；三個交易日窗口分別 H5 **270**、H10 **257**、H20 **258**。其中 `calculated_at` 為 2026-11-09 的 645 列可精確分成 **215 個事件 × H5/H10/H20 各一列**；另有 2026-11-04 計算的 140 列（H5 55、H10 42、H20 43）。785 列全帶 `corporate_action_source_not_ingested` 及 `trading_restriction_source_not_ingested`；`missing_industry_benchmark` 共 18 列。另有 144 列 `data_quality=missing`，狀態分布為 H5 insufficient_future_data 15／missing_price 1、H10 28／1、H20 insufficient_future_data 28、H60 insufficient_future_data 71。這次是當前全表品質總覽；未寫資料、清警告、改品質或回算 outcomes。

#### 2026-11-10 TPEx 處置資訊官方查詢路徑複核

官方[上櫃處置查詢頁](https://www.tpex.org.tw/zh-tw/announce/market/disposal.html)提供處置日期區間，並可選「全部上櫃有價證券」；頁面說明資料自 2003-09 起提供。另有[每日公布處置資訊 CSV 商品](https://eshop.tpex.org.tw/zh/product/detail/B67FFF1FA60285D9232DE2C017EDA26C)，包含 `DISPOSAL_INFORMATION.CSV`，標示每日 22:00（UTC+8）產製、資料起始日 2019-02-14，歷史資料可按月訂購，頁面標示 NT$3,000／月。官方[OpenAPI](https://www.tpex.org/openapi/)亦列出上櫃歷史停復牌資訊端點；此輪未讀取其契約或擷取資料。這是公開歷史查詢、訂閱 CSV 與 OpenAPI 三種不同取得路徑；現有 5 個 TPEx 處置命中仍只有頁面文字候選／快照，尚未取得完整區間的原始 HTTP bytes、收據及逐筆來源時鐘。這些官方頁面只指出後續可執行查詢入口，不代表完整覆蓋、原始收據、歷史 PIT 或來源接受已完成。
