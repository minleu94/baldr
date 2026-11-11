# Yahoo Finance 海外指數日線研究候選資料（2026-11-08）

## 範圍與結果

2026-11-08 透過已設定的 Yahoo Finance 歷史行情整合，以 `period=max`、`interval=1d` 擷取五個指數，再保留 `trade_date >= 2014-01-01` 的列。來源回應最後日期為 2026-11-06；五個序列均從 2014-01-02 開始，該日為本範圍第一個有回應的交易日。這是初始抓取版本 `2026-11-08.initial.v1`，不是持續更新排程。

| Ticker | 指數 | 起訖日期 | 列數 | 重複交易日 | OHLCV 缺值 |
|---|---|---|---:|---:|---:|
| `^IXIC` | Nasdaq Composite | 2014-01-02–2026-11-06 | 3,232 | 0 | 0 |
| `^GSPC` | S&P 500 | 2014-01-02–2026-11-06 | 3,232 | 0 | 0 |
| `^SOX` | PHLX Semiconductor Index | 2014-01-02–2026-11-06 | 3,232 | 0 | 0 |
| `^DJI` | Dow Jones Industrial Average | 2014-01-02–2026-11-06 | 3,232 | 0 | 0 |
| `^RUT` | Russell 2000 | 2014-01-02–2026-11-06 | 3,232 | 0 | 0 |

五個序列在此範圍有相同的 3,232 個日期。這只表示本次下載的序列互相對齊；未另以官方交易日曆逐日證明任何來源缺漏。

## 檔案、欄位與雜湊

