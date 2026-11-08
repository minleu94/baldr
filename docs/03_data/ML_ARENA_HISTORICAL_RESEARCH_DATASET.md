# 長歷史 ML 競技場研究候選資料包

> 狀態：2026-11-08 最新全體本機 observed-symbol 特徵／標籤候選矩陣為 v12。矩陣涵蓋 2,218 個本機觀測代號、5,293,734 列樣本，其中 2,215 個代號有矩陣列；價量＋市場寬度候選 4,379,192 列。v9 固定 17 檔、v10 與 v12 產物均保留供版本比較。v12 是來源範圍有限的離線研究候選，不代表歷史全市場可交易母體。

## 目前產物

最新全體範圍版本為 v12，位於 ignored 的 `output/ml_arena_observed_population_20261108_v12/`；固定 17 檔版本為 v9，位於 `output/ml_arena_historical_research_20261107_v9/package/`。v9 ZIP `arena_dataset_colab_research.zip` 的 SHA-256 為 `b47a24353ad619480749222d6f45881bc1ce50b7bf12cf43cc0535387c0b0e39`。v9 封裝含個股 T86 與每日 BFI82U 市場流向；v12 以 v2 原始輸入、TWSE／TPEx 公司行動候選及 TAIEX／TRI 來源建立全體觀測代號價量／市場／月營收矩陣。v7、v8、v9、v10、v12 均分開保留，方便逐版比較。

Top-150 v3 是目前公司行動缺口隔離後可直接載入的安全候選包；v5 原包保留供比對，另有獨立 BFI82U 市場流向旁表及全體 observed-symbol 減資 target-only 候選附件。這些旁表以日期或 `sample_id` 對接，不覆寫父版。

資料由 17 檔 TWSE 研究子群組成，不是歷史指數成分或完整上市櫃母體。共有 **49,802 列、3,045 個決策日**，決策日期為 **2014-04-08 至 2026-10-05**；TAIEX 價格指數與總報酬指數日資料涵蓋 2014-01-02 至 2026-11-06，共 3,133 個交易日。輸出列只包含該日存在於本機 `daily_prices` 的研究群股票。

v8 T86 收集涵蓋 2014-01-02 至 2026-11-06 的 3,133/3,133 個 TWSE 交易日；49,802 個股票日期中 49,776 列有來源證券資料，26 列標為 `security_not_reported` 並保留缺值。v8 ZIP SHA-256：`157d8dea11fc4c8d0c1ecb70d39abcdf28993fcb45f2860911e744956a85c98d`。v9 BFI82U 同樣涵蓋 3,133/3,133 個來源交易日，並為 3,045 個決策日建立已觀測的市場級旁表。逐列與封裝核對收據位於 `.pytest-owned-temp/baldr-ml-arena-real-data-prep-20261108-09/v9_qa.log`。

## 2026-11-08 全體本機觀測來源輸入包 v2

封裝位於 ignored `output/ml_arena_observed_population_inputs_20261108_v2/`，ZIP 為 `arena_observed_population_inputs.zip`，SHA-256：`6b693375af8d922f433d72d5704234b143e799ed726555b91b0b4fc0af534666`，大小約 356 MB。該資料夾另有 manifest、README 與品質報告。v1 原件保留；v2 修正來源代碼鍵的統計名稱，避免把每個來源表的原始 key count 都說成股票檔數。

| 來源資料 | 列數與範圍 | 已保存欄位／覆蓋狀態 |
|---|---|---|
| `daily_prices` | 5,384,328 列、2,218 個本機觀測代號；2014-01-02–2026-11-06 | 原始 OHLCV、成交額與價差；不含 DB 預算技術指標。開高低收各有 1,916 個 SQL NULL，另各有 15,445 個空白／`--` 佔位值。 |
| TAIEX `market_indices` | 3,133 日；2014-01-02–2026-11-06 | OHLC／成交量可用；`漲跌點數` 與 `漲跌百分比` 欄全數 NULL。 |
| 月營收 | 251,949 列、1,867 個來源鍵；2014-04–2026-09 | 保留 `announced_date`、`available_date`、source version、quality；719 列缺 `announced_date`。 |
| 季報／基本面項目 | 1,645,555 列、1,567 個來源鍵；2014-Q2–2024-Q1 | 原始 period、available date、source version 與 quality 都隨列保存；1,645,555 列均缺 `announced_date`。 |
| 個股法人 | 229,472 列；2026-08-26–2026-09-08，共 10 日 | 保留各法人買賣欄、日期、source version、quality、`observed_at`；所有 229,472 列缺 `available_date`。37,519 是表內不同 `stock_code` 字串數，不代表驗證過的股票檔數。 |
| 融資融券 | 22,163 列；同為 10 日 | 所有列缺 `available_date`；`financing` 與 `securities_lending` 各 22,163 列為 NULL。 |
| TDCC 持股級距 | 4,047 列；2026-09-04 單日 | 所有列 `quality=degraded`；保留原始級距、available／observed 欄位，不供長歷史特徵。 |
| 券商分點 | 1,292,524 列、2,257 個來源鍵；2025-10-24–2026-11-06 | schema 沒有可用來源時間戳欄；買賣股數與金額有大量 NULL，細項見 package quality report。 |
| 估值 metrics | 1,671 列、841 個來源鍵；2026-06-15–2026-08-06 | 只有少量觀測日，保留 available date 與 quality。 |
| Current observations | 331,039 列、1,984 個來源鍵；2025-07-31–2026-09-30 | `source_available_at` 有 169,840 列 NULL；目前 `aggregate_feature_eligible` 全為 false，僅作診斷原件。 |

另附 54,519 列來源鍵覆蓋表、公司行動因子 12,956 列（1,294 個來源鍵）及對應事件原件，並把已標籤的 v9 ZIP 作為獨立子包放入。調整因子是部分 TWSE 候選來源，沒有 TPEx 因子；沒有因子列代表 coverage unknown，不代表確定無除權息／減資。此輸入包只保存原始來源欄位與 missingness，**沒有生成全體股票的特徵矩陣或標籤**。成本、滑價、漲跌停／成交限制與歷史可交易名錄也未由此包補齊。

v2 本身只保存原始欄位與 missingness；後續 v12 已用它建立全體觀測代號的價量／市場／月營收特徵及成熟標籤候選。季報公告日、長歷史個股法人特徵、部分公司行動類型、交易成本與成交限制仍未補入此矩陣。

## 2026-11-08 全體觀測代號 TWSE T86 來源面板 v1

獨立加值包位於 ignored `output/ml_arena_observed_population_t86_20261108_v1/arena_observed_population_t86_candidates.zip`，SHA-256：`c2afa6c5346cb0ca408750ad86a69b9139c72e987def38d9ce3905e84dfef36a`，大小約 181 MB。包內含 **3,133 個 T86 報表日、450 個原始壓縮回應檔**、每日日報摘要與標準化稀疏面板；其股票代碼與 v2 `daily_prices` 觀測代碼做精確字串比對後，得到 **2,862,799 列、1,235 個有匹配紀錄的代碼**。另有 983 個本機觀測代碼未匹配到任何 T86 列；這些是來源未匹配，不表示法人流量為零，也未由此推定市場別。

`t86_observed_symbol_source_observations.csv.gz` 保留原報表日、來源欄位新舊制、觀測狀態及股數；`available_session_date` 依原報表日映射至下一個 TAIEX 交易日，最後一個報表日因包內沒有後續交易日而留空。每個報表的 `captured_at_utc`、回應／payload／schema 雜湊在日報摘要保留，原始 T86 回應也隨包提供。代碼／日期沒有稀疏列，或原欄值是 `-`，都維持 missing；沒有補 0。

這擴大的是 **TWSE T86 來源欄位的可用範圍**；T86 在 v12 仍只作原件 sidecar，尚未 join 成逐股特徵。全體價量／市場／月營收矩陣見下節；17 檔 v9 標籤包保持獨立。

