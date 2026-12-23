# Gate 7 Worker 1（Ledger 與 Paper）工程收斂交接文件（2026-12-21）

> **範圍聲明**：本工作包僅提供獨立候選模組、單元／整合測試與交接文件。**未修改** [paper_daily_execution_producer.py](../../data_module/paper_daily_execution_producer.py)（確保 `2026-12-21` 的 `1418` 批次仍按原選項 B 驗收），亦**未寫入**任何正式資料庫（`F:/Min/Python/Project/FA_Data`）。所有 Python 編譯、測試與型別檢查均交由 Root 透過 `scripts/run_bounded_qa.py` 序列執行。

---

## 1. 交付檔案清單

12/22 自然回查確認，1418 的 12/21 原缺價批次於 12/22 10:00 結為 `missed_session_no_fill`，三張交易帳表均為零列。當日晚間 EOD 本身漏跑，新批次另等自然驗收。 [排程回查](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md#2026-12-22-晚間自然排程終態回查台北-2349)

12/28 Route B 準備同批加入 Paper 候選 SQLite 對平案例。隔離證據涵蓋 1418 無成交留倉、同批一買一賣、由正式政策計算的凍結成交價與費稅、期末現金及冪等重跑。正式切線審查仍須真實上游證據，以及正式 EOD 接線在同 schema 隔離副本的復原與對平。 [後續驗收紀錄](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md#2026-12-28-route-b-具名核准與註冊準備)

覆核已在候選 SQLite 儲存層加上正式資料根目錄防護。若解析後的工作副本路徑落在 `FA_Data` 或 `DATA_ROOT`，建立目錄與資料庫前即拒絕。候選與正式程式共用手續費函式，對齊費率後最低費與一般費率案例均吻合。候選預設仍為 14.25 bp，正式預設為 15 bp 加每邊 10 bp 滑價，接線需使用實際正式政策與撮合路徑。候選重跑亦會核對參考估值，並拒絕新批次回寫較早的交易日。 [受控驗證](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md#2026-12-22-gate-7-後續隔離驗證)

| 檔案 | 類型 | 說明 |
|---|---|---|
| [prospective_ledger_continuity.py](../../data_module/prospective_ledger_continuity.py) | 新建 | 唯讀既有快照缺口清冊盤點、SQLite 唯讀查詢，以及新 prospective Ledger 連續起算與缺日偵測器（全面禁止歷史回填） |
| [paper_per_order_settlement.py](../../data_module/paper_per_order_settlement.py) | 更新 | 強化 `OpenPriceObservation` 官方整股開盤價證據契約，移除「僅依 `0 < volume_shares < 1000` 推論零股 `no_fill`」之簡化假設 |
| [paper_option_a_integration.py](../../data_module/paper_option_a_integration.py) | 新建 | Paper 選項 A 隔離 SQLite 工作副本候選整合引擎、持久化冪等、單一交易原子性、舊收據唯讀相容與獨立帳務對平函式 |
| [test_prospective_ledger_continuity.py](../../tests/test_prospective_ledger_continuity.py) | 新建 | Ledger 缺口盤點、唯讀 SQLite 檢查、prospective 連續追蹤與禁止回填測試 |
| [test_paper_per_order_settlement.py](../../tests/test_paper_per_order_settlement.py) | 更新 | 官方整股／零股證據強制檢核、矛盾證據 fail-closed、賣單 `no_fill` 資金約束與冪等測試 |
| [test_paper_option_a_integration.py](../../tests/test_paper_option_a_integration.py) | 新建 | 選項 A 隔離 SQLite 整合、費稅／保留現金／`reference_date` 流動性上限、雜湊衝突、故障注入 rollback、舊收據唯讀掃描與獨立對平測試 |

---

## 2. 不可恢復歷史缺口與 Prospective 連續性設計

1. **歷史缺口事實（唯讀保存、禁止回填）**：
   - 依 [GATE_7_ASTRA_HANDOFF.md](GATE_7_ASTRA_HANDOFF.md#L112)，`2026-09-09` 至 `2026-12-16` 既有 Paper 快照共 43 個邊界；導入官方臨時休市日曆（排除 `2026-10-23` 閉市日）後，首個不連續邊界為 `2026-09-14 → 2026-09-18`（缺 `9/15`、`9/16`、`9/17`，`boundary_span=3`），合計 **23 個已驗證官方開市日**無快照邊界，最晚缺口為 `2026-12-03`。
   - 上述歷史缺口**不可恢復**，嚴禁以重播或人工補造覆蓋原始帳本。
2. **唯讀盤點工具**：
   - `inventory_ledger_session_gaps(snapshot_dates, official_trading_dates)` 精確產出逐日 `LedgerSessionGap(missing_date, prev_snapshot_date, next_snapshot_date, boundary_span)`。
   - `inventory_ledger_session_gaps_from_sqlite(...)` 以 `?mode=ro` 與 `PRAGMA query_only=ON` 唯讀讀取既有快照資料庫。
3. **新 Prospective 連續起算**：
   - `ProspectiveLedgerContinuityTracker(start_date, official_trading_dates)` 要求自指定官方開市日 `start_date` 起每日嚴格連貫。
   - 只要跳過任一官方開市日或 `check_as_of()` 發現逾期漏日，立即標記 `continuity_broken=True`；任何企圖回填早於 `start_date`、補寫過去漏日或竄改已登錄邊界雜湊的行為皆拋出 `HistoricalBackfillForbiddenError`。

---

## 3. 無整股開盤價官方證據契約（`paper_per_order_settlement.py`）

- **移除不安全推論**：徹底移除「僅憑 `0 < volume_shares < 1000` 或 `volume_shares == 0` 就判 `no_fill`」之舊邏輯。
- **明確官方欄位**：於 `OpenPriceObservation` 新增 `board_lot_open_price: Decimal | None`、`board_lot_volume_shares: int | None`、`odd_lot_volume_shares: int | None`、`official_zero_board_lot_proven: bool`。
- **嚴格分流**：
  - 僅在 `(row_present and effective_open_price is None and (board_lot_volume_shares == 0 or official_zero_board_lot_proven))` 或 `official_halt_proven` 成立時，才允許單筆 `no_fill`。
  - 若 `volume_shares < 1000` 但缺乏官方整股量為 0 證明、整股／零股拆分加總矛盾、`open_price` 與 `board_lot_open_price` 不一致、或 `board_lot_volume_shares > 0` 卻宣稱 `official_zero_board_lot_proven=True`，一律回傳 `blocked` 並觸發整包 fail-closed。

---

## 4. Paper 選項 A 隔離 SQLite 候選整合設計（`paper_option_a_integration.py`）

1. **正式契約重用（全 Decimal／整數股、零裸 `float`）**：
   - 手續費 `0.1425%`（`Decimal("0.001425")`，含可配置最低手續費 `Decimal("20.00")`）、賣出證交稅 `0.3%`（`Decimal("0.003")`）、`Decimal("0.01")` 量化（`ROUND_HALF_UP`）。
   - 整股單位 `1000` 股、最低現金保留 `minimum_cash_bp=2000`（期初總資產 20%）、`reference_date` 流動性上限 `max_participation_bp=500`（5% 並強制檢查 `reference_date < execution_date` 以杜絕 look-ahead bias）。
   - 賣單先行；賣單 `no_fill` 保留全數持倉且釋放 `0` 現金；買單僅可使用扣減最低現金保留後之可用資金。
2. **持久化 SQLite 冪等與雜湊衝突防護**：
   - 建立 `option_a_portfolio_state`、`option_a_batch_receipts`、`option_a_order_results`、`option_a_positions`、`option_a_cash_ledger`。
   - 以 `idempotency_key` 辨識重複批次，並以 `payload_sha256` 鎖定完整輸入／觀測證據；同批重跑回傳 `idempotent_replay=True` 且零寫入，雜湊不符則拋出 `OptionAIdempotencyConflictError`。
3. **單一交易原子性**：
   - 使用 `isolation_level=None` 與 `BEGIN IMMEDIATE` 單一交易提交；任何階段異常（含測試故障注入點 `after_receipt_insert`、`after_order_results_insert`、`after_positions_update`、`before_commit`）均完整 `ROLLBACK`，確保現金、持倉與帳本零殘留。
4. **舊收據唯讀相容與獨立帳務對平**：
   - `inspect_legacy_paper_receipt()`／`store.scan_legacy_receipts()` 唯讀辨識 `missed_session_no_fill` 與 `rejected_nonretryable_policy`，不改寫原檔位元組。
   - `verify_option_a_sqlite_reconciliation(db_path)` 以 `?mode=ro` 與 `PRAGMA query_only=ON` 自期初狀態重播全部批次，核對現金鏈、持倉、費稅、訂單計數與安全旗標（`research_only=1`、`broker_order_allowed=0`、`auto_rebalance_allowed=0`）。

---

## 5. 待 Root 序列執行之驗收清單

請 Root 透過 `scripts/run_bounded_qa.py` 依序執行以下驗證：

1. **語法編譯與單元／整合測試**：
   ```powershell
   .\.venv\Scripts\python.exe scripts\run_bounded_qa.py --output-dir output\tasks\gate7-w1-convergence-20261221 --compile data_module\prospective_ledger_continuity.py data_module\paper_per_order_settlement.py data_module\paper_option_a_integration.py tests\test_prospective_ledger_continuity.py tests\test_paper_per_order_settlement.py tests\test_paper_option_a_integration.py -- -m pytest tests\test_prospective_ledger_continuity.py tests\test_paper_per_order_settlement.py tests\test_paper_option_a_integration.py -q -o addopts=
   ```
2. **靜態型別檢查（mypy）**：
   ```powershell
   .\.venv\Scripts\python.exe scripts\run_bounded_qa.py --output-dir output\tasks\gate7-w1-convergence-20261221-mypy -- -m mypy data_module\prospective_ledger_continuity.py data_module\paper_per_order_settlement.py data_module\paper_option_a_integration.py
   ```
3. **隔離確認**：
   - 核對 `git status --short` 確認未觸碰 `data_module/paper_daily_execution_producer.py` 與任何正式資料路徑。
