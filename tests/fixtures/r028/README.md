# R028 歷史來源測試 fixture

`r028_pinned_sources_d77ba23fd.zip` 只供隔離測試 R028 舊版 gate 對缺少執行證據的判定；不作為現行產品原始碼或新一次實驗來源。

九個成員均取自本 repository 的 Git commit `d77ba23fd` 原始 blob，逐件核對 `scripts/experiments/r028/logical_time_gate.py` 的固定 SHA-256 後封存。測試會把具名成員複製到獨立暫存目錄，再由原 gate 重新驗證 bytes、manifest 及 method AST；任何 pin 漂移都應失敗。正式 gate 不使用此 fixture，仍對當前來源維持原來的 fail-closed 檢查。
