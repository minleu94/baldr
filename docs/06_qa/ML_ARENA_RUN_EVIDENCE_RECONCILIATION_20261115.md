# ML 競技場既有執行紀錄對照（2026-11-15）

## 範圍與判讀

本次唯讀核對本機同步的 Colab 結果檔、報告開頭的 run identity／資格欄及 SHA-256，並對照工作樹 runner 與既有資料包文件。這是執行紀錄盤點，不是重新跑模型、逐折獨立重算、驗證資料授權、歷史 PIT、checkpoint 完整性或正式驗收。私有 Drive 原件不在 Git，以下路徑相對 `D:/G_Drive/My Drive/Colab Notebooks/`；同步副本日後可能離線或改變，hash 只辨識本次讀到的 bytes。

| 已保存產物 | 原始報告 SHA-256 | 可支持的範圍 |
|---|---|---|
| `baldr_arena_output_20261107_093706/scorecard_cpu.json` | `cd1187b24180e9486f2dbab1af86b656f4ef9eb2772b1be3d8bb5a0879a33817` | 報告自標 `is_synthetic=true`、`is_simplified_demo=true`，為合成示範；同資料夾另有 GPU scorecard。 |
| `baldr_arena_e0e3_v5_output_20261111/e0_e3_experiment_report.json` | `e7ad20d718ab3be59f614051faef5359599f41eb75cc7d12e1e02d555da48390` | E0–E3 v5 回溯探索報告；屬 `R_exploratory_date_aligned_not_pit`，不能作正式盲測或淨績效。 |
| `baldr_arena_e0e3_v7_output_20261111/e0_e3_v7_experiment_report.json` | `1e41e77bcd5750f96d2109c876bc98695a1864cefc84dbda409d16ccffa3d067` | 修正版 v7 探索報告及逐股預測／checkpoint；報告標示看過 v5 後修改方法，並非未觸碰盲測。 |
| `baldr_arena_p1_routing_v7_output_20261112/routing_v7_experiment_report.json` | `8cdaf6538a0335cc68dc43aa996829a4db4c37fc610e88f18df607e15aa4c1ec` | `baldr_p1_workflow_routing_v7_20261112_r1`：C0、C1、W1–W6 工作流研究報告；同目錄交接紀錄記述 Colab 與跨 session 續跑。 |
| `baldr_arena_p1_cadence_routing_v7_output_20261114/routing_cadence_experiment_report.json` | `2a80f0d3e99d04bdf365257cae7f4830f197018369916973e9c8f727971f7acb` | `baldr_p1_cadence_routing_v7_20261114_r1`：年度／季度研究比較；同目錄 synthesis 記載 1,216 個 pre-2025 共同日期。 |

上述真實資料報告均自標 `formal_label_eligible_rows=0`、`historical_pit_qualified=false`、`holdout=unavailable`、`net_return=unknown`；2025 為 development-only。P1 路由及 cadence 報告另明示未納入 Yahoo 美股指數及 BFI82U，不能與 E0–E3 美股消融混為同一場。v7 修正版包含 905 列因子 1 假設與 0050，另有敏感度報告；其存在不代表假設已正式驗證。

工作樹 `colab_distribution/run_arena_experiment.py` 已列 synthetic、E0–E3 v5／v7、routing 與 cadence 的 smoke／探索模式。這是目前未提交工作樹的程式事實，不能推斷所有版本及部署環境一致。資料包逐次建置時的「未訓練／未上傳」只描述該次資料工作，不能外推否定後續 Colab 執行。後續資料庫補件不會自動修改固定包或舊結果；若要使用，須另產版本並核對來源時鐘、標籤、特徵、樣本與結果。

## 仍待確認

- 每次雲端使用的各來源、衍生特徵及輸出的用途與傳輸授權證據仍需逐項核實；已執行不等於已取得權利。
- 未獨立複核完整 runner、實際 fold、預註冊時間與全數結果，不能憑本盤點聲稱量化方法通過或選出正式優勝者。
- SQLite 正式資料與目前非 ML 補件會變動；在寫入窗口外以一致快照及版本收據重建新研究候選，保留不可變舊包。

## 與非 ML 補件並行的邊界

2026-11-15 查閱另一任務「盤點缺少的資料」，其當時正在查 Round6 官方季報 PDF 列項與符號候選，可能進一步寫入正式 `fundamental_statement_items`；任務即時狀態以對方收據為準。本輪沒有啟動新的資料補抓、寫庫或重建。

可先獨立做的競技場工作，依風險與直接用途排序：

1. 以已封存 v7／事件清冊核對未解公司行動、權利條款與開盤來源；另行保存原件、來源時間、精確鍵與 hash，產生獨立候選／缺口表，不修改既有標籤或包。不要把舊版清冊的數量當成現版剩餘量，須先重對 v7 與 v6/v7 旁表。
2. 核對 2024 年七個已回補交易日與 v7 舊 overlay 的鍵、來源及技術特徵依賴，先產出影響清單；避免在新 DB 來源上重複疊加 overlay。技指的 2026 差異亦不能全部歸因於七日補價，依[來源 QA](BALDR_2024_TWSE_PARTIAL_PRICE_RECOVERY_20261113.md)處置。
3. 整理歷史標的身份／掛牌期間、可交易狀態、成交限制與成本來源及各自時鐘；分清能採集的原件和無歷史 PIT 證據的部分。Yahoo 與其他來源的雲端用途獨立核對。

上述產物使用獨立任務目錄、版本與清楚的來源 pin；讀取正式庫須控制時間與負載，跨表重建要使用一致快照，不能把跨寫入時間的讀值混為同一版。正式 DB 同時只有一筆寫入交易，WAL 情況下讀寫通常可並行，但仍可能 busy，長讀取也有 checkpoint／磁碟成本；本次未檢查實際 journal mode，不預設 WAL。需正式寫入時由資料 owner 將本任務的精確計畫排在另一 writer 完成及備份確認之後，重新檢查來源版本、鍵與衝突；不得靠自動重試或改 journal mode 迴避協調。參考 [SQLite transactions](https://www.sqlite.org/lang_transaction.html) 與 [WAL](https://www.sqlite.org/wal.html)。

導覽：[Colab 使用說明](../../colab_distribution/README_COLAB.md)、[跨市場計畫](../01_architecture/ML_ARENA_CROSS_MARKET_COLAB_EXPERIMENT_PLAN.md)、[研究資料包](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)。
