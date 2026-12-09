# Gate 2 三週覆盤簽核更正與風險提示邊界調整（2026-12-09）

## 1. 三週隔離 working-copy 覆盤與 Owner 授權簽核

2026-12-09 經 Owner（Archie）檢視近三週自然排程行情收集摘要並明確授權簽核後，依 [V2.2 每週 Evidence Review Runbook](../07_guides/V2_2_WEEKLY_REVIEW_RUNBOOK.md) 於隔離 working-copy 執行存檔與核准投影，**未寫入正式資料庫或修改正式排程**。

- **隔離 working-copy 與冪等性驗證**：以 `scripts/smoke_evidence_pipeline_working_copy.py` 從 `F:/Min/Python/Project/FA_Data/sqlite/twstock.db` 建立隔離副本 `output/evidence_working_copy/twstock_working_copy_20261209.sqlite`（`repeat=2`、`decision_date=2026-12-08`），通過 `idempotency_check.passed=true`、`source_write_performed=false`。
- **三週覆盤存檔與 Owner 核准紀錄**（寫入隔離 `output/evidence_working_copy/approved_weekly_history_projection.json`，`formal_credit_authorized=false`、`production_scheduler_allowed=false`）：

| 週期 | Collection ID | 存檔 `review_id` | `review_hash` | 採集行情摘要 |
|---|---|---|---|---|
| `2026-11-16..2026-11-22` | `ewc_fc94100dc9f2bfd6` | `eor_d98d393bb3c642d3` | `sha256:d98d393bb3c642d3ed62b95afdc73c74d41b9c5ef71365c7bcbe4ade381427d4` | 5 交易日／9,870 列、本機 0 漏抓／0 重複；8 列官方原始回報 `--`；全市場分母 `None` |
| `2026-11-23..2026-11-29` | `ewc_8d52db9a53cb4bd2` | `eor_8a39ae1a4860ea0e` | `sha256:8a39ae1a4860ea0e106d7dd95b458ca871931314d3868ac14f0995c5098d3c16` | 5 交易日／9,870 列、本機 0 漏抓／0 重複；6 列官方原始回報 `--`；全市場分母 `None` |
| `2026-11-30..2026-12-06` | `ewc_1f6a8aa79d7de8d2` | `eor_244d17681e7e7cc9` | `sha256:244d17681e7e7cc908a786edb6ed1b1973cc17f7348642da384df0686cac0276` | 5 交易日／9,858 列、本機 0 漏抓／0 重複；22 列官方原始回報 `--`；全市場分母 `None` |

### 核實界線與覆審更正

1. **性質仍為 `coverage_only`，不構成 Gate 2 Exit**：三筆已存 history 之 `review_status` 均為 `coverage_only`，`decision_quality_reviews_count=0`、`action_item_count=0`、`working_copy_confirm_passed=false`。`scripts/inspect_pre_v2_readiness.py` 讀回之 `overall_status=ready` 僅屬 V2 前置就緒檢查，同一輸出仍維持 `formal_credit_authorized=false` 與 `production_scheduler_allowed=false`。
2. **同期每日 Evidence 實況補充**：覆查 `2026-11-16` 至 `2026-12-06` 共 15 個交易日之每日 Evidence 收據，所有交易日均為 `failed`／`exit 2`（阻擋原因涵蓋推薦未就緒、舊 Rule 8183、Paper 基準誤判與 `risk_prompt_not_ready`），僅週末非交易日為 `degraded`／`exit 0`；`12/07` 與 `12/08` 仍為 `exit 2`。既有 append-only 投影不刪改，本段特此補充：雖行情採集端經 Owner 授權判定 `reviewed`，但每日 Evidence 營運鏈仍應列為 **`follow_up`**，待自然排程穩定通過後於跨週實戰覆盤持續追蹤並建立 Action Item 閉環。
3. **Gate 2 Exit 剩餘必備條件**：
   - 每日 Evidence 自然排程於交易日穩定通過（待讀回 12/09 21:15 與後續操作日收據）。
   - 自 12/14 首次自然週報起，建立連續跨週之真實人工覆盤與 Action Item 追蹤節奏（非單次補簽）。
   - 完成隔離環境之備份還原與 `disable-first` 恢復演練，並由 Owner 簽署 `evidence-production-scheduler-approval.v1`。

## 2. `sector_rotation` 移出風險提示總品質連坐（commit `24f090a2e`）

- **變更內容**：於 `app_module/decision_desk_risk_prompt_service.py` 的 `DecisionDeskRiskPromptService.build_summary` 中，將實際上未參與風險提示生成的 `sector_rotation` 移出總品質彙總清單；`DecisionDeskSnapshot.sector_rotation` 自身仍獨立保留其 `quality` 與所有研究限制警告（現況產業映射非歷史 PIT、benchmark 可得時間未記錄等），不隱瞞或放寬該區塊本身的來源資格。
- **驗證與未驗證界線**：
  - 於 `tests/test_decision_desk_risk_prompt_service.py` 新增 `test_risk_prompt_service_does_not_degrade_from_unused_sector_rotation`；受控 `run_bounded_qa.py` 執行 `py_compile` 與三組測試（`test_decision_desk_risk_prompt_service.py`、`test_operational_quality_cadence.py`、`test_evidence_pipeline_runner.py`）結果為 **57 passed**。
  - **未驗證界線**：同日隔離 working-copy smoke（`decision_date=2026-12-08`）仍觀測到 `risk_prompt_source_quality:market_breadth:degraded` 與 `watchlist_trigger_empty_pool` 導致 `risk_prompt_not_ready`／`watchlist_trigger_not_ready`。本修正不單獨保證 12/09 21:15 自然 Evidence 必定 `exit 0`，仍須以自然排程收據為準。
