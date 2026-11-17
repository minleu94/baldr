# 2026-11-14 月營收 F22 更正版版本追加

## 範圍與結果

依 Round 5 crosswalk 重用 2026-09 月營收的 5 筆 MOPS F22 詳頁與逐筆 Scrapling receipt，將更正版追加為獨立數值版本。正式 SQLite 新增 5 列，availability mapping 新增 5 個 revision 2 列；原 5 個 2026-10-29 static snapshot 版本與 revision 1 mapping 均保留。沒有修改其餘月營收鍵、ML 程式或 arena 固定資料包，也沒有執行模型訓練。

| 股票 | 舊 snapshot（仟元） | F22 詳頁版本（仟元） | 官方公告時間（台北） | 擷取日 | `available_date` | 詳頁 SHA-256 前綴 |
|---|---:|---:|---|---|---|---|
| 3390 | 60,251 | 64,332 | 2026-11-04 15:51:39 | 2026-11-11 | 2026-11-12 | `c4c489faa0062df2` |
| 4426 | 118,949 | 121,157 | 2026-10-30 16:38:34 | 2026-11-11 | 2026-11-12 | `92537d5e4aa3aaa2` |
| 4577 | 100,474 | 92,483 | 2026-11-03 16:58:14 | 2026-11-11 | 2026-11-12 | `c9d1a474cfdccf3b` |
| 4739 | 1,095,680 | 1,032,702 | 2026-11-04 17:09:12 | 2026-11-11 | 2026-11-12 | `c600b6f65946235c` |
| 6441 | 13,605 | 12,812 | 2026-11-05 15:24:48 | 2026-11-11 | 2026-11-12 | `ccfe6dba3cc7b0a2` |

MOPS 詳頁明示期別為民國 115 年 9 月及單位「新台幣仟元」；頁面「本月」數值與候選值逐筆相符。數值 source version 以擷取日及原始 HTML SHA 前 16 碼識別，source 為 `mops.monthly_revenue_f22_detail_revision`。公告時間保留在 `announced_date`／availability mapping；較晚的本機數值擷取時鐘則控制該數值版本的可見日，避免把目前頁面值提前到公告秒數。

## 驗證

- F22 HTML 與 incremental probe 原始檔共 10 個 SHA-256 均與 Round 5 crosswalk 相符；HTML HTTP receipt 為 200，頁面 URL 綁定對應公司代碼與 2026-09 期別。
- Availability merge preview：candidate 10 列（5 筆既有 revision 1 + 5 筆 revision 2）、新增 5、既有不變 5、衝突 0、diagnostics 0。正式 mapping validator diagnostics 0。
- SQLite：新增前 251,951 列，新增後 251,956 列；新增五列均為 `observed`，數值、source version、公告日與 available date 逐列讀回一致。正式資料庫 `PRAGMA quick_check=ok`。
- 備份：SQLite 備份 `F:/Min/Python/Project/FA_Data/meta_data/backup/nonml-data-completion-20261114/twstock_before_f22_revision2_20261114T182405Z.db`，SHA-256 `98c191d7d5c7e92adbd28b74b01119445e96ed2c12d4f6925e1f6ea6e9bc7a91`；mapping 備份 `F:/Min/Python/Project/FA_Data/meta_data/backup/nonml-data-completion-20261114/monthly_revenue_availability_monthly_revenue_availability_merge_20261114T182441Z_23a178d704f54605903b6634fc11551b.csv`，SHA-256 `3f2ddd1a426b86cb7546be88392284f3f114dd22f25b8f49faef931225670ea6`。
- PIT provider 逐股讀回：decision date `2026-11-11` 仍選舊 snapshot 值；`2026-11-12` 起選擇新版 F22 值，5/5 對齊，沒有把更正版回溯到較早 cutoff。

原始交叉表及 Scrapling receipts 保留在本機 `.codex_task/tasks/nonml/gemini_official_sources_20261110/`；候選 CSV、一次性受控 runner 與完整 JSON 收據保留在 `F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/`。此次未重新下載已驗證原件。

