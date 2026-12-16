# ML P0 實驗登錄核對

本表為工作中核對，不代表 Task 01 已完成。

最新固定快照已更新為 `registry_audit_v4.json`／`registry_classification_v4.json`：1,835 事件、固定歷史 148／148 一致、巢狀 287 對計畫／成功聲明、V27 184 個計畫未回報；來源分類詳見 [執行狀態](ML_P0_EXECUTION_STATUS.md)。固定 v3 是舊快照；事件及聲明不等於獨立試驗或獨立遠端證據。

## DSR 試驗家族的已知範圍

以固定報告及目前帳本 SHA `8a54f09ee64e22de942c928fc5d652885d655697c716caf990c92929f9349a30` 重核，歷史 148／148 擬合紀錄逐筆吻合（收據 `evidence/dsr-family-pinned-audit-v1/summary.json`）。僅就這兩份報告，以原紀錄的 `canonical_spec_hash` 在**各報告內**去重：

| 固定報告 | 報告中擬合紀錄 | 報告內規格雜湊 | 規格範圍與折次 |
|---|---:|---:|---|
| V27 trees | 40 | 10 | H20：HGB／LightGBM 各五組特徵；四個年度折次。 |
| V27 horizons | 108 | 28 | H5、H10、H20、H60、H120、H180、H240、H360：HGB／LightGBM／Ridge 及部分 `core`；各天期可用折次不同。 |

這是兩份已見報告的規格分組依據，**不是 38 個獨立試驗、DSR 的有效 N、完整候選清單或可相加的策略數**。同一規格跨年度是不同擬合但共享模型設定；不同規格及天期共用資料且持有窗重疊，兩份報告的特徵、目標及 `core` 定義也不能僅憑名稱推定等價。其他競技場、選模過程及未回報計畫未完全納入，且缺足夠可比的逐候選淨報酬序列來估計相依性。正式 DSR 有效試驗數仍為 unknown；未來須先固定欲評估的選擇家族與候選定義、記錄所有嘗試及各候選同日淨報酬，再揭露相依性和敏感度，不能以這兩份的擬合數或規格數替代。歷史結果的 PIT 與交易成本限制仍然適用。

增量 Ridge 的 `colab_distribution/incremental_worker.py` 已在底層 `fit` 強制讀回本次遠端計畫、核對統計量雜湊及排他單次認領；`step` 不再預設繞過登錄。16 項本機測試與量化防護見 `evidence/incremental-fit-plan-claim-v1/summary.json`；未於 Colab 重跑更新版。原本遠端回傳後才追加主帳本的設計不變，回傳遺失仍維持未知，遠端計畫及摘要並非獨立證明；自訂 callback 和其他入口未涵蓋。

`HistoricalTrainingService` 與 `BoostedShadowChallengerTrainer` 的研究擬合現透過既有隔離帳本，逐次在 fit 前持久登錄並讀回計畫，事後記成功或失敗；前者的 isotonic 校準也使用同一機制。未提供 `registered_arena_run` scope 的直接呼叫在模型 fit 前拒絕，個別模型訓練資料雜湊及對應研究模組來源雜湊附於記錄。共用 `ShadowProbabilityCalibrator` 預設行為不變，因此其其他呼叫端不因本改動自動獲得 P0 登錄。輸入來源雜湊仍屬呼叫端聲明，登錄不證明 PIT；刻意繞過或其他入口仍不在範圍。18 項測試含實際負向拒絕、逐次計畫／成功及校準記錄，與量化防護收據見 `evidence/shadow-fit-registration-v1/summary.json`；合成資料僅測工程，不是市場訓練。

前一版固定快照 `registry_audit_v3.json`／`registry_classification_v3.json` 包含當時 Colab 合成回歸，共 1,766 筆事件；歷史 148／148 相符、巢狀 255 對計畫／成功聲明、V27 184 個未回報計畫保持未知。合成來源聲明 673 事件；市場來源與其他分類的聲明不構成獨立遠端證明，也無法用事件數估算 DSR 獨立試驗。來源核對及測試收據見 `evidence/registry-audit-v3-build-v1/summary.json` 與 `evidence/registry-classification-v3-build-v1/summary.json`。

`registry_classification_v2.json` 將 v1 的 13 筆未分類事件接回固定增量價量研究的本機收據及 6 對擬合事件。固定快照的事件來源均有分類依據；本機收據及遠端回報不是獨立擬合證明，計畫未回報與完整試驗家族仍屬未知。9 項測試與量化防護見 `evidence/registry-classification-v2-tests-v1/summary.json`，建檔見 `evidence/registry-classification-v2-build-v1/summary.json`。

