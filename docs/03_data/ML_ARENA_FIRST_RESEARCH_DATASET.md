# 第一份 ML 競技場歷史研究資料包

> 狀態：本機可載入的研究候選資料；不代表正式資料資格、產品 Gate 或策略有效性。

## 產物

資料包位於 ignored 的 `output/ml_arena_first_real_dataset_20261107/`；請使用已更正載入說明的 `arena_dataset_colab_research_v2.zip` 手動帶到 Colab。包內有 JSONL、扁平 CSV、研究候選清單、排除清單、manifest、品質報告與 Colab 載入範例。`arena_dataset_colab_research_v2.zip.sha256` 可用來檢查 ZIP 是否完整。

本次輸出涵蓋 **17 檔、126 個決策日、2,122 筆結構完整樣本**，日期為 2026-04-02 至 2026-10-05。來源候選共有 20 檔／2,520 列；本次將 2337、2367、3715 三檔共 378 列排除在這個首輪子群之外。17 檔範圍內另有 2313 的 20 列因原件標記 `rights_event_crossed` 而排除；該欄位沒有提供權利現金對價，不能據此斷定為有償認股。其餘列的五個特徵均有整數值，沒有把缺值填成 0。逐列原因見包內 `excluded_sample_list.csv`。

這份短期 ZIP 是較早建立的版本，包內排除原因仍沿用當時較強的舊名稱；解讀時應以本文件的中性說明為準。後續長歷史資料包已使用「權利現金對價未明」的排除狀態。

## 輸入與標籤

每列有五個特徵：

1. 20 日調整收盤動能（bp）。
2. 20 日調整收盤報酬波動（bp，母體標準差）。
3. 成交量相對前 20 日均量變化（bp）。
4. 本機追蹤股票高於 60MA 的市場寬度（bp，另附分子／分母）。
5. 按公告日期可見的最近月營收年增率（bp）。

決策時點固定為每個決策日 17:00（台北），價量特徵使用該日收盤序列，月營收公告日期必須嚴格早於決策日。欄位值、日期與品質狀態保存在 JSONL；時間欄表達來源交易日／公告日，並未冒稱供應商收件時間。

標籤為 T+1 開盤進場、T+21 開盤出場的 20 個持有交易日超額報酬。個股端使用 Fubon `adjusted=true` 調整價開盤代理值，基準端使用 IR0001 09:00 一分鐘 K 開盤。超額公式在未取整報酬率相減後一次 `ROUND_HALF_EVEN` 為整數 bp；`label_available_at` 統一為 T+21 09:05（台北），可供 walk-forward purge 切分。舊候選標籤和本次算法在 17 檔子群內沒有差異。

## 使用與限制

這份資料足以開始第一輪**探索性離線實驗**，也能依 `decision_at` 與 `label_available_at` 排序及 purge；這不是正式全市場資料集。市場寬度分母來自目前本機追蹤證券，不是逐日完整市場名錄；股票群是 2026 年指數候選子群；個股調整價與 IR0001 仍是研究代理口徑，標籤成熟時間是實驗契約時間，不是來源收件時間。品質報告逐項保留這些範圍。

在 Colab 可用下列方式讀取：

```python
import json
import pandas as pd

with open("manifest.json", encoding="utf-8") as stream:
    manifest = json.load(stream)
rows = pd.read_json("arena_dataset.jsonl", lines=True)
feature_ids = manifest["feature_ids"]
X = pd.DataFrame(
    rows["features"].map(lambda values: [values[key] for key in feature_ids]).tolist(),
    columns=feature_ids,
)
y = rows["label"].map(lambda value: value["forward_excess_return_bp"])
```

測試折的開始時點為 `test_start` 時，訓練列需同時滿足 `decision_at < test_start` 且 `label_available_at < test_start`。目前 `colab_distribution/run_arena_experiment.py` 仍是合成示範 runner；此包可由 Colab 直接載入成矩陣，但尚未接到該 runner 的 real-research 模式。本次只建立資料，沒有訓練或上傳。
