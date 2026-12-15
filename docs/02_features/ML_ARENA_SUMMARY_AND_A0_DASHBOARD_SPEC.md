# 本輪競技場總結與 A0 前瞻看板需求規格

**2026-12-14 追蹤**　下文數量為 11 月歷史截面。逐輪結果、研究去留與凍結 V27 之外的法人觀測對照見[競技場清冊](../06_qa/ML_ARENA_INVENTORY_20261214.md)。V1–V31 包含規則、基本面與模型等不同研究，停止舊搜尋仍保留 V27 固定推論。Colab 增量訓練及選股與持倉判讀見[工程路線圖](../00_core/ROADMAP_6M_ENGINEERING.md#ml-research-delivery)。

> **文件日期**：2026-11-30  
> **文件定位**：彙整 2026-11-20 至 11-30 ML 競技場各研究線的最終狀態與已凍結決策，並定義 Baldr 桌面端（`ui_qt`）唯讀「A0 前瞻看板」的介面與資料契約需求。

A0 是研究用 Rule-only Paper 軌道。外部見證可核對鎖單原件 hash 及存在時間。A0、Shadow V2 與 V27 收據維持研究資格。產品 Gate 2～7 的現況與各工作項目見 [Snapshot 工程優先序](../00_core/PROJECT_SNAPSHOT.md#current-gate-worklist)，正式 ML 取證見 [Gate 7 工程條件](../00_core/ROADMAP_6M_ENGINEERING.md#11-gate-7ml-shadow-layer條件式)。

---

## 第一部分：本輪競技場總結（2026-11-20 ～ 2026-11-30）

### 1. 已凍結的研究前瞻軌道

| 軌道 | Windows 排程 | 策略與規格 | 目前狀態（截至 2026-11-30） |
| --- | --- | --- | --- |
| **A0 主線（紙上收據）** | `Baldr-Arena-A0-Paper-Receipts`<br>（21:45 結算＋鎖單；07:50／08:02／08:14 補試） | Top-150 流動性池、T-1 Mom20 排序、21 槽、20 交易日持有、Phase 0.5 費稅＋30bp 滑價、跨槽同股同價淨額軋差 | **已於台北 2026-12-01 05:10:52 完成首筆真實鎖單**（`decision_20261130.json`），早於 08:30 截止線 |
| **A0 外部時間見證** | `Baldr-Arena-A0-Hash-Witness`<br>（21:58／08:05／08:20） | 只上傳 `decision_receipt_sha256` 與 `local_chain_entry_sha256` 至私有 GitHub 庫 `minleu94/baldr-a0-time-witness` | **已於台北 2026-12-01 05:12:47 完成首筆 push 與完整樹讀回**；冪等重跑確認不重複 push |
| **Shadow V2 ＋ V27_hgb** | `baldr-arena-shadow-forward-daily`<br>（週一至五 21:20 台北） | V2 三條確定性線（Top-300 Mom20 EMA3／V16 quiet-lowvol／季報混線）＋ V27_hgb Stage 2 對照線 | `runs/v2/` 累積 6 日（11/20、11/23–27）；`runs/v27_hgb/` 累積 5 日（11/23–27）；11/30 排程回傳 `exit_code: 2` 待查 |

### 2. 已結案／止損的研究線（不納入 A0）

1. **純價量樹模型線（V1–V31、A2、E10–E11）**：止損結案；舊 H5／多週期 Colab 重訓建議直接歸檔停跑（見 [H5 退役與 E17 規劃](../06_qa/ML_ARENA_H5_RETIREMENT_AND_E17_SCOUT_PLAN_20261130.md)）。
2. **E15 月營收單訊號探路**。判定 `E15_DIAGNOSTIC_CLOSED_NO_STABLE_INCREMENT`。50/50 合成在 `oof_22_24`（`+0.0262`）與 `dev_25_26`（`+0.0147`）皆拉高全池 Rank IC，後段 `dev_25_26` 的 Top-10 毛差轉負，歷史檔也缺首版 PIT。Tier-1 首版快照是後續可得性證據。原收據 `output/tasks/ml-arena-diagnostics-20261130/evidence/e15/e15_scorecard.json`。[MOPS 與美股時鐘排程規格](../03_data/TIER1_PIT_MOPS_US_CLOCK_SNAPSHOT_SPEC.md)
3. **E16 分點籌碼**。既有 MoneyDJ 分點檔為截尾榜單，歷史研究已結案，後續待有授權的完整日存。原紀錄 `output/tasks/ml-arena-diagnostics-20261130/RUNBOOK.md`。
4. **競技場台美大盤風險實驗**。實驗 Gate 1 判定為 `GATE1_REJECTED`，實驗 Gate 2 的自動縮倉停留在提案。美股波動燈號僅供人工判讀。原收據 `output/tasks/ml-arena-diagnostics-20261130/evidence/regime/gate1_scorecard.json`。產品 Gate 定義另見 [產品 Roadmap](../00_core/PRODUCT_ROADMAP_POST_REFACTOR.md#15-六個月產品-gate)。

### 3. 營運驗證與後續排程重點
* **本週核心**：驗證 12/1 21:45 台北**首筆紙上成交＋公司行動結算**、第一次**不靠手動觸發的全自動鎖單**，以及後續 21 槽到期出場與跨槽軋差零紅燈。
* **中長期空白研究順序**：待 A0 穩定累積 5–10 個自然日後，若有需求再開 E17（151–300 中型池最小探路），其後才是盤後全量免費籌碼（信用交易／借券餘額）與 E14 歷史產業上限。

---

## 第二部分：Baldr 桌面端（`ui_qt`）A0 前瞻看板需求規格

### 1. 設計原則與安全邊界
* **嚴格唯讀（Read-Only Observatory）**：桌面端看板只能讀取 `output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/`、`output/tasks/ml-arena-diagnostics-20261130/evidence/a0_witness/` 與美股時鐘快照，**禁止任何按鈕觸發修改鎖單、改寫收據、重算策略或自動下單**。
* **不改動現有 9 個頂層工作區既有契約**：可作為「Runtime Observatory」或「策略研究／Paper 追蹤」下的獨立唯讀子分頁／面板接入，實作前須依既有 Qt UI QA 規範驗證。

### 2. 資料來源對應
| 看板區塊 | 讀取來源 | 關鍵欄位 |
| --- | --- | --- |
| 鎖單與見證狀態列 | `decision_YYYYMMDD.json`、`manifest.jsonl`、最新 `witness_*.json` | `decision_date`、`execution_date`、`data_cutoff_ts`（核對 `< 08:30+08:00`）、`status`（`PUSHED_AND_READ_BACK`／`ALREADY_PUBLISHED`）、`commit_sha`、是否有 `NEEDS_REVIEW` |
| 每日 A0 候選與排序表 | `decision_YYYYMMDD.json` | `signal_ranking`（`rank`、`symbol`、`liquidity_rank`、`mom20_bp`、`beta120`）、`data_as_of`（T-1 計分日與 T 日母體日）、`per_symbol_restriction_notices`（處置／暫停交易提示） |
| 21 槽位與跨槽軋差清單 | `decision_YYYYMMDD.json`、`settlement_YYYYMMDD.json` | `entry_slot_id`、`planned_exit`、`maturing_slot`、結算檔的跨槽同股淨額（Netting）明細與公司行動處理狀態 |
| 美股波動警戒燈（Advisory） | `output/pit_snapshots/us_close_clock/daily/us_clock_YYYYMMDD.json` | `^SOX`、`^IXIC`、`^GSPC` 20 日報酬與 252 日波動分位、`R0`／`R1` 燈號、bridge state（`SINGLE_SESSION`／`LATE_UNAVAILABLE` 等） |

### 3. 四大介面區塊需求

1. **頂部狀態與時鐘見證列（Status & Witness Banner）**
   * 一眼顯示：最新決策日、執行開盤日、鎖單完成時間（是否嚴格早於 `08:30`）、GitHub 外部見證讀回時間與 `commit_sha` 前 8 碼。
   * 若 `prospective/audit/` 存在未解決的 `NEEDS_REVIEW` 檔案，必須以醒目警告條顯示具名原因。
2. **今日 A0 候選與排除明細表（Candidate Ranking Table）**
   * 預設顯示 `signal_ranking` 前 15 名（可展開查看完整 Top-150），高亮當日預計進場標的。
   * 若標的名列 `per_symbol_restriction_notices`（如處置股 `disposition`、交易限制 `trading_restriction`），於列尾顯示明確狀態標籤。
3. **21 槽位與跨槽軋差清單（21-Slot & Netting Blotter）**
   * 顯示 21 個滾動槽位的目前佔用、預計到期日（`planned_exit`）與當日到期出場明細（`maturing_slot`）。
   * 獨立呈現「今日跨槽軋差淨額（Netting）」：同股同價買賣互抵後的淨股數與淨金額，並保留各槽原始腿明細供核對。
4. **美股波動警戒燈（Advisory-Only Regime Indicator）**
   * 顯示 `Risk-On` / `Caution` / `Risk-Off` 燈號與 `^SOX`、`^IXIC`、`^GSPC` 觀察時間。
   * **強制介面文案**：固定標註「**僅供人工判讀參考，不自動縮放或調整 A0 倉位**」，沿用競技場台美大盤風險實驗 Gate 1 的裁決。