固定 1,732 事件的 `registry_classification_v1.json` 進一步將 148 筆接上固定市場報告、932 筆依登錄中的六份市場來源雜湊分類、639 筆依合成宣告或父計畫及相同來源雜湊分類，餘 13 筆未分類；來源聲明不等於獨立遠端驗證。逐事件依據與限制見產物及 `evidence/registry-classification-build-v1/summary.json`，8 項測試及量化防護見 `evidence/registry-classification-tests-v1/summary.json`。事件、計畫與報告完成數不等於 DSR 獨立試驗數。

新版 `registry_audit_v2.json` 以目前固定帳本 1,732 筆事件核對歷史 148／148 一致；明確可辨識的巢狀擬合有 239 對計畫／成功，V27 的 184 個計畫仍未有完成回報。狀態只依記錄明示欄位分類，未標記合成者不等於市場研究；不能將事件數作為 DSR 獨立試驗數。含生命週期衝突負向測試的 6 項測試與量化防護、建檔收據分別見 `evidence/registry-audit-v2-tests-v1/summary.json` 與 `evidence/registry-audit-v2-build-v1/summary.json`。舊版固定快照保留，其他訓練入口及獨立性仍未完成。

## 本機訓練入口補充核對

**更正**　下列 current-restated 登錄更新已因受 pin 的既有真實模型相容性風險而撤回；詳細原因與驗證見[執行狀態](ML_P0_EXECUTION_STATUS.md)。此替代入口現仍未受該 P0 登錄防護，過往合成測試不代表現況。

- **current-restated 擬合登錄更新（歷史版本，已撤回）**：上一項入口缺口已接入既有 `registered_arena_run` 與 `registered_fit`。bridge 以唯一 run ID 和已驗 Direct、B 收據摘要開啟 P0 隔離帳本 scope；current-restated outcome-only 的各折與最終 estimator 在 `.fit()` 前持久寫入並讀回計畫，成功或失敗追加終態。直接呼叫服務而沒有 scope 時在首個 estimator 擬合前拒絕；帳本寫入／讀回失敗亦拒絕。其他非 current-restated 的共用配置訓練維持原行為。受控編譯、44 項測試及量化防線見 `evidence/current-restated-fit-registration-v3/summary.json`；合成測試直接執行四折與最終模型，讀回 5 對計畫／完成事件，並驗證無 scope 及寫入失敗的拒絕。這不是市場訓練或 Task 01 全入口驗收；輸入摘要仍是呼叫端聲明，scope 不防刻意修改程式，fit 終態寫入失敗仍須保留未知。硬編碼 P0 任務帳本須存在且可寫，否則此研究入口會 fail-closed；調用共用服務的其他模式、推薦校準及其他入口仍須獨立核對。

- **先前發現的替代入口缺口（目前仍未接線）**：`scripts/train_bounded_restated_research.py --fit-current-restated-outcome-artifact` 是與已封鎖的 bounded 舊模式分開的分支；它驗證 Direct／B 輸入後呼叫 `current_restated_research_bridge.fit_and_save_verified_current_restated_core19_model`，後者再呼叫 `AllocationTrainingService.fit_current_restated_outcome_only`。`allocation_training_service.py` 含多處實際 estimator `.fit()`。靜態檢查上述路徑未找到 `registered_arena_run`、`registered_fit` 或 P0 master trial registry 接線；輸入雜湊、輸出收據和 fit 進度旗標不等同每次擬合前持久登錄。因此先前 bounded 舊模式 fail-closed **不涵蓋此替代分支**。此分支及共用服務另有既有產品／排程依賴，本批未封鎖或修改其行為；需先釐清各個底層 fit 與既有服務的相容治理設計，再驗證計畫持久化失敗必須在 fit 前拒絕。未實際執行該訓練，無法據此推算歷史擬合數或 DSR 家族。另 `fit_current_observed_natural_research` 被每日推薦研究排程使用，與共用校準訓練服務的邊界需獨立處理，不可因靜態搜尋直接停用排程。

