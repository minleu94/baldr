# Bounded Local Forward-Capture CLI for ML Arena Candidate Bundles

## 1. Overview and Purpose

This document specifies two isolated prospective candidate-capture workflows for the machine learning arena. The official TWSE Government Open Data collector below is the current research-data path. The Fubon workflow described in later sections remains a separate, manual-only candidate path and is not reused by the ODL collector.

## 1A. Official TWSE Open Data Candidate Capture

The separate CLI `scripts/capture_ml_arena_odl_candidates.py` captures public source receipts for the fixed 20-symbol research cohort listed in this document. It does not change the Fubon collector or the formal database.

| Dataset | Government catalog / TWSE endpoint | Persisted scope |
|---|---|---|
| Listed daily stock OHLCV | [11549](https://data.gov.tw/dataset/11549) / `exchangeReport/STOCK_DAY_ALL` | Registered 20 symbols retain OHLCV; schema v6 also persists a compact `Code`/`ClosingPrice` projection for all rows on the latest common market-data session for local candidate-only breadth reconstruction |
| TAIEX price index OHLC | [11755](https://data.gov.tw/dataset/11755) / `indicesReport/MI_5MINS_HIST` | Latest common market-data-session price-index row |
| TAIEX total-return index | [11871](https://data.gov.tw/dataset/11871) / `indicesReport/MFI94U` | Latest common market-data-session daily TRI row |
| Listed ex-right/ex-dividend preview | [89748](https://data.gov.tw/dataset/89748) / `exchangeReport/TWT48U_ALL` | Rows for the registered 20 symbols |
| Listed trading-suspension snapshot | [11677](https://data.gov.tw/en/datasets/11677) / `exchangeReport/TWTAWU` | Rows for the registered 20 symbols |
| TWSE market calendar | [11761](https://data.gov.tw/dataset/11761) / `holidaySchedule/holidaySchedule?response=open_data&date=YYYY0101` | Current-year CSV parsed in memory; only the parsed calendar rows, source receipt, and response hash are saved in `trading_calendar.json` |

All six catalog entries list the Government Open Data License v1. The license permits reproduction, distribution, public transmission, adaptation, and sublicensing, subject to the required attribution. The collector records dataset ID, catalog URL, license, provider, collection year, full dataset title, and the fact that the catalog publishes no independent data release version. Selected source files carry the attribution and license URL with their rows so a future bundle can preserve them. The collector also records actual local receipt time, available HTTP version headers, and SHA-256 of the full response. Full response bytes are not persisted. For 11549, schema v6 additionally retains only the date/stock-code/normalized-close projection needed for local candidate breadth calculations; it does not retain names, OHLCV details, or the complete source rows. No API key or login is used.

The executable command is:

```powershell
.\.venv\Scripts\python.exe scripts\capture_ml_arena_odl_candidates.py --preflight
.\scripts\register_ml_arena_odl_capture_task.ps1
.\.venv\Scripts\python.exe scripts\capture_ml_arena_odl_candidates.py
```

`--preflight` checks the approved local candidate destination and all six licensed data.gov.tw dataset endpoints without saving source data. The calendar request selects the current ROC year using the dataset 11761 CSV distribution. A collection run is permitted only for the current Taipei date after 16:30 and only when the current-year calendar is available and does not list a closure. Dataset 11549 is listed as updating daily ([official catalog](https://data.gov.tw/dataset/11549)); observed receipts show the latest completed session may be published the following morning. The collector therefore selects the latest date shared by all three stock/index feeds on or before the capture date. It records `capture_session_date`, `market_data_date`, per-source latest dates, and market-session lag separately. More than one session of lag, a future date, or no common date leaves the run degraded. The candidate `decision_at` is the latest actual receipt across captured sources; it is **not asserted to be 15:00**. Each feed's original publication time is unknown unless supplied by that source, so `source_available_at` remains null and is not fabricated from the request time.

Every run is create-only under `C:\Users\archi\.codex\visualizations\2026\11\05\01a1add3-5b4a-7d12-8860-b58d4d000980\baldr_odl_arena_candidate_capture`. Per-response limits are 5 MiB and the aggregate response budget is 15 MiB; requests stop when that budget is exhausted. The manifest fixes `candidate_only=true`, `feature_eligible=false`, `label_eligible=false`, `training_eligible=false`, and `formal_oos_allowed=false`. Missing/invalid fields stay null and receive a degraded reason. The collector does not calculate features, price adjustments, returns, or labels.

The scheduled command opts into `--retry-tri-json-once`: only a candidate-only degraded capture with dataset 11871 returning HTTP 200 and `JSONDecodeError`, a recorded response hash, and the other five source schemas passing is retried. Calendar, stock and price-index inputs must contain valid rows; the two event feeds may legitimately have no sample rows. The retry starts one new complete capture on the same Taipei date and retains the first capture and its hashes; rows from the two captures are never combined. Each capture has its own 15 MiB response budget and the existing scheduler time limit applies to the whole invocation. If the second capture is degraded, the command still exits 3. Other failures do not trigger this retry. The 2026-11-19 failed response body was not retained, so its content cannot be reconstructed from its hash. This policy was validated with isolated tests; a subsequent natural scheduled run is still needed to verify the live source and scheduler outcome.

Selected source rows and their hashes are saved so the candidate artifact can be checked for later local changes. The full response hash records which broad public response was received, but the full response body is deliberately not stored, so that hash cannot independently reconstruct the full response. The normalizer and filter-policy versions are stored beside each filtered dataset. Schema v4 adds separate capture-session and market-data dates. Schema v5 preserves that split and carries the complete available attribution and license fields into each filtered source file; calendar evidence schema v2 carries the same attribution with the parsed calendar rows. Earlier v1/v2/v3/v4 run directories and calendar evidence v1 artifacts remain immutable.

### Qualification boundary

- Daily TAIEX TRI is not treated as a 09:05 opening observation. This pipeline does not reconstruct an opening TRI or assign a training label.
- `TWT48U_ALL` is an irregularly updated preview. Current free ODL evidence does not establish a complete event ledger for cash/stock distributions, capital reductions, par-value changes, and mergers. A missing event row is not proof that a 20-session window was action-free.
- The fixed 20-symbol cohort is a pre-registered research cohort, not a daily historical Taiwan 50/Mid-Cap 100 membership file or a survivorship-free market universe.
- A 2026-11-17 Taipei-time diagnostic received dataset 11549 at 10:59 with 20/20 cohort rows dated 2026-11-16; datasets 11755 and 11871 also had 2026-11-16 as their latest date. The source response bodies were not persisted. This confirms an observed one-session publication lag for that probe, not the exact time each value first became available. See `output/tasks/nonml-data-completion-20261114/odl_publication_lag_probe_20261117.json`.
- The registration helper creates a local scheduler only after the network/output preflight passes. Its weekday 17:20 Asia/Taipei trigger disables catch-up, battery wake, and overlapping runs, skips official holidays using the current-year TWSE calendar, and has a five-minute execution limit. It uses the current user's interactive token without a stored password, so the user must be logged in and the computer must be awake and on AC power. The task is considered configured only after its registered XML and next run time are read back and verified.
- As of 2026-11-17 01:54 America/Los_Angeles, `Baldr-ML-Arena-ODL-Forward-Capture` remains enabled (`Ready`); the 2026-11-17 01:20 natural run exited 0 and produced a v5 capture with 1,390 rows / 322,464 response bytes from 11549, but only the fixed 20 stock bars were retained. The next run remains 2026-11-18 01:20 America/Los_Angeles (17:20 +08:00 Taipei). The collector source is now schema v6 with breadth-input projection v1; no v6 natural capture exists yet. The 2026-11-17 v5 capture is not rewritten. Microsoft's [StartBoundary contract](https://learn.microsoft.com/en-us/windows/win32/api/taskschd/nf-taskschd-itrigger-get_startboundary) specifies that an explicit offset is used regardless of host timezone and daylight saving. The principal is the current user with `InteractiveToken` and least privilege; no password is stored.
- Prior candidate capture directories contain no qualified bars or labels; calendar preflight success is not a completed data capture. No raw market data was saved during preflight.
- 自 2026-11-20 起，正式候選收集若總報酬指數 11871 回 HTTP 200 但 JSON 無法解析，且原回應介於 1 至 4096 bytes，會在同次 run 以 create-only 保存 `tri_json_decode_failure.bin`，在 source receipt 記錄讀回結果、大小與 SHA；超過上限或寫入失敗明示未保存。此檔只供排錯，不是有效行情，不改變失敗狀態或重試驗證。成功來源的完整回應仍不保存，preflight 也不保存原文。11/19 的 335-byte 原文當時未保存，無法事後還原；新行為須等自然 run 驗證。
- ODL license coverage for these named datasets does not extend to Fubon data, paid TWSE E-Shop files, or unrelated sources. No Colab/Drive/Gemini transfer is performed by this collector.
- The data.gov.tw catalog identifies the Securities and Futures Bureau as provider for these datasets; attribution therefore names that provider and TWSE as source/operator, records the collection year and dataset ID/title, and says when the catalog supplies no data-release version. Source files and the calendar artifact carry the attribution. The license supports cloud transfer of those licensed dataset contents with attribution, but it does not cover the historical E0 bundle or non-ODL sources.

### Candidate artifact layout

```text
capture_odl_<YYYYMMDD>_<UTC timestamp>_<id>/
  manifest.json
  quality_report.json
  source_receipts.json
  listed_stock_daily_bars.json
  market_breadth_inputs.json  # schema v6: compact Code/ClosingPrice projection only
  taiex_price_index.json
  taiex_total_return_index.json
  ex_right_preview.json
  suspension_snapshot.json
```

Each source file contains only selected rows and their source hash/receipt metadata. `market_breadth_inputs.json` is a separate candidate input projection: at most 5,000 rows and 2 MiB per capture, carrying only stock code, normalized closing price, effective date, row status, source receipt and hashes. Full 11549 response bytes are not stored. A complete snapshot still has zero qualified features and labels; the input artifact does not calculate 60MA breadth until a versioned cross-capture builder is used.

---

The separate Fubon workflow captures raw candidate market-data observations from the official Fubon Neo SDK:
- `--phase close`: post-close 240-calendar-day adjusted daily OHLCV candles, prior to the configured market decision cutoff (**17:00:00 Asia/Taipei**).
- `--phase open`: pre-open through the exact label-maturity cutoff (**09:05:00 Asia/Taipei**), capturing individual TWSE quote responses (`openPrice`, `openTime`, `lastUpdated`) and streaming the `IR0001` index events over Fubon's WebSocket `indices` channel.

### Strict Candidate-Only Invariants

Every artifact and run manifest produced by this tool is strictly bounded by the following metadata constants:
- `candidate_only = true`
- `historical_pit_eligible = false`
- `training_eligible = false`
- `label_eligible = false`
- `formal_oos_allowed = false`
- `model_use_claimed = false`

Missing or unknown fields are preserved as JSON `null`; they are **never** filled with zero.

This tool does **not**:
- Calculate ML features, labels, excess returns, eligibility, quality promotions, scorecards, or checkpoints.
- Infer calendar holidays from weekdays.
- Access trading, order, or account APIs (market-data endpoints only).
- Read, write, or touch formal SQLite databases, `DATA_ROOT`, Google Drive, or Colab.
- Create automated schedulers, cron jobs, or background services for this Fubon-specific workflow.

---

## 2. Disclaimers and Licensing

- **Adjusted Daily Prices**: Fubon adjusted daily candles do not equal full shareholder total return; they represent unverified provider dividend/split price adjustments only.
- **IR0001 標的身份與收件語意**：TWSE 官方代碼表將 `IR0001` 對應為 TAIEX TRI；Fubon 訂閱回應中的 `exchange=TWSE`、`symbol=IR0001` 可核對請求標的身份，但不證明每筆值是 TWSE 直接發布，也不定義 provider `time` 的單位、時區或觀測時間語意。收集器將 provider 時間與本機實際收件時間分開保存。輸出仍標記 `index_kind="unknown"`、`official_taiex_tri=false`、`total_return_eligible=false`、`benchmark_0905_receipt=false`；此處 `unknown` 表示事件值／時間語意尚未驗證，不表示官方代碼表沒有 TRI 對應。因此本工具不能生成合格的 09:05 TRI benchmark 或標籤。
- **Data Use Restrictions**: This workflow stores candidate artifacts locally only. Whether Fubon terms permit transferring this data to Google Drive/Colab or redistributing it externally remains unverified. Do not upload or redistribute the artifacts until the applicable terms and Owner approval are confirmed. Production trading and formal ingestion are outside this workflow.

### Historical PIT and Arena Boundary

This collector accepts only the current Taipei source date. A 240-calendar-day candle response is received now and can provide rolling price/volume context, but it does not contain 240 days of historical point-in-time observations. It cannot recover each historical row's original availability time, source version, or delisted-issuer universe. Existing historical bundles with zero PIT-qualified rows remain unqualified; this prospective tool cannot promote or repair them.

The collector does not create features, decision-time cross sections, forward returns, labels, or benchmark total returns. Its `historical_pit_eligible`, `training_eligible`, and `label_eligible` flags remain false. Although the official code table identifies `IR0001` as TAIEX TRI, this collector does not yet establish the provider observation-time semantics, an actual qualifying 09:05 observation/receipt, or a source-qualified benchmark value. A separate, source-qualified pipeline must establish historical PIT inputs, price/company-action basis, target and benchmark alignment, and label maturity before arena experiments can use the data.

---

## 3. Capture Phases Contract

Both phases are prospective and accept only the current Taipei calendar date. The operator must confirm the date is an actual TWSE session; a response that cannot verify the requested session date is retained as degraded candidate evidence. Historical bars in the current response may supply rolling context, but their later receipt does not make them historical point-in-time samples.

### Phase 1: `--phase close`

- **Execution Timing**: Manually invoked on a real trading session date after Fubon completes its daily historical candles update (documented around 16:30 Asia/Taipei) and before the configured market decision cutoff (**17:00:00 Asia/Taipei**).
- **Endpoint**: `sdk.marketdata.rest_client.stock.historical.candles(symbol, from, to, timeframe="D", adjusted="true", fields=["open", "high", "low", "close", "volume"])`.
- **Lookback Window**: Exactly 240 calendar days through `source_date` (`to = source_date`, `from = source_date - 240 days`). A symbol capture fails unless the provider returns at least 120 unique dated OHLCV rows; the unique-date count is recorded. Dates come from the vendor's daily-candle response and are not independently reconciled against an exchange calendar. The request explicitly asks for `open`, `high`, `low`, `close`, and `volume`; every row must contain finite numeric OHLCV values, and the source-date candle must be identifiable. Historical rows are rolling context only, not PIT training samples. The 240-day request aims to provide more than 120 trading sessions when the provider returns the full window; it does not create 120 PIT decision samples.
- **Timestamps**:
  - `request_started_at_utc`: UTC ISO 8601 recorded immediately prior to invoking the endpoint.
  - `response_received_at_utc`: UTC ISO 8601 recorded immediately upon a provider response.
  - `failure_observed_at_utc`: Set only when the caller observes a request, validation, or artifact-write failure; it is never presented as a response receipt.
  - `request_started_at_utc` is null when no request was actually started.
- **Late Cutoff Policy**: If `response_received_at_utc` is later than `17:00:00 Asia/Taipei` on `source_date`:
  - The artifact is saved and preserved.
  - Status is marked `degraded_late`.
  - The run manifest is marked `is_degraded = true` and `run_status = "completed_with_degraded"`.
  - The receipt timestamp (`response_received_at_utc`) is never moved backward.

### Phase 2: `--phase open`

- **Execution Timing**: Manually invoked shortly before market open (e.g. 08:55 Asia/Taipei) on the current Taipei date. The runtime waits until 09:00:05 before quote calls and observes the index stream through 09:05:00, subject to the bounded wait; an early stop or late response is degraded.
- **Endpoints**:
  1. **Stock Quotes**: `sdk.marketdata.rest_client.stock.intraday.quote(symbol)`.
     - Captures provider fields: `openPrice`, `openTime`, `lastUpdated`.
     - Provider fields are recorded separately from the local receipt timestamp.
     - Sequential calls across explicit symbols.
     - If quote is received after 09:05:00 Asia/Taipei, status is marked `degraded_late`.
     - If `openPrice` is missing, non-numeric, non-finite, or non-positive, status is `degraded_missing_open`.
     - At least one provider timestamp must include and match the requested session date; time-only or conflicting timestamps are `degraded_source_date_unverified`.
  2. **Index WebSocket**: `sdk.marketdata.websocket_client.stock` subscribed to `{"channel": "indices", "symbol": "IR0001"}`.
     - Registers message callback recording `local_received_at_utc` immediately upon callback entry.
     - Records provider `data.time` and `data.index`.
     - Waits through 09:05:00 Asia/Taipei within the remaining wait bound, then disconnects. An early stop is degraded; events received after 09:05 are retained with `received_before_cutoff=false` and degrade the stream.
     - `IR0001_websocket_events.json` explicitly records `index_kind="unknown"`, `official_taiex_tri=false`, `total_return_eligible=false`, and `benchmark_0905_receipt=false`; receiving an event near 09:05 does not establish a 09:05 TRI source receipt.
     - **Fail-Closed WebSocket Guard**: If WebSocket client or methods (`on`, `connect`, `subscribe`) are not present in the installed SDK, the workflow records `websocket_status = "unavailable"` with error class `WebSocketInterfaceMissing` and marks the run degraded, rather than crashing or guessing unknown signatures.

---

## 4. Security, Paths, and Resource Bounds

### Credential Handling
- Reuses `data_module/fubon_readonly_runtime.py` to resolve credentials from environment variables (`FUBON_PERSONAL_ID`, `FUBON_CERT_PATH`, `FUBON_CERT_PASS`) or Windows Credential Manager (`market-data` target).
- Never prints, logs, or serializes credentials, API keys, certificate paths/passwords, or session tokens.
- Authentication failures output only sanitized error classes.

### Path Safety and Destination
- Caller-specified `--output-root` defaults to the exact `output/ml_arena_forward_capture` destination. Baldr's current `.gitignore` ignores the `output/` tree (line 174), including this candidate root.
- `validate_output_root()` accepts only the exact project-relative `output/ml_arena_forward_capture` destination; nested custom roots and alternate locations are rejected.
  - Rejects path traversal and a symlink/reparse point at the candidate root or beneath a run directory. The repository's existing top-level `output` junction is the sole permitted reparse point.
  - Resolves that junction and rejects network shares, Google Drive/Colab locations, project `data/`, and configured `DATA_ROOT` (environment override or repository default).
  - Artifact files use exclusive create (`xb`) so an existing file cannot be replaced. A write failure may leave an incomplete unlisted file; the run status is failed/degraded and needs review.
- Collision-Safe Run Directories: Each run writes to a unique create-only directory:
  `capture_{phase}_{YYYYMMDD}_{HHMMSS}_{UUID8}/`
  Directory creation enforces `exist_ok=False` to prevent overwriting existing runs.

### Resource Bounding
- **Sequential Requests**: All REST requests are executed sequentially to avoid unverified SDK thread contention.
- **Max Symbols**: 100 explicit symbols maximum per run.
- **Max Response Bytes**: 5 MB per saved artifact; the canonical raw response cap is 4.75 MB to leave space for receipt metadata. Serialization stops after the configured budget, but the SDK has already materialized its response object and normalization recursively builds a converted object tree. Transport bytes and peak process memory are therefore not hard-bounded by this implementation.
- **Max Total Run Bytes**: 50 MB total per capture execution.
- `summary.data_artifact_bytes` counts data artifacts before the manifest; the manifest itself is also subject to the 50 MB writer bound.
- **Max WebSocket Events**: 50,000 events limit per session.
- **Max Index Stream Artifact**: 4.75 MB to keep the serialized event file below the 5 MB per-file limit; any dropped event degrades the run.
- **REST Caller-Wait Bound**: 10 seconds per REST call. A timed-out SDK call runs in a daemon thread and may continue until process exit; no later symbol requests start after a timeout.
- **WebSocket Operation Wait Bound**: 15 seconds each for handler registration, connection, subscription, and disconnect. A timed-out SDK call may remain in a daemon thread; the run is degraded and subsequent stock calls are aborted after a setup timeout.
- **Zero Retries (`MAX_RETRIES = 0`)**: No retries that replace or overwrite previous receipts.

---

## 5. Artifact Directory Structure and Manifest Schema

```text
output/ml_arena_forward_capture/
└── capture_{phase}_{date}_{timestamp}_{uuid8}/
    ├── run_manifest.json
    ├── candles/                        # (--phase close only)
    │   ├── <SYMBOL>_candles_240d.json
    │   └── ...
    ├── quotes/                         # (--phase open only)
    │   ├── <SYMBOL>_open_quote.json
    │   └── ...
    └── indices/                        # (--phase open only)
        └── IR0001_websocket_events.json
```

### Manifest Schema (`run_manifest.json`)

The manifest records runtime values rather than prefilled example data. It includes:

- Run identity and timing: `run_id`, `phase`, `source_date`, `local_timezone`, cutoff, start and completion timestamps.
- Outcome: `run_status`, `is_complete`, `is_degraded`, sanitized diagnostics, and authentication status/error class.
- Explicit requested symbols and their count, SDK/library and Python versions, and platform.
- Mandatory candidate-use flags: `candidate_only=true`, `historical_pit_eligible=false`, `training_eligible=false`, `label_eligible=false`, `formal_oos_allowed=false`, and `model_use_claimed=false`.
- Summary counters, data artifact byte count, whether the manifest was written, and per-artifact relative path, SHA-256 digest, and byte count.
- Price-adjustment and data-use limitation notes. Missing or unknown source values remain null or degraded; they are never replaced with zero.

---

## 6. Manual Operator Runbook

### Prerequisites
1. Windows Credential Manager or local process environment configured with:
   - `FUBON_PERSONAL_ID`
   - `FUBON_CERT_PATH`
   - `FUBON_CERT_PASS`
   - Keyring generic credential for `fubon-neo-readonly-api-key` (username: `market-data`).
2. Fubon Neo Python SDK (`fubon_neo`) installed in the virtual environment.

### Command Invocations

All stock symbols must be passed explicitly via `--symbol <CODE>`. Do not embed symbols or file paths inside the script. Replace `<TODAY_IN_TAIPEI>` with today's Taipei date and run only on a confirmed TWSE session. The open phase must start within 600 seconds of 09:05, with enough request-timeout budget remaining for every symbol.

#### Manual Phase Close Invocations (Post-Close, before 17:00:00 Taipei)
```powershell
# Single symbol candidate close capture
.\.venv\Scripts\python.exe scripts\capture_ml_arena_forward_candidates.py `
  --phase close `
  --source-date <TODAY_IN_TAIPEI> `
  --symbol <CODE_1>

# Multi-symbol candidate close capture to the exact intended candidate directory
.\.venv\Scripts\python.exe scripts\capture_ml_arena_forward_candidates.py `
  --phase close `
  --source-date <TODAY_IN_TAIPEI> `
  --output-root output\ml_arena_forward_capture `
  --symbol <CODE_1> `
  --symbol <CODE_2> `
  --symbol <CODE_3>
```

#### Manual Phase Open Invocations (Pre-Open, through 09:05:00 Taipei)
```powershell
# Manual open quote and IR0001 index stream capture
.\.venv\Scripts\python.exe scripts\capture_ml_arena_forward_candidates.py `
  --phase open `
  --source-date <TODAY_IN_TAIPEI> `
  --output-root output\ml_arena_forward_capture `
  --symbol <CODE_1> `
  --symbol <CODE_2> `
  --symbol <CODE_3>
```

### Exit Codes and Operator Interpretations

| Exit Code | Meaning | Operator Remediation |
| :--- | :--- | :--- |
| `0` | Clean Completion | All requested sources captured before cutoff with zero degradation. |
| `1` | Authentication / SDK / Runtime Fatal Error | Check Credential Manager, certificate validity, or network connectivity. |
| `2` | Argument / Path Validation Error | Correct CLI arguments, date format (`YYYY-MM-DD`), or safe output root. |
| `3` | Degraded / Incomplete Capture | Inspect `run_manifest.json` diagnostics. Check if cutoff was missed or endpoint data was partial. |

---

## 7. Manual Validation Matrix

> [!IMPORTANT]
> In accordance with offline staging instructions, all test cases below are documented for future manual execution by human operators when live access is authorized. **All tests are currently marked `not_run`.**

| Test ID | Category | Scenario / Description | Expected Behavior | Status |
| :--- | :--- | :--- | :--- | :--- |
| `TC-SAFE-01` | Path Safety | Pass `--output-root` pointing to parent repo `data/` | Rejects path with `ValueError`, exits with code `2`. | `not_run` |
| `TC-SAFE-02` | Path Safety | Pass `--output-root` with symlink or `..` path traversal | Rejects path, exits with code `2`. | `not_run` |
| `TC-SAFE-03` | Path Safety | Pass `--output-root` containing `.sqlite` or `.db` | Rejects path, exits with code `2`. | `not_run` |
| `TC-ARG-01` | Input Validation | Run CLI without any `--symbol` | Rejects invocation with argument error, exits code `2`. | `not_run` |
| `TC-ARG-02` | Input Validation | Pass invalid date format `--source-date 20261109` | Prints error expecting `YYYY-MM-DD`, exits code `2`. | `not_run` |
| `TC-ARG-03` | Input Validation | Pass symbol count exceeding limit (> 100) | Rejects with count limit error, exits code `2`. | `not_run` |
| `TC-AUTH-01` | Security | Run with missing credentials in keyring/env | Prints sanitized missing credentials error, exits code `2`. Secrets never logged. | `not_run` |
| `TC-AUTH-02` | Security | Run with invalid API key or bad cert password | Prints sanitized login failure message, exits code `1`. No password/key logged. | `not_run` |
| `TC-CLOSE-01` | Close Phase | Run `--phase close` before 17:00:00 Asia/Taipei | Captures 240d daily candles; requires at least 120 unique dated OHLCV rows and a verifiable source-date bar for a non-degraded response. Artifacts include SHA-256 digests and `candidate_only=true`. Exits code `0`. | `not_run` |
| `TC-CLOSE-02` | Close Phase | Run `--phase close` after 17:00:00 Asia/Taipei | Captures candles, preserves artifact, marks `degraded_late`. Exits code `3`. Timestamp not moved backward. | `not_run` |
| `TC-OPEN-01` | Open Phase | Run `--phase open` before 09:05:00 Asia/Taipei | Captures only on the current Taipei session date, waits until 09:00:05 before quote requests, verifies provider date timestamps where available, and records whether the stream reached 09:05:00. An early stop is degraded. Exits code `0`. | `not_run` |
| `TC-OPEN-02` | Open Phase | SDK websocket client missing or unsupported | Fails closed on websocket, records `websocket_status = "unavailable"`, marks degraded, exits code `3`. | `not_run` |
| `TC-OPEN-03` | Open Phase | Quote response has null `openPrice` | Records quote, marks symbol `degraded_missing_open`, manifest degraded, exits code `3`. | `not_run` |
| `TC-BOUND-01` | Bounds | Response payload exceeds 5 MB | Fails write with size limit exception; total run bytes preserved within 50 MB. | `not_run` |
| `TC-COLL-01` | Storage | Multiple consecutive runs on same date | Creates distinct UUID run folders; never overwrites previous runs (`exist_ok=False`). | `not_run` |

---

## 8. 2026-11-07 Real-Data Candidate and Source Audit

### 8.1 Fastest Existing Candidate Window

An isolated Fubon candidate bundle was assembled from 20 symbols with 167 daily bars per symbol. It contains 3,340 equity bars dated 2026-03-05 through 2026-11-06, plus 45,257 one-minute `IR0001` index bars. The candidate cross-section has 126 decision dates from 2026-04-02 through 2026-10-05; the last T+21 endpoint is 2026-11-06. It contains 2,520 sample keys and exceeds the requested 60/120-date history-length thresholds.

The 20-symbol retrospective liquidity/current-survivor candidate list is:

`2308`, `2313`, `2317`, `2327`, `2330`, `2337`, `2344`, `2345`, `2367`, `2368`, `2383`, `2408`, `2454`, `3017`, `3037`, `3189`, `3481`, `3715`, `6770`, `8046`.

This is a retrospective liquidity/current-survivor candidate list; historical Taiwan 50 / Mid-Cap 100 membership and point-in-time universe evidence remain unverified. The Fubon daily-candle documentation states that the daily history update completes around 16:30, so this candidate uses a 17:00 Asia/Taipei cutoff. All 7,560 candidate feature cells lack qualifying availability receipts, and no sample is qualified. Of 2,520 label candidates, 2,500 are degraded and 20 are missing. The `IR0001` one-minute history contains 09:00 opening observations. For an open-to-open label, the price observation may be the opening value; 09:05 is the contracted maturity time, not necessarily a separate 09:05 price. The historical download receipt does not prove the value was received at the original maturity. The candidate label formula remains undecided between arithmetic and relative excess return. The validator returned `REJECTED_NOT_FOR_TRAINING`, with `validated_qualified=0`.

393 candidate sample horizons cross at least one corporate-action event. Excluding only those label horizons leaves 2,127 candidate rows across the same 126-date outer window; each date retains 7–20 symbols, and only 32 dates remain full 20-symbol cross-sections. A stricter screen also excludes feature lookbacks containing flagged event dates: 409 lookback keys overlap 12 label-event keys, so the union removes 790 and leaves 1,730 candidate rows, with only 3 full 20-symbol cross-sections. These are event-screened candidate counts, not qualified samples; unobserved events and the total-return treatment remain unresolved.

Twenty `2313` horizons cross the 2026-06-22 paid-rights event and remain unresolved. They are the 2026-05-21–2026-06-17 decision dates; `adjusted=true` prices match raw prices around that event. The current `adjusted=true` price history therefore has no verified complete shareholder total-return contract. All 7,560 feature cells still have null `available_at` and qualified values, all 2,520 canonical labels and `label_available_at` values are null, and the bundle's request/response receipts are retrospective captures from 2026-11-07. The universe is retrospective, not point-in-time. See the isolated diagnostic run `baldr_arena_diagnostic_20261107T0958Z` for its bundle hash and detailed quality report; it remains local candidate evidence and is excluded from arena input and Drive/Colab transfer.

### 8.2 Official Benchmark and Opening-Price Sources

- **Official MIS publication and route check (2026-11-08)**: TWSE's 2022 notice says total-return indices have been published on the MIS `TIDX` page every five seconds during 09:00–13:33 since 2022-06-27, and its appendix lists TAIEX TRI. The official FIX/FAST index-code table maps `IR0001` to TAIEX total-return index. A read-only browser navigation to the documented legacy route redirected to the current MIS landing page; its visible cards showed price indexes, and a system notice said values during 2026-11-06–08 were not official. This browser result does not negate the official publication notice. The accessible [TWSE five-second index report](https://www.twse.com.tw/exchangeReport/MI_5MINS_INDEX?date=&response=html) lists TAIEX price and sector indexes. The primary sources establish a live official display route, but the reviewed material does not define a machine-readable TIDX API, field/time semantics, exact 09:05 tick availability, historical replay, or actual receipt latency. No `IR0001` value or receipt was accepted from the browser check. See the [TWSE 2022 announcement](https://twmonthly.twse.com.tw/front/content/8a8185be81744b380181896176ad0001?date=Jul.+2022), [FIX/FAST code table](https://www.twse.com.tw/downloads/en/products/FIXFAST_manual-Eng.pdf), and [current MIS page](https://mis.twse.com.tw/stock/).

- TWSE methodology explicitly distinguishes the price index from the total-return index and says both are calculated and transmitted every five seconds during trading. The 2022 announcement dates intraday publication from 2022-06-27. This confirms an official intraday TRI exists, but does not prove the currently listed E-Shop historical file contains `IR0001` or that a historical opening observation/receipt can be retrieved. See the [TWSE methodology](https://twse-regulation.twse.com.tw/TW/law/DAT0201_print.aspx?FLCODE=FL047579) and [2022 announcement](https://twmonthly.twse.com.tw/front/content/8a8185be81744b380181896176ad0001?date=Jul.+2022).
- The official [TWSE domestic-index ISIN table](https://isin.twse.com.tw/isin/e_C_public.jsp?strMode=11) identifies `IR0001` as `TAIEX TRI` and `IX0001` as `TAIEX`. The official [TAIEX Total Return historical page](https://wwwc.twse.com.tw/en/indices/taiex/mfi94u.html) says daily history is provided from 2003-01-01, but it does not provide a historical 09:05 observation or receipt timestamp.
- TWSE's official [daily TAIEX price-index history](https://www.twse.com.tw/zh/indices/taiex/mi-5min-hist.html) provides daily open/high/low/close from 1999-01-05, and the OpenAPI lists `/indicesReport/MI_5MINS_HIST`; the official daily `IR0001` close series starts 2003-01-01 and is listed as `/indicesReport/MFI94U` in the [OpenAPI catalog](https://openapi.twse.com.tw/). This creates a candidate reconstruction for an `IR0001` open while preserving a total-return benchmark.
- From the TAIEX methodology's common market-value numerator and daily price/TR base values, an `IR0001` opening level can be reconstructed as `TAIEX_price_open × (IR0001_close / TAIEX_price_close)` for the same date. The 2023 methodology gives both indexes the same market-value numerator and adjusts the TRI base for cash dividends, so the ratio is constant intraday on unrounded same-session values under that calculation. Public daily index levels are rounded, making this reconstruction approximate. A read-only comparison against the existing local Fubon candidate found that all 126 rounded 20-day benchmark returns matched at 0 bp, but that does not establish an authoritative opening observation, receipt, or cloud-use right. Keep reconstructed-value provenance explicit and validate against an authoritative intraday TRI sample before treating it as the canonical benchmark. See the [TAIEX methodology](https://twse-regulation.twse.com.tw/m/LawContent.aspx?FID=FL047579), [2023 methodology PDF](https://www.twse.com.tw/downloads/zh/products/indices/IndexS02.pdf), and [2022 methodology version](https://twse-regulation.twse.com.tw/TW/law/DAT0601_print.aspx?FLCODE=FL047579&FLDATE=20220621&LSER=001).
- A read-only 2026-04–2026-11 comparison joined the official daily price-index OHLC and official daily `IR0001` closes to the existing local Fubon 09:00 candidate opens. Across **126** unique T+1-to-T+21 windows (**252** endpoint values; no missing comparisons), the reconstructed endpoint differed from the vendor candidate by median **0.007848**, p95 **0.017860**, and max **0.024842** index points. All 126 rounded 20-day benchmark returns matched at **0 bp**. This is useful cross-source numerical validation, not proof that Fubon's field is an official receipt or permission to transfer its data; keep the reconstruction provenance and vendor limitations attached.
- The TWSE [Every 5 Seconds Index product](https://eshop.twse.com.tw/en/product/detail/b36944ac1b794fcfaf21868b39fc517d) lists a `TAIEX` time series, starts on 2004-03-01, is produced around 13:40, and lists internal/external prices of NT$100/NT$300 per month. The product page does not explicitly identify its `TAIEX` field as the total-return index; its file format changed on 2026-03-02. The current schema and historical contents must be confirmed before using it as `IR0001` or ordering it.
- A separate official [TAIEX constituents file](https://eshop.twse.com.tw/en/product/detail/3b64b2afd8d44a5183166e26e8d6f53e) explicitly includes both Price Index and Total Return Index fields, with daily files generated at 18:30 and history from 2008-06-12. It may support a daily close-to-close fallback, but does not provide the required 09:05 opening TRI observation. Listed prices are NT$30,000/month internal use or NT$60,000/month external use, so no product has been ordered.
- TWSE's [Common Stock EX-Right product](https://eshop.twse.com.tw/en/product/detail/41e3dd4d39364aac948a666a0557cbde) provides common-stock cash/stock dividends, cash capital increases, subscription terms, and capital-reduction/resumption records from 2005-03-01. A read-only reconciliation found that all 22 local sidecar events in the covered window match TWSE TWT49U results (2026-03-17–2026-09-16, 19 symbols); the 22 are a candidate dividend/rights scan, not a complete event ledger. TWT49U excludes some bundled reductions/splits, no TPEx action-result source is present, and the local source query ends 2026-10-26 while the label window extends to 2026-11-06. The 2313 paid-rights event remains unresolved for shareholder total-return treatment. Listed prices are NT$5,000/year internal use or NT$10,000/year external use; no order has been placed.
- TWSE's separate [Ex-Right and Ex-Dividend Information product](https://eshop.twse.com.tw/zh/product/detail/c96acc4e31d442eab373414c9f134844) includes ordinary-stock dividend and paid-increase records plus a common-stock capital-reduction file, produced daily at 08:10. The catalog lists NT$5,000/year for internal use and NT$10,000/year for external use. Internal use is restricted to the subscriber; external use permits transmission to its information users subject to the online terms, which also restrict further transmission. This is a concrete source candidate for reduction coverage, but it has not been purchased and its terms do not yet establish that private Google Drive/Colab/Gemini processing is permitted.
- A separate latest read-only scan of the shadow adjustment sidecar over the fixed 20-symbol cohort and 2022-08-25–2026-11-06 found 24 2026 event rows across 19 symbols, dated 2026-01-06–2026-09-16; the sidecar manifest reports 1,417 factors overall. Its source coverage is 2026-only and `prospective_only=true`; it has no 2022–2025 event coverage or TPEx action source. All 24 filtered rows have an `available_at` assigned to Taipei event-day end by the sidecar policy, not an independently verified original publication/receipt time or historical version. `2337` has zero rows in this sidecar slice, which is not evidence that it had no corporate actions. The scan did not complete an event-to-OHLC join. These rows can support candidate reconciliation only; they do not qualify adjusted decision features or total-return labels.
- TWSE's [information-services FAQ](https://wwwc.twse.com.tw/en/products/information/qa.html) says it can produce custom historical files for a user-selected period or time in Excel/Text. That is a concrete inquiry path for `IR0001` at the opening observation time. The FAQ also describes an own-use exemption for value-added information, but whether private Google Drive/Colab processing qualifies must be confirmed for this exact use.
- The matching Government Open Data catalog entries list free **Government Open Data License v1** coverage for [listed-stock daily OHLC](https://data.gov.tw/dataset/11549), [daily TAIEX return-index values](https://data.gov.tw/dataset/11871), and [TAIEX price-index OHLC](https://data.gov.tw/dataset/11755). The license permits reuse, copying, transmission, and adaptation without additional written permission, with source attribution. This supports private Colab/Drive processing for data actually covered by these catalog entries. The OHLC price-index entry describes the latest month only; coverage of older `MI_5MINS_HIST` archive responses is not established by that entry. The [listed-stock ex-right preview](https://data.gov.tw/dataset/89748) and [TPEx ex-right calculation results](https://data.gov.tw/dataset/11633) also list the open-data license, but these do not by themselves prove a complete event ledger for capital reductions, mergers, or paid-rights treatment. Do not infer blanket licensing for all TWSE OpenAPI responses from the three matched entries.
- The TIP [five-second index product list](https://eshop.twse.com.tw/zh/category/sub/56) includes `IR0114` (Mid/Small-Cap 300 Total Return Index) and does not list `IR0001`. `IR0114` starts on 2018-12-24 and covers a narrower universe than the TAIEX broad-market benchmark. The official [IR0001 page](https://taiwanindex.com.tw/indexes/IR0001) refreshes every minute and points to end-of-day official values in historical data; it does not provide an exact 09:05 source receipt.
- The TWSE [individual daily trading page](https://accessibility.twse.com.tw/zh/trading/historical/stock-day.html) provides stock OHLC from 2010-01-04; the TPEx [individual daily trading page](https://www.tpex.org.tw/zh-tw/mainboard/trading/info/stock-pricing.html) provides data from 1994-01. These pages provide raw OHLC; a shareholder total-return open must be derived from a separately versioned event ledger.
- Fubon documents date-query historical endpoints for dividend/ex-right events and capital changes (reductions, par-value changes, splits). They are a possible event-feed candidate, but the docs do not establish complete historical coverage or revision snapshots; reconcile them against exchange records before using the event-free screen. See [Fubon dividends](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/corporate-actions/dividends/) and [Fubon capital changes](https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/corporate-actions/captital-changes/).
- Official corporate-action reference prices support ex-date calculations. Actual opening-auction trades and adjusted shareholder total-return opens are separate observations. The TWSE ex-right/ex-dividend result source starts 2003-05-05 and excludes some bundled reductions/splits; its reduction-resumption data starts 2011-01-01. TPEx ex-right/ex-dividend history starts 2008-01-02, with reduction-resumption reference data from 2013-01. A total-return label needs a versioned event ledger and an explicit policy for dividends, paid rights, reductions, splits, receivables, and unlisted entitlements. See [TWSE ex-right/ex-dividend results](https://wwwc.twse.com.tw/zh/announcement/ex-right/twt49u.html), [TWSE reduction data](https://wwwc.twse.com.tw/zh/announcement/reduction/twtauu.html), [TPEx ex-right/ex-dividend results](https://www.tpex.org.tw/zh-tw/announce/market/ex/cal.html), and [TPEx reduction data](https://www.tpex.org.tw/zh-tw/announce/market/reduction/reference.html).

### 8.3 Collection Decision and Handoff Gate

No E-Shop product was ordered and no seller was contacted. One read-only request to the public TWSE `MI_5MINS_HIST` endpoint inspected the current five daily index OHLC rows for 2026-11-02–2026-11-06 to confirm the live response shape; the response was not saved into an arena bundle or sent to a third party. The matching data.gov.tw catalog entries above provide a licensed route to collect their covered daily data prospectively and process it privately in Colab/Drive with attribution; this is not blanket permission for historical archive responses or unrelated feed data. Fubon's API terms warn against transferring, reselling, sublicensing, or sending its market data to third parties; do not transfer the existing Fubon candidate bars to Gemini/Drive/Colab without an applicable written permission or license. The paid TWTB4U daily constituent file remains a separate license; its product terms do not explicitly settle private Colab processing. The existing candidate bundle remains local and rejected for training.

On 2026-11-08, the authorized no-save ODL preflight received valid schemas from all six configured TWSE endpoints (stock daily bars, TAIEX price OHLC, TAIEX TRI daily values, ex-right preview, suspension snapshot, and trading calendar); `saved_source_data=false`. The enabled capture task is configured for Monday–Friday at 17:20 Asia/Taipei, first run 2026-11-09. It uses an interactive user token and requires the user session logged in, network available, AC power, and the computer awake. This verifies endpoint reachability and schedule configuration only; no candidate data run has occurred yet. Because capture begins at 17:20, a prospective v2 decision cutoff must be fixed after receipt (planned 17:30 Asia/Taipei); the current v1 validator's fixed 17:00 cutoff cannot validate these ODL samples. Any required source received after 17:30 must remain degraded. The ODL field `decision_at_candidate_utc` is the latest successful response receipt, not the fixed decision time, and must remain separate from v2 `decision_at`.

There is a field-semantics mismatch to resolve before building labels: the user contract calls for `label_available_at` to equal T+21 09:05 maturity, while the current real-bundle validator treats `label_available_at` as an actual receipt timestamp and requires receipt evidence at or after maturity. A versioned schema should keep `label_available_at` as the contracted T+21 09:05 maturity and store each source receipt, label computation time, and `effective_label_usable_at` separately. The effective usable time must be no earlier than maturity, all required source receipts, and label computation; never infer a receipt from maturity. The equity and benchmark opening observation timestamps/values at T+1 and T+21 are also distinct fields. Maturity at 09:05 does not prove a source delivered the observation at 09:05, nor does an opening observation prove a contemporaneous 09:05 index quote.

The current v1 validator is also incompatible with the ODL receipt shape. ODL correctly leaves `source_available_at_utc` null when the catalog provides no exact publication time and records actual `received_at_utc`; v1 requires both timestamps and requires every feature's receipt to follow both equity and benchmark receipts. That would reject this ODL path and can force unrelated source dependencies or fabricated publication times. V2 should bind each feature to only its actual source dependencies, keep unknown publisher time null, and record actual receipt plus feature-computation time. V1 calculates the selected excess-return formula from the raw endpoint values and checks the result against the integer label; the remaining concern is to make the v2 formula ID, return basis, and rounding order explicit and independently reproducible. Finally, v1's substring checks for `adjust`/`total_return`/`open` and non-empty benchmark IDs do not prove an adjusted total-return price basis or `IR0001` identity; v2 needs exact contract enums and source lineage. The updated ODL collector now writes `trading_calendar.json` with the parsed session rows used by the run, source receipt metadata, full-response hash, and a hash of the parsed rows while keeping the raw response body non-persisted. The calendar artifact improves T+1/T+21 session mapping lineage but is not yet consumed by a real-bundle builder or validator.

Gemini's latest offline-skeleton changes are engineering evidence only: the reported tests exercise synthetic records, synthetic symbols, and synthetic source IDs. The report states that five scoped tests, `py_compile`, and scoped `mypy` passed; these results have not been independently rerun in this task. The skeleton now encodes the T+1/T+21 offset and fold checks, but its `ArenaOutcomeLabel.label_available_at` is still used as the synthetic maturity/causal timestamp. It does not migrate the real-bundle schema's separate actual-receipt semantics and does not qualify any real market sample. Treat it as a useful synthetic harness, not the real-data handoff gate.

The existing prebuilt candidate bundle covers **2026-04-02 through 2026-10-05** for the 20 symbols above, with its last T+21 endpoint on 2026-11-06; its qualified-sample count is **zero**. The formal database has a longer raw feature history, described below, but no closed stock total-return label source. The reconstructed benchmark now matches the local vendor candidate's rounded 20-day returns across all 126 windows, while the source's actual opening receipt and retrospective Fubon transfer rights remain unverified. Prospective collection is now scheduled from the data.gov.tw-listed open-data sources, with a fixed explicit research universe and source-specific ODL v1 attribution recorded. The first run is scheduled for Monday 2026-11-09 at 17:20 Taipei time, provided the current user is logged in and the computer is awake and on AC power. Starting that session, 60 decision dates with a strictly captured 20-session feature warm-up and a 21-session label tail require **101 sessions** (weekday-only estimate: first decision 2026-12-07, 60th decision 2027-02-26, final label maturity 2027-03-29). For 120 decision dates the total is **161 sessions** (weekday-only estimate: 120th decision 2027-05-21, final maturity 2027-06-21). These calculations count weekdays, including dates that may be TWSE holidays; actual dates will move later for exchange holidays or missed captures. The official TWSE calendar currently displays 2026 only, so 2027 dates are estimates until published. The Colab/Gemini handoff still requires a locked stock-action policy, captured source receipts, a proven benchmark-open method, a schema/build path, and a pre-registered symbol list.

The current real-data path is **validate-only**: no real-bundle builder was found, the Colab runner trains the synthetic demo, and the validator does not enforce the input bundle's declared schema version. It checks receipt timestamp consistency but does not bind feature values to source IDs/versions and immutable raw-response hashes; its own report keeps source-authority and receipt-authenticity verification false, and training authorization false. The next implementation boundary is therefore a versioned v2 contract plus a local-only real-bundle builder, with exact Government Open Data dataset IDs, license version, attribution, response receipts, and immutable raw-response hashes represented explicitly. A passing structural validator alone cannot authorize arena training.

### 8.4 Formal Database Price-History Coverage

A read-only SQLite inspection found `daily_prices` with 5,384,328 rows for 2,218 symbols from 2014-01-02 through 2026-11-06. The 18 longer-listed symbols from the candidate list (`2308`, `2313`, `2317`, `2327`, `2330`, `2337`, `2344`, `2345`, `2367`, `2368`, `2383`, `2408`, `2454`, `3017`, `3037`, `3189`, `3481`, `8046`) all have rows on 3,038 common dates from 2014-01-02 through 2026-11-06. All 20 candidates have rows on 968 common dates from 2022-08-25 through 2026-11-06; each of those dates matches a `TAIEX` row in `market_indices`. The all-20 price sample has one row with a missing OHLCV field (`2317`, 2025-07-30), and no nonpositive or OHLC-order-invalid prices in the inspected rows.

`market_indices` contains only daily `TAIEX` records (3,133 rows over 2014-01-02–2026-11-06), not `IR0001` TRI. The `daily_prices` schema has raw OHLCV and indicators but no per-row `available_at`, source-version/PIT receipt, or adjusted-total-return fields. These database ranges are the best historical feature candidates; they do not close the label or PIT contract and do not change the qualified-sample count of zero.

### 8.5 Shortest Qualified-Data Path

**Pending supplier questions (draft only; no supplier has been contacted and no order has been placed):**

- For TWSE E-Shop A06, does the delivered schema contain the exact IR0001 TAIEX total-return series, with observations available at or before 09:05 on every session? What do its timestamp fields mean, and what is its historical coverage?
- Do the A06 terms permit this individual subscriber to process source files and derived arena features privately in Google Drive/Colab, including offline model training? Does “external use” allow that flow, or is prior written consent required?
- For TWSE TWT48, what corporate-action events and historical dates are covered, including capital reductions, stock/cash dividends, rights issues, and reorganizations? What cloud-processing and derivative-use terms apply?
- What are the exact data fields, publication/receipt semantics, attribution requirements, and costs for the relevant A06/TWT48 products?

Until these points are confirmed, paid source data stays unacquired and no paid or Fubon-derived market data is uploaded to Drive/Colab/Gemini. The local Open Data License v1 path remains separate from E-Shop products.

Historical database rows can seed candidate features but cannot establish when the exact historical response was received. TWSE MFI94U and ODL dataset 11871 provide daily TAIEX total-return index values from 2003-01-01; these are daily values, not historical T+1/T+21 opening observations. The official MIS TIDX notice and code table establish live IR0001 publication/display, but reviewed sources do not define a machine-readable API contract, guarantee an exact 09:05 tick, expose a historical 09:05 replay, or provide actual receipt/latency semantics. The paid A06 “Every 5 Seconds Index” page lists TAIEX and other index fields but does not explicitly identify IR0001. Do not infer an opening observation from daily closes. The price-open/TR-close reconstruction is mathematically supported on unrounded same-session inputs but remains approximate with published rounded values and needs authoritative intraday validation. See the [TWSE MFI94U history page](https://wwwc.twse.com.tw/en/indices/taiex/mfi94u.html), [ODL dataset 11871](https://data.gov.tw/dataset/11871), [TWSE 2022 TIDX announcement](https://twmonthly.twse.com.tw/front/content/8a8185be81744b380181896176ad0001?date=Jul.+2022), [FIX/FAST code table](https://www.twse.com.tw/downloads/en/products/FIXFAST_manual-Eng.pdf), [TAIEX methodology](https://twse-regulation.twse.com.tw/ENG/TW/law/DOC01.aspx?FLCODE=FL047579&FLNO=4), and [A06 product specification](https://eshop.twse.com.tw/en/product/detail/b36944ac1b794fcfaf21868b39fc517d).

Paid E-Shop subscription terms restrict transmitting product data or derivatives to third parties through the internet without prior written TWSE consent; the listed external-use option also restricts downstream forwarding. TWSE's non-display guidance covers data-feed use and leaves the relevant research category/fee to confirmation; public MIS browsing does not itself establish private Colab/Drive model-use, storage, or replay rights. Confirm the exact IR0001 fields, timestamp/receipt semantics, permitted retention, and cloud/non-display terms before acquiring or collecting a machine feed for Colab. Historical feature PIT must distinguish source publication/availability from today's retrieval receipt and bind both to source-version evidence. For prospective captures, retain source values, actual response receipts, and the fixed decision cutoff separately. At each T+1/T+21 endpoint, record the opening observation time/value and keep the T+21 09:05 contractual maturity separate from actual receipt and computation times. See the [TWSE E-Shop terms](https://eshop.twse.com.tw/en/shopping/finishOrder/?show=true&showTIP=), [TWSE non-display guidelines](https://www.twse.com.tw/downloads/en/products/Non-Display_End_User_Guidelines.pdf), and [TWSE information-services FAQ](https://wwwc.twse.com.tw/zh/products/information/qa.html).

The 20-symbol candidate list has a partial public index-membership chain for the 2026-04-02 sample start: Taiwan 50 candidates are `2308`, `2317`, `2330`, `2454`, `2327`, `2345`, `2368`, `2383`, `2408`, and `3017`; Mid-Cap 100 candidates are `2313`, `2344`, `3037`, `3189`, `3481`, `6770`, and `8046`. `2337` was not yet an index member on that date because its March 2026 addition was reversed/deferred; `2367` and `3715` remain unknown from the public evidence reviewed. The 2344/3037/2337 changes require the March 19 reversal and April 2 rescheduling notices; using only the March 6 review would misclassify the 2026-04-02 snapshot. Much of the remaining list is supported only by insertion/deletion notice chains, not a complete daily constituent snapshot. The September review changed Taiwan 50 and Mid-Cap 100 membership effective 2026-09-21. Its announced constituent changes do not include the 17 candidates listed above; for a prospective November pilot, those 17 are the stronger candidate subcohort, while `2337`, `2367`, and `3715` should stay outside the qualified list until membership evidence is resolved. This remains a small current/research cohort, not a complete PIT market denominator, and any off-cycle change before the capture start must be checked. See the [TIP March review](https://taiwanindex.com.tw/news/405), [FTSE March 19 reversal](https://research.ftserussell.com/products/index-notices/home/getnotice/?id=2619113), [FTSE April 2 update](https://research.ftserussell.com/products/index-notices/home/getnotice/?id=2619240), and [TIP September review](https://taiwanindex.com.tw/news/450).

TWSE's paid [TWTB4U daily constituent file](https://eshop.twse.com.tw/zh/product/detail/793e7c3c28e04a7c9c9675583c624f03) is the direct route to daily Taiwan 50/Mid-Cap 100 flags from 2014-01-06; it is produced at 22:30 for next-day reference and permits up to five years per order. The listed price is NT$1,500/month internal use or NT$3,000/month external use. The E-Shop's [terms](https://eshop.twse.com.tw/zh/shopping/finishOrder?show=true&showTIP=) restrict use and transmission; they do not explicitly settle private Google Drive/Colab processing. No file was ordered or downloaded, and Colab use is not approved by inference from the internal-use price. Therefore neither this notice chain nor the retrospective liquidity-selected 20 symbols may be treated as a full historical point-in-time universe.

The fixed 20-symbol list is frozen as a research-only prospective cohort; index membership is optional for this small pilot and must not be inferred from the 2026 retrospective list. The new ODL collector saves only selected rows plus per-row/selected-payload hashes and full-response SHA-256 receipts; it does not retain the broad full-market response bodies. It captures listed-market price/index rows, daily TRI closes, the ex-right preview, and suspension snapshots. The existing `capture_ml_arena_forward_candidates.py` remains a separate Fubon candidate-only path; its documented live validation matrix is marked `not_run`. For Colab, use only data covered by the listed Government Open Data license (record attribution and dataset IDs), or obtain written permission for any Fubon, paid E-Shop, or other source not covered by that license. Before real training, resolve the `label_available_at` versus maturity mismatch, obtain a source-qualified 09:05 TRI open or validate a documented reconstruction against authoritative observations, establish complete corporate-action treatment, and implement the real-data bundle builder/validator path. Until these gates pass, only local candidate validation is allowed.
