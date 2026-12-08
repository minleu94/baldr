# B09 後端接續：同版整合與未完成項

本紀錄彙整 2026-12-08 本次工作樹中已做的有限範圍整合，不取代自然收據、正式來源、完整 Main 或固定 EXE 驗收。先前 B03／B04-A 的同版回歸與 12/07 Quick 發布耗時仍依 [12/05 B09 與後續讀回](B09_BACKEND_INTEGRATION_20261205.md) 判讀。

| 切片 | 交付與量測 | 尚未覆蓋 |
|---|---|---|
| B00／B01 前置基線 | 核原五程序收據及固定快照；現版重跑來源契約 **142 passed、1 skipped**，原 skipped 的 B00 全庫 oracle 另以新隔離副本 **1 passed**，865 列 publication hash 相同。 | 本次新副本只跑一個固定時鐘程序，路徑／磁碟與原五程序不同，不可當作同批效能 A/B 或完整 Main 驗收。 |
| B02 個股報告 | 標準持倉 provider 使用同次投影，隔離 2330／6488 warm 中位數分別 256.0→218.2 ms、233.3→195.1 ms；定向回歸 130 passed。 | 兩者均未達建議的 20% 改善起點；完整 Main、真實私人帳本及固定 EXE 未驗。[QA](B02_STOCK_REPORT_DIAGNOSTIC_20261207.md) |
| B04-B 技術指標 | 加入保守日期快讀／快取與逐股最新日失配守衛；固定 1,934 股三組對照的中位數 280.517→219.418 秒，輸出 hash 一致，讀取增加約 2.51 GB。 | 守衛不核歷史數值或所有更新模式；隔離結果不代表自然 Quick。[QA](B04B_TECHNICAL_INCREMENTAL_20261207.md) |
| B05 千檔研究篩選 | 冗餘祖先 `lstat` 精簡與滑動視窗派工後，固定母體 5 cold / 1 warm 矩陣翻頁／篩選／排序 p95 分別為 **113.453／226.037／141.683 ms**（均嚴格 `< 300 ms`）；單元與安全回歸 102 passed、1 skipped，mypy 0 錯誤。 | 完整 Main 旅程與固定來源 EXE 同版驗證未驗。[QA](B05_TECHNICAL_UNIVERSE_20261207.md) |
| B06 歷史 replay | 一次分組逐股輸入，固定合成情境中位數約改善 42%–44%；定向回歸 119 passed、1 skipped。 | 效能使用合成 scorer；自然推薦與正式來源未驗。[QA](B06_REPLAY_DATA_PREPARATION_20261207.md) |
| B07 Rule／Evidence | Owner 決定只移除 8183，已新增 12/09 生效的 1,931 檔版本；Rule 日曆改為同一次離線觀測，相關回歸 84 passed。完整新名單經合成行情走 producer／consumer／重試成功。 | 12/08 舊名單自然 Rule 仍 blocked；12/09 自然 Rule 與同次 Evidence 未取得。Health／Evidence 現有工作樹隔離回歸 132 passed、1 skipped，不代替自然收據。[QA](B07_OWNER_UNIVERSE_8183_20261208.md) |
| B08 回測 | 修正全空舊 Date 別名失敗，並優化 next-open 逐列讀取；三程序兩股端到端中位數改善約 31%–38%，相鄰回歸 146 passed，含實際回測結果保存與重開。 | 結果限固定隔離資料；完整 Main、固定 EXE、策略績效與正式資料接受未驗。[QA](B08_MA_BACKTEST_DATE_ALIAS_20261207.md) |
| Windows 保存件 | 新增長路徑及既有 extended prefix 相容性；保存／forward reader／legacy 回歸 146 passed、3 skipped，深路徑相鄰回歸 117 passed。 | 三個 symlink 測試因本機權限略過；實際 forward 完整發布及固定 EXE 未驗。[QA](RECOMMENDATION_WINDOWS_LONG_PATH_20261207.md) |

## 本次同程序串接