- `ml_module/arena_offline_skeleton.py` 與已封鎖的 Colab 同名副本是不同檔案。本機三個示範工作流的七個擬合位置（包含 GPU 探測）現走 `arena_fit_registry.registered_fit`：呼叫端須用 `registered_arena_run` 指定隔離帳本、唯一 run ID 與輸入摘要；每次擬合先寫入並讀回計畫，再寫成功或失敗事件，缺少 scope、帳本損毀、登錄失敗或重用識別均拒絕。GPU fallback 不吞登錄錯誤。測試使用隔離帳本保留既有合成研究契約；最終版 16 項測試、編譯與量化防護見 `evidence/local-arena-fit-registry-v2/summary.json`。本機介面不再相容於不提供 scope 的舊擬合呼叫。這是防止一般誤用的工程防線：輸入摘要為呼叫端宣告，模型參數記錄為文字，非獨立防偽或完整試驗凍結；中斷或完成事件寫入失敗時狀態仍未知。測試的靜態覆蓋限本機此檔七處及指定擬合 API，不代表所有訓練入口均已治理，也不授予 PIT 或正式資格。
- `bounded_restated_research_consumer.fit_bounded_restated_research` 與 `scripts/train_bounded_restated_research.py` 原可呼叫 `AllocationTrainingService.fit`；消費端原本在擬合前後核對來源及輸入雜湊，這不等同 P0 逐次事前登錄。現於載入研究資料、建立共用訓練服務及建立輸出前 fail-closed，回報 `P0_UNREGISTERED_FIT_BLOCKED`；重新執行此舊研究必須先接上逐次持久登錄。共用 allocation 服務及其他呼叫端未修改。最終版受控編譯、4 項輸出邊界／拒絕測試與量化防護見 `evidence/bounded-research-fit-guard-v2/summary.json`。此防護不涵蓋直接呼叫共用服務或其他入口，沒有執行任何擬合。
- 先前靜態搜尋發現 `HistoricalTrainingService`、`BoostedShadowChallengerTrainer` 與 `ShadowProbabilityCalibrator` 含擬合呼叫；前兩者及歷史服務的校準已依本頁頂端更新接入登錄。校準器另被 recommendation calibration 共用，其他呼叫仍維持原行為；現有搜尋不能據此宣稱已窮盡執行入口或判定全部屬於 P0。allocation／每日校準亦有獨立呼叫端及排程引用，需分別核對路徑、所有權與登錄。
- 入口盤點為原始碼及引用靜態核對；除上述研究入口的防護及測試外，其他入口尚未改動。動態 import、封存程式、其他擬合 API 與完整呼叫圖不在範圍內。Task 01 仍未通過。

- 代理證據 Colab 第一次含完整上傳案例的工作階段 `baldr-nested-9664b15dda` 因測試封裝缺少 Python 模組，40 passed／1 failed；回傳的 16 次合成 fit 已依固定 log、來源雜湊與計畫補登 32 筆事件及失敗稽核標記，重跑補登為 0；保留整體失敗，見 `evidence/proxy-failed-smoke-fit-recovery-v1/summary.json`。執行器現於四組收據完整且核驗通過時，先持久化 fit 事件再記錄整體測試成功／失敗；若收據不完整仍需人工恢復，見 `evidence/proxy-colab-pack-v2/summary.json`。補足封裝後 `baldr-nested-6775ab59f8` 的 41 項純合成測試通過、16 對 fit 事件回讀，見 `evidence/proxy-training-evidence-colab-v3/summary.json`。均非市場績效或獨立試驗數。

- 最終版私人 Colab `baldr-nested-a2ce3b4507` 已以純合成資料驗證：來源雜湊核對、scikit-learn 1.6.1／LightGBM 4.6.0 下 30 項測試通過，帳本讀回 16 筆 planned、16 筆 fit_succeeded，runtime active 0；顯示餘額 586.59 → 586.59 CU，受計費延遲／精度限制。收據 `evidence/nested-tree-persisted-fit-colab-v3/summary.json`。這只涵蓋本次合成測試，不是市場績效或所有入口均受防護。上次 `transfer_upload_1` 原 stderr 未保留，無法追認根因；現傳輸函式只顯示固定安全錯誤類別而不洩漏原始 stderr，9 項測試與量化防護見 `evidence/colab-transfer-error-category-v1/summary.json`。

