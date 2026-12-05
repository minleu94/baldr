# Tier-1 PIT 每日輕量快照排程規格（MOPS 首版月營收 ＋ 08:00 前美股時鐘）

> **文件狀態**：輕量排程規格（Proposed Spec，2026-11-30）。  
> **安全與隔離邊界**：本規格僅用於**免費自建前瞻原始快照累積**，一律標記 `candidate_only=true`、`formal_pit=false`、`promotion_eligible=false`。不跑回測、不修改凍結 A0 策略規則、不寫入正式 `twstock.db` 或 Paper DB。

---

## 1. 背景與目的

在 2026-11-30 完成的 ML 競技場診斷中，兩項關鍵外部資訊因缺乏「歷史逐版首次可得時間（PIT `available_at`）」而止步：

1. **E15 月營收加速度**：全案唯一在 `oof_22_24`（Rank IC `+0.0262`）與 `dev_25_26`（Rank IC `+0.0147`）兩段期間皆拉高全池 Rank IC 的外部因子，但歷史檔缺乏首版公告時間與首版原值，無法排除更正版前視偏誤（見 [`e15_rank_ic_diagnostics.json`](../../output/tasks/ml-arena-diagnostics-20261130/evidence/e15/e15_rank_ic_diagnostics.json)）。
2. **台美大盤風險時鐘（`^SOX`、`^IXIC`、`^GSPC`）**：既有歷史 Yahoo 快照缺乏逐版實際收取時間，只能用交易所時鐘代理並經 Gate 1 拒絕自動控倉（見 [`gate1_scorecard.json`](../../output/tasks/ml-arena-diagnostics-20261130/evidence/regime/gate1_scorecard.json)）。

為避免半年後研究仍卡在「沒有真實收集時鐘」，本規格定義兩支**極輕量、唯讀、只追加（append-only／create-only）**的每日快照管線，持續低成本種田累積真正乾淨的 Tier-1 PIT 原始庫。

---

## 2. 共同工程契約（兩軌共用）

| 項目 | 契約要求 |
| --- | --- |
| **隔離儲存根** | 建議寫入獨立研究快照目錄（例如 `output/pit_snapshots/mops_first_release/` 與 `output/pit_snapshots/us_close_clock/`），不得寫入正式 `twstock.db` 或 `evidence/a0/prospective/` |
| **不可變與冪等** | 採 create-only + `manifest.jsonl` 雜湊鏈；同日同鍵位元組相同可冪等跳過，內容衝突則拒絕覆寫並寫入 `NEEDS_REVIEW` |
| **雙時鐘欄位** | 每筆收據必須同時記錄 `observed_at`（實際 HTTP 取得完成時間，UTC 與 `+08:00`）與來源本身宣稱的 `source_date`／`session_date` |
| **原件保存與驗證** | 保存原始 HTTP response bytes（`.json`／`.html`／`.csv`）與 SHA-256，單次 HTTP 請求逾時上限 **35 秒** |
| **失敗隔離（Fail-Closed）** | 任一軌抓取失敗僅記錄告警與重試收據，**不得阻塞 A0 每日 21:45／07:50 主鏈** |

---

## 3. 軌道 A：MOPS 當日新公告月營收首版快照（`mops_daily_first_release_snapshot`）

### 3.1 資料範圍與來源
* **目標**：僅擷取「當日新公告或新出現」的上市（TWSE）與上櫃（TPEx）月營收公告原值，不每日重抓全市場已存在月份。
* **核心區分**：
  * `release_kind = "first_release"`：該 `(symbol, revenue_month)` 在本地快照庫首次出現的版本。
  * `release_kind = "revision"`：該 `(symbol, revenue_month)` 已存在先前記錄但數值或註記變更的新版本（保留舊版不覆寫，另存新版與差異）。
* **涵蓋欄位（最小集合）**：`symbol`、`market`（`twse`／`tpex`）、`revenue_month`（`YYYY-MM`）、`revenue_current`、`revenue_prev_year`、`yoy_pct`、`announcement_date`、`observed_at`、`raw_sha256`。

### 3.2 排程時鐘與節奏
* **主排程**：台灣交易日 **18:30（Asia/Taipei）** 執行一次（涵蓋當日盤後至傍晚公告）；若需補捉夜間公告，可於 **21:10（Asia/Taipei）** 執行一次增量補差（早於 A0 21:45 主鏈）。
* **重度集中在每月 1–15 日**：月營收法定申報集中於次月 1–10 日（遇假日順延，金融保險業可能延至 15 日）；其餘日期僅需輕量檢查是否有零星補申報／更正，耗時數秒。

### 3.3 輸出結構（建議）
```text
output/pit_snapshots/mops_first_release/
  raw/YYYY-MM-DD/<source_id>_<sha256_prefix>.bin
  daily/mops_snapshot_YYYYMMDD.json
  manifest.jsonl
```