| 可用範圍 | 合格列數 | 主要旗標 | 標籤欄 |
|---|---:|---|---|
| 價量＋市場寬度與 TAIEX 市場特徵，總報酬開盤代理標籤 | 47,561 | `candidate_for_total_return_price_volume_market_context_arena` | `forward_excess_return_total_return_bp` |
| 再加公告日截斷月營收 | 43,440 | `candidate_for_total_return_revenue_market_context_arena` | `forward_excess_return_total_return_bp` |
| 再加公告日與本機 `available_date` 雙重截斷月營收 | 1,221 | `candidate_for_total_return_revenue_strict_market_context_arena` | `forward_excess_return_total_return_bp` |

同一資料包保留三組相對 TAIEX **價格指數**的比較旗標：`candidate_for_price_volume_arena`、`candidate_for_revenue_arena`、`candidate_for_revenue_strict_arena`；其標籤欄為 `forward_excess_return_bp`。價格指數標籤與總報酬標籤分開，不混用名稱。

另有 300 列因公司行動的權利現金對價欄位未明而不產生標籤；這不表示已確認為有償認股。245 列缺少標籤端點開盤價。這些逐列排除都保留在排除清單中，未填 0。

## 2026-11-08 全體本機 observed-symbol 矩陣 v10（歷史版）

Colab 離線包位於 `output/ml_arena_observed_population_20261108_v10/arena_observed_population_v10_colab.zip`，SHA-256：`924c5cd915494750e1ebf80a6e90b7447718c422dde8e9f4badbbb7ee965960c`，大小 942,243,548 bytes。包內含矩陣、每日市場寬度、逐代號 coverage、標準化公司行動列、manifest／品質報告，以及 v2 原始輸入、T86 與 TPEx 行動來源 ZIP。受控建置與獨立 ZIP／雜湊／逐列讀回均通過；收據位於 `.pytest-owned-temp/baldr-ml-arena-observed-inputs-20261108-01/v10_build_escalated_receipt.json` 與 `v10_readback_attempt2.log`。

| v10 覆蓋 | 數量 | 說明 |
|---|---:|---|
| 本機觀測代號 | 2,218 | `daily_prices` 曾出現；不是歷史可交易名單。coverage 表包含全數代號。 |
| 矩陣樣本 | 5,293,734 列／2,215 代號 | 3 個代號沒有可輸出的 60 日起始樣本；逐代號細節在 `symbol_data_coverage.csv.gz`。 |
| 價量＋TAIEX＋60MA breadth 候選 | 4,379,223 列 | 10 個基礎特徵完整且有成熟的 TRI 開盤代理超額報酬標籤。 |
| 加公告日月營收代理 | 3,620,924 列 | 缺公告或缺前一年同期仍保留 missing。 |
| 加嚴格 `available_date` 月營收 | 118,032 列 | 需有公告日及不晚於當日 15:00 的本機可用時間。 |
| 成熟總報酬超額標籤 | 5,051,401 列 | T+1 開盤至 T+21 開盤，20 個 TAIEX session；`label_available_at` 為 T+21 09:05。 |
| 公司行動候選列 | 19,397 列 | TWSE／TPEx 除權息與減資結果表；本次 0 列缺可用因子，3,351 個日期含權利現金對價未明事件。 |

主特徵與兩組月營收欄位列在 ZIP `manifest.json` 的 `feature_id_sets`；決策時間為每日 15:00+08:00。總報酬 benchmark 開盤由官方 TRI 收盤與 TAIEX 同日 OHLC 推導，是開盤代理，不是官方直接提供的開盤欄。缺值留空，不以 0 代替。

**仍缺的資料欄位／範圍**：公司行動目前僅涵蓋 manifest 列出的除權息與減資結果；股票分割／反向分割及面額變更未納入，因此標籤仍屬事件來源範圍受限的候選。交易成本、滑價、停牌／漲跌停成交可行性欄位未建。季報原始公告時間全缺、未併入矩陣；個股法人長歷史目前只有 T86 原件 sidecar，既有來源只有近期 10 個交易日且缺 `available_date`。月營收 719 列缺公告日，嚴格 available-date 口徑可用列數較少。歷史上市櫃存活／下市母體也未由本機 2,218 個代號代替。

本次只產生資料包與完成讀回 QA，未訓練、未上傳 Colab／Drive、未寫正式資料庫，也未呼叫 Gemini／AGY。

## 2026-11-08 全體本機 observed-symbol 矩陣 v12（目前版）

離線資料包位於 `output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip`，SHA-256：`7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb`，大小 942,576,345 bytes。包內含逐日矩陣、TAIEX 市場寬度、逐代號 coverage、標準化公司行動列、品質報告、v2/T86/TPEx 原始包、TWSE 2026 新回應及公司行動來源 coverage manifest。

受控建置與獨立讀回通過：ZIP CRC／雜湊、17 個封裝成員、逐列日期排序、決策時間、整數特徵欄、標籤成熟欄、候選旗標、各欄 missingness、來源包內外 SHA 與 TWSE／TPEx 公司行動來源列數均已核對。讀回摘要與資源收據位於 `.pytest-owned-temp/baldr-ml-arena-observed-inputs-20261108-01/v12_final_readback.log`、`v12_final_readback_receipt.json` 與 `v12_build_receipt.json`。

| v12 資料範圍 | 數量 | 可直接使用方式／說明 |
|---|---:|---|
| 本機 observed-symbol 母體 | 2,218 個代號 | 以本機 `daily_prices` 曾出現的代號定義；不是台灣 50／中型 100 歷史成分或全市場可交易名錄。 |
| 矩陣樣本 | 5,293,734 列／2,215 個代號 | 另有 3 個代號沒有達到可輸出矩陣樣本的起始資料長度；逐代號列在 `symbol_data_coverage.csv.gz`。 |
| 價量＋TAIEX＋60MA 市場寬度候選 | 4,379,192 列 | `candidate_for_price_volume_market_context_arena=true`；10 個價量／市場特徵與成熟總報酬開盤代理超額標籤均有值。 |
| 加公告日月營收代理 | 3,620,915 列 | `candidate_for_revenue_market_context_arena=true`；缺公告日或前一年同期值均保留 missing。 |
| 加嚴格 `available_date` 月營收 | 118,023 列 | `candidate_for_revenue_strict_market_context_arena=true`；採另一組明確欄位，沒有把缺值補成 0。 |
| 成熟總報酬標籤 | 5,051,361 列 | T+1 開盤進場、T+21 開盤出場，持有 20 個 TAIEX 交易日；`label_available_at` 明列 T+21 09:05+08:00。 |
| 公司行動標準化列 | 19,407 列 | TWSE／TPEx 除權息與減資結果表；來源日期範圍 2014-01-01–2026-11-06。 |

第一階段可選 10 個核心特徵：20 日調整收盤動能、20 日調整報酬波動、成交量變化、成交金額變化、60MA 市場寬度、TAIEX 20 日報酬／波動／60 日報酬、20 日平均成交股數及 20 日平均成交金額。全部為 manifest 指定的整數 bp／整數金額欄；空欄是 missing。決策時點 `decision_at` 為每日 15:00+08:00，資料包也保存標籤進出場日、成熟時間、benchmark 口徑與候選旗標，供離線切分與篩選。

主標籤 `forward_excess_return_total_return_bp` 的 TAIEX 總報酬基準開盤值，是官方每日 TRI 收盤值按同日 TAIEX 開收盤比例換算的開盤代理，並非官方個別發布的 TRI 開盤欄；`forward_excess_return_bp` 保留價格指數對照。兩者都是 gross 候選，不含成本、滑價或成交限制。

**目前仍缺的欄位／可選資料組**：

- 月營收嚴格特徵 `monthly_revenue_yoy_bp` 在 5,123,481 列為 missing；公告日代理特徵在 941,251 列為 missing。核心價量組不依賴月營收，因此可先用 4,379,192 列跑第一階段候選實驗。
- T86 長歷史原件已隨 ZIP 封存，但還沒有併入逐股矩陣特徵；季報原件的 1,645,555 列均缺公告日，尚無可用季報特徵。融資融券只有近期 10 日且多個欄位為 NULL；TDCC 為 degraded 單日；分點資料缺可用來源時鐘且數值有大量 NULL；估值只有零星期間。
- 公司行動來源未含股票分割／反向分割與面額變更；4 個 TWSE 減資鍵有重複來源列歧義，影響列不給調整因子；9 個標準化事件列無可用因子。65,759 列持有窗樣本因權利現金對價未知而不產生標籤。這些排除已反映在 `label_status`，不會偽裝成 0 報酬。
- 母體尚未按台灣 50／中型 100 歷史成分篩選，也未建立歷史下市櫃完整名錄。第一場可直接用 20 日平均成交金額作逐日流動性排序或篩選；篩選規則需在競技場實驗設定中明列。

