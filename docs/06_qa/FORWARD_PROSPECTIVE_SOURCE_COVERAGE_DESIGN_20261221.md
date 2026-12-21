# Forward 前瞻來源收集與完整視窗覆蓋設計（2026-12-21）

> **狀態**：**設計完成，待 Owner 拍板投入排程**。既有 258 筆成熟 20 日結果（`2026-07-30` 至 `2026-10-28`）維持 `DEGRADED`，暫不購買歷史資料包；本設計聚焦**前瞻累積**與**完整視窗覆蓋證明**。

## 1. 盤點基準（已驗證）

依 [forward_window_coverage_inventory.json](../../output/tasks/evidence-warnings-20261221/forward_window_coverage_inventory.json)：
- 258 筆成熟 20 日結果分布：`twse: 232`、`tpex: 12`、`etf_or_unlisted: 14`。
- 既有 `official-market-events-3fc42c5dd8aba575e5736e5b`（29,003 筆）只涵蓋：
  - `twse.TWTAWU.halt_resume`
  - `tpex.sprcHis.halt_resume`
  - `twse.TWT49U.ex_right_dividend_result`（`result_only: true`）
  - `twse.TWTAUU.capital_reduction_result`（`result_only: true`）
- 明確缺少三大來源族：
  1. **TPEx 除權息／減資**（影響 TPEx 個股，既有 12 筆）。
  2. **雙市交易限制／處置／注意／漲跌停鎖死**（目前僅有 `halt_resume`）。
  3. **Raw custody 正式契約與歷史 PIT 資格**（既有 `raw_custody_manifest_hash: null`、`revision_availability_ambiguity_count: 4`）。

## 2. 既有機制可重用處

- **Schema 與覆蓋表**：[p0_corporate_restriction_shadow_ingest.py](../../data_module/p0_corporate_restriction_shadow_ingest.py) 已定義 `corporate_action_events`、`microstructure_restriction_events`、`p0_shadow_source_coverage` 三張表。
- **Provider 契約**：[corporate_action_policy.py](../../app_module/corporate_action_policy.py) 與 [trading_restriction_policy.py](../../app_module/trading_restriction_policy.py) 已實作以 `p0_shadow_source_coverage` 判定「完整視窗無事件」vs「未覆蓋警告」及 `available_date <= as_of_date` 過濾。
- **Adapter 介面**：[p0_corporate_restriction_shadow_adapters.py](../../data_module/p0_corporate_restriction_shadow_adapters.py) 已定義 `CorporateActionShadowAdapter` 與 `TradingRestrictionShadowAdapter`（支援 `ex_dividend_timeline`、`reduction_split_par_value`、`suspended_halt_resume`、`disposition_stock`、`periodic_call_auction`、`full_delivery`、`limit_lock`）。

## 3. 前瞻收集新增範圍與 Raw Custody 契約

| 來源族 | 市場 | 目標事件 | Raw Custody 必存欄位 |
|---|---|---|---|
| **TPEx 除權息／減資** | TPEx | 除權息日、現金／股票股利、減資停止買賣與恢復買賣日 | `requested_url`、`final_url`、`http_status`、`request_started_at`、`response_body_completed_at`、`raw_bytes_path`、`raw_sha256`、`parser_version`、`observed_at` |
| **TWSE／TPEx 處置與注意** | 雙市 | 處置股區間（`effective_from`–`effective_to`）、分盤撮合、全額交割、注意股 | 同上（注意 TPEx 民國年無斜線區間解析，沿用既有 A0 fail-closed 解析器） |
| **漲跌停鎖死（Limit Lock）** | 雙市 | 依官方日價 `daily_prices` 漲跌停與成交量判定之鎖死標記 | 綁定同日官方日價來源 SHA-256 與交易規則版本（不得用未驗證近似值） |

## 4. 「升為 `OBSERVED`」的嚴格條件（缺一不可）

任何一筆新 Forward outcome（無論 5／10／20／60 日）只有在下列條件**全部成立**時，才可清除 `corporate_action_*` 與 `trading_restriction_*` 警告：
1. 整個 `(event_price_date, outcome_price_date]` 視窗內的**每一個官方交易日**，該標的所屬市場的對應來源皆有 `p0_shadow_source_coverage` 紀錄（`coverage_start_date <= event_price_date` 且 `coverage_end_date >= outcome_price_date`）。
2. 每份來源 raw bytes 均存在、SHA-256 可重驗，且 `response_body_completed_at` / `available_date <= outcome_price_date`。
3. 無未解的 `source_revision_ambiguity` 或缺日空洞。
4. **局部事件 0 命中絕不等於無事件**：未涵蓋完整視窗者一律回傳 `source_coverage_incomplete` 並維持 `DEGRADED`。

## 5. 建議分階段落地順序

1. **Stage 1（影子擷取，零 DB 寫入）**：新增每日獨立排程子程序擷取 TPEx 除權息／減資與雙市處置／注意原始回應，寫入 `FA_Data/output/release_v4/prospective_market_events/`（create-only + manifest SHA-256）。
2. **Stage 2（隔離 Shadow DB 驗證）**：以 `p0_corporate_restriction_shadow_ingest.py` 寫入獨立 working-copy DB，跑 15 個連續交易日觀察，確認覆蓋率與零漏日。
3. **Stage 3（Forward 隔離重算）**：在隔離 Evidence DB 驗證新成熟樣本可正確區分「有事件 `gap_detected`」與「完整覆蓋無事件 `OBSERVED`」，舊 258 筆歷史結果維持 `DEGRADED` 不回填。
