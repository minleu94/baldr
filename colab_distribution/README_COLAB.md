# Baldr ML 競技場 (Arena) - Google Colab Pro 執行與維護說明

## 多持有期重驗

沿用下節授權、環境與命令，加上 `--horizons`，把兩個命令的輸出根目錄改成 `output/tasks/colab-horizons-20261214/evidence`。另需保留 12/07 的 horizon_study_worker.py 原始碼，入口核對固定 SHA-256。只取回日級 report.json.gz 和雜湊，不保存模型。成功後在相同 PowerShell 使用下列命令，paired.json 已存在時拒絕覆寫。

入口會以核對過的歷史原件在記憶體產生隔離副本，保留接近全損的有效價格報酬，並將副本與新版 worker 的雜湊納入試驗計畫。任何結果槽位未知時，該日與彙總的績效及費用維持 pending；讀取舊零填充報告也遵守此規則。此研究路徑尚未完整處理零退出價、下市、公司行動及來源版本，不是可交易績效或 PIT 證據。

```powershell
.venv\Scripts\python.exe scripts/run_bounded_qa.py --output-dir "$dir/read-$id" --name read -- -m scripts.research.read_v27_horizons "$dir/result-$id"
```

各欄位與缺值假設見[多持有期診斷](../docs/06_qa/COLAB_HORIZONS_20261214.md)。不可將重疊持有窗報酬相加或當作獨立交易。

<a id="v27-trees"></a>

## V27 多特徵 HGB 與 LightGBM 比較

V27、還原價、多持有期及增量 Ridge 入口共用 `output/tasks/colab-budget-20261215/budget.sqlite`，後續工作累積預算 25 CU。啟動前預留 `--max-cu`，確認 runtime 已關閉後依帳戶餘額變化結算。異常時如果無法確認餘額或關閉狀態，預留額會保留供人工核對。帳戶餘額差包含同期其他用途，顯示精度與 Colab 計費延遲也可能影響估計，此帳本不是雲端硬性限額。早於帳本的實驗未回填。

V27 樹模型及多持有期入口在啟動遠端前，將固定 worker 所有理論擬合計畫寫入 `output/tasks/p0-ml-research-20261215/master_trial_registry_v2.jsonl`；登錄失敗時不啟動遠端。取回並核對報告雜湊與時間邊界後，再逐筆追加報告中可確認的完成紀錄。`planned` 不是實際擬合的證明；中斷、未產出報告或沒有成熟窗口時，未完成項目維持未知，不可直接計入或排除實際擬合次數。2026-12-15 實際 Colab 樹模型工作階段已驗證 40 筆計畫及 40 筆報告完成紀錄；修正後多持有期另登錄 112 筆計畫，核對報告後記錄 108 筆完成。該次所有天期彙總均含未知槽位而維持 pending，來源 PIT 與可成交性仍未驗收。[實跑證據](../docs/06_qa/ML_P0_WORKING_EVIDENCE_20261215.md) 此接線未涵蓋其他訓練入口或中斷時每次實際啟動紀錄。

此入口只適用於本人私有 Colab 帳戶與既有 Stage 2 六份固定資料授權。保留原有壓縮分片，不讀正式 SQLite。和下方的每日 Ridge 增量試行分開，樹模型依每個時間切分重新擬合。更換資料、模型參數或用途需重新核驗。從專案根目錄執行下列預檢，確認磁碟名稱、WSL Colab 登入與 CU 預算。

```powershell
$id = [guid]::NewGuid().ToString('N')
$dir = 'output/tasks/colab-trees-20261214/evidence'
.venv\Scripts\python.exe scripts/run_bounded_qa.py --output-dir "$dir/check-$id" --name check -- -m scripts.research.run_v27_trees --run-id "result-$id" --max-cu 3
```

只有已獲授權且需要完整重訓時才使用下列命令。每次使用新 ID。資料準備、矩陣、模型擬合、逐日排序及序列化重驗在遠端進行，本機只做完整性核對和日級結果彙整。

```powershell
.venv\Scripts\python.exe scripts/run_bounded_qa.py --output-dir "$dir/train-$id" --name trees --timeout 2040 -- -m scripts.research.run_v27_trees --run-id "result-$id" --max-cu 3 --private-v27 --disk '2 F:' --disk '3 C:'
.venv\Scripts\python.exe scripts/run_bounded_qa.py --output-dir "$dir/audit-$id" --name audit -- -m scripts.research.audit_v27_trees "$dir/result-$id"
```

使用 High-RAM CPU。上傳透過 WSL /dev/shm，每塊至多 16 MiB。已有其他工作階段、授權或 SHA 不符、預估半小時 CU 超標時停止。費率預檢不等於服務端硬上限。檢查 trees.log 的 active 是否回到 0，若異常中斷，以 colab sessions 核對並僅停止當次具名工作。不要關閉 TLS 驗證。失敗時保留原收據，不在本機補跑模型。

輸出為 hashes.json、report.json.gz、summary_trees.json 與四個研究模型。模型檔不載入正式產品，讀回工具只驗證檔案雜湊。summary_trees.json 中的 ic 為逐日 Spearman 平均，top_bp 為共同完整日的前十名平均相對 TRI 毛報酬，vs_pool_bp 另扣同池有標籤樣本均值。contrasts 按名稱左減右，依序列出平均差及區塊重抽的 2.5%、97.5% 分位。不可將重疊持有期的平均值當作帳戶報酬。詳見[本輪實驗](../docs/06_qa/COLAB_V27_TREES_20261214.md)。

<a id="incremental"></a>

## Windows／WSL 增量訓練試行

此入口只做私有行情研究，與 H6d 預檢、正式推薦及 V27 相互獨立。在 repo 根目錄使用專案 venv，確認 WSL 的 Colab CLI 已登入，必要時以 BALDR_COLAB_CLI 指定 WSL 執行檔。由 output/ml_research_storage.json 定位 daily_source_rows。以下日期是首次驗證範圍，延長時保留起日，迄日限已收齊的交易日。