第一場價量＋大盤基線所需的主欄位和成熟標籤已能閉環載入；剩下資料缺口主要影響額外特徵組、流動性母體精細化與交易後淨績效，不阻止先啟動 gross-only 的離線資料實驗。這份資料包只完成資料整備及讀回，沒有訓練模型、上傳 Colab／Drive、寫正式資料庫或呼叫 Gemini／AGY。

## 2026-11-08 每日流動性 Top-150 companion v1

為 v12 主矩陣補上可直接 join 的逐日合格股票清單，封包位於 `output/ml_arena_daily_liquid150_universe_20261108_v1/arena_daily_liquid150_universe_v1.zip`，SHA-256：`191d6914c696e992132a99dfdd4c1f85e7fc500518129be52433b5b89e69d594`，大小 6,971,470 bytes。母資料包仍是 v12 ZIP，SHA-256 `7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb`；以候選表 `sample_id` join 主矩陣。

| 項目 | 結果 |
|---|---:|
| 主矩陣日期範圍 | 2014-04-08–2026-11-06，共 3,073 個矩陣決策日 |
| 合格名單列 | 453,450 列 |
| 每日選滿 150 檔 | 3,023 日 |
| 零合格名單日 | 50 日；coverage 表保留這些日期 |
| 每日特徵合格代號數 | 0–1,885 檔 |

入選條件是十個第一階段價量／TAIEX／60MA breadth 特徵全非空、`price_feature_status=candidate_adjusted_for_captured_result_tables`，且決策日前 20 個 TAIEX 交易日平均成交金額為正；依平均成交金額降冪、代碼升冪取前 150。它是本機日線曾觀測代號的動態流動性母體，不是官方台灣 50／中型 100 歷史成分，也不聲稱完整歷史可交易母體。排名和資格判斷不讀任何目標值或標籤成熟欄。

候選列新增 `core_features_available_at`，明列同一交易日 15:00+08:00 的特徵決策切點，供時間切分；這是宣告的切點欄，不是原始來源擷取時間。`label_available_at` 與目標欄仍由 v12 主矩陣提供，訓練時須另行只取已成熟且標籤有效的列。其 gross-only 標籤仍承受前述公司行動範圍、未知權利對價及 TAIEX 總報酬開盤代理限制。

受控產包後的獨立讀回通過：封包 CRC／雜湊、rank 連續、成交金額降冪及代碼升冪、3,073 日 coverage（含零入選日）、特徵完整與時間欄位、以及 **453,450/453,450 個 sample_id 對回 v12 主矩陣**。收據見 `.pytest-owned-temp/baldr-ml-arena-daily-liquid150-20261108-01/build_receipt.json`、`readback.log` 與 `readback_receipt.json`。

## 2026-11-08 Colab 直接載入 Top-150 合併資料集 v2

為免在 Colab 載入完整 943 MB 母矩陣再自行 join，另將每日 Top-150 入選列與特徵／標籤合併成精簡包：`output/ml_arena_liquid150_colab_dataset_20261108_v2/arena_liquid150_first_phase_dataset_v2.zip`，SHA-256：`657c81a9110f16fa9c07bc25427eb328274d4b00d492a10ee8708aef4c5c7a64`，大小 32,093,284 bytes。解壓後可直接載入 `arena_liquid150_dataset.csv.gz` 與 `daily_liquid150_coverage.csv.gz`；完整資料欄位、特徵組、primary target 與限制以包內 `manifest.json`、`README_COLAB.md` 為準。

| v2 覆蓋 | 數量 | 說明 |
|---|---:|---|
| 合併資料列 | 453,450 | 每日流動性名單與 v12 主矩陣以 `sample_id` join；未以標籤／成熟度篩選 universe。 |
| 有入選股票日期 | 3,023 日 | 有選滿 150 檔的日期；另有 50 個零合格日期保存在 3,073 列 coverage 中。 |
| 核心 10 特徵缺值 | 0 列 | Top-150 入選條件要求核心價量／市場欄位全完整。 |
| 成熟主標籤 | 439,693 列 | `label_status=research_candidate_scoped_action_total_return_excess`，T+1/T+21 session 位移及 T+21 09:05 都已核對。 |
| 空標籤／未成熟列 | 13,757 列 | 7,823 權利現金對價未知、3,150 標籤尚未成熟、2,784 缺個股端點開盤；各列保留 `label_status`，不得填成 0。 |
| 月營收缺值 | 公告日代理 82,373；嚴格 available-date 440,482 | 兩口徑各自保留日期、品質、版本與 missing；可選用，不是第一階段核心欄。 |

v2 包含 10 個核心價量／市場寬度特徵、兩組可選月營收欄、流動性 rank、兩種 benchmark 報酬欄、公司行動狀態、gross 成本狀態及 `decision_at`／`core_features_available_at`／`label_available_at`。`core_features_available_at` 是同日 15:00+08:00 宣告決策切點，不是原始來源擷取時間；標籤的可用時間明列 T+21 09:05。主目標 CSV 欄位是 `forward_excess_return_total_return_bp`；原始 v2 manifest 漏列 `primary_target` 契約，後續 v4 起補上。總報酬 benchmark 開盤值是代理；資料不含手續費、交易稅、滑價或成交可行性判定。

受控建置與獨立讀回通過：主矩陣實際 SHA、封包 SHA／CRC、CSV 欄位與缺值、v12 交易日曆上的 T+1／T+21 端點及標籤成熟、label_status／benchmark 欄、coverage、453,450 列 universe join 及成熟標籤分布均核對一致。收據見 `.pytest-owned-temp/baldr-ml-arena-daily-liquid150-20261108-01/colab_dataset_v2_build_receipt.json`、`colab_dataset_v2_readback.log` 與 `colab_dataset_v2_readback_receipt.json`。尚未訓練或上傳 Colab／Drive。

## 2026-11-08 Top-150 選配 TWSE T86 旁表 v1

在不改動 v2 核心資料與標籤的前提下，將全體 T86 原件面板按 `(available_session_date, symbol)` 對齊 Top-150 的 `(decision_date, symbol)`，輸出為 `output/ml_arena_liquid150_t86_colab_dataset_20261108_v1/arena_liquid150_t86_optional_dataset_v1.zip`。封包大小 49,121,738 bytes，SHA-256：`7686cf83d3521f880c7f627c585646ae7399a0fcac22c7e3643b655311587114`。母包 v2 SHA-256 為 `657c81a9110f16fa9c07bc25427eb328274d4b00d492a10ee8708aef4c5c7a64`；T86 來源面板 SHA-256 為 `f098c4dca49afb5a47d9f28162f6521882d7e38086275273f0de5782b7e2609a`，原始 T86 bundle SHA-256 為 `c2afa6c5346cb0ca408750ad86a69b9139c72e987def38d9ce3905e84dfef36a`。

| v1 覆蓋 | 數量 | 說明 |
|---|---:|---|
| Top-150 樣本列 | 453,450 | 與母包逐列同順序，以 `sample_id`、`decision_date`、`symbol` 核對。 |
| 有精確 T86 對應列 | 358,267 | T86 報表日映射至下一個 TAIEX session，且 `available_session_date == decision_date`。 |
| 無 T86 對應列 | 95,183 | 20 個原始股數欄均留空；沒有將無來源列視為 0。Top-150 沒有市場身份欄，不能只依代碼判定哪些是 TPEx。 |
| 成熟主標籤 | 439,693 | 完全沿用 v2，標籤狀態分布和目標欄未改。 |

旁表保留 T86 20 個買進、賣出、買賣超股數原欄位，並保存 `t86_source_report_date`、`t86_available_session_date`、`t86_source_regime`、`t86_observation_status`。可選特徵組列在包內 manifest：核心組為投信／自營商合計／三大法人合計；外資舊制與外資拆分新制各自分開。外資欄不能跨 `source_regime` 串成同一時間序列；`dealer_net_shares` 已是自營商合計，不可再加自行買賣與避險子項。股數為原始單位，資料包不做標準化；任何轉換都須在各訓練折內估計。

