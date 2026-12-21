# Route B `2026-12-23` 唯讀預檢與交接包（2026-12-21）

> **狀態**：**唯讀預檢完成，暫不啟動、未註冊排程、未修改環境變數**。舊 `2026-12-21` OneShot（`0xC000013A`）留存供稽核。

## 1. 交易日與前提核對

| 檢查項 | 讀回結果 | 狀態 |
|---|---|---|
| `2026-12-23`（週三）是否官方交易日 | `twse_holiday_schedule_2026` 快取內非休市日（工作日） | `candidate_only`（待 12/22 臨休查核與 TPEx 同步） |
| 前一交易日 `previous_trading_day` | `2026-12-22`（週二，工作日） | 待 12/22 收盤後確認 |
| `2026-12-22` 盤前 split bundle | **尚未執行**（台北 12/22 08:00 才觸發；`2314` 修復待自然驗收） | **WAIT_NATURAL_RUN** |
| 目前三項 User 環境變數 | 皆仍指回 `D:\...\clock-20260819\...`（無 12/21 殘留污染） | **已核對安全** |
| 無窗啟動器 | [run_gate7_route_b_start.cmd](../../scripts/scheduled/run_gate7_route_b_start.cmd) 已登錄於 [run_scheduled_cmd_hidden.py](../../scripts/scheduled/run_scheduled_cmd_hidden.py)（`baldr-gate7-route-b-start`） | **已備妥**（注意：`--task` 為執行入口，本身**不會**註冊排程） |

## 2. 新日期 `2026-12-23` Manifest 必備項目（不可沿用 12/21）

[activation.json](../../output/tasks/gate7-closure-20261218/route-b/clock-20261221/activation.json) 已硬綁定 `2026-12-21` 與 `clock:prospective:20261221:planned-v1`；[gate7_route_b.py](../../scripts/gate7_route_b.py#L178) 亦釘選 `switch.json` 雜湊，因此重排到 `2026-12-23` 必須**建立新目錄與新 manifest**，不可覆寫 12/21：

- 新 `clock_id`：`clock:prospective:20261223:planned-v1`
- 新 `activation_trading_day`：`2026-12-23`、`previous_trading_day`：`2026-12-22`
- 新雙市日曆證據（TWSE + TPEx `mktCalendar?ym=202612`）與 `calendar_bundle_hash`
- 重新綁定 `owner_decision_id`、`owner_decision_timestamp`、`owner_activation_id`、`owner_activation_timestamp`（含 Gate 5 `inconclusive` 下**僅限零權重 Shadow**之明確授權範圍說明）
- 維持全部安全旗標：`real_money=false`、`broker_execution=false`、`broker_order_allowed=false`、`formal_oos_allowed=false`、`promotion_eligible=false`、`production_blend_alpha_bp=0`、`historical_backfill_claimed=false`

## 3. Gate 5 `inconclusive` 授權邊界核對（送審必確認）

- [GATE7_W13_DELIVERY.md](GATE7_W13_DELIVERY.md#L17-L19) 原則要求 Gate 5 明確 `yes` 才啟動正式自然 Shadow。
- `2026-12-19` 舊 Route B 核准僅記載 `owner:gate7:route-b:20261219:shadow`（綁定 12/21、`production_blend_alpha_bp=0`）。
- **需 Archie 明確確認**：是否同意在 **Gate 5 維持 `inconclusive`** 期間，針對 **`2026-12-23`** 以**全新 manifest、零 formal credit、零權重（alpha=0）、僅限 Shadow 觀察**方式重排啟動。

## 4. 回滾與註冊核對清單（待核准後才執行）

1. 先確認 12/22 08:00 台北盤前 PIT `pit_taxonomy_preopen_split_v2/2026-12-22/bundle_manifest.json` 正常產出且無 blocker。
2. 產生 `clock-20261223/` 新包並通過 `run_bounded_qa.py` 預檢（`strict_ready` 當日必重驗）。
3. 確認註冊 Windows Task 時：
   - Trigger 明確帶台北 offset：`2026-12-23T08:20:00+08:00`（Pacific `2026-12-22T16:20:00-08:00`）。
   - Action 使用 `.venv\Scripts\pythonw.exe scripts\scheduled\run_scheduled_cmd_hidden.py --task baldr-gate7-route-b-start`（帶 `GATE7_ROUTE_B_CONFIG` 指回新 `clock-20261223/switch.json`）。
   - **保留舊 12/21 OneShot**（或停用不刪除）供稽核。
4. 回滾：`scripts/switch_gate7_environment.ps1 -Config <new_switch.json> -Action Rollback` 會依 `CreateNew` 備份檔將三項 User 環境變數還原至 `clock-20260819`，且偵測到他處修改會立即停滾。