- 以隔離行情實際計算技術指標，交給內建推薦 scorer；加入 cutoff 之後的列不改變當時決策，產生的 canonical child 可保存、重開並核對 hash。這是合成資料，不是自然 Quick 或推薦驗收。
- 同一程序先讀更新總覽，再開個股報告；隔離新增一筆行情與另一檔持倉交易後，再讀總覽和報告，分別觀察到新日期／列數及新持倉權重，先前報告保持原狀。歷史 cutoff 查詢不帶入目前持倉。新測試首次將目前持倉錯誤地期待出現在歷史 cutoff，原有時間防線正確拒絕；調整測試為當日報告並保留歷史拒絕斷言後，同組相鄰測試 **105 passed**。缺少月營收表的隔離 fixture 仍會保留來源未提供狀態，不視為正式資料品質驗證。
- B04、推薦保存與日期角色等較廣的有限同版回歸為 **167 passed、3 skipped**；新版 extended prefix、Formal 日曆及後續相鄰流程另按各自收據驗證，不能將不同次 Job 說成單一自然執行。

本機原始收據位於 `C:/Users/archi/.codex/visualizations/2026/12/06/01a24aec-7d46-7a50-b34c-1639a22e68e9/` 的 `long-forward-red-b09-qa/technical_replay_persistence.log`、`backend-integrated-qa/summary.json`、`b09-status-report-qa/summary.json` 和 `b09-status-report-green-qa/summary.json`。量化靜態防線與受影響來源的 AST 差異檢查通過，僅涵蓋工具支援的模式，不足以證明所有 PIT 或數值正確。

## B00／B01 收據與現版重跑

核對 B00 原固定時鐘五個 Job 均通過並自然排空；每個 Job 保留四種操作各 31 筆樣本。B01 原收據為 136 passed；目前工作樹重新執行相同測試入口為 142 passed、1 skipped。為補上該 skipped 的全庫 oracle，另將 B00 DB 與來源檔複製到本任務隔離目錄，執行完整 TPEx 測試：865 列 publication SHA-256 仍為 `5cac1e9ff59315ad3637daa3afb153339d1a72a23224a1186198d838476e0ad0`，查詢計畫由 `SCAN` 改為主鍵代碼 `SEARCH`，耗時 4.013 秒、逐列 p95 2.861 ms。原 B00 與隔離副本的 DB 在測試後仍為 SHA-256 `ab29498fef5468f11c929dc97e492eac4707d5f68b43fecb98866f889ed88d4e`。

在該副本再以現版重跑一次 `qa_b00_benchmark.py --samples 30 --freeze-overview`；三個代號各 31 筆的 price-point／section 數與原 `run01` 相同，overview 六個 key 相同，這不是完整 DTO 等價比較。兩邊對應的 30 筆 warm 中位數依序為：2330 `120.672→129.251 ms`、6488 `94.276→106.066 ms`、缺資料 `32.412→43.117 ms`、overview `1111.960→1180.059 ms`。原本在 F 槽、新副本在 C 槽，時間分隔數日，只有一組現版程序且 provider／環境仍有限；此數字只證明命令可執行並揭露本次觀察，不支持跨磁碟效能差異或無回退結論。對照的 31 個來源與 output 檔中 30 個 hash 相同，唯一不同為隔離副本執行時追加的 `application_state/logs/config.log`，非行情或來源原件。

本機收據為前述位置的 `b01-current-contract-qa/summary.json`、`b01-full-oracle-qa/summary.json` 與 `b00-current-repro-qa/summary.json`；保留原 baseline、失敗／略過及原始逐次樣本，未對正式行情或舊 baseline 執行 writer。

一次人工以 `-c core.autocrlf=false` 強制改變 Git 換行判讀後執行 `diff --check`，大量 CRLF 行被誤報為尾隨空白；恢復專案既有 Git 換行設定後，同一具名變更範圍檢查通過。未為了消除該誤報而改寫其他人的檔案或整檔換行。