T86 可得日是盤後報表日期映射到下一個 TAIEX 交易日的日期級保守延遲，並非實際發布時分；來源限定 TWSE，不能代表 TPEx 籌碼。讀回已核對 ZIP CRC、母包資料檔雜湊、T86 旁表 SHA、453,450 列逐列身份與順序、每筆觀測的可得日及報表日、以及 v2 成熟標籤與狀態分布。收據見 `.pytest-owned-temp/baldr-ml-arena-t86-top150-20261108-01/build_receipt.json`。此包未訓練、未上傳 Colab／Drive、未寫正式資料庫。

## 2026-11-08 Top-150 權利事件標籤稽核旁表 v2

在 T86 選配包上加上 `rights_unknown_sample_events.csv.gz`，把標籤狀態為 `excluded_rights_consideration_unknown_in_holding_window` 的 Top-150 樣本逐筆對回 v12 公司行動來源。封包路徑為 `output/ml_arena_liquid150_action_context_colab_dataset_20261108_v2/arena_liquid150_t86_action_context_dataset_v2.zip`，大小 49,354,847 bytes，SHA-256：`3f9d9d32d81a5020f90fb23d1d962916df767a904f9f1deb16e1e74a5e72b5e5`。父 T86 包 SHA-256：`7686cf83d3521f880c7f627c585646ae7399a0fcac22c7e3643b655311587114`；公司行動來源 SHA-256：`26b69f6e7a866ca441991d1e13bca699e8a50e168ae1aff5ad67371341a3dc8d`。

| 權利事件稽核欄位 | 數量 | 說明 |
|---|---:|---|
| 原本因權利對價未知而沒有主標籤的樣本 | 7,823 | `sample_id`、日期、代碼、進出場日、原 `label_status` 均保留。 |
| 樣本－事件配對 | 7,830 | 事件窗口與標籤一致，採 `entry_date < effective_date <= exit_date`。 |
| 不同來源事件 | 513 | TWSE `權`／`權息`、TPEx `除權`／`除權息` 均保留來源 ID 與原始欄位。 |
| 成熟主標籤 | 439,693 | 主資料成員 bytes、label status 分布與目標值均沿用父包。 |

TPEx 命中樣本窗口的原始事件仍能分成 114 個條件候選：44 個有付費認股條件、72 個有無償配股條件，其中 2 個同時具備兩種條件。旁表保留 `raw_fields_json`、`adjustment_factor`、參考價與來源觀測時間；同一事件若有多個來源觀測，另存觀測次數及全部 `available_at` 值。

這項補件**只補事件欄位與標籤稽核脈絡，沒有重算或解鎖任何標籤**。事件落在未來持有窗口，`rights_unknown_sample_events.csv.gz` 是 target-audit-only，不能當模型特徵；7,823 列主標籤仍為空。封包內 metadata、ZIP CRC、父資料／T86 bytes、樣本身份、事件窗口、來源原件、成熟標籤及缺值狀態均由 builder 與獨立讀回核對通過。收據見 `.pytest-owned-temp/baldr-ml-arena-rights-event-context-20261108-01/build_v2_receipt.json`、`independent_readback_v2_receipt.json`。未訓練、未上傳 Colab／Drive、未寫正式資料庫或呼叫 Gemini／AGY。

## 2026-11-08 Top-150 欄位補件與競技場載入包 v5

輸出包為 `output/ml_arena_liquid150_benchmark_identity_colab_dataset_20261108_v5/arena_liquid150_t86_action_context_benchmark_identity_dataset_v5.zip`，大小 51,872,797 bytes，SHA-256：`e9cb89b591f818c2585a5528759ae964e1d4455c7547db69415e10efbe6fd70a`。父 rights-event v2 包 SHA-256：`3f9d9d32d81a5020f90fb23d1d962916df767a904f9f1deb16e1e74a5e72b5e5`。

| 新增或明確化欄位 | 覆蓋 | 說明 |
|---|---:|---|
| TAIEX/TRI benchmark 端點旁表 | 3,133 個交易日，2014-01-02 至 2026-11-06 | 保存 TAIEX 價格指數 OHLC、官方 TRI close 與 `total_return_index_open_proxy`。代理按 `TRI_close × TAIEX_open ÷ TAIEX_close` 計算；沒有官方 TRI 開盤原欄。旁表是 target endpoint context，不是模型特徵。 |
| 當日名稱旁表 | 453,450/453,450 個樣本 | 由本機日線原件依 `(decision_date, symbol)` 對回 `issuer_name_as_observed`；未從名稱推斷 market、issuer episode 或 security type。 |
| 主標籤契約 | 1 個明確主目標欄 | manifest 的 `primary_target.field` 指向 `forward_excess_return_total_return_bp`，並列 bp 單位、`label_status`、`label_available_at`、T+1/T+21 開盤及 T+21 09:05 成熟規則；標籤仍為 gross-only。 |
| 特徵可用時間 | manifest `feature_availability_by_set` 對應全部 6 個 feature sets | 核心 10 欄完整，`core_features_available_at` 對應同日盤後 `decision_at`。月營收公告代理／嚴格組分別使用公告與 available 日期；3 組 T86 旁表使用 `t86_available_session_date`，來源範圍是 TWSE。 |

包內 453,450 列、439,693 筆成熟主標籤、13,757 筆空標籤狀態、T86 與權利事件旁表均沿用父包。獨立讀回比對父包 4 個非 metadata members 全部 SHA、重算 3,133 日 benchmark 開盤代理，並掃描 5,384,328 列日線原件核對全部名稱 join；453,450 個名稱均 match、無 missing／conflict。ZIP CRC、來源 SHA、列數與主標籤數量核對通過。收據：`.pytest-owned-temp/baldr-ml-arena-benchmark-identity-20261108-01/build_v5_final_receipt.json`、`independent_readback_v5_receipt.json`。本包可供第一場**限本機觀測 Top-150、價量／市場特徵、成熟 gross 標籤**的資料載入；沒有訓練或上傳 Colab／Drive，也沒有寫正式資料庫。

## 2026-11-08 TPEx 純無償配股標籤候選附件 v1

在不改動 v5 主包的前提下，新增 target-only 附件：`output/ml_arena_liquid150_rights_revaluation_candidates_20261108_v1/arena_liquid150_rights_pure_bonus_target_candidates_v1.zip`，31,224 bytes，SHA-256：`3714aeb8c24a441a069784e23dbfb84120d20f6806e3a3924e17a59639e1b5ed`。它以 `sample_id` 對應 v5，提供 60 筆嚴格 TPEx 純無償配股樣本候選；其中 57 筆有成熟 bp 標籤，另外 3 筆缺股票開盤端點並保留空值。旁表包含所用個股與 benchmark 開盤端點、因子乘積、事件 ID、主包原狀態及新候選狀態，可單獨核算後與主包合併。

嚴格條件要求原件 `權/息=除權`、無償配股大於 0、現金股利與 `息值` 均明確為 0，所有付費認購／承銷／員工認股／員工紅利轉增資欄位明確為 0，且參考價因子可用並符合「參考價／事件前收盤價」。符合者為 4 個事件、60 個樣本；同時有現金股利的 12 個事件、欄位不明事件及 TWSE 權利事件仍維持未知。公式沿用已驗證的 20-session 標籤實作，不另加權值或息值。100 筆原有公司行動標籤樣本重算零差異；獨立讀回重新計算 57 筆 bp 亦零差異。這仍是受已收集公司行動來源範圍限制的 gross 研究候選，不代表其他未收集公司行動已補齊。收據：`.pytest-owned-temp/baldr-ml-arena-rights-revaluation-20261108-01/output_v2/build_receipt.json`、`independent_readback_receipt.json`。未覆寫 v5、未寫正式資料庫、未訓練或上傳 Colab／Drive。

## 2026-11-08 Top-150 BFI82U 市場法人流向旁表 v1

