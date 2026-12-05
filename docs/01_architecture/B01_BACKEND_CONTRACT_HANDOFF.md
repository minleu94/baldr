# B01 後端資料契約與責任交接

本次盤點基於 `bac8ccde459cc8eae1a872edaacd5adf5c5ca5f3`，承接 [B00 基線](../06_qa/B00_BACKEND_BASELINE_20261204.md)。優先候選是 TPEx 逐列來源證據讀回，其次是 B03 更新狀態組裝。B01 的可交付結果是兩張可獨立執行、可回退的工程卡及其契約。現行產品程式與正式資料未因本盤點修改。

## 一、TPEx 同次逐列證據

### 呼叫與保存路徑

```text
Quick CLI
  → update_tpex_daily_price_range → TpexDailyPriceSource
  → 官方 response、custody、daily_price_tpex CSV、download projection
  → _sync_daily_price_files_with_twse_evidence
  → UpdateService.sync_source_to_sqlite("daily_price_files")
  → revision guard → daily_prices upsert／commit
  → tpex_daily_price_publication.publish_sqlite_row_evidence
  → 原 response／receipt／CSV／merged frame 核驗
  → _read_sqlite_row → create-only publication
  → Quick source bundle → recommendation／Forward／研究 fetched-row verifier
```

Quick 只轉交本次 source custody 中的 projection descriptor。同步服務先 upsert，再分別發布 TWSE 與 TPEx 證據；發布例外會由同步服務轉成 `tpex_row_evidence.status=unknown`，已提交的行情與同步成功結果保留。資料源和證據的明確契約見[每日來源契約](../03_data/DAILY_SOURCE_SNAPSHOT_CONTRACT.md#tpex-日價同次逐列來源證據track-b)。入口與呼叫分別見 [Quick](../../scripts/scheduled/run_daily_data_update_quick.py)、[更新服務](../../app_module/update_service.py) 及 [TPEx publication](../../data_module/tpex_daily_price_publication.py)。

| 項目 | 本路徑的契約 |
|---|---|
| 粒度、鍵 | 日價實體表以 `(證券代號, 日期)` 為 primary key。證據使用來源市場、日期、股票代碼、raw ordinal 與 hash。實體主鍵不能排除不同日期字串正規化後相同的邏輯鍵。 |
| 類型與單位 | DB 原始 schema 的日期與代號為 TEXT，價格為 REAL，成交股數／金額等為 INTEGER。證據 hash 的數字由 Decimal 正規化；保留原 17 欄、NULL／空字串及非有限數／指數界線。不得據 DB REAL 展開新的金融核心 float 計算。 |
| 時間與資格 | `observed_at` 是當次 response 本機觀測，`written_at` 不得早於觀測。來源發布時間與 available_at 為 unknown，formal／PIT／training 為 false。不得把觀測時間升格為可得日或用途接受。 |
| 版本與品質 | 原 response、custody／observation receipt、CSV、projection manifest、每列及 publication 都由 SHA 與 create-only 路徑連結。原 parser 重建的勝出 ordinal 與 17 欄是核對依據。 |
| writer 與 reader | 原行情由更新服務與既有 DBManager upsert。publication 由 data 層寫入 output，consumer 的 `verify_fetched_daily_price_rows` 核驗既有 artifact 與實際 fetched row。不得建立第二份行情真值。 |
| 失效與缺件 | 無本次 descriptor 回 `unknown/producer_manifest_missing`。合併 frame 的邏輯鍵數量不等於 1、資料庫匹配筆數不等於 1、hash 不同時該列不發布；零合格列回 `unknown/no_unambiguous_sqlite_readback_rows`。來源 bytes 或身分錯誤維持原例外和上層處理。 |

當日隔離 publication 範例為 schema `tpex-daily-price-sqlite-publication.v1`，資料日期 `20261204`、代碼 `1240`、raw ordinal 110、projection 與 SQLite row hash 相同，三項正式資格皆 false。完整原始結果和 bytes hash 見 B00 的 `evidence/publication-replay/replay.log` 與其指向的隔離 artifact。此例只支持該次重放。

發布函式目前沒有取消 callback，逐列讀回發生在原同步 commit 後。B04 應量測既有中斷和失敗邊界，讓上層既有結果保持一致；任何新增取消協定都需要先說明 commit 已完成時的回傳與重試語意。

### 查詢相容性與實作裁決

現行查詢對 DB 的日期 `CAST AS TEXT` 後移除 `-` 與 `/`，代碼也 `CAST AS TEXT` 後比較，且每筆建立連線、前後檢查 DB 身分。例子中 `20261204`、`2026-12-04`、`2026/12/04` 可映成相同日期。單以實體主鍵查 `('1240','20261204')` 找到一筆，仍可能漏掉同代碼的 `2026-12-04` 第二筆，從而把原本的歧義誤判成唯一。SQLite TEXT affinity、NULL、前導零、特殊代號與歷史資料也須實際驗證。

**B04-A 第一切片**由 [TPEx publication](../../data_module/tpex_daily_price_publication.py) 保有來源驗證與證據發布 ownership。在原日期正規化及代碼 CAST 條件之外增加代碼等值條件，使用現有複合主鍵前綴，保留逐列獨立唯讀連線與 DB 身分檢查。不得以單一標準日期的等值查詢取代歧義判斷。混合日期、前導零、NULL、DB 替換及讀回中寫入均需定向回歸。

| 決策 | B04 執行要求 |
|---|---|
| 可寫範圍 | 首選 `data_module/tpex_daily_price_publication.py` 與具名 TPEx／跨來源測試。只有證明無法在此收斂時才提新小型 reader，保留 public import。原 Quick、DB schema、TWSE 與其他 consumer 只讀檢查。 |
| 相容案例 | 相同正規化日期有多個實體鍵、字串／整數日期、前導零代號、NULL、零筆／一筆／多筆、17 欄缺值與數值型別、manifest／CSV/raw 漂移、不同市場同鍵、DB 被替換或同次讀回中發生寫入。 |
| 原始 oracle | 固定 B00 的隔離 SQLite、同次 19,728 列 merged frame、1,098／865 筆來源與 `written_at`。比較完整 publication body、逐列欄位、排序、row count、資格、例外及上層 unknown，核對 bytes／hash 或逐欄等價及時鐘差異。舊新各自保留原始收據。 |
| 效能與資源 | 與 B00 同一快照、完整 TPEx 865 列量端到端，查詢計畫由 SCAN 改為 SEARCH，發布時間不超過 60 秒、每列查詢 p95 不超過 50 ms。原 B00 的 1,026.383 秒及 20% 改善所算出的 821.106 秒為基本下限。不得減少列數、來源核驗或 fallback。 |
| 故障與重試 | 驗證資料庫不存在、讀回中斷、來源檔被改、partial publication、重試、取消或中途例外，對照原有同步與 publication 終態。需要新行為時先另行設計，不能直接以「更安全」改寫原契約。 |
| 回退 | 記錄實作前 SHA／精確 diff，先在隔離 checkout 與隔離資料還原程式，舊 public API／已發布檔仍可讀。正式資料或 schema migration 另須明確授權。 |

已查 [TPEx 來源測試](../../tests/test_tpex_daily_price_row_provenance.py)、[Quick 交接測試](../../tests/test_tpex_daily_price_quick_handoff.py) 與[實際 fetched-row 綁定測試](../../tests/test_daily_price_publication_fetched_row_binding.py)。目前 fixture 涵蓋 raw／CSV 漂移、錯 ordinal、列變更／缺失與合併 frame 重複。新實作須補能證明混合日期格式造成多筆邏輯匹配、正常／失敗與並行版本行為的定向回歸。

## 二、B03 更新狀態

### 呼叫與資料責任

```text
Qt UpdateView._get_overview_status ─→ check_data_overview
                                     └→ 舊 service fallback check_data_status
Quick runner / 全量刷新 CLI ───────→ check_data_overview
check_data_overview_dto / check_data_status_dto ─→ 對應 dict 入口
  → 六組 SQLite 狀態 reader → compose_sqlite_status_read_model
  → freshness receipt 與 binding → enrich_status_mapping
  → dict／DTO → UI 或 scheduler 消費
```

來源表依序為 daily_prices、market_indices、industry_indices、broker_flows、technical_indicators 與 fundamental_monthly_revenues。各自的資料日期、列數、缺失與來源品質保留在 payload。SQLite 狀態 reader 使用 [ReadOnlySQLiteManager](../../app_module/sqlite_read_only.py)，不存在的 DB 返回 unavailable，不建立資料庫。freshness receipt 與目前 data／DB／output／candidate 路徑、日曆及時鐘綁定，過期或不相符保持 unknown／待重驗。[狀態 support](../../app_module/update_service_status_support.py)

`check_data_overview` 的 SQLite 路徑加 `is_overview=True`，失敗後讀輕量 manifest／CSV。完整 `check_data_status` 保留原 CSV 快速路徑及舊 fallback。兩者公開回傳 dict，DTO 包裝再呼叫各自入口；UI 有 `hasattr` 相容舊 service 與測試替身。Quick 在判定 technical current 時讀 overview 與 coverage，兩者不可合成同一項結果。全庫 OHLC 是使用者明示的獨立深度檢查。

既有隔離 fixture 的缺 DB 範例要求 `overview["daily_data"]["status"] == "unavailable"`、`is_overview is True`，且 `technical_indicators` 也是 unavailable。正常 SQLite 範例的日期 `20260529` 投影為 `2026-05-29`、1 筆並標示 overview。這些是 [status 測試](../../tests/test_update_service_status.py) 中具名案例的輸出，其他狀態與原因仍按實際 fixture 比較。兩個狀態入口目前均沒有取消參數，耗時診斷應維持現有介面。

**B03 執行卡**應讓既有 [UpdateService](../../app_module/update_service.py) 內只有一處組建上述六項 reader mapping；原 `compose_sqlite_status_read_model` 仍負責 freshness／overview projection。優先在同檔新增一個清楚命名的窄私有方法，保留 `self._status_from_sqlite` 等可被 subclass／monkeypatch 替換的接點，除非 caller 盤點證明變更安全。建議可寫範圍為 `app_module/update_service.py` 與狀態定向測試；現有 support 可作對照。B03 和 B04 都可能修改 `update_service.py`，先由 root 指派唯一 owner、完成一張後重建另一張基準。

| 驗收項 | 精確條件 |
|---|---|
| 成功 | 兩個公開 dict、兩個 DTO 與現有 UI／Quick caller 的 keys、狀態、source、日期、count、warnings、quality、freshness 與 overview 標記逐欄對照；無新欄位或丟欄。 |
| 降級 | SQL 例外、缺 DB、缺表、CSV 不存在／錯誤、缺 freshness receipt、receipt 路徑或時鐘不符，各自維持原 fallback 與 reason。不得把 overview 導向深度掃描。 |
| 既有替身 | `NoDeepBrokerStatusService`、`NoCsvOverviewService`、UI 缺 `check_data_overview` 的 fake 及 scheduler fake 仍可運作。 |
| 讀寫與失敗 | SQLite 讀取保持 query-only、缺 DB 不建立檔案，讀取不啟動更新、排程或寫 manifest。保留取消／錯誤傳播的既有行為。 |
| 測試與效能 | 執行 [status 測試](../../tests/test_update_service_status.py)、[support 測試](../../tests/test_update_service_status_support.py)、[Quick runner](../../tests/test_scheduled_data_update_runner.py)、[UI 測試](../../tests/test_ui_qt_update_view_workbench.py) 及適用的共用 UI QA。以 B00 全庫固定時鐘的每程序 30 次資料，另做同版 before／after，關注 overview 約 1.1 秒與 SQL 次數。 |

## 三、大檔與其他 owner

| 檔案／領域 | 判斷 | 兩項可能互相牽動的改動或後續入口 |
|---|---|---|
| `app_module/update_service.py` | **可抽離一項職責** | 六組 SQLite status mapping 在兩個公開方法重複，新增狀態來源要同步修改兩處；先做 B03 的單一維護點。行情 upsert、兩市場證據發布與技術 job 保有原接口。 |
| `data_module/tpex_daily_price_publication.py` | **先補基線並保留 owner** | parser／來源 receipt 核驗與 SQLite 發布讀回放在同檔；修改資料來源核驗與修改查詢都碰同一 source／row identity。先完成 B04 等價與效能，沒有第二個獨立 owner 的證據前保留。 |
| `data_module/formal_daily_input_producer.py` | **先補基線** | preflight／clock 變動與 publication retry／ledger custody 都依賴同一次來源、時鐘與收據，可能改變重試與保存時點。先由 B07 指定一段，盤 caller 及恢復行為後再裁切。 |
| `decision_module/recommendation/evaluate.py` | **先補基線** | staged replay threshold／prefilter 與 batch 評估共同維持 policy、排序與候選狀態。改 threshold 型別可能影響 replay consumer，改排序可能影響 evaluation 結果。先由 B06 固定線上／歷史 golden，再決定可抽離的單一責任。 |
| 個股報告 | `StockResearchReportReadService` 組合 context／cutoff／section，DTO、provider adapter 與 snapshot codec 沿原模組；依 B02 補 Main providers 後選一段。 |
| 回測、Portfolio、ML、runtime | 分別沿 `backtest_module`、`portfolio_module`、`ml_module`、`runtime` 與既有 application use case；入選時才盤保存、精度與 consumer。 |

## 四、本輪驗證與限制

以單一受控 Job 執行 TPEx provenance、Quick handoff、fetched-row binding、status support 與 status 五份測試，共 **136 passed**，Job 自然排空。原始輸出與資源上限在 `output/tasks/backend-contract-b01-20261205/evidence/characterization/`。這是目前 fixture 的有限基線，混合格式邏輯重複與並行等價仍是 B04 必須新增的驗證。

SQLite inspector 回報某配置資料庫的 2026-12-04 共 1,963 列，日期及代號均為 TEXT，`2330`／`6488` 收盤欄為 REAL。該 inspector 未提供實際 DB 路徑，此觀測只作候選證據，不用來宣稱正式庫或全歷史皆只有一種格式；B00 對具名 F 槽快照的完整重放另有其來源及 hash。

角色由同一 root 依序履行 Tech Lead、Data Audit、Testing／QA 與 Documentation，沒有獨立 reviewer。B01 沒有對產品程式、正式資料或排程做變更；B04／B03 的正式變更、測試與文件同步仍須按各自任務執行。
