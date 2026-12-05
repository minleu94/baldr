# B09 後端同版整合結案（2026-12-05）

本輪以未提交的整合工作樹驗證，基準提交為 `bac8ccde459cc8eae1a872edaacd5adf5c5ca5f3`；這不是整合後 commit。Git blob SHA-1 前 → 後：`app_module/update_service.py` 為 `d1ecda0ff232ad79dbde96953fe9868cd326e2c8` → `9331ffb8da569c2cde1622e7f283e8706cbdcb98`，`data_module/tpex_daily_price_publication.py` 為 `45e354efbbd1ccc38cd3391d88941367686fb55f` → `66eb07c1e8d0edd151d75937b17e45b9ff1ba43f`。前者對應 B03，後者對應 B04-A。

B00 全庫 SQLite 快照重核 SHA-256 前後均為 `ab29498fef5468f11c929dc97e492eac4707d5f68b43fecb98866f889ed88d4e`。固定 12/04 原來源與 written_at，TPEx 865 列 publication body SHA-256 前後均為 `5cac1e9ff59315ad3637daa3afb153339d1a72a23224a1186198d838476e0ad0`；19,728 列 merged frame、位元組及結果均依整合測試核對。

## 各卡交付

| 卡／owner | 修改位置與行為比對 | 耗時、門檻與限制 | 回退點 |
|---|---|---|---|
| B00／root | [基線](B00_BACKEND_BASELINE_20261204.md)，隔離快照與原始來源 | 原 TPEx publisher 1,026.383 秒；自然 Quick 與隔離重放不可直接相減。固定快照、OS 快取與 provider 限制見原件。 | 基線與原始收據保留，不需回退產品程式。 |
| B01／root | [契約交接](../01_architecture/B01_BACKEND_CONTRACT_HANDOFF.md)，保留 source／row identity、狀態讀取與大檔 owner | 先前契約測試 136 passed；整合版再核 B04-A／B03。舊驗收資料含兩次命令引號錯誤失敗，並未抹除；本次不宣稱重跑該兩次命令。 | 文件交接，無產品程式回退。 |
| B04-A／root | `tpex_daily_price_publication.py` 增加代號等值條件及耗時 log；保留 CAST、日期正規化、逐列唯讀及身分核對 | 同版重放 2.446 秒、每列 p95 1.441 ms，均低於 60 秒／50 ms；計畫由 SCAN 改 SEARCH。此為單次隔離測試；自然 Quick 待核。 | 獨立撤回該模組的 B04-A 差異及其定向測試，不動 B03。 |
| B03／root | `update_service.py` 的六組 SQLite reader 單一維護點，兩入口保留公開行為與替換接點 | 原同日交錯 20 筆前後中位數 1,295.30 → 1,264.29 ms，SQL 24 次／SELECT 7 次與結果摘要相同；B09 固定時鐘 30 次重訪中位數 995.98 ms，非同批配對、不可推算改善率。結構卡門檻為等價及無可辨識回退。 | 獨立撤回 B03 方法與 caller 差異及其定向測試，不動 B04-A。 |
| B04-B／root | 不修改產品程式；沿 `UpdateService` 入口拆量 120+60 增量路徑 | 277.374 秒中，逐股最新日讀取 55.192 秒、逐股合併保存 194.604 秒，合計約 250 秒；後者含寫檔 96.152 秒，內部分項不可重複加總。行情查詢 2.308 秒、指標 8.777 秒。未證明單一修改達 ≥20% 且超過波動，故沒有 after 或等價 A/B。 | 無產品程式回退；下一輪先固定輸入並重複拆量 CSV 讀取、合併與寫出。 |
| B09／root | 同一工作樹的定向測試、快照重放、固定時鐘及文件結案 | 僅覆蓋下列測試與隔離輸入；不代表完整產品、自然排程或使用者 UAT。 | 本紀錄與計畫、索引為文件差異，可獨立撤回。 |

B04-B 的行情是 B00 DB 副本，但逐股 CSV 由後來的正式檔案唯讀複製後在隔離副本裁切，並非 B00 當日封存；單次量測與 100 檔日期解析小樣本都不能證明跨日收益。外層排程收據耗時未量。下一輪如選此候選，須以固定行情、交易日及 CSV 前置狀態多次配對，並核對日期、數值、缺值、失敗、取消、重試、冪等、單一 writer 和資源門檻。

## 同版驗證與未驗項目

以 `scripts/run_bounded_qa.py` 序列執行：所有本輪修改／新增的九個 Python 檔 `py_compile`；B04-A **37 passed**（含 B00 全庫 oracle）；B03 **261 passed**（含 scheduled runner 與 Qt update workbench）；B04-B **74 passed**；Update Tab validator **24 passed／0 failed／4 skipped**；全專案 mypy **1,215 檔通過**；本輪六份變動文件的 `document_control check` 通過。原始收據在本機 `output/tasks/b09-backend-integration-20261205/evidence/`，不隨 Git 提交。

**待下一次自然 Quick 收據核對**：以同次來源收據與新增 publisher 耗時 log 判讀排程餘裕、來源資格與終態。沒有觸發正式 scheduler、沒有以隔離測試代稱自然成功；不宣稱完整 GUI／Owner UAT。外層推薦、Paper、Evidence 的自然狀態仍依其各自收據判讀。

## 大檔及量測工具

`UpdateService` 的六組狀態來源已收斂到一個維護點，公開入口仍協調更新與既有 job；沒有證據支持僅因行數再拆。TPEx 的來源身分核驗與 SQLite 逐列證據屬同一發布責任，保留原 owner。Formal producer 的來源時鐘、發布與重試，及推薦 evaluate 的 policy、排序與 replay 互相牽動；尚缺獨立切片及等價基線，保留原檔，詳 [B01 盤點](../01_architecture/B01_BACKEND_CONTRACT_HANDOFF.md)。

五支 `scripts/qa_b00_*.py` 支援基線、隔離快照與證據重放，且 B00 文件引用它們；建議保留為可審查的 QA 原始碼，而非提交 `output/` 的大型 DB、來源原件與逐筆日誌。提交前應個別審閱來源／目的地參數與隔離要求：`qa_b00_publication_replay.py` 固定依賴 12/04 的 Quick 收據並檢查 run ID，最新 receipt 已變時必須提供固定原件，不能誤用動態 latest。若不願維護這些工具，需先修正文檔引用並另議移出或精確排除；本輪不移動、不忽略、不刪除。