旁表位於 `output/ml_arena_liquid150_bfi82u_optional_20261108_v1/arena_liquid150_bfi82u_market_features_v1.zip`，SHA-256：`d25f5eb1cb9da9591d4099eed510650992d57f3da154d1ea5d14335938c54f8b`。父資料為 Top-150 v5；旁表以 `decision_date` 對接，涵蓋 3,073 個日期（2014-04-08–2026-11-06），包含 50 個零樣本日期，來源狀態 3,073/3,073 均為 `observed`。

旁表有 23 個市場級金額特徵：7 組市場買進／賣出／淨額（共 21 欄）及外資舊制、外資拆分制各 1 欄 20 日標準化特徵。金額單位為新台幣元；同一日期的數值供該日股票樣本共用，不是個股法人流量。`available_session_date` 對齊 `decision_date`，原始報表日及制度欄保留；制度專屬欄位在另一制度期間留空，沒有補 0。這是選配 feature sidecar，尚未合併進 Top-150 v5 主列；T86 個股股數旁表仍是另一組不同粒度資料。

來源原件涵蓋 3,133/3,133 個 TWSE 報表日。封包中的品質報告列出制度切換造成的欄位缺值與各欄 missing 數；不得把 `foreign_legacy` 與 `foreign_ex_dealer`／`foreign_dealer` 跨制度接成連續序列。受控建置、manifest／SHA／ZIP 與 3,073 日 coverage 讀回通過；未改父包、未寫正式資料庫、未訓練或上傳 Colab／Drive。收據：`.pytest-owned-temp/baldr-arena-bfi82u-top150-20261108-01/output_v1/build_receipt.json`。

## 2026-11-08 全體 observed-symbol 減資標籤候選附件 v2

獨立 target-only 附件位於 `output/ml_arena_observed_population_reduction_target_candidates_20261108_v2/arena_observed_population_reduction_target_candidates_v1.zip`，SHA-256：`285028d89937d8c6845706418351c870cc3cf0fc65baf2b38d0f3bc963312b23`。它只對 v12 的 35 筆 `action_factor_unavailable_in_holding_window` 樣本按 `sample_id` 提供候選結果：31 筆有成熟的整數 bp 超額報酬，4 筆個股開盤端點仍缺而留空。主矩陣標籤與 Top-150 v5 均未改。

附件保留 TWSE `TWTAUU` 4 個事件鍵、9 筆來源修訂列；2408／2014-09-09、2438／2014-11-21、5906／2016-07-14 三個數值共識事件用於候選重算。3536／2015-03-20 因來源列 `除權參考價` 不一致而排除，未推測補值。`label_available_at` 取 `exit_date` 對應 T+21 09:05 與所用因子最早可得時間的較晚值；其中 3 筆因子在出場日 23:59 才可得，成熟時間因此晚於 T+21 開盤。封包讀回後另以 endpoints、factor product、Decimal precision 50 與 `ROUND_HALF_EVEN` 獨立重算 31 筆候選值，全部一致；4 筆端點缺值未填 0。此附件只補上述有限減資事件的標籤候選，不能證明其餘公司行動類型已完整。v1 因成熟時間未取因子來源時鐘，已由 v2 取代；請使用 v2。收據：`.pytest-owned-temp/baldr-arena-reduction-target-candidates-20261108-01/output_v8/build_receipt.json`、`independent_readback_receipt.json`。未改 v12、未寫正式資料庫、未訓練或上傳 Colab／Drive。

## 2026-11-08 Top-150 公司行動標籤隔離包 v3

安全候選包位於 `output/ml_arena_liquid150_action_gap_safe_20261108_v3/arena_liquid150_full_candidate_matrix_v3.zip`，SHA-256：`7ebc850a21e042b6e712e663044ee7f8ed53c21286961458dc2c6b9575ddb684`。矩陣 SHA-256：`8b17a4c998269e3fdfda1c9d4e9b097f12951fec3f6e7b1607657e44a45974c7`。它以 Top-150 v5 為父版，逐列保留原有特徵與時間欄，增加身份候選／公司行動稽核欄；核心特徵串流逐值未變。

| v3 檢查項目 | 結果 |
|---|---:|
| 樣本列／欄數 | 453,450 × 120 |
| 10 個核心特徵 | 453,450 列全完整，與 v5 相同 |
| 標籤成熟列 | 439,608 |
| 公司行動窗口樣本 | 91；其中 85 筆原有成熟標籤已清空並標記 `action_factor_unavailable_in_holding_window`，另 6 筆原本已缺個股開盤端點 |
| 身份候選分類 | 431,896 列為 current-roster listing-date 覆蓋候選；3,361 列決策日早於該 episode 掛牌日；17,175 列僅有終止市場候選、缺掛牌起日；1,018 列沒有精確官方代碼對應 |
| ZIP 與 matrix checksum／CRC | 已讀回核對 |
| 時間欄 | 原樣保留 `decision_at`、`label_available_at`；按兩者作時間切分與成熟篩選即可 |

TWSE 候選來源列出 2014–2026 共 21 個面額變更、ETF 分割／反向分割或待分類事件；Top-150 目標窗口命中其中 6 個事件，涉及 5 個面額變更與 0050 的 2025-06-18 分割。來源的四捨五入參考價不能充當精確股數轉換率，因此 85 筆受影響標籤先隔離，未用參考價比值硬算。v3 目標欄仍含 439,608 筆可用候選值；空目標共 13,842 筆，其中 7,823 權利對價未知、3,150 尚未成熟、2,784 缺個股開盤端點、85 因精確公司行動因子待確認。身份候選欄只作追查線索，不能代替歷史掛牌／終止分母。建置收據：`output/ml_arena_liquid150_action_gap_safe_20261108_v3/build_receipt.json`；受控建置與封裝讀回完成，未訓練、未上傳 Colab／Drive、未寫正式資料庫。

註：身份候選分類不是歷史市場身份判定；2014–2023 完整掛牌／下市櫃名錄、轉板與代碼重用沿革仍待補。公司行動因子確認後，v3 的 85 筆隔離列可獨立重算，不需重建核心特徵。

## 2026-11-08 Top-150 公司行動標籤重算包 v4（v5 的父版）

v4 位於 `output/ml_arena_liquid150_action_resolved_20261108_v4/arena_liquid150_full_candidate_matrix_v4.zip`，SHA-256：`19593023b1371676968bebc1db411c323cd29022bc0d859b1fff10b85b9981fa`；矩陣 SHA-256：`a9aa06fd4d0934d344405e9b0c916c507e6b38274d90a74edfd402a741d22d67`。它以 v3 為父版，保留 453,450 × 120 矩陣與核心 10 特徵值串流，只重算目標欄並附上事件因子與逐列重算稽核。

官方 TWSE 事件資料與公式支持 6 個精確價格尺度因子：0050 4:1 分割、2327 4:1、4763 10:1、6415 4:1、6531 2:1、6919 10:1 面額變更。85 筆原先隔離且端點齊全的成熟目標已用原始開盤價及精確比例重算；主標籤可用列增至 439,693。另 6 列的個股開盤端點仍缺，維持 missing。4763／2025-07-15 的既有除權息因子到 23:59:59 才 available，因此 2025-06-16 決策列的 `label_available_at` 延至該時刻；其他標籤維持至少 T+21 09:05 的成熟時間。

因子旁表屬 target provenance，不能作模型特徵。TWSE 五筆普通股歷史因子原件只含事件日，沒有首次公告時鐘；v4 保留這個來源限制，不以擷取日假冒公告時間。v4 是研究候選資料，不宣稱完整公司行動、歷史可交易母體或正式資料資格；TAIEX TRI 開盤仍為 proxy，權利對價未知、未成熟尾端、其他端點缺值、交易成本及日級可成交狀態仍各自保留。ZIP CRC、85 列逐值重算、核心特徵串流及非目標欄串流讀回均通過；未寫正式資料庫、未訓練、未上傳 Colab／Drive。

## 2026-11-08 Top-150 TPEx 純無償配股併入包 v5（目前載入候選）

目前候選包位於 `output/ml_arena_liquid150_rights_resolved_20261108_v5_final/arena_liquid150_full_candidate_matrix_v5.zip`，SHA-256：`1ffd1df40d87cd5a4d0e850957fe7447a870dcfde668b2813187aee6b0073247`；矩陣 SHA-256：`1b59870db05a6a38cd851150174624c8478bf491de868acf08278ee0554279b9`。它以公司行動重算 v4 為父包，保留 453,450 × 120 矩陣、全部 10 個核心特徵，將嚴格符合條件的 TPEx 純無償配股目標併入主標籤。

