# ML P0 實驗登錄核對

本表為工作中核對，不代表 Task 01 已完成。

可執行 `python -m scripts.research.audit_p0_registry` 重建固定報告的預期紀錄並驗證全帳本。2026-12-16 的收據 `output/tasks/p0-ml-research-20261215/evidence/registry-audit-pinned-v1/summary.json` 記載 148／148 完整一致、帳本 1,460 筆且無重複鍵。計畫與合成事件分開保留，狀態數量不能直接當獨立試驗數。帳本毀損及缺漏的負向測試見 `evidence/registry-audit-test-v1/summary.json`。

- 以 scripts/research/backfill_trial_registry.py 的 read_pinned、build_records 重讀固定原始報告、輸入 manifest 與 worker 指紋，重建 40 次樹模型及 108 次多天期擬合。隔離 master_trial_registry_v2.jsonl 的 148 筆內容逐筆相等。核對時全帳本 1,460 筆，run_id 與 fit_key 無重複。規格雜湊不等於獨立試驗次數。
- scripts/research/run_v27_trees.py 在啟動前登錄計畫，成功後核對回傳報告登錄完成。scripts/research/run_colab_incremental.py 先記計畫，再登錄回傳擬合。ml_module/research_nested_selection.py 對每次 fit 呼叫計畫及結果 callback。callback 真正持久化由呼叫端實作。
- colab_distribution/v27_tree_worker.py、v27_horizons.py 包含直接 fit，單獨執行時可繞過外層登錄。colab_distribution/baldr_arena/arena_offline_skeleton.py、e0_e3_experiment_runner.py、e0_v2_experiment_runner.py、e0_e3_v7_experiment_runner.py、w_routing_v7_runner.py 亦包含直接 fit，尚未證明均受登錄器保護。這些入口先視為歷史重現用途，不作新研究執行入口。清單僅覆蓋上述 colab_distribution Python 檔，非全專案完整入口盤點。
- 尚缺入口實際強制防護、拒絕未登錄的負向測試、全專案入口盤點及 DSR 試驗家族的獨立性依據。未知完成狀態及合成實驗不可當成已成功的市場擬合。

- 對 `ml_module`、`scripts/research`、`colab_distribution` 中 Python 檔搜尋 `.fit(` 與 `.partial_fit(`，除上列 Colab 檔，`ml_module` 還有 allocation_out_of_core_training_service、allocation_v3_linear_release、allocation_training_service、arena_offline_skeleton、bounded_restated_research_consumer、boosted_challengers、historical_training_service、probability_calibration、recommendation_calibration_learning_runner、recommendation_calibration_training、research_nested_trees。這是靜態呼叫位置清單，可能含校準或不同產品流程，也無法搜尋動態呼叫、其他目錄或其他擬合 API。尚未逐一確認是否屬本 P0、可直接執行及帳本接線，不能直接封鎖既有產品服務或以檔案數當試驗數。
