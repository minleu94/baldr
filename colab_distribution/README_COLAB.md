# Baldr ML 競技場 (Arena) - Google Colab Pro 執行與維護說明

本指南為 Baldr 離線機器學習競技場移轉至 Google Colab Pro 執行與結果保存之標準作業手冊。

> **現況與待設計分界**：本頁現有 notebook／runner 是合成示範，真實資料只有指定格式的唯讀結構驗證。本機 E0-E3 輸入包 v4 以 v3 為不可變父版，按 `sample_id` 接入 7 筆 5314 精確面額修正；453,450 列、30 個特徵、439,927 個配對特徵候選不變，`paired_e0_e3_label_eligible` 仍為 0。稽核欄不加入模型特徵。loader／builder 沒有訓練、fold、評分或 checkpoint 功能，也尚未整合進 notebook／runner；細節見[跨市場競技場與 Colab 實驗計畫](../docs/01_architecture/ML_ARENA_CROSS_MARKET_COLAB_EXPERIMENT_PLAN.md)。

> **免模擬點擊的候選入口**：Google [Colab CLI](https://github.com/googlecolab/google-colab-cli) 可命令驅動雲端 runtime，但官方目前不支援原生 Windows；WSL／Linux、登入及 session 尚未驗證。Google [Colab MCP](https://github.com/googlecolab/colab-mcp) 橋接瀏覽器中的 Colab session，Codex 相容與連線尚未驗證。兩者都不代表已取得資料上雲權利或已支援真實資料訓練；詳見[遠端操控選項](../docs/01_architecture/ML_ARENA_CROSS_MARKET_COLAB_EXPERIMENT_PLAN.md#61-遠端操控選項與本機資源界線)。

---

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
| E0-E3 Arena 輸入包 v4（目前候選版） | `output/ml_arena_cross_market_e0_e3_input_bundle_20261109_v4/arena_cross_market_e0_e3_input_bundle_v4.zip` | 本次未建立 Drive 副本 | SHA-256 `a5d41503ebf2c871fb8a8e56f52ee1c6174efff44f1621f206f11f7951b36104`；453,450 列、30 個特徵、439,927 個 paired feature candidates；7 筆 5314 修正已接入、0 個 label-eligible rows。2,008 個雙端有價缺標籤窗口已與封存來源精確對帳，0 命中；權利欄位 audit 的 7,690 個未知樣本／505 個事件也沒有可直接重算條款。仍無真實資料訓練 runner；不代表沒有公司行動或可訓練 |

> **新增的本機資料準備產物**：`output/ml_arena_cross_market_yahoo_features_20261109_v1/arena_cross_market_yahoo_features_v1.zip` 含 3,023 個決策日的 Yahoo E1-E3 特徵旁表及 E0-E3 共同樣本報告；E0-E3 v4 將它與 v8、action/label disposition v3 及 5314 修正候選組成 hash-pinned 輸入包。輸入包尚未建立 Drive 副本。Yahoo 特徵是 date-aligned exploratory / not-PIT，439,927 筆配對候選中 0 筆通過標籤可比性 gate；目前 notebook 仍無真實資料訓練模式。詳細欄位、hash 與限制見[Yahoo 旁表報告](../docs/03_data/YAHOO_INDEX_HISTORICAL_RESEARCH_DATASET_20261108.md#2026-11-09-e0-e3-yahoo-指數特徵旁表)與[v4 資料包報告](../docs/03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-e0e3-跨市場-arena-輸入包-v4)。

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
3. **真實研究的目標設計，尚未實作**：逐折保存含 manifest、內容 hash 及 identity 的不可變單一歸檔；同 session 重讀只屬初步檢查。Drive `flush_and_unmount()` 可作候選但可能失敗且會卸載；在新 session 重取與驗證資料、程式、環境、配置、fold 及 seed 後才復用，失敗則保留證據、不宣稱已備份。另見[Colab 執行設計](../docs/01_architecture/ML_ARENA_CROSS_MARKET_COLAB_EXPERIMENT_PLAN.md#6-colab-執行設計待實作)。

---

## 4. 真實資料接入狀態與安全邊界

目前 `run_arena_experiment.py` 只訓練合成示範資料，必須明確傳入 `--mode synthetic-demo`。若漏傳模式或指定的資料檔不存在，程式會直接失敗，不會靜默改用合成資料。真實資料另走 `validate_real_bundle.py` 的唯讀驗證路徑；它不訓練、不產生 scorecard 或 checkpoints。

### v7 Top-150 ZIP：Colab 唯讀結構驗證

若 v7 各來源與衍生資料的使用權已明確涵蓋上傳及雲端處理，可將 v7 package 放到 Colab Runtime 本機路徑做唯讀檢查；權利未知則不得上傳。將 `validate_arena_v7_zip.py` 與獲准使用的 ZIP 放在工作目錄，使用下列命令：

```bash
mkdir -p /content/baldr_arena_run/input /content/baldr_arena_run/validation
python validate_arena_v7_zip.py \
  --bundle-zip /content/baldr_arena_run/input/arena_liquid150_full_candidate_matrix_v7.zip \
  --report /content/baldr_arena_run/validation/v7_validation_report.json
```

驗證器會比對 v7 固定 ZIP SHA-256 `85d20ba6ba82a7e67197571bd3311799c5b3993189f44616173736418d7dcc0c`，檢查 ZIP CRC、manifest/member 雜湊、453,450 列精簡／完整矩陣欄位及逐列契約欄位一致、10 個核心特徵、15:00+08 決策時間、T+1/T+21 session 索引、標籤成熟時刻與 73 列文件補證 sidecar。報告路徑必須事先不存在；工具不會解壓檔案、寫資料庫、連網、訓練或上傳。

`VALIDATE_ONLY_PASS` 只表示這個固定 ZIP 的封裝和列內契約通過檢查。v7 是本機觀測 Top-150 候選，身份主檔仍未補齊；已知含 0050 ETF 的 415 列，不能稱為普通股專用資料包。驗證器也不核驗來源文件真偽、重建特徵或授予訓練資格。Repo 的 `run_arena_experiment.py` 仍只有合成資料訓練路徑；本節只提供真實資料 ZIP 的唯讀檢查，沒有 real-data training runner。

### v8 Top-150 開盤回補候選資料包

#### v8 Top-150 逐日原始 OHLCV 持有路徑旁表

本機另有 `output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip`，供讀取 v8 每個樣本的持有窗摘要及原始日價序列。要形成某筆樣本的逐日路徑，需按 `sample_id`、`symbol` 與預期 TAIEX session date 對接 `sample_windows.csv.gz` 與 `daily_prices_raw.csv.gz`。這是未還原的 raw outcome-side 輸入；公司行動未套用、價格缺列不代表停牌，不能用於總報酬、可成交或淨績效宣稱。此 sidecar 尚無 Colab loader／real-data runner，也未上傳雲端。資料欄位、hash、覆蓋和限制見[研究資料集報告](../docs/03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-v8-top-150-逐日原始-ohlcv-路徑候選旁表-v1)。

#### 公司行動事件對照 v2（本機候選旁表）

本機另有 `output/ml_arena_liquid150_action_path_coverage_20261109_v2/arena_liquid150_action_path_coverage_v2.zip`，SHA-256 `ccd5bf840cd10ede355b9929c2e5db0933f839616569ca02b1eac0f35422c1dc`。它將父 raw-path 中已捕獲的行動因子候選按 exact/next TAIEX session 對照到 453,450 個持有窗；40,969 列事件交叉表均通過 `entry_date < mapped_session <= exit_date` 核對，父來源事件計數也按不同 `source_event_id` 全數相符。旁表 v1 因進場日邊界及計數粒度錯誤已被 v2 取代。這份旁表未套用公司行動、來源範圍仍部分且完整性未知，**不得當作已還原標籤或可比總報酬路徑**；`label_comparability_gate_passed=false`。未建立 Colab loader、未上傳雲端、未訓練。詳[研究資料集報告](../docs/03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-v8-top-150-公司行動持有路徑對照旁表-v2)。

TWSE TWTB8U／TWTCAU 參考事件另有本機 crosswalk v3：`output/ml_arena_liquid150_external_action_event_crosswalk_20261109_v3/arena_liquid150_external_action_event_crosswalk_v3.zip`，SHA-256 `68d961d904b72c30caf8293e3e4f037ff6ec1f708d36ba1fe4be5a617ce18de8`。21 個候選中 9 個標的出現在 Top-150 母體，6 個事件命中 91 個持有窗；85 個配對目前有成熟父標籤，但參考價比率不等於已核准因子。0 個 exact-key match 不能證明沒有相關父事件；`event_day_raw_bar_status=present` 只代表 OHLC 完整，成交量另列。這些窗口尚未裁決，不應匯入正式實驗標籤。v1 父列數 null 由 v2 修正，v3 加入鍵和 bar 狀態限制說明。未上傳 Colab／Drive、未訓練；細節見[研究資料集報告](../docs/03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-twse-面額etf-分割事件補充交叉表-v3)。

停復牌候選事件另有本機 v2 旁表：`output/ml_arena_liquid150_observed_halt_resume_crosswalk_20261109_v2/arena_liquid150_observed_halt_resume_crosswalk_v2.zip`，SHA-256 `64cd19401796e1b106a47b37719107884461afc57423edf0a7e195bfe67b810b`。TWSE／TPEx 共 3,430 筆 2025–2026 來源事件，對到 392 列樣本窗口候選（199 個 `sample_id`）；只有 symbol-date 候選，未驗 venue 或盤中影響，`daily_tradability_status_complete=false`。它不是每日可交易狀態，也沒有 Colab loader，不能解除投組績效限制；v1 已由 v2 取代。未上傳／訓練，細節見[研究資料集報告](../docs/03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-top-150-停復牌事件候選旁表-v2)。

本機資料包為 `output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip`，SHA-256 `f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103`。v8 由 v7 衍生，新增 105 筆 gross 標籤，仍有 2,683 筆標籤缺值；2,008 筆雖有雙端開盤，因列出的行動來源沒有匹配事件而保留缺值。封裝同時保存查詢回應 journal、端點候選、因子來源檔與稽核 manifest。

建置收據 `output/ml_arena_liquid150_open_recovered_20261109_v8/build_receipt.json` 記錄 ZIP CRC、453,450 列完整／精簡矩陣 projection、105 筆標籤讀回及 v7 核心特徵／非目標串流一致。v8 固定版另由 `validate_arena_v8_zip.py` 核對 SHA-256 `f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103`、ZIP／artifact 完整性、53 欄 compact 對 120 欄 full 的逐列投影、10 個核心特徵、決策時間、交易日序列、標籤狀態及成熟時間；2026-11-09 本機讀回 87/87 項通過。`validate_arena_v7_zip.py` 的預期 SHA 固定為 v7，不能用來驗證 v8。`run_arena_experiment.py` 仍只有 `synthetic-demo` 訓練模式；v8 是資料候選包，並未在 Colab 訓練或上傳。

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
