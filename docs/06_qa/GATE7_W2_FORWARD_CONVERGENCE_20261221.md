# Gate 7 Worker 2：Forward 前瞻來源收斂交付報告（2026-12-21）

> **角色**：Worker 2（Forward 工程師）
> **狀態**：候選實作已通過受控驗證。盤後連續日、`limit_lock` 撮合覆蓋及排程仍待驗收。
> **正式資料庫影響**：**零寫入**（所有新模組與候選腳本皆強制隔離於獨立影子目錄／Shadow SQLite，並拒絕寫入 `F:\Min\Python\Project\FA_Data` 與 `DATA_ROOT`）

---

## 1. 新建檔案清單

| 檔案路徑 | 職責 |
|---|---|
| `data_module/prospective_market_event_parsers.py` | Stage 1 六來源嚴格 schema／時間資格 parser，以及 TWSE／TPEx `limit_lock`（漲跌停鎖死）純 `Decimal` 判定器 |
| `data_module/forward_shadow_stage2_stage3.py` | Stage 2 隔離 Shadow SQLite 入庫、15 個連續交易日覆蓋稽核、Stage 3 Forward 隔離重算與前後差異報告 |
| `scripts/scheduled/run_forward_shadow_stage1_daily.cmd` | 每日 Stage 1 影子擷取候選排程腳本（僅落盤候選檔，**未註冊** Task Scheduler） |
| `tests/test_prospective_market_event_parsers.py` | 六來源真實格式、合法空值哨兵、畸形 fail-closed、`limit_lock` 方向與 `Decimal` 精度測試 |
| `tests/test_forward_shadow_stage2_stage3.py` | Stage 2 隔離入庫與冪等／防篡改、15 日連續與缺日斷鏈、修訂歧義、Stage 3 保留舊 258 筆 `DEGRADED` 與合格單筆重評測試 |
| `docs/06_qa/GATE7_W2_FORWARD_CONVERGENCE_20261221.md` | 本交接與排程／回滾方案文件 |

> **基線保護確認**：未修改 `data_module/prospective_market_event_shadow_capture.py`（維持既有 6/6 Stage 1 實源擷取邏輯完整不變）。

---

## 2. 關鍵工程設計

### 2.1 Stage 1 六來源嚴格 Parser 與時間資格（`prospective_market_event_parsers.py`）

- **全覆蓋六端點**：
  - `tpex.ex_right_dividend.openapi`：相容官方欄位拼寫 `ExRrightsExDividendDate`、嚴格轉換民國 7 碼日期，現金／股票股利以 `Decimal` 保存。
  - `tpex.capital_reduction.revivt`：驗證 `stat == "ok"`、`tables[0]` 結構與 `totalCount == len(rows)`，支援合法 0 筆並對日期／筆數不符 fail-closed。
  - `twse.disposition.openapi`：嚴格解析民國斜線區間（如 `115/12/21～115/12/28`），萃取分盤撮合間隔（5／20 分鐘）與預收款券限制方向。
  - `twse.attention.openapi`：識別官方合法空值哨兵 `Number='0', Code='', Date=''`（回傳 0 筆事件），非空列嚴格解析代號與日期。
  - `tpex.disposition.openapi`：嚴格解析民國無斜線區間（如 `1151222~1151229`）與分盤撮合條件。
  - `tpex.attention.openapi`：解析上櫃注意股代號與日期。
- **時間資格與防回漏（No Look-ahead）**：
  - 每筆 `ParsedMarketEventRecord` 必帶 `raw_sha256`、`observed_at`（必須 timezone-aware）、`available_date`（只允許顯式提供且不得早於觀測日，或由 `observed_at` 轉台北時區日期，**嚴禁以交易日回推可得日**）、`revision_vintage`。
  - 無法解析之日期、反轉區間（`effective_to < effective_from`）、缺失欄位或錯誤 JSON 一律 fail-closed 拋出 `ValueError`。
- **TWSE／TPEx `limit_lock` 判定器（`detect_limit_lock_events`）**：
  - 全程以 `Decimal` 實作台股六級升降單位（`0.01 / 0.05 / 0.1 / 0.5 / 1 / 5`）與 ±10% 漲跌停計算（漲停向下取整、跌停向上取整），並以型別檢查明禁裸 `float`（拋出 `TypeError`）。
  - 亦支援官方公告漲跌停價優先覆寫。
  - OHLC 同價且觸及漲跌停會產生鎖價候選。日價來源與 SHA-256 供追查，買賣方向仍需指定撮合時段的價量或委託簿證據確認。

