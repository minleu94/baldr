# Baldr ML 競技場 (Arena) - Google Colab Pro 執行與維護說明

本指南為 Baldr 離線機器學習競技場移轉至 Google Colab Pro 執行與結果保存之標準作業手冊。

---

## 1. 檔案清單與 Google Drive 對應

| 檔案名稱 | 本地存放位置 | Google Drive 對應路徑 | 用途 |
| :--- | :--- | :--- | :--- |
| `baldr_ml_arena_runner.ipynb` | `colab_distribution/baldr_ml_arena_runner.ipynb` | `MyDrive/Colab Notebooks/baldr_ml_arena_runner.ipynb` | Colab 互動執行筆記本 |
| `baldr_arena_package_20261107_validate_only.zip` | `colab_distribution/baldr_arena_package_20261107_validate_only.zip` | `MyDrive/Colab Notebooks/baldr_arena_package_20261107_validate_only.zip` | 合成示範程式與只讀真實資料驗證器；不含行情資料 |
| `synthetic_demo_bundle.json` | `colab_distribution/data/synthetic_demo_bundle.json` | `MyDrive/Colab Notebooks/data/synthetic_demo_bundle.json` | 合成資料示範包（附 SHA-256 不可變雜湊封緘） |
| `requirements-colab.txt` | `colab_distribution/requirements-colab.txt` | `MyDrive/Colab Notebooks/requirements-colab.txt` | Colab Linux 相依版本規格 |
| `validate_real_bundle.py` | `colab_distribution/validate_real_bundle.py` | 隨上述程式封裝提供 | 真實資料 JSON／manifest 的唯讀驗證入口；不訓練 |

---

## 2. Google Colab Pro 執行步驟

### 步驟 2.1：確認 Google Drive 同步
確保上述檔案已同步至您的 Google Drive 資料夾：
`D:\G_Drive\My Drive\Colab Notebooks\`

### 步驟 2.2：開啟 Notebook 與設定 Runtime
1. 瀏覽器開啟 [Google Colab](https://colab.research.google.com/)。
2. 點選 **「Google 雲端硬碟」**，選取 `Colab Notebooks/baldr_ml_arena_runner.ipynb` 開啟。
3. 點選上方選單 **「執行階段 (Runtime)」** → **「變更執行階段類型 (Change runtime type)」**：
   - 若欲進行 GPU 加速測試：選取 **T4 GPU** 或 **A100 / L4 GPU**（Colab Pro 專屬），並可開啟 **高 RAM**。
   - 若進行純 CPU 基準線測試：選取 **CPU**。

### 步驟 2.3：依序執行各單元格
- **單元格 1（環境檢查）**：執行 `!nvidia-smi` 並確認 CUDA、PyTorch、XGBoost、Scikit-Learn 版本。
- **單元格 2（Drive 掛載與解壓）**：點選授權連線 Google Drive，將 `baldr_arena_package_20261107_validate_only.zip` 解壓縮到 Colab 本地 NVMe `/content/baldr_arena_run`（避免 Google Drive 緩慢的隨機小檔 I/O）。
- **單元格 3（合成資料驗證）**：產生或校驗具備 SHA-256 雜湊的 8 標的、120 天合成資料集。
- **單元格 4（CPU 實驗）**：以 CPU 執行線性脊迴歸 (W1)、二階段分流 (W2 OOF)、加速樹 (W3 fallback)。
- **單元格 5（GPU 實驗）**：以 CUDA 執行 XGBoost，實際輸出 `device='cuda'` 與硬體擬合日誌。
- **單元格 6（斷點續跑驗證）**：再次執行相同配置，驗證已完成之折自 checkpoints 瞬間恢復（約 0.02 秒）。
- **單元格 7（結果歸檔）**：將完整記分板 JSON 與原子 checkpoints 自動同步回 Google Drive 之 `baldr_arena_output_<timestamp>/` 資料夾。

---

## 3. 斷點續跑與長任務維護機制

1. **逐折原子儲存 (Atomic Fold Checkpoints)**：
   每個測試折完成後，會即時寫入 `checkpoints/<workflow_id>__<fold_id>.json`，先以暫存檔寫入再進行原子替換，避免因連線中斷或 Colab Runtime 斷開導致檔案損毀。
2. **自動恢復**：
   重啟 Runtime 後，只要指定相同的 `--checkpoint-dir`，程式會自動比對已完成折並載入結果，僅對未完成的折進行計算。
3. **無損重算**：
   若需強制重新計算，只需在指令中更改或刪除 checkpoint 目錄即可。

---

## 4. 真實資料接入狀態與安全邊界

目前 `run_arena_experiment.py` 只訓練合成示範資料，必須明確傳入 `--mode synthetic-demo`。若漏傳模式或指定的資料檔不存在，程式會直接失敗，不會靜默改用合成資料。真實資料另走 `validate_real_bundle.py` 的唯讀驗證路徑；它不訓練、不產生 scorecard 或 checkpoints。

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
