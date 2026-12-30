# 長歷史 ML 競技場研究候選資料包

> **後續執行現況（2026-11-15 核對）**：本文按資料包建立時間保存「當次未訓練／未上傳」的歷史敘述。後續 E0–E3 v5／v7、P1 routing 與 cadence 已產生 Colab 探索報告；不同包的 v7 不是同一檔。結果仍為 not-PIT、正式標籤合格列 0、holdout unavailable、淨績效 unknown，詳[執行紀錄對照](../06_qa/ML_ARENA_RUN_EVIDENCE_RECONCILIATION_20261115.md)。工作樹 runner 已提供真實資料探索模式；本文舊版 synthetic-only 狀態只適用原記錄時點。資料補入正式庫不會改變既有固定包。

> 狀態：全體本機 observed-symbol 特徵／標籤矩陣為 v12；Top-150 直接載入候選最新版本為 v8。v12 涵蓋 2,218 個本機觀測代號、5,293,734 列樣本，其中 2,215 個代號有矩陣列；價量＋市場寬度候選 4,379,192 列。v7 父包與 v3–v6 歷史版本均保留。v8 只把 105 筆通過端點／行動因子條件的候選標籤補入；它不是全公司行動覆蓋或歷史全市場可交易母體。

## 目前產物

最新全體範圍版本為 v12，位於 ignored 的 `output/ml_arena_observed_population_20261108_v12/`；Top-150 直接載入候選為 v8，位於 `output/ml_arena_liquid150_open_recovered_20261109_v8/`；v7 不可變父包位於 `output/ml_arena_liquid150_documented_tpex_cash_bonus_20261108_v7/`；固定 17 檔版本為 v9，位於 `output/ml_arena_historical_research_20261107_v9/package/`。v9 ZIP `arena_dataset_colab_research.zip` 的 SHA-256 為 `b47a24353ad619480749222d6f45881bc1ce50b7bf12cf43cc0535387c0b0e39`。v9 封裝含個股 T86 與每日 BFI82U 市場流向；v12 以 v2 原始輸入、TWSE／TPEx 公司行動候選及 TAIEX／TRI 來源建立全體觀測代號價量／市場／月營收矩陣。版本與原始來源包分開保留，方便逐版比較。

Top-150 v8 為 453,450 × 120 完整矩陣及 453,450 × 53 精簡矩陣，10 個核心特徵全數完整，439,927 筆成熟 gross 標籤。它以 v7 為不可變父包，從官方端點回查中找回 2,116 筆雙端開盤；其中 104 筆有一個已捕獲且無歧義的公司行動因子，另 1 筆 6472 樣本沿用 v7 已完成的發行人文件補證，共新增 105 筆成熟候選標籤。v8 仍有 7,690 筆權利對價未知、2,683 筆缺標籤、3,150 筆未成熟；2,008 筆雖有雙端開盤，但因列出的因子來源沒有匹配事件，不推定因子為 1。核心特徵與全部非目標欄位串流與 v7 相同；標籤成熟仍用 T+21 09:05，不用來源擷取時間替代。ZIP SHA-256 為 `f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103`。另有獨立 BFI82U 市場流向旁表及全體 observed-symbol 減資 target-only 候選附件。

資料由 17 檔 TWSE 研究子群組成，不是歷史指數成分或完整上市櫃母體。共有 **49,802 列、3,045 個決策日**，決策日期為 **2014-04-08 至 2026-10-05**；TAIEX 價格指數與總報酬指數日資料涵蓋 2014-01-02 至 2026-11-06，共 3,133 個交易日。輸出列只包含該日存在於本機 `daily_prices` 的研究群股票。

v8 T86 收集涵蓋 2014-01-02 至 2026-11-06 的 3,133/3,133 個 TWSE 交易日；49,802 個股票日期中 49,776 列有來源證券資料，26 列標為 `security_not_reported` 並保留缺值。v8 ZIP SHA-256：`157d8dea11fc4c8d0c1ecb70d39abcdf28993fcb45f2860911e744956a85c98d`。v9 BFI82U 同樣涵蓋 3,133/3,133 個來源交易日，並為 3,045 個決策日建立已觀測的市場級旁表。逐列與封裝核對收據位於 `.pytest-owned-temp/baldr-ml-arena-real-data-prep-20261108-09/v9_qa.log`。

