# 信用快照與 A0 來源恢復檢查（2026-12-16）

12/16 台北 18:35 信用前瞻快照的 Windows Task 確實啟動，最後結果為 1。當次原始目錄只有 TWSE 11680 回應，沒有完整 daily snapshot；`pythonw` 原入口沒有保存例外內容，因此不能斷言當時第二個來源的確切錯誤。既有 12/15 snapshot 的 TWSE 日期未驗證，兩個 TPEx 來源日期為 12/14；不得補成 12/16 的前瞻觀測。

信用收集器現在只對 timeout、連線重設及相同的明確 Windows transport 錯誤最多嘗試三次，間隔 2／4 秒。HTTP 錯誤、無效 JSON 與資料格式失敗不重試；最終來源錯誤以 create-only 寫入 `credit_sbl/failures/`，成功收據記錄嘗試次數與錯誤，並使用成功回應完成時鐘。不得以擷取日期推定原始資料日期，仍維持 candidate-only、非正式 PIT。收集器與既有研究讀取器合成隔離測試 28 passed，包含單來源重試、失敗耗盡、HTTP 拒絕、無效回應、失敗收據、完成時間及可得時刻前拒用；量化靜態防線通過。尚須以後續自然排程同次收據驗證；未手動補寫正式快照。

A0 12/16 21:45 的 `NEEDS_REVIEW` 收據原始 SHA-256 為 `a88a86614476e9bdcb38f8e52c55830dba0c94228db442499d71d7222153959e`，來源為 TPEx 公司行動連線重設。12/17 台北盤前既有決策觸發為 07:50、08:02、08:14，witness 為 08:05、08:20；應以各次同一決策與 witness 實際收據判斷，Task exit 0 不等於有效鎖單。唯讀探測目前 TPEx 公司行動與信用 OpenAPI 均回 HTTP 200，但不證明盤前可用或歷史來源完整。

經使用者同意，已在 Task 為 Ready 時核對原始程式 SHA-256 `256f87fd80214bab2a84a8a8a5d4229d9b8b0196ebe4afb771838933a12ee0e4` 後，以原子替換套用獨立 A0 候選；新版本為 `41924fd8bf58d86dc514cf5f00f61916136e282f288bd0c0737909f91ccec33c`。原檔備份為 `output/tasks/ml-arena-a0-phase3-20261130/a0_sources.pre-retry-20261216-256f87fd.bak`，不啟動 producer、不更改 Task 時間。候選只對 TPEx 公司行動的連線重設／逾時補試，維持精確 URL、HTTP 200、來源日期、完整性及雜湊核驗。5 項合成測試包括成功後重試、耗盡、拒絕不重試與完整來源保管接線。此結果不等於實際排程成功，須另驗自然重試結果。

由於實際執行檔位於 Git 忽略的任務目錄，差異另存為 [可重播的 patch](A0_TPEX_TRANSPORT_RETRY_20261216.patch)；已對安裝版本執行 reverse apply check，證明差異與目前檔案相符。套用前仍須重新核對基準雜湊及工作狀態。

已建立裝置專用單次 heartbeat，在台北 12/17 08:22 唯讀檢查同次決策與 witness；不得以 Task exit 0 或 `ALREADY_PUBLISHED` 推定新決策成功。