- 巢狀 `TreeFitAdapter` 先前可直接呼叫而繞過 `select_and_freeze_outer` 的登錄 callback。現要求 `NestedFitRegistrar` 的同一程序計畫，並在每次真實 HGB／LightGBM 擬合前按鎖重讀隔離帳本核對計畫、模型雜湊與訓練列數；同一計畫只可使用一次，特徵寬度亦須相符。未登錄、帳本計畫消失、模型不符及重複使用均在 fit 前拒絕；呼叫端自行實作的其他模型 callback、偽造／修改程式及所有其他入口不在此防護範圍，登錄本身也不是來源真實性或遠端獨立時間戳。此變更要求直接呼叫 `TreeFitAdapter` 的消費端提供持久 registrar 與 planned event。最終本機 7 passed、1 skipped（無本機 LightGBM）及量化防護見 `evidence/nested-tree-persisted-fit-guard-v4/summary.json`；初版先因既有 H20 合成測試使用非持久 callback 而失敗，修正後通過，失敗收據保留。
- 私人 Colab `baldr-nested-4f3e477dd8` 在加入「單次使用」與特徵寬度檢查之前的版本，使用合成資料完成 30 項測試，實際 HGB／LightGBM 16 次 fit 的 16 對計畫／完成事件已回讀帳本；active 0，顯示餘額 586.59 → 586.59 CU，可能受計費精度／延遲影響。收據 `evidence/nested-tree-persisted-fit-colab-v1/summary.json`。後續最終版 `baldr-nested-3f6045d557` 在程式包上傳階段失敗，未取得遠端測試結果，active 0、顯示餘額不變；失敗原因僅知 `transfer_upload_1`，不得推定具體原因或宣稱最終版已在 Colab 通過，見 `evidence/nested-tree-persisted-fit-colab-v2/summary.json`。兩批均為合成資料，P0 真實市場實驗及其他入口治理未完成。

- `registry_lifecycle_evidence_v1.json` 將原本 184 個無完成回報鍵接上既有收據：其中 112 個計畫所在工作階段，本機 traceback 停在遠端初始化，收據不顯示 worker 啟動；另 30 個鍵屬保有報告的單折合成工作階段，其報告只含 2022 年 10 次擬合。收據與報告不是獨立遠端執行證明，全部無完成回報鍵仍保留未知，未改帳本，亦不能用 184 或規格數當 DSR 獨立試驗數。固定輸入雜湊、實際對帳與 guard 見 `evidence/registry-lifecycle-evidence-v1/summary.json`，10 項相關及負向測試見 `evidence/registry-lifecycle-evidence-tests-v1/summary.json`。

- 舊 `colab_distribution/baldr_arena` 五個已盤點訓練模組的直接函式庫入口亦加入 fail-closed：三種 synthetic workflow、E0/E3、E0 v2、V7 及 routing 的九個含擬合函式均在處理輸入前拒絕，包含會被 GPU fallback 捕捉的 dummy fit。26 項 CLI／直接呼叫／靜態擬合呼叫覆蓋測試與量化 guard 見 `evidence/legacy-library-fit-guard-v1/summary.json`；唯讀候選稽核另有 4 項測試通過，見 `evidence/legacy-library-readonly-v1/summary.json`。此為封鎖舊訓練，不是完成逐次登錄；重新使用須先接妥持久登錄並修改防線。原始碼雜湊改變可能使舊 checkpoint 身分驗證拒絕重用，舊報告未改寫。測試範圍僅限這五個目前模組的靜態 `fit`、`fit_transform`、`partial_fit`、`fit_predict` 與九個直接入口；不涵蓋封存副本、其他專案入口、動態呼叫或刻意更改程式。DSR 獨立試驗數及其他訓練入口仍未完成。

- `colab_distribution/run_arena_experiment.py` 是先前遺漏的舊 CLI 訓練入口。其 11 個可能擬合的 synthetic、E0、V5、V7、routing 與 cadence 模式現在均在資料讀取或輸出建立前 fail-closed，錯誤為 `P0_LEGACY_FIT_BLOCKED`；`e0-candidate-audit` 唯讀模式保留。12 個子程序負向／路由測試、編譯及量化防護見 `evidence/legacy-cli-guard-v2/summary.json`；初次因 Windows 測試解碼錯誤失敗，修正測試後通過，收據 `evidence/legacy-cli-guard-v1/summary.json` 保留。後續五個已盤點舊函式庫也已依上項加防護，歷史封存程式與其他入口仍不在該防護範圍；舊 CLI 訓練／重現須待登錄接線後恢復，舊成果及封存未修改。完整入口盤點和登錄仍未完成。

