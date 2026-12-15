# ML P0 執行狀態

路線見 [執行計畫](../00_core/ML_P0_EXECUTION_PLAN.md)，完整來源紀錄見 [工作證據](ML_P0_WORKING_EVIDENCE_20261215.md)。本頁截至 2026-12-16，數字與狀態需要隨新結果更新。

| 交付 | 狀態 | 已有證據與缺口 |
|---|---|---|
| Task 01 實驗治理 | 進行中 | 148 次補登與報告一致。V27 外層在啟動前重查計畫。直接 worker 與舊入口仍可繞過，見 [核對](ML_P0_REGISTRY_AUDIT_20261216.md)。 |
| Task 02 籌碼救援 | 進行中 | 歷史／近期唯讀來源視圖可按區間讀取。11/18–12/14 官方信用原件可串流，兩端相符欄位為事後 C 代理。全期同分母、身分、單位與 V27 完整覆蓋尚未完成。 |
| Task 03 PIT 覆蓋 | 進行中 | 區間 ledger、uint8 與覆蓋函式存在。完整歷史母體和真實資格矩陣尚未建立。 |
| Task 04 特徵與結算 | 進行中 | 研究版因果價、暖機與袖子結算已有合成驗證。全歷史來源、動態母體及真實整合未驗收。 |
| Task 05 評估 | 進行中 | Colab 已通過巢狀 HGB／LightGBM 與 H20 合成接線。P0 規格的真實合格資料端到端比較尚未完成。 |

## 執行恢復點

- `scripts/research/chip_daily_gaps.py` 尚未完成實際掃描。受控執行鎖由另一批 UI 驗證使用，截至本頁更新時兩個關聯 Python 程序仍存在。不可中止使用者其他工作或以不同鎖繞過。
- 鎖可用時執行 `.venv\Scripts\python.exe scripts\run_bounded_qa.py --output-dir output/tasks/p0-ml-research-20261215/evidence/chip-daily-gaps-v3 --case 'audit::180::-m scripts.research.chip_daily_gaps'`。先核結果及日曆限制，再依固定母體計算欄位覆蓋。
- 所有既有 C 代理只供敏感度研究，尚不代表正式 PIT 或模型晉級。正式庫持續唯讀。
