# 月營收／季報缺件呈現（2026-11-08）

## 唯讀資料核對

使用連線的 SQLite Inspector，只執行 SELECT；沒有更新、回填或重建資料。

- `fundamental_monthly_revenues` 唯讀正式 DB 重新讀回（2026-11-09）：`degraded` 719 列（期別 2014-04 至 2026-08），`observed` 251,232 列（期別 2014-04 至 2026-09），合計 251,951 列。相較先前 251,230 筆 observed，增量為已追加的 `3712/2026-01`、`2026-02` 更正來源版本。這是表內記錄數，不等於可用於每種產品用途的資格數。
- 2026-11-10 以正式 key grain `(stock_code, period)` 重算：共 251,916 個不同公司／期別鍵、719 個 degraded 鍵；其中 35 鍵同時有 observed 版本，故目前所稱的 **684 個缺口**是「沒有 observed 替代版本的 degraded 鍵」，不是所有 degraded 列，也不代表數值全數不存在。684 鍵中 662 鍵集中在 `4130`（145）、`5371`（145）、`8183`（145）、`2867`（142）、`6806`（85）；其餘為 `6884` 兩鍵及 20 個單鍵。TPEx 官方月報已為 `4130/2014-04`、`6806/2021-01` 找到與 degraded snapshot 一致的數值，但仍缺公告可得時鐘與修訂鏈，因此不解除缺口或 PIT 限制。精確 key-grain SQL：按公司／期別分組，計算 `MAX(quality='observed')` 與 `MAX(quality='degraded')`，再分別累加 `has_degraded`、`has_degraded AND NOT has_observed`、`has_degraded AND has_observed`；唯讀結果為 `719 / 684 / 35`。
- `3712`：degraded 列為 `2026-01`、`2026-02`，來源 `mops.monthly_revenue_static_snapshot`，version `mops-static-snapshot-monthly-revenue-2026-06-16`；兩筆 `announced_date` 均為 NULL，`available_date=2026-06-18`。
- `2330`：`fundamental_statement_items` 沒有 `period` 命中 2026-Q2 的列；較舊 `financial_data.*_csv` 的正式列最新期別為 2023-Q4、公告日為 NULL 且 quality 為 degraded。這不等於本機完全沒有 2026-Q2 數值：另表 `fundamental_current_observations` 已有 161 列、11 個來源版本。只讀分組核對其中最新官方 MOPS current-HTML v3 捕獲有 42 個不同項目：資產負債表 16、綜合損益表 19、現金流量表 7；捕獲日為 2026-10-05。前兩表的期別基礎分別核為期末與年初累計；現金流量表基礎仍為 unknown；42 列的 `aggregate_feature_eligible` 全為 0。故現行快照已有部分可展示數值，但不補正式 statement row coverage、歷史 PIT 或 aggregate feature eligibility。

<a id="2026-11-10-2330-q2-current-snapshot-readback"></a>

### 2026-11-10 2330／2026-Q2 現行快照表讀回

SQLite Inspector 只讀核對 `fundamental_current_observations` 的指定公司／期別，最新 MOPS current-HTML v3 各來源版本如下：

| 報表 | 最新來源版本列數／項目數 | basis | basis_verified | aggregate_feature_eligible |
|---|---:|---|---:|---:|
| 資產負債表 | 16／16 | `period_end` | 1 | 0/16 |
| 綜合損益表 | 19／19 | `year_to_date_cumulative` | 1 | 0/19 |
| 現金流量表 | 7／7 | `unknown` | 0 | 0/7 |

最新來源觀測時間落在 2026-10-05 01:03–01:05 UTC；現金流量表版本觀測為 01:05:48 UTC。舊版觀測列仍保留，因此 161 是 11 個來源版本的歷史記錄總數，42 是三個最新 v3 快照的唯一項目數，不應相加成新 coverage。此結果補充了「formal statement rows = 0」之外的現行快照狀態；沒有寫資料、mapping 或來源接受，也沒有把現行快照升格為正式 PIT 季報。

### 後續證據時態註記（2026-11-09）