從 7,823 筆原權利對價未知樣本中，4 個 TPEx `除權` 事件的原始欄明列無償配股大於 0，現金股利、息值、付費認購、承銷及員工認購／轉增資條件為 0。60 筆候選中 57 筆有成熟目標，逐筆以原始開盤端點、事件因子與 TRI 開盤代理重算後併入主目標；其餘 3 筆缺個股開盤，改列 missing。成熟標籤增至 439,750，權利對價未知降至 7,763，缺個股開盤增至 2,787，未成熟尾端仍為 3,150。

57 筆候選沿用 sidecar 的 T+21 09:05 `label_available_at`；來源擷取時間沒有被當成歷史公告時間。主標籤欄可直接供 Arena 載入；`scoped_action_candidate_*` 與新附的 `target_audit/tpex_pure_bonus_target_merge_v1.csv.gz` 只供目標來源核對，不能作特徵或樣本篩選。其餘 TWSE／TPEx 權利事件仍未解鎖。ZIP CRC、矩陣／旁表雜湊、57 筆重算、狀態數、核心特徵與非目標串流讀回通過；沒有寫正式資料庫、訓練或上傳 Colab／Drive。

## 競技場欄位缺口（截至 2026-11-08）

以下按**欄位族／資料域**列缺口；單一股票偶發缺值仍由樣本狀態欄處理，不與結構欄位缺失混為一談。

| 欄位族 | 現有資料 | 尚缺的欄位／範圍 | 對第一場的影響 |
|---|---|---|---|
| 核心價量與市場特徵 | Top-150 v5 的 453,450 列 10 個核心特徵均完整；439,750 列有成熟 gross 標籤。 | 50 個決策日沒有合格 Top-150 樣本；全體觀測母體仍非官方歷史市場名錄。 | 核心價量基線可載入；50 日須保留為無樣本日期。 |
| 月營收 | 公告日代理與嚴格 `available_date` 兩口徑分欄；Top-150 分別有 82,373、440,482 個缺值。 | 全體來源有 719 列缺 `announced_date`；歷史修訂版本仍有限。 | 選配敏感度特徵；不要求核心模型使用。 |
| T86 個股法人 | 3,133 個 TWSE 報表日、2,862,799 筆來源面板列；Top-150 旁表 v1 有 358,267 筆精確合併。 | 95,183 筆 Top-150 樣本沒有 T86 對應列；TPEx 法人流量與 Top-150 市場身份欄缺。 | 可做 TWSE 限定的選配分支；缺列維持 missing。 |
| BFI82U 市場法人 | 選配旁表有 3,073 個決策日、23 個市場級金額特徵；3,073 日來源狀態均為 `observed`。 | 尚未合併進 Top-150 主列；外資舊制／拆分制特徵只在各自制度期間有值，不是個股欄位。 | 可作日期層級市場特徵或市場制度分組；不補 T86 個股籌碼，也不要求核心價量組使用。 |
| 公司行動與還原報酬 | 已有 19,407 列除權息／減資來源；Top-150 v5 已將 85 筆 TWSE 分割／面額目標及 57 筆嚴格 TPEx 純無償配股目標併入，3 筆純配股候選缺端點維持 missing；全體 v12 減資 target-only 附件另有 31 筆成熟候選。 | 7,763 筆權利對價未知、其他 TPEx／TWSE 權利及其他公司行動仍未完整分類；仍有 2,787 筆個股開盤端點缺值。 | v5 的 439,750 筆成熟主標籤可供限範圍價量資料載入；未覆蓋事件窗口維持各自 missing／排除狀態。 |
| 基準端點 | v5 旁表有官方 TRI 日收盤、TAIEX OHLC 與 3,133 日開盤代理。 | 沒有官方 TRI 09:05 開盤原欄／觀測值。 | 已足以支援第一場 gross 基線；結果仍需標示 benchmark open 是 proxy。 |
| 標的身份與種類 | v5 名稱旁表 453,450/453,450 對到當日名稱。 | 缺 `market/venue`、`issuer_episode_id`、`security_type` 及市場有效起訖日；`0050` ETF 在 Top-150，不能把這包稱為純普通股名單。2014–2023 歷史掛牌／終止／轉板／代碼重用欄位未備齊。 | 可先做本機觀測代碼的價量實驗；市場／普通股限定與全市場無存活者偏差樣本仍未閉環。 |
| 逐日交易狀態 | 價格列與成交金額可供流動性排序。 | 缺停牌／復牌、漲跌停鎖死、日內不可成交與委託可成交欄位；2024-Q2–2026-Q3 季度名錄只是候選身份，不是日級交易狀態。 | 毛報酬標籤不等於可實際成交的績效。 |
| 成本與淨績效 | 只有 gross 報酬及 `cost_policy_status`／`execution_feasibility_status`。 | 手續費、交易稅、滑價、最低費與實際成交限制尚無版本化欄位。 | 可比較 gross 預測；淨報酬與可成交績效仍未知。 |
| 季報基本面 | 2014-Q2–2024-Q1 原始項目 1,645,555 列。 | 全數缺 `announced_date`，尚未建立逐值版本／公告事件特徵。 | 第一場先排除季報欄位。 |

### Top-150 逐欄覆蓋數

下表以 v5 的 **453,450 個 sample rows** 為分母；BFI82U 是日期級 sidecar，分母為 **3,073 個 coverage dates**。這是欄位值覆蓋統計，非股票數統計。

| 欄位／欄位組 | 有值 | 缺值 | 對第一場的判斷 |
|---|---:|---:|---|
| 10 個核心欄：`momentum20_adjusted_close_bp`、`volatility20_adjusted_close_bp`、`volume_change20_bp`、`turnover_amount_change20_bp`、`market_breadth_60ma_bp`、`taiex_price_return20_bp`、`taiex_realized_volatility20_bp`、`taiex_price_return60_bp`、`volume_average20_shares`、`turnover_amount_average20_twd` | 453,450 列全欄完整 | 0 | 可直接作價量／大盤基線輸入。 |
| `monthly_revenue_yoy_bp_announcement_date_proxy` | 371,077 | 82,373 | 選配；announcement-date proxy 覆蓋約 81.8%。 |
| `monthly_revenue_yoy_bp`（嚴格 available-date） | 12,968 | 440,482 | 選配；目前覆蓋約 2.9%，不適合當核心要求。 |
| T86 `t86_observation_status=observed` | 358,267 | 95,183 無對應 | 只含 TWSE；未匹配列維持 missing，不能補 0。 |
| T86 外資舊制 `foreign_legacy_{buy,sell,net}_shares_lag1` | — | 每欄 344,950 | 舊制只在自身來源制度期有值。 |
| T86 新制 `foreign_ex_dealer_*`、`foreign_dealer_*` 三項買／賣／淨股數 | — | 每欄 203,683 | 新制只在自身來源制度期有值。 |
| T86 自營商自行／避險 6 個買／賣／淨股數欄 | — | 每欄 115,598 | 來源欄缺值保留；非零值不等於可成交證據。 |
| T86 投信 3 欄、自營商合計淨額、三大法人合計淨額 | — | 每欄 95,183 | 與無 T86 對應列數一致；缺值不代表零。 |
| BFI82U 投信與市場總額 6 個買／賣／淨額欄 | 每欄 3,073 日 | 0 | 日期級市場金額欄完整。 |
| BFI82U 自營商自行／避險 6 個金額欄 | — | 每欄 165 日 | 少數報表日期的原欄缺值保留。 |
| BFI82U `market_foreign_legacy_*` 3 欄及舊制 20 日 z 欄 | — | 每欄 2,160 日 | 2,160 日為新制期間，屬制度欄位分界。 |
| BFI82U `market_foreign_ex_dealer_*`、`market_foreign_dealer_*` 共 6 欄 | — | 每欄 913 日 | 913 日為舊制期間，屬制度欄位分界。 |
| BFI82U 新制 `market_foreign_ex_dealer_net_amount_20d_z_milli_lag1` | — | 932 日 | 913 日舊制，加上新制起始期尚未累滿 20 日的缺值。 |
| v5 primary target `forward_excess_return_total_return_bp` | 439,750 成熟列 | 13,700 空目標列 | 空值分為權利對價未知 7,763、標籤尾端未成熟 3,150、缺個股開盤端點 2,787；85 筆 TWSE 行動與 57 筆嚴格 TPEx 純無償配股標籤已併入。 |