## 限制與後續

先前五筆更正版不解除或改寫舊 snapshot 列，也不代表 684 個公告時鐘缺口已補齊。`6825`／`7867` 這兩個指定鍵已依官方 2026-10-30 掛牌日與 2026-11-15 現況名錄完成保守新增；更早的決策日期仍不可見。其他月營收、季報、行情衍生與結果標籤缺口仍依既有 gap inventory 分批處理。固定 arena bundle 不會因正式 SQLite 更新而自動重建。

## 2026-11-15 新掛牌公司 2026-09 月營收追加

依 Round 5 的兩個 candidate-only issuer 鍵，使用 Round 5 Scrapling custody helper 新建隔離 Round 7 capture，循序重查 MOPS F22 詳頁及 TWSE／TPEx 官方現況名錄。四份新回應均 HTTP 200；MOPS 詳頁的 bytes／SHA 與 11/10 Gemini 已保存原件相同。`6825` 和暢科技詳頁仍列 72,230 仟元，`7867` 特力屋仍列 696,993 仟元；兩筆精確 F22 公告事件分別為 2026-10-12 15:26:34、2026-10-08 14:48:02（台北時間）。

兩個官方名錄都列出 2026-10-30 掛牌日；目前名錄分類分別是 TPEx 上櫃及 TWSE 上市。正式 `companies.csv` 原先將兩者都標成 emerging、日期 2026-08-11，因此本批只修正這兩列目前分類與名錄出表日期：6825 改為 `tpex`／2026-11-14，7867 改為 `twse`／2026-11-13。名錄總筆數維持 2,343；其他列不變。`companies.csv.source.json` 原本不存在，現況來源契約仍為 unknown、PIT-ineligible；這是兩筆有官方原件支持的現況修正，不是全名錄刷新或歷史 universe 重建。

| 股票 | 2026-09 月營收（仟元） | 公告時間（台北） | 詳頁 SHA-256 | 新版 source version | `available_date` |
|---|---:|---|---|---|---|
| 6825 | 72,230 | 2026-10-12 15:26:34 | `296b917efb298c092e4a4e2ea9322ca26a03ffc2122ea68a5b0f46f1a992b17a` | `mops-f22-detail-20261115-296b917efb298c09` | 2026-11-16 |
| 7867 | 696,993 | 2026-10-08 14:48:02 | `ab216bc3949c99158a8f079601b687de0fb6941b2d551c7dd06b5a317778aca9` | `mops-f22-detail-20261115-ab216bc3949c9915` | 2026-11-16 |

Availability 使用 11/15 台北時間重新取得詳頁的 capture date，並保守延至下一曆日；公告時間仍只記錄來源事件時間。PIT provider 在 11/15 對兩鍵均讀不到 2026-09 月營收，自 11/16 起才讀到新版，未回溯至掛牌日或公告日。正式 SQLite 從 251,956 列增至 251,958 列，mapping 精確新增 2 列、正式 mapping diagnostics 為 0，SQLite `quick_check=ok`；公司名錄前後筆數相同。完整原件、capture receipts、候選、逐鍵讀回及三個正式目標備份見 `F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/`；正式寫入收據為 `formal_apply_new_issuers_receipt.json`。

這些正式資料列的 `quality=observed` 只反映已核對的值與可見時間，沒有建立來源用途接受、歷史上市 universe、ML eligibility 或策略資格。固定 arena bundle 沒有重建，模型沒有訓練；本批也沒有處理其他 684 個公告時鐘缺件、季報 candidate-only 或標籤成熟度缺口。

### 2026-11-15 官方現況公司名錄完整刷新

為補齊 `companies.csv` 缺少的來源契約 sidecar，使用 Scrapling custody 循序取得 TWSE 上市、TPEx 上櫃及 TPEx 興櫃三份官方名錄。三份回應皆 HTTP 200；原始 bytes、大小、SHA-256 與逐筆收據一致。正式更新沿用 `data_module.company_registry` 既有正規化及來源契約，不改 CSV 欄位格式。

