# Baldr Gate 7 重新規劃交接

本文件整理截至 2026-12-16 對話與工作樹的證據，供 Astra 規劃使用。交接時 HEAD 為 `6b6e7ed11`，P0 狀態及 manifest 有未提交內容。請在同一 checkout 先讀回實際檔案。舊對話中的執行目標已由使用者清除。

| 範圍 | 已有文件與界線 |
|---|---|
| 研究 P0 | [執行計畫](../00_core/ML_P0_EXECUTION_PLAN.md)正式列出 Task 01–05、資料救援和真實模型比較。[狀態](ML_P0_EXECUTION_STATUS.md)及 [manifest](ML_P0_MANIFEST.json)索引現有成果與收據。 |
| 研究 P1 | P0 計畫明列跨 runtime 快取、自動排程、UI 與持倉左尾 Model C 等後續方向。產品採用及 Gate 簽核另依各自契約。 |
| P2 | [產品 Roadmap](../00_core/PRODUCT_ROADMAP_POST_REFACTOR.md)記錄資料與模型的 P2 優先項，例如 NLP、替代資料與 ML/DL challenger。這次核對未找到與研究 P0 對等的整合版 P1／P2 執行與驗收計畫。重排時標明既有決議和新提案，避免混用兩套 P0/P1/P2 命名。 |
| 產品 Gate 7 | 以[工程 Roadmap](../00_core/ROADMAP_6M_ENGINEERING.md)和 [Gate 7 取證契約](GATE_7_ML_SHADOW_ENGINEERING.md)為準。另讀[現況](../00_core/PROJECT_SNAPSHOT.md)及 [Gate 2–7 稽核](GATE_2_TO_7_STATUS_AUDIT_20261208.md)，以最新具日期收據驗證。 |

- Task 01 實驗治理已核對固定歷史報告 148 次 fit。全入口逐次登錄與 DSR 試驗家族仍未完成，current-restated 登錄修改因舊模型程式雜湊相容性已撤回。[登錄核對](ML_P0_REGISTRY_AUDIT_20261216.md)
- Task 02–04 有歷史候選覆蓋、17 日信用缺口同池重建與五年價量／法人／信用候選。正式證券身分、來源版本和 PIT、V27 實際建構路徑修復、公司行動與退出結算仍待驗收。17 日結果不外推為全年合格覆蓋。
- Task 05 保有歷史 Colab V27、多天期結果與合成接線測試，尚無新版合格 H20 外折。已同意的探索例外允許有限事後資料與價格情境，仍須證明輸入可外傳。使用者已登入 Colab CLI，重查時優先核對實際資料來源與用途，避免再次要求登入或尋找不存在的個人舊快照。[競技場清冊](ML_ARENA_INVENTORY_20261214.md) · [探索例外](ML_P0_EXPLORATORY_DECISION_20261216.md)
- 前向已有 12/16 官方候選收集收據。正式 Gate 7 取證須核對 Gate 5 明確 yes、凍結 Rule baseline／challenger、具名用途合格輸入及 prospective-only clock。PFS-08 有 20 個真實 Shadow 交易日與各 horizon 成熟觀察等要求，應逐用途驗證適用範圍與成熟尾端。觀測介面、正式取證、晉級與正式順位／配置影響需各有驗收。
- 短線 H5／H20、中長線 H60／H120 與 H20+H60 秩融合已列入 P0。H180／240／360 先沿用舊研究。只有新增有效獨立樣本或明確決策需要時才排重跑。

## 可直接貼給 Astra

```text
請在 Baldr 的現有 checkout 做一輪唯讀規劃，交付最快可驗收的 Gate 7 路徑。先讀 AGENTS.md 和 docs/06_qa/GATE_7_ASTRA_HANDOFF.md，再沿連結核對目前工作樹、原始收據、程式入口及 Gate 契約。以繁體中文輸出，標明已驗、待驗、阻塞與需要 Owner 決策的項目。

請重排研究 P0／P1／P2，區分研究 Shadow、正式 Gate 7 取證及正式晉級。逐項判定 Gate 2–6 的依賴是硬前置、可並行或與該用途無關，引用權威條文，特別核對 Gate 5 yes 與 prospective-only clock。給出「最早能看研究觀測」、「最早可啟動正式取證」及「最早可能驗收」三個里程碑，列出假設、自然交易日與各 horizon 成熟尾端。缺啟動日或合格證據時，給相對時程及前置條件。

請以表格交付工作順序、依賴、輸入、驗收產物、負責角色與下一步。列出第一週可並行的工作，區分真正影響 Gate 7 的阻塞與只影響多特徵歷史重跑的阻塞。判定是否有符合契約、可重用的 frozen challenger 及價格基線，讓前向證據有機會更早開始。Colab CLI 已登入。運算優先放 Colab，依既有 CU 與資料來源規則，說明哪一輪值得跑、哪些舊成果可重用，以及何時才值得增加平行 runtime。維持逐股票日 PIT、成本與未解退出要求。

這一輪先交付規劃和一份可派工清單。請不要啟動正式 clock、改排程、上傳資料、執行訓練、寫正式庫或變更產品排序。把建議新增的 P1／P2 與原已核准契約分開，保留原 P0 Task 01–05 驗收。
```