全體觀測 v12 另有 35 列減資因子缺值狀態；target-only v2 附件提供 31 筆成熟候選及 4 筆缺開盤端點列，這 35 列不在 Top-150 v5。Top-150 中已將 57 筆 TPEx 嚴格純無償配股候選併入 v5 主目標；其餘 7,763 筆權利對價未知樣本沒有足夠欄位在不採額外認購／現金流假設下形成同一總報酬標籤。

### 第一場可使用與非阻塞欄位

**資料可載入一場範圍受限的價量 Arena 實驗**：使用 v5 包的 `feature_id_sets.core_price_volume_market_context` 10 個完整特徵，主目標依 `primary_target.field` 選取，並保留 `decision_at`、`label_available_at` 與 `label_status`。453,450 列中有 439,750 筆成熟主目標；權利對價未知 7,763、尚未成熟 3,150、缺個股端點 2,787 列各自標示。可直接用 `decision_at` 與 `label_available_at` 做日期切分及標籤成熟篩選。另有 3,073 日 BFI82U 市場級旁表及 31 筆全體觀測代號減資標籤候選可作選配資料；它們仍不改動 v5 主包。3,073 個有行情日期中有 50 日當日沒有合格 Top-150 樣本，保留為空截面日。此包仍是 Top-150 本機觀測母體、gross-only 候選；不代表完整歷史市場名錄、全公司行動覆蓋或實際可成交績效。

月營收、T86、季報與三大法人不是第一場價量主組的必要欄位。月營收兩組仍可作獨立敏感度組；T86 僅 TWSE 且 95,183 列無匹配；季報公告日期不足。缺交易成本與日級交易狀態會限制「淨績效／實際可成交」結論，但不阻止先比較 gross 目標上的模型候選。`market/venue`、`security_type`、issuer episode 及歷史掛牌區間則限制把結果外推成全市場或純普通股研究。

本包每列已有決策時間與標籤成熟時間，可直接依 `decision_at` 和 `label_available_at` 組時間切分與 maturity 篩選；這些欄位不會補出缺少的市場身份、交易狀態或交易成本欄。

### 權利事件的可拆分範圍

原 benchmark-identity Top-150 v5 父包有 7,823 個 rights-unknown 樣本列，對應 7,830 組樣本－事件配對。嚴格解鎖四個 TPEx 純無償配股事件後，現行 action-resolved v5 剩 7,763 個未解鎖樣本列；事件分組為 TWSE `權` 2,310 組／148 個事件、TWSE `權息` 3,957／251、TPEx `除權` 637／43、TPEx `除權息` 866／67，合計 7,770 組／509 個事件。逐列事件原件已存於 rights-event v2 稽核旁表。

TPEx 命中 Top-150 標籤窗口的 114 個事件原件都保存 `權值`、`息值`、`權值+息值`、現金股利、每仟股無償配股、現金增資股數、原股東認購股數及認購價等欄位。逐欄檢查後，4 個事件／60 筆樣本符合「除權、無償配股大於 0、無現金股利或息值、所有認購／承銷／員工增資條件明確為 0、factor 可用且比率吻合」；回接日線與 benchmark 後，57 筆成熟標籤已併入 action-resolved v5 主目標，3 筆缺個股開盤端點改列 missing。此子集使用官方參考價因子乘積，不另外加權值或息值。其餘 110 個 TPEx 事件以及全部 TWSE 權利事件仍未解鎖；TWSE 原件沒有同等的分項認股／配股欄位。來源 sidecar 的擷取時間為 2026-11-08，並非歷史公告時間；57 筆標籤沿用 T+21 09:05 成熟時間。

### 缺個股開盤端點的本機可補性

對 v4 中原有 2,784 筆 `missing_stock_open_endpoint` 樣本，已按專案 `_market_decimal` 解析規則將 entry／exit 日期與 5,384,328 列 `daily_prices_raw.csv.gz` 原件比對。5,053 個 symbol-date 端點鍵中，2,228 個在原件完全沒有列；有列的鍵中有 73 個開盤值為 `--`、10 個為空。逐樣本分布為 1,785 筆缺／無效出場端點、992 筆缺／無效進場端點、7 筆兩端都缺／無效；**沒有一筆同時有兩端可解析的正開盤價**。v1、v2 原始包結果相同，因此沒有可只靠現有本機行情原件直接重算的缺價子集。v5 新增重新分類的 3 筆純配股缺端點後，缺個股開盤總數為 2,787；其餘須等新增價格資料來源才能補。

## 下一批資料整備順序

1. 繼續分解剩餘 7,763 筆 rights-unknown 樣本：現有 TWSE 399 個事件／6,267 組配對缺少可拆分的認購／配股口徑；TPEx 110 個事件／1,503 組配對未通過純配股嚴格條件。只在原件足以確定現金流與股數時增加候選標籤，其餘保留 missing/excluded。
2. 目前 2,787 筆個股開盤缺值在既有本機原件中沒有可直接重算的樣本；若要降低這項缺口，需新增相符日期的個股開盤來源。另補市場／代碼／掛牌 episode、2014–2023 終止與市場轉換欄位，讓標的身份連續可追蹤。
3. 補逐日可成交狀態、歷史手續費／交易稅／最低費與滑價情境，讓 gross target 能比較 net target；季報公告欄位、TDCC、券商分點與估值按實際資料覆蓋度排為選配特徵。核心價量組目前可載入，這些欄位決定後續可否延伸到全市場身份與淨績效問題。

## v9 固定 17 檔包：特徵與時間欄位

每列 `decision_at` 為決策日 17:00（台北），股價與大盤特徵截至當日收盤。預設的「價量＋市場環境」特徵共 8 欄：

1. `momentum20_adjusted_close_bp`：20 個交易日公司行動參考價因子調整收盤動能，整數 bp。
2. `volatility20_adjusted_close_bp`：20 個調整日報酬的母體標準差，整數 bp。
3. `turnover_amount_change20_bp`：當日成交金額相對前 20 個交易日平均成交金額的變化，整數 bp。
4. `market_breadth_60ma_bp`：本機日線中具連續 60 個交易日有效收盤價的股票，當日收盤高於自身 60MA 的比例，整數 bp；另附分子、分母。
5. `taiex_price_return20_bp`：TAIEX 價格指數 20 日報酬，整數 bp。
6. `taiex_realized_volatility20_bp`：TAIEX 最近 20 個日報酬的母體標準差，整數 bp。
7. `taiex_price_return60_bp`：TAIEX 價格指數 60 日報酬，整數 bp，可供多／平／空市場切片。
8. `turnover_amount_average20_twd`：決策日前 20 日平均成交金額，整數新台幣。

可選第 9 欄 `monthly_revenue_yoy_bp_announcement_date_proxy` 是公告日嚴格早於決策時點的最新 observed 月營收年增率，整數 bp。manifest 的 `feature_id_sets` 區分純價量、價量＋大盤、公告日月營收及嚴格 `available_date` 口徑。

`monthly_revenue_yoy_bp` 是 `available_date` 也早於決策日的嚴格欄位，保留為另一組特徵。通用 `monthly_revenue_*` 日期欄對應公告日 feature；`monthly_revenue_available_by_decision` 只表示公告日版本有值，不表示 `available_date` 已通過截斷。嚴格版本加上 `monthly_revenue_strict_*` 前綴。manifest 的 `feature_id_sets` 列出價量、公告日月營收與嚴格月營收三組特徵。

公告日截斷版有 45,542 個非空歷史樣本值，其中 43,440 列同時具備價量特徵與成熟標籤。嚴格雙日期截斷保留 1,241 個非空特徵值、1,221 個合格樣本；本機 2,407 筆歷史列的 `available_date` 集中為 2026-06-18，因此嚴格版樣本較小。來源沒有完整保存歷史修訂快照，兩種口徑可用於分開比較。

## v9 固定 17 檔包：標籤契約