```powershell
$qa = 'output/tasks/colab-incremental-20261214/evidence/' + [guid]::NewGuid().ToString('N')
.venv\Scripts\python.exe scripts/run_bounded_qa.py --output-dir $qa --name preview -- -m scripts.research.run_colab_incremental --start 2026-11-20 --end 2026-12-14 --minimum 10
```

預設只檢查本機。確認雲端用途、資料範圍及 CU 預算後才執行下一段。磁碟名稱用 Get-CimInstance Win32_PerfRawData_PerfDisk_PhysicalDisk 查詢，換機時更新。使用者帳戶金鑰由 Windows DPAPI 保護，存於 output/colab_incremental/identity.dpapi。不能將金鑰提交或傳至雲端。

```powershell
$qa = 'output/tasks/colab-incremental-20261214/evidence/' + [guid]::NewGuid().ToString('N')
.venv\Scripts\python.exe scripts/run_bounded_qa.py --output-dir $qa --name trial --timeout 960 -- -m scripts.research.run_colab_incremental --start 2026-11-20 --end 2026-12-14 --minimum 10 --run --authorized-prices --max-cu 1 --disk '2 F:' --disk '3 C:' --disk '0 D:'
```

- 只取當天台北 21:20 以前完成的第一份合格研究分片。依凍結 2026 日曆核連續性，另排除已確認的 07/10 與 10/23 颱風休市；這兩項補充不保證涵蓋其他臨時休市。缺日、跨年或來源雜湊不合時先查當日原收據。保留原件，不用週末重跑填回。切換新年度前須更新日曆與 pin。
- 只送日期、分片識別、穩定 HMAC 代碼與開收盤整數分，另有程式與必要續跑統計。價格序列仍可能被重新辨識。未傳帳戶、持倉、原始 SQLite 或私有金鑰。CLI 透過 stdin 傳遞，每批最多四天，沒有本機 ZIP 或 Drive 同步。
- 最低 10 個已成熟配對日為本輪工程試行設定。訓練以當日開收到隔日開收的基點報酬為單特徵 Ridge 研究題，保留一天隔離，逐步向前預測。缺隔日標籤的預測另計。模型係數由三個整數表示，預測為 (a × x + b) / d 四捨五入至整數 bp。mae_bp 是預測誤差，無成本、公司行動與可成交性校正，不能視為投資收益。
- prior_days 是本機可接續前綴，processed_days 是新運算日數。output/colab_incremental/receipts 保存校驗過的模型、累計統計與預測雜湊。相同計畫回報 already_complete，不建立 VM。新 VM 需再傳前綴最後一日以還原當日特徵，無須重傳完整歷史。程式、日曆、金鑰或門檻改變需重建，雲端 Python 版本不符則拒用舊狀態。
- 每次雲端擬合前先在該 VM 記錄計畫，成功後記錄模型雜湊；成功回傳並核對的事件會追加至隔離研究試驗帳本，空重跑不新增擬合事件。VM 中斷或回傳失敗時事件可能隨 VM 消失，該次實際擬合狀態為未知，不能推定沒有發生；本機工作階段計畫仍保留。這些收據不是獨立事前簽章，亦不證明其他訓練入口已登錄。
- 首次可加 --verify-increment 驗證同一 VM 的追加與空重跑。已有完整及較短前綴才可另加 --verify-resume 重驗跨 VM 一致性，這會實際啟動 CPU 並重送交界日與尾段。一般執行不加這兩項。
- CU 依當下費率預檢、時間限制及結束用量稽核，非服務端硬上限。已有其他工作階段會拒跑。確認 trial.log 的 active_after 為 0，異常中斷用 colab usage 與 colab sessions 核對，僅針對收據記錄的本次 session 執行 colab stop --session。失敗不在本機重訓。未完成的雲端分片隨 VM 釋放，只能從最近已保存的統計前綴重試。

預覽可加 --audit-manifest，在 QA log 留下順序、分片識別與來源雜湊。未建立本機金鑰前的預覽識別僅供檢查。一次新增超過 16 日會分段取回累計狀態，避免中斷後從頭計算。

本機 I/O 重測使用相同日期及磁碟，將入口換為 `-m scripts.research.benchmark_colab_io`，省略 minimum、run、authorized-prices 與 max-cu。比較 full、cold_one_day（含交界日）、one_day、unchanged，另看 trial 的整體 CLI 負擔。[實測與限制](../docs/06_qa/COLAB_INCREMENTAL_IO_20261214.md)

本指南為 Baldr 離線機器學習競技場移轉至 Google Colab Pro 執行與結果保存之標準作業手冊。

> **現況與判讀**：工作樹 runner 已提供合成示範、E0–E3 v5／v7、P1 routing 與 cadence 的真實資料探索模式；已有對應 Colab 報告與 checkpoint，見[執行紀錄對照](../docs/06_qa/ML_ARENA_RUN_EVIDENCE_RECONCILIATION_20261115.md)。它們屬 R-lane 探索，不是正式資格或未觸碰盲測。固定 v4 的 `paired_e0_e3_label_eligible=0`，後繼報告也標示正式標籤合格列 0、歷史 PIT 不合格、淨績效未知；不同 v7 包的名稱不可混用。各來源及衍生資料的雲端用途仍須另核證據。部分程式與本說明為未提交工作樹，實際 notebook／部署版本須按 hash 核對。