2026-12-16 工作交付 `output/tasks/p0-ml-research-20261215/registry_audit_v1.json`：以當下帳本 SHA `3a36e8e3f1d1ba4bbbc35ab7f3dcf6f5a13bd8525f7f3b458937330e6ebf4fd4` 核對 1,561 個事件與固定歷史 148／148 筆一致；V27 的 8 個具計畫／完成事件工作階段合計 184 個計畫鍵沒有完成回報，狀態未知，不代表未執行。明示合成事件為 109 個計畫、40 個完成與 1 個其他稽核事件；沒有明示合成標記的事件不得全數推定為市場擬合。DSR 獨立試驗數維持 null，原因為完整候選、依賴性及逐試驗報酬序列尚未確定。產物 SHA `1c9b00d60bae7fc545e449b76bcd24fd14d1f4696118f5175fbfe88924ce380d`，收據與 3 項既有負向測試見 `evidence/registry-audit-delivery-v1/summary.json`。完整入口強制防護與試驗家族依據仍未完成。

2026-12-16 更新：V27 樹模型與多天期 worker 在啟動及每次 fit 前檢查外層重讀帳本後產生的計畫封套。未提供封套或擬合鍵不符會拒絕；程式及 guard 雜湊受固定指紋約束。私人 Colab 無市場資料的合成防呆測試通過，未擬合。封套本身不是遠端可獨立驗證的防偽簽章，故此機制防止一般流程誤用，不能證明刻意手工執行均已登錄。其他歷史入口與中斷後未回收的已擬合紀錄仍待處理。具體收據見 [工作證據](ML_P0_WORKING_EVIDENCE_20261215.md)。

可執行 `python -m scripts.research.audit_p0_registry` 重建固定報告的預期紀錄並驗證全帳本。2026-12-16 的收據 `output/tasks/p0-ml-research-20261215/evidence/registry-audit-pinned-v1/summary.json` 記載 148／148 完整一致、帳本 1,460 筆且無重複鍵。計畫與合成事件分開保留，狀態數量不能直接當獨立試驗數。帳本毀損及缺漏的負向測試見 `evidence/registry-audit-test-v1/summary.json`。

- 以 scripts/research/backfill_trial_registry.py 的 read_pinned、build_records 重讀固定原始報告、輸入 manifest 與 worker 指紋，重建 40 次樹模型及 108 次多天期擬合。隔離 master_trial_registry_v2.jsonl 的 148 筆內容逐筆相等。核對時全帳本 1,460 筆，run_id 與 fit_key 無重複。規格雜湊不等於獨立試驗次數。
- scripts/research/run_v27_trees.py 在啟動前登錄計畫，成功後核對回傳報告登錄完成。scripts/research/run_colab_incremental.py 先記計畫，再登錄回傳擬合。ml_module/research_nested_selection.py 對每次 fit 呼叫計畫及結果 callback。callback 真正持久化由呼叫端實作。
- V27 兩個目前版本 worker 已加入上方所述封套檢查，舊版本及偽造封套仍有繞過風險。colab_distribution/baldr_arena/arena_offline_skeleton.py、e0_e3_experiment_runner.py、e0_v2_experiment_runner.py、e0_e3_v7_experiment_runner.py、w_routing_v7_runner.py 包含直接 fit，現已依上方測試 fail-closed，尚未接上逐次登錄。清單僅覆蓋上述 colab_distribution Python 檔，非全專案完整入口盤點。
- V27 兩個新版 worker 已有未提供封套、缺鍵與雜湊不符的負向測試；其他入口實際防護、全專案入口盤點及 DSR 試驗家族的獨立性依據仍不足。未知完成狀態及合成實驗不可當成已成功的市場擬合。

- 合成 Colab 單折的第二輪保存了原始報告、來源與收據，獨立核驗 40 個計畫與 10 個實際回報擬合，見 `evidence/v27-synthetic-evidence-final-v1/summary.json`；計畫鍵不等同擬合數。第一輪的 log 記錄 10 次合成 fit 的報告雜湊，但預期目錄未保存報告本體，已在原 session 附加 `audit:report_not_persisted`，保留原登錄且不宣稱能獨立重核該報告。兩輪均非市場試驗，也不能用於 DSR 或晉級。

- 對 `ml_module`、`scripts/research`、`colab_distribution` 中 Python 檔搜尋 `.fit(` 與 `.partial_fit(`，除上列 Colab 檔，`ml_module` 還有 allocation_out_of_core_training_service、allocation_v3_linear_release、allocation_training_service、arena_offline_skeleton、bounded_restated_research_consumer、boosted_challengers、historical_training_service、probability_calibration、recommendation_calibration_learning_runner、recommendation_calibration_training、research_nested_trees。這是靜態呼叫位置清單，可能含校準或不同產品流程，也無法搜尋動態呼叫、其他目錄或其他擬合 API。尚未逐一確認是否屬本 P0、可直接執行及帳本接線，不能直接封鎖既有產品服務或以檔案數當試驗數。