2026-11-11 本輪最新整合產出（不覆寫既有 `v8`、`E0–E3 v4`、`v4`/`4743 v2`/`v5` 等不可變基線）：
- **統一 scoped label candidate 旁表 v6**：`output/arena_rights_label_candidates_20261111_v6.zip`（`711,868` bytes，SHA-256 `899762d79ce7850ec979b70cb157584dcd8132ca41f69e07746fec4a2024b01a`），繼承 `v5` `1,988` 列並淨新增 `3,952` 列精確核對樣本，共 **`5,940` 列**唯一 `sample_id`；於原 7,690 權利未知母體中解決 `5,937` 列、維持阻塞 `1,753` 列，另補回 Bucket 9 TPEx `3260/4123/5263` 缺開盤之 `3` 列，正式 `label-eligible` 增量維持 **0**。
- **交付物 A — E0–E3 R-lane 本機探索輸入包 v5 (`exploratory / not PIT`)**：`output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip`（`52,403,419` bytes，SHA-256 `69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74`），載入 `E0–E3 v4` 固定 `30` 特徵（`453,450` 列／`3,023` 決策日／`1,126` 標的，特徵逐位元不變、0 缺值、0 audit 欄混入）並依 `sample_id` 併入 `v6` 旁表：**`feature_candidate = 453,450`、`scoped_label_candidate = 445,867`、`unresolved_sample = 7,583`、正式 `label-eligible = 0`**；維持 `2025 = development_only` 與 `holdout = unavailable`。
- **交付物 B — 來源與缺口證據包 v1**：`output/arena_e0_e3_source_and_gap_evidence_20261111_v1.zip`（`37,250,244` bytes，SHA-256 `f15ce9a94928a900961e21df59946521a357407c9e8b9364ece6e428aa58bd20`），保存全數 `1,247` 份官方 TWSE／TPEx／MOPS 原始 HTTP 回應、逐事件 (520 列) 與逐鍵開盤端點 (83 查詢鍵) 處置表、Bucket 7/8/9 清單與獨立讀回收據；詳見[本輪首輪全量資料整備章節](#2026-11-11-e0e3-首輪全量來源查核候選旁表-v6輸入包-v5交付物-a與證據包交付物-b)。

（歷史里程碑保留：先前的 `v5` 候選旁表 `output/arena_rights_label_candidates_20261111_v5.zip`［SHA-256 `ef01c42fac24784641c47b7280ac64c74a824bada53561999465353633399a8c`，1,988 列／131 事件］、TWSE TWT49U 144 事件條款稽核包 `arena_twse_twt49u_quan_144_terms_audit_20261111_v1.zip`［SHA-256 `5576fc9969b5186b845e08fc911cef2f99871e2d0211fe2e124700dd730b6eb0`］及跨粒度狀態重整 `arena_rights_and_open_status_reconciliation_20261111_v1.zip`［SHA-256 `b0c52c0280c207ea0d163de077f5aa36fbae04451795f8dac9d1f8f6784dc52d`］均完整保留未改。）

## 2026-11-08 全體本機觀測來源輸入包 v2

封裝位於 ignored `output/ml_arena_observed_population_inputs_20261108_v2/`，ZIP 為 `arena_observed_population_inputs.zip`，SHA-256：`6b693375af8d922f433d72d5704234b143e799ed726555b91b0b4fc0af534666`，大小約 356 MB。該資料夾另有 manifest、README 與品質報告。v1 原件保留；v2 修正來源代碼鍵的統計名稱，避免把每個來源表的原始 key count 都說成股票檔數。

| 來源資料 | 列數與範圍 | 已保存欄位／覆蓋狀態 |
|---|---|---|
| `daily_prices` | 5,384,328 列、2,218 個本機觀測代號；2014-01-02–2026-11-06 | 原始 OHLCV、成交額與價差；不含 DB 預算技術指標。開高低收各有 1,916 個 SQL NULL，另各有 15,445 個空白／`--` 佔位值。 |
| TAIEX `market_indices` | 3,133 日；2014-01-02–2026-11-06 | OHLC／成交量可用；`漲跌點數` 與 `漲跌百分比` 欄全數 NULL。 |
| 月營收 | 251,949 列、1,867 個來源鍵；2014-04–2026-09 | 保留 `announced_date`、`available_date`、source version、quality；719 列缺 `announced_date`。 |
| 季報／基本面項目 | 1,703,143 列；2014-Q2–2026-Q2 | 舊資料 1,645,555 列仍缺 `announced_date` 且為 degraded；另有 2330／2026-Q2 的 166 列及 Round6 57,422 列 PDF-bound `observed` 項目，其中最新統計含 344 列英文附件代碼／金額 alias、37 列 aggregate 與 2 列缺碼 direct 唯一裁決；其他來源分類、basis、PDF SHA、T57 listing SHA 與可得日見具名 QA。不推定為歷史 T164 PIT，亦尚未併入 arena 矩陣。 |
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

**仍缺的資料欄位／範圍**：公司行動目前僅涵蓋 manifest 列出的除權息與減資結果；股票分割／反向分割及面額變更未納入，因此標籤仍屬事件來源範圍受限的候選。交易成本、滑價、停牌／漲跌停成交可行性欄位未建。舊歷史季報列仍缺公告時間；2330／2026-Q2 的 166 筆及 Round6 的 57,422 筆 PDF-bound 正式項目尚未併入或驗證這份矩陣，不能視為既有 arena 特徵已補齊。Round6 另有 2,092 列 canonical direct／sign-difference 列項因代碼或精確映射不足而隔離（1,859 direct、233 sign-difference），另有 802 列符號差異替代 basis 未選；另有 1,086 列 alias 隔離、4,874 列 canonical aggregate 隔離；zero_vs_dash 與 unprinted/note-only 列項也仍待逐類處理；2,716 列 alias 已依官方 PDF 科目代碼／列項金額證據回填。個股法人長歷史目前只有 T86 原件 sidecar，既有來源只有近期 10 個交易日且缺 `available_date`。月營收 719 列缺公告日，嚴格 available-date 口徑可用列數較少。歷史上市櫃存活／下市母體也未由本機 2,218 個代號代替。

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
- T86 長歷史原件已隨 ZIP 封存，但還沒有併入逐股矩陣特徵；舊季報原件的 1,645,555 列（2014-Q2–2024-Q1）均缺公告日。另有 2330／2026-Q2 的 166 筆及 Round6 的 57,422 筆 T57 PDF-bound 項目已進正式基本面表，但沒有加入本 v12 矩陣或驗證為 arena 特徵；Round6 另有 1,859 列 direct 項目缺穩定代碼映射或 PDF 逐列證據待核。融資融券只有近期 10 日且多個欄位為 NULL；TDCC 為 degraded 單日；分點資料缺可用來源時鐘且數值有大量 NULL；估值只有零星期間。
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

註：身份候選分類不是歷史市場身份判定。2014–2026 年官方終止事件原件已另行保存，含 2014–2023 年 179 筆事件；但它只有終止事件，沒有完整掛牌起始、轉板、重新掛牌、代碼重用與證券種類 episode，詳見本文件後段。公司行動因子確認後，v3 的 85 筆隔離列可獨立重算，不需重建核心特徵。

## 2026-11-08 Top-150 公司行動標籤重算包 v4（v5 的父版）

v4 位於 `output/ml_arena_liquid150_action_resolved_20261108_v4/arena_liquid150_full_candidate_matrix_v4.zip`，SHA-256：`19593023b1371676968bebc1db411c323cd29022bc0d859b1fff10b85b9981fa`；矩陣 SHA-256：`a9aa06fd4d0934d344405e9b0c916c507e6b38274d90a74edfd402a741d22d67`。它以 v3 為父版，保留 453,450 × 120 矩陣與核心 10 特徵值串流，只重算目標欄並附上事件因子與逐列重算稽核。

官方 TWSE 事件資料與公式支持 6 個精確價格尺度因子：0050 4:1 分割、2327 4:1、4763 10:1、6415 4:1、6531 2:1、6919 10:1 面額變更。85 筆原先隔離且端點齊全的成熟目標已用原始開盤價及精確比例重算；主標籤可用列增至 439,693。另 6 列的個股開盤端點仍缺，維持 missing。4763／2025-07-15 的既有除權息因子到 23:59:59 才 available，因此 2025-06-16 決策列的 `label_available_at` 延至該時刻；其他標籤維持至少 T+21 09:05 的成熟時間。

因子旁表屬 target provenance，不能作模型特徵。TWSE 五筆普通股歷史因子原件只含事件日，沒有首次公告時鐘；v4 保留這個來源限制，不以擷取日假冒公告時間。v4 是研究候選資料，不宣稱完整公司行動、歷史可交易母體或正式資料資格；TAIEX TRI 開盤仍為 proxy，權利對價未知、未成熟尾端、其他端點缺值、交易成本及日級可成交狀態仍各自保留。ZIP CRC、85 列逐值重算、核心特徵串流及非目標欄串流讀回均通過；未寫正式資料庫、未訓練、未上傳 Colab／Drive。

## 2026-11-08 Top-150 TPEx 純無償配股併入包 v5（v6 的父版）

歷史版本位於 `output/ml_arena_liquid150_rights_resolved_20261108_v5_final/arena_liquid150_full_candidate_matrix_v5.zip`，SHA-256：`1ffd1df40d87cd5a4d0e850957fe7447a870dcfde668b2813187aee6b0073247`；矩陣 SHA-256：`1b59870db05a6a38cd851150174624c8478bf491de868acf08278ee0554279b9`。它以公司行動重算 v4 為父包，保留 453,450 × 120 矩陣、全部 10 個核心特徵，將嚴格符合條件的 TPEx 純無償配股目標併入主標籤。後續比對發現其精簡 CSV 標籤與完整矩陣有不一致，v6 已由完整矩陣重建精簡檔。

從 7,823 筆原權利對價未知樣本中，4 個 TPEx `除權` 事件的原始欄明列無償配股大於 0，現金股利、息值、付費認購、承銷及員工認購／轉增資條件為 0。60 筆候選中 57 筆有成熟目標，逐筆以原始開盤端點、事件因子與 TRI 開盤代理重算後併入主目標；其餘 3 筆缺個股開盤，改列 missing。成熟標籤增至 439,750，權利對價未知降至 7,763，缺個股開盤增至 2,787，未成熟尾端仍為 3,150。

57 筆候選沿用 sidecar 的 T+21 09:05 `label_available_at`；來源擷取時間沒有被當成歷史公告時間。主標籤欄可直接供 Arena 載入；`scoped_action_candidate_*` 與新附的 `target_audit/tpex_pure_bonus_target_merge_v1.csv.gz` 只供目標來源核對，不能作特徵或樣本篩選。其餘 TWSE／TPEx 權利事件仍未解鎖。ZIP CRC、矩陣／旁表雜湊、57 筆重算、狀態數、核心特徵與非目標串流讀回通過；沒有寫正式資料庫、訓練或上傳 Colab／Drive。

## 2026-11-08 Top-150 官方公司行動比例證據與矩陣一致性包 v6（目前載入候選）

目前 Top-150 候選包位於 `output/ml_arena_liquid150_official_action_factor_20261108_v6/arena_liquid150_full_candidate_matrix_v6.zip`，SHA-256：`71e87fdabfe276d2dfe3b420a87457dc051d74a88c8a2f79f07b222065c025bc`，大小 158,214,733 bytes。完整矩陣 SHA-256 為 `1b59870db05a6a38cd851150174624c8478bf491de868acf08278ee0554279b9`；精簡 53 欄矩陣 SHA-256 為 `2e114e35ee8098632f306b43b67fd383bb9edb5bdaa2d42e6cb245ffe0bb07f9`。官方事件比例旁表 `target_audit/official_action_factor_evidence_v1.csv` 有 6 列，SHA-256：`e8e2876460e7ab60a3fc5746dc277ba4397ff00e6e7e0eb59c612c270b930d5d`。

v6 從 v5 完整矩陣重建精簡檔，避免精簡與完整矩陣標籤不一致；因此主標籤值相較 v5 完整矩陣變更數為 0。讀回結果為完整矩陣 453,450 × 120、精簡矩陣 453,450 × 53；兩者的 10 個核心價量／市場特徵均 0 缺值。六個已捕捉事件為 0050 4:1、2327 4:1、4763 10:1、6415 4:1、6531 2:1、6919 10:1；85 筆有完整個股開盤端點的事件窗口標籤逐筆依原始端點與比例重算，另外 6 筆仍因缺個股開盤端點而沒有目標值或成熟時間。v6 主標籤共有 439,750 筆成熟列；另有 7,763 筆權利對價未知、3,150 筆未成熟尾端、2,787 筆個股開盤缺值。

官方比例證據旁表只供目標稽核，不可當模型特徵或樣本篩選條件。來源未提供精確線上發布時間時，不宣稱已建立歷史公告時鐘，也不因此改寫 `decision_at` 或 `label_available_at`；已捕捉因子自身有可用時間時，成熟時間依封包規則保留其較晚值。封裝 ZIP CRC、兩矩陣讀回、85 筆事件目標重算、成熟時間、核心特徵缺值及封裝雜湊均通過。v6 仍是本機觀測 Top-150 的 gross 研究候選；其他公司行動類型、完整歷史可交易名錄、日級可成交狀態、交易成本與 TAIEX TRI 開盤 proxy 限制仍在。未寫正式資料庫、未訓練、未上傳 Colab／Drive、未呼叫 Gemini／AGY。

## 競技場欄位缺口（截至 2026-11-08）

以下按**欄位族／資料域**列缺口；單一股票偶發缺值仍由樣本狀態欄處理，不與結構欄位缺失混為一談。

| 欄位族 | 現有資料 | 尚缺的欄位／範圍 | 對第一場的影響 |
|---|---|---|---|
| 核心價量與市場特徵 | v7 完整矩陣 453,450 × 120、精簡矩陣 453,450 × 53，兩者均有 10 個完整核心特徵；v7 有 439,822 列成熟 gross 標籤。 | 50 個決策日沒有合格 Top-150 樣本；全體觀測母體仍非官方歷史市場名錄。 | 核心價量基線可載入；50 日須保留為無樣本日期。 |
| 月營收 | 公告日代理與嚴格 `available_date` 兩口徑分欄；Top-150 分別有 82,373、440,482 個缺值。 | 全體來源有 719 列缺 `announced_date`；歷史修訂版本仍有限。 | 選配敏感度特徵；不要求核心模型使用。 |
| T86 個股法人 | 3,133 個 TWSE 報表日、2,862,799 筆來源面板列；Top-150 旁表 v1 有 358,267 筆精確合併。 | 95,183 筆 Top-150 樣本沒有 T86 對應列；TPEx 法人流量與 Top-150 市場身份欄缺。 | 可做 TWSE 限定的選配分支；缺列維持 missing。 |
| BFI82U 市場法人 | 選配旁表有 3,073 個決策日、23 個市場級金額特徵；3,073 日來源狀態均為 `observed`。 | 尚未合併進 Top-150 主列；外資舊制／拆分制特徵只在各自制度期間有值，不是個股欄位。 | 可作日期層級市場特徵或市場制度分組；不補 T86 個股籌碼，也不要求核心價量組使用。 |
| 公司行動與還原報酬 | v7 已併入 57 筆嚴格 TPEx 純無償配股標籤及 72 筆發行人文件補證標籤；六個 TWSE 面額／ETF 比例事件另重算 85 筆標籤。全體 v12 減資 target-only 附件有 31 筆成熟候選，但與 Top-150 v7 的 `sample_id` 精確交集為 0。 | v7 有 7,690 筆權利對價未知、3,150 筆未成熟尾端與 2,788 筆個股開盤缺值；其他 TPEx／TWSE 權利、現金流與公司行動仍未完整分類。 | v7 有 439,822 筆成熟主標籤，可作限定範圍價量資料載入候選；事件比例旁表只作 target provenance，不代表完整公司行動覆蓋。未覆蓋事件窗口維持 missing／排除狀態。 |
| 基準端點 | v5 旁表有官方 TRI 日收盤、TAIEX OHLC 與 3,133 日開盤代理。 | 沒有官方 TRI 09:05 開盤原欄／觀測值。 | 已足以支援第一場 gross 基線；結果仍需標示 benchmark open 是 proxy。 |
| 標的身份與種類 | v7 身份旁表有 453,450 列；現況名錄與決策日掛牌日期匹配 431,896 列、1,049 個代號。已確認 0050 ETF 有 415 列（2025-01-10–2026-11-06）。另保存 2014–2026 官方終止事件候選包，共 210 筆事件，其中 2014–2023 為 179 筆。 | 缺完整 `market/venue`、`issuer_episode_id`、`security_type` 及歷史市場有效起訖日；沒有涵蓋全部 1,126 個代號的普通股／ETF／ETN 官方分類清冊。終止事件不含完整掛牌起始、轉板、重新掛牌與代碼重用沿革。 | 核心價量欄可作本機觀測流動證券研究；目前不能稱為上市普通股資料包。僅剔除已知 0050 也不能證明其餘代號都是普通股。 |
| 逐日交易狀態 | 價格列與成交金額可供流動性排序。 | 缺停牌／復牌、漲跌停鎖死、日內不可成交與委託可成交欄位；2024-Q2–2026-Q3 季度名錄只是候選身份，不是日級交易狀態。 | 毛報酬標籤不等於可實際成交的績效。 |
| 成本與淨績效 | 只有 gross 報酬及 `cost_policy_status`／`execution_feasibility_status`。 | 手續費、交易稅、滑價、最低費與實際成交限制尚無版本化欄位。 | 可比較 gross 預測；淨報酬與可成交績效仍未知。 |
| 季報基本面 | 舊歷史原始項目 1,645,555 列（2014-Q2–2024-Q1）；另有 2330／2026-Q2 的 166 筆及 Round6 的 57,422 筆 T57 PDF-bound 項目。 | 舊歷史列仍缺 `announced_date`；新 PDF-bound 列未加入或驗證 arena 特徵包，且不宣稱 T164 歷史 PIT。 | 第一場仍先排除季報欄位。 |

### Top-150 逐欄覆蓋數

下表以 v7 的 **453,450 個 sample rows** 為分母；BFI82U 是日期級 sidecar，分母為 **3,073 個 coverage dates**。除標籤狀態外，v7 延續既有特徵旁表覆蓋；這是欄位值覆蓋統計，非股票數統計。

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
| v7 primary target `forward_excess_return_total_return_bp` | 439,822 成熟列 | 13,628 空目標列 | 空值分為權利對價未知 7,690、標籤尾端未成熟 3,150、缺個股開盤端點 2,788；85 筆 TWSE 行動、57 筆嚴格 TPEx 純無償配股與 72 筆發行人文件補證標籤已併入。 |

### 月營收缺值逐列分類

唯讀串流掃描 v7 完整矩陣的月營收特徵及來源 metadata 後，公告日代理的 82,373 個缺值可拆為：49,341 列在該決策時點沒有收入期間、公告日、可用日或來源版本；31,670 列有來源 metadata、但去年同期收入不存在；1,362 列去年同期收入無效。metadata 全空只能證明該列沒有可用來源紀錄，無法再區分非營收證券、首次公告前、來源未收集或公告日異常；其餘 33,032 列可列為來源核查候選，但目前沒有足夠資料安全補算。

嚴格 `available_date` 特徵的 440,482 個缺值中，440,100 列沒有符合決策時點截斷的來源 metadata，203 列缺去年同期收入，179 列去年同期收入無效。本機 `fundamental_monthly_revenues` 的靜態快照可用日從 2026-05-09 才開始，不是歷史首次可得時間，因此嚴格口徑適合作為限制敏感度欄位，不應把它誤讀為歷史月營收只覆蓋 2.9%。同時，僅用 `announced_date` 也不能取代較晚的實際可用日：本機另有 3712 的兩筆 CSV 匯入列，公告日為 2026-10-12、可用日為 2026-11-10；v7 中 3712 的最後決策日是 2024-12-20，所以這兩筆沒有進入 v7，但未來擴充樣本時必須以來源實際可用日限制特徵。

因此第一場價量／市場基線仍可用完整的 10 個核心特徵；公告日月營收保留為選配特徵，所有缺值維持 missing，不能補零。月營收原件與逐版本歷史仍未完整，不能將這組公告日代理稱為完整歷史可得資料。

全體觀測 v12 另有 35 列減資因子缺值狀態；target-only v2 附件提供 31 筆成熟候選及 4 筆缺開盤端點列。逐筆以 `sample_id` 對照 Top-150 v7 的 453,450 列，精確交集為 0，因此不能把該 31 筆候選直接併入 v7 主目標。Top-150 v7 主目標已含 57 筆嚴格 TPEx 純無償配股與 72 筆文件補證標籤；剩餘 7,690 筆權利對價未知樣本沒有足夠條款欄位在不新增現金流／認購假設下重算成同一總報酬標籤。

### v7 剩餘權利事件逐列對帳

v7 ZIP 內的 `rights_unknown_sample_events.csv.gz` 保留合併前的事件候選列。以 `sample_id` 對照 v7 `arena_liquid150_dataset.csv.gz` 的現行 `label_status` 後，7,690 個權利未知樣本列對應 **7,697 個樣本－事件配對、505 個不同事件**：TPEx 為 **106 個事件／1,430 個配對**；TWSE 為 **399 個事件／6,267 個配對**。七個額外配對來自同一樣本持有窗內命中多個事件。這是由 v7 包內兩個原件逐列 join 的數字，不是只從前後總數相減推估。

現有 TWSE TWT49U 事件列只有 `權/息`、合計 `權值+息值`、前收盤與參考價等資料，沒有拆分權利價值／現金股利，也沒有現金增資股數、認購價等條款，因此目前捕獲的 399 件／6,267 配對中沒有可安全重算的新增標籤。TPEx 已找到的四件員工酬勞現金補證事件均已進 v7；在現存分類表與發行人文件索引中沒有找到第五個可直接解鎖的事件。其他 TPEx 候選尚缺完整股利、付費認購、公開承銷或員工轉增資條款，保留 missing／excluded。

這些缺口只限制公司行動窗口內的**標籤**，不代表價量特徵欄位整體缺值。第一場只使用 v7 manifest `core_price_volume_market_context` 的 10 個核心特徵時，完整成熟標籤為 439,822 列；其餘標籤依上述原因排除，不填 0。若要增加可用標籤，下一步需要補進能逐事件對應的現金與股數條款欄位，或補齊缺失個股開盤端點來源。

### 第一場可使用與非阻塞欄位

**v7 的價量特徵與標籤可供資料驗證及欄位實驗準備**：依 manifest 的 `feature_id_sets.core_price_volume_market_context` 有 10 個完整特徵，主標籤欄可按現有 `decision_at`、`label_available_at` 與 `label_status` 切分。453,450 列中有 439,822 筆成熟主標籤；權利對價未知 7,690、尾端未成熟 3,150、缺個股開盤 2,788 各自保留狀態。85 筆 TWSE 行動窗口與 129 筆 TPEx 純配股／文件補證標籤已重算；證據旁表不能當特徵或樣本篩選條件。v7 ZIP 也含 3,073 日 BFI82U 市場級旁表及 T86 個股法人旁表；31 筆全體觀測代號減資候選與 Top-150 的 `sample_id` 交集為 0。3,073 個有行情日期中有 50 日沒有合格 Top-150 樣本。

**但 v7 尚未符合「上市普通股」標的契約**：目前有 1,126 個代號，已確認 0050 ETF 佔 415 列；其餘代號沒有完整官方 `security_type` 分類，因此不能只刪除 0050 後就宣稱是普通股資料集。建立普通股專用競技場前，仍須先把官方證券種類與歷史掛牌 episode 對到樣本列。未解公司行動標籤、交易可成交性、成本及 TAIEX TRI 開盤 proxy 也仍有限制。

月營收、T86、季報與三大法人不是第一場價量主組的必要欄位。月營收兩組仍可作獨立敏感度組；T86 僅 TWSE 且 95,183 列無匹配；季報公告日期不足。缺交易成本與日級交易狀態會限制「淨績效／實際可成交」結論，但不阻止先比較 gross 目標上的模型候選。`market/venue`、`security_type`、issuer episode 及歷史掛牌區間則限制把結果外推成全市場或純普通股研究。 Repo 內的 colab_distribution runner 目前只訓練 synthetic demo；real-bundle validator 接受另一種 JSON/manifest 格式且僅唯讀，不能直接讀這份 CSV ZIP 訓練。

本包每列已有決策時間與標籤成熟時間，可直接依 `decision_at` 和 `label_available_at` 組時間切分與 maturity 篩選；這些欄位不會補出缺少的市場身份、交易狀態或交易成本欄。

### 權利事件的可拆分範圍

原 benchmark-identity Top-150 父包有 7,823 個 rights-unknown 樣本列，對應 7,830 組樣本－事件配對。嚴格解鎖四個 TPEx 純無償配股事件後，v6 剩 7,763 個未解鎖樣本列；事件分組為 TWSE `權` 2,310 組／148 個事件、TWSE `權息` 3,957／251、TPEx `除權` 637／43、TPEx `除權息` 866／67，合計 7,770 組／509 個事件。逐列事件原件已存於 rights-event v2 稽核旁表。

TPEx 命中 Top-150 標籤窗口的 114 個事件原件都保存 `權值`、`息值`、`權值+息值`、現金股利、每仟股無償配股、現金增資股數、原股東認購股數及認購價等欄位。4 個事件／60 筆樣本符合嚴格欄位條件，57 筆成熟標籤已併入父包。另有 4 個事件／73 筆樣本的 TPEx 原件只缺 `員工紅利轉增資` 欄位，其餘現金、認購、承銷欄均明列為零；官方發行人文件補證其對應年度員工酬勞均以現金發放，v7 因而新增 72 筆成熟的 scoped 候選目標，狀態為 `research_candidate_scoped_action_total_return_excess`，不是正式 `label-eligible`。其中一筆 `6472/2023-08-10` 在 v7 缺出場開盤；v8 後續找回該端點，並產生另一筆成熟 scoped 候選值。兩組候選皆使用來源事件的官方參考價因子，不另外加權值或息值；來源擷取時間不替代 T+21 09:05 標籤成熟時間。另有 7,690 筆權利對價未知，未被已解決事件覆蓋的 TPEx 與 TWSE 事件繼續維持 missing/excluded。

### 缺個股開盤端點的本機可補性

對 v4 中原有 2,784 筆 `missing_stock_open_endpoint` 樣本，已按專案 `_market_decimal` 解析規則將 entry／exit 日期與 5,384,328 列 `daily_prices_raw.csv.gz` 原件比對。5,053 個 symbol-date 端點鍵中，2,228 個在原件完全沒有列；有列的鍵中有 73 個開盤值為 `--`、10 個為空。逐樣本分布為 1,785 筆缺／無效出場端點、992 筆缺／無效進場端點、7 筆兩端都缺／無效；**沒有一筆同時有兩端可解析的正開盤價**。v1、v2 原始包結果相同，因此沒有可只靠現有本機行情原件直接重算的缺價子集。v5 純配股補標新增 3 筆缺端點，v7 文件補證另新增 1 筆缺端點，缺個股開盤總數為 2,788。

本輪重新核對 v7 的 2,788 筆缺標籤樣本與當時已保存價格檔：v7 專用端點旁表有 145 個正數開盤端點，只命中 `observed-6472-2023-07-11` 的入場日 `2023-07-12`、開盤價 `787`，沒有命中其出場日；完整入場／出場配對為 0。另一份 17 檔 cohort 價格檔共有 51,119 列，可找到 171 個入場鍵與 31 個出場鍵，但同一筆樣本兩端同時命中仍為 0。v8 後續取得該樣本出場開盤並補出 scoped 候選值；其餘缺口仍須有日期相符的個股開盤資料才能降低。

## 下一批資料整備順序

1. 權利事件仍缺 7,690 筆樣本標籤：TWSE 399 個事件／6,267 組配對缺拆分權利價值、現金流與認購條款；TPEx 106 個事件／1,430 組配對中，已找到的四個文件補證事件均已納入 v7，現存資料沒有第五個可直接解鎖事件。若要擴大標籤，須取得可逐事件對應的完整條款；其餘保留 missing/excluded。
2. v7 的 2,788 筆個股開盤缺值已與目前可用本機原件重查，完整入場／出場配對可恢復數為 0。v7 文件補證的 73 組樣本端點中，145/146 個有值，`6472:2023-08-10` 缺列。若要補足其餘目標，須新增相符日期的個股開盤資料；另補市場／代碼／掛牌 episode、2014–2023 終止與市場轉換欄位，才能讓標的身份連續可追蹤。
3. 補完整 `security_type` 與歷史 issuer episode，至少明確辨識普通股／ETF／ETN 等種類，再依 original contract 建立普通股樣本；目前已知 0050 ETF 有 415 個樣本列，其他種類不可用名稱推測。
4. 補逐日可成交狀態、歷史手續費／交易稅／最低費與滑價情境，讓 gross target 能比較 net target；季報公告欄位、TDCC、券商分點與估值按實際資料覆蓋度排為選配特徵。這些欄位不阻擋價量 gross 實驗資料驗證，但會限制純普通股樣本、淨績效與全市場結果。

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

## 2026-11-08 Top-150 文件補證 TPEx 權利事件標籤包 v7

v7 以 v6 ZIP（SHA-256 `71e87fdabfe276d2dfe3b420a87457dc051d74a88c8a2f79f07b222065c025bc`）為不可變父包，另建候選包：`output/ml_arena_liquid150_documented_tpex_cash_bonus_20261108_v7/arena_liquid150_full_candidate_matrix_v7.zip`，SHA-256 `85d20ba6ba82a7e67197571bd3311799c5b3993189f44616173736418d7dcc0c`。完整矩陣 453,450 × 120、精簡矩陣 453,450 × 53；10 個價量／市場核心特徵與 v6 相同。

### 新增的標籤與證據

TPEx 2022–2023 原件有四筆除權事件缺 `員工紅利轉增資`，原先因此保留為 rights-unknown。以下官方發行人文件確認對應年度員工酬勞以現金發放，因此沒有員工酬勞轉增資股數：

| 代碼／除權日 | 對應年度 | 官方文件與定位 | 標籤結果 |
|---|---|---|---|
| 6469／2022-08-02 | ROC 110／FY2021 | [大樹 2021 年報](https://www.greattree.com.tw/files/15-investor/shareholders/111/2021_Annual%20Report.pdf)，印刷頁 54 | 15 組樣本全有端點，可新增 15 筆成熟標籤 |
| 6547／2022-08-03 | ROC 110／FY2021 | [高端疫苗 111 年股東常會議事手冊](https://www.medigenvac.com/files.php?file=fde360a1010036b4c48861f8293eaf76)，印刷頁 3 | 18 組樣本全有端點，可新增 18 筆成熟標籤 |
| 6472／2022-08-30 | ROC 110／FY2021 | [保瑞 110 年報](https://7282915.fs1.hubspotusercontent-na1.net/hubfs/7282915/Website%20Files%20Other/110%E4%B8%AD%E6%96%87%E5%B9%B4%E5%A0%B1.pdf)；[官方股東服務頁](https://bora-corp.com/%E6%8A%95%E8%B3%87%E4%BA%BA%E5%B0%88%E5%8D%80/%E8%82%A1%E6%9D%B1%E5%B0%88%E5%8D%80/?lang=zh-hant)列出 ROC 110 除權日 | 20 組樣本全有端點，可新增 20 筆成熟標籤 |
| 6472／2023-08-10 | ROC 111／FY2022 | [保瑞 112 年股東會議事手冊](https://7282915.fs1.hubspotusercontent-na1.net/hubfs/7282915/Website%20Files%20Other/Shareholders/2023/112%E8%82%A1%E6%9D%B1%E6%9C%83%E8%AD%B0%E4%BA%8B%E6%89%8B%E5%86%8A.pdf)，印刷頁 3；[官方股東服務頁](https://bora-corp.com/%E6%8A%95%E8%B3%87%E4%BA%BA%E5%B0%88%E5%8D%80/%E8%82%A1%E6%9D%B1%E5%B0%88%E5%8D%80/?lang=zh-hant)列出 ROC 111 除權日 | 20 組樣本中 19 筆可新增，1 筆缺開盤端點維持 missing |

v7 新增 72 筆成熟 scoped 候選值，1 筆仍缺端點；矩陣中成熟候選目標由 439,750 增至 **439,822**，rights-unknown 由 7,763 降至 **7,690**，個股開盤缺值由 2,787 增至 **2,788**，未成熟尾端維持 3,150。缺值樣本是 `observed-6472-2023-07-11`，缺少 6472 在 2023-08-10 的開盤價。資料庫唯讀端點擷取有 145/146 個必要個股開盤值；benchmark 97 個必要日期全齊。

**v7／v8 的 6472 讀回校正（2026-11-09）**：v7 `documented_tpex_cash_bonus_target_merge_v1` 對 6472/2022-08-30 與 6472/2023-08-10 各有 20 個樣本－事件配對，40 筆在 v8 矩陣目前都為 `research_candidate_scoped_action_total_return_excess`。`observed-6472-2023-07-11` 的出場端點已在 v8 找回，候選超額報酬為 2,058 bp，成熟時間 `2023-08-10T09:05:00+08:00`。加上 6469/2022-08-02 與 6547/2022-08-03 的候選值，四個發行人文件補證事件共 73 筆成熟候選值；它們仍不是正式 `label-eligible`。v8 的 `rights_unknown_sample_events.csv.gz` 仍列出 6472 三個日期、共 60 個樣本－事件配對；其中 2022／2023 的 40 筆已由發行人文件補證，只有 6472/2025-08-04 的 20 筆仍是目前矩陣中的 rights-unknown。此檔是事件覆蓋旁表，不可單獨當成最新標籤狀態。讀回收據：[v7／v8 6472 候選交集校正](../../output/tasks/baldr-arena-data-completion-20261108-01/evidence/v7_6472_candidate_overlap_reconciliation.json)。v7／v8 封存檔未變。

### 標籤契約與檔案

- 每筆樣本的持有期只命中一個公司行動事件；原件其餘現金、付費認購、承銷及員工認購欄位明列為零。事件調整因子採 TPEx 原件 `official_reference_price / pre_event_price`，不以四捨五入後的參考價再反推理論配股比例。
- 主標籤仍是 T+1 至 T+21 開盤的 TAIEX 總報酬指數開盤代理超額報酬，Decimal precision 50、`ROUND_HALF_EVEN`、整數 bp；`label_available_at` 仍為 T+21 09:05，不使用文件或來源擷取時間取代成熟時點。
- `target_audit/documented_tpex_cash_bonus_target_merge_v1.csv.gz` 保存逐列端點、公式、事件與官方文件 join；`documented_employee_cash_bonus_evidence_v1.csv` 保存四份文件來源與定位；`source_stock_open_endpoints_v1.csv.gz` 和 `source_stock_open_capture_receipt_v1.json` 保存唯讀價格查詢快照。這些 sidecar 是標籤 provenance，不是特徵或樣本篩選輸入。
- Manifest 的時間欄為 `decision_at` 與 `label_available_at`，可直接作時間切分及成熟期 purge。只在主標籤狀態為 `research_candidate_scoped_action_total_return_excess` 且標籤非空時使用；不把 missing、rights-unknown 或未成熟列當作零報酬。

ZIP CRC、full／compact 矩陣雜湊、73 筆事件 join、72 筆公式重算、唯一缺失端點及各 label status counts 均已由受控 Windows Job 建置讀回。v6 父包未改；沒有寫正式資料庫、訓練模型或上傳 Colab／Drive，沒有呼叫 Gemini／AGY。此包仍是本機觀測 Top-150 的 gross 研究候選；其餘 7,690 筆 rights-unknown、歷史完整市場母體、日級可成交狀態、淨成本，以及 TRI 開盤 proxy 仍是後續限制。repo 的 Colab runner 仍只有 synthetic training mode，本 v7 封裝本身不會啟動訓練。

### v7 標的種類與唯讀驗證限制

v7 有 1,126 個不同代號，但身份 sidecar 尚缺完整歷史 `security_type` 與 issuer episode。現行名錄掛牌日起點僅覆蓋 431,896 列；3,361 列早於現行 episode 掛牌日、17,175 列只有終止市場候選而無掛牌起日、1,018 列無精確名錄／終止代碼匹配。已確認 0050 ETF 在 v7 有 415 列（2025-01-10 至 2026-11-06）。移除 0050 仍不能證明其他列皆為普通股，因此本包不可標示為普通股專用 universe。

`colab_distribution/validate_arena_v7_zip.py` 是固定 v7 ZIP 的唯讀封裝檢查器：比對包 SHA-256、檢查 ZIP/member 雜湊、精簡與完整矩陣的逐列契約欄位、核心特徵、既有 decision／maturity 時間戳、T+1/T+21 session 關係及 v7 文件補證 sidecar。其 PASS 僅代表封裝和列內條件相符，不補來源真偽、歷史普通股分類、交易成本或訓練資格。完整命令見 [Colab 操作說明](../../colab_distribution/README_COLAB.md#v7-top-150-zipcolab-唯讀結構驗證)。2026-11-08 本機受控 Windows Job 驗證為 `VALIDATE_ONLY_PASS`：59 項檢查全通過、453,450 列 full／compact 契約欄位逐值一致、外部 ZIP SHA 與預期值一致，Job 記憶體峰值 174,006,272 bytes；此收據不代表訓練已執行。

## 2026-11-08 v7 官方證券類別快照候選旁表

為把 ETF、TDR 與未命中當前名錄的歷史代號明確列出，使用已保存的 TWSE 官方 ISIN 全證券原件及既有 `official-isin-security-adapter.v1` 解析器，與 v7 完整矩陣做精確代碼比對。來源 capture 為 2026-10-08、`effective_from=2026-10-08`、HTTP 200／完整原件、SHA-256 `d96b020fcc64eab62a99b35af1ea8bcccc48716271d81e0d8fec28ef00d5dbd8`；capture 明示 `research_only=true`、`formal_credit=false`。原件解析出 47,708 筆證券記錄。

| 2026-10-08 快照類別／狀態 | 代號 | v7 樣本列 | 判讀 |
|---|---:|---:|---|
| `common_equity` | 1,051 | 435,040 | 官方快照精確代碼比對；與 2026-10-08 taxonomy identity 的 1,053 個重疊代碼（含 2 個 TDR）全數同類。 |
| `etf` | 3 | 1,018 | 0050／0052／0056，不能當成普通股樣本。 |
| `tdr` | 2 | 217 | 9103／9105，保留為非普通股類別。 |
| 當前 ISIN 原件無精確代碼 | 70 | 17,175 | 70 個代號均能與 v7 內 2014–2026 官方終止事件精確對上；每個代號的樣本最晚日期均不晚於已捕捉終止日。 |

候選旁表位於 ignored `output/ml_arena_liquid150_security_type_snapshot_candidates_20261108_v1/`；`security_type_snapshot_candidates.csv` 有 1,126 個唯一代號，對應完整 v7 矩陣的 453,450 列，列數加總及 CSV 讀回通過。輸入矩陣 gzip SHA-256 為 `a289c24c5a21289f67749c996647446e2bc652ae7a34aae322f1827b14241ad5`；候選 CSV SHA-256 為 `c67706b700c98e2c48929931766ee96ee6c43e3a9b3b50bbef70770c47bb92bd`。建置器 [build_arena_liquid150_security_type_snapshot_candidates.py](../../scripts/research/build_arena_liquid150_security_type_snapshot_candidates.py) 會驗證來源 HTTP metadata、原件雜湊、capture 狀態及 taxonomy effective date，並拒絕覆寫已存在的輸出目錄。

這份旁表是單一日期的 security-type 候選，不把 2026-10-08 類別回填到 2014–2026 的決策列。70 個已終止代號仍欠掛牌起日；現行名錄與終止事件也不能補出完整轉板、重掛、代號沿用或逐日交易狀態。因此保留原 v7 矩陣不變，仍不得宣稱普通股專用歷史母體。交叉比對收據為 `.pytest-owned-temp/baldr-arena-data-completion-20261108-01/security_type_termination_event_crosswalk.json`；受控建置／編譯收據為 `.pytest-owned-temp/baldr-arena-data-completion-20261108-01/security_type_snapshot_candidates_runner_attempt3_receipt.json`，Job 峰值 275,390,464 bytes。沒有寫正式資料庫、訓練模型或上傳 Colab／Drive。

## 2026-11-09 Top-150 官方開盤端點回補候選 v8

v8 以 v7 ZIP `85d20ba6ba82a7e67197571bd3311799c5b3993189f44616173736418d7dcc0c` 為不可變父包。官方 TWSE／TPEx 月行情回查完成 5,184 個代號月份－市場查詢組，8 份追加式回應 journal 共 5,229 筆回應；原始回應雜湊稽核通過。5,060 個唯一代號日期端點中，4,462 個取得唯一正開盤，跨市場正值衝突為 0。

2,788 筆原缺開盤目標中，2,116 筆找到入場與出場正開盤。只有 105 筆能在因子來源邊界內重算：104 筆持有窗恰有一個已捕獲、可用且無歧義的因子；另 1 筆 `observed-6472-2023-07-11` 使用 v7 已完成的員工酬勞現金補證，並以相同 TPEx 事件 ID 對上來源因子。新標籤以 T+1 至 T+21 開盤、TAIEX 總報酬開盤代理及 Decimal precision 50／`ROUND_HALF_EVEN`／整數 bp 重算，`label_available_at` 固定為出場日 09:05:00+08:00。

其餘配對開盤仍留缺：2,008 筆窗口沒有已捕獲事件，來源缺列不能證明因子為 1；3 筆 TPEx 權利事件仍缺權利對價；六個 TWSE 特殊公司行動窗口仍缺入場開盤。完成後成熟標籤由 439,822 增至 439,927，`missing_stock_open_endpoint` 由 2,788 降至 2,683；7,690 權利對價未知及 3,150 未成熟尾端維持原狀。v8 不代表完整公司行動覆蓋、歷史普通股母體、逐日可成交狀態或淨績效。

後續唯讀核對剩餘 **65 筆行動窗口缺端點目標（64 個唯一股票／日期鍵）**，沒有找到額外可用開盤價。已保存的 5,229 筆行情回應涵蓋全部 118 個必要月／市場查詢組；18 個鍵有來源列但開盤不可用（TWSE `--` 11 個、TPEx `--` 7 個），另 46 個鍵在兩市場都沒有精確來源列。本機 TWSE 日行情檔涵蓋 64 個日期，TPEx 涵蓋 62 個日期；對上 11 列均為 `--`（10 列）或空值（1 列）。v7 開盤旁表及 v6–v9 個股日線副本也沒有命中。故這些標籤保持 missing。證據：`output/ml_arena_liquid150_open_recovered_20261109_v8/source_recovery/open_capture_candidate_coverage_audit.json`、`open_capture_endpoint_candidates.csv`、`source_responses_0001.jsonl`–`source_responses_0008.jsonl`，以及 `target_audit/open_recovered_label_candidates_v1.csv.gz`。

### 2026-11-09 日期級全市場開盤端點抽查 v1

為確認逐股月度回查之外是否有可用的日期級官方原件，另保存 TWSE `MI_INDEX` 與 TPEx `afterTrading/otc` 的四份官方回應，抽查三個缺口鍵。`1216/2017-07-27` 與 `2303/2018-06-29` 的 TWSE 日行情列都顯示成交股數為 0、開高低收皆為 `--`，所以當日沒有可補的開盤價；`2363/2024-07-19` 在這次保存的 TWSE 與 TPEx 全市場回應中都沒有精確代碼列，原因仍未知。這三個鍵沒有新增正開盤；抽查只涵蓋三鍵，不能外推為 64 鍵全部查完。

四份原始回應、請求 URL、HTTP 狀態、來源列、SHA-256 與 ZIP 成員逐一讀回收據封裝於 `output/arena_open_daily_endpoint_spotcheck_20261109_v1.zip`，ZIP SHA-256 `33ab49f1f85cb7aefefa2bc95a3313fc94620d09f3d186ed6799a2ff87844c8e`。未變更 v8／E0–E3 v4、標籤、成熟時間或正式資料庫；65 列／64 鍵仍維持 missing，label-eligible 仍為 0。

逐代號標籤分布稽核讀取 v8 完整矩陣 453,450 列、1,126 個代號：439,927 列有成熟目標，3,150 列是正常未成熟尾端；成熟期間仍有 10,373 列目標缺值（7,690 權利對價未知、2,683 開盤端點缺失），分布於 577 個代號。缺口不集中於少數公司：缺口最多的前 5 個代號只有 942 列、佔成熟缺口 9.08%；前 50 個代號佔 41.40%，需排除 186 個代號才能移除 80% 缺口。因此實驗資料應按 `label_status` 排除缺目標列，不宜為清掉缺值而整檔剔除大量代號。另有 4 個代號（6226、6715、6834、7856）目前零成熟標籤，合計 15 列全是最新未成熟尾端，不是標籤計算故障。受控稽核收據：`.pytest-owned-temp/baldr-arena-data-completion-20261108-01/v8_symbol_label_completeness_audit_v4_runner_receipt.json`；讀回結果：`v8_symbol_label_completeness_audit_v4.json`。

封裝路徑為 ignored `output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip`，SHA-256：`f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103`。完整／精簡矩陣 453,450 列、120／53 欄，封裝 CRC、105 筆目標讀回、453,450 列 compact/full projection 及核心特徵／非目標串流一致性檢查通過；建置收據為 `output/ml_arena_liquid150_open_recovered_20261109_v8/build_receipt.json`。原始開盤回應 journal、查詢收據、端點候選、行動因子檔與來源覆蓋 manifest 均放在封裝 `source_recovery/` 供稽核。建置器為 [build_arena_liquid150_open_recovered_candidate_v8.py](../../scripts/research/build_arena_liquid150_open_recovered_candidate_v8.py)。

未寫正式資料庫、未訓練、未上傳 Colab／Drive、未呼叫 Gemini／AGY。repo 的 Colab runner 仍沒有 real-data training mode；新增的 `colab_distribution/validate_arena_v8_zip.py` 固定檢查 v8 SHA，2026-11-09 本機以受控 Job 完成 87/87 項封裝、artifact、矩陣投影、特徵、時間及標籤契約檢查。v7 validator 仍固定檢查 v7 SHA。此處 PASS 只指固定 ZIP 結構與列內契約，不代表來源真實性、歷史 PIT、資料／雲端權利或訓練資格。

## 2026-11-09 v8 Top-150 逐日原始 OHLCV 路徑候選旁表 v1

為對接競技場更新計畫 §5 的 5 日再平衡、四批交錯 20 日持有、換手與回撤計算，另建逐樣本持有窗摘要與原始日價旁表；v8 主矩陣不變。封包位於 `output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip`，SHA-256 `1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd`，大小 80,162,187 bytes。父 v8 ZIP SHA-256 為 `f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103`；原始來源輸入包 v2 SHA-256 為 `6b693375af8d922f433d72d5704234b143e799ed726555b91b0b4fc0af534666`。

| 內容／覆蓋 | 讀回結果 |
|---|---:|
| v8 樣本持有窗 | 453,450 列、1,126 個代號；按 `sample_id`、代號及持有日期與母包相連。 |
| 原始個股日線 | 3,066,438 列，2014-04-09 至 2026-11-06；3,056,592 列有正且完整 OHLC，9,846 列 OHLC 不完整或無效。 |
| 完整原始 OHLC 持有窗 | 424,251 列；只表示預期 21 個 TAIEX 交易日都有正 OHLC。成熟標籤列中有 416,904 列符合此條件。 |
| 不完整／無效原始 OHLC 持有窗 | 26,049 列；缺列不代表停牌或不可交易。另有 3,150 列持有窗超出已擷取的 TAIEX 日曆，與最新未成熟尾端一致。 |
| TAIEX 日線 | 3,133 個價格指數交易日，2014-01-02 至 2026-11-06；不是總報酬指數。 |
| 父包目標狀態 | 439,927 筆成熟候選標籤、7,690 筆權利對價未知、2,683 筆個股開盤缺值、3,150 筆未成熟；旁表不重算、不覆寫目標。 |

封包內包含 `sample_windows.csv.gz`、`daily_prices_raw.csv.gz`、`taiex_daily_raw.csv.gz`、每日代號覆蓋、公司行動因子候選與 coverage manifest。使用者需以 `sample_id + symbol + expected session date` 從樣本持有窗連到每日原始價格；沒有匹配列時應保留 unknown，不得推定停牌或補成零。原始 OHLCV 未作還原，公司行動因子未套用到逐日價格路徑，父標籤的事件因子摘要也不能當作已調整日價。

此包只提供 gross 原始價格路徑候選，**不具總報酬、可成交或淨績效資格**：日級除權息／減資調整、漲跌停、停牌、成交可行性與交易成本仍未知；TAIEX 是價格指數，且標籤 benchmark 開盤仍是代理值。因此可先驗證逐日持倉、再平衡與換手計算的資料接線，不能據此宣稱真實投組報酬或最大回撤，`p1_portfolio_performance_eligible=false`、`net_return_computable=false`。建置器為 [build_arena_liquid150_forward_price_path_v1.py](../../scripts/research/build_arena_liquid150_forward_price_path_v1.py)。收據 `output/ml_arena_liquid150_forward_price_path_20261109_v1/build_receipt.json` 記錄 15 項檢查通過；獨立唯讀複核重新計算 ZIP、manifest、9 個 members 的雜湊及列數，並核對父 v8 與 raw-input ZIP hash，均相符。未改正式資料庫或父矩陣、未訓練、未上傳 Colab／Drive。

## 2026-11-09 v8 Top-150 公司行動／持有路徑對照旁表 v2

為回應競技場 §2.2 的價格基礎與公司行動核對要求，新增獨立事件交叉表：`output/ml_arena_liquid150_action_path_coverage_20261109_v2/arena_liquid150_action_path_coverage_v2.zip`，SHA-256 `ccd5bf840cd10ede355b9929c2e5db0933f839616569ca02b1eac0f35422c1dc`。父 raw-path ZIP SHA-256 固定為 `1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd`；該父包、v8 矩陣、正式資料庫與標籤均未修改。

| 核對項目 | v2 回讀結果 |
|---|---:|
| 樣本窗口／代號 | 453,450／1,126 |
| 父包所有代號的行動因子候選列／路徑代號範圍列 | 19,407／11,805 |
| 路徑代號中的不同事件群組 | 11,800；其中 11,674 個生效日對到同日 TAIEX session、126 個映射到下一個 session |
| 事件群組生效日 raw bar | 11,672 個有完整正 OHLC；128 個缺 bar 或 OHLC 無效 |
| 樣本—事件交叉列／有至少一個捕獲事件的窗口 | 40,969／40,878 |
| 父標籤事件數對不同非空 `source_event_id` 的窗口核對 | 453,450/453,450 相符；這只驗證與父包同源事件計數的一致性，不證明候選來源完整 |

v2 對照以 `symbol + effective_date` 將事件映射到同日或下一個 TAIEX 交易日，與父 v10 session resolver 對齊；事件持有窗使用 `entry_date < mapped_taiex_session_date <= exit_date`，進場日不計、出場日計。父事件數比較的是窗口內去重後的非空 `source_event_id` 數量；事件鏈群組是另一種稽核粒度。Rights unknown 與其他因子未解群組分開計數；事件日 bar 缺失是另一品質維度，可能與 rights unknown 同時存在，不能把不同欄位相加當互斥狀態。

來源盤點另確認，父因子 member 已包含 TPEx `tpex.official.revivt` 277 列（其中 79 列屬於路徑代號）；該來源不需要重複另建交叉表。以下補充包處理的是父因子集合外另存的 TWSE TWTB8U／TWTCAU 事件候選。

本旁表只對照父包已封裝的候選因子列與 raw price bar，沒有套用任何調整因子、沒有產生還原路徑，也沒有把無捕獲事件視為因子 1。`source_action_coverage_complete=false`、`label_comparability_gate_passed=false`；目前 412,572 個窗口沒有捕獲事件群組，其中 409,422 個被分類為無捕獲來源、3,150 個是超出日曆的未成熟尾端。來源 manifest 明列部分減資、分割／反分割及面額變更仍未完整涵蓋；11,672 個事件群組有完整事件日 raw OHLC，另 128 個缺 bar 或 OHLC 無效；對應到 777 個樣本窗口，可能與 rights-unknown 狀態重疊。單日事件 bar 命中也不代表可成交。成本、停復牌／漲跌停完整日狀態，以及 benchmark 總報酬價格基礎仍未閉合，因此這份資料不構成合格的還原超額報酬標籤或可執行投組績效。

旁表 v1 ZIP（SHA-256 `6c2c0b85af3271e3418d1bc8dbe11a7ced5b9498dc0dd055110c9315f9cb01b6`）已由 v2 取代：v1 將進場日事件納入持有窗，且以事件鏈群組數而非不同來源事件 ID 對父計數。不要引用 v1 的交叉表數字。v2 建置器為 [build_arena_liquid150_action_path_coverage_v2.py](../../scripts/research/build_arena_liquid150_action_path_coverage_v2.py)；建置收據有 15 項 ZIP／雜湊／列數檢查通過，獨立受控回讀另核對 10 個 artifact hash、40,969 筆 session/window 條件及 453,450 筆 coverage 計數。Luna 靜態複核確認日期映射、邊界與不同事件 ID 計數一致，並指出建置器記憶體為 O(樣本＋事件＋交叉列)，非串流常數記憶體。未寫正式資料庫、未重算標籤、未訓練或上傳 Colab／Drive。

## 2026-11-09 TWSE 面額／ETF 分割事件補充交叉表 v3

父包之外的官方 TWSE TWTB8U／TWTCAU 候選原件也已獨立對照，沒有把來源候選併入父矩陣或套成調整因子。最終資料包位於 `output/ml_arena_liquid150_external_action_event_crosswalk_20261109_v3/arena_liquid150_external_action_event_crosswalk_v3.zip`，SHA-256 `68d961d904b72c30caf8293e3e4f037ff6ec1f708d36ba1fe4be5a617ce18de8`；父 raw-path SHA-256 為 `1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd`，TWSE 原件包 SHA-256 為 `fd2272ae599ab8a072fc0920939a703a8151e64562fd5922f80d350323bd1a74`。

| 核對項目 | 結果 |
|---|---:|
| TWSE 候選事件 | 21：普通股面額變更 10、ETF 反分割 6、ETF 分割 4、未分類 ETF 事件 1 |
| TAIEX session 映射 | 21/21 為精確同日交易日 |
| 代號出現在 Top-150 歷史樣本 | 9 個事件；另外 12 個在此樣本母體之外 |
| 與至少一個樣本持有窗相交 | 6 個事件、91 個不同樣本窗口 |
| 相交窗口的父標籤狀態 | 85 個目前為成熟候選標籤，可能受事件價格處理影響 |
| 路徑母體內事件日 raw bar | 9 個事件均有完整正 OHLC；成交量狀態另欄保存 |
| 與父因子表同代號＋原始事件日完全同鍵 | 0 個 |

「父因子表完全同鍵為 0」只代表 `(symbol, event_date)` 沒有精確等於 `(symbol, effective_date)`；來源欄位的事件日期定義可能不同，不能反推父包完全沒有相關記錄。91 個窗口中 85 個父標籤目前成熟，表示需要把這批列當成**可能受未納入公司行動影響的候選結果**隔離檢視；目前沒有依此重算標籤或確認 85 列都錯誤。

原件提供「停止買賣前收盤」與「恢復買賣參考價」形成的 `price_scale_ratio_candidate`，但不含精確股數轉換比例；比率只保存為候選證據，不作為正式因子。v2 的 `label_comparability_gate_passed=false`、`candidate_ratio_is_final_factor=false`、`action_factor_applied=false`。路徑 OHLC 完整只確認該日有正原始 OHLC，不代表成交可行或事件條款齊全。

外部事件交叉表 v1 ZIP（SHA-256 `8dc1d0db3c388abb206868370edb4ad3700e5bd1bf12967ab3fcebd5213d759a`）的父列數欄為 null、日曆外事件曾被錯算成缺 bar；v2 修正計數後，v3 再明確寫出父精確鍵未命中與 OHLC-only bar 狀態的語意限制。v3 ZIP manifest 綁定被取代的 v2 SHA-256 `3c9dfc930218f1e2ad157c7689e6382416ee8df53654fd9db312889eed481214`。建置器為 [build_arena_liquid150_external_action_event_crosswalk_v3.py](../../scripts/research/build_arena_liquid150_external_action_event_crosswalk_v3.py)；建置收據與獨立回讀驗證 ZIP／members、21 個源事件、91 個持有窗配對、日期映射、來源雜湊及候選比率未套用。沒有修改父標籤、正式資料庫、訓練或上傳 Colab／Drive。

## 2026-11-09 TWSE 外部事件因子身分補充對帳 v4

v3 的 21 筆 TWTB8U／TWTCAU 事件中，有 6 筆可用原始來源紀錄 SHA-256，並同時核對代號、事件日與事件種類，精確連到 v6 官方因子證據。唯讀旁車位於 `output/ml_arena_liquid150_external_action_event_crosswalk_20261109_v4/arena_liquid150_external_action_event_crosswalk_v4.zip`，SHA-256 `358353ddd3804391f4869663cafd4316ae8cf6c1cb0239e05bc9ee3c9965a192`；依賴 v3、v6、v8 固定雜湊，不併回 E0–E3 v2 或 Top-150 母矩陣。

| 對帳結果 | 數量／狀態 |
|---|---:|
| 外部事件／精確連到 v6 因子證據 | 21／6；其餘 15 筆維持未對上 |
| 精確因子事件 | 6531 2:1、6415 4:1、4763 10:1、6919 10:1、2327 4:1、0050 4:1 |
| 受影響樣本窗口 | 91；85 個成熟候選標籤、6 個缺股票開盤端點 |
| v6 與 v8 目標值、標籤狀態、`label_available_at` 逐列相同 | 91/91 |
| 新增合格標籤／全域標籤 gate | 0／`false` |

0050 的來源紀錄精確命中，但以參考價推得的比例因價格最小跳動而與發行人支持的 4:1 股數轉換略有差異；只保留官方因子 0.25，不採用四捨五入參考價比例。v4 僅補事件身分與既有 v6→v8 目標沿用證據，沒有重算／修改母標籤、套用調整路徑或宣稱其餘期間沒有公司行動。全域公司行動來源仍不完整，成熟目標仍是候選值；6 個缺開盤窗口仍無目標。ZIP CRC、成員集合、輸入 hash、6 筆精確因子對照、91 個 v6/v8 目標／狀態／成熟時間與不升格旗標的獨立受控讀回通過，結果在 `.pytest-owned-temp/baldr-arena-data-completion-20261108-01/readback_arena_liquid150_external_action_event_crosswalk_v4_attempt3.log`。建置器為 [build_arena_liquid150_external_action_event_crosswalk_v4.py](../../scripts/research/build_arena_liquid150_external_action_event_crosswalk_v4.py)。未寫正式資料庫、未訓練、未上傳 Colab／Drive。

## 2026-11-09 TPEx 公司行動來源缺口盤點

只讀核對 v8 因子原件、持有窗交叉表及標籤裁決清冊後，TPEx `exDailyQ` 已有 2014-01-01 至 2026-11-06 的 13/13 年度回應，共 10,846 個唯一代號／事件日候選列，因子值皆存在。Top-150 路徑中有 3,873 個精確事件鍵、7,796 筆事件—窗口連結及 7,773 個不同 `sample_id`；其中 6,183 個樣本仍被 disposition 標為 `mature_candidate_captured_factor_scope_incomplete`。這些值仍是既有 v8 的候選目標，沒有新增計算或升格。另有 788 個事件群組的權利對價狀態未知；有來源列或候選因子不等於整個公司行動來源範圍完整。

TPEx `revivt` 減資恢復交易參考價已另有 2014-01-01 至 2026-11-06 的 277 列候選包，其中 79 列屬於 Top-150 路徑代號，且已存在於 v8 因子來源成員，不重複建包。減資參考價的價格比例也不能單獨代表所有事件的持有人總報酬；退款、換股及併同現金增資條件仍須按原始事件欄位判讀。

本次本機來源盤點未找到 TPEx 歷史股票面額變更、ETF 分割或反分割的候選原件包。TPEx 官方網站有[股票面額變更預告表](https://www.tpex.org.tw/zh-tw/announce/market/change.html)、[面額變更恢復買賣參考價](https://www.tpex.org.tw/zh-tw/announce/market/change/reference.html)、[ETF 分割預告表](https://www.tpex.org.tw/zh-tw/announce/market/etf-split.html)、[ETF 分割恢復買賣參考價](https://www.tpex.org.tw/zh-tw/announce/market/etf-split/reference.html)、[ETF 反分割預告表](https://www.tpex.org.tw/zh-tw/announce/market/etf-rev-split.html)及[ETF 反分割恢復買賣參考價](https://www.tpex.org.tw/zh-tw/announce/market/etf-rev-split/reference.html)查詢頁。官方說明把面額換股率定義為變更前／後面額比（亦等於變更後／前股數比），並以停止交易前收盤價除以換股率形成恢復買賣參考價；ETF 分割／反分割頁也提供分割率與參考價公式。這些公式可界定後續候選欄位，但查詢頁存在不等於歷史原件已捕獲；不能用價格跳動後的參考價反推精確股數比，也不能把未命中事件視為無行動或因子 1。

**同日後續補記**：稍後保存的 TPEx 恢復買賣參考價來源包找到 14 筆面額變更事件候選，其中 `5314/2025-03-31` 精確命中 Top-150 的 7 個持有窗。這使「尚無任何 TPEx 面額變更原件」只適用於上述盤點時點；不代表 2014–2026 歷史面額變更、ETF 分割／反分割已完整收集。該事件的 source archive、原始回應 hash 與來源列 ID 記於下方重算候選旁表。

在這些 TPEx 行動類型原件及事件條款完成交叉對帳前，保持 `source_action_coverage_complete=false`、`label_comparability_gate_passed=false`；既有 `decision_at` 與 `label_available_at` 仍是競技場切分與標籤成熟欄位，不用來源擷取時間替代。此次盤點沒有修改 v8／E0–E3 v2、正式資料庫或標籤，未訓練及上傳 Colab／Drive。

## 2026-11-09 Top-150 公司行動／標籤裁決清冊 v1

為了在競技場使用資料前逐列看清成熟候選標籤、捕獲到的公司行動、原始 OHLC 路徑與外部事件證據，新增唯讀 disposition sidecar；父 v8、公司行動因子與標籤均未修改。ZIP 位於 `output/ml_arena_liquid150_action_label_disposition_20261109_v1/arena_liquid150_action_label_disposition_v1.zip`，SHA-256 `564494e96329c63041e7387c5ac9de2da450a5ae8a177945fd3884f1a1fb46b1`，大小 9,314,300 bytes。父 v8 SHA-256 綁定為 `f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103`。

| 清冊項目 | 讀回結果 |
|---|---:|
| 樣本列／唯一 `sample_id` | 453,450／453,450；與父 v8 順序逐列對齊。 |
| 原樣複製的成熟候選目標值 | 439,927；`decision_at`、`label_available_at`、狀態及 bp 值均逐列與父包一致，沒有重算。 |
| `label_disposition` 互斥分類 | 406,724 無捕獲事件且來源範圍不完整；32,354 有捕獲事件但來源／因子範圍仍未閉合；85 命中 TWSE 補充事件、保留條款複核；634 行動或事件日 bar 未解；130 權利對價未知；另有 7,690 權利對價排除、2,683 缺個股端點、3,150 未成熟。 |
| 外部 TWSE 事件證據 | 91 個樣本—事件列，其中 85 列的父標籤狀態為成熟候選；候選價格比例仍未套用。 |
| 原始 OHLC 持有窗 | 424,251 列完整正 OHLC；29,199 列不完整／未知，其中 26,049 列缺列或 OHLC 不完整／無效、3,150 列超出已捕獲日曆。完整度不代表除權息還原或可成交。 |

清冊每列保留父標籤狀態與目標值、公司行動狀態、原始 OHLC 完整度、外部事件候選及各自的納入／排除理由。`no_captured_event_does_not_prove_no_action=true` 的列只表示封存來源沒有捕獲到事件，不能推成無公司行動或調整因子為 1。互斥裁決桶使用固定優先序；其他品質旗標可以重疊，不應相加當成互斥分群。

本清冊只改善樣本分流與標籤缺口定位，不產生還原總報酬標籤，也不提升資料資格：`source_action_coverage_complete=false`、`label_comparability_gate_passed=false`、`p1_portfolio_performance_eligible=false`、`net_return_computable=false`。獨立受控讀回核對封裝／members 雜湊、453,450 個唯一樣本、父包時間及目標逐列一致、狀態計數與外部事件持有窗；收據為 `output/ml_arena_liquid150_action_label_disposition_20261109_v1/build_receipt.json` 與 `.pytest-owned-temp/baldr-arena-data-completion-20261108-01/action_label_disposition_independent_readback_v1.json`。建置器為 [build_arena_liquid150_action_label_disposition_v1.py](../../scripts/research/build_arena_liquid150_action_label_disposition_v1.py)。未寫正式資料庫、未訓練或上傳 Colab／Drive。

## 2026-11-09 Top-150 停復牌事件候選旁表 v2

為補充競技場持有路徑的停復牌事件線索，另建獨立旁表，不修改 v8 標籤、原始日價路徑或正式資料庫。封包位於 `output/ml_arena_liquid150_observed_halt_resume_crosswalk_20261109_v2/arena_liquid150_observed_halt_resume_crosswalk_v2.zip`，SHA-256 `64cd19401796e1b106a47b37719107884461afc57423edf0a7e195bfe67b810b`，大小 614,870 bytes；父 raw-path ZIP SHA-256 綁定為 `1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd`。

| 覆蓋項目 | v2 回讀結果 |
|---|---:|
| TWSE／TPEx 停復牌來源事件 | 3,354／76，共 3,430 筆；其中停牌 1,719、復牌 1,711 |
| 來源涵蓋 | manifest 的 2025、2026 年年度覆蓋檢查均通過；TWSE 事件日期為 2025-02 至 2026-08，TPEx 為 2025-03 至 2026-08 |
| 樣本窗口代號／日期候選列 | 392 列、199 個不同 `sample_id` |
| 候選列對應的成熟父標籤狀態 | 362 列；只表示候選 join 命中的父列狀態，沒有重算標籤 |
| 日級可交易狀態完整性 | `daily_tradability_status_complete=false` |

來源 manifest、canonical events 及 raw index 均以雜湊固定；來源時間戳明示 `+08:00`，v2 取台灣日期並保留原時間。交叉表按 `symbol + Taiwan-local date` 形成樣本窗口候選，raw-price-path 不含市場 venue，因此未做 venue 驗證；不能把日期命中解讀成同市場事件。事件時間只保留，不推定其盤中生效時點。未命中事件、窗口外事件或來源未涵蓋期間一律仍為 unknown，不補成「當日正常交易」。

因此，v2 只提供 2025–2026 觀察到的停復牌來源事件候選，不等於完整逐日停牌、漲跌停、可成交或成交成本資料；不能用來解除投組績效資格限制，也不作模型特徵或標籤。舊 v1 未固定來源 manifest 檔案雜湊與逐來源事件筆數，且未充分限制輸出路徑及 venue／時間語意，已由 v2 取代，不應使用 v1。v2 建置收據與獨立封裝讀回均通過；Luna 靜態複核未發現阻塞項。未寫正式資料庫、未重算父標籤、未訓練或上傳 Colab／Drive。

## 2026-11-08 官方現況名錄與 2014–2026 終止事件身份候選包 v3

官方來源原件已收於 ignored `output/historical_issuer_denominator_research/arena_issuer_identity_candidates_20261108_v3/`。候選 ZIP SHA-256 為 `0467234940e5ef6f1e0ba0c7cc7feccd0fe8faed3b8d2a2ecacc025dc139e876`；封裝內含 TWSE／TPEx 現況名錄 1,996 列，以及 2014–2026 年 TWSE／TPEx 終止事件 210 列。2014–2023 年共 179 筆終止事件（TWSE 83、TPEx 96）；全期間為 TWSE 93、TPEx 117。來源收集收據記錄 28 個來源請求均回應 HTTP 200，並對 TPEx 部分分頁來源核對 4 頁。資料不是歷史完整名錄；現況名錄報表日分別為 TWSE 2026-11-07、TPEx 2026-11-08。

| 身份候選包內容 | 數量／狀態 | 判讀限制 |
|---|---:|---|
| TWSE／TPEx 現況名錄 | 1,099／897 列 | 只有目前名錄中的代碼 episode 與掛牌日；不能回推更早 episode。 |
| 官方終止事件 | 210 列；2014–2023 為 179 列 | 事件候選不是完整上市櫃分母；不含所有歷史掛牌起日、轉板、重新掛牌、代碼重用、證券種類或每日交易狀態。 |
| 父身份候選列 | 453,450 列 | 封包綁定 v5 父 ZIP SHA-256 `e9cb89b591f818c2585a5528759ae964e1d4455c7547db69415e10efbe6fd70a`；未證明與目前 v8 的逐列身份 sidecar 可直接互換，使用前須檢查精確 sample/key 對應。 |
| 現況掛牌日覆蓋決策列 | 431,896 列 | 只表示目前 episode 掛牌日涵蓋決策日，不等同完整歷史證券主檔。 |
| 早於目前 episode 掛牌日 | 3,361 列 | 歷史身份保持 unknown，不以現況掛牌日回裁。 |
| 有唯一終止市場但無掛牌起日 | 17,175 列 | 可作終止事件候選追查，不能建立完整 episode。 |
| 無精確現況名錄或終止代碼匹配 | 1,018 列 | 市場／身份仍 unknown。 |

因此，2014–2023 的終止事件來源不必重抓；後續缺口應聚焦在掛牌起始與證券 episode 沿革，以及可將事件鍵可靠對回樣本代碼／市場的身份模型。此包父版是 v5，沒有改 v8、標籤或樣本資格；不應將其事件數稱為歷史下市櫃名錄已完整，也不可把事件 metadata 當作模型特徵。建置收據的獨立讀回確認封裝 CRC、3 個成員 hash 與 453,450 父列未變；沒有寫正式資料庫、訓練或上傳 Colab／Drive。

## 2026-11-09 TPEx 2014–2026 停復牌歷史原始候選包 v2

TPEx 歷史查詢已按年度 `date=2014..2026`、類別參數 `cate=1` 保存 13 份原始 JSON 回應；官方入口為[歷史停復牌查詢](https://www.tpex.org.tw/zh-tw/announce/market/halt/historical.html)，API 目錄為[TPEx OpenAPI](https://www.tpex.org.tw/openapi/)。封包位於 ignored `output/ml_arena_tpex_halt_resume_history_20261109_v2/arena_tpex_halt_resume_history_2014_2026_v2.zip`，SHA-256 `6ada0b56e09b53d777d432951fdc62acc7279119cd40b368721e1d0a60e202db`，大小 24,529 bytes。它是逐年事件原件包，不是每日交易狀態表。

| 回讀項目 | 數量／結果 | 判讀 |
|---|---:|---|
| 年度 HTTP 200 與 schema 檢查 | 13/13 | 只證明各年查詢回應與本次固定結構契約相符，不證明來源歷史完整。 |
| 原始來源資料列 | 1,416 列 | 2014–2019 共 1,194 列；2020–2026 共 222 列。原始 JSON bytes 與每年 SHA-256 留存。 |
| 2014–2019 舊 schema | 1,194 列 | 回應欄名只有 7 欄，但每列有 8 個值；不補欄、不重排，也不計算事件日期／類別，這些欄位位置保留 unknown。 |
| 2020–2026 標準 schema | 222 列 | 標頭與每列都有 8 欄；依欄名對應核得 111 列含暫停日期、111 列含恢復日期。這些是回應列數，不是唯一停牌區間數。 |
| 日級可交易狀態 | `false` | 未推定停牌區間、未命中即正常、漲跌停鎖死、是否有成交或委託可成交。 |

本包尚未與 v8 樣本路徑做窗口 join，也未改標籤、父矩陣或正式資料庫。只代表官方年度端點原件已捕獲；不可用來宣稱 2014–2026 全歷史停復牌來源完整。獨立讀回核對 ZIP CRC、13 個原件與 manifest 雜湊、年度列數及舊／新 schema 分流共 149 項，通過；使用的收集器為[TPEx 年度原件收集器](../../scripts/research/capture_arena_tpex_halt_resume_history.py)。

首次 v1 封包 SHA-256 `0caba20411bae76fb4dcacfc96ed888b4efb7f92f5ecac7d3feab5e5d3e1c695` 已由 v2 取代其衍生欄位統計判讀：v1 原始 bytes 保留，但 2014–2019 的事件日期／類別索引統計不可沿用。v2 收據與品質報告有記錄此 supersession。未寫正式資料庫、未重算父標籤、未訓練或上傳 Colab／Drive。

## 2026-11-09 TPEx 2020–2024 停復牌窗口候選旁表 v1

為了把已保存的 TPEx 歷史原件接到競技場持有窗，另從上述年度原件包的標準 schema 區段建立獨立候選旁表；不重抓來源、不修改原件。封包位於 ignored `output/ml_arena_tpex_halt_resume_window_candidates_20261109_v1/arena_tpex_halt_resume_window_candidates_v1.zip`，SHA-256 `65e817b68e9415d67db7545da6495d31b826f262619f205651bae13118dcfc30`，大小 63,513 bytes。來源原件包 SHA-256 為 `6ada0b56e09b53d777d432951fdc62acc7279119cd40b368721e1d0a60e202db`；父逐日價格路徑 ZIP SHA-256 為 `1c9f32db463e7b39930ccdc161f115190f7ff73519a7b3966bcc851d53798cd`。建置器為[TPEx 停復牌窗口候選旁表建置器](../../scripts/research/build_arena_tpex_halt_resume_window_candidates_v1.py)。

| 檢查 | 結果 | 判讀 |
|---|---:|---|
| 正規化來源事件 | 146 列（73 暫停、73 恢復） | 僅使用 2020–2024 有標準 8 欄 schema 的列；不解析 2014–2019 舊 schema。 |
| 事件日期 session 對應 | 146/146 為 exact TAIEX session | 這是日期映射，不證明個股 venue、事件盤中生效時間或樣本當時可得時間。 |
| 與持有窗有交集的來源事件列 | 20 列 | 只代表該事件日期落入至少一個持有窗。 |
| 代號／樣本窗口事件候選 | 285 列、146 個不同 `sample_id` | 暫停事件匹配 146 列、恢復事件匹配 139 列；不是停牌區間數或每日狀態列。 |
| 日級可交易狀態 | `false` | 沒有推定停牌區間、未命中即正常交易、成交限制或成本。 |

ZIP CRC、成員集合、來源原始 payload bytes／hash、146 列正規化事件與 285 列窗口 join 均經獨立讀回核對。此旁表沒有 venue 驗證、盤中影響推論、歷史 available-at 證據，也沒有新增模型特徵、改動標籤／父矩陣或正式資料庫；它目前是獨立 companion，未加入 E0–E3 v2 manifest。後續若用於持倉路徑研究，應在新的 run manifest／bundle 版本明確綁定此 ZIP hash；不能藉此宣稱完整日級可交易性或淨績效資格。未訓練或上傳 Colab／Drive。

## 2026-11-09 E0–E3 跨市場競技場輸入包 v2

依更新後的跨市場競技場計畫，將 v8 台股母包、Yahoo 日期級特徵及逐樣本公司行動／標籤裁決表封裝成一個本機只讀候選包，並在 manifest 綁定持倉路徑及事件旁表的 companion ZIP hash。資料包位於 ignored `output/ml_arena_cross_market_e0_e3_input_bundle_20261109_v2/arena_cross_market_e0_e3_input_bundle_v2.zip`，大小 46,756,769 bytes，SHA-256 `4ced7847f4dfbbc5e90f112d9ec80332339300c7b1c9aa42c60cd0758179b2b6`。建置器為 [build_arena_cross_market_input_bundle_v2.py](../../scripts/research/build_arena_cross_market_input_bundle_v2.py)；直接封裝讀回與獨立逐列讀回均通過。

| 契約／覆蓋 | v2 封包結果 |
|---|---:|
| 模型矩陣 | 453,450 列、1,126 個代號、3,023 個台股決策日；30 個 E0–E3 數值特徵，全部列均無特徵空值。 |
| 可配對的特徵候選列 | 439,927；E0、E1、E2、E3 各組列數及有序 `sample_id` hash 相同，跨組無特徵覆蓋損失。 |
| 標籤合格列 | **0**；439,927 列仍是父 v8 的成熟候選目標值，沒有任何一列通過 row-level 價格可比性資格。 |
| 完整樣本稽核 | 453,450 列，保留 `label_disposition`、納入理由、實際 `label_available_at`、raw-path 與公司行動品質旗標；稽核欄不在模型特徵 allowlist。 |
| Yahoo 來源稽核 | 3,023 個決策日，來源交易日／時間戳／hash／age／availability 與 PIT 狀態分開保留；該批特徵仍是 date-aligned exploratory / not PIT。 |
| 延後成熟時間檢查 | 1 列的 `label_available_at` 晚於預期出場日 09:05；時間切分必須使用該列實際成熟時間，不能只用理想標籤期限。 |

v2 明確分開兩個 gate：`paired_e0_e3_feature_candidate=true` 表示成熟父目標候選與 E0–E3 特徵可配對；`paired_e0_e3_label_eligible=true` 才表示標籤可用於合格比較。本包後者為 0。成熟候選裁決計數為：406,724 列未捕獲行動且來源範圍不完整、32,354 列捕獲因子但來源／因子範圍未閉合、85 列需複核 TWSE 事件條款、634 列行動或事件日 bar 未解、130 列權利對價仍未知。另有 7,690 列權利對價未知而排除、2,683 列缺個股端點、3,150 列未成熟。未捕獲事件不表示沒有行動，也不代表因子為 1；父標籤原樣保留，沒有套用還原因子或重算。

為回應更新計畫的持倉路徑／成本後績效層，manifest 另綁定 raw 日價路徑 v1（`1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd`）、行動路徑交叉表 v2（`ccd5bf840cd10ede355b9929c2e5db0933f839616569ca02b1eac0f35422c1dc`）、TWSE 外部行動 crosswalk v3（`68d961d904b72c30caf8293e3e4f037ff6ec1f708d36ba1fe4be5a617ce18de8`）及觀察停復牌 crosswalk v2（`64cd19401796e1b106a47b37719107884461afc57423edf0a7e195bfe67b810b`）。這些 companion 是分開封包，未複製進模型矩陣；綁 hash 只讓後續載入能辨認版本，不會補齊原始路徑。公司行動未完整套用、日級可交易狀態與成本不完整，因此 `portfolio_path_qualified=false`、`daily_tradability_status_complete=false`、`net_return_computable=false`、`p1_portfolio_performance_eligible=false`。Top-150 仍非歷史台灣 50／中型 100 成分母體，issuer episode 與 ETF／TDR 身份切片也未完整。

更早的跨市場輸入包 v1 SHA-256 `837a600c8bf02f68e670bbf0349561f3ddaf9d88ebd2ed2b8b4de6bbc852dcb8` 保留作版本追溯；載入時使用 v2，因 v2 將舊 `paired_e0_e3_eligible` 欄位改成明確的 feature-candidate 與 label-eligible 雙 gate，並加入 companion package hash。v2 仍只支持限定候選資料檢查／研究探索，不是合格訓練標籤、正式 OOS、portfolio performance 或上傳授權。未訓練、未上傳 Colab／Drive、未寫正式資料庫。

## 2026-11-09 W1/W5 日期級市場狀態候選旁車 v1

為新版規格的後續 W1 體制辨識與 W5 市場條件預備資料，另建一份**不併入首輪 E0–E3** 的日期級旁車：`output/ml_arena_w1_w5_market_regime_sidecar_20261109_v1/arena_w1_w5_market_regime_sidecar_v1.zip`，ZIP SHA-256 `39e9203328ce66be050d6af7eea040be005593c282ceb3754569cc06a7d60e6d`，大小 68,217 bytes。建置器為[W1/W5 日期級市場狀態旁車建置器](../../scripts/research/build_arena_w1_w5_market_regime_sidecar_v1.py)。

| 檢查 | 結果 |
|---|---:|
| 一列／決策日 | 3,023 列，3,023 個唯一日；日期與 v8 及 E0–E3 v2 的集合完全相同。 |
| 原始 v8 截面 | 453,450 列；每個決策日恰有 150 列，4 個既有 TAIEX 市場欄在日內截面完全一致，沒有重複計數或日內值衝突。 |
| 市場價量欄 | TAIEX 20 日報酬、20 日實現波動、60MA 市場寬度及 60 日報酬，3,023 日皆有值。 |
| BFI82U 外資 20 日 z 欄 | 舊制 `market_foreign_legacy_net_amount_20d_z_milli_lag1` 有 913 日、缺 2,110 日；拆分制 `market_foreign_ex_dealer_net_amount_20d_z_milli_lag1` 有 2,091 日、缺 932 日。制度期間各自保留，沒有拼接成單一序列，也沒有將缺值補零。 |
| 讀回 | ZIP CRC、四個成員、資料列雜湊、父 v8／E0–E3 hash、日期鍵、來源值逐欄一致檢查全部通過；獨立讀回收據在 `.pytest-owned-temp/baldr-arena-data-completion-20261108-01/arena_w1_w5_sidecar_independent_readback.log`。 |

旁車來源為 v8 內的 BFI82U 市場級旁表，來源報表日僅按下一 TWSE 交易日對齊；`available_session_date` 等於決策日仍不代表報表在 15:00 Asia/Taipei 前已發布。所有 3,023 列的 `bfi_cutoff_eligibility` 為 `unknown_intraday_publication_time`，整份旁車 `pit_qualified=false`。因此這是 W1/W5 欄位準備，不是可直接投入符合時序契約的訓練特徵。W5 的歷史市值分位欄仍缺；W3 風險標籤、完整可比報酬標籤、成本與成交狀態也沒有因此補齊。E0–E3 v2 的 0 筆合格標籤狀態不變；未改 v8、E0–E3 或正式資料庫，未訓練、未上傳 Colab／Drive。

## 2026-11-09 公司行動裁決旁表 v3 與 E0–E3 輸入包 v3

依最新競技場計畫重新核對既有輸入。E0–E3 首輪特徵矩陣、Yahoo 日期旁表、成熟候選目標、日期鍵與配對樣本都不需重算；需要修正的是 v2 action/label audit 的分類。TPEx 精確對帳顯示原 v1 `mature_candidate_rights_consideration_unknown` 的 130 筆成熟樣本，其所有未知權利群組均逐一吻合 v8 解析證據，目標值、標籤狀態及成熟時間也逐列相同；其中 38 筆另有尚未解決的行動／事件日 bar，v2 卻仍把它們留在權利未知桶。v3 保留原權利未知計數，另記解析後剩餘數，並依其他阻塞重新分類。

**逐樣本 action/label disposition v3** 位於 ignored `output/ml_arena_liquid150_action_label_disposition_20261109_v3/arena_liquid150_action_label_disposition_v3.zip`，SHA-256 `f01962fd52cd4d0bd2eff64123486a84e5cca79a7191f1dec3a3862b49d23deb`，大小 9,379,649 bytes；建置器為[disposition v3 建置器](../../scripts/research/build_arena_liquid150_action_label_disposition_v3.py)。453,450 列、順序與父 v1 ledger 欄位逐列讀回一致；只改 130 筆成熟樣本的 `label_disposition`，並新增 7 個 exact TPEx resolution audit 欄位。

| v3 分類／檢查 | 列數 | 判讀 |
|---|---:|---|
| TPEx 權利群組精確解析、沒有其他未解行動／bar | 92 | 改列 `mature_candidate_tpex_resolved_rights_event_global_scope_incomplete`；仍受全域來源範圍不完整限制。 |
| TPEx 權利群組精確解析、另有未解行動／bar | 38 | 改列既有 `mature_candidate_action_or_event_bar_unresolved`，不再誤稱權利未知。 |
| 精確匹配事件群組 | 133 | 對應 8 個已列明的 TPEx 代號／事件日鍵；包含 130 筆成熟樣本及 3 筆缺個股開盤、仍排除的樣本。 |
| 成熟候選目標、狀態與時間逐列符合父資料 | 130 | v8／v1 目標值未重算、調整因子未套用、`label_available_at` 未更動。 |
| 合格標籤 | **0** | `source_action_coverage_complete=false`、`label_comparability_gate_passed=false` 仍成立。 |

原 disposition v2 ZIP（SHA-256 `5bccc39a4a628731d61d5005495480c683c64822e58e6985d97907f8e3b7984b`）保留作追溯，不作最新版；其 38 列錯誤留在權利未知桶，雖然新增解析後欄位已顯示剩餘權利群組為 0。v3 不改父 v8、父目標值或正式資料庫。

新版 **E0–E3 跨市場候選輸入包 v3** 位於 ignored `output/ml_arena_cross_market_e0_e3_input_bundle_20261109_v3/arena_cross_market_e0_e3_input_bundle_v3.zip`，SHA-256 `36d4686b1f0ad37f915c949bcd68886aedd7ce56fa1441318b68bee67e14e3de`，大小 47,037,345 bytes；建置器與固定輸入 loader 分別為[輸入包 v3 建置器](../../scripts/research/build_arena_cross_market_input_bundle_v3.py)及[輸入包 v3 loader](../../colab_distribution/baldr_arena/cross_market_v3_loader.py)。

| 檢查 | v3 結果 |
|---|---:|
| 全體樣本／模型矩陣 | 453,450 列；矩陣列、欄、值及有序 `sample_id` 與 v2 逐列相同。39 欄中仍為 30 個 E0–E3 數值特徵；無特徵空值。 |
| E0–E3 共同特徵候選 | 各組仍為 439,927 列；日期交集、feature allowlist、各組 hash 與 v2 相同。 |
| Yahoo 來源追溯 | 3,023 列，逐列來源欄位與 v2 相同；依舊 date-aligned exploratory / not PIT。 |
| 樣本 audit | 453,450 列；新增 7 個 TPEx resolution 欄，舊共同欄位順序與值相同，只有 130 筆 `label_disposition` 改類。 |
| label-eligible | **0**；v3 仍不具合格標籤或真實資料訓練資格。 |
| companions | hash 綁定 5 份：raw OHLCV path、action path crosswalk v2、TWSE action crosswalk v3、TWSE factor identity reconciliation v4、halt/resume crosswalk v2。 |

v3 與 v2 的獨立逐列比對收據原指向本機暫存檔 `.pytest-owned-temp/baldr-arena-data-completion-20261108-01/cross_market_bundle_v3_independent_readback.json`；目前工作樹中找不到該原始檔，本輪未重建或以其他文件替代其內容。另加入 TWSE v4 身分對帳只供稽核，沒有把 6 個來源／因子身分命中擴大解讀為完整公司行動覆蓋。W1/W5 日期旁車仍為獨立候選輸入、不併進首輪；其 BFI 盤中可得時間未知、W5 歷史市值分位缺失。W3 風險標籤與 W6 成熟 OOF 輸入未備妥；raw path 仍未還原公司行動，日級可交易狀態、交易限制、成本及可比 benchmark 也未閉環。Top-150 不是歷史台灣 50／中型 100 成分母體。所有資料仍在本機，未訓練、未上傳 Colab／Drive、未寫正式資料庫。

## 2026-11-09 TPEx 面額變更標籤重算候選旁表 v1

依更新後的跨市場 Arena 計畫複核 E0–E3 v3：首輪模型特徵、共同日期鍵及 E0–E3 消融組不需增加欄位；但共用標籤有一個重大修正。TPEx 官方事件原件明示 `5314` 在 `2025-03-31` 面額由 NT$10 改為 NT$0.5、換股率為 20；精確價格尺度因子為 `0.05 = 0.5 / 10 = 1 / 20`。v8 與 E0–E3 v3 先前沒有此事件因子，因而有 7 個跨越事件且已成熟的 20-session 標籤被錯誤價格跳空污染。

新增隔離的 target-only 候選包：`output/ml_arena_tpex_par_value_revaluation_20261109_v1/arena_tpex_par_value_revaluation_v1.zip`，SHA-256 `844d2d26424f40ca8fff1ab234858cf7ff7360d2a154e939b8f048b3a8617ad2`。建置器為[TPEx 面額變更重算候選建置器](../../scripts/research/build_arena_tpex_par_value_revaluation_candidates_v1.py)。建置先重現父 v8 標籤，再以精確面額比例重算個股端點；benchmark 仍沿用父包的 TAIEX TRI 開盤代理，標籤成熟時間逐列原樣保留。

事件證據來自 TPEx 官方[面額變更恢復買賣參考價查詢](https://www.tpex.org.tw/zh-tw/announce/market/change/reference.html)。原件包 SHA-256 `2de7ac63af259c2332dd042e1142eb8ffdd17ac437a4bf243f648db37ba76d23`，事件／窗口包 SHA-256 `6a6e07a5f6ac075358858c158cb2b4040401aa672dd2104eccc385a2197ebbd5`；精確來源列 ID `sha256:9f9b380ce609cdf7ad11d3ed970a06aee3855da2fd8496d1fbd792dd60f04903`，原始年度回應 SHA-256 `02e89a1cc0fc0bb0d4a3f14e797ca5d12ae712528330b99c0d0bf324fec57f8d`。14 筆事件候選來自 39 組來源／年度回應；只有 1 個事件命中本 Top-150，故這不能當作來源全集已完整的證明。

| sample_id | 原父標籤（bp） | 面額修正候選（bp） | 差值（bp） | `label_available_at` |
|---|---:|---:|---:|---|
| `observed-5314-2025-02-27` | -8,486 | 8,322 | 16,808 | 2025-03-31 09:05 +08:00 |
| `observed-5314-2025-03-03` | -8,348 | 9,744 | 18,092 | 2025-04-01 09:05 +08:00 |
| `observed-5314-2025-03-04` | -8,389 | 10,428 | 18,817 | 2025-04-02 09:05 +08:00 |
| `observed-5314-2025-03-07` | -7,635 | 2,185 | 9,820 | 2025-04-09 09:05 +08:00 |
| `observed-5314-2025-03-10` | -7,744 | 2,261 | 10,005 | 2025-04-10 09:05 +08:00 |
| `observed-5314-2025-03-11` | -7,992 | 1,426 | 9,418 | 2025-04-11 09:05 +08:00 |
| `observed-5314-2025-03-12` | -8,231 | 2,747 | 10,978 | 2025-04-14 09:05 +08:00 |

這是 7 列精確事件修正，不是全市場標籤資格通過：`source_action_coverage_complete=false`、`label_comparability_gate_passed=false`，旁表 `candidate_label_eligible_rows=0`。E0–E3 v3 ZIP 保持不可變且其 7 個目標值仍是舊值；任何新凍結資料包都必須按 `sample_id` 明確接入本旁表，或明確排除此 7 列，並繼續保留其非 eligible 狀態。未重建特徵矩陣、未修改父 v8／E0–E3 v3／正式資料庫，也未訓練或上傳 Colab／Drive。獨立逐列重算收據：`.pytest-owned-temp/baldr-arena-data-completion-20261108-01/readback_tpex_par_value_revaluation_v1_retry1.log`。

## 2026-11-09 E0–E3 跨市場 Arena 輸入包 v4

為落實上節的精確標籤修正，建立不可變 v4 候選輸入包：`output/ml_arena_cross_market_e0_e3_input_bundle_20261109_v4/arena_cross_market_e0_e3_input_bundle_v4.zip`，SHA-256 `a5d41503ebf2c871fb8a8e56f52ee1c6174efff44f1621f206f11f7951b36104`，大小 48,923,363 bytes。建置器為[輸入包 v4 建置器](../../scripts/research/build_arena_cross_market_input_bundle_v4.py)；v3 父包 hash 為 `36d4686b1f0ad37f915c949bcd68886aedd7ce56fa1441318b68bee67e14e3de`，5314 target-only 重算旁表 hash 為 `844d2d26424f40ca8fff1ab234858cf7ff7360d2a154e939b8f048b3a8617ad2`。v4 只將 7 筆精確面額事件修正按 `sample_id` 接入目標欄，保留父標籤成熟時間、audit／source audit 與全部 E0–E3 特徵；v3 與 v8 父包仍不可變。

| 契約／覆蓋 | v4 結果 |
|---|---:|
| 模型矩陣 | 453,450 列、1,126 個代號、3,023 個決策日、30 個模型特徵；資料列數與特徵集合不變。 |
| E0–E3 特徵配對候選 | 各組 439,927 列；各組有序 `sample_id` 雜湊一致。 |
| 套入精確 TPEx 面額修正 | 7 列；2025-02-27 至 2025-03-12 的 `5314` 樣本，候選值與原值詳見上節。 |
| 其餘父目標狀態 | 453,443 列的目標值／狀態維持父版；全部 `decision_at`、`label_available_at` 與成熟狀態保留。 |
| 合格標籤 | **0**；`source_action_coverage_complete=false`、`label_comparability_gate_passed=false`。 |
| 實驗狀態 | 僅本機研究候選輸入包；未訓練、未上傳 Colab／Drive、未寫正式資料庫。 |

建置收據為 `output/ml_arena_cross_market_e0_e3_input_bundle_20261109_v4/build_receipt.json`。獨立串流讀回收據為 `.pytest-owned-temp/baldr-arena-data-completion-20261108-01/cross_market_bundle_v4_independent_readback.json`；已核對 ZIP CRC／成員與雜湊、v3 父包及 5314 旁表雜湊、453,450 列逐列模型值（僅上述 7 個目標值有差異）、audit 時間欄與來源 audit、共同特徵樣本鍵及 0 筆 label-eligible。v4 將 v3 的 7 個舊標籤問題修正為候選值，但沒有解除全域公司行動來源覆蓋缺口，也沒有使其餘候選標籤取得可比性資格；不能將 439,927 筆配對特徵候選視為可訓練標籤。

### R lane、正式標籤與後續工作的阻塞範圍

| 範圍 | 目前狀態 | 對工作的影響 |
|---|---|---|
| E0–E3 本機 R-lane 候選資料包 | **已交付 v4**；453,450 列、30 個特徵、3,023 日、439,927 個共同特徵配對候選；7 筆 5314 目標已修正。 | 可供明確標成 exploratory / not PIT 的本機資料載入與敏感度探索；不代表標籤合格或真實資料 runner 已驗收。 |
| 真實資料 R-lane 實驗執行 | **未執行**；repo runner 仍只有 synthetic-demo，實驗契約／fold／評分與 checkpoint 流程未完成。來源用途狀態仍逐來源保留。 | 阻塞用 repo 現有 Colab runner 執行真實資料實驗；不阻塞 v4 封裝、schema 讀取或缺口盤點。 |
| 正式可比標籤 | **0 列合格**；全域公司行動來源覆蓋及 label-comparability gate 均為 false。成熟候選列中 406,724 列沒有捕獲事件、32,354 列有因子但來源範圍仍未閉合；另有 85 筆 TWSE 事件候選。 | 阻塞正式標籤宣稱及正式 P-lane 解讀。R-lane 若使用候選目標，須明確標成 exploratory 並保留缺口狀態。各數字來自不同 disposition 桶，不可外推成合格列。 |
| 缺標籤的 row-level 缺口 | 2,683 筆原缺標籤中，2,008 個窗口有雙端正開盤且沒有已捕獲行動事件；2026-11-09 精確來源 join 對已封存事件共 0 個窗口命中。另有 3 個權利／因子案例歧義、65 列／64 個股票日期鍵缺有效開盤、607 列另有不完整或不合格原因。 | 2,008 列目前沒有新事件可據以重算；來源未命中仍不證明沒有行動，不能推定因子 1。缺開盤列維持 missing。不同 disposition 粒度不可相加。 |
| 後續 W1/W5/W3/W6 | BFI 盤中可得時間未確認、W5 歷史市值欄缺；W3 風險標籤與 W6 成熟 OOF 輸入未備妥。 | 不阻塞首輪 E0–E3 矩陣；只阻塞相對應後續工作流。 |
| 投組／淨績效 | 每日 OHLCV 尚未完整公司行動還原；停復牌／漲跌停、可成交、成本與 benchmark 開盤總報酬口徑仍未閉環。 | 不阻塞特徵矩陣封裝；阻塞投組淨報酬、drawdown、MDD 與 P1 績效結論。 |
| 樣本代表性 | Top-150 是觀測流動性候選，不是歷史台灣 50／中型 100 成分母體；0050 仍需排除敏感度。 | 不阻塞限定 Top-150 探索；阻塞市場代表性結論。2025 維持 development-only，holdout 仍 unavailable。 |

TWSE TWTB8U／TWTCAU 的 21 筆候選中，6 筆精確事件命中當前樣本持有窗並形成 91 個窗口；另 15 筆未命中當前 Top-150 窗口。因此這 15 筆不是目前 R-lane 樣本的直接解鎖點，只列為擴大來源範圍的後續項目，參考價比例仍不可當作精確因子。

### 2026-11-09 2,008 個缺標籤窗口的已封存來源精確對帳

唯讀對帳輸入來自 v8 ZIP 中的 `source_recovery/open_capture_missing_label_candidates.csv`，SHA-256 `a1d0c6cf7137cf479cdd0146a69c8c0c761ffcddec3ef0f2b717e4f60ba5ce52`。依 `unique_positive_open` 進出場端點、`action_event_count_holding20=0`、`twse_action_gap_event_count=0` 及無 scoped candidate target 篩出 2,008 筆／2,008 個 `sample_id`，涵蓋 424 個代號；決策日為 2014-05-13 至 2025-07-25，最晚出場日為 2025-08-25。入口來源市場為 TPEx 1,140、TWSE 868；出口來源市場為 TPEx 1,132、TWSE 876，其中 8 個窗口跨市場。

依既有事件窗口契約，以精確代號與官方事件／生效日映射到當日或下一個 TAIEX session，再檢查 `entry_date < mapped_session_date <= exit_date`。2,008 筆全部在 action-path coverage v2 中對上且 `captured_action_event_group_count=0`。對已保存來源的結果如下：

| 已封存來源 | 原件覆蓋／候選列數 | 對 2,008 個窗口命中 | 判讀 |
|---|---:|---:|---|
| v8 已捕獲 TWSE／TPEx 公司行動因子 | 19,407 列 | 0 | 2,008 個窗口在父因子表中沒有持有期事件。因子 member SHA-256 `26b69f6e7a866ca441991d1e13bca699e8a50e168ae1aff5ad67371341a3dc8d`。 |
| TWSE `TWT49U`／`TWTAUU` | 2014-01-01 至 2026-11-06；各 13 個年度查詢、0 查詢失敗；原件分別 12,617 與 341 列 | 0 | `TWTAUU` 有 4 個重複鍵歧義群組，仍保留原判定；兩來源均已在父因子來源清冊中。 |
| TPEx `exDailyQ` | 13/13 年；10,846 個唯一事件鍵，2014 至 2026 | 0 | 已捕獲標準除權息事件原件；這次沒有任何列落入該 2,008 個窗口。 |
| TPEx `revivt` | 13/13 年；277 個唯一事件鍵，2014 至 2026 | 0 | 277 列已在父因子 member 中，不重抓。 |
| TPEx 面額變更 | 官方年度回應 39/39；14 個精確面額事件候選 | 0 | 另有 7 個已知 5314 樣本窗口，與本 2,008 列交集為 0；ETF 分割／反分割年度回應為 0 列。 |
| TWSE `TWTB8U`／`TWTCAU` | 21 個參考價事件候選 | 0 | 此 21 件在另一份 Top-150 交叉表形成 91 個窗口，但不在本 2,008 列中；參考價比例仍非最終因子。 |

因此，這次對帳沒有發現可由現有原件補接的事件列，沒有重算標籤，也沒有新增 label-eligible 樣本。它排除了目前這批來源中的鍵值漏 join，**不證明標的在持有期內沒有公司行動**；公司行動來源覆蓋與 label-comparability gate 仍為 `false`。逐窗口 QA 清冊為 `.pytest-owned-temp/baldr-arena-data-completion-20261108-01/two_thousand_eight_action_source_reconciliation_v2.csv.gz`，SHA-256 `ad98fdd1fad7499b1751d94be0c58cd962f271dfd780e234075a39d5e7c6a93e`；摘要與來源雜湊為同目錄 `two_thousand_eight_action_source_reconciliation_v2.json`。後續不重複掃描同一批原件；高優先工作改為分解剩餘權利對價未知與缺開盤欄位，確認原始欄位可否精確結算，或指出真正缺少的官方欄位／來源。v4 特徵矩陣無需重建。

### 2026-11-09 權利對價未知事件的原件欄位對帳

以 v8 的 `rights_unknown_sample_events.csv.gz` 與最新 disposition v3 唯讀對帳，未重算目標。7,690 個權利未知樣本列對應 7,697 個樣本－事件配對、505 個來源事件；多出的 7 組配對來自同一持有窗命中兩個事件。所有 505 個事件都已有價格調整因子、前收盤與參考價，因此目前卡點是權利現金／股數／認購條款及總報酬計算依據，不是缺價格比例因子。

| 來源 | 事件／配對 | 已保存欄位 | 仍缺或未解欄位 | 對下一步的意義 |
|---|---:|---|---|---|
| TWSE TWT49U「權」 | 148／2,310 | 權／息類別、合計權值+息值、前收盤與參考價 | 權值與息值拆分、現金股利、配股數、認購股數／價格及持有人配額。原始 13 個年度回應中，144 個事件／2,268 個配對有一般「詳細資料」查詢鍵；4 個事件／42 個配對沒有鍵。鍵只代表查詢入口，尚未逐件確認可取得條款。先前文件記載的 21／307 無可重現篩選依據，已撤銷。 | 對有鍵事件逐步抽取官方明細，再依欄位完整度排序；不要把鍵數當成已取得條款數。 |
| TWSE TWT49U「權息」 | 251／3,957 | 權／息類別、合計權值+息值、前收盤與參考價 | 同上，仍無法從合併權息值推出可重現的現金流與換股／認購數量。 | 不能僅以參考價比例重算。 |
| TPEx exDailyQ「除權」 | 39／564 | 現金股利、權值／息值、無償配股、現金增資／認購及承銷欄、前收盤與參考價 | 35 個事件／529 個配對缺「員工紅利轉增資」欄；其餘欄位即使存在，混合權利條款的總報酬計算仍未建立。 | 先處理有直接來源路徑的員工紅利缺欄事件；缺欄不得填 0。 |
| TPEx exDailyQ「除權息」 | 67／866 | 同上 | 52 個事件／643 個配對缺「員工紅利轉增資」欄；其餘欄位的複合條款計算仍待定義。 | 先核對官方發行人公告能否補明確的現金或股數條款；沒有證據則保留 unknown。 |

TPEx 的 87 個缺欄事件合計 1,172 個配對；另 19 個事件／258 個配對有員工紅利欄，其中 17 個明列 0、2 個非 0。缺欄值不可視為 0。v6 另有 6 個具明確換股／價格比例的 TWSE 面額或 ETF 分割事件，與這 505 個權利事件的代號／日期鍵交集為 0，不能拿來填補權利條款。

在現有 v8/v6 原件中，尚無可安全新增解鎖的權利標籤。TWSE [公開 TWT49U 計算頁](https://www.twse.com.tw/zh/announcement/ex-right/twt49u.html)提供參考價與計算公式；TWSE Data E-Shop 的[細項 TWT49U](https://eshop.twse.com.tw/en/product/detail/000000006f6a5e340170324235ff006c)與[TWT45U／TWT46U](https://eshop.twse.com.tw/en/product/detail/75b464dc6cc54247bc8aefd91f4c3407)商品列有拆分權值、息值及認購欄位，列為付費年訂閱，本任務未下單或取回。取得一般明細鍵不等於取得逐事件條款；「權息」251 個事件也尚未做明細鍵覆蓋對帳。

### 2026-11-09 TPEx MOPS 權利條款原件候選旁表 v1

對 8050／2016、5609／2021、5274／2026 三個高優先候選各查一次官方 MOPS 年度列表，並保存四份精確明細回應與 hash；另外從不可變 v8 的 `rights_unknown_sample_events.csv.gz` 逐列 join 出 **24 個樣本－事件配對**（8050 1、5609 3、5274 20），保留父包原 `label_status`、因子與參考價。旁表位於 `output/arena_mops_rights_detail_probe_20261109_v1.zip`，原始明細、查詢鍵、回應檔 hash、條款表及樣本鍵均在包內；官方入口為 [MOPS 股息及紅利／其他利益公告](https://mopsov.twse.com.tw/mops/web/t108sb19_q1)。

- **8050／2016-08-26**：MOPS 明細記載員工酬勞轉增資發行 **149,253 股**；股東盈餘轉增資每千股 37.79269800 股。TPEx `exDailyQ` 為 37.79269869 股，存在 0.00000069 股／千股的來源差異。此為 87 個 TPEx 缺欄事件中第一筆取得精確員工股數原件的候選，但尚未併入 v8，也未重算標籤。
- **5609／2021-08-27**：MOPS 明細記載盈餘轉增資 10,080,000 股、每千股 80 股；該明細沒有明確列出員工酬勞轉增資股數，故缺欄維持 unknown。
- **5274／2026-07-07**：MOPS 明細記載資本公積轉增資 3,780,268 股、每千股 100 股；該明細沒有明確列出員工酬勞轉增資股數。TPEx 數值為每千股 99.99998677 股，缺欄維持 unknown。

此旁表不改 v8／E0–E3 v4、正式 DB、標籤或成熟時間；也不以公告中未列員工股數推定為 0。8050 條款只是候選證據，仍須處理股數口徑差異與總報酬／除權調整公式；全域公司行動覆蓋及 label-comparability gates 仍為 `false`，合格標籤仍為 0。TWSE「權」組的 144 個明細鍵／2,268 個配對仍待逐件擷取與內容判讀；先前的 21／307 記錄不再作為計畫依據。

#### v2 高配對數候選延伸

另查 1815／2026 與 3363／2023 兩個各影響 20 個 v8 樣本－事件配對的候選，保存於 `output/arena_mops_rights_detail_probe_20261109_v2.zip`（SHA-256 `885760c93b94f3a3f6a11c7f5f088fcd6e483cdc444dbbb27bce54d5ac8b8b18`）。1815 的 MOPS 明細日期與 TPEx 事件日相符，確認每千股盈餘轉增資 50.00171092 股及現金股利每股 0.50001709 元，但沒有明列員工酬勞轉增資數量，欄位仍 unknown。3363 的 MOPS 股利公告明細對應 2023-06-28，與 v8 事件日 2023-10-17 不同，因此明確排除該公告；後續 v3 已從 MOPS 重大訊息分類找到 2023-08-03、09-27 與 10-06 的正確現金增資公告。v2 另逐列映射 40 個父樣本－事件鍵，父標籤狀態未變。連同 v1 共檢閱 5 個事件／64 個不同配對；只有 8050 的員工酬勞轉增資股數取得精確公告值，但尚未接入父包。

#### v3 3363 現金增資公告補證

透過官方 MOPS [重大訊息查詢](https://mopsov.twse.com.tw/mops/web/t05st01?step=1&firstin=true&year=112&co_id=3363)取得 3363／2023 的董事會決議、認股基準日公告及發行價格補充公告，封裝於 `output/arena_mops_cash_increase_3363_2023_v1.zip`（SHA-256 `43ca2270c73b6ae413fb4ba85b5a6f3f896905d37f4d7ebdf5a1eb7c3bc7e20e`）。三份公告確認總發行 10,000,000 股、原股東認購 7,500,000 股、員工現金認購 1,500,000 股、公開承銷 1,000,000 股及每股 NT$52.80；9/27 公告明載除權交易日 2023-10-17。這些金額與 TPEx `exDailyQ` 原列相符，並對回 v8 的 20 個樣本－事件配對。

此處的員工現金認購是現金增資分配，不等於 TPEx 缺少的「員工酬勞轉增資」欄；該欄仍保留 unknown，v8／E0–E3 v4、標籤、成熟時間與正式 DB 均未變。此來源補證尚未解決公司行動總報酬公式或全域比較性，也未新增 label-eligible 樣本。

#### v4 3630／2019 現金增資條款補證

另查 3630／2019-07-09 TPEx 除權事件，映射到不可變 v8 的 20 個樣本－事件配對，封裝於 `output/arena_mops_rights_detail_probe_20261109_v4.zip`（SHA-256 `33e57c8d7e9430132120922bfdb2c610b5d720da1c556787843cb36ebc0de8e1`）。兩份 MOPS 詳頁記載現金增資 25,000,000 股，其中公開承銷 2,500,000 股、員工現金認購 2,500,000 股、原股東認購 20,000,000 股，最終認購價 NT$82.80；股東權利分派表記載現金股利 0、盈餘及法定／資本公積轉增資均為 0，現金認購比率每千股 126.05861821 股。TPEx `exDailyQ` 對應列為 126.05861822 股，兩來源相差 0.00000001 股／千股。

MOPS 詳頁沒有明列員工酬勞轉增資股數；員工現金認購不等於員工酬勞轉增資，故該欄維持 unknown，不補零。20 個父樣本－事件列保留原本 `excluded_rights_consideration_unknown_in_holding_window` 狀態；沒有重算或更改目標值、因子、成熟時間、正式 DB 或 E0–E3 v4。v1–v4 共覆核六個不同 TPEx 事件及 84 個不重複樣本－事件配對；除了 8050 的員工股數有來源候選但仍有數值口徑差異，其餘五個事件的員工酬勞轉增資股數仍 unknown。這些逐事件補證不代表全域公司行動來源覆蓋或標籤可比性通過。

#### v6 3680／2023 現金增資條款補證

另查 3680／2023-10-18 TPEx 除權事件，MOPS 詳頁對應 2023-10-12 公告及 `DATE1=20231011;SEQ_NO=1;COMP=3680`，封裝於 `output/arena_mops_rights_detail_probe_20261109_v6_3680.zip`（SHA-256 `bc4b8bc2d9515bb0b79b84eaa88b3df79752b490013a656b6bd99142f91e6f0e`）。公告記載現金增資 5,800,000 股，其中員工現金認購 870,000 股、公開承銷 580,000 股、原股東認購 4,350,000 股，認購價 NT$300；參與除權股數 88,497,232 股。MOPS 原股東比率每千股 49.15408000 股，TPEx `exDailyQ` 為 49.15407976 股，差 0.00000024 股／千股。依公告股數與認購價格重建之參考價候選 377.8948660550 四捨五入至 377.89，與 TPEx 參考價一致。

擷取的 MOPS 詳頁未列員工酬勞轉增資股數；該欄維持 unknown，不能由未列出推定為 0。此事件 20 個 v8 配對仍保留 `excluded_rights_consideration_unknown_in_holding_window`；沒有重算目標、因子或成熟時間，也未寫正式 DB。連同 v1–v4 的六個事件與 84 個不重複配對，v6 累計為七個事件與 104 個不重複配對覆核；全域公司行動來源覆蓋及 label-comparability 仍未通過，合格標籤仍為 0。讀回收據：`output/tasks/baldr-arena-data-completion-20261108-01/evidence/mops_3680_rights_detail_probe_v6_readback.json`。

#### v7 9906／2024 除權公告補證

從官方 MOPS 取得 9906／2024-08-12 14:09:01（+08:00）「董事會決議除權基準日相關事宜」公告，明列除權交易日 2024-09-10、除權基準日 2024-09-16，以及資本公積轉增資發行新股 NT$18,170,100；按每股面額 NT$10 換算，對應 1,817,010 股。此公告和 TWSE 2024-09-10 事件日精確相符。原件、官方公告列表及不可變 v8 中 20 個樣本－事件鍵封裝於 `output/arena_mops_rights_detail_probe_20261109_v7_9906.zip`（SHA-256 `a8ed8dbd1876e9afe7ac63ec539603138e4046e685b540a051cd008a15f9e248`）。

公告沒有列每股配股比率或員工酬勞轉增資股數，故不以公告未載推定為 0；20 個 v8 樣本仍保留 `excluded_rights_consideration_unknown_in_holding_window`，不重算目標或成熟時間。連同 v1–v6，累計覆核八個 TWSE／TPEx 事件與 124 個不重複樣本－事件配對；仍不能外推為全域公司行動覆蓋或標籤可比性通過。讀回收據：`output/tasks/baldr-arena-data-completion-20261108-01/evidence/mops_9906_rights_detail_probe_v7_readback.json`。

#### v8 2892／2022 現金及股票股利條款補證

官方 MOPS 2022-07-20 16:20:01（+08:00）公告對應 2892／2022-08-04「除權息」事件：每股現金股利 NT$1.00、股票股利 NT$0.20，現金股利總額 NT$12,964,159,088、股票股利總額 NT$2,592,831,810；除權息交易日 8/4、基準日 8/12，現金發放日 8/25。列表、精確公告、查詢收據及 v8 的 20 個樣本－事件鍵封裝於 `output/arena_mops_rights_detail_probe_20261109_v8_2892.zip`（SHA-256 `eb16873bf6f77eaa935989e4ddc4f3ba3515da92090f6c67779abc007fcba1f9`）。

用 TWSE 事件前收盤 26.95 元及股利條款重建參考價：`(26.95 - 1.00) / (1 + 0.20 / 10) = 25.441176470588235294117647059`，四捨五入至 25.44 元，與 TWSE 公告參考價相符；v8 因子亦為 `0.9439703153988868274582560297`。這補上該事件的股東現金／股票股利與參考價公式來源，但不等於已整合其 20 個目標列；它們仍維持原排除狀態，須再核對同一持有窗的其他公司行動。公告未另外列員工酬勞轉增資欄位。父 v8／E0–E3 v4、標籤與成熟時間均未變。連同 v1–v7，累計覆核九個 TWSE／TPEx 事件與 144 個不重複配對；全域公司行動覆蓋及 label-comparability 仍未通過。讀回收據：`output/tasks/baldr-arena-data-completion-20261108-01/evidence/mops_2892_dividend_detail_probe_v8_readback.json`。

#### v9 1101／2018 除權息條款補證

TWSE 公開 TWT49U 的 2018-07-26 歷史列記載 1101 台泥前收盤 NT$45.10、參考價 NT$39.63、權值加息值 NT$5.463637，詳細鍵為 `1101,20180726`。發行人股利頁及 2017 年報記載每股現金股利 NT$1.50、股票股利 NT$1.00（以 NT$10 面額換算為每股 0.10 股），年報並記載員工酬勞未以股票發放。公式 `(45.10 - 1.50) / (1 + 1.00 / 10) = 39.636363…` 截至六位小數為 39.636363，和 TWSE 權值加息值及公布至分的 NT$39.63 參考價一致。歷史 `TWT48U` 日期查詢回傳目前預覽列，不能當歷史條款來源；查詢檔、TWT49U JSON／HTML、年報、原 403 存取回應及 20 個精確父樣本－事件鍵封裝於 `output/arena_twse_twt49u_rights_terms_1101_20180726_v1.zip`（SHA-256 `27a8d3aaf52ae0016dab884e20dcc919dd5be960065020c7f2a6de077d766595`）。

此事件的發行人條款已可核對，但不在此重算父標籤。20 個 v8 配對仍保留 `excluded_rights_consideration_unknown_in_holding_window`；沒有更改目標、調整因子、成熟時間或正式 DB，新增合格標籤為 0。連同 v1–v9，累計覆核十個 TWSE／TPEx 事件與 164 個不重複樣本－事件配對；全域公司行動來源覆蓋及 label-comparability gate 仍為 `false`。

#### v10 3016／2022 現金增資條款補證

TWSE TWT49U 的 2022-04-21 列記載 3016 嘉晶前收盤 NT$106.50、參考價 NT$106.21、權值 NT$0.280714。MOPS 2022-03-16 公告及 2022-04-14 發行價格補充公告確認現金增資 3,300,000 股、面額 NT$10、發行價 NT$82；其中 75%（2,475,000 股）由原股東認購、15%（495,000 股）保留員工認購、10%（330,000 股）公開承銷，認股基準日為 2022-04-27。官方 TWSE 參考價／前收盤比率與 v8 父因子 `0.9972769953051643192488262911` 相同。公告沒有直接列原股東每股配額比率；這項分母仍需另有來源支持。

原件、兩份精確 MOPS 詳頁、年度公告列表及 v8 的 20 個樣本－事件配對封裝於 `output/arena_twse_rights_terms_3016_20220421_v1.zip`（SHA-256 `2d242376f6b39dfadd5169b0e7fb263143049772b40f4c6954b8823f0df5e85f`）。20 個父配對仍為 `excluded_rights_consideration_unknown_in_holding_window`，未改目標、因子、成熟時間或正式 DB，新增合格標籤為 0。連同 v1–v10，累計覆核十一個 TWSE／TPEx 事件與 184 個不重複樣本－事件配對；全域來源覆蓋及 label-comparability gate 仍為 `false`。

#### v11 3016／2017 現金增資條款補證

TWSE TWT49U 的 2017-12-08 列記載 3016 嘉晶前收盤 NT$31.90、參考價 NT$31.67、權值 NT$0.229591。MOPS 2017-11-22 與 2017-12-01 公告確認現金增資 30,000,000 股、面額 NT$10、發行價 NT$29.80；80%（24,000,000 股）由原股東認購，10%（3,000,000 股）保留員工認購，10%（3,000,000 股）公開承銷。發行人 2017 年公開說明書記載截至 2017-12-01 已發行普通股 244,401,315 股。以總發行股數／增資前股數計算配股率，可重建理論參考價 NT$31.670409… 與權值 NT$0.2295907…，四捨五入後均吻合 TWSE 公布值；官方價格因子 `0.9927899686520376175548589342` 亦與 v8 相同。

原始 TWSE 回應、MOPS 年度列表及兩份公告、發行人公開說明書與 v8 的 20 個樣本－事件配對封裝於 `output/arena_twse_rights_terms_3016_20171208_v1.zip`（SHA-256 `f03c0d06f8266bd2d73155310462a7691672b64c75ec54e0d49c87e3a337bfc1`）。20 個父配對仍保持 `excluded_rights_consideration_unknown_in_holding_window`，沒有更改目標、因子、成熟時間或正式 DB，新增合格標籤為 0。連同 v1–v11，累計覆核十二個 TWSE／TPEx 事件與 204 個不重複樣本－事件配對；全域來源覆蓋及 label-comparability gate 仍為 `false`。

### 2026-11-09 TWSE 1101／3016 權利事件標籤候選旁表 v1

在兩個條款旁表上另建獨立候選標籤包 `output/arena_twse_rights_label_candidates_20261109_v1.zip`（SHA-256 `c8d1cc988d4573344395454d9cf12644d934650ec635e7ccd18bdefa3929dc75`）。它將 1101／2018-07-26 與 3016／2022-04-21 各 20 個父樣本－事件鍵，對接不可變 v8 母包、逐日 raw 價格路徑及 benchmark 日資料。v8 已記錄的持有窗事件清冊中，每個窗口只有該一筆行動；40 列合計使用 80 個股票進／出場開盤端點與 80 個 benchmark 日期，皆有可用值。

候選公式為 `exit_open / (entry_open × action_factor_product)`，再與同日期 TAIEX total-return-index 開盤代理比率計算超額報酬；Decimal precision 50，整數 bp 使用 `ROUND_HALF_EVEN`。候選成熟時間沿用 `exit_date` 的 T+21 開盤 `09:05 +08:00`。完整原始條款包也隨候選 ZIP 一併保存。

這 40 列只作 `research_candidate_scoped_action_total_return_excess` 旁表；父 v8 中仍維持 `excluded_rights_consideration_unknown_in_holding_window`，E0–E3 v4 與正式 DB 均未變更，正式 label-eligible 增量為 0。該來源事件清冊本身不證明未捕獲的公司行動不存在；全域來源覆蓋、label-comparability 與歷史 PIT 資格仍未通過。

### 2026-11-10 TWSE 權利事件標籤候選旁表 v2

新候選包 `output/arena_twse_rights_label_candidates_20261110_v2.zip`（SHA-256 `e96edd4683615a3a121914ad8f002caf120fc5a5e0a06ff2aae3a75294a025d4`）保留 v1 的 40 列，並加入 3016／2017-12-08 的 20 個已覆核樣本－事件配對，合計 60 列：1101／2018-07-26、3016／2017-12-08、3016／2022-04-21 各 20 列。所有 60 個窗口均只命中一個已覆核行動事件；120 個股票進／出場開盤端點及 120 個 benchmark 日期均有值。候選以 `exit_open / (entry_open × action_factor_product)` 對照 TAIEX total-return-index 開盤代理比率計算整數 bp，成熟時間沿用 exit date 09:05 +08:00。

候選列仍只作 `research_candidate_scoped_action_total_return_excess`：不可變 v8 父列狀態及成熟時間未動，E0–E3 v4 與正式 DB 未變更，新增正式 label-eligible 為 0。全域公司行動來源覆蓋、label-comparability 與歷史 PIT gate 仍未通過；未訓練、未上傳。

### 2026-11-11 4114／4743 TPEx 權利條款與候選旁表補錄，及 4743/2014-08-29 開盤端點與 MOPS 補齊 (v4 / 4743 v2)

2026-11-10 至 2026-11-11 已接續完成先前尚未補登至本文件之 TPEx 權利事件旁表（嚴格不改寫 `v8`、`E0–E3 v4` 或正式 DB，亦無重複重做）：

- **TPEx 4114（健喬）／2014-08-15 條款包與候選旁表 v3／v4**：`output/arena_tpex_rights_terms_4114_20140815_v1.zip`（`24,769` bytes，SHA-256 `4af263ddc8799508ff576e6f2f6e7a4a2932d35b1ad46d6b06e2f1453bc2c01a`）確認 20 組 `TPEx 除權息`配對條款；連同 TWSE `v2`（60 列），已先產出 `output/arena_rights_label_candidates_20261110_v3.zip`（79 候選 + 1 未解）與納入 Chrome 官方頁實測 `2014-08-29` 開盤 `45.20` 後之不可變 **`v4` 候選旁表** `output/arena_rights_label_candidates_20261111_v4.zip`（`36,049,333` bytes，SHA-256 `9338ba57fb635aa207cc310ca64ef3eba56e16be6d856f4121f942c70c32a1b0`，共 **80 列候選、0 列未解**）。
- **TPEx 4743（合一）／2014-08-25 條款包與 v1／v2 候選旁表**：`output/arena_tpex_rights_terms_4743_20140825_v1.zip`（`23,487` bytes，SHA-256 `344389dca7785294cea8799ca49de528858e8a0ad2782657880a8edc5afeeb7c`）與 `output/arena_tpex_rights_label_candidates_4743_20140825_v1.zip`（`28,094` bytes，SHA-256 `62a0a0224c290f814243a5f67207be947a52918ddcb32ab2ef27e8ec379c8045`）原已重算 **19 列**候選，唯獨 `observed-4743-2014-07-31` 因缺 `4743:2014-08-29` 開盤端點而列為 1 筆 `unresolved`。
- **4743／2014-08-29 官方行情端點補齊與 MOPS 佐證（4743 v2）**：由 `scripts/research/capture_tpex_4743_20140829_and_mops_v1.py` 擷取三大 TPEx 官方端點（`tradingStock` SHA-256 `173d48c15c3fc11c2657f880cf99c27ee44c86b898c3fa78f1ab9a33d9f9286f`、`afterTrading/otc` SHA-256 `0b532871d5c38a21293f6158c04262a5c0db0ca8e92ef1c4ecaf5fae01f91063`、`afterTrading/dailyQuotes` SHA-256 `446f2ccba7e38f8e48007900f4ecbc49b72958c5bb5497cebe978d6ada71c2bb`），三來源一致確認 `4743` 於 `2014-08-29`（ROC `103/08/29`）**開盤為 `63.80`**；同時捕獲 MOPS 103 年三份公告明細確認現金股利 NT$0.20、盈餘轉增資無償配股 NT$1.80（180 股/千股）、員工股票紅利 `0` 元及無現金增資（收錄於 `output/arena_tpex_open_4743_20140829_v1/`）。以受控建置器 `scripts/research/build_arena_tpex_rights_label_candidates_4743_20140825_v2.py` 產出獨立版 **`output/arena_tpex_rights_label_candidates_4743_20140825_v2.zip`**（`205,000` bytes，SHA-256 `9780d2725ce556b4d116bcf7cae9ff43f5787502c0c9c3d48a47e7461cf34cec`），達成 **20/20 候選列、0 未解視窗**；`observed-4743-2014-07-31`（進場 `2014-08-01` 開盤 `69.0`、出場 `2014-08-29` 開盤 `63.80`、因子 `0.84496240601503759398496240601503759398496240601504`）重算得 `candidate_stock_total_return_bp = 943`、`candidate_forward_excess_return_total_return_bp = 602`，`v1` 原件維持不可變且 `formal label-eligible = 0`。

### 2026-11-11 TWSE TWT49U「權」類 144 有鍵事件分批條款稽核與獨立候選旁表 v5

針對 `v8` 中 TWSE `TWT49U`「權」類共 `148` 事件 / `2,310` 組樣本－事件配對（全部 `parent_label_status = excluded_rights_consideration_unknown_in_holding_window`），先依 `release_v4/.../year=YYYY/response.json` 基線精確切分出本輪處理範圍（**144 個有詳細資料查詢鍵事件／2,268 組配對**）與明確保留在未解排除範圍的 **4 個事件／42 組配對**（`1727:2026-10-13`、`2890:2026-10-07`、`6830:2026-09-16`、`8021:2026-10-06`；實務查核註明較新 `twt49u_2026.json` 其實已載入此 4 鍵，惟依本輪授權界線嚴格維持未處理及未解範圍）。

- **144 事件詳細條款分批擷取與 Decimal 稽核包 (`arena_twse_twt49u_quan_144_terms_audit_20261111_v1.zip`)**：透過 `scripts/research/capture_twse_twt49u_quan_144_terms_v1.py` 分 6 批（每批 24 事件）逐事件查詢公開端點 `https://www.twse.com.tw/rwd/zh/exRight/TWT49UDetail`，並以 `scripts/research/package_twse_twt49u_quan_144_audit_v1.py` 封裝為 `output/arena_twse_twt49u_quan_144_terms_audit_20261111_v1.zip`（`263,925` bytes，SHA-256 `5576fc9969b5186b845e08fc911cef2f99871e2d0211fe2e124700dd730b6eb0`，CRC 與 150 個成員 SHA-256 讀回全過）。**144/144 事件全部回傳 HTTP 200 JSON (`stat="ok"`)**並解析全 12 欄條款；經 `Decimal(prec=50)` 對照 TWSE 參考價與權值結果如下：
  - `exact_reconciled`：**128 事件 / 1,976 組配對**（純現金增資 105 事件、純無償配股 22 事件、複合無償配股兼現增 1 事件 `2881:2021-09-06`；理論權值差 `<= 1e-5` 且參考價差 `<= 0.0101`，並與 `v8` 調整因子一致）。
  - `reconciled_within_detail_1dp_display_rounding_needs_exact_notice`：**8 事件 / 144 組配對**（`TWT49UDetail` 無償配股 `A` 欄僅顯示小數 1 位，需回查 MOPS／發行人公告精確股數）。
  - `formula_mismatch_requires_issuer_review`：**6 事件 / 113 組配對**（含高價股 1 位顯示差 `2327:2024-08-15`、`6446:2025-09-11`，認購率簡位/細差 `2353:2015-01-05`、`2456:2017-09-15`、`6443:2022-06-21`，及低於認購價負權值現增 `3563:2020-03-27`）。
  - `contains_cash_div_or_emp_bonus_requires_separate_review`：**2 事件 / 35 組配對**（`2385:2014-07-09`、`2385:2015-08-11`，含非零員工紅利轉增資 `B` 欄）。
- **整合版獨立候選旁表 v5 (`output/arena_rights_label_candidates_20261111_v5.zip`)**：由 `scripts/research/build_arena_rights_label_candidates_v5.py` 受控產出（`251,004` bytes，SHA-256 `ef01c42fac24784641c47b7280ac64c74a824bada53561999465353633399a8c`；全數 1,988 列 `Decimal prec=50` 獨立讀回驗證通過）。僅納入五項門檻全數通過之案例，總計 **1,988 列唯一 `sample_id` 候選（涵蓋 131 個事件）**：
  - 繼承 `v4`：**80 列**（`1101:2018-07-26`、`3016:2017-12-08`、`3016:2022-04-21`、`4114:2014-08-15` 各 20 列）。
  - 併入 `4743 v2`：**20 列**（`4743:2014-08-25` 全 20 列）。
  - 淨新增 TWSE「權」：**1,888 列**（對應 126 個淨新增精確核對事件之單一持有窗 `sample_event_count=1 & action_event_count_holding20=1` 且雙端開盤＋benchmark 俱全樣本；含 `v4` 已收錄之 2 個 `3016` 事件共計 `1,928` 列）。
  - `unresolved_event_windows.csv` 嚴格隔離 **382 組**未納編 TWSE「權」配對：144 範圍內未納編 **340 組**（16 個非精確事件 `292` 組 ＋ 7 個事件跨多行動持有窗 `44` 組 ＋ `2886:2023-12-08` 缺 `2024-01-02..05` 出場開盤 `4` 組，缺值維持空白不補 0），加上排除範圍之 **4 個事件 / 42 組**。TWSE「權息」**251 事件 / 3,957 組配對**（扣已收錄 `1101` 後餘 250 事件 / 3,937 組）亦維持未解範圍。

### 2026-11-11 7,690 權利對價未知列與 2,683 缺開盤端點列跨粒度狀態重整 v1

由 `scripts/research/build_arena_disposition_reconciliation_v1.py` 產出 `output/arena_rights_and_open_status_reconciliation_20261111_v1.zip`（`144,346` bytes，SHA-256 `b0c52c0280c207ea0d163de077f5aa36fbae04451795f8dac9d1f8f6784dc52d`）及收據 `output/tasks/baldr-arena-data-completion-20261108-01/evidence/status_reconciliation_v1.json`，嚴格區分 `row`（列）、`pair`（樣本－事件配對）與 `event`（事件）三種粒度，不跨粒度直接加總：

| 母體未入標類型 (`v8`) | 列粒度 (`rows`) | 配對／事件粒度 | 本輪 v5／重整後狀態分類 | 正式可比／qualified |
|---|---:|---|---|---|
| `excluded_rights_consideration_unknown_in_holding_window` | **7,690 列** | **7,697 組配對 / 505 事件**（`observed-3665-2014-06-30..07-08` 共 7 列同時命中 `3665:2014-07-10` 權息與 `3665:2014-07-30` 權） | **v5 已核對候選旁表**：**1,988 列**（131 事件：123 全過 + 8 部分過）；**剩餘未解母體列**：**5,702 列唯一 `sample_id`**（對應 `5,709` 配對：TWSE 權 144 範圍阻塞 `340` 配對 [`292` 非精確條款 + `44` 多事件視窗 [`37` 僅權 + `7` 雙權/權息] + `4` 缺開盤]、TWSE 權排除 4 鍵 `42` 配對、TWSE 權息未處理 `3,937` 配對 / `250` 事件、TPEx 除權/除權息未處理 `1,390` 配對 / `104` 事件） | **0** (`v8` 父列、`E0–E3 v4` 維持不變；`historical_pit_qualified=false`) |
| `missing_stock_open_endpoint` | **2,683 列** | 按持有窗與開盤端點互斥分類（含 `65` 列／`64` 缺開盤鍵） | `blocked_zero_event_count_does_not_prove_factor_one` **2,008 列**（絕不推定因子為 1）；`not_recomputed_incomplete_stock_open_endpoints` **607 列**；`blocked_stock_open_endpoint_missing` **65 列**（64 個唯一股票日期鍵；先前日行情抽查已確認 3 鍵無法補得正開盤，餘 61 鍵維持 missing）；`blocked_by_action_factor_or_rights_status` **3 列**。註：`observed-4743-2014-07-31` 位於上方 `7,690` 權利未知列，僅在 `4743 v1` 旁表曾屬缺開盤，已於 `4743 v2` 與 `v5` 補齊 `63.80`。 | **0**（與特徵候選 `439,927` 列分開計算，不轉為可訓練標籤） |

### 2026-11-11 E0–E3 首輪全量來源查核、候選旁表 v6、輸入包 v5（交付物 A）與證據包（交付物 B）

在不更動前述 8 份不可變基線 ZIP（含 `v12`、`v8`、`E0–E3 v4`、`v4`、`4743 v2`、`audit 144`、`v5`、`reconciliation v1`）及 `forward_price_path_v1` 的前提下，已完成全部剩餘 9 個公司行動／端點／缺口分類的官方原始資料查核，並完成新版旁表 **`v6`**、**交付物 A（`E0–E3 v5`）**與**交付物 B（來源與缺口證據包 `v1`）**：

1. **官方原始資料逐類查核與處置結果（嚴格區分 `row`、`pair`、`event`、`key` 四粒度）**：
   - **Bucket 1（TWSE「權」16 非精確事件／292 配對）**：擷取 MOPS `t108sb19`/`t108sb22`/`t05st01` 精確公告後，共 **11 事件／197 配對**（`2231`、`2327`、`2353`、`2395`、`2885`、`2891`、`3653`、`6446`、`6472`、`6669`［115/04/24 改全數現金發放員工酬勞］、`9906`［含補抓 `9906:2024-09-02` `TWT49UDetail` 息事證的 14 組雙行動視窗］）以 `Decimal(prec=50)` 精確對帳通過（參考價差 `<= 0.0101`、權值差 `<= 1e-5`，其中現增 `2353:2015-01-05` 依官方總現金增資股數比率吻合 `audit144`/`v5` 口徑）；餘 **5 事件／95 配對**維持阻塞（`2385`×2 員工紅利轉增資正數 `35` 配對、`6443:2022-06-21` 特別股參與分母歧義 `20` 配對、`3563:2020-03-27` 水下現增 `20` 配對、`2456:2017-09-15` 無 MOPS `t108sb19` 項 `20` 配對）。
   - **Bucket 2（TWSE「權」7 事件多行動持有窗／44 配對）**：逐窗掃描確認皆僅共現單一已核對事件；透過補抓 `TWT49UDetail` 驗證 `1909`、`2313`、`2344`、`2636`、`4961`、`4968` 對應之 6 件 pure `息` 事件均為 `exact_reconciled`（`B_employee_bonus=0`），連同 `3665:2014-07-30` 共現的 `3665:2014-07-10` 亦經 MOPS `t108sb22` 精確核對，**44/44 配對**皆以雙行動因子乘積納入 `v6`（其中 `3665` 7 列與 Bucket 5 共用，唯一 `sample_id` 為 `44` 列 = `37 + 7`）。
   - **Bucket 3（TWSE `2886:2023-12-08` 缺出場開盤／4 配對）**：由 TWSE `STOCK_DAY` (`202401`) 補齊 `2024-01-02..05` 開盤（`39.00`、`38.95`、`38.65`、`38.75`），**4/4 配對**納入 `v6`。
   - **Bucket 4（TWSE 基線無鍵 4 事件／42 配對）**：`twt49u_2026.json` 與 `v8` 完全吻合；`TWT49UDetail` + MOPS 查核確認 `1727:2026-10-13` (4)、`6830:2026-09-16` (8)、`8021:2026-10-06` (20) 共 **3 事件／32 配對**可解，而 `2890:2026-10-07` (**1 事件／10 配對**) 因 MOPS 公告載明 `甲種特別股 10,000,000 股` 具新股優先認購權導致分母歧義，保守維持阻塞。
   - **Bucket 5（TWSE「權息」剩餘 250 事件／3,937 配對）**：擷取全部 `TWT49UDetail`（`twt49u_detail_batch_v2`）與 MOPS `t108sb22`，核定 **218 事件**條款完全精確（`157` 筆 `TWT49UDetail exact_reconciled` + `61` 筆 MOPS `t108sb22` 精確股數吻合；已複核 10 筆含非參與特別股公司均無特別股稀釋影響且誤差 `< 1e-6`）；扣除 `5469:2019-07-16` 中 1 筆因 TWSE `2019-07-30` 無成交 `--` 缺開盤仍阻塞之配對，以及與 Bucket 2 共用之 `3665` 7 筆雙行動視窗外，餘 **`3,382` 唯一 `sample_id`** 納入 `v6`。其餘 **32 事件／548 配對**維持阻塞（25 事件含 `B > 0` 員工紅利轉增資 `447` 配對、7 事件無 MOPS `t108sb19` 紀錄 `100` 配對、`5469:2019-07-30` 無成交 `--` 開盤 `1` 配對）。
   - **Bucket 6（TPEx 未解範圍 104 事件／1,390 排除配對）與 Bucket 9 TPEx 3 列**：由 TPEx `tradingStock`/`otc` 補齊先前缺失的 `12` 個 TPEx 開盤鍵並納入 `v8` `open_capture_endpoint_candidates.csv`（含 `2014-08-29` `3260=70.50`、`4123=104.00`、`5263=390.00`），結合 MOPS `t108sb22`/`t05st01` 與 `exDailyQ` 查證後，確認 **`23` 事件／290 配對**具明確 `員工紅利轉增資=0` 證據且公式與 `v8` 因子一致（含 `6182:2015-12-31` 低價股 0.01 元四捨五入吻合 `rd=0.004391`）納入 `v6`；另將 Bucket 9 的 **3 列**（`observed-3260-2014-07-31`、`observed-4123-2014-07-31`、`observed-5263-2014-07-31`；該三事件其餘 55 列早已在 `v8`/`v4` 具候選值，絕不重複計入）依精確補回開盤併入 `v6`。Bucket 6 其餘 **81 事件／1,100 配對**維持阻塞（無明確員工股票=0 證明 `1,037` 配對、確認 `emp > 0` `24` 配對、`8044:2015-08-25` 水下現增 `20` 配對、`4130:2014-12-25` 缺參與股數 `19` 配對）。
   - **Bucket 7（64 唯一缺開盤鍵／65 列，與 Bucket 3 `2886` 4 鍵去重後共 68 鍵）**：經 TWSE `STOCK_DAY`/`MI_INDEX` 與 TPEx `tradingStock`/`otc` + `TWTAUU`/`TWTB8U`/TPEx 減資停賣公告逐鍵查核：**0/64 可補回**（`18` 鍵官方行開盤為 `--` 無成交、`46` 鍵兩市場皆無列且吻合 `39` 筆 `TWTAUU` 停牌、`1` 筆 `TWTB8U` 4763 面額變換、`6` 筆 TPEx 減資停止買賣起日）。
   - **Bucket 8（2,008 無捕獲行動事件視窗）**與 **Bucket 9（607 不完整開盤列／572 鍵）**：經交叉比對全數既有來源後維持 0 命中與原阻塞理由，嚴格不推定調整因子為 1、不補 0。

2. **產出與獨立讀回實測摘要**：
   - **`arena_rights_label_candidates_20261111_v6.zip`**：`711,868` bytes，SHA-256 `899762d79ce7850ec979b70cb157584dcd8132ca41f69e07746fec4a2024b01a`；共 **`5,940` 列**唯一 `sample_id`（`v5` 繼承 `1,988` + `v6` 淨新增 `3,952`，含 `7,690` 範圍解出 `3,949` 與 Bucket 9 `3` 列）；在 `7,690` 母體權利未知列對帳 `5,937 + 1,753 = 7,690`，在 `7,700`（`7,697` + Bucket 9 `3`）配對粒度對帳 `1,988 + 3,959 + 1,753 = 7,700`；`5,940/5,940` 列通過 `Decimal prec=50` 重算與 `T+21 09:05+08:00` 成熟時間查核。
   - **交付物 A — `output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip`**：`52,403,419` bytes，SHA-256 `69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74`；`453,450` 列、決策日 `2014-04-08` 至 `2026-11-06`（`3,023` 日）、`1,126` 標的、固定 `30` 特徵（與 `v4` 逐位元雜湊 `f1ae5eb578ccee63091f70e68b26d28bd10f585cdc819ae28fb955df480c7feb` 完全一致，`0` 缺值、`model_matrix` 含 `0` 個 audit 欄）；四態清晰切分：**`feature_candidate = 453,450`、`scoped_label_candidate = 445,867`、`unresolved_sample = 7,583`（rights 阻塞 `1,753` + zero-event `2,008` + incomplete `607` + Bucket 7 `65` + 尾端未成熟 `3,150`）、正式 `label-eligible = 0`**；`historical_pit_qualified = false`、`global_source_action_coverage_complete = false`、`label_comparability_gate_passed = false`、`2025 = development_only`、`holdout = unavailable`。
   - **交付物 B — `output/arena_e0_e3_source_and_gap_evidence_20261111_v1.zip`**：`37,250,244` bytes，SHA-256 `f15ce9a94928a900961e21df59946521a357407c9e8b9364ece6e428aa58bd20`；封存 **`1,247` 份**官方 HTTP 原始回應、`520` 列逐事件處置表、`83` 查詢鍵開盤處置表、Bucket 7/8/9 清冊、`1,264` 成員全量 SHA-256 及讀回收據。獨立控制讀回腳本 `scripts/research/verify_e0_e3_deliverables_readback_v1.py` 透過 `run_controlled_arena_builder.py`（最大工作記憶體 8 GiB，實測峰值 `91.2 MiB`）確認全數 `9` 份基線與 `3` 份新產物 ZIP CRC、成員 SHA-256、粒度守恆與特徵一致性均為 `passed`，獨立收據存於 `output/tasks/baldr-arena-data-completion-20261108-01/evidence/e0_e3_deliverables_readback_v1.json`。

### 2026-11-15 非 ML 共用資料更新與競技場差異

本節記錄共用資料端更新後，哪些資料仍未進入既有競技場固定候選包；不改寫任何舊封包或標籤：

- **正式共用資料已補**：2024 年初七個部分交易日新增 `7,063` 個 TWSE 日價鍵，正式寫入與逐鍵讀回記錄見 [2024 年初部分日行情回補 QA](../06_qa/BALDR_2024_TWSE_PARTIAL_PRICE_RECOVERY_20261113.md)。同期 `companies.csv` 由三份官方 TWSE／TPEx 現況清冊刷新為 `2,368` 個唯一代號，source sidecar 為 `captured`，但明確限定 `current_classification_only`、`pit_eligible=false`。兩者都沒有補出歷史掛牌／轉市場 episode 或歷史可交易分母。
- **既有競技場候選包狀態**：工作區已有 E0–E3 v7（`460,950` 列、`3,073` 決策日）及 W3/W4/W5 v2、W2/W6 v3 交付包；本次沒有重建或訓練。2024 年原始行情已在候選來源包中處理，但正式 `daily_prices` 後續回補不會自動更新 ZIP；來源一致性仍須以包內 raw custody、候選 ZIP hash 與正式 DB 各自核對。這些包仍是 exploratory／not PIT，label-eligible 仍為 0。
- **非 ML 月營收更新**：正式庫已追加 5 筆 2026-09 F22 更正版、6825／7867 的 2026-09、2026-10 共4個新期間版本，以及7848自2025-07至2026-10的16個官方F22期間；7848列依 `available_date=2026-11-17` 才可見，不會回填既有 arena 歷史列，也沒有重建營收特徵矩陣。正式庫仍有719列缺 `announced_date`，其來源時鐘未由靜態快照推定。
- **當期月營收現況觀測**：2026-10 MOPS 官方快照另有 1,859 個 revenue observations 與 1,849 個同比比較值，已追加至 `fundamental_current_observations`；其 source/capture clock 為 2026-11-15 台北時間，`aggregate_feature_eligible=false`、`formal_pit_eligible=false`。固定競技場資料包不讀取這次現況追加；正式歷史月營收表的 2026-10 現有3筆具 F22 公告版本的 issuer keys（6825、7867、7848），7848的公告時鐘與詳頁另依16期候選逐列綁定；不得把現況觀測當作歷史特徵或標籤。
- **季報 shared-data 更新**：2026-11-15 2330／2026-Q2 的 166 列項目依官方 MOPS T57 中英文 PDF 與公告清冊寫入 `fundamental_statement_items`，其中 137 列為原先直接核對項目、1 列 `7050` 依報表符號裁決，7 列依附註十九映射資本公積項目，另 12 列依主表／現金流合計、2 列依報表代碼映射、1 列英文版直接毛利及 6 列現金流小計／重複映射；`announced_date=2026-08-14`、`available_date=2026-08-15`、`quality=observed`。另 172 列 T164/XBRL observations 保留於 `fundamental_current_observations`，本期共 333 列；這 172 列皆 `basis_verified=false`、`aggregate_feature_eligible=false`，其餘 6 個候選未升格。T164 同期 HTTP body 未取得，正式 rows 綁定 T57 PDF source versions，其中附註映射使用獨立 mapping version。固定 arena 包沒有讀取或重建，未訓練模型。詳[季報資料 QA](../06_qa/BALDR_2330_Q2_CURRENT_SNAPSHOT_20261115.md)。
- **仍待 ML arena 範圍處理**：完整歷史 security type／issuer episode 與普通股 universe、其餘公司行動權利條款與可比標籤、逐日可成交狀態、成本模型、TAIEX TRI 開盤 proxy，以及付費／授權基準仍未解。這些是獨立 gate，不能由目前名錄刷新或日價回補推得通過。
- **獨立 Forward H60 證據**：截至 2026-11-13 有 72/215 個 H60 端點成熟；三批 dry-run 候選保留公司行動／交易限制 warning，但缺 cohort identity、來源可得時間與一致 snapshot 證據，因此正式 outcome DB 新增為 0。這不是競技場標籤；詳 [H60 到期候選重核 QA](../06_qa/BALDR_FORWARD_OUTCOME_H60_MATURITY_20261114.md)。

以上更新將非 ML 共用資料的實際新增與競技場 ML 資格分開記錄；固定包的歷史 hash／樣本／特徵不因正式資料更新自動變更。
