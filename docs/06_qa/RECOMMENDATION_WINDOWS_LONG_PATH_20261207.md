# 推薦保存件：Windows 長路徑範圍與限制

本輪在隔離合成資料中重現：一般短路徑可發布並讀回，較深目錄的 canonical execution artifact 在建立暫存檔時因 Windows 路徑長度失敗。新增兩個不同深度的真實保存／讀回測試，修正前皆失敗。

`ResultArtifactStore`、排程來源存在檢查、共用 Windows no-follow reader 及 forward canonical artifact reader 現在只在 Windows 內部檔案 I/O 使用 extended-length 拼法，外部回傳的 artifact 名稱與路徑身分不變。長路徑含模糊 Win32 名稱或 alternate data stream 時拒絕；發布仍維持 create-only、內容／身分核對和持有 no-follow root handle。隔離測試驗證 Unicode／空格深目錄、保存／讀回／列舉、同內容重試、不同內容衝突拒絕、no-follow 與 forward 來源 bytes／hash 讀回。

最新保存、forward consumer、legacy query 與校準來源測試合計 **146 passed、3 skipped**；三個符號連結案例因本機缺少建立權限略過。另用實際 Windows junction 驗證一般路徑檢查及模擬路徑檢查未察覺時的 no-follow root handle 拒絕。

較深 pytest 暫存路徑的推薦排程與 Paper 匯出相鄰回歸由 **106 passed／11 failed** 改為 **117 passed**；更早的 91 passed／13 failed／13 errors 與中間失敗均保留。排程測試中的 forward producer 為測試替身，實際 forward consumer 本次只驗來源 artifact 長路徑讀回，尚未驗完整 forward 發布。此結果不代表所有 Windows 位置、正式資料或固定 EXE 已驗收。

另補測呼叫者原先已使用 Windows extended-length prefix 的路徑：兩個深度修正前均失敗，修正後均通過，涵蓋 no-follow、forward 讀回及排程來源存在檢查，並保留呼叫者原本的路徑身分。最後重跑保存／forward／legacy／校準 **146 passed、3 skipped**、深路徑相鄰測試 **117 passed**，四個來源檔 mypy 無錯；符號連結略過原因與上述相同。

本機收據位於 `C:/Users/archi/.codex/visualizations/2026/12/06/01a24aec-7d46-7a50-b34c-1639a22e68e9/` 的 `artifact-long-red-qa/summary.json`、`artifact-full-qa/summary.json`、`long-forward-red-b09-qa/summary.json`、`long-forward-green-qa/summary.json`、`long-prefix-red-qa/summary.json`、`long-prefix-green-qa/summary.json`、`long-prefix-full2-qa/summary.json`、`r012-junction-final-qa/summary.json` 和 `b04b-finalv3-qa/adjacent_saved.log`；路徑僅代表本機保存位置。
