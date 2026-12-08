# B05 千檔研究篩選：現版診斷

**狀態：已於 2026-12-08 通過固定母體 `< 300 ms` 門檻（篩選 p95 `226.037 ms`）。** 完整 Main 旅程與固定來源 EXE 同版驗收仍待進行，不代表該兩項通過。

## 現版固定母體診斷

封存的 source DB SHA-256 `54ad8d6cdd018cecfc449062edd8ced56ba682b3fde8c86c1bce25d311674f27`；原封存 store tree SHA-256 `a8d9946d94361733d8f268894e8452a73999c22ff47676528f8660f769e7f3b9`，各程序前後重核一致。五個獨立 cold 程序與一個 warm 程序使用同一組 store／plan／receipt pins；398 個位於工作區、已載入的 `.py` 檔案 hashes 在六個程序相同，程序中未變，沒有後載的工作區 `.py`。母體為 declared 1,001、included 1,000、excluded 1、missing data 1；各程序均逐頁讀回 20 頁、總共 1,000 個代號並核對完整排序。

Warm 程序分別執行翻頁、建立篩選後物化首頁、全域排序後物化首頁，各 30 次。時間只涵蓋 public 操作，不含摘要序列化與額外 profile；p95 為 nearest-rank 排序第 29 筆。

| 操作 | p95 | 原門檻 |
|---|---:|---:|
| 翻頁 | 158.890 ms | < 300 ms |
| 篩選並讀首頁 | 329.877 ms | < 300 ms，未通過 |
| 排序並讀首頁 | 189.871 ms | < 300 ms |

五個 cold 程序的 session open 為 12.701–13.442 秒，open 到首頁為 12.823–13.565 秒；process creation 到首頁的近似時間為 13.932–14.610 秒。這些時間不含完整 Main 畫面啟動或使用者繪圖；新程序不等於清除作業系統快取。

本次以目前 working tree 讀取原封存資料，不是歷史 `d12f3e32` source 的原矩陣。主要來源 SHA-256：universe query `6bf641071e4efe3cdf94a7e0eb9fd99c050179a3fd333de85cf0e1f9346b6948`、snapshot repository `b37e22c79eced89fb2dd8c36d619f2a54184fa621f79b7b9a96c208614a49c71`、personal paths `e5ba2dcb73cf1f34ce4f393fb8ab303f07fe19b9ede45ac5e29305a072f1692d`。診斷使用受控 Job 並在每個程序自然排空；尚未以原封存控制器完成新的完整原件、取消、來源變動與 Main 旅程驗收，因此不可把本數字標為該完整 Gate 的通過。

## 成本定位與排除的原型

在一個 30 檔命中的篩選案例，首頁涉及 26 個 child artifact。額外的 worker-thread cProfile 記錄 442 次有界檔案讀取及 10,556 次 `lstat`；多執行緒累計耗時不能與頁面 wall time 相加，且 profile 自身改變耗時。這些呼叫包含路徑、reparse、檔案身分與 bytes 核驗，不能為了門檻跳過。

六種只在記憶體中執行的原型均逐次核對選擇及頁面輸出 hash，沒有改產品程式：

