# W12 第一個 H20 外折執行資格

**No-Go。** 歷史投影的可上傳權利、逐股票日資格及退出結算仍待證。Owner 已同意以 H20 純價量 HGB 為首選，LightGBM 為對照。上傳與訓練暫停。

| 項目 | 可先固定的規格 | 恢復條件 |
|---|---|---|
| 探索折 | 2018–2021 訓練候選、2022 外折。期間已使用。固定既有探索例外與原始分母 | W11 逐檔權利、來源、版本雜湊，W09 身分與合格母體 |
| 標籤與時序 | T 日決策、T+1 開盤進場、T+21 預定退出。按共同交易日 purge，跨界及未成熟一律排除。內折選參，外折先凍結預測 | W10 因果公司行動、費稅滑價、四態退出及未解曝險對帳 |
| 臂與指標 | 先做固定規則、完整同池 EW、價量 HGB 及 LightGBM。相同母體與成本，標明缺值、覆蓋與所用資料資格。NAV 不完整則說明不可估 | W06 同池 Paper 與費用規格，W08 逐次擬合登錄與負向驗證 |
| 上線前凍結 | 實際輸入清單、欄位、切分日、最低樣本、模型參數、費用與停止條件一併鎖定。先一個私有 CPU runtime，沿用 25 CU 總帳 | 新版輸入全部通過，Owner 另行解除暫停 |

2018–2022 既有資料與切分是研究候選，保留已驗分母與雜湊。探索折完成後仍須按原契約完成 Task 05 各天期、共同與可用池、完整成本後帳本及統計交付。見 [P0 執行計畫](../00_core/ML_P0_EXECUTION_PLAN.md) 與 [原始進度](ML_P0_EXECUTION_STATUS.md)。

## 固定純價量候選讀回

已有的 2022 封存結果可先做缺口診斷。已讀回純價量 HGB／LightGBM 配對報告，246 日中 147 日兩臂價格情境完整、99 日 pending。另有 combined HGB／LightGBM 與固定 Rule 的同窗對照，107 日三臂價格情境完整、139 日至少一臂 pending。五組特徵同時完整的日期只有 104 日、142 日 pending。保留整個 246 日分母；這些是已用外折的價格情境，缺成交、成本及成套結算，不能用完整日選樣評估。後續 Rerun 先用它們定位未解項。12/18 同池與費率隔離驗證可沿用於比較方法，無法替代 2022 歷史資料權利、逐股 eligibility 與退出。 [純價量配對原件](../../output/tasks/p0-ml-research-20261215/h20_archived_model_pairs_sensitivity_2022_v1.json) · [三臂對帳原件](../../output/tasks/p0-ml-research-20261215/h20_archived_models_rule_sensitivity_2022_v1.json) · [五組特徵原件](../../output/tasks/p0-ml-research-20261215/h20_common_feature_profiles_sensitivity_2022_v1.json)

逐檔核對 P0 manifest 的 fold input、價量特徵、2018–21 價格情境、2022 行動證據及 2022 價格情境，五檔雜湊均吻合。訓練母體 978 日／293,400 列，外折 246 日／73,800 列，同日無重複代碼。兩欄為 `amount_ratio_5_20` 與 `mean_intraday_range_20`。以既有切分程式作 20 交易日 purge，扣掉邊界 6,000 列後訓練分母 287,400。排除 8,158 缺特徵和 25,057 未解列後，訓練候選 254,185。外折排除 3,162 缺特徵後，預測候選 70,638。

在記憶體改寫全部 73,800 筆外折列的目標、假設成熟時間與候選狀態後，訓練與預測投影的 SHA-256 仍分別為 `1c9eb04f96ee188f811c7efb2d178b4275bff4db5fc41e234dc7e3eacd732eb8` 與 `ab3ad86c261d05eb74db8205ca2ca1ee8093c1fba5a05af9a5c1ea508469b31b`。切分回歸 3 項通過。該驗證只證實這個外折組裝的時序與輸出隔離。來源仍為事後候選，授權及實際結算未放行。 [QA 收據](../../output/tasks/gate7-six-20261217/w12-price-fold-readback/summary.json) · [計數與 SHA](../../output/tasks/gate7-six-20261217/w12-price-fold-readback/main.log)