### 2.2 Stage 2 影子入庫與 15 日連續追蹤（`forward_shadow_stage2_stage3.py`）

- **隔離與重用 Schema**：`ingest_shadow_stage1_manifest_to_sqlite()` 重用 `p0_corporate_restriction_shadow_ingest` 之 `corporate_action_events`、`microstructure_restriction_events`、`p0_shadow_source_coverage`、`p0_shadow_ingest_audit`，並新增 `forward_shadow_daily_custody` 記錄每日原件 custody 與 `revision_ambiguity_count`。
- **原件重驗與 Fail-closed**：寫入前先在記憶體完整驗證 `manifest.json` 狀態（須為 `captured_complete`）、所有原件檔存在、bytes 長度與 SHA-256 一致，任一異常即中止不寫入半套資料。
- **同日修訂歧義偵測**：同 `(market, family, source_id, capture_date)` 若再次入庫相同 `raw_sha256` 維持冪等；若出現不同 `raw_sha256` 則自動標記 `status='revision_ambiguity'` 並遞增 `revision_ambiguity_count`，不靜默覆寫。
- **15 日連續交易日稽核（`audit_daily_coverage_and_15d_streak`）**：必備端點須為同一台北日期 13:30 起觀測、原件已驗且無修訂歧義；缺日或歧義會中斷計數。12/22 06:12 的 6/6 原件屬擷取演練，盤後進度為 `0/15`。

### 2.3 Stage 3 Forward 隔離重算（`recompute_forward_outcomes_isolated`）

- 純唯讀讀取隔離 Shadow DB，絕不修改正式 Evidence DB。
- **舊 258 筆保護**：缺少完整雙族覆蓋之舊樣本一律維持 `DEGRADED`，報表顯式輸出 `legacy_258_total`、`legacy_258_preserved_degraded` 與 `legacy_258_all_preserved`。
- **合格單筆重評**：只有整段 `(event_price_date, outcome_price_date]` 內 `corporate_action` 與 `trading_restriction` 雙族皆通過 `evaluate_full_window_coverage` 且 `revision_ambiguity_count == 0` 的樣本，才透過 `CorporateActionProvider` 與 `TradingRestrictionProvider` 重算並分類為：
  - `DEGRADED`（撮合覆蓋待證，包含零命中或僅命中日價鎖價候選）
  - `gap_detected`（視窗內命中已驗證的公司行動或交易限制）
  - 同步產出逐筆 `before_status`、`after_status` 與 `delta_warnings`（`added` / `removed`）。

---

## 3. 每日排程候選方案與回滾計畫

### 3.1 候選排程腳本（尚未註冊）

- 腳本路徑：`scripts/scheduled/run_forward_shadow_stage1_daily.cmd`
- 建議排程時點（待 Owner 拍板後手動註冊）：每個台北交易日 **18:30（Asia/Taipei）**（避開盤後彙整延遲，於當日官方 OpenAPI 公告齊備後執行）。
- 預設輸出路徑：`output/forward_shadow/prospective_market_events`（可由參數或 `BALDR_SHADOW_OUTPUT_ROOT` 覆寫，內建防呆禁止指向 `.db` / `.sqlite` 路徑）。
- 退出碼：`0` 表示六端點全數 `captured_complete`；`2` 表示 `partial_failed`（保留已擷取原件與失敗診斷於 `manifest.json`）。

### 3.2 回滾方案（Zero-Impact Rollback）

1. **停用排程**：若後續註冊 Windows Task Scheduler，復原時停用該任務並核對無在途程序。
2. **留存影子產物**：保留原件與 SQLite 供稽核，另行依核准範圍處理清理。
3. **正式資料庫驗證**：本工作包全程零寫入正式 `FA_Data`，回滾無需任何 DB migration 或還原操作，既有 258 筆 `DEGRADED` 證據與正式資料表完全不受影響。

---

## 4. 受控驗證清單

原次 Root QA 與後續覆核收據見 [排程稽核 Runbook](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md)。可沿用以下驗證範圍。

1. `pytest tests/test_prospective_market_event_parsers.py`
2. `pytest tests/test_forward_shadow_stage2_stage3.py`
3. 迴歸驗證既有 Stage 1 與 Policy 測試：`pytest tests/test_prospective_market_event_shadow_capture.py`