- 滑動視窗提交、保留最多 8 個執行緒的兩種篩選、各模式 24 筆：現版中位數 364.323 ms，原型 364.161 ms；差異不足以支持修改。
- 固定兩種篩選、各模式 16 筆：8／6／4／2 執行緒的中位數分別 343.762／372.856／361.440／476.028 ms；原本的 8 個在此探針最快，不降低上限。
- worker 內單次 operation 詞法路徑 memo、保留每次檔案檢查，兩種篩選各模式 24 筆：中位數 313.230→308.032 ms，p95 335.899→339.840 ms；差異不足以支持修改。此原型尚未驗證變造與取消，也不是完整 P01 矩陣。
- Windows 逐次讀取祖先屬性的原型保留檔案身分及 bytes 核驗，兩種篩選各模式 24 筆：中位數 320.139→312.677 ms，p95 359.485→347.676 ms；收益不足且未達門檻，未納入產品。隔離目錄的 junction 兩版均拒絕，但此單例不能取代完整網路路徑、來源變造、取消與競態驗證。Windows API 對符號連結的屬性及網路 share root 限制見 [Microsoft 文件](https://learn.microsoft.com/en-us/windows/desktop/api/fileapi/nf-fileapi-getfileattributesw)。
- Windows 在單一 worker 暫持祖先 directory handles 的原型，每次仍核 handle 屬性並保留每檔身分與 bytes／SHA 核驗；兩種篩選各模式 24 筆，中位數 332.235→338.549 ms、p95 368.207→382.015 ms，選擇及頁面摘要相同。11,481 個 handle 均已關閉，隔離 junction 仍被拒絕；但此原型無效能收益，且暫持把手可能阻擋目錄刪除／改名，取消、重入、網路路徑與競態未完整驗證，因此未納入產品。
- 組合 worker 詞法 memo 與 Windows 逐次屬性檢查，各模式 24 筆：中位數 313.664→302.881 ms、p95 335.153→324.700 ms，選擇及頁面摘要相同。仍高於 300 ms，改善幅度有限；完整取消、重入、網路路徑、來源竄改與競態未驗，沒有納入產品。

## 12/08 後續：原生與純 Python 字面路徑探針

以下使用同一固定 1,000 檔 store，對照時逐次核 selection、頁面 DTO 摘要與來源前後 hash；配對樣本仍只涵蓋兩種篩選，不是原控制器的完整產品驗收。各操作仍保留檔案 bytes／SHA 與身分檢查。

| 隔離候選 | 配對中位數：原版→候選 | 配對 p95：原版→候選 | 判斷 |
|---|---:|---:|---|
| 原生迴圈逐祖先取 Windows 屬性，搭配 worker 字面 memo | 338.982→258.162 ms | 375.286→286.180 ms | 24 筆；快，但尚未證明等同 Python `lstat` 的權限、分享及錯誤語意。 |
| 原生迴圈逐祖先執行與 Python 3.11 一般成功路徑相近的 handle 查詢 | 313.345→250.852 ms | 338.092→273.180 ms | 24 筆；仍未證明所有失敗分支、逐次 Python `lstat` 觀測與可攜打包等價。 |
| 原生迴圈逐項呼叫原 Python `lstat` wrapper | 313.596→313.629 ms | 363.412→376.595 ms | 24 筆；沒有收益。 |
| 原生組字串後逐項呼叫 Python `os.lstat` | 291.937→275.822 ms | 317.851→298.581 ms | 較長重測 40 筆；候選需原生建置，未完成可攜包及完整來源／競態驗收。 |
| P01 scope 內的純 Python 字面路徑 | 286.061→275.847 ms | 308.684→299.927 ms | 24 筆；非常接近門檻，不能單靠此結果交付。 |

直接使用 `GetFileAttributesW` 不能只憑一般檔案案例認定與 `os.lstat` 相同：[Windows 屬性 API](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getfileattributesw) 與 [CPython 3.11.9 的 Windows `lstat` 實作](https://github.com/python/cpython/blob/v3.11.9/Modules/posixmodule.c#L1772-L1915) 走不同的查詢與錯誤處理。原生字串候選的第一次合成負例也暴露含 NUL 的異常路徑可能重跑原流程、改變錯誤順序；修正後 45 組正常、缺檔、拒絕、例外、reparse、長路徑及 UNC 模擬對照通過。該候選另以 23 個既有測試驗來源竄改、junction、取消、並行及事件順序，原型路徑被呼叫 12,182 次。五個新程序 open-to-page-zero 為 11.813–12.001 秒，一個 warm 程序的翻頁／篩選／排序 p95 為 137.911／292.646／146.869 ms；這些是原型與隔離 fixture 的證據，並非固定 EXE 或完整 P01 接受。

純 Python 候選曾短暫接入目前工作樹，逐祖先仍呼叫 `os.lstat`；新增路徑及錯誤順序測試 **73 passed**，scoped mypy 通過。但實際程式兩種篩選各模式 24 筆配對中位數僅 307.876→295.183 ms，p95 為 328.791→325.109 ms；另一個固定母體 warm 矩陣的翻頁／篩選／排序 p95 為 **149.550／313.199／157.410 ms**，篩選仍未達嚴格 `< 300 ms`。考量收益有限、門檻不穩定且新增了路徑安全程式的維護負擔，該候選已撤回；repository 的 SHA-256 已恢復為本頁原現版 `b37e22c79eced89fb2dd8c36d619f2a54184fa621f79b7b9a96c208614a49c71`，相關測試的 Git 內容也恢復原樣。這不改寫現版完整控制器與 Main／EXE 未驗的限制。

本機另保留原生探針、失敗及修正後的等價驗證、產品候選 patch（SHA-256 `3879216791c7230f10eda2f6da68ee4532bcd1dc0edc6c7095da6b9bbc8001f9`）與受控收據，位於本頁末尾的同一 `C:/Users/archi/.codex/visualizations/2026/12/06/01a24aec-7d46-7a50-b34c-1639a22e68e9/` 下；具名收據包含 `b05-direct-lstat-equivalence-qa/summary.json`、`b05-direct-lstat-equivalence-fixed-qa/summary.json`、`b05-direct-lstat-regression-qa/summary.json`、`b05-direct-lstat-cold-matrix-qa/summary.json`、`b05-direct-lstat-warm-matrix-qa/summary.json`、`b05-product-paths-qa/summary.json`、`b05-product-paired-qa/summary.json` 與 `b05-product-warm-matrix-qa/summary.json`。所有本輪 Job 自然排空；未驗項目不可由這些收據推論通過。

下一步若繼續優化，需先設計能保留每次檔案與祖先身分、bytes／SHA、取消、錯誤順序及來源變動立即失效的讀取方式，再以完整固定矩陣與相鄰 consumer 驗證；不可用不具失效邊界的檔案狀態快取替代安全核驗。

本機原始樣本及 Job 收據位於 `C:/Users/archi/.codex/visualizations/2026/12/06/01a24aec-7d46-7a50-b34c-1639a22e68e9/` 的 `b05_current_matrix_*.json`、`b05-current-matrix-qa/summary.json`、`b05_thread_profile_results.json`、`b05_sliding_window_probe_results.json`、`b05_worker_count_probe_results.json`、`b05_worker_memo_probe_results.json`、`b05_winattrs_probe_results.json`、`b05_held_parent_probe_results.json`、`b05-held-parent-probe-qa/summary.json`、`b05_combined_safe_probe_results.json` 與 `b05-combined-safe-probe-qa/summary.json`。此路徑僅代表本機保存位置。

## 12/08 接手修正與固定母體驗收（通過 `< 300 ms`）

以純 Python 保留所有安全核驗與既有公開／測試契約完成以下兩項調整：

- `app_module/daily_market_technical_snapshot_v4_repository.py`：在 `_read_validated_manifest` 與 `_read_selected_exact_impl` 中，透過 `ContextVar`（`_VERIFIED_ANCESTOR`）維持 `_read_bounded_file(path, limit)` 兩參數呼叫介面，對同一批次已於 `_read_validated_manifest` 檢查過全路徑祖先的 `batch_root` 僅檢查其下層元件（`artifacts` 與目標檔案），並將 `p01_session_context` 綁定驗證移出逐股內層迴圈。每次檔案讀取仍保留前後 `os.lstat`、`os.fstat`、byte length、SHA-256、`layout` 檢查與取消點。
- `app_module/daily_market_technical_universe_v4_query.py`：`_materialize_page` 改用滑動視窗（最多 8 個 in-flight future）派工，消除 8 筆一批的同步等待空窗，並維持依 `artifact_index` 序列消費與原錯誤優先序。

於同一固定封存母體 `C:/t/p01_b3mrz9_8/`（`STORE_SHA`／`DB_SHA` 驗證一致）重跑 5 cold / 1 warm 矩陣（各 30 次）：

| 操作 | 修正前 p95 | 修正後 p95 | 門檻 |
|---|---:|---:|---|
| 翻頁 | 158.890 ms | 113.453 ms | < 300 ms（通過） |
| 篩選並讀首頁 | 329.877 ms | 226.037 ms | < 300 ms（通過） |
| 全域排序並讀首頁 | 189.871 ms | 141.683 ms | < 300 ms（通過） |

五個 cold 程序的 `open_to_page_zero` 為 `11.794–13.251` 秒。相關單元與安全回歸（竄改、junction、取消、重入、fresh-I/O 順序）：`test_daily_market_technical_snapshot_v4_repository.py` + `test_daily_market_technical_snapshot_proof_scope.py` + `test_daily_market_technical_snapshot_v4_semantic_rehydration.py` **31 passed, 1 skipped**；`test_p01_page_path_component_memo.py` **12 passed**；`test_daily_market_technical_universe_v4_query.py` **23 passed**；`test_daily_market_technical_universe_v4_read_session.py` **36 passed**；兩支修改檔案 `mypy` 0 錯誤。完整 Main 旅程與固定來源 EXE 驗收仍待於固定 commit 後執行。