更新前名錄 2,343 列；官方三來源分別為 TWSE 1,099、TPEx 上櫃 897、TPEx 興櫃 372 列，建置器產生 2,368 列、診斷 0。對帳顯示新增 34 個代號、移除 9 個已不在三份現況清冊的代號；20 個共同代號有名稱、產業或市場分類變動（含轉市場），其他共同列的 `date` 更新為官方清冊日期。名錄以「現況」重建，不能用來回推上市前狀態、歷史可交易資格或歷史分類。

更新前 `companies.csv` 備份位於 `F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/formal_registry_apply/backup/companies.csv.before_round7`，其 SHA-256 為 `bab500de871f4a74788f0f3d2506a418d52e54e3fa7a50545d6adddc4ca8647b`。更新後共 2,368 列且代號唯一；`companies.csv.source.json` 讀回狀態為 `captured`，契約範圍 `current_classification_only`、`pit_eligible=false`。正式讀回收據為 `formal_registry_apply/formal_registry_apply_receipt.json`，原件與 Scrapling receipts 在 `company_lifecycle_round7/raw/registry/`。

這次刷新只使目前公司分類快照具備來源追溯，不補足競技場所需的完整歷史 issuer episode、普通股／ETF／ETN 歷史種類、歷史 universe 或上市前可交易資格；因此不改競技場標籤、不重建固定 arena bundle，也不代表任何 ML 資格通過。

### 同批新掛牌公司的 2026-10 月營收

同一官方來源流程又補核 6825／7867 的 2026-10 詳頁。Round 5 的精確 MOPS F22 事件與 11/15 Scrapling 新抓的詳頁互相吻合；期別、代碼、單位及「本月」數值均通過逐頁驗證。

| 股票 | 2026-10 月營收（仟元） | 公告時間（台北） | 詳頁 SHA-256 | `available_date` |
|---|---:|---|---|---|
| 6825 | 46,883 | 2026-11-10 14:53:41 | `91ebab92f5afa3492a4f02c1d6e10891a6c6b9b4752afce5f72b142adc33e0ce` | 2026-11-16 |
| 7867 | 690,065 | 2026-11-09 18:17:58 | `bdb4aba718512cf719d2a5aa64589b4e098e35ed72b26685b4a7a6a6ea1f9427` | 2026-11-16 |

兩個正式列皆為新增 revision 1；capture 時鐘為 2026-11-15 台北時間，available-date 保守設為次日。正式 SQLite 從 251,958 列增至 251,960 列，mapping 精確新增兩列、merge 衝突 0、正式 mapping diagnostics 0，`quick_check=ok`。PIT provider 在 11/15 讀不到這兩鍵的 2026-10 值，11/16 起讀到正確數值；沒有回溯至月內或公告之前。完整寫入收據為 `formal_apply_october_new_issuers_receipt.json`，含此批 DB 與 mapping 備份及 SHA。這仍只表示官方數值已保存及可得時鐘受控，不賦予 ML 或策略資格。

### 2026-11-15 全市場 2026-10 月營收現況觀測

正式歷史月營收表在 2026-10 原本只有 `6825`、`7867` 兩筆已核公告版本。為補充最新非 ML 現況讀取，使用專用現況觀測流程取得 MOPS TWSE／TPEx 2026-10 快照：TWSE 991 列、TPEx 868 列，共 1,859 個 issuer-period 值；同批有 1,849 個同報表去年同期比較值。MOPS 原始 HTML、normalized CSV 與候選 readback 都保留原始 SHA。來源完成時鐘為 2026-11-15 03:34 台北時間，套用觀測時鐘為 03:37；其語義是本機取得該現況版本的時間，不是逐公司首次公告時間。