上列 `2330` 及下方「仍缺 candidate」描述保留 2026-11-08／較早 SQLite 唯讀截面的原始判讀，不能解讀成 2026-11-09 之後的最新來源調查。後續已取得官方發布日期與目錄來源、核對四頁 IR 財務報表 candidate 的 receipt/hash，並找到官方 65 頁完整財報 URL；完整 65 頁 PDF bytes/hash 已保存為 candidate，SEC EDGAR 6-K 證明報告最遲於 2026-08-14 公開；HTTP receipt、first-public／MOPS 公告時鐘、PDF 與 T164 numeric source-version 綁定、candidate disposition 與來源接受仍未完成，正式 Q2 statement rows 仍為 0。見[2026-11-09 2330／2026-Q2 官方發布來源補證](#2026-11-09-2330-q2-official-publication-source)及[官方 65 頁財報直接來源再核對](#官方-65-頁財報直接來源再核對)。`6884/2026-08` 的 TPEx OpenAPI aggregate raw 數值候選也於後續核對，但公告時分及單位契約仍未確認，詳見[6884 候選複核](#2026-11-09-tpex-6884-2026-08-candidate-review)。

## 程式接線

- 個股研究基本面區：SQLite 月營收／財報 source `row_count=0` 時顯示專屬提示；有 source receipt `expected_period` 就呈現期別並說明零列不等於未申報，沒有時明示無法判斷特定期別缺件。
- 推薦結果「來源與資料日期」區新增收合式「本次基本面資料診斷」。只讀唯一且 `result_id`、schema、scope 相符的 `current_fundamental_lineage` execution event，展開 requests、觀測 quality／period／source／version／availability fields 及 diagnostics。事件缺漏、重複或身份不符時不以目前資料補值。
- 沒有改 recommendation eligibility、score、threshold 或 source quality policy，也沒有更動 SQLite／候選資料。

## 來源版本與 gate 唯讀追查

- 正式月營收 availability mapping 位於 `TWStockConfig` 管理的 `meta_data/monthly_revenue_availability.csv`。MOPS 正式 mapping 需符合 `formal-availability.v2`、具公告原件 provenance，並明填 `target_source_version`；`FundamentalSQLiteProvider` 以公司／期別、as-of、公告日、可得日及數值列 `source_version` 精確核對 mapping。announcement 缺失或 mapping 不匹配時，PIT firewall 不放行。
- recommendation 的正式 PIT 路徑由 `RecommendationService` 建立 fundamentals input session，呼叫 `FundamentalSQLiteProvider.load_monthly_revenues()`，再由 evaluator 依 policy 決定是否需要 YoY。啟用月營收條件但缺少合規的當期或去年同期資料時，候選以 missing/skipped 處理；純技術策略不因未啟用的月營收條件而阻擋。`quality` 是輸入診斷欄位，不是獨立 gate；不可推論所有 `degraded` 一律失格，也不可把可得時間有效等同於 quality 已修復。
- 唯讀正式 DB 查詢確認 719 筆 `degraded` 月營收列全數來自 `mops.monthly_revenue_static_snapshot` 且公告日皆空。另有 31 個具精確 MOPS 事件／數值版本綁定的 `mops.monthly_revenue_f22_detail_revision` 新列：mapping `target_source_version` 與各新列版本逐鍵相同，`available_date=2026-10-30`；同 key 的 2026-06-16 舊 snapshot 仍維持 degraded，不能借用新版公告時鐘。此次只讀查核 mapping／DB metadata，沒有重算 31 份 HTML 原件 hash。
- `3712/2026-01`、`2026-02` 各只有一筆正式 static snapshot 列，且 mapping CSV 對應列是 `manual.retroactive_baseline_mapping`，公告日與 `target_source_version` 均空，並非正式 F22 mapping。已保存的官方 F22 原件是母公司／子公司 selector 頁，非單一 issuer-period 營收明細；目前不能判斷母公司 `co_id=3712` 的回應，也不能替 33 個子公司推定必要性或合併口徑。兩列仍維持 degraded。
- `2330/2026-Q2` 在正式 statement 表沒有命中列，DB 現有最新期別為 2023-Q4；由此只能說明本機正式 SQLite 查詢結果，不能證明未申報。仍缺 issuer-period expected-period／coverage receipt 與可核驗的 candidate 或公告事件版本鏈，UI 因此不標成已確認漏報。

以上查核沒有執行正式 Gate、沒有重掃原件、沒有寫入資料或 mapping。`quality` 與 eligibility 的分離及目前的精確來源版本守衛已足以支持此次呈現；本次不新增另一組 reason code，避免把仍未查明的 selector／未申報狀態編碼成確定原因。若未來需要更細原因，應直接沿用 source diagnostics 與 coverage/expected-period 欄位，並以新證據定義 code。

## 2026-11-08 精確期別公告事件抽核

針對 719 筆 `degraded` 中的 686 筆「缺精確 F22 事件」抽查三個正式列：`1528/2025-09`、`1709/2022-10`、`2433/2022-10`。唯讀比對 `output/mops_harvest_2020_2025/events.csv` 後，三個公司／期別鍵均無精確 F22 事件。對照到的鄰期事件為：

| 正式缺口鍵 | 前一期 F22 | 後一期 F22 | 判讀 |
|---|---|---|---|
| `1528/2025-09` | `2025-08`，2025-09-10 11:59:44 | `2025-10`，2025-11-10 15:06:11 | 不能以鄰期公告時間推定缺口期別的公告時間 |
| `1709/2022-10` | `2022-09`，2022-10-06 17:06:17 | `2022-11`，2022-12-08 17:54:04 | 同上 |
| `2433/2022-10` | `2022-09`，2022-10-11 17:09:40 | `2022-11`，2022-12-09 17:46:50 | 同上 |

原始 EZSearch 窗口 SHA-256 已與 `events.csv` 的 `raw_sha256` 相符：2025-09-09..10 `e6486d313e571d3edf242f1a55cbd6b1b140d28c013ac2aa85e4798075a27c74`、2025-11-09..10 `9fe2645fdc75f8b3ab4b858587ea9d9ac96deee3f84c0d43fecd72516c7bde27`、2022-10-06..08 `fefacc83c92343df0ce80246b443d653af90ae0c6bd34eba75a5db2dbcb845fa`、2022-10-11..15 `daad5c9b181754fab252e55fc4a5ea26fea356eb275a66cc7c93aa577fb481ec`、2022-12-06..08 `cd7aabba563e0b9a9ecef97582b6b34479eec223ece99b3be23d33581467da3a`、2022-12-09..10 `1e5ea9094bd031f98d341f1746638dedc3149881b9a617ce030ec6100a46d4ea`。`events.csv` SHA-256 為 `c0c6eadd04872e3ca44a85eff88bb99ae844e74d04ff3c1e8f255c53cbf6944f`。

MOPS 官方月營收彙總頁可按市場／期別查到當前統計，但頁首「出表日期」是該彙總頁的輸出日期，並非逐公司原始公告時間；例如[上市公司 113 年 1 月彙總](https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_113_1_0.html)頁首顯示出表日期 115/11/04。這只能協助核對數值，不能替代 F22 事件時間或逐列數值版本證據。MOPS issuer-period 詳頁在本輪網頁工具不可直接讀取；本機 shell DNS 也無法連線，沒有取得缺口期別的新 raw bytes。故本次精確抽核新增的正式回填數為 **0**，三鍵維持 `degraded`；這是有限抽核，不能推論其餘 683 鍵都未申報或永遠無法取得。下一步須對缺口鍵取得其精確 issuer-period 詳頁／公告原件與數值版本綁定，再逐鍵建立 mapping；不得以鄰月公告或彙總頁輸出日批量回填。

另就 `1528/2025-09` 找到一項數值交叉核對：官方[上市公司 114 年 9 月月營收表](https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_114_9_0.html)標示出表日期 115/11/06，並列 `1528 恩德` 當月營收 `290,203` 千元，與正式表舊 snapshot 的數值一致。這證明該數值出現在 2026-11-06 的 MOPS 當前彙總快照；它沒有提供該期原始公告時間或本地可驗證的 raw bytes/hash，不能把舊列升成歷史 PIT `observed`。該鍵因此仍 `degraded`，但數值差異風險已由官方快照交叉核對；可再把該頁保存為明確 future-only snapshot candidate，等待原件 custody 與資料契約評估。

### 2026-11-09 MOPS 歷史詳頁 UI 交叉核對

透過 MOPS 官方[月營業收入歷史資料查詢](https://mopsov.twse.com.tw/mops/web/t05st10_ifrs)，逐鍵選擇「歷史資料」並提交公司代號／民國年度／月份。三筆頁面均明示公司、期別與新台幣仟元；其「本月」數值與正式 `fundamental_monthly_revenues` 舊 snapshot 完全相同：

| 鍵 | MOPS 歷史詳頁本月營收（新台幣仟元） | 正式舊 snapshot | 頁面提供的原公告時間 | 判讀 |
|---|---:|---:|---|---|
| `1528/2025-09` | 290,203 | 290,203 | 未顯示 | 數值核對通過，公告時鐘／版本鏈仍缺 |
| `1709/2022-10` | 1,098,776 | 1,098,776 | 未顯示 | 數值核對通過，公告時鐘／版本鏈仍缺 |
| `2433/2022-10` | 257,446 | 257,446 | 未顯示 | 數值核對通過，公告時鐘／版本鏈仍缺 |

這次官方 UI 查詢證明三筆舊 snapshot 的當前值與 MOPS 所示歷史詳頁一致，降低數值錯誤疑慮；查詢結果不是原始申報的歷史版本快照，頁面沒有原公告日期／時間，本機也未取得回應 HTML bytes 與 SHA-256。官方 F22 harvest 對應期別仍無 exact event。因此三列 `announced_date`、`available_date` mapping 與 `quality=degraded` 均不變；不可把目前可查值當作當年公告版本，也不可用鄰月公告時間代替。

### 2026-11-10 TWSE 個股 PDF 值核對補充

另以 TWSE 官方個股資訊 PDF 做兩筆值核對：

| 缺口鍵 | 官方 PDF 產製日與列示值 | 正式舊 snapshot | 判讀 |
|---|---|---:|---|
| `1528/2025-09` | [1528 個股資訊](https://www.twse.com.tw/pdf/ch/1528_ch.pdf)，`2026/11/09`；`290,203,000` 元 | `290,203` 仟元 | 單位換算後相同 |
| `2207/2022-10` | [2207 個股資訊](https://www.twse.com.tw/pdf/ch/2207_ch.pdf)，`2026/11/09`；`20,746,066,000` 元 | `20,746,066` 仟元 | 單位換算後相同 |

這增加兩項官方值層級的交叉核對，但這些會更新的公司資訊彙整 PDF 沒有提供缺口期別的原始 F22 公告時鐘，也沒有在本輪保存 PDF raw bytes、HTTP headers／receipt 或數值版本 hash。產製日只能支持相同數值出現在 2026-11-09 的官方彙整頁，不能回推該值於 2025／2022 年的可得日；因此 684 個未解鍵及這兩鍵的 PIT／quality／mapping 狀態均不變。本項調查未寫正式資料或 mapping。

### 2026-11-10 稀疏缺件鍵第三方 public-by 時鐘候選

一般網路搜尋取得下列第三方頁面線索；它們的標示時間可作「同值資訊至遲已出現在該頁」的 public-by 候選，不等於 MOPS／發行人原始公告時間：

| 缺口鍵 | 第三方頁面標示時間 | 頁面列值 | 對照與限制 |
|---|---|---:|---|
| `1528/2025-09` | MoneyDJ 頁 `2025-10-10 23:57`；搜尋索引中的銀行新聞鏡像顯示 `23:57:06` | `290,203` 仟元 | 原 MoneyDJ 頁可開啟，鏡像本輪因 cache miss 未能重開；秒級時間僅保留為搜尋索引線索。數值與 2026-11-06 MOPS 詳頁／彙總、正式舊 snapshot 及 2026-11-09 TWSE 個股 PDF 相同；未取得 MOPS event ID、raw bytes／hash 或 snapshot source-version 綁定。 |
| `8279/2025-08` | CMoney `2025-09-09 09:20`（頁面另標更新 `15:10`） | 約 `177,697` 仟元 | 文章稱 8 月合併營收 1.78 億元；值可由後期同比欄交叉核對，但原始 MOPS 公告事件與版本鏈未取得。 |
| `6859/2022-10` | 鉅亨 `2022-11-28 10:37` | `62,850` 仟元 | 上櫃掛牌新聞列 10 月營收 6,285 萬元及前 10 月累計；它是較晚的第三方重述，不是原申報公告。 |
| `6884/2025-08` | MoneyDJ 搜尋索引 `2025-09-04 23:57`；鉅亨頁索引 `2025-09-05 08:22` | `91,899` 仟元 | 兩個搜尋結果列相同數值；與正式舊 snapshot 及後期 6884 同比欄一致。原件頁面本輪未成功重開，沒有對應官方 F22 event／raw hash／版本鏈。 |
| `2012/2022-10` | 鉅亨 `2022-11-26 00:03` | `814,191` 仟元 | 直接報導列出 10 月值及前 10 月累計，與正式舊值相同；原始申報 event／version 尚未綁定。 |
| `2433/2022-10` | 第三方新聞日誌記載 MoneyDJ `2022-11-10 21:19:40` | 約 `257,446` 仟元 | 新聞日誌列出標題與時分秒；原 MoneyDJ 文章本輪未定位／重開，因此僅是索引級時間候選。 |
| `3219/2022-10` | Yahoo／中央社 `2022-11-10 01:31` | `140,632` 仟元 | 可開啟文章列出公司、期別與單位；時間是新聞頁刊載時間，不是 MOPS 原始 event clock。 |
| `3466/2022-10` | CMoney `2022-11-10 17:40` | 約 `96,473` 仟元 | 文章列出合併營收 9.65 千萬元；搜尋結果顯示更新於 12/09，首次頁面時間可作候選，仍需原件 custody。 |
| `5457/2022-10` | CMoney `2022-11-10 17:40` | `1,838,900` 仟元 | [CMoney 月營收報導](https://www.cmoney.tw/notes/note-detail.aspx?nid=542016)標示發布時間並報導 18.39 億元；可支持第三方 public-by 候選及數值量級交叉核對，不能取代 MOPS 原公告版本。 |
| `6823/2023-10` | CMoney `2023-11-10 09:20`（更新 `15:10`） | 約 `28,179` 仟元 | [CMoney 月營收報導](https://www.cmoney.tw/notes/note-detail.aspx?nid=740484)列 2.82 千萬元；精度不足以單獨證明正式精確值 `28,179`，只保留 public-by 與數值量級候選。 |
| `1735/2023-04` | CMoney article archive query date `2023-05-09`；索引內頁面標示更新 `2023-06-09 09:20` | 約 `178,002` 仟元 | [CMoney 2023-05-09 分頁索引](https://www.cmoney.tw/notes/?bid=22814&date=2023-5-09&p=54)列出日勝化 4 月營收文章及 1.78 億元；detail 頁未能重開，日期僅作 archive-index 候選，不視為可驗證的原始發布時鐘。 |

上述頁面分別為[MoneyDJ 1528 報導](https://www.moneydj.com/kmdj/news/newsviewer.aspx?a=7f1a962d-8931-43fc-9860-717cee49d7e0)、[MoneyDJ 銀行新聞鏡像](https://taishinbankrwd.moneydj.com/ETFWeb/HTML/ETKMDJNEWSContent.DJHTM?A=%7B7F1A962D-8931-43FC-9860-717CEE49D7E0%7D&cls=SPX%2CHW00&type=1)、[CMoney 8279 報導](https://www.cmoney.tw/notes/note-detail.aspx?nid=996581)、[鉅亨 6859 報導](https://news.cnyes.com/news/id/5020636)、[MoneyDJ 6884 報導](https://www.moneydj.com/kmdj/news/newsviewer.aspx?a=9b501e49-b7b3-4347-96e2-92340937171a)、[鉅亨 6884 報導](https://news.cnyes.com/news/print/6141465)、[鉅亨 2012 報導](https://news.cnyes.com/news/id/5020041)、[2433 第三方新聞日誌](https://stockluckydraw.com/news/news_todayM.php?news_date=2022-11-10&page_id=1)、[Yahoo／中央社 3219 報導](https://tw.stock.yahoo.com/news/%E5%85%AC%E5%91%8A-%E5%80%9A%E5%BC%B7%E7%A7%91-2022%E5%B9%B410%E6%9C%88%E5%90%88%E4%BD%B5%E7%87%9F%E6%94%B61-41%E5%84%84%E5%85%83-%E5%B9%B4%E5%A2%9E10-093158102.html)、[CMoney 3466 報導](https://www.cmoney.tw/notes/note-detail.aspx?nid=541992)、[CMoney 5457 報導](https://www.cmoney.tw/notes/note-detail.aspx?nid=542016)、[CMoney 6823 報導](https://www.cmoney.tw/notes/note-detail.aspx?nid=740484)及[CMoney 1735 archive 索引](https://www.cmoney.tw/notes/?bid=22814&date=2023-5-09&p=54)。這些線索可協助核對數值並建立較晚的 public-by 下界，但頁面均未提供對應的官方 MOPS F22 event、可驗證的歷史原始回應 bytes／hash，以及與正式舊 snapshot 完整 `source_version`／revision 的綁定。依全用途月營收契約，它們不能代替 `formal-availability.v2` 所需的官方公告原件，不能使舊 snapshot 轉為 `observed`。

因此十一鍵仍維持 `degraded`，mapping 與正式 DB 未變；本輪未保存或寫入第三方頁面原件。`1709/2022-10` 搜尋到的頁面僅提供歷史值，未找到能核實公告時鐘的精確文章；它仍沒有新增可用的 public-by 時鐘候選。`1735/2023-04` 僅有 CMoney archive-index 日期與文章更新時間線索，detail 頁未能重開；`2207/2022-10`、`6561/2022-06`、`6589/2022-06`、`6645/2023-03` 目前也未找到可核實的對應期別報導時間。現行歷史表可交叉核對 `6561/2022-06=254,784`、`6589/2022-06=108,521`、`6645/2023-03=36,245`，均與正式 degraded snapshot 相同（[是方月營收](https://www.wantgoo.com/stock/6561/financial-statements/monthly-revenue)、[台康生技月營收](https://www.wantgoo.com/stock/6589/financial-statements/monthly-revenue)、[金萬林-創月營收](https://www.wantgoo.com/stock/6645/financial-statements/monthly-revenue)）；這些動態歷史表未提供逐期首次公開時鐘，仍只是值層級交叉核對。和泰車官方 IR 現行年表列有 `2022-10=20,746,066`，與 degraded snapshot 相符，但不含首次公開時鐘，僅屬數值交叉核對（[和泰汽車官方財務資訊](https://www.hotaimotor.com.tw/Investor/Finance?tab=revenue)）。

## 驗證

| 檢查 | 結果 |
|---|---:|
| Paper readiness + Portfolio UI tests | 130 passed |
| 個股研究相關回歸（`test_baldr_trial139_feedback.py`） | 5 passed |
| 推薦 lineage 展開測試 | 1 passed；確認推薦列 tuple 未改變 |
| 推薦 execution UI 整檔回歸 | 完整檔案 17 passed、1 failed；失敗測試 `test_ux02_completed_research_keeps_ml_limit_separate` 要求在 `result_status_label` 找「找到」，實作將筆數摘要放在 `progress_label`。此路徑與本次 diagnostics UI 無關；排除此單一舊斷言後同檔 17 passed、1 deselected |
| 必要 Workbench UI tests | 109 passed |
| Update validator | 25 passed、0 failed、4 skipped |
| `py_compile` | passed |
| Document-control route/context | passed |

本次 repo-wide mypy 仍有 8 個錯誤／5 個既有檔案。Document-control 未再報 change-pattern 缺漏；`check --context-metadata` 仍因既有 output junction 連結越界而未全通過。

受控 runner log、機器可讀結果與 Job 收據保存在 Codex visualizations 的 `paper-freshness-qa` 輸出目錄。未做原生 GUI／Owner UAT，也未驗證 formal recommendation gate 的逐列運行結果。

<a id="2026-11-09-3712-官方更正版本回填"></a>

## 2026-11-09 3712 官方更正版本回填

後續以 MOPS `t05st01` 公告清單及詳頁重新核到永崴投控 2026-10-12 17:04:48（台北）更正公告。詳頁明列 2026-01、2026-02 更正後營收為 864,154、424,909（單位：新台幣仟元）；詳頁 raw SHA-256 為 `1b16b43478ec71d5362317e433de761e578fd35b9d64441e0a8e1dad04f7f882`。原件與請求明細保存在 Codex visualizations 的 `3712_mops_correction_evidence/`。

兩筆正式 availability mapping 均採 `formal-availability.v2`、`official_announcement`、revision 1，target source version 精確綁定 `mops-t05st01-detail-20261109-1b16b43478ec71d5`，保守 `available_date=2026-11-10`。使用受控 backfill writer 追加 2 筆新版本，並先建立 mapping 備份及 4,208,427,008-byte SQLite online backup（備份 quick_check 由 writer 驗證通過）。正式讀回：

| period | revenue（TWD 仟元） | available_date | quality | source_version |
|---|---:|---|---|---|
| 2026-01 | 864,154 | 2026-11-10 | observed | `mops-t05st01-detail-20261109-1b16b43478ec71d5` |
| 2026-02 | 424,909 | 2026-11-10 | observed | `mops-t05st01-detail-20261109-1b16b43478ec71d5` |

舊 `mops-static-snapshot-monthly-revenue-2026-06-16` 兩列（1,293,115、1,276,375；`quality=degraded`）原樣保留。因更正詳頁是在公告後保存，2026-11-10 是此新版本保守可得日；不得回填為公告日即可讀，也不構成 2026-11-10 前 PIT 資格。母公司原 F22 詳頁未在本輪獨立重開，`f22_numeric_detail_verified=false`；不得將本次結果擴張至 3712 子公司或其合併營收。

驗證收據 `single_owned_qa_1f5e240715f1401192b182c80c1988be/receipt.json`：退出碼 0、8 GiB Job／12 process 限制讀回通過、無殘留程序、Job／child handles 關閉、mutex 釋放；輸出逐筆核對新增列、mapping hash 綁定及舊版本保留。formal SQLite 與 mapping 已追加；未跑整體 recommendation Gate、未宣稱歷史 PIT 或 ML 資格。

### 2026-11-09 所有 degraded key 對照本機 F22 harvest

將正式 SQLite 的 719 個 `degraded` 公司／期別鍵逐鍵比對六份既有 MOPS harvest `events.csv`（`mops_harvest_2013_2019` 941 列、`mops_harvest_2014_2019` 111,872 列、`mops_harvest_2020_2025` 134,981 列、`mops_harvest_2026` 19,983 列、`mops_harvest_pub_2014_2026_backfill20261029` 0 列、`mops_harvest_rotc_pub_2014_2026` 0 列）。精確 F22 事件交集共 33 鍵：

| 公司 | 期別 |
|---|---|
| 2392 | 2026-01、2026-02、2026-04 |
| 2608 | 2026-01 至 2026-04 |
| 3041 | 2025-07 至 2025-12 |
| 3437、3466、4304、5460、8942 | 2026-04 |
| 3712 | 2026-01、2026-02 |
| 6111 | 2025-04 至 2025-12 |
| 6776 | 2026-01 至 2026-04 |

其中 31 鍵已各有正式 `mops.monthly_revenue_f22_detail_revision` observed 版本；3712 兩鍵已有 MOPS 更正詳頁版本（正式來源 `financial_data.monthly_revenue_csv`，source version `mops-t05st01-detail-20261109-1b16b43478ec71d5`）。舊 `mops.monthly_revenue_static_snapshot` degraded 版本保留作歷史版本，不覆寫。其餘 686 鍵未命中這些本機 F22 harvest；唯讀正式 DB 逐鍵讀回發現，其中 2 鍵（`2867/2026-01`、`2867/2026-02`）另有 quality=`observed` 的同值 snapshot 列。正式 availability CSV 為這兩鍵記錄 `mops-t05st01-list-2867-1150414-170038-0caeb29085e28dd3`、公告時間 `2026-04-14T17:00:38+08:00`、source hash `0caeb29085e28dd334640aa494abdefd0239f867e14f6ac16b11dd0148dc2856` 及精確 target source-version；該 hash 在本輪檢查的本機 MOPS harvest／候選目錄未找到對應原件，故未獨立重算 bytes。這兩列沒有新增營收值，只補上公告時間 mapping；舊 degraded 列仍保留。按唯一公司／期別鍵彙總，719 個 degraded keys 中 **35 鍵同時有 observed 列**（33 個具 F22／更正詳頁版本、2 個有上述 t05st01 announcement mapping），另 **684 鍵沒有 observed 替代列**。本機沒有證據可證明未申報，也沒有精確 issuer-period 詳頁／公告時鐘可為這 684 鍵建立新 mapping。故此輪可安全新增正式月營收數值列為 **0**，不以缺事件推定零營收或未申報。

### 2026-11-09 684 缺件鍵官方詳頁抽核

以目的性選樣涵蓋 2014–2026 年的 10 個無 observed 替代列鍵，向官方 MOPS `ajax_t05st10_ifrs` 詳頁各作一次批次唯讀擷取，並把詳頁「本月」值與正式 degraded snapshot 讀回比對：

| 公司／期別 | 官方 MOPS 詳頁 | 詳頁本月值（新台幣仟元） | 正式 degraded 值 | 結果 |
|---|---|---:|---:|---|
| 2867/2014-04 | [MOPS](https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs?encodeURIComponent=1&step=1&firstin=1&off=1&keyword4=&code1=&TYPEK2=&checkbtn=&queryName=co_id&inpuType=co_id&TYPEK=all&isnew=false&co_id=2867&year=103&month=04) | 9,212,290 | 9,212,290 | 相同 |
| 4130/2017-06 | [MOPS](https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs?encodeURIComponent=1&step=1&firstin=1&off=1&keyword4=&code1=&TYPEK2=&checkbtn=&queryName=co_id&inpuType=co_id&TYPEK=all&isnew=false&co_id=4130&year=106&month=06) | — | 37,388 | 詳頁回覆「公開發行公司不繼續公開發行」 |
| 5371/2019-12 | [MOPS](https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs?encodeURIComponent=1&step=1&firstin=1&off=1&keyword4=&code1=&TYPEK2=&checkbtn=&queryName=co_id&inpuType=co_id&TYPEK=all&isnew=false&co_id=5371&year=108&month=12) | 4,162,741 | 4,162,741 | 相同 |
| 6806/2021-03 | [MOPS](https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs?encodeURIComponent=1&step=1&firstin=1&off=1&keyword4=&code1=&TYPEK2=&checkbtn=&queryName=co_id&inpuType=co_id&TYPEK=all&isnew=false&co_id=6806&year=110&month=03) | 480,415 | 480,415 | 相同 |
| 1709/2022-10 | [MOPS](https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs?encodeURIComponent=1&step=1&firstin=1&off=1&keyword4=&code1=&TYPEK2=&checkbtn=&queryName=co_id&inpuType=co_id&TYPEK=all&isnew=false&co_id=1709&year=111&month=10) | 1,098,776 | 1,098,776 | 相同 |
| 3219/2022-10 | [MOPS](https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs?encodeURIComponent=1&step=1&firstin=1&off=1&keyword4=&code1=&TYPEK2=&checkbtn=&queryName=co_id&inpuType=co_id&TYPEK=all&isnew=false&co_id=3219&year=111&month=10) | 140,632 | 140,632 | 相同 |
| 8183/2024-06 | [MOPS](https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs?encodeURIComponent=1&step=1&firstin=1&off=1&keyword4=&code1=&TYPEK2=&checkbtn=&queryName=co_id&inpuType=co_id&TYPEK=all&isnew=false&co_id=8183&year=113&month=06) | — | 541,742 | 詳頁回覆「公開發行公司不繼續公開發行」 |
| 1528/2025-09 | [MOPS](https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs?encodeURIComponent=1&step=1&firstin=1&off=1&keyword4=&code1=&TYPEK2=&checkbtn=&queryName=co_id&inpuType=co_id&TYPEK=all&isnew=false&co_id=1528&year=114&month=09) | 290,203 | 290,203 | 相同 |
| 6846/2025-09 | [MOPS](https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs?encodeURIComponent=1&step=1&firstin=1&off=1&keyword4=&code1=&TYPEK2=&checkbtn=&queryName=co_id&inpuType=co_id&TYPEK=all&isnew=false&co_id=6846&year=114&month=09) | 59,169 | 59,169 | 相同 |
| 6884/2026-08 | [MOPS](https://mopsov.twse.com.tw/mops/web/ajax_t05st10_ifrs?encodeURIComponent=1&step=1&firstin=1&off=1&keyword4=&code1=&TYPEK2=&checkbtn=&queryName=co_id&inpuType=co_id&TYPEK=all&isnew=false&co_id=6884&year=115&month=08) | 184,914 | 184,914 | 相同 |

此為目的性樣本而非統計抽樣；10 個鍵中 8 個目前詳頁值與正式歷史值相同，2 個已停止公開發行而無現存詳頁值。它只證明目前頁面仍可呈現數值，不建立歷史首次發布時間或修訂版本。擷取工具只回呈現文字，取得時間僅有 UTC 日期粒度 `2026-11-09`，沒有原始 HTTP bytes／headers／hash。另將 10 鍵各自對應的下一個申報月份 raw F22 窗口（`10305`、`10607`、`10901`、`11004`、`11111`、`11307`、`11410`、`11509`）之既存 `payload.data[]` 以 `COMPANY_ID` 與 `AN_CODE=F22` 精確查找，10/10 均無該鍵公告列，未發現該些窗口的 parser 漏列。完整符合「數值＋公告時間＋原件版本/hash」的鍵數仍為 **0/10**，不能用目前詳頁或工具擷取日替代原公告／修訂時鐘；未新增 observed row、mapping 或修改正式 DB，其餘未抽樣鍵狀態不變。

<a id="2026-11-09-2330-q2-official-publication-source"></a>

<a id="2026-11-09-2330-q2-full-report-candidate-custody"></a>

## 2026-11-09 2330／2026-Q2 官方完整報表 candidate custody

從台積電官方財報目錄的 `2026 Six Months` 連結下載完整英文合併財報，保存於 `.codex_task/tasks/nonml/root/tsmc_q2_20261109_full_pdf/TSMC_2026Q2_Consolidated_Financial_Statements_E_2.pdf`：1,911,452 bytes，SHA-256 `130a10e725e3a46a4a60645d5a5359662b8f97ee6772c852cc71cfc0a6643394`，PDF parser 嚴格讀取通過、65 頁（63 頁有可抽取文字）。檔案來源是官方[財報目錄](https://investor.tsmc.com/english/financial-reports)的 `2026 Six Months` 連結，官方完整 PDF URL 為 `https://investor.tsmc.com/sites/ir/financial-report/2026/TSMC%202026Q2%20Consolidated%20Financial%20Statements_E_2.pdf`。瀏覽器下載未提供 HTTP status／headers，故不宣稱取得 HTTP receipt；完整檔案與頁數、hash、四筆橋接值及限制已記入本機 [candidate receipt](../../.codex_task/tasks/nonml/root/tsmc_q2_20261109_full_pdf/candidate_receipt.json)，receipt SHA-256 `82627ae1854b7fbf201aa8b05a2d0d1b2b5f0fceb25ae2511f72a2cf91ef843e`。

官方 PDF 第 7–8 頁的六個月累計現金流明細，重新確認 T164 四筆差異皆可精確橋接：`A32230=-21,941,070`（−28,028,952＋6,087,882）、`A32990=172,830,150`（70,327,983＋102,502,167）、`B09900=-3,754,267`（−4,344,665＋590,398）、`C01200=35,563,552`（35,600,000−36,448），單位均為新台幣仟元。完整官方 PDF bytes/hash custody 與算術對帳已完成，但文件是截至 6/30 的六個月累計報表。後續只讀來源核對找到 MOPS F26/F27/F28 EZSearch 公告事件時間 `2026-08-14 13:46:30 +08:00`，以及 T57 報告上傳時間 `2026-08-14 13:59:44 +08:00`；兩者是 2026-10-26 擷取的官方 listing 證據，不等同 first-public timestamp。保存的 172 列 T164 數值版本沒有同時點原始回應可證明於該公告事件時已提供，因此數值版本與公告事件的同期綁定、candidate disposition 及來源接受仍未完成。正式 `2330/2026-Q2` statement rows 仍為 0，未授予 PIT、Gate 或 ML 資格。新核對細節與 hash 見 [numeric source binding receipt](../../.codex_task/tasks/nonml/root/tsmc_q2_20261109_full_pdf/numeric_source_binding_receipt.json)。

#### SEC public-by date 與 Exhibit 99.1 全文複核（2026-11-10）

重新開啟 SEC EDGAR 的 2026-08-14 Form 6-K（accession `0001046179-26-000541`）及其 [Exhibit 99.1 全文](https://www.sec.gov/Archives/edgar/data/1046179/000104617926000541/a2026q2consolidatedreport-.htm)。6-K 簽署日期為 2026-08-14；Exhibit 99.1 是英文 HTML 財報全文，標示為原中文財報的英文譯本，期間截至 2026-06-30，並含資產負債表、三個月與六個月綜合損益表及六個月現金流量表。[SEC 原始 submission header](https://www.sec.gov/Archives/edgar/data/1046179/000104617926000541/0001046179-26-000541-index-headers.html)列出 `<ACCEPTANCE-DATETIME>20260814060233`；SEC Webmaster FAQ 定義此欄位時間為 EST，故記錄其來源原生時鐘 `2026-08-14 06:02:33 EST`，不將它轉成 MOPS／台北時鐘。SEC FAQ 也明確指出 EDGAR 沒有記錄內容首次可在 sec.gov 讀取的時間。因此 header 證明 SEC 接受時間與 conservative public-by date，不是 sec.gov first-public timestamp。台積電 IR 另行連結的 65 頁 PDF 與 SEC HTML 是不同格式的文件，未建立 bytes identity，也沒有從本次網頁讀取保存 SEC response bytes／headers／hash。欄位語義與證據限制另以 candidate-only 收據保存：[SEC acceptance clock addendum](../../.codex_task/tasks/nonml/root/tsmc_q2_20261109_full_pdf/sec_acceptance_clock_addendum_20261110.json)，SHA-256 `506b1d4537a7129dc2c5f797ba649c63b6eb219b1c29d75a2f3598dc2ea18fe1`；該 addendum 沒有冒稱保存 SEC 原始 bytes。

因此 SEC header 補上了 acceptance clock，但 SEC exhibit 仍不是 first-public timestamp，也尚未逐列將 SEC HTML 數字與保存的 T164 source-version 綁定。另由 2026-10-26 擷取的官方 MOPS listing 證據可見公告事件時間 `2026-08-14 13:46:30 +08:00`、T57 報告上傳時間 `2026-08-14 13:59:44 +08:00`；這兩個 MOPS 時鐘仍不證明 2026-09-07 捕獲的精確 T164 response body 當時已提供。詳見 [SEC publication addendum](../../.codex_task/tasks/nonml/root/tsmc_q2_20261109_full_pdf/sec_publication_addendum.json)、[SEC acceptance clock addendum](../../.codex_task/tasks/nonml/root/tsmc_q2_20261109_full_pdf/sec_acceptance_clock_addendum_20261110.json) 與 [numeric source binding receipt](../../.codex_task/tasks/nonml/root/tsmc_q2_20261109_full_pdf/numeric_source_binding_receipt.json)。T164 數值候選的 row-level source-version／修訂綁定、正式 availability mapping 與來源接受仍未閉合；正式 Q2 statement rows 維持 0，沒有寫入正式 DB，也不授予 PIT、Gate 或 ML 資格。

### 2026-11-10 T164 172 列候選對帳表與雜湊來源逐列交叉核驗

重查發現先前的 `candidate_disposition_table_172.json` 數值並未與其 numeric-source receipt 指向的 172 列 projection 對齊。projection bytes 的 SHA-256 `bab76dfa071973209d0d99d2713165287d63a9426b3d18da209392daad948699`、原始 statement-sources manifest SHA-256 `d8fb8a81caeaaed43337db404bbeb45973a2c5954ebfaae4711857b42a9a02b2` 均符合 receipt，但以 `statement_type + item_code` 將 projection（TWD）除以 1,000 後與 disposition table（NTD thousand）比對：147 列原標為 `direct` 中，112 列有唯一 source row 但數值全不相符，另 35 列沒有唯一 source-code match；2 列 `code_alias` 數值均不相符。9 列 aggregate 中 4 列精確重現、2 列不相符、3 列沒有唯一 code match；4 列 `zero_vs_dash` 中 3 列可對上零值，1 列無唯一 source-code match。10 列 `no_independent_pdf_row` 不作獨立金額判定。逐列差異及來源 hash 已保存於 [candidate-only source-row audit](../../.codex_task/tasks/nonml/root/sec_6k_q2_20261109/candidate_disposition_source_row_audit_20261110.json)，SHA-256 `887d57891d357af367ecaf0b14f3ccf3a37f2c1c7feac53a39ebc41cb0f3a5d3`。

此外，重查 2026-10-27 的 balance-sheet PDF bridge：原 38 筆 `direct_pdf_code_label_value_match` 中有 9 筆候選金額在官方 PDF 第 4 頁完全找不到（按 `value_scale` 正規化並忽略符號做 presence screen）。這 9 筆是父層／合計列：`1470` 可由 PDF 兩列 `80,032,539 + 139,998,509` 精確重建；`2200` 可由四列 `69,960,764 + 173,683,261 + 290,850,560 + 337,435,778` 精確重建；7 個資本公積子項合計 `72,290,839`，對應 PDF 單一 `3200` 列。逐列 screen 及公式見 [prior direct amount screen](../../.codex_task/tasks/nonml/root/sec_6k_q2_20261109/prior_direct_pdf_amount_screen_20261110.json)，SHA-256 `48c8630053036d0eb406db5dda20da1f3c04d719230c004cc5418cbc71ae36cf`。因此除了舊 172 列表格的數值／鍵錯配，先前 147 direct 的整體分類也不能照搬；須重新辨認直接列、父層、PDF 多列合計、別名與無獨立列示項。

以 hash-bound projection 重新核對上述 9 個 item code 的值後，另保存獨立候選修正表：[PDF hierarchy reclassification candidate](../../.codex_task/tasks/nonml/root/sec_6k_q2_20261109/candidate_pdf_hierarchy_reclassification_20261110.json)，SHA-256 `a34c8a9345da199b64c0964856581c6d6178dafd9caf9c8ab286004cdd6e10cd`。若九項修正全部通過人工語義複核，舊摘要中的 `direct 147 / aggregates 5 / no_independent_pdf_row 10` 才應改列為 `direct 138 / aggregates 7 / no_independent_pdf_row 17`；其他類別不變。這是對英文 PDF 的條件式候選計數，沒有回寫綁定中文 PDF bytes 的舊橋接／驗證包，也不表示其餘 direct 已逐列重新驗證。

再以同一 172 列 hash-bound projection、四份既有 row bridge 與 2026-10-27 bridge summary 建立完整候選表：[rebuilt projection-based 172-row crosswalk](../../.codex_task/tasks/nonml/root/sec_6k_q2_20261109/candidate_disposition_rebuilt_from_projection_20261110.json)，SHA-256 `7235e521b1234abf0c31db977d87babd79882b9357e7f33b16b1dc9f0cb00498`。表內 172 個 item code 唯一且全覆蓋，所有數值、單位、scale、source-row hash 均取自 receipt 綁定 projection；不再沿用脫離 projection 的舊 disposition 值。九筆 hierarchy 修正已套入後，候選分類計數為 `direct 138 / aggregates 7 / code_alias 2 / zero_vs_dash 4 / no_independent_pdf_row 17 / unresolved 4`。其餘 163 列分類仍繼承既有 bridge，並在逐列標註尚未於本輪重新開 PDF 語義核對。通用 validator 對這份歷史 candidate 回報 `missing availability_date_basis`，表示它與目前 validator contract 不相容；因此此表是 hash/row-key 對齊的候選重建，不是 validator pass 或完整 172 列 PDF 語義驗收。來源版本時間綁定、四筆現金流語義與來源接受仍未閉合，正式 rows/mapping 維持 0。

錯配也可由雜湊保管的官方英文 PDF 直接確認：資產負債表現金 candidate table 為 `2,423,711,872`，T164 projection 與 PDF 第 4 頁均為 `3,134,218,213`；營收 candidate table 為 `1,270,381,000`，projection/PDF 第 5 頁為 `1,270,380,250`；營業成本 candidate table `594,538,000`，projection/PDF 為 `410,069,555`；毛利 candidate table `675,843,000`，projection/PDF 為 `860,310,695`。單位為新台幣仟元。四筆先前現金流橋接值則在該 projection 中精確存在。故舊 disposition 的 147 筆 direct 對應與「158 筆 fully correspond」總結不成立；不得以舊表作為正式 mapping、來源接受或 PIT 資格依據。正式 statement rows 仍為 0。本次只產生 candidate-only 稽核收據及修正文件，未寫正式 DB、mapping 或 eligibility。

另對 receipt 綁定的 projection 做官方 PDF statement-page 數值 token 掃描：資產負債表 `42/57`、綜合損益表有號數值 `34/37`（忽略報表符號後 `35/37`）、現金流量表 `66/78` 的候選值在對應頁組中出現完全相同的數字 token；已依每列 `value_scale` 正規化，費用符號分開核對。這是粗篩，不證明列項 identity；未命中值可能是破折號零值、PDF 未獨立列示的小計或合併項，不能直接判為 source payload 錯誤。例如 MOPS 原表有 `1470/其他流動資產=220,031,048`，PDF 顯示的相近名稱是 `1479/其他流動資產=139,998,509`；代碼與層級不同，不能視為同一獨立列。此結果要求重建 T164 原始列、階層、代碼與 PDF 呈現列的語義 crosswalk，不能只按相近名稱或 token 接受舊 disposition。掃描與未命中列已記於 [candidate-only projection/PDF scan](../../.codex_task/tasks/nonml/root/sec_6k_q2_20261109/candidate_projection_pdf_numeric_token_audit_20261110.json)，SHA-256 `e4691dc3da18d11d830322f2569273db504aab0b74c8e17e5801bdac99493129`。粗篩未命中不代表 raw payload 有誤；該原始來源只是 2026-09-07 的候選擷取，未證明公告當時可得。

再讀既有 `q2_2330_t164_v2_pdf_disposition_integrity_verified_v2.json` 後確認，`bridge_artifact_binding_verified=true` 與 `row_accounting_verified=true` 僅表示雜湊綁定、172 個代碼列的覆蓋及分類計數一致；該收據明載 `pdf_content_reopened=false`，且 validator 不重讀 PDF 或抽取報表值。因此它不能單獨證明每筆語義列項映射。本輪重開雜湊為 `130a10e725e3a46a4a60645d5a5359662b8f97ee6772c852cc71cfc0a6643394` 的 65 頁英文官方 PDF，抽核資產負債表現金 `3,134,218,213`、營收 `1,270,380,250`、營業成本 `410,069,555`、毛利 `860,310,695`，均與 receipt 綁定 projection 相符。四筆舊 unresolved cash-flow 也可重現算術：`A32230=-28,028,952+6,087,882`、`A32990=70,327,983+102,502,167`、`B09900=-4,344,665+590,398`、`C01200=35,600,000-36,448`。但舊 bridge 綁定的是另一份中文 PDF bytes（SHA-256 `a9c56c17cba6ebd9aaaa0579c1e73eea53a14623e62916bbf26a1080107b78a3`）；英文 PDF 的重開數值只構成選列佐證，沒有追溯補成中文 PDF 對應列或四筆 cash-flow 語義分類。逐筆抽核收據見 [candidate-only PDF reopen](../../.codex_task/tasks/nonml/root/sec_6k_q2_20261109/candidate_projection_pdf_reopen_20261110.json)，SHA-256 `ac539a7c5d1482efe650aceb4e77fbd6c46388f9193040612cc670c62158b928`；完整 172 列語義 crosswalk 與數值來源偏移原因仍待重建，正式 rows/mapping/eligibility 均未變。

下一步應從 receipt 綁定的 projection 和官方財報重新建立完整 172 列的數值／代碼／列項交叉表，查明舊 disposition 數值來源與偏移原因，再重新審核聚合、別名與結構列；publication availability 與來源接受仍須獨立閉合。

## 2026-11-09 2330／2026-Q2 官方發布來源補證

台積電官方[財報目錄](https://investor.tsmc.com/english/financial-reports) 的 `2026 Six Months` 連到 65 頁英文合併財報；網頁解析內容包含 2026 上半年財報與先前四筆 T164 現金流橋接明細。官方[財務日曆](https://investor.tsmc.com/english/financial-calendar)列出 2026-07-16 的 2Q26 結果說明會，官方[第二季發布稿](https://investor.tsmc.com/english/encrypt/files/encrypt_file/qr/phase4_reports/2026-07/887682617ea280c69ee0bbec7665804756464837/2Q26%2BEarningsRelease_WoG.pdf)亦標示 2026-07-16。這補強了官方來源身分與報告公開日期。

已有一份同公司官方 IR 四頁財務報表固定候選，`source.pdf` SHA-256 `a55d6aca73ba6246385d885fbb41a4efa55c92033cb644b48fda671814e0754f`，HTTP receipt SHA-256 `ffa03fef8a4dff69e152ee76b7a1ff74d7a3a1a14bb685c625e426be5affaab9`，回應 `Last-Modified: Wed, 15 Jul 2026 03:22:12 GMT`。但該候選 manifest 的 `available_at` 仍以 2026-10-16 批次完成回退，並標為 `candidate_only=true`、`source_use_accepted=false`；它不是上列 65 頁 PDF 的 bytes/hash custody。故官方發布日期已由公司日曆與發布稿補證，完整報表的本機原件 hash、單一 source-version 綁定、candidate disposition 與來源接受仍未完成。正式 `fundamental_statement_items` 仍為 0；本輪不寫正式 SQLite，不授 PIT、Gate 或 ML 資格。

### 官方 65 頁財報直接來源再核對

官方財報目錄現在直接連到 [2026 Q2 合併財報英文 PDF（第 1 頁）](https://investor.tsmc.com/sites/ir/financial-report/2026/TSMC%202026Q2%20Consolidated%20Financial%20Statements_E_1.pdf)；PDF 封面標示「截至 2026-06-30 六個月」，會計師核閱報告日期為 2026-08-11，並明確涵蓋 2026 年第二季三個月的綜合損益表及六個月的現金流量表。相同報告另有官方分頁 PDF [第 0 頁](https://investor.tsmc.com/sites/ir/financial-report/2026/TSMC%202026Q2%20Consolidated%20Financial%20Statements_E_0.pdf)及[第 2 頁](https://investor.tsmc.com/sites/ir/financial-report/2026/TSMC%202026Q2%20Consolidated%20Financial%20Statements_E_2.pdf)。這確認可直接取得正式來源，不代表本機已保管原始 bytes。2026-11-09 由工作環境再次嘗試本機 HTTP 取得完整 PDF，請求於 DNS 階段失敗：`System.Net.Sockets.SocketException: No such host is known. (investor.tsmc.com:443)`（開始時間 `2026-11-09T12:32:15.2557878+00:00`），未收到 HTTP response，因此無 HTTP status、完整 PDF bytes 或 hash，也沒有建立 hash-bound candidate。既存四頁候選為 127,130 bytes、SHA-256 `a55d6aca73ba6246385d885fbb41a4efa55c92033cb644b48fda671814e0754f`，不可代替 65 頁完整原件。該報告本身是六個月期間文件，不能在沒有明確季度欄位時把六個月累計值誤作 Q2 單季值。正式表仍為 0 列，來源接受與候選 custody 尚待完成；這是該次 DNS 失敗後的狀態，後續取得完整 PDF bytes 見[官方完整報表 candidate custody](#2026-11-09-2330-q2-full-report-candidate-custody)。

2026-11-09 SQLite Inspector 唯讀聚合重新讀回 `fundamental_statement_items` 共 1,645,555 列，皆為 `degraded`：`financial_data.cash_flows_statement_csv` 846,020 列、`financial_data.balance_sheet_csv` 407,990 列、`financial_data.income_statement_csv` 391,545 列，三者最新 `as_of_date` 均為 `2024-03-31`。其中 `2330/2026-Q2` 仍為 0 列。此聚合補充目前正式報表資料的整體 freshness／quality，沒有改寫歷史狀態或推論任何公司漏報；本輪只讀，沒有寫 DB 或 mapping。

### 2026-11-09 季報可得日契約核對

本輪對候選來源契約做唯讀程式核對：`data_module/p0_source_contract_registry.py::resolve_mops_numeric_pit_source_mapping` 已允許數值來源 `mops.financial_statement.raw` 與公告來源 `mops.document_listing.statement_publication`／`mops.t57sb01.statement_publication` 對應到 `pit.quarterly_financials`；當時 `data_module/fundamental_statement_availability_sources.py::STATEMENT_FORMAL_AVAILABILITY_SOURCES` 只接受 `manual.statement_available_date_mapping`、`tej.statement_announcement_pit`、`mops.ezsearch.statement_publication`，沒有接受上述 T57／document-listing 來源，故 mapping loader 會拒絕這些來源。這是獨立於 PDF bytes custody 與 Owner source acceptance 的程式契約缺口。

後續已對齊這兩層契約：`MOPS_STATEMENT_AVAILABILITY_SOURCES` 納入 `mops.document_listing.statement_publication`、`mops.t57sb01.statement_publication` 與 `mops.ezsearch.statement_publication`，且三種 MOPS 公告映射一律必須綁定 `target_source_version`。2026-11-10 root 複核再發現修訂鏈的多 numeric target-version 拒絕原先只套用 EZSearch；已改為套用全部受治理 MOPS 公告來源，並新增 document-listing／T57 缺 target、正向 version-bound 解析及 T57 修訂鏈目標版本衝突測試。隔離 root runner 執行 `tests/test_fundamental_statement_availability_sources.py`：**16 passed**；receipt `.codex_task/tasks/nonml/root/single_owned_qa_43bcd694c15e466581d4d2d3263b9146/receipt.json`，SHA-256 `2b53bd7d674a2d99e81eb185c2ae7c64038d186695164a92bfc98eebf82ebf35`。來源與測試兩個 Python 檔 `py_compile` 通過，receipt SHA-256 `d13b2c04b16522a51b93cefd0b5a52a8317756f7897b94bb93ef7a0888da34d5`；修改來源檔 scoped mypy clean，receipt SHA-256 `4cf2b776d9d4e5cdde327b851805ca64a0a489963bf5bc1791f5b6e1e5c65ef8`。三項均在 root 隔離 Job 中完成，限制讀回、剩餘程序 0、未強制清理。此修正只收斂 loader 契約，不新增 statement mapping、不寫正式資料；PDF bytes／hash custody、Owner source acceptance 與 2330／2026-Q2 正式/PIT/Gate 資格仍未完成。

<a id="2026-11-09-tpex-6884-2026-08-candidate-review"></a>

### 2026-11-09 TPEx `6884/2026-08` 數值候選複核

本機官方 TPEx OpenAPI 原始回應 `output/fundamental_research_candidates/20261007T113818944013Z-e64376b0e76c4266a03b9fc9368329d9/source/tpex.json`（496,547 bytes，SHA-256 `f00e3fdd7060db0db943b7dc53d732df940d038ef208a1b075363e06660bd92`）含 `6884/海柏特`、資料年月 `11508`、出表日期 `1150917` 及當月營收 `184914`；數值與正式 degraded snapshot 相同。capture manifest 記錄官方端點 HTTP 200、擷取時間 `2026-10-07T11:38:48.461489Z`、ETag／Last-Modified 及同一 response hash。該 raw row 沒有公告時分，也沒有單位欄或倍率聲明；擷取時間只能證明資料至遲在 10/07 可取得，不能證明 9/17 當天已可取得。官方 OpenAPI 目錄將端點列為上櫃公司每月營業收入彙總表（[TPEx OpenAPI](https://www.tpex.org.tw/openapi/)），但目前無 API 單位契約接受證據。

本機 2026 OTC F22 harvest 沒有 `6884`、`115年8月營業收入` 精確公告事件；9/16–9/20 的封存回應亦為空／錯誤 payload。故目前不能建立含可信公告時鐘與單位契約的正式 availability mapping；不新增 observed replacement，也不改舊列。這是 719 degraded keys 中一筆有官方 aggregate raw 數值交叉核對、但仍待 issuer-period 原始公告／單位接受的案例；其餘 683 keys 不因本次候選而改變狀態。

後續 web search 找到第一銀行財富管理站轉載的 MoneyDJ 新聞頁，標示 `2026/09/07 23:59:11`，內容列出 `6884`、115年8月、184,914，並明示「單位千元」([第一銀行新聞頁](https://wealth.firstbank.com.tw/investment-tips/trend-insight/news/news-detail?id=%7B184CEDB8-C5E8-4E18-A441-504E87000030%7D)，頁面行文日期及數值可核)。這是二手新聞轉載，不能代替原始 MOPS/TPEx 公告，也未證明該時間是 issuer filing time；與 TPEx OpenAPI 靜態候選的 `出表日期=1150917` 是不同欄位／時鐘，不能互相替代。此線索可協助定位原公告，但不改正式列品質、availability mapping 或來源接受。

後續對本機官方 MOPS EZSearch OTC 原始回應做精確查核：`output/mops_harvest_2026/raw/ezsearch_F22_otc_1150901_1150905.json`、`ezsearch_F22_otc_1150906_1150908.json`、`ezsearch_F22_otc_1150909_1150910.json` 的 `payload.data[]` 均找不到 `COMPANY_ID=6884`；同一批 `events.csv` 也沒有 `6884 / 2026-08 / F22`。這只表示目前封存的 9/1–9/10 官方列表原件沒有該事件，不推論其他未捕獲來源不存在。作正向對照，同一 OTC source 在 2026-10-07 有 `6884/2026-09` F22，公告時間 `2026-10-07 18:46:49 +08:00`，表明此管線可識別該公司後續期別。

官方 TPEx OpenAPI 於 2026-10-07 保存的原始版本仍記錄 `6884`、資料年月 `11508`、當月營收 `184914`、出表日期 `1150917`；HTTP `Last-Modified` 是 `2026-10-07 10:09:30 GMT`，只能作原始回應版本時鐘。原始 API row／schema 沒有單位欄，候選 manifest 亦為 `source_api_unit_explicit=false`、`formal_unit_contract_accepted=false`。雖然官方 TWSE/MOPS 申報畫面說明月營收申報期限及欄位，並未為 TPEx OpenAPI 的這個數值欄提供可直接接受的 unit contract；TPEx 舊公告頁目前回 403，未能用它補強。故 184,914 仍是官方數值候選；雖二手新聞標示「千元」，TPEx API row/schema 沒有單位欄、官方 API unit contract 仍未核實，且精確官方公告時鐘缺失，故維持 degraded；不改正式 DB、availability mapping 或 PIT 資格。

<a id="2026-11-10-3712-correction-availability-effective"></a>

## 2026-11-10 3712 更正版本可得日生效

台北日期進入 2026-11-10 後，依現行 `available_date <= decision_date` 日期粒度 PIT 契約，正式 `fundamental_monthly_revenues` 中 `3712/2026-01` 與 `3712/2026-02` 的兩筆更正版自本日起可供決策輸入：營收分別為 864,154 與 424,909（新台幣仟元），`quality=observed`、`announced_date=2026-10-12`、`available_date=2026-11-10`，且兩筆都綁定 source version `mops-t05st01-detail-20261109-1b16b43478ec71d5`。正式 DB 唯讀查詢同時讀回兩筆新版本及兩筆舊版 degraded snapshot，確認歷史版本均保留。

這只關閉「截至 2026-11-10 缺少 `3712/2026-01..02` observed 替代版本」的 date-effective 子項；不得將更正版套用到 2026-11-10 以前的決策，也不得把更正版時鐘套到舊 static snapshot。母公司／子公司 selector 與 33 個子公司是否應納入合併營收仍待釐清；719 個舊 degraded keys 中另有 684 個尚無 observed 替代列。此更新沒有新增正式 DB 列、改寫舊列或修改 availability mapping。

## 2026-11-10 官方 TWSE Data E-Shop 歷史來源線索

官方[套裝二商品說明](https://eshop.twse.com.tw/zh/mops/detail/000000007af53455017af57a15fe0007)列有 `M03 月營業額` 與 `M17 合併營業收入資料`；Data E-Shop FAQ 說明六個月內資料可線上訂購，較早資料需洽 TWSE，亦提醒檔案產製時間可能晚於網頁公告時間。官方[商品清單](https://eshop.twse.com.tw/en/mops/list)目前顯示套裝二 NT$40,000／月。這證明存在官方付費資料產品與較早期間的洽詢入口，**不證明** M03/M17 歷史檔含 issuer F22 原公告 timestamp、修訂版本鏈或足以建立 PIT 的 first-public time；官方公開頁面目前沒有列出可核驗的 M03 欄位範例或歷史公告時鐘契約。

因此將 TWSE Data E-Shop 列為「可洽詢但尚未驗證 schema／時鐘的付費候選」，不採其檔案產製時間或下載時間代替公司公告時間。未下單、未聯絡供應商，也未變更 684 個鍵、正式 mapping 或資料品質。若後續評估此來源，需先取得 M03/M17 樣本與書面欄位／歷史修訂語義，逐鍵確認下市櫃公司、期別、單位、原始公告時分、版本識別與回補權限；僅確認可提供歷史數值仍不足以解除 PIT 缺口。

## 2026-11-10 MOPS EZSearch 日期篩選 UI 複核

在官方 [MOPS 公告快易查](https://mopsov.twse.com.tw/mops/web/ezsearch) 以公司 `1528`、公告項目 `F22` 查詢，日期欄位可見地設定為民國 `114/10/01` 至 `114/10/31`，並重新按下「搜尋」。查詢完成後，結果仍回傳跨年度清單（可見 `115/10/10`、`115/09/10` 等公告，至 `113/11/10`），並未限縮至輸入月份。因此此 UI 觀察不能用來證明 `1528/2025-09` 的精確公告日期、也不能以結果未顯示某列推論沒有公告。此為頁面可見結果記錄，沒有保存原始 HTTP response bytes、headers 或 digest；它僅確認日期篩選在本次互動中未生效。先前官方詳頁仍只支持目前值與 degraded snapshot 數值相同，不能建立歷史 first-public／revision clock；本次未新增 mapping、未寫正式 DB，也未改資料品質。

重開頁面後另以公司代號 radio 明確選取 `1528`、公告項目 `F22`、主旨 `114年9月營業收入` 查詢；在日期欄清空後再查一次，結果仍顯示「查無公告資料」。這只記錄 MOPS EZSearch UI 在本次條件下未回傳精確公告，不能推論未申報或來源不存在；本次沒有取得原始 HTTP response bytes／headers，也沒有公告時間可供綁定。`1528/2025-09` 因此維持 degraded，不新增 availability mapping、observed row 或正式 DB 寫入。

同日另讀取 TWSE [1528 個股資訊 PDF](https://www.twse.com.tw/pdf/ch/1528_ch.pdf)：即時回應標示「產製日期 2026/11/10」，並列 2025/09 月營收 `290,203,000` 元，與正式舊 snapshot `290,203` 仟元相符。由於這是 2026/11/10 產出的彙整 PDF，不能證明該精確來源版本於 2025 年公告時已可得，也沒有保存 raw bytes／HTTP receipt／digest；此項只增加當前官方值的交叉核對，不增加歷史 PIT 證據。發行人 [每月營業額頁](https://www.anderson.com.tw/zh-tw/responsibility/17)DOM 中的下載按鈕具有 `data-href=/media/202604271438581777271938021.pdf`，但按鈕的 `href` 是 `javascript:;`，沒有回傳文件名稱、所含期別或版本時鐘。瀏覽器拒絕該下載請求，理由是 URL policy 未授權觸發網路 egress；未以其他路徑嘗試取得檔案。該 PDF bytes、內容、HTTP receipt／digest 均未取得，不能作為可核驗原件。這個精確下載路徑可作後續人工取件線索；目前不建立 mapping、observed row 或正式 DB 寫入，該鍵仍為 `degraded`。

<a id="2026-11-09-2330-q2-mops-listing-clock-addendum"></a>

#### MOPS 公告列表補證（2026-11-09 擷取）

以官方 MOPS `t05st01` 公司公告列表（`co_id=2330&year=115`）擷取原件後，找到列項「本公司民國115年度第二季合併財務報告業經董事會決議通過」，列表刊載日期 `115/08/11`、時間 `18:46:58`（台北），按鈕參數亦帶 `spoke_date=20260811`、`spoke_time=184658`。原始 HTTP 200 HTML 149,064 bytes，SHA-256 `cb7945a138a6cdb0ebe0e9ce1a193533fba46824e8098b043fef0ae7ecc6b109`；candidate receipt 位於 `.codex_task/tasks/nonml/root/mops_2330_t05st01_115_capture/receipt.json`，擷取時間 `2026-11-09T19:53:11.716251-08:00`。這筆是「董事會決議通過」公告列表時鐘，不是財報全文上傳時間或 T164 數值版本時鐘；與既有 MOPS F26/F27/F28 `2026-08-14 13:46:30` 公告及 T57 `13:59:44` 上傳紀錄分開保留。歷史列表於 11/09 擷取只能補強該公告列的日期與時分，不能證明同期財報 bytes／numeric source-version，也不構成 first-public 或來源接受證據。正式 Q2 rows 維持 0，未寫 mapping／DB，未授予 PIT 或 Gate 資格。

#### MOPS `ajax_t05st01` 詳頁正文補證（2026-11-09 擷取）

依列表列項的 `seq_no=2`、`spoke_date=20260811`、`spoke_time=184658`、`co_id=2330`、`TYPEK=sii` 與表單 `step=2` 捕獲官方 POST 詳頁。原件 HTTP 200、6,480 bytes，SHA-256 `eef21068000eac54fd8816179322c37960e935c44dd28d734eca7c5171add0c8`；candidate receipt `.codex_task/tasks/nonml/root/mops_2330_t05st01_detail_20260811_v2/receipt.json` SHA-256 `ad3bb633a3826015785b9f6a275f6ba2fdfd9d0013232b9c6e655d052f45744e`。正文確認標題為「本公司民國115年度第二季合併財務報告業經董事會決議通過」、事實發生日 `115/08/11`、審計委員會通過日 `115/08/10`，報導期間 `115/01/01~115/06/30`；並列出 6 個月累計營收、毛利、營業利益、稅前淨利、本期淨利、母公司業主淨利、EPS 及期末資產負債／權益摘要。這些是董事會公告正文摘要，不是完整 172 項財報列或 T164 payload。收據無 `Date`／`Last-Modified` header；2026-11-09 擷取時鐘只屬本次保存時間。故該詳頁補強 8/11 公告內容與當時列示的摘要值，但仍不證明 T164 保存版本在 8/11 或 8/14 的同期可得性，正式 mapping、source acceptance、PIT 與正式 Q2 statement rows 均不變。

### 2026-11-10 無 observed 替代列缺口精確分布唯讀重核

以 SQLite Inspector 只讀查詢 `fundamental_monthly_revenues`，逐一列出 quality=`degraded` 且同公司／期別不存在 quality=`observed` 的鍵；結果共 **684 鍵**。其中 **662 鍵**集中於五個長序列公司（4130、5371、8183 各 145 期；2867 142 期；6806 85 期），其餘 **22 鍵**如下：

| 公司 | 缺期 |
|---|---|
| 6884 | 2025-08、2026-08 |
| 1528、1709、1735、2012、2207、2433、3219、3466、5205、5457、6111、6224、6561、6589、6645、6823、6846、6859、8034、8279 | 各 1 期：依序為 2025-09、2022-10、2023-04、2022-10、2022-10、2022-10、2022-10、2022-10、2023-03、2022-10、2022-10、2022-11、2022-06、2022-06、2023-03、2023-10、2025-09、2022-10、2022-10、2025-08 |

此為逐鍵品質替代關係的結構性重核，不代表這些期別未申報或已找到官方原件；同值 `observed` 不存在也不等同官方來源不存在。後續來源調查將優先逐一核對上述 22 個相對孤立鍵，再處理長序列 delisted issuer。此次唯讀，未改正式資料、mapping 或 quality。

#### 8/11 公告摘要與 MOPS 現行快照數值交叉核對

另以 SQLite Inspector 唯讀比對公告詳頁明列的仟元數值與 `fundamental_current_observations` 的 `2330/2026-Q2` 官方 MOPS current-HTML v3 觀測。九個重疊項目皆按 `1 仟元 = 1,000 TWD` 精確相同：

| 公告摘要（仟元） | 快照項目 | 快照值（TWD） | 快照 basis |
|---:|---|---:|---|
| 2,404,483,690 | 年初累計營業收入 | 2,404,483,690,000 | year-to-date cumulative |
| 1,611,606,116 | 年初累計營業毛利 | 1,611,606,116,000 | year-to-date cumulative |
| 1,425,568,793 | 年初累計營業利益 | 1,425,568,793,000 | year-to-date cumulative |
| 1,550,229,773 | 年初累計稅前淨利 | 1,550,229,773,000 | year-to-date cumulative |
| 1,279,582,227 | 年初累計本期淨利 | 1,279,582,227,000 | year-to-date cumulative |
| 1,279,041,690 | 年初累計歸屬母公司業主淨利 | 1,279,041,690,000 | year-to-date cumulative |
| 9,375,654,727 | 期末資產總計 | 9,375,654,727,000 | period_end |
| 2,901,183,746 | 期末負債總計 | 2,901,183,746,000 | period_end |
| 6,432,518,334 | 期末歸屬母公司業主權益 | 6,432,518,334,000 | period_end |

income snapshot v3 觀測時間為 `2026-10-05T01:03:48.147239Z`，balance snapshot v3 為 `2026-10-05T01:05:10.862381Z`；兩者 `basis_verified=1`，但 `aggregate_feature_eligible=0`。此結果顯示 MOPS 現行快照與 8/11 公告摘要在九個共同欄位數值相符；快照捕獲晚於公告，數值相等不證明其他 T164 numeric source-version 的同時點供應，也不把六個月累計欄位改成 Q2 單季值。完整 172 列、來源版本修訂鏈、正式接受與 PIT mapping 仍未閉合；正式 DB 未寫。

### 2026-11-10 剩餘 22 個稀疏缺件鍵官方 F22 harvest 複核

對上節 22 個鍵做精確 `(stock_code, period)` join，查六份本機官方 MOPS F22 harvest `events.csv`，**22/22 均未找到 exact issuer-period row**。其中直接涵蓋目標期間的是 2020–2025、2026 兩份 harvest；2013–2019 與 2014–2019 僅作歷史對照，兩份 PUB backfill CSV 均只有標題列。比對檔案及 SHA-256：

| Harvest | `events.csv` SHA-256 |
|---|---|
| `output/mops_harvest_2020_2025/events.csv` | `c0c6eadd04872e3ca44a85eff88bb99ae844e74d04ff3c1e8f255c53cbf6944f` |
| `output/mops_harvest_2026/events.csv` | `1da9b9fc85197f1545efdd6da1ca5e7c224ac2e66fbba1c63bbf20abbc6b2176` |
| `output/mops_harvest_pub_2014_2026_backfill20261029/events.csv` | `79ec999a7ce6de69a8529e6ec418cf64ad2498d1b9782c27fe6983e2e8412eb6` |
| `output/mops_harvest_rotc_pub_2014_2026/events.csv` | `79ec999a7ce6de69a8529e6ec418cf64ad2498d1b9782c27fe6983e2e8412eb6` |
| `output/mops_harvest_2013_2019/events.csv` | `927e45f5e099b06523c2d7e39923dae1f71a6ab9ddff73da4e82a731e3cdf9f1` |
| `output/mops_harvest_2014_2019/events.csv` | `d04bad914fa19a1467465358ab09c2b6d4f4c0ac4f227072bc94a1f8fb6829b6` |

其中 2022-10 的 10 個鍵有完整官方 SII／OTC harvest 日期窗：2022-11 全月兩市場各 6 個窗口都有 raw 與 manifest；2022-10 全月兩市場窗口亦齊。鄰期事件可作日期窗正向控制：`1709/2022-09` 於 2022-10-06 17:06:17、`1709/2022-11` 於 2022-12-08 17:54:04；`2012/2207/2433` 的 2022-10 期前後也各有相鄰 F22 事件。這表示目前 harvest 的日期窗口完整，仍沒有精確的 2022-10 issuer-period 事件；不能推論未申報，也不能套用鄰期公告時鐘。

`6884/2026-08` 另有一筆 TPEx 官方 T187 OpenAPI 數值候選：184,914、資料年月 11508、出表日期 1150917；原件 `output/fundamental_research_candidates/20261006T113939308328Z-765043287bab4e4fa4de7aeb476a493d/source/tpex.json`，SHA-256 `f00e3fdd7060db0db943b79dc53d732df940d038ef208a1b075363e06660bd92`，HTTP 200 擷取於 `2026-10-06T11:39:44.557707Z`，`Last-Modified=2026-10-06T10:05:06Z`。API row 沒有 issuer filing announcement 時分，單位未明且 `formal_unit_contract_accepted=false`，所以只佐證官方數值候選，不得建立 availability mapping。`6884/2025-08` 未找到本機 TPEx 歷史數值原件；2026 T187 row 的 `previous_year_month_revenue=91,899` 只是同比參考值，不能視作 2025-08 獨立原件或公告紀錄；MOPS 僅有 2025-08-10 的 114年7月及 2025-10-07 的 114年9月鄰期事件，不能替代 114年8月。

**結論**：這輪把 22 個稀疏鍵縮小為「目前封存 harvest 沒有精確 F22 事件」的檢索結果；只有 6884/2026-08 有官方數值候選，其他仍缺可用的 issuer-period 原始公告／時間。所有 22 鍵維持原 quality 與 mapping；沒有推定未申報、沒有以鄰期時鐘回填、未寫正式資料。

## 2026-11-10 五個長序列 issuer 的歷史來源可恢復性複核

本機 2020–2025 與 2026 官方 MOPS F22 `events.csv` 對 `4130`、`5371`、`8183`、`2867`、`6806` 五碼均是 **0 issuer rows**；這是目前封存事件資料的檢索結果，不代表公司未申報。2020–2025／2026 harvest 的檔案 hash 已列於「剩餘 22 個稀疏缺件鍵官方 F22 harvest 複核」，其他較舊 harvest 不覆蓋大部分期別。

官方 MOPS `ajax_t05st10_ifrs` 可按公司／年月查詢目前頁面數值，但沒有逐 issuer 公告日期時分或歷史版本鏈。既有核對中，`2867/2014-04`、`5371/2019-12`、`6806/2021-03` 的目前頁面值與 degraded snapshot 相同；`4130/2017-06` 回覆「公開發行公司不繼續公開發行」；`8183` 尚無本機歷史詳頁原件。這些只屬目前頁面值核對；以目前值或今天的抓取時間回填歷史公告時鐘仍違反 PIT 契約。MOPS 月彙總頁的頁首出表日期同樣不是 issuer F22 時鐘。

官方 [TWSE 月營收 OpenAPI](https://openapi.twse.com.tw/v1/opendata/t187ap05_L) 與 [TPEx 月營收 OpenAPI](https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O) 可提供彙總數值／資料日期候選，卻沒有逐公司公告時分或足以重建歷史修訂鏈的保存版本；故不能作為 662 個鍵的 availability mapping。此次 MOPS live shell request 遇 DNS 解析失敗，沒有新增原始頁面收據。

TWSE Data E-Shop [套裝二目錄](https://eshop.twse.com.tw/zh/mops/detail/000000007af53455017af57a15fe0007)明列 `M03 月營業額`、`M17 合併營業收入資料`；[官方 FAQ](https://eshop.twse.com.tw/zh/page/faq.html)說線上直接訂購限距今半年內，較早資料要洽 TWSE，且檔案產製可能晚於網頁公告。這是目前唯一尚可能提供長歷史原件的官方候選，但公開頁沒有足以核實的欄位／first-public／修訂鏈契約。本輪沒有下單或聯絡；要繼續需先取得樣本或書面答覆，確認公司、期別、數值與單位、原始公告日期／時分、版本／更正鏈、下市 issuer 覆蓋與使用條款。若只提供數值、檔案產製日或下載日，仍不足以建立 PIT mapping。

**判定**：目前沒有已核實的一手來源能同時補齊這五家公司 662 鍵的歷史數值版本與原始可得時鐘；正式 DB、availability mapping 與 quality 保持不變。下一個可執行來源動作是取得 TWSE M03/M17 的歷史樣本／書面 schema 與時鐘說明，再決定是否值得付費評估；目前不以鄰期公告、彙總出表日期或抓取時間代填。

### 2026-11-10 五個長序列 issuer 官方終止掛牌日期核對

為避免把目前退市狀態誤寫成整段歷史停牌，唯讀核對 TWSE／TPEx 官方「終止上市／上櫃公司」名錄：`4130` 健亞於 `2026-07-28` 終止上櫃、`5371` 中強光電於 `2026-09-03` 終止上櫃、`8183` 台灣精星於 `2026-10-01` 終止上櫃；`2867` 三商壽於 `2026-09-01` 終止上市、`6806` 森崴能源於 `2026-06-23` 終止上市。日期依交易所頁面所列民國 115 年換算。來源：[TPEx 終止上櫃公司名錄](https://www.tpex.org.tw/zh-tw/mainboard/listed/delisted.html)、[TWSE 終止上市公司名錄](https://www.twse.com.tw/zh/listed/suspend-listing.html)。

此核對修正的是狀態描述與有效日期邊界：如交易 Universe 使用目前掛牌狀態，應按各自終止掛牌生效日排除，不可將此前所有期別概括成「停牌／退市資料」。這些日期不是月營收公告日期，也不補足 662 鍵的原始公告時鐘、數值版本或更正鏈；五家公司所有缺件鍵仍保持 `degraded`，不得因終止掛牌日期而整段回填或推定未申報。本次只查官方名錄，未更動正式資料、mapping、quality 或 Universe。

另查 TWSE Data E-Shop 公開套裝目錄，頁面只列 `M03 月營業額` 與 `M17 合併營業收入資料` 的商品名稱，未公開可核實的欄位、first-public 時鐘、修訂鏈或退市公司涵蓋契約；上市公司月營收開放資料集雖列 `出表日期`、`資料年月`、公司代號與營收欄位，該頁沒有列出發行人公告時分或歷史版本鏈。故此二者仍是候選彙總／歷史資料路徑，不能單獨支持 PIT mapping。來源：[TWSE Data E-Shop 套裝二](https://eshop.twse.com.tw/zh/mops/detail/000000007af53455017af57a15fe0007)、[data.gov.tw 上市公司每月營業收入彙總表](https://data.gov.tw/dataset/18420)。

#### TPEx 公開歷史月報檔候選（2026-11-10 發現）

另在官方[營業額及背書保證金額彙總表](https://www.tpex.org.tw/zh-tw/mainboard/listed/month/revenue.html)頁面看到按民國年度列出的月報下載清單；頁面聲明資料自 2010 年 1 月起提供，頁面當下可見上櫃公司與興櫃公司各月 XLS／ODS 連結。例如 `115/08` 上櫃 XLS 連結為 `https://www.tpex.org.tw/storage/statistic/sales_revenue/O_202608.xls`。此路徑可能提供 4130、5371、8183 在各自終止上櫃前的官方歷史數值候選，亦可能協助與既有 degraded rows 作逐期核對，減少只靠付費 E-Shop 的依賴。

**驗證界線**：本輪只讀取官方頁面與連結清單，尚未下載或解析 XLS／ODS，故尚未確認目標公司是否逐期列入、數值欄／單位／幣別、文件產製或公開時鐘，以及是否含更正版本鏈或歷史退市公司。該頁「資料日期」指報表月份，不足以單獨證明發行人 F22 首次公告時間。後續可在隔離候選中先抽查一個已知 TPEx 缺件期與一個目標公司已知月份，保存原件、headers、SHA-256 並核對列結構；即使數值核實，仍不能僅憑月報日期回填 PIT。正式 DB、availability mapping、quality 與 Universe 均未變。

另核對[證券交易法第 36 條](https://law.moj.gov.tw/LawClass/LawAll.aspx?kw=%E8%AD%89%E5%88%B8%E4%BA%A4%E6%98%93%E6%B3%95&pcode=G0400001)及[特殊適用範圍辦法第 4-1 條](https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=G0400152)：一般規則為每月 10 日以前公告申報上月份營運情形；連續假期等情況可由主管機關延長，且自 2026 會計年度起，符合條件的保險業／具保險業子公司之公開發行公司可將上月份合併營收申報期限延至每月 15 日。法定截止期限不是單一公司的實際公告時間，也不能證明其準時申報、首次公開值或後續更正版本；尤其不能將 2026 保險業期限套用到先前年份或其他公司。故期限只作制度背景，不替代 F22 公告 clock／原始版本證據，不建立 684 鍵的 availability mapping。

#### TPEx 歷史 XLS 樣本欄位與可讀性核對（2026-11-10）

本輪以官方 TPEx 英文月營收清單及檔案 URL 核對樣本：`O_202604.xls`、`O_202606.xls`、`O_202607.xls` 均可由官方索引取回；歷史 `O_201404.xls` 亦存在（對應五家公司中最早的缺件起始期之一）。可讀的 2026/04 報表標頭明示報表期別為 April 2026、單位為 `NT$ 1,000`；附註說明彙總表依公司規則申報的營收統計編製，若有差異以發行人原始資訊為準。來源：[TPEx 月營收官方清單（英文）](https://www.tpex.org.tw/en-us/mainboard/listed/month/revenue.html)、[TPEx 2026/04 官方 XLS](https://www.tpex.org.tw/storage/statistic/sales_revenue/en-us/O_202604.xls)、[TPEx 2014/04 官方 XLS](https://www.tpex.org.tw/storage/statistic/sales_revenue/O_201404.xls)。

本次沒有取得可保存的 XLS 原始 bytes／HTTP headers／hash：工作環境直連 TPEx DNS 解析失敗；遠端擷取器只回傳 XLS 文字化內容，對 2014 中文檔及 2026 英文檔的代碼、欄值解碼不完整；官方 ODS 轉換端點對樣本逾時或回 403。故尚未能可靠核對 4130、5371、8183 的逐列代碼、數值或退市後歷史覆蓋。`2026/04` 檔案列出 Genovate 英文名稱，但擷取輸出把代碼欄解碼成含混字串，不能把該字串當作代碼證據。

**判定**：月報確有以仟元為單位的歷史數值候選，適合之後在可讀原件上與 degraded 值做逐期 numeric reconciliation；報表期別不是發行人首次公告的日期／時間，彙總表也未證明版本修訂鏈。沒有保存 bytes／receipt/hash，也沒有逐列核實前，不能新增正式觀測值或 availability mapping；五家公司 662 鍵維持原 `degraded` 狀態，正式 DB 與 Universe 不變。下一個精確技術需求是取得原始 XLS／ODS bytes（或 TPEx 可讀匯出）及其 response metadata，再抽查 `4130/2014-04`、`4130/2026-04` 和至少一個其他上櫃發行人已知期別。

### 2026-11-10 發行人 IR PDF 內容唯讀擷取補充（1528/2025-09）

透過官方發行人 IR 頁所列的 PDF 直連，以遠端內容擷取器讀到一張年度／月份營收表。表頭標示「單位：新台幣仟元」；114 年（2025）9 月欄為 `290,203`，與 `1528/2025-09` degraded snapshot 及 MOPS／TWSE 當前彙總數值一致。原件 URL：[恩德每月營業額 PDF](https://www.anderson.com.tw/media/202604271438581777271938021.pdf)。

這補足了前段紀錄中「當時尚未讀到 PDF 內容」的狀態：現在有發行人 IR 文件內容層級的數值交叉核對，但遠端擷取沒有提供原始 PDF bytes、HTTP headers／receipt 或可獨立重算的 hash；PDF 本身亦未顯示 2025/09 首次公告日期／時分或更正版本鏈。URL 字串帶的檔案日期不能當作首次公開時鐘。故這只降低數值本身的疑義，不足建立 2025 年 PIT 可得時鐘或 source-version binding；`1528/2025-09` 維持 `degraded`，不新增 mapping／observed row，正式 DB 不變。

### 2026-11-10 6806 歷史市場身分邊界核對

為解釋 `6806/2019-01..2026-02` 共 85 個 degraded 月份中，為何目前 OTC F22 harvest 找不到該公司的公告事件，查到 TPEx 官方公告：森崴能源普通股開始於興櫃市場交易的日期為 **2020-12-07**；公告於 2020-11-27 發布，並載明代號 6806。來源：[TPEx 興櫃開始交易公告](https://www.tpex.org.tw/storage/eb_data/10911/10901017701.html)。因此 2019-01 至 2020-11 的期別不能期待出現在 OTC／上櫃市場公告 harvest；這是市場範圍錯配線索，不是該等月份未申報或數值錯誤的證明。2020-12 起才進入興櫃市場，仍需查該市場對應的 MOPS／TPEx 公告來源與原始可得時鐘。

此公告只界定開始興櫃交易日，沒有證明公司此前是否已具公開發行身分、各月是否負有 F22 申報義務、月營收數值何時首次公開，亦未提供後續版本鏈。故不據此排除或回填任何 6806 月份；85 鍵維持 degraded，正式資料、availability mapping、quality 與 Universe 均未變。後續來源查核應先按市場與申報義務切分期別，勿將 OTC harvest 的零命中外推至興櫃或公開發行公司來源。

#### 2026-11-10 6806 harvest 原件與市場涵蓋逐筆核對

重新核對本機兩批完整 MOPS F22 market harvest：`output/mops_harvest_2020_2025/manifest.csv` 有 864 個窗口（SII 432、OTC 432），`output/mops_harvest_2026/manifest.csv` 有 120 個窗口（SII 60、OTC 60）；兩批 `events.csv` 共 154,964 列，精確 `stock_code=6806` 均為 0。再按每一份 manifest 的 raw 路徑解析官方 JSON `data[]`，以 `COMPANY_ID=6806` 或 `COMPANY_NAME` 含「森崴能源」查詢，兩批原始回應亦均為 0 命中，排除只因本機 CSV 正規化／解析漏列的解釋。這些批次本身只查 SII／OTC，並未查興櫃。

`output/mops_harvest_rotc_pub_2014_2026/manifest.csv` 目前只有 151 個 ROTC 窗口，PUB 窗口為 0；該目錄 `events.csv` 只有欄名列。既有 6806／2019-02 的 ROTC／PUB 12 窗抽查仍只是有限日期、兩種市場模式的負結果。故 `6806` 歷史公告時鐘尚未完成市場覆蓋：至少要先建立 PUB 正向控制並續查缺漏窗口，且須對每筆公告日期按當日公司身分選市場，不能只看營收所屬月份。

官方 TPEx 公告把興櫃起點定在 2020-12-07；發行人官方公司頁另載上市日為 2021-11-15（[森崴能源公司資料](https://www.shinfox.com.tw/aboutus_eng.html)）。營收期別不能直接映射市場：實際申報市場須依每筆公告日與當日身分判定。例如 2021-10 營收可能在 2021-11-15 上市日前申報，不能只因公司後來上市便選 SII。正式月營收只讀回 85 筆 degraded、4 筆 observed；這 4 筆 observed 仍來自靜態 snapshot source-version，並未解決 85 筆缺件或歷史版本／PIT 證據。本次未改正式資料、mapping、quality 或 Universe。

#### TPEx 月營收歷史索引與興櫃檔案路徑（2026-11-10）

在官方[營業額及背書保證金額彙總表](https://www.tpex.org.tw/zh-tw/mainboard/listed/month/revenue.html)以瀏覽器讀取頁面：年份選單列出民國 99–115 年，頁面將「上櫃公司」與「興櫃公司」分成兩個下載表；目前可見的興櫃 XLS 命名為 `U_202601.xls`、`U_202602.xls` 等，ODS 由官方 `convertToOdsByPOI` 連結提供。這確認官方索引有獨立的興櫃月報區，且其頁面宣稱資料自民國 99 年 1 月起提供；但尚未將年份切到 110 年，故沒有從索引讀回 2021 年的歷史下載 URL或列內容。

直接在 Codex in-app browser 開啟推定的 `U_202101.xls` 路徑，以及對應 ODS 轉換 URL，兩者均回 `ERR_BLOCKED_BY_CLIENT`。沒有下載原件、保存 HTTP receipt／headers／hash，也沒有改用其他通道繞過此限制。因此目前只確認官方索引與市場分類，**沒有**驗證 6806 是否列於 2020/12–2021/10 的興櫃月報，亦沒有驗證其數值、單位、出表日期或歷史修訂。所有 6806 degraded／observed 狀態維持不變。

### 2026-11-10 舊 MOPS 月報候選保存件與目前正式列差異（8183）

重查本機保留的 `output/data_completion_20260909/monthly/fresh/`，發現 2026/07、2026/08 TPEx MOPS 月報 HTML 與候選 CSV。精確列為 `8183/2026-07=855,049`、`8183/2026-08=918,759`；8 月列的上月營收 `855,049` 與 7 月列相符。CSV `fetched_at=2026-09-09T04:58:38Z`，來源版本記錄的 HTML text SHA-256 分別為 `2f373fb72c13d48769cb1282c17131c770efb55d2d938dd4b2a093a0d842147a`、`7c713c3b66f6878dd62a9e9770533cff9c3364d8b656a93ee9bea0e98509fefd`；我以保存 HTML UTF-8 文字重算，兩者皆完全相符。原始保存檔位元組 SHA-256（含檔案編碼／BOM 差異）則分別為 `bc79fb016fb4563baf459f00d0546032ddb51afdd2a244e536bad278d3e864fc`、`9378532a459265ac89b83291b6e7e75c6d8676bc8ba4f2d186c478e286cf8f47`。

但唯讀查詢目前正式 `fundamental_monthly_revenues` 顯示 `8183` 只有 2026/06 為止，2026/07、2026/08 無列；同一正式表的 2026/06 observed revenue `771,224` 與 7 月快照的前月欄相符。舊 `applied.json` 記載當時共有 2,724 列 inserted，卻不能證明這兩筆仍在目前正式表，因此目前形成明確的歷史套用／目前回讀差異，需另查當時 DB 身分與後續資料生命週期，不能逕行重插。

這些月報是 2026/09/09 捕獲的回溯現值；目前保存材料沒有 HTTP headers／response receipt，也沒有發行人首次公告時分或後續更正鏈。故兩筆只增加精確官方數值候選與來源內容 hash 證據，不是歷史 PIT 回填依據；目前資料庫差異亦不授權寫入。`8183` 的退市有效日為 2026-10-01，亦不能把目前退市狀態套用為 7、8 月未掛牌。

#### 舊套用收據與目前查詢的資料根身分複核

補查 `output/data_completion_20260909/live_readback.json` 後，確認 2026/09 舊工作所記錄的 SQLite 路徑為 `D:\Min\Python\Project\FA_Data\sqlite\twstock.db`；目前這個工作區的 `DATA_ROOT` 環境變數則解析為 `F:\Min\Python\Project\FA_Data`。兩個絕對路徑不同，因此舊 `applied.json` 的 `inserted=2,724` 不能證明目前 F: 資料根內含有 `8183/2026-07..08`，目前 SQLite Inspector 無列也不能推論同一資料庫曾插入後又刪除。曾嘗試透過 `twstock-context/get_twstock_config_status` 確認服務端實際連線路徑，但該呼叫在 300 秒後逾時；Inspector 本身連到哪個資料根仍未驗證。現階段只可確定舊任務收據與目前本機環境的 DB 身分有差異，後續需先取得 SQLite Inspector 的唯讀連線路徑／DB fingerprint，再比較同一 DB 的 rowset；不得根據兩個不同路徑的讀回差異重插或改寫資料。

#### MOPS 舊月份彙總 URL 動態出表複核（2014/04）

為測試官方彙總頁是否真的保存各年月版本，讀取 [MOPS OTC 103 年 4 月路徑](https://mopsov.twse.com.tw/nas/t21/otc/t21sc03_103_4_0.html)。目前回應正文標示「出表日期：115/11/10」、「單位：千元」，頁面未標示 103 年 4 月為資料期別，全文亦沒有 `4130`、`5371`、`8183` 三碼。故該舊年月 URL 現在回傳的是動態彙總輸出，不能作為 2014/04 的封存數值或 first-public 證據；這也解釋為何用目前 MOPS 靜態彙總頁追長期退市發行人會失敗。此為網頁工具讀到的內容，沒有保存該次 response bytes／headers／hash。歷史數值仍須靠當期封存的交易所 XLS／ODS 或逐公司原始申報文件，且需另外證明版本與可得時鐘；目前 684 鍵及正式 DB 狀態不變。

##### F: SQLite 唯讀 rowset 與 Inspector 交叉核對補充

再以 SQLite URI `mode=ro` 直接讀取目前 F: `twstock.db`，對 8183 期別列與 SQLite Inspector 回傳完全一致：2026/04 `716,301 degraded`、05 `694,906 observed`、06 `771,224 observed`；2026/07、08 無 8183 列。2026/07 全表品質分組為 1,861 observed；2026/08 為 1,861 observed 加 1 筆 `6884 degraded`。F: DB 檔案大小 `4,210,483,200` bytes、最後寫入時間 `2026-11-09T12:48:26.7763069Z`；舊 D: DB 絕對路徑在本機目前不存在。此直接唯讀 rowset 與 MCP Inspector 的同鍵／同分組結果一致，足以把目前查詢定位到 F: 資料內容；`2026/09` 的 2,724 筆 applied 收據則屬舊 D: 資料庫，不能代表 F: 狀態。8183 兩筆官方快照值仍只有候選資格；F: 未寫、沒有 availability mapping，也不因舊 D: inserted 收據而回填。

#### MOPS 舊月份歷史索引與動態頁複核（2026-11-10）

官方 MOPS「歷史」索引分別列出上市、上櫃、興櫃及公開發行公司月份頁面，涵蓋多個舊年度；索引只證明可按月份開啟查詢頁，不能證明保存當期原件。直接讀取上櫃 2019/01 月份 URL `https://emops.twse.com.tw/nas/t21/otc/t21sc03_2019_1_e_0.html`，頁首標示 2019 年 1 月，但同頁「Date」為 `2026/11/09`、單位為 NTD thousands。這確認舊月份頁呈現的是目前動態生成的彙總結果，頁面月份標籤與索引都不能當作歷史公告時鐘、當時版本或修訂鏈。此輪只透過瀏覽器檢視頁面，沒有保存原始 response bytes／headers／hash，也沒有據其數值建立候選列。

**判定**：歷史索引擴大了可查詢月份的範圍，沒有補上 PIT 原件或首次公開時鐘。684 個月營收缺件鍵、正式資料、availability mapping、quality 與 Universe 均未變；仍需當期原始申報／封存檔及可得時鐘證據。

#### 6806／2021-01 MOPS 興櫃月份頁唯讀核對（2026-11-10）

從 MOPS 官方「歷史」索引的 Emerging Stocks 區塊開啟 2021/01 頁，URL 為 `https://emops.twse.com.tw/nas/t21/rotc/t21sc03_2021_1_e_0.html`。頁面標題標示 January 2021，頁首卻顯示 `Date: 2026/11/05`，單位為 NTD thousands；當前回應表中未見 6806／森崴能源列。這只證明該舊月份網址目前回傳的頁面內容與 2026 動態出表日期綁定，不能由缺列推論公司 2021/01 未申報，也不能把其他公司的現值或鄰期欄位當作 6806 原始營收。興櫃市場月報 U_202101 仍是待取得原始檔的候選路徑。

**判定**：此頁沒有新增 6806 數值或時鐘證據；6806 正式資料維持 85 個 degraded、4 個 observed，沒有回填、mapping 或 Universe 變更。後續需取得當期 U 月報／發行人原始申報與可得時間證據。

#### 8183／2014-07 MOPS 公告事件與營收數值交叉佐證（2026-11-10）

MOPS `t05st01` issuer-year 原始回應 `8183_103.json`（`.tmp_mops_t05_2014_2026/raw/8183_103.json`，5,786 bytes，SHA-256 `88f40783bcb4bb8c211e546df91519b9795e3240e575e3aaa9f3fa073b6db1ad`）列出 2014-09-10 15:10:26 的 2014 年 7 月營收公告事件，並提供詳頁參數 `companyId=8183, marketKind=pub, enterDate=1030910, serialNumber=1`。發行人[官方營運頁](https://www.psaitc.com/investors/operate_state)目前列出的 2014 年 7 月合併營收為新台幣 245,529 仟元，與正式 degraded 列數值相同。

兩項證據分別核對了公告事件與目前可見的營收數值，卻沒有把該數值綁到 2014 年公告原件的 bytes／版本：MOPS 詳頁目前回 HTTP 500，沒有保存該公告附件；發行人頁是現行彙總表，未提供首次公開時間或更正鏈。因此不能證明 245,529 是公告當時同一版本，也不能建立 PIT availability mapping。`8183/2014-07` 維持 degraded；未新增 observed row、mapping 或其他正式資料。

#### 6846／2025-09 發行人 IR 數值交叉核對（2026-11-10）

綠茵生技[官方投資人關係月營收頁](https://www.greenynbio.com/investors/article-detail/422__5/)的「114年月營收」表列示 2025 年 9 月營收 `59,169` 仟元、去年同期 `76,540` 仟元及累計營收 `647,033` 仟元；數值與 F: 正式 SQLite 的 `6846/2025-09` degraded snapshot `59,169` 及 MOPS 當前查詢結果一致。此頁能作為發行人官方的數值交叉核對，但頁面是現行年表，沒有 2025 年首次公開時間、原始公告附件 bytes／hash 或更正版本鏈；因此不能據此建立該期的 historical PIT availability mapping。

另有[經濟日報 2025-10-13 09:22:54 報導](https://money.udn.com/money/story/5710/9065979?from=edn_newest_index)明載綠茵於 13 日公告 9 月合併營收，數值為 5,917 萬元，與官方 IR 表一致。這只能證明此新聞頁在該時間已對外刊出同值資訊，屬第三方 public-by 候選線索；不代表 MOPS 原公告的首次可得時鐘，也沒有綁定官方原始公告 bytes／source-version。

正式列仍為 `quality=degraded`、`announced_date=NULL`；未新增 observed row、mapping 或正式資料。此補充只提升數值交叉核對，並提供一個第三方 public-by 日期候選；不表示 6846 是長序列退市公司，亦不解除 684 個無 observed 替代版本鍵的總數。

#### TPEx 2014/04 歷史 XLS 原件保存與解析阻塞（2026-11-10）

依官方月報索引的下載連結，以一般瀏覽器下載取得 `O_201404.xls`，並將原件保存於 `.codex_task/tasks/nonml/root/tpex_monthly_201404_capture_20261110/O_201404.xls`。檔案大小 **145,920 bytes**，SHA-256 `a9465f185c143e4f7f83badc4880b9ab1198caad4e8593bca0bde36e379c5570`，前 8 bytes 為 OLE Compound File signature `D0 CF 11 E0 A1 B1 1A E1`；下載收據在同目錄 `capture_receipt.json`。來源：[TPEx 月報索引](https://www.tpex.org.tw/zh-tw/mainboard/listed/month/revenue.html)、[TPEx 2014/04 官方 XLS](https://www.tpex.org.tw/storage/statistic/sales_revenue/O_201404.xls)。

這次只證明官方連結可交付一份位元組完整、可雜湊的歷史 XLS 原件；未取得 HTTP response headers，也尚未解析工作表或確認目標公司列。唯讀嘗試以本機 Excel COM 開啟時回 `0x80070005 (E_ACCESSDENIED)`；專案 venv 未安裝 `xlrd`，環境中也未找到 LibreOffice／`ssconvert`／`xls2csv`。因此本次未繞過系統拒絕，也未宣稱 4130/2014-04 或其他代碼的數值已核實。此原件可供之後在允許的解析環境中繼續核對；即使數值可讀，報表月份仍不是發行人首次公告時鐘或修訂鏈證據，不能據此建立 PIT mapping、正式觀測值或解除 degraded。正式 DB 與 Universe 未變。

#### TPEx 歷史 XLS 目標公司字串存在性核對（2026-11-10）

沿用官方月報索引，正常下載取得興櫃 `U_202101.xls`（民國 110/01），大小 **84,992 bytes**、SHA-256 `7c0425db100d6888645985585c1a7981a75162bb2258aa1e5af19984d59b67ca`；原件與收據位於 `.codex_task/tasks/nonml/root/tpex_monthly_202101_u_capture_20261110/`。原始 bytes 的 UTF-16LE 字串搜尋在 offset 4439 找到 `6806`，offset 4449 找到 `森崴能源`；兩字串相鄰，形成目標發行人出現在該興櫃月報 workbook 的直接線索。同樣檢視先前保存的上櫃 `O_201404.xls`，在 offset 6840／6850 找到相鄰 `4130`／`健亞` 字串。兩份原件均由官方索引所列 XLS 連結取得；來源：[TPEx 月報索引](https://www.tpex.org.tw/zh-tw/mainboard/listed/month/revenue.html)、[U_202101.xls](https://www.tpex.org.tw/storage/statistic/sales_revenue/U_202101.xls)、[O_201404.xls](https://www.tpex.org.tw/storage/statistic/sales_revenue/O_201404.xls)。

此檢查只搜尋 BIFF workbook 的原始文字字串，沒有解析 SST／worksheet cell coordinates，也沒有讀出 6806/2021-01 或 4130/2014-04 對應的月營收值、單位／合併口徑或報表修訂資訊。因此它更新的是市場／發行人覆蓋線索：`6806` 的興櫃月報路徑值得按公告日與當日身分續查，並非 2019–2026 缺件都能從該檔補齊。它不證明 MOPS 公告時鐘或 PIT 可得日，不新增正式 observed row／availability mapping，也不改變 degraded 品質、Universe 或正式 DB。工作簿 row/value 核對仍待可用的 BIFF reader；本機 Excel COM 的 `0x80070005` 拒絕未被繞過。

#### 6806 興櫃／公開發行 F22 公告市場補採嘗試（2026-11-10）

依官方月報的發行人線索，使用既有 MOPS F22 採集器對 2021/01–02 公告日期窗口嘗試查詢 `rotc`（興櫃）與 `pub`（公開發行）兩市場。受控 Job 在第一個 `rotc` 視窗 `110/01/01–110/01/05` 遇到 DNS `curl error 6`，依採集器 fail-fast 規則停止；沒有 HTTP 回應、沒有 raw JSON，輸出只有 CSV 標頭（manifest 142 bytes、events 163 bytes），故本次沒有新增任何公告事件或負命中證據。嘗試收據 `.codex_task/tasks/nonml/root/mops_harvest_6806_rotc_pub_2021janfeb/attempt_receipt.json` 綁定 runner receipt 與兩個 log hash；Job 最終剩餘 PID 為 0，handles 關閉、mutex 釋放，沒有強制回收。wrapper 在結束時另遇到 CP1252 主控台輸出錯誤；它沒有改變 child 的實際 MOPS DNS 失敗結果。

此嘗試未完成公告窗口覆蓋，不可把它記成「沒有 F22」；原先 6806 的 ROTC/PUB 公告身份仍待取得官方回應。正式資料與 mappings 未動。

#### 2026-11-10 TPEx U_202101 6806 BIFF 儲存格值核對

以唯讀最小 CFB/BIFF8 解碼器解析官方 `U_202101.xls` 的「本國公司」工作表，找到 0-based row 76（Excel 第 77 列）`6806 森崴能源`。表頭 row 8 將 D 欄標為本月 Jan.、單位 row 3 標為 `NT$ 1,000`；該列 D 欄為 **72,496** 仟元，C 欄上月 Dec. 為 95,142，E 欄本年度累計 72,496，F 欄去年同月為 10,460，H 欄差額 62,036，I 欄增減率 593.08%。差額與增減率均可由列值重算相符。原件 SHA-256 `7c0425db100d6888645985585c1a7981a75162bb2258aa1e5af19984d59b67ca`；逐列解析與收據 `row_candidate_receipt_6806_202101.json` SHA-256 `be939b3a14632a93a396ac1ce8f40303b55cd41d6cfaf47aa6a941e44073e0b3`，解碼器 SHA-256 `095ae4e47b563dc4d3529f30c7ed785243f3a1c05d8700f394bf19901e2aab26`。來源：[TPEx 官方月報索引](https://www.tpex.org.tw/zh-tw/mainboard/listed/month/revenue.html)、[官方 U_202101.xls](https://www.tpex.org.tw/storage/statistic/sales_revenue/U_202101.xls)。

SQLite Inspector 唯讀讀回 `fundamental_monthly_revenues`：`6806/2020-12=95,142`、`6806/2021-01=72,496`、`6806/2021-02=59,081`，三列均為 `mops.monthly_revenue_static_snapshot`；2021/01 與 TPEx 原件 D 欄完全相同，且前期值亦與 C 欄相符。更正先前進度訊息的誤讀：`428,960` 是 `6806/2026-01`，不是 `2021-01`；2021/01 正式 degraded 列為 `72,496`。因此此樣本沒有數值差異，新增的是一個歷史官方彙總列對帳與來源覆蓋證據。

TPEx 表註明數據轉載自興櫃公司自行輸入 MOPS 的資料；本次保存收據無 HTTP headers，亦沒有原始 F22 公告時分或修訂鏈。最小解碼器目前僅對此 U_202101 樣本完成逐列核對，未經第二套 BIFF 引擎獨立解碼；O_201404 的 SST 使用 `CONTINUE`，解碼器偵測後拒絕解析，故 4130/2014-04 仍只有公司字串線索。6806/2021-01 的數值一致不構成 historical PIT、source acceptance 或 revision provenance 證據；該鍵仍 `degraded`，未新增 observed row／mapping，正式 DB、quality 與 Universe 未變。

#### 2026-11-10 TPEx O_201404 BIFF `CONTINUE` 解碼與 4130 列值核對

將唯讀解碼器擴充至 BIFF8 SST `CONTINUE` 分段後，官方 `O_201404.xls`「上櫃公司營業額及背書保證金額彙總表」可讀出 4130 健亞位於 0-based row 201（Excel 第 202 列）。表頭 row 8 的 D 欄為本月 Apr.，單位為 `NT$ 1,000`；D 欄 2014/04 營收 **38,597** 仟元。該列 C 欄上月 38,826、E 欄本年累計 160,585、F 欄去年同月 33,620、G 欄去年累計 133,743、H 欄累計增減 26,842、I 欄 20.07%；`160,585 - 133,743 = 26,842` 且比率重算一致。正式 SQLite 唯讀列 `4130/2014-04=38,597`，同為 `mops.monthly_revenue_static_snapshot`／`mops-static-snapshot-monthly-revenue-2026-06-16`、`degraded`、`announced_date=NULL`，故此樣本數值相符，並非數值 mismatch。收據 `.codex_task/tasks/nonml/root/tpex_monthly_201404_capture_20261110/row_candidate_receipt_4130_2014-04.json` SHA-256 `a6c44a28178936531bdeb554606efbbf7fb9b889ce9964932479da2802d091a4`；與之同版解碼器 SHA-256 `b7753090252f0538293290ed17469fca644664e928a69716ea67f9cd6ce31185`。官方來源：[TPEx 月報索引](https://www.tpex.org.tw/zh-tw/mainboard/listed/month/revenue.html)、[O_201404.xls](https://www.tpex.org.tw/storage/statistic/sales_revenue/O_201404.xls)。

此文件附註明示數值轉載自上櫃公司自行輸入 MOPS 的資料；本機原件沒有 HTTP headers／當期捕獲證據，報表月份與目前保存時間不能替代首次公告時間或修訂鏈。解碼器目前有 U_202101 與 O_201404 兩個樣本的逐列／欄位標題／算術與正式 degraded 值交叉核對，但沒有第二套 BIFF engine 獨立解碼。6806/2021-01 的 parser 更新版收據為 `row_candidate_receipt_6806_2021-01_v2.json`（SHA-256 `5dd8567a9d63b94f8929ff41f0303413273717390cd9900318337b53083aa68e`），取代舊版對應的 parser hash 引用，並保留前版收據。兩鍵皆僅增加歷史官方彙總數值一致性／來源覆蓋證據；無公告時鐘、來源接受或 PIT 版本鏈，維持 `degraded`，未新增 observed row／availability mapping，也未修改正式 DB 或 Universe。

#### 6884／2025-08 與 2026-08 官方 F22 公告窗口查詢重試（2026-11-10）

唯讀正式 SQLite 重讀確認 `6884/2025-08=91,899`、`6884/2026-08=184,914` 兩列均為 `degraded` 且無 announcement date；另有第三方時間線索，但不構成 MOPS 原始公告時鐘。為找官方事件，先用既有 MOPS F22 採集器查詢 `otc`、2025/09 的分段公告窗口。執行環境無法解析 `mopsov.twse.com.tw`（curl DNS error 6），我停止重試；輸出只有空白 `manifest.csv`／`events.csv` 表頭，沒有 HTTP 回應、raw JSON 或負命中證據。2026/09 窗口因此未送出。TPEx 官方月報頁可見按年度提供 XLS／ODS 的索引，但本次瀏覽通道無法把 2025/09 或 2026/09 原件帶入工作區，未取得原件 bytes／hash 或歷史公告時鐘。

本次沒有增加 6884 數值、公告事件或可得時間證據；兩列仍 degraded，沒有改 formal DB、availability mapping 或 Universe。重新執行條件是 MOPS 官方主機 DNS 可達，或取得當期 TPEx 原件及可驗證的一手公告時鐘；不得把空表頭或 DNS 失敗記為「沒有公告」。

## 2026-11-10 2330／2026-Q2 四筆現金流 PDF 語義重開

以固定英文官方 PDF（SHA-256 `130a10e725e3a46a4a60645d5a5359662b8f97ee6772c852cc71cfc0a6643394`）重新渲染並目視核對 PDF 第 8–9 頁（印刷頁碼 7–8），逐一確認先前 projection-based candidate 標為 `unresolved` 的四筆現金流項目皆可由 PDF 分列精確重現：

| T164 item | 官方 PDF 分列 | 精確核對（新台幣仟元） | 候選 disposition |
|---|---|---:|---|
| `A32230` | 應計費用及其他流動負債 `-28,028,952`；應付薪資及獎金 `6,087,882` | `-28,028,952 + 6,087,882 = -21,941,070` | aggregate |
| `A32990` | 員工酬勞及董事酬金 `70,327,983`；其他非流動負債 `102,502,167` | `70,327,983 + 102,502,167 = 172,830,150` | aggregate |
| `B09900` | 除列衍生金融工具 `-4,344,665`；不動產、廠房及設備政府補助款 `590,398` | `-4,344,665 + 590,398 = -3,754,267` | aggregate |
| `C01200` | 發行公司債收入 `35,600,000`；發行交易成本 `-36,448` | `35,600,000 - 36,448 = 35,563,552` | aggregate／淨額呈現 |

保存新的完整 172 列候選表 [cash-flow reclassified crosswalk](../../.codex_task/tasks/nonml/root/sec_6k_q2_20261109/candidate_disposition_rebuilt_cashflow_reclassified_20261110.json)，SHA-256 `2853aba12b7b52c681407dac3b91c305eb6c16f39516affbadd5246bb03bc0bc`；其 172 列分類計數變為 direct 138、aggregates 11、code alias 2、no independent PDF row 17、zero vs dash 4、unresolved 0。目視重開收據 [cash-flow semantic reopen receipt](../../.codex_task/tasks/nonml/root/sec_6k_q2_20261109/cashflow_semantic_reopen_receipt_20261110.json)，SHA-256 `5b3427c0c297b86c3ce5bed68d04af97be1bc960b7a8f221938b634ec856012f`，同時綁定 PDF、候選表及兩張渲染頁面的雜湊。

這只關閉此候選表內四筆現金流的 PDF 呈現分類疑點；其餘未逐列重開的分類仍沿用舊 bridge，不能稱 172 列已完成語義複核。報表是六個月累計，T164 數值版本於 2026-09-07 保存，尚未證明在 2026-08-14 公告時已可取得；來源版本／公告時鐘綁定、source acceptance、availability mapping、PIT 與正式資格仍未完成。正式 `2330/2026-Q2` statement rows 維持 0，沒有改正式 DB、mapping、quality、Gate 或 ML eligibility。