> **免模擬點擊入口**：P1 執行交接記錄經 WSL／Colab CLI 使用兩個雲端 session 與本機 Drive 同步路徑續跑；VM 內 Drive FUSE 掛載當次未使用。該次紀錄不保證現在的登入或 session 狀態。Google [Colab MCP](https://github.com/googlecolab/colab-mcp) 的 Codex 相容性仍待驗證；工具可用不代表已取得資料上雲權利。

## H6d 週資料包：唯讀預檢（尚未完成）

在儲存庫根目錄執行以下命令，只檢查 H6d 快照、資料庫 schema 和後續指數日期；不寫入資料庫、不建立資料包或同步目錄，也不註冊 Windows 工作。正式匯出入口目前固定拒絕執行並回傳 exit 2。預檢成功執行只代表檢查有結果，`status=blocked`／`ready_to_export=false` 仍表示無法訓練。

```powershell
.\.venv\Scripts\python.exe scripts\scheduled\export_weekly_colab_bundle.py --dry-run
```

預檢尊重 `DATA_ROOT`、`OUTPUT_ROOT` 和 `PROFILE`；`BALDR_COLAB_SYNC_DIR` 若已設定，其下的 `inbox/` 是預定位置，未設定時預定位置為儲存庫 `output/colab_sync/inbox/`。可用 `--db-path`、`--snapshots-dir`、`--inbox` 指定檢查對象。報告中的 21 個後續指數日期僅是 T+1 進場、T+21 出場的日期數診斷，不證明官方交易日曆、實際成交、標籤或來源時鐘合格。來源、修訂與可得時間、歷史證券類型、公司行動、交易限制、雲端用途及成熟標籤仍須另行核實。

週日 `19:00 +08:00` 僅為建議，尚未註冊或接進既有啟用清冊。可用下列獨立的唯讀模式預覽；它強制 plan-only、`safe_to_apply=false`，不查詢或修改 Scheduler，也不把新工作併入原本 25 項計畫。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\scheduled\register_baldr_scheduled_tasks.ps1 -Mode ColabWeeklyPlan
```

既有週日 `18:00` 工作使用主機本地時間；應讀回 Windows 觸發器並換算，不可直接假設為台北時間。H6d 專用 Notebook、資料包、訓練、完整投組曲線與模型回拉均尚未完成；[Decimal 指標計算模組](h6d_weekly_metrics.py)僅能在呼叫端先核驗資料、逐日淨曲線與交易路徑後計算，不會驗證來源或建立曲線。其移除個股試算只依未加權的單筆報酬總和篩選並重算交易統計，不是按資金歸因後重建的投組敏感度測試。數字門檻函式只比較 IR、Profit Factor 與對照組淨超額，並非模型回拉驗收或保存授權。

[時間切分元件](h6d_weekly_purged.py)以已核驗交易日與樣本時間戳檢查 T+1／T+21、特徵可得性、標籤成熟與至少 20 個交易日 purge；它不查證時間戳或交易日曆的來源真實性，也尚未接上訓練程式。

Google Colab 團隊已[停止消費版排程 Notebook](https://github.com/googlecolab/colabtools/issues/5930)；若要官方支援的無人值守執行，可另評估 [Colab Enterprise 週期排程](https://docs.cloud.google.com/colab/docs/schedule-notebook-run)，涉及 Google Cloud 專案、權限及費用。消費版的執行資源和存續時間不保證，見 [Colab FAQ](https://research.google.com/colaboratory/faq.html)。專用 Notebook 完成前，不能提供 H6d 一鍵訓練流程。

---

## E0 v2 私有歷史開發研究

專案 Owner 已授權固定 20 檔歷史開發包與既有 overlay 用於其個人 Colab Pro。以下模式限已授權的 E0 v2 歷史資料，輸入為原始固定 ZIP、外部 SHA-256 和同版 evidence 目錄。

```bash
python run_arena_experiment.py --mode e0-v2-train --personal-research \
  --data-path e0_fixed20_dev_bundle_v1.zip --evidence-dir evidence \
  --expected-sha256 afd9a2da3384be435b4c8a8aafc36567b20a6635a00f569e8d150fbb5a5f58ff \
  --test-years 2020 2021 2022 2023 2024 2025 2026 --top-n 5 \
  --run-id baldr_e0_fixed20_owner_private_20261117_r2 \
  --checkpoint-dir results/checkpoints --output-scorecard results/seven_fold_scorecard.json
```

歷史盤後日線採 Owner 指定的決策截點可得假設，模型輸入的時鐘不得晚於決策。固定包使用台北 15:00。MOPS 以官方發言秒數及更正時間判定可得性，擷取時間留作稽核；此價格比較使用既有 180 筆標籤 overlay。標籤成熟取 T+21 台北 09:05 與包內可得時計、可辨識的已核公告條件時間之最大值。預測持有窗必須在測試起點前結束，標籤亦須早於首次測試決策。已知缺權利對價和缺開盤逐列排除；未成熟測試尾列照實計入缺標籤率。

報表會記載 `personal_research_only`、`dev_research_eligible`、`gross_return_with_TRI_open_proxy`，2025／2026 為開發期，正式資格與 final holdout 各自驗收。欲續跑，保留相同資料、證據、程式、執行環境、run ID、fold、模型與 seed。若輸入 hash 或 checkpoint 身分不符，請先核對來源，確認版本更換時改用新 checkpoint 目錄。

擴大至歷史成交額 Top-50／150 時，使用獨立固定的完整 E0 v2 原包與 v4 相容證據封包。2024 回補資料部分列沒有原始基準欄；私有研究 loader 只對 `2024_full_affected_recovery_v2` 同鍵且雜湊驗證的 overlay 接受其 TRI 開盤代理 bp。擴大母體比較將當日排名入圍的缺標籤鍵保留在選股分母，逐列列出排除與未成熟筆數，選股不遞補。

## 1. 檔案清單與 Google Drive 對應

| 檔案名稱 | 本地存放位置 | Google Drive 對應路徑 | 用途 |
| :--- | :--- | :--- | :--- |
| `baldr_ml_arena_runner.ipynb` | `colab_distribution/baldr_ml_arena_runner.ipynb` | `MyDrive/Colab Notebooks/baldr_ml_arena_runner.ipynb` | Colab 互動執行筆記本 |
| `baldr_arena_package_20261107_validate_only.zip` | `colab_distribution/baldr_arena_package_20261107_validate_only.zip` | `MyDrive/Colab Notebooks/baldr_arena_package_20261107_validate_only.zip` | 合成示範程式與只讀真實資料驗證器；不含行情資料 |
| `synthetic_demo_bundle.json` | `colab_distribution/data/synthetic_demo_bundle.json` | `MyDrive/Colab Notebooks/data/synthetic_demo_bundle.json` | 合成資料示範包（附 SHA-256 不可變雜湊封緘） |
| `requirements-colab.txt` | `colab_distribution/requirements-colab.txt` | `MyDrive/Colab Notebooks/requirements-colab.txt` | Colab Linux 相依版本規格 |
| `validate_real_bundle.py` | `colab_distribution/validate_real_bundle.py` | 隨上述程式封裝提供 | 真實資料 JSON／manifest 的唯讀驗證入口；不訓練 |
| `validate_arena_v7_zip.py` | `colab_distribution/validate_arena_v7_zip.py` | 與 v7 資料 ZIP 放在同一個 Colab 工作目錄 | 固定 v7 ZIP 的 SHA、CRC、矩陣欄位與時間／標籤契約檢查；不解壓、不訓練 |
| `validate_arena_v8_zip.py` | `colab_distribution/validate_arena_v8_zip.py` | 與固定 v8 資料 ZIP 放在同一個工作目錄 | 固定 v8 ZIP 的 hash、CRC、artifact、矩陣 projection、核心特徵與時間／標籤契約唯讀檢查；不訓練 |
| v8 開盤回補候選 ZIP | `output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip` | 本次未建立 Drive 副本 | 含 105 筆新標籤與原件稽核旁表；本機 v8 validator 87 項檢查通過，仍沒有 real-data trainer |
| E0-E3 Arena 輸入包 v3 | `output/ml_arena_cross_market_e0_e3_input_bundle_20261109_v3/arena_cross_market_e0_e3_input_bundle_v3.zip` | 本次未建立 Drive 副本 | SHA-256 `36d4686b1f0ad37f915c949bcd68886aedd7ce56fa1441318b68bee67e14e3de`；453,450 個樣本、30 個特徵、439,927 個 paired feature candidates、0 個 label-eligible rows；含 TPEx resolution audit 與 5 份 companion hash，不是合格訓練或投組績效資料 |
| E0-E3 Arena 輸入包 v4（歷史候選版） | `output/ml_arena_cross_market_e0_e3_input_bundle_20261109_v4/arena_cross_market_e0_e3_input_bundle_v4.zip` | 本次未建立 Drive 副本 | SHA-256 `a5d41503ebf2c871fb8a8e56f52ee1c6174efff44f1621f206f11f7951b36104`；453,450 列、30 個特徵、439,927 個 paired feature candidates；7 筆 5314 修正已接入、0 個 label-eligible rows |
| E0-E3 Arena 輸入包 v5（首輪探索固定版） | `output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip` | `MyDrive/Colab Notebooks/arena_cross_market_e0_e3_input_bundle_v5.zip` | SHA-256 `69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74`；453,450 列、30 個特徵、445,867 列 scoped 探索候選標籤、7,583 列未解、0 列正式 `label-eligible`；保留 `observed-4763-2025-06-16` (`2025-07-15T23:59:59+08:00`) 較晚成熟時間戳 |
| E0-E3 Arena 輸入包 v7（方法論修正版探索輸入） | `output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7/arena_cross_market_e0_e3_input_bundle_v7.zip` | `MyDrive/Colab Notebooks/arena_cross_market_e0_e3_input_bundle_v7.zip` | SHA-256 `f4eaa4ff83353ae39ca513021276411f61f0c5151ba05113497e67b64846ac6b`；460,950 列、30 個特徵、3,073 個決策日（`2014-04-08..2026-11-06`）、454,426 列 scoped 候選、6,524 列未解、0 列正式 `label-eligible`；含 905 列 `recomputed_202312_hole_endpoint_v12_contract` 因子 1 假設標籤，並保留 `observed-4763-2025-06-16` 晚熟時間戳 |
| `baldr_arena_package.zip` | `colab_distribution/baldr_arena_package.zip` | `MyDrive/Colab Notebooks/baldr_arena_package.zip` | 含 `cross_market_v5_loader.py`、`cross_market_v7_loader.py`、`e0_e3_experiment_runner.py`、`e0_e3_v7_experiment_runner.py`、`w_routing_v7_loader.py`、`w_routing_v7_runner.py`、`run_arena_experiment.py`（支援 `synthetic-demo`、`real-v5-smoke`、`real-v5-e0e3`、`real-v7-smoke`、`real-v7-e0e3`、`real-routing-v7-smoke`、`real-routing-v7`） |
| `baldr_arena_package_e0_candidate_audit_v1.zip` | `colab_distribution/baldr_arena_package_e0_candidate_audit_v1.zip` | 未上傳；來源與衍生資料的雲端權利待核 | 獨立版本化的程式包，新增 `e0-candidate-audit` 唯讀模式；不含 E0 行情資料或 sidecar，不訓練模型。完整使用限制見同包 `E0_CANDIDATE_AUDIT_README.md` |
| `baldr_arena_package_e0_candidate_audit_v4.zip` | `colab_distribution/baldr_arena_package_e0_candidate_audit_v4.zip` | 未上傳；E0 歷史資料與旁表權利未核，僅本機執行 | E0 v2 read-only adapter v4；ZIP 根目錄含 `run_arena_experiment.py`。在 label-end filtering 與 20-session purge 後強制保留至少 1,250 個訓練日期。v3 曾在設定 1,250 時只保留 1,229 日，不能用該 preview 滿足門檻。v4 實際讀 E0 得 1,250 train dates／183,495 rows、63 日 mechanical preview；正式合格仍 0、未訓練。見 [`E0_CANDIDATE_AUDIT_README_v4.md`](E0_CANDIDATE_AUDIT_README_v4.md)。 |
| `baldr_arena_package_e0_v2_runner_v5.zip` | `colab_distribution/baldr_arena_package_e0_v2_runner_v5.zip` | 已於 Colab VM 驗證合成資料 (`e0-v2-synthetic-smoke`)；E0 v2 真實資料權利未核前僅本機執行 | SHA-256 `26ee486144a5967221e95b8f6f67712305aba8c7793992386b6c8bef2df87837`（code-only，117,778 bytes）；含 `e0_v2_experiment_runner.py`，支援 `e0-v2-synthetic-smoke` 與 `e0-v2-train`（`EqualWeight_Baseline`、`Momentum20_Simple_Rule`、`Ridge`、`HistGradientBoosting`）。 |

> **歷史資料準備產物**：Yahoo E1–E3 旁表與 v4 為 2026-11-09 凍結候選；當時有 439,927 筆配對特徵候選、0 筆通過標籤可比性 gate。後續 v5／v7 已產生探索報告，並不改變 v4 或補足 Yahoo 歷史時鐘與用途資格。詳細欄位與限制見[Yahoo 旁表報告](../docs/03_data/YAHOO_INDEX_HISTORICAL_RESEARCH_DATASET_20261108.md#2026-11-09-e0-e3-yahoo-指數特徵旁表)與[v4 資料包報告](../docs/03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-e0e3-跨市場-arena-輸入包-v4)。

---

## 2. Google Colab Pro 執行步驟

### 步驟 2.1：確認 Google Drive 同步
確保上述檔案已同步至您的 Google Drive 資料夾：
`D:\G_Drive\My Drive\Colab Notebooks\`

### 步驟 2.2：開啟 Notebook 與設定 Runtime
1. 瀏覽器開啟 [Google Colab](https://colab.research.google.com/)。
2. 點選 **「Google 雲端硬碟」**，選取 `Colab Notebooks/baldr_ml_arena_runner.ipynb` 開啟。
3. 點選上方選單 **「執行階段 (Runtime)」** → **「變更執行階段類型 (Change runtime type)」**：
   - 首輪合成／sklearn 基準先選 **CPU**，依實際記憶體量測決定是否需要較高 RAM。
   - GPU 測試僅在 runtime 實際提供且程式支援時執行；GPU 類型、RAM 與執行時長不保證，具體方案與限制參見 [Google Colab FAQ](https://research.google.com/colaboratory/faq.html)。

### 步驟 2.3：依序執行各單元格
- **單元格 1（環境檢查）**：確認 Python 與相關套件版本；選用 GPU 時再執行 `!nvidia-smi` 並核對 CUDA。CPU runtime 不保證提供此指令。
- **單元格 2（Drive 掛載與解壓）**：點選授權連線 Google Drive，將 `baldr_arena_package_20261107_validate_only.zip` 解壓縮到 Colab runtime 暫存目錄 `/content/baldr_arena_run`，減少 Drive 小檔隨機 I/O；runtime 暫存資料不保證持久保存。
- **單元格 3（合成資料驗證）**：產生或校驗具備 SHA-256 雜湊的 8 標的、120 天合成資料集。
- **單元格 4（CPU 實驗）**：以 CPU 執行示範線性脊迴歸 (W1)、二階段分流 (W2 OOF)、加速樹 (W3 fallback)；這些示範 ID 不等於候選規格中的 W1／W2／W3。
- **單元格 5（GPU 實驗）**：以 CUDA 執行 XGBoost，實際輸出 `device='cuda'` 與硬體擬合日誌。
- **單元格 6（斷點續跑示範）**：再次執行相同配置，觀察合成示範是否載入已有 checkpoints；恢復耗時依環境而異。
- **單元格 7（結果歸檔示範）**：依 notebook 設定將合成示範結果保存至 Drive；完成複製後應讀回核對，不能僅憑寫入動作宣稱持久化成功。

---

## 3. 斷點續跑與長任務維護機制

1. **合成示範 checkpoint**：程式以 workflow／fold 名稱定位 JSON，先寫同目錄暫存檔再替換目標；該操作不保證 Drive 掛載的跨系統持久性，runtime 中斷仍可能失去未回存資料。
2. **合成示範恢復限制**：目前依 workflow／fold ID 讀取既有檔案，不能據此宣稱已核對資料、程式、環境與設定的完整 identity。設定、程式或資料改變時使用新的 checkpoint 目錄，不重用舊成果。
3. **真實研究 checkpoint**：P1 交接記錄一次跨 session 封包讀回、56/56 復用、單折重建與 seed 不符拒絕；該次未使用 VM Drive FUSE。這不證明所有封包及中斷情境均通過；後續仍需核對資料、程式、環境、配置、fold、seed 和保存的 hash，失敗時保留證據。完整設計與未驗項見[Colab 執行設計](../docs/01_architecture/ML_ARENA_CROSS_MARKET_COLAB_EXPERIMENT_PLAN.md#6-colab-執行設計待實作)。

---

## 4. 真實資料接入狀態與安全邊界

工作樹 `run_arena_experiment.py` 提供下列示範與探索模式；各輸入版本和執行資格須分別核對，不以驗證器 PASS 推定正式資格：
- `--mode synthetic-demo`：合成示範資料集訓練。
- `--mode real-v5-smoke`：載入並驗證固定版本 `arena_cross_market_e0_e3_input_bundle_v5.zip`（SHA-256 `69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74`），核對 `observed-4763-2025-06-16` (`2025-07-15T23:59:59+08:00`) 晚熟時間戳邊界，並執行單折 (`fold-2024`) 真實資料 Smoke Test 與 Checkpoint 身分防誤用測試。
- `--mode real-v5-e0e3`：在 445,867 列共同 scoped 探索候選樣本（排除 7,583 列未解樣本，`formal label-eligible = 0`，`2025 = development_only`，`holdout = unavailable`）上執行 E0–E3 預註冊 Purged Walk-Forward 同場比較（CPU `Ridge` 與 `HistGradientBoosting`，以及 CUDA 可用時之選配 `XGBoost_GPU_Extra` 附加對照）。
- `--mode e0-candidate-audit`：只對 E0 v2 候選 ZIP 與 hash-pinned overlay 執行 schema／sample-key／feature 檢查及 purged chronological split 預覽；目前支援原始 1,988 筆及補回 `6139:2024-01-24` 的 15 筆、`3035:2024-03-12` 的 20 筆 overlay，總計 2,023 筆。輸出 receipt，不訓練、不比較模型；正式合格列仍為 0。程式包不含資料；雲端權利核實前只在本機執行。

```bash
# 1. 真實資料 v5 Smoke Test
python run_arena_experiment.py --mode real-v5-smoke \
  --data-path /content/baldr_arena_run/input/arena_cross_market_e0_e3_input_bundle_v5.zip \
  --expected-sha256 69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74 \
  --checkpoint-dir /content/baldr_arena_run/e0_e3_smoke_out \
  --output-scorecard /content/baldr_arena_run/e0_e3_smoke_out/real_data_smoke_report.json

# 2. 首輪 E0-E3 預註冊 Walk-Forward 實驗（含 0050 與 4763 晚熟列敏感度檢查）
python run_arena_experiment.py --mode real-v5-e0e3 \
  --data-path /content/baldr_arena_run/input/arena_cross_market_e0_e3_input_bundle_v5.zip \
  --expected-sha256 69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74 \
  --checkpoint-dir /content/baldr_arena_run/e0_e3_checkpoints \
  --output-scorecard /content/baldr_arena_run/e0_e3_experiment_report.json \
  --include-gpu-extra \
  --run-sensitivity

# 3. 修正版真實資料 v7 Smoke Test（先對每日完整 150 檔候選排名選 Top-20、關閉 HGB 隨機 early stopping、初始訓練滿五年）
python run_arena_experiment.py --mode real-v7-smoke \
  --data-path /content/baldr_arena_run/input/arena_cross_market_e0_e3_input_bundle_v7.zip \
  --expected-sha256 f4eaa4ff83353ae39ca513021276411f61f0c5151ba05113497e67b64846ac6b \
  --run-id baldr_e0e3_v7_corrected_20261111_r1 \
  --checkpoint-dir /content/baldr_arena_run/e0_e3_v7_smoke_out \
  --output-scorecard /content/baldr_arena_run/e0_e3_v7_smoke_out/real_data_v7_smoke_report.json

# 4. 修正版 E0-E3 v7 Walk-Forward 實驗（含 905 筆因子 1 假設標籤包含 vs. 排除比較、保存逐股 predictions/*.csv.gz）
python run_arena_experiment.py --mode real-v7-e0e3 \
  --data-path /content/baldr_arena_run/input/arena_cross_market_e0_e3_input_bundle_v7.zip \
  --expected-sha256 f4eaa4ff83353ae39ca513021276411f61f0c5151ba05113497e67b64846ac6b \
  --run-id baldr_e0e3_v7_corrected_20261111_r1 \
  --checkpoint-dir /content/baldr_arena_run/e0_e3_v7_checkpoints \
  --output-scorecard /content/baldr_arena_run/e0_e3_v7_experiment_report.json \
  --include-gpu-extra \
  --run-sensitivity

# 5. P1 Workflow Topologies Routing Arena Smoke Test（v7 + W1..W5 companion packs，排除 PIT 未合格 BFI82U 與 Yahoo 美股）
python run_arena_experiment.py --mode real-routing-v7-smoke \
  --bundle-root /content/baldr_arena_run/input \
  --run-id baldr_p1_workflow_routing_v7_20261112_r1 \
  --checkpoint-dir /content/baldr_arena_run/routing_smoke_out \
  --output-scorecard /content/baldr_arena_run/routing_smoke_out/routing_v7_smoke_report.json

# 6. P1 Workflow Topologies Routing Arena 完整 Walk-Forward 實驗（C0, C1, W1, W3, W4, W5, W2_OOF, W6_OOF）
python run_arena_experiment.py --mode real-routing-v7 \
  --bundle-root /content/baldr_arena_run/input \
  --run-id baldr_p1_workflow_routing_v7_20261112_r1 \
  --checkpoint-dir /content/baldr_arena_run/routing_ckpts \
  --output-scorecard /content/baldr_arena_run/routing_v7_experiment_report.json \
  --run-sensitivity

# 7. P1 Cadence Routing Arena Smoke Test（年度與季度單折快速冒煙測試）
python run_arena_experiment.py --mode real-cadence-v7-smoke \
  --bundle-root /content/baldr_arena_run/input \
  --run-id baldr_p1_cadence_routing_v7_20261114_r1 \
  --checkpoint-dir /content/baldr_arena_run/cadence_smoke_out \
  --output-scorecard /content/baldr_arena_run/cadence_smoke_out/cadence_v7_smoke_report.json

# 8. P1 Cadence Routing Arena 完整 Walk-Forward 實驗（年度 vs. 季度更新頻率公平對照，涵蓋 8 系統 × 1,216 日，含配對分解與敏感度檢查）
python run_arena_experiment.py --mode real-cadence-v7 \
  --bundle-root /content/baldr_arena_run/input \
  --cadence both \
  --run-id baldr_p1_cadence_routing_v7_20261114_r1 \
  --checkpoint-dir /content/baldr_arena_run/routing_ckpts \
  --output-scorecard /content/baldr_arena_run/cadence_out/routing_cadence_experiment_report.json \
  --run-sensitivity

# 9. E0 v2 候選包唯讀檢查（僅本機；不得在來源與衍生資料雲端權利確認前上傳）
python run_arena_experiment.py --mode e0-candidate-audit \
  --data-path /approved/local/path/arena_first_price_e0_candidate_v2.zip \
  --evidence-dir /approved/local/path/first_arena_subsample_20261117_v4 \
  --output-scorecard /approved/local/path/readonly_audit_receipt.json

# 10. E0 v2 合成資料驗證（可於 Colab VM 執行，驗證讀包、切分、基準、模型與 checkpoint）
python run_arena_experiment.py --mode e0-v2-synthetic-smoke \
  --checkpoint-dir /content/e0_v2_ckpts \
  --output-scorecard /content/colab_synthetic_smoke_scorecard.json

# 11. E0 v2 真實資料開發探索（目前僅本機，formal_eligible=0、2025=development_only）
python run_arena_experiment.py --mode e0-v2-train \
  --data-path /approved/local/path/arena_first_price_e0_candidate_v2.zip \
  --evidence-dir /approved/local/path/first_arena_subsample_20261117_v4 \
  --expected-sha256 363c6cf849e9c469b99c51670835672a3aa4a1a05354f9e712c21a688344c55e \
  --checkpoint-dir /approved/local/path/e0_v2_ckpts \
  --output-scorecard /approved/local/path/e0_v2_full_7fold_scorecard.json
```

### v7 Top-150 ZIP：Colab 唯讀結構驗證

若 v7 各來源與衍生資料的使用權已明確涵蓋上傳及雲端處理，可將 v7 package 放到 Colab Runtime 本機路徑做唯讀檢查；權利未知則不得上傳。將 `validate_arena_v7_zip.py` 與獲准使用的 ZIP 放在工作目錄，使用下列命令：

```bash
mkdir -p /content/baldr_arena_run/input /content/baldr_arena_run/validation
python validate_arena_v7_zip.py \
  --bundle-zip /content/baldr_arena_run/input/arena_liquid150_full_candidate_matrix_v7.zip \
  --report /content/baldr_arena_run/validation/v7_validation_report.json
```

驗證器會比對 v7 固定 ZIP SHA-256 `85d20ba6ba82a7e67197571bd3311799c5b3993189f44616173736418d7dcc0c`，檢查 ZIP CRC、manifest/member 雜湊、453,450 列精簡／完整矩陣欄位及逐列契約欄位一致、10 個核心特徵、15:00+08 決策時間、T+1/T+21 session 索引、標籤成熟時刻與 73 列文件補證 sidecar。報告路徑必須事先不存在；工具不會解壓檔案、寫資料庫、連網、訓練或上傳。

`VALIDATE_ONLY_PASS` 只表示這個固定 Top-150 v7 ZIP 的封裝和列內契約通過檢查。它含 0050 ETF 的 415 列，不能稱為普通股專用；驗證器不核驗來源真偽、重建特徵或授予訓練資格。本節驗證器不訓練；後來的 E0–E3 v7 是不同版本及格式，須使用其對應 runner 與 hash。

### v8 Top-150 開盤回補候選資料包

#### v8 Top-150 逐日原始 OHLCV 持有路徑旁表

本機另有 `output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip`，供讀取 v8 每個樣本的持有窗摘要及原始日價序列。要形成某筆樣本的逐日路徑，需按 `sample_id`、`symbol` 與預期 TAIEX session date 對接 `sample_windows.csv.gz` 與 `daily_prices_raw.csv.gz`。這是未還原的 raw outcome-side 輸入；公司行動未套用、價格缺列不代表停牌，不能用於總報酬、可成交或淨績效宣稱。此 sidecar 尚無 Colab loader／real-data runner，也未上傳雲端。資料欄位、hash、覆蓋和限制見[研究資料集報告](../docs/03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-v8-top-150-逐日原始-ohlcv-路徑候選旁表-v1)。

#### 公司行動事件對照 v2（本機候選旁表）

本機另有 `output/ml_arena_liquid150_action_path_coverage_20261109_v2/arena_liquid150_action_path_coverage_v2.zip`，SHA-256 `ccd5bf840cd10ede355b9929c2e5db0933f839616569ca02b1eac0f35422c1dc`。它將父 raw-path 中已捕獲的行動因子候選按 exact/next TAIEX session 對照到 453,450 個持有窗；40,969 列事件交叉表均通過 `entry_date < mapped_session <= exit_date` 核對，父來源事件計數也按不同 `source_event_id` 全數相符。旁表 v1 因進場日邊界及計數粒度錯誤已被 v2 取代。這份旁表未套用公司行動、來源範圍仍部分且完整性未知，**不得當作已還原標籤或可比總報酬路徑**；`label_comparability_gate_passed=false`。未建立 Colab loader、未上傳雲端、未訓練。詳[研究資料集報告](../docs/03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-v8-top-150-公司行動持有路徑對照旁表-v2)。

TWSE TWTB8U／TWTCAU 參考事件另有本機 crosswalk v3：`output/ml_arena_liquid150_external_action_event_crosswalk_20261109_v3/arena_liquid150_external_action_event_crosswalk_v3.zip`，SHA-256 `68d961d904b72c30caf8293e3e4f037ff6ec1f708d36ba1fe4be5a617ce18de8`。21 個候選中 9 個標的出現在 Top-150 母體，6 個事件命中 91 個持有窗；85 個配對目前有成熟父標籤，但參考價比率不等於已核准因子。0 個 exact-key match 不能證明沒有相關父事件；`event_day_raw_bar_status=present` 只代表 OHLC 完整，成交量另列。這些窗口尚未裁決，不應匯入正式實驗標籤。v1 父列數 null 由 v2 修正，v3 加入鍵和 bar 狀態限制說明。未上傳 Colab／Drive、未訓練；細節見[研究資料集報告](../docs/03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-twse-面額etf-分割事件補充交叉表-v3)。

停復牌候選事件另有本機 v2 旁表：`output/ml_arena_liquid150_observed_halt_resume_crosswalk_20261109_v2/arena_liquid150_observed_halt_resume_crosswalk_v2.zip`，SHA-256 `64cd19401796e1b106a47b37719107884461afc57423edf0a7e195bfe67b810b`。TWSE／TPEx 共 3,430 筆 2025–2026 來源事件，對到 392 列樣本窗口候選（199 個 `sample_id`）；只有 symbol-date 候選，未驗 venue 或盤中影響，`daily_tradability_status_complete=false`。它不是每日可交易狀態，也沒有 Colab loader，不能解除投組績效限制；v1 已由 v2 取代。未上傳／訓練，細節見[研究資料集報告](../docs/03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-top-150-停復牌事件候選旁表-v2)。

本機資料包為 `output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip`，SHA-256 `f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103`。v8 由 v7 衍生，新增 105 筆 gross 標籤，仍有 2,683 筆標籤缺值；2,008 筆雖有雙端開盤，因列出的行動來源沒有匹配事件而保留缺值。封裝同時保存查詢回應 journal、端點候選、因子來源檔與稽核 manifest。

建置收據 `output/ml_arena_liquid150_open_recovered_20261109_v8/build_receipt.json` 記錄 ZIP CRC、453,450 列完整／精簡矩陣 projection、105 筆標籤讀回及 v7 核心特徵／非目標串流一致。v8 固定版另由 `validate_arena_v8_zip.py` 核對 SHA-256 `f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103`、ZIP／artifact 完整性、53 欄 compact 對 120 欄 full 的逐列投影、10 個核心特徵、決策時間、交易日序列、標籤狀態及成熟時間；2026-11-09 本機讀回 87/87 項通過。`validate_arena_v7_zip.py` 的預期 SHA 固定為 v7，不能用來驗證 v8。v8 資料整備當次未訓練或上傳；後續 E0–E3 v5／v7 探索實驗另見[執行紀錄對照](../docs/06_qa/ML_ARENA_RUN_EVIDENCE_RECONCILIATION_20261115.md)。

取得資料來源與衍生資料的外部傳輸／雲端處理權限後，才可在 Colab runtime 執行同一份唯讀驗證器；驗證報告路徑必須事先不存在：

```bash
python validate_arena_v8_zip.py \
  --bundle-zip /content/baldr_arena_run/input/arena_liquid150_full_candidate_matrix_v8.zip \
  --report /content/baldr_arena_run/validation/v8_validation_report.json
```

`VALIDATE_ONLY_PASS` 只代表此固定 ZIP 的結構、hash 與列內契約通過，不授予資料來源資格、PIT 資格、訓練資格或雲端使用權；報告不會聲稱真實資料訓練已完成。此檢查不連網、不寫資料庫、不訓練也不上傳。

若未來有已取得外部傳輸資格的真實資料包，可用下列命令只產生結構檢查報告：

```bash
python validate_real_bundle.py \
  --bundle /content/baldr_arena_run/input/real_bundle.json \
  --manifest /content/baldr_arena_run/input/manifest.json \
  --report /content/baldr_arena_run/validation/real_bundle_report.json
```

報告中的 `VALIDATE_ONLY_PASS` 僅代表明確檢查條件通過，不授權訓練或證明來源真實性；目前的 Fubon 候選包不得當作訓練輸入。

現存 Fubon 候選包有 2,520 個候選樣本鍵，但合格樣本為 0；PIT 可得時間、完整持有人總報酬與開盤基準收件時間尚未證明。請勿把 `NOT_FOR_TRAINING` 候選包交給訓練 runner。候選包目前留在本機隔離研究目錄。

候選時點固定採台北時間 17:00。台股收盤為 13:30，而 Fubon 日 K 文件列出的日線更新時間約為 16:30；若決策時點設為 15:00，就不能把當日收盤日 K 當成已知特徵。若來源能提供帶實際收件證據、且 15:00 前已可用的特徵，才可另訂更早的決策契約。

Fubon 市場資料使用規範限制未授權的轉接、再授權及傳送第三人。Colab 屬外部雲端運算環境；在資料使用權明確涵蓋該傳輸與運算前，不得把 Fubon 行情或由其直接衍生的樣本上傳 Drive／Colab。[Fubon 行情資料使用規範](https://www.fbs.com.tw/TradeAPI/docs/market-data/intro/)

未來任何可供研究訓練的 bundle 至少需要：

1. 可核對的資料、來源 manifest 與交易日曆 SHA-256。
2. 每個交易日一致的 `decision_at`，且每項特徵都有來源／版本／實際 `available_at <= decision_at` 證據。
3. T+1 至 T+21 開盤的 20 個持有交易日標籤；分開記錄契約成熟時刻與實際資料收件時間，不把 09:05 契約時刻冒充供應商 receipt。
4. 已裁決的總報酬價格基礎、benchmark、超額報酬公式及公司行動處理。
5. 每列明確的 `observed`／`missing`／`degraded` 品質狀態；缺值不填 0，候選值不得被當成合格值。

即使只需要 60 個已成熟決策日，20 日暖機與 T+21 成熟仍要求累積超過 100 個交易日的前瞻證據。單次歷史日 K 匯出可補 rolling context，但不能回填為過去的 PIT 決策樣本。