本批已移到專案既有的 `output` junction。Logical path 為 `output/research/yahoo_indices_2014_20261108/`；實體目錄為 `F:\Min\Python\Project\BaldrStorage\repo-output\research\yahoo_indices_2014_20261108\`。`output/` 本身已由 `.gitignore` 排除，原始行情與 SQLite 留在 repo 原始碼之外，不應提交。

- `IXIC.csv` — SHA-256 `7c3ae0accda8f7a86cfeb94ab5cc7db03a3112920b05eb02e2f87c38c77a924e`
- `GSPC.csv` — SHA-256 `ae6e3160f1893bdaa67905cfd29197eb8216b735273d7900e9abe4b4b356f3c1`
- `SOX.csv` — SHA-256 `f482b35cbcb108e650610f084208f89c13f26f4106605c4c43624a408a6d3ffe`
- `DJI.csv` — SHA-256 `a6fc59fd18c6041d48cf86b7c28438ca97d357c77a7d1771baf957b5522c44da`
- `RUT.csv` — SHA-256 `bbc85a50e95d52bc355abd3cc6f6b5e6e1479449246215b5885f6e68d8f78440`
- `yahoo_indices.sqlite` — SHA-256 `b7843a6c7b7e7b61ab5fb819178c9e3d2e55675e0fcadac3d214e8b20836bdf6`
- 完整檔案雜湊清單：`sha256.json`；來源批次與讀回摘要：`manifest.json`。

CSV／新表共同欄位為 `ticker`、`index_name`、`trade_date`、原始回應中的 `source_timestamp`、`open/high/low/close`、`adj_close`、`volume`、`currency`、`unit`、`source_timezone`、`source_id`、`downloaded_at_utc`、`source_first_visible_at`、`source_updated_at`、`data_quality`、`pit_eligibility`、`missing_fields`、`revision_id`、`revision_status` 與 `record_sha256`。每列保留來源 timestamp，另有來源回應列的正規化 JSON SHA-256；這不是 Yahoo HTTP response 原始 bytes 的雜湊，因整合工具沒有提供原始 HTTP body。

來源提供 OHLC 與 Volume，本批 OHLCV 五欄共 0 個空值。工具回應沒有提供 `Adj Close`、幣別、歷史首次可見時間、來源更新時間或修訂 timestamp；這些欄位保留空值並列入 `missing_fields`。單位標記為指數點數，currency 空值。OHLC 的調整狀態未由工具 schema 說明，因此只保留回應值、不宣稱已確認為未調整原始價。timestamp 以 `-05:00`／`-04:00` 明示 UTC offset；`America/New_York` 是我們依美國指數市場補上的 timezone mapping，不是回應欄位。

## SQLite 隔離與恢復

資料匯入到 junction 目錄內全新建立的 `yahoo_indices.sqlite`，表為 `yahoo_index_daily_v1`，以 `(ticker, trade_date)` 為主鍵，另有 `trade_date` 索引。保存 16,160 列，按五個 ticker 分組讀回均為 3,232 列、日期起訖與 CSV 相符；移出 repo 後再次對目標檔逐列比對 CSV／SQLite，共 16,160 列、0 個欄位差異，CSV 與 DB SHA-256 均核對相符。

正式設定的主資料庫為 `F:\Min\Python\Project\FA_Data\sqlite\twstock.db`（盤點時約 4.2 GB），其中 `market_indices` 已存有台股大盤資料。本次沒有寫入該檔，也沒有變更 `daily_prices`、`market_indices` 或任何既有 schema。新 SQLite 無任何應用程式接線，僅為隔離來源匯入與本機讀回檢查。復原方式是保留 CSV／`manifest.json` 作重建來源；若需撤除本批，只處置本文件所列的全新精確目錄，不對主資料庫做 rollback 或 restore。

## 更新時間、時區與 PIT 限制

Yahoo Finance Help 說明美國股票及全球指數的歷史資料和每日更新由 Commodity Systems, Inc. 提供，但公開說明沒有給每日固定發布時刻或延遲 SLA，也沒有保證週末、假日前後的更新時間。[Yahoo Finance 資料來源與延遲說明](https://help.yahoo.com/kb/finance/article-exchanges-data-delays-sln2310.html) 本批唯一可觀察事實是：本機在 2026-11-08 23:36 UTC 擷取時，來源回應最後交易日期為 2026-11-06。這不是來源首次發布時間，也不足以推算一般延遲或保證每日幾點更新。Nasdaq 的一般美股 regular session 為 09:30–16:00 ET（市場假日及提前收市例外），但 Yahoo 日線在收市後何時完成／修訂沒有被本批量測。[Nasdaq 交易時段](https://www.nasdaq.com/market-activity/stock-market-holiday-schedule)

資料列的交易日期、來源 timestamp、來源首次可見時間、來源更新時間與本機擷取時間是不同概念。回應 timestamp 以該交易日期當地午夜呈現，不能解讀成指數收盤時刻或 Yahoo 發布時刻。`downloaded_at_utc` 僅記錄 2026-11-08 本機取得整合回應的時間，不回填歷史列的 `available_at`。

**所有列標示 `historical_research_candidate`、`pit_eligibility=ineligible`。** Yahoo 回應沒有逐列歷史首次可見 timestamp、版本歷史或可核驗的當時快照；現在取得的回溯行情無法證明在任何歷史決策日當時已可得，也無法辨別後續更正。不可直接接入無前視歷史回測、正式 Regime 或正式推薦。對台灣交易日 `T` 的收盤後決策，美股同一日期 `T` 的常規收盤尚未發生；跨市場候選值應先按美國交易日曆取較早已完成的美股 session，並且仍須證明該列在台灣決策 cutoff 前已可見。此批歷史資料無法提供後一項證據。

## 使用條款與授權狀態

Yahoo 條款限制未經明確事先許可的自動化存取／蒐集，並限制未獲明確書面許可的商業重製、散布或利用。[Yahoo Terms of Service](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) Yahoo Finance Help 另稱其提供的行情資料僅供資訊用途，不用於交易或投資決策。[資料來源與延遲說明](https://help.yahoo.com/kb/finance/article-exchanges-data-delays-sln2310.html) 本次可用的整合工具與資料已成功回傳，不代表 Yahoo 或底層資料供應商已授予 Baldr 專案自動擷取、儲存、再散布、商用、交易或下游產品使用權；目前沒有附上 Yahoo／CSI 的授權文件。故本批只保留為本機研究候選，不對外發布、不作商業用途，也不提升到任何產品決策流程。若要持續排程或下游部署，須先取得適用於該用途的書面權利證據。

## QA 收據與修訂規則

- 每個 CSV：3,232 列、交易日唯一、2014-01-02 至 2026-11-06、OHLCV 空值數 0。
- 五個 ticker 日期集合交集：3,232 日；不代表外部官方日曆完整性驗收。
- SQLite：16,160 列；分組讀回 5/5 ticker 數量、起訖及唯一日期相符；必要 OHLCV SQL NULL 為 0。
- Revision：`2026-11-08.initial.v1`，沒有更早 revision，也沒有後續重抓。後續抓取應另存新的日期化 revision 與 hashes；不可覆寫本批原件。
- 此為來源擷取與隔離儲存 QA，不是 Yahoo 授權驗收、PIT 驗收、金融用途接受或產品 Gate。

## 2026-11-09 E0-E3 Yahoo 指數特徵旁表

為對接最新跨市場實驗計畫，已用固定的 Yahoo 初始快照及台股 v8 母包建立獨立日期旁表，沒有重建或修改 v8。輸出位於 ignored `output/ml_arena_cross_market_yahoo_features_20261109_v1/`，建置程式為 [`build_arena_cross_market_yahoo_features_v1.py`](../../scripts/research/build_arena_cross_market_yahoo_features_v1.py)。旁表 ZIP 為 `arena_cross_market_yahoo_features_v1.zip`，927,121 bytes，SHA-256 `21f9f03124d2d430c2eaaaf9d84bcabf8e5399ac821bcb1a530985525b52aca9`；內含日期旁表、manifest、README 與共同樣本報告。E0 使用 v8 的 10 個核心特徵；E1 加 `^GSPC`／`^IXIC`，E2 再加 `^SOX`，E3 再加 `^DJI`／`^RUT`。

旁表以 `decision_date` 為鍵，每個台股決策日採最近一筆嚴格早於台股日期的 Yahoo `trade_date`，不使用同日期美股列。共 3,023 個決策日，涵蓋 2014-04-08 至 2026-11-06；五個指數都為 3,023/3,023 日期對齊及 20 session 暖機完整。每個指數衍生最近 session 的 1、5、20 session 報酬與 20 session 母體波動，使用來源 `close`、Decimal 50 位精度與 ROUND_HALF_EVEN 整數 bp。資料報告見旁表 `common_sample_report.json`；sidecar SHA-256 `332534d19febdeb6218ec0012213a720762e0c9c6f31bf26d868a2d11de5991c`，報告 SHA-256 `0c887e632096de568e86c7a0b5ea073d5f0059b761e9f6ab305c83d96659fef6`。

以 v8 primary target `forward_excess_return_total_return_bp` 與 `label_status=research_candidate_scoped_action_total_return_excess` 統計，E0、E1、E2、E3 各有 439,927 筆成熟且特徵完整的列，E0-E3 共同比較交集也是 439,927，樣本 ID 雜湊一致，交集損失為 0。交集含 35,798 筆 2025 development-only 樣本；0050 共 415 列，其中成熟共同樣本 388 列，仍須做排除敏感度。成熟標籤中有 1 列 `label_available_at` 晚於 exit+09:05，後續切分須保留原始時間，不可改早。

此旁表仍是 exploratory / not PIT：來源 timestamp 是交易日當地午夜，不是收盤或發布時間；來源沒有歷史 `available_at`／修訂時間，未套用官方美股日曆，也未預先設定最大 age。觀察到來源日與台股決策日的曆日差為 1–4 天。來源 `adj_close` 空白，價格調整狀態未核實。旁表與 v8 ZIP 分開，沒有上傳 Drive／Colab、沒有訓練、沒有正式資料庫寫入；來源用途與雲端用途仍依來源報告所列狀態分別判定。它完成的是欄位衍生及覆蓋整備，不構成 as-of/PIT 或實驗資格。