標籤由 T+1 開盤進場、T+21 開盤出場，兩者相隔 20 個 TAIEX 交易日。個股端以公司行動官方參考價因子調整；標籤值為整數 bp，未取整報酬率相減後採 `ROUND_HALF_EVEN`。`label_available_at` 設為 T+21 09:05（台北）。時間切分時訓練列同時滿足 `decision_at < test_start` 與 `label_available_at < test_start`；這些日期直接保存在資料列與 manifest，不需要另行取得外部 PIT 收件證明。

主標籤 `forward_excess_return_total_return_bp` 使用 TAIEX 總報酬指數作基準。TWSE MFI94U 月歷史端點提供每日總報酬指數收盤，不提供開盤值；本資料包按月收集 155 次回應，取得 3,133 個交易日的收盤值，原回應及標準化 CSV 均放在 ZIP 中。當日總報酬指數開盤代理按下式推導：

```text
TRI_open_proxy = TRI_close × TAIEX_price_open / TAIEX_price_close
```

TWSE 方法說明價格指數與總報酬指數使用同一日成分市值、除以當日基值；總報酬指數的基值另納入股利調整。因日內基值固定，兩指數比值可由當日開收盤比例換算。公式依據見 [TWSE 指數編製方法](https://twse-regulation.twse.com.tw/ENG/EN/law/DAT0201_print.aspx?FLCODE=FL047579)；日收盤來源為 [TWSE MFI94U](https://www.twse.com.tw/indicesReport/MFI94U)。本機 TAIEX OHLC 曾以 TWSE 月歷史表核對 2014-01-02 與 2026-11-06 兩日的開收盤值。

這是**公式推導的開盤代理**，不是 TWSE 個別提供的開盤欄；官方 TRI 收盤值只報到小數二位，代理開盤會承受該精度誤差。資料列以 `benchmark_total_return_open_proxy_entry/exit` 保存標籤端點代理值，manifest 將其列為 target-only 欄位。`forward_excess_return_bp` 則仍是相同持有窗、以 TAIEX 價格指數開盤計算的對照標籤。

資料另提供兩個研究風險目標：

- `forward_stock_worst_low_return20_bp`：T+1 開盤至 T+20 最低價的個股毛報酬；`forward_stock_drop_gt1500bp20d` 僅在取整後嚴格低於 -1,500 bp 時為 true。
- `forward_market_worst_low_return20_bp`：同區間 TAIEX 價格指數最低點報酬；`forward_market_drop_gt800bp20d` 僅在取整後嚴格低於 -800 bp 時為 true。

兩個風險目標的共同成熟時間保守設為 T+21 09:05。所有成本／淨報酬欄維持空值，`execution_feasibility_status` 為 unknown；沒有用 0 代替未知成本或成交狀態。15 個公司行動事件的來源未提供權利現金對價，相關特徵窗口／標籤留空；TPEx 公司行動因子不在這份 TWSE 子群資料包中。

## v9 固定 17 檔包：第一階段可用範圍與尚缺資料欄位

**v9 已能支援限定範圍的離線研究候選載入**：17 檔研究群可用價量＋TAIEX 市場環境作基線，再將月營收、T86 個股法人或 BFI82U 市場法人作獨立比較組。主標籤可選 `forward_excess_return_total_return_bp`。ZIP 附逐日 TAIEX OHLC、研究群原始 OHLC／成交金額、公司行動因子、月營收列、TRI 收盤與法人來源 sidecar，可離線重算或核對主要特徵和結果。這是固定子群上的研究候選，不是全規格競技場或全市場實驗。

| 資料域 | v9 狀態 | 對第一輪的影響 |
|---|---|---|
| 個股價量與 20 日公司行動調整報酬 | 已有；17 檔，個別缺列保留 missing | 可使用 47,561 筆候選列 |
| TAIEX 20 日報酬、20 日波動、60 日趨勢 | 已有且逐列公式 QA 通過 | 可建立外部市場切片；維持研究候選 |
| 60MA 市場寬度 | 已有；分子／分母同行保存 | 可用本機觀測母體代理，不能代表完整歷史市場 |
| 月營收 | 已有公告日代理與較嚴格 `available_date` 版本 | 公告日組 43,440 列；嚴格組 1,221 列 |
| 個股下檔與市場回撤目標 | 已有 T+1 至 T+20 最低價目標，成熟時間 T+21 09:05 | 可研究 W3 風險分類的標籤端；不表示交易可成交 |
| 個股 T86 法人流向 | 3,133 個交易日原件完整；49,776/49,802 股票日期有報表列，26 列缺列保留 missing；買賣欄位單位為股數 | 可比較三大法人核心、外資舊制與外資拆分制特徵；來源未報證券不能當成零 |
| BFI82U 市場級法人金額 | 3,133 個來源交易日完整，3,045 個決策日旁表已觀測；單位為新台幣元 | 可作 W1 市場 regime 分組或逐股市場環境特徵；應使用旁表的一列／決策日資料，不得當成個股流向 |
| 歷史市值 | 本機資料庫沒有可用歷史序列 | W5 不能做市值分組；流動性與歷史波動分組欄已有，可分開做對照 |
| 交易成本、滑價、漲跌停／成交限制 | 未提供可按日期套用的完整欄位 | 淨報酬與成交可行性維持 null／unknown；本輪只看毛報酬 |
| 逐日全市場歷史 universe | 本包固定 17 檔 | 不可解讀為全市場排名或全市場策略結果 |

資料包共有 49,802 列，其中 49,257 列具成熟的總報酬指數開盤代理主標籤；47,561 列符合價量＋市場環境候選。v8 個股法人核心候選為 47,555 列，外資舊制候選 14,036 列、2017-12-18 起拆分制候選 33,087 列。v9 市場級 BFI82U 外資舊制候選 14,126 列、拆分制候選 33,125 列；兩組取決於不同制度期間，不能跨制度拼成連續序列。另有 300 列因權利現金對價未知而無標籤、245 列缺標籤端點開盤價；研究群日線含 1 個空值及 7 個 `--` 佔位列。以上逐列缺值已保留，沒有補 0。

## v9 固定 17 檔包：Colab 載入

ZIP 手動放入 Colab 後可直接載入：

```python
import pandas as pd

df = pd.read_csv("arena_dataset.csv.gz")
price_volume = df[
    df["candidate_for_total_return_price_volume_market_context_arena"]
    & df["forward_excess_return_total_return_bp"].notna()
].copy()
features = manifest["feature_id_sets"]["price_volume_market_context"]
X = price_volume[features]
y = price_volume["forward_excess_return_total_return_bp"]
```

含公告日月營收可用 `candidate_for_total_return_revenue_market_context_arena`，特徵集選 `revenue_market_context_announcement_date_proxy`；嚴格 `available_date` 版本可用 `candidate_for_total_return_revenue_strict_market_context_arena` 及 `revenue_market_context_strict_available_date`。特徵欄依 manifest 的 `feature_id_sets` 選取；`target_only_column_ids` 與 `candidate_selection_only_column_ids` 是標籤及篩選欄，不能當模型特徵。缺值載入後仍是缺值，不要轉成 0。

T86 個股法人比較組可依 manifest 選 `price_volume_market_context_institutional_core_lag1`、`price_volume_market_context_foreign_legacy_lag1` 或 `price_volume_market_context_foreign_split_lag1`，並使用對應的 `candidate_for_total_return_price_volume_market_context_*_arena` 候選旗標。BFI82U 市場級外資比較組使用 `price_volume_market_context_bfi82u_foreign_legacy_lag1` 或 `price_volume_market_context_bfi82u_foreign_split_lag1` 及對應候選旗標。`w1_market_regime_foreign_legacy`／`w1_market_regime_foreign_split` 是每日市場旁表特徵，需以一列一決策日進行 regime 工作流，再依日期連接股票結果；不要在每檔股票的重複列上重複擬合 W1。舊制與拆分制特徵分開比較，不能把不同欄位當同一連續量尺。

本輪完成資料整備與逐列封裝 QA；沒有訓練模型、上傳 Colab／Drive、呼叫 Gemini 或 AGY，也沒有寫入正式資料庫。此 package 供離線探索，不等於 Arena 規格的來源／成交資格或全市場 Gate 通過。
