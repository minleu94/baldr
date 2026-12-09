# Gate 2–7 現況與缺口核對（2026-12-08 收據）

本次於 2026-12-09 06:01 台北時間前後，唯讀核對 12/08 收據、Windows Task Scheduler、Gate 契約與既有 QA。這是具時點與範圍的查核紀錄；目前產品狀態仍以 [Project Snapshot](../00_core/PROJECT_SNAPSHOT.md) 為準，逐項驗收條件以 [6M Engineering Roadmap](../00_core/ROADMAP_6M_ENGINEERING.md) 為準。11/07 的 Gate 4–7 狀態總表沒有因本次局部讀回而自動更新；未逐項重驗的條件標為待確認。

## 已核實的現況

- **Gate 2：有真實阻擋。**12/08 推薦狀態為 `passed`，同日 Evidence wrapper 為 `failed`／exit 2；子 pipeline exit 0 但業務狀態 `degraded`，有 `risk_prompt_not_ready`，因此不能只看子程序返回碼。Paper health refresh 為 `passed`，health source 為 `degraded`，transition 為 `blocked`。Scheduler 的最近一次結果為 2；事件時間包住收據執行時間，但收據內的 scheduler invocation 仍為 `unknown`，不能宣稱已完成精確實例綁定。逐項原因與 hash 見 [B07 讀回](B07_OWNER_UNIVERSE_8183_20261208.md#2026-12-08-晚間-evidence-唯讀核對)。
- **Gate 3：仍有來源資格缺口。**同日 Evidence source qualification 列出季報、現況月營收及現況季報的 coverage／可得時間限制；`fundamental.statement_availability_map` 為 `file_missing`。這些是該次收據的來源診斷，不是全部 P0 來源的最新接受台帳。Snapshot 仍列來源逐項觀察與接受缺口；本次未重算自然交易日數或逐一核對所有最新來源裁決。
- **Gate 4：未確認通過。**12/08 隔離 Paper snapshot `paper-main-20261208` 已建立，但收據標記 `candidate_only=true`、`formal_credit=false`。尚未找到足以確認 Gate 4 全部 Exit Criteria 的當前驗收證據；此結果不否定已有 Paper／配置工程能力。
- **Gate 5：未確認通過。**已有樣本外研究與模型退役建議，但 12/07 [多天期研究](ML_ARENA_MULTI_HORIZON_H180_H360_STUDY_20261207.md)明示 `candidate_only=true`、`formal_pit=false`、`promotion_eligible=false`；本次未找到符合 Gate 5 全部條件的正式比較與首批訊號處置簽認。研究建議不等於已執行的退役決策。
- **Gate 6：當日 transition 有真實阻擋。**12/08 transition 因 `frozen_rule_policy_source_status_invalid` blocked；六筆隔離 Paper 列的穩定身分與進場 lineage 未證實，`entry_thesis`、`invalidation`、`holding_horizon`、`review_date` 均為空。五檔有 09/08 延後重播的候選買進線索及其後已保存快照，另一檔在該候選成交前已存在；完整逐期 custody 與事件時間仍未證明。快照連續性與可由已驗成交或既有證據證明的進場身分是不同事實。這些研究資料不代表使用者的實際持倉，也不能要求使用者憑空補歷史進場資料；可適用的 legacy-degraded 標示仍依 Gate 6 契約判定。[唯讀對照](B07_OWNER_UNIVERSE_8183_20261208.md#隔離-paper-歷史進場線索)
- **Gate 7：未確認通過。**12/08 研究 Shadow V2／V27 run receipt 為 completed，但明示 `candidate_only=true`、`formal_pit=false`、`promotion_eligible=false`。找到的 promotion latest status 日期為 11/23，當時為 blocked、formal OOS 不允許、alpha 0；不以這份較舊收據推定 12/08 的全部 production 狀態。Gate 7 的正式 shadow 前置仍依 Gate 5 可判讀 baseline 判定。

## 後續依賴與可執行工作

1. **Gate 2**：先核對 12/09 生效的新規則母體之自然 Rule source，再核同日 health／Evidence 收據、來源品質與逐日 identity；用隔離環境完成所需 manual dry-run、day-bound recovery、具名 review，建立真實 weekly review／action-item 節奏。至少三個歷史操作日工程 capture 和三個 `coverage_only` 歷史週期不自動成為正式 credit。Evidence write-mode 若要啟用，另須符合 Owner 的 [approval 條件](../00_core/PRODUCT_ROADMAP_POST_REFACTOR.md#21-owner-decisions-and-remaining-external-dependencies)。
2. **Gate 3**：逐來源對照用途、原件／版本、available-date、品質、授權、缺值與觀察證據，更新可稽核的接受／限制／拒絕／延後決議。Owner 已延後的來源維持既定裁決；不能把所有來源都說成必須接受，也不能由 elapsed days 推定觀察已通過。
3. **Gate 4**：以同一 universe、期間、成本與限制，核對 target／current／gap、風險預算、執行可行性及可重現的 Paper 與 Equal Weight 比較。此 Gate 是核心帳戶無關 Advice 的可選延伸；其 Paper outcomes 仍列為 Gate 5 的依賴。
4. **Gate 5**：凍結實驗與樣本資格，檢查同口徑 OOS 和 forward／Paper 證據，完成排名能力、分桶、組件／警示貢獻及首批 retain／restrict／downweight／retire／inconclusive 決議。樣本不足保留 inconclusive。
5. **Gate 6**：先釐清 Paper seed、可證明的進場身分及實際使用範圍；將五檔歷史候選買進及保存快照僅作研究 crosswalk 候選，對沒有可驗 entry 的舊列使用契約允許的降級，不造身分或 thesis。再核對狀態轉換、reason、人工覆核／override 與後續 outcome。
6. **Gate 7**：先釐清 Gate 5 baseline 和資料／標籤資格，再核對 purged OOS、校準、drift、成本後比較、成熟觀測及 rollback／promotion review；既有 research Shadow 收據各自保留研究資格。

本次只讀取資料與排程狀態，沒有啟動排程、修改 Paper／正式資料、重跑模型或授予 Gate credit；沒有逐項執行 Gate 4–7 驗收。日期化收據僅支持其指明的範圍。