同期 TWSE／TPEx OpenAPI 為 1,974 個代號。以市場及代號對齊後，1,850 個共同鍵的當月營收值全數一致；9 個 MOPS 鍵不在 OpenAPI 清單，124 個 OpenAPI 代號沒有 MOPS 月營收列。這些缺列不推定為零。唯一未出現在現況 `companies.csv` 的 MOPS 代號是 7848；其身份與掛牌轉換已由官方公告核實，名錄缺席另列為來源差異追蹤，不補造資料。

經 `apply_current_monthly_snapshot.py --apply` 寫入 `fundamental_current_observations` 共 3,708 列：1,859 個 `revenue`、1,849 個 `revenue_yoy_comparator`。SQLite `quick_check=ok`；以候選 CSV 與原始 HTML 重建的 3,708 筆紀錄逐欄讀回相符（忽略由寫入時間產生的 `observed_at` 比較欄後，缺列 0、額外列 0；所有資料列觀測時鐘及來源可得時鐘讀回一致）。完整備份及 write/readback 收據位於 `F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/mops_oct_current_snapshot_round9/`。

這是 current-observed-only 更新：新增的 `fundamental_current_observations` 列仍為 `aggregate_feature_eligible=false`、`formal_pit_eligible=false`，不可回填歷史月營收、歷史競技場樣本或 ML 特徵。其後正式 `fundamental_monthly_revenues` 的 2026-10 F22 版本由原 2 個 issuer keys 增至 3 個（6825、7867、7848），詳見後續 7848 批次。同期 OpenAPI 與 MOPS 的差異，以及舊公告時鐘缺口仍保留待辦。

#### 7848 公司身份與現況名錄例外核對