---

## 4. 軌道 B：08:00 前美股實時收盤時鐘快照（`us_close_preopen_clock_snapshot`）

### 4.1 資料範圍與來源
* **目標標的**：對齊 [`regime_frozen_spec.json`](../../output/tasks/ml-arena-a0-phase3-20261130/regime_frozen_spec.json) 與 [`gate1_scorecard.json`](../../output/tasks/ml-arena-diagnostics-20261130/evidence/regime/gate1_scorecard.json) 所使用的三個美國指數：
  * `^SOX`（費城半導體指數）
  * `^IXIC`（那斯達克綜合指數）
  * `^GSPC`（標普 500 指數）
* **用途邊界**：本快照現階段**只供 Baldr 桌面端人工判讀警戒燈使用**，不回流控制 A0 倉位。
* **Bridge 狀態判定**：沿用凍結規格定義，記錄 `SINGLE_SESSION`、`MULTI_SESSION`、`NO_NEW_SESSION`、`LATE_UNAVAILABLE`、`DATA_GAP`、`ENDPOINT_INVALID`。

### 4.2 排程時鐘與截止線
* **主排程**：每個台灣交易日 **07:40（Asia/Taipei）** 執行。
  * 美股常規收盤為 16:00 ET（夏令時間約台北 04:00、冬令時間約台北 05:00），07:40 執行保留了 2.5 小時以上的資料落地緩衝，同時**嚴格早於 08:00 台北決策截點**。
* **硬截止線**：`observed_at < execution_date 08:00:00+08:00`。若 07:40 抓取失敗，可在 **07:52** 冪等補跑一次；若超過 08:00 仍未取得已完成 session，必須標記 `LATE_UNAVAILABLE`（不得冒充盤前可得）。

### 4.3 輸出結構（建議）
```text
output/pit_snapshots/us_close_clock/
  raw/YYYY-MM-DD/<symbol>_<sha256_prefix>.json
  daily/us_clock_YYYYMMDD.json
  manifest.jsonl
```

---

## 5. 軌道 C：信用交易與借券賣出餘額 OpenAPI 每日快照（`credit_sbl`）

* **背景**：依 2026-12-01 Owner 決議（路線 1.A），因政府開放資料 OpenAPI 不支援歷史日期查詢參數且排除付費資料與非授權網站爬蟲，停止 2022–2026 歷史回補，改採免費 OpenAPI 前瞻累積。
* **來源清單**：
  * TWSE [11680](https://data.gov.tw/dataset/11680) `/exchangeReport/MI_MARGN`（原生單位：`trading_units` 股數）
  * TPEx [11387](https://data.gov.tw/dataset/11387) `/tpex_mainboard_margin_balance`（原生單位：`lots` 張數）
  * TPEx [11632](https://data.gov.tw/dataset/11632) `/tpex_margin_sbl`（原生單位：`lots` 張數；僅對應「借券賣出餘額」，不混用借券總餘額）
* **排程時鐘**：台灣交易日 **18:35（Asia/Taipei）**。
* **結果判讀**：新快照在 HTTP 回應讀完後記錄 `observed_at`，從該來源全部資料列核對單一 `verified_source_date`。每個來源分列 `matches_snapshot_date`、`lagging`、`ahead` 或 `unverified`。缺日期、日期混雜或無效均保留為 `unverified`。原件均保留現場取得時間。舊快照只有 `sample_source_date`，需核讀原件才能判定完整來源日期。
* **輸出結構**：
```text
output/pit_snapshots/credit_sbl/
  raw/YYYY-MM-DD/<source_key>_<sha256_prefix>.json
  daily/credit_sbl_snapshot_YYYYMMDD.json
  manifest.jsonl
```

---

## 6. 排程註冊與驗收門檻

### 5.1 Windows Task Scheduler 註冊原則
* 沿用現有 `baldr-*`／`Baldr-*` 隱藏啟動規範（`InteractiveToken`、`LeastPrivilege`、`IgnoreNew`、單次上限 5 分鐘）。
* 註冊前後須比對既有所有 `baldr-*` 排程 XML，確認不改動任何既有工作（特別是不干擾 `Baldr-Arena-A0-Paper-Receipts` 與 `Baldr-Arena-A0-Hash-Witness`）。

### 5.2 上線後驗收門檻（不須等半年即可驗證管線）
1. **連續 10 個交易日**：兩軌每日均產出唯一 create-only 收據與 `manifest.jsonl` 雜湊鏈，0 次覆寫衝突。
2. **時鐘合規**：美股快照連續 10 日 `observed_at` 嚴格早於 `08:00:00+08:00`。
3. **首版／更正分離**：MOPS 軌道在最近一個申報期（次月 1–15 日）成功區分出 `first_release` 與 `revision`（若有更正發生），且原件 SHA-256 可讀回。