MOPS 2026-10 current snapshot 的 7848 列為「騏億鑫」，營收 371,326 仟元；其原始快照已包含在 1,859 列 current-only observation 中。為核對公司身份，使用 Scrapling 重新取得 TPEx 兩份官方公告並保留原始 bytes、headers、SHA-256 與逐筆收據：官方公告記載 7848 騏億鑫於 2025-07-29 開始興櫃交易，另公告於 2026-11-16 開始上櫃並同日終止興櫃交易。來源為[興櫃開始交易公告](https://www.tpex.org.tw/storage/eb_data/11407/11400054661.html)及[轉上櫃公告](https://www.tpex.org.tw/storage/eb_data/11511/11500803601.html)。

但 2026-11-14 擷取的 TWSE、TPEx 上櫃及 TPEx 興櫃三份官方 OpenAPI 名錄都沒有 7848，正式 `companies.csv` 也沒有該代號。這批證據確認了 MOPS 代號身份與掛牌生命週期，沒有消除官方 roster 的日期／範圍差異。Scrapling 原件、receipt 與可重跑核對程式位於 `output/tasks/nonml-data-completion-20261114/company_7848_identity/` 及同層 `audit_7848_registry_exception.py`；稽核結果標記為 `identity_confirmed_roster_exception`。本次不改正式公司清冊或月營收表；待 2026-11-16 後再次核對官方名錄是否將 7848 列入上櫃清冊。

同日另用既有 `harvest_mops_monthly_revenue_events.py` 掃描 2026-11-01 至 2026-11-15 的 MOPS F22 EZSearch，分別查詢 `rotc`（興櫃）與 `pub`（公開發行）市場。8 個分段窗口均 HTTP 200，原始回應均明示 `查無公告資料`，每個市場累計 0 筆；manifest、raw JSON 與空事件 CSV 分別保存在 `output/tasks/nonml-data-completion-20261114/mops_7848_f22_event_round10/` 及 `mops_7848_f22_pub_event_round10/`。這僅代表截至本次查詢時間、上述市場與窗口沒有 EZSearch 事件；不能證明未申報，也不補足 MOPS 2026-10 current snapshot 的精確 F22 版本及首次可得時間，因此不新增正式月營收列或 availability mapping。

### 2026-11-16 7848 新掛牌公司 16 個月營收歷史

依官方 TPEx 公告所載 2025-07-29 興櫃起始，使用 Scrapling 對 MOPS F22 查詢 7848 自 2025-07 至 2026-10 的月營收事件。查詢回傳16個連續月份，每期均有一筆精確 F22 公告事件及其官方詳頁連結；循序取得15份較早詳頁，2026-10 詳頁沿用 Round48 已保存原件，不重複下載。16份詳頁均核對公司代號、公司名稱、報表月份、單位「新台幣仟元」及「本月」值，並與事件日期／時間及原始 receipt 綁定。2026-10 的 371,326 仟元另與 MOPS 上櫃月營收 OpenData 列相符；其表級出表日期未代替公司公告日。

| 月份 | 營收（仟元） | 官方公告時間（台北） | 詳頁 SHA-256 前綴 |
|---|---:|---|---|
| 2025-07 | 99,731 | 2025-08-09 08:14:56 | `90a0a3809c4c7ec1` |
| 2025-08 | 223,078 | 2025-09-09 19:23:04 | `08b6e1c8cd8ac5d0` |
| 2025-09 | 131,363 | 2025-10-09 18:57:44 | `f4ffa2ddb2da5288` |
| 2025-10 | 176,540 | 2025-11-09 16:55:24 | `5f864093eba1ab9c` |
| 2025-11 | 125,576 | 2025-12-09 21:21:25 | `b8562117b01d8424` |
| 2025-12 | 152,433 | 2026-01-10 11:03:06 | `6dd77bd609ca9c8e` |
| 2026-01 | 159,414 | 2026-02-10 14:08:39 | `6385742697bb548f` |
| 2026-02 | 194,259 | 2026-03-10 16:34:57 | `3dde23e9124f0328` |
| 2026-03 | 184,703 | 2026-04-10 15:39:53 | `5657c4cf6f1057ce` |
| 2026-04 | 291,393 | 2026-05-10 15:32:06 | `18b4a84dc44f3fe3` |
| 2026-05 | 238,244 | 2026-06-10 16:59:42 | `79d14451bb090775` |
| 2026-06 | 319,307 | 2026-07-10 16:20:07 | `7802d43f53a1e349` |
| 2026-07 | 302,984 | 2026-08-10 16:47:22 | `f102254765986359` |
| 2026-08 | 295,464 | 2026-09-10 16:07:48 | `7065542a0500e01f` |
| 2026-09 | 298,549 | 2026-10-08 19:01:49 | `46673c52f5f40456` |
| 2026-10 | 371,326 | 2026-11-10 17:57:05 | `04977b9b451fd58c` |

正式 `fundamental_monthly_revenues` 從 251,960 列增至 251,976 列，16/16 列逐欄讀回一致；availability mapping 新增16列、衝突0、診斷0。所有詳頁於 2026-11-16 台北時間捕獲，可見日依本機保守時鐘設為 2026-11-17；PIT provider 在 11/16 對這16個期間均不可見，11/17 起逐列可見。SQLite `PRAGMA quick_check=ok`。正式寫入收據、原始 F22 事件與詳頁 receipts、候選及 capture/apply 腳本位於 `output/tasks/nonml-data-completion-20261114/monthly_revenue_round50_7848_history_probe/` 與 `monthly_revenue_round51_7848_history_candidate_v2/`。

備份依使用者指定集中成一批：寫入前只建立一份 4,260,745,216-byte SQLite 一致性快照，SHA-256 `a8f4f5c8ef2b069b37ddc4e93c206de03c9425a22bcb3e3a63c4ebbabbca8cb6`，其 `quick_check=ok`；驗證列、mapping、PIT 邊界及正式 DB 後輪替最舊的一份，最後保留3份完整 DB 快照。固定 arena bundle、特徵矩陣與模型均未更新或訓練。現況公司名錄刷新仍待 2026-11-16 台灣市場開盤後重新取得三份官方 roster，核實 7848 由興櫃轉上櫃後再套用。
