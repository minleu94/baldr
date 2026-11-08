# 資料文件導覽

> 先依任務閱讀本頁，再進入專題文件。即時狀態與操作以 Snapshot、系統架構及操作手冊為準；日期化盤點只代表文件標示的盤點時點。

## 日常更新與排錯

- [每日更新快速指南](HOW_TO_UPDATE_DAILY_DATA.md)：一般每日更新入口。
- [每日資料更新詳細指南](daily_data_update_guide.md)：資料源更新、capture／projection、結果判讀與更新流程。
- [每日更新排錯](../07_guides/APPLICATION_MANUAL.md#12-常見問題)：目前故障排除入口；操作邊界見手冊第 4 節。
- [資料來源與擷取邏輯](DATA_FETCHING_LOGIC.md)：現行資料管線摘要、2026-10-03 日期化邊界紀錄及標明為歷史的 API／操作範例；實際操作與目前行為以操作手冊、每日更新指南及程式碼為準。

## 流程、重建與儲存

- [目前推薦分析與 SQLite 資料保存邊界](../01_architecture/system_architecture.md)：模組、資料來源、時間截止、技術指標重用與 read/write 邊界。

## 來源資格、保留與資產盤點

- [ML 競技場前瞻候選資料收集說明](../ML_ARENA_FORWARD_CAPTURE.md)：分開說明官方 TWSE ODL 固定 20 檔候選來源收集與本機 Fubon 候選收集。兩者皆不產生合格特徵／標籤；ODL 來源授權、實際收件時點、09:05 TRI 開盤值與完整公司行動覆蓋分別記錄，不將候選收據升格為競技場輸入。
- [長歷史 ML 競技場研究候選資料包](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)：記錄 v2 全體原始來源輸入（2,218 個代號、538 萬日線列）、全體 TWSE T86 原件面板、v12 價量／市場／月營收候選矩陣（529 萬樣本列）、每日流動性 Top-150 清單，以及含 T86、權利事件稽核、benchmark 端點與身份候選欄的 Top-150 父包。最新載入候選為 action-resolved v5：453,450 列、10 個核心特徵完整、439,750 筆成熟 gross 主標籤；85 筆 TWSE 分割／面額標籤與 57 筆 TPEx 嚴格純無償配股標籤已重算併入主標籤，3 筆純配股候選缺端點保留 missing。另有 Top-150 BFI82U 市場法人旁表（3,073 日）及全體觀測代號減資標籤候選附件（31 筆）。也保留 v3 安全隔離版、v4 公司行動重算父包、v10 歷史版、17 檔 v9、T86 與原始 BFI82U 資料包供逐版比較。時間切分可用列內 `decision_at`／`label_available_at`；其他整體缺口為 7,763 筆權利對價未知、缺價個股端點、歷史身份母體、日級可成交狀態、淨成本及季報公告欄位。
- [第一份 ML 競技場歷史研究資料包](ML_ARENA_FIRST_RESEARCH_DATASET.md)：記錄本機建立的 17 檔／126 日／2,122 列 Colab 載入候選資料、欄位與 T+21 標籤口徑；保留研究代理資料邊界及現行 runner 尚無 real-research 模式的狀態。
- [Track B 金融資料交付契約](BALDR_TRACK_B_DATA_READINESS_CONTRACT.md)：ML 可用時間／版本／PIT／OOS 與唯讀研究展示邊界；不以工程或排程通過授予金融用途。
- [TWSE／TPEx 月營收全用途授權與資料資格](MONTHLY_REVENUE_FULL_SCOPE_CONTRACT.md)：Owner 已授全部研究用途；來源、單位、歷史修訂／PIT 與下游 Gate 分別驗證。
- [每日來源版本快照與小時可用性契約](DAILY_SOURCE_SNAPSHOT_CONTRACT.md)：新保存來源的成功批次、小時不提前、用途接受與每日品質驗證；實際接線／QA 狀態另看具名收據。
- [基本面來源盤點入口](FUNDAMENTAL_SOURCE_INVENTORY.md)：短導引連到目前狀態、現行架構及來源 QA；Month 5 詳細盤點已封存。
- [外部來源與 MOPS 可行性歷史研究](../09_archive/root_document_archive_20261102/README.md)：2026-09 至 10 月的日期化研究證據；不代表現行資料來源接受或 PIT Gate 通過。
- [備份保留稽核（歷史快照）](../09_archive/BACKUP_RETENTION_AUDIT_2026_07_06_HISTORY.md)：保存 2026-07-06 的來源與容量盤點；現行保留行為看每日更新指南，資產用途／恢復看較新的資產登記。舊路徑保留導引。
- [資料資產用途與恢復登記](STORAGE_ASSET_REGISTER_20261006.md)：以 2026-10-06 盤點為基線，頂部另有 2026-10-09 C 槽封存更新；不是即時容量清單。
- [冷封存引用登記](COLD_ARCHIVE_REFERENCE_REGISTRY.json)：兩批34個歷史根的精確原位置／封存位置；用 `document_control archives --path <repo相對路徑>` 查詢。已登記外部證據與Git來源、內容可讀性分開，不重複報成新發現的未追蹤資料。
- [C 槽歷史 QA 與研究副本冷封存說明](C_DRIVE_QA_COLD_ARCHIVE_20261009.md)：記錄第一批 6 個來源目錄的精確範圍、封存位置、核驗與回滾；不代表正式資料或生產流程變更。
- [C 槽歷史封存第二批清單](C_DRIVE_QA_COLD_ARCHIVE_BATCH2_20261009.md)：記錄第二批 28 個來源目錄的精確範圍、收據與還原方式；終態已依授權完成，細節見下方對照。
- [C 槽歷史 QA 冷封存終態對照（2026-10-09）](../06_qa/C_DRIVE_QA_COLD_ARCHIVE_RECONCILIATION_20261009.md)：兩批共 34 個根、158,712 個檔案；依終態收據與 Junction metadata 對照，未重新計算全量 SHA。容量數字為收據時點快照，不是即時值。
- [歷史測試資料集中清冊](HISTORICAL_TEST_QUARANTINE_20261006.md)：記錄 2026-10-06 提案及當時未執行狀態；不可據此推定資料已搬移。
- [月營收公告日 mapping 範本](templates/monthly_revenue_availability.csv)：欄位範本，不是正式公告日資料。表內 2330／2026-05 列的日期與來源標籤未由本次盤點重新驗證；不得當成正式 mapping 或已匯入資料。正式路徑由資產登記與操作手冊指示。

## 歷史實作摘要

以下一次性摘要與舊版架構指南不作目前操作依據。原文已移至封存區，舊路徑保留導引：

以下六個檔案仍保留在本目錄，供既有連結使用；它們只導向封存原文或目前權威文件，不代表現行操作流程：

- [DATA_FLOW_LOGIC.md](DATA_FLOW_LOGIC.md)：舊 CSV／`ui_app` 資料流程導引，原文見[封存版本](../09_archive/RECOMMENDATION_ANALYSIS_DATA_FLOW_LOGIC_HISTORY.md)。
- [DATA_REBUILD_GUIDE.md](DATA_REBUILD_GUIDE.md)：舊 CSV 全量重建導引，原文見[封存版本](../09_archive/DATA_REBUILD_GUIDE_HISTORY.md)。
- [INDUSTRY_INDEX_UPDATE_SUMMARY.md](INDUSTRY_INDEX_UPDATE_SUMMARY.md)：產業指數更新歷史摘要，原文見[封存版本](../09_archive/INDUSTRY_INDEX_UPDATE_SUMMARY_HISTORY.md)。
- [MERGE_AND_MARKET_INDEX_SUMMARY.md](MERGE_AND_MARKET_INDEX_SUMMARY.md)：合併與大盤指數歷史摘要，原文見[封存版本](../09_archive/MERGE_AND_MARKET_INDEX_SUMMARY_HISTORY.md)。
- [SQLITE_STORAGE_GUIDE.md](SQLITE_STORAGE_GUIDE.md)：SQLite 雙軌相容歷史指南，原文見[封存版本](../09_archive/SQLITE_STORAGE_GUIDE_HISTORY_20260602.md)。
- [TROUBLESHOOTING_DAILY_UPDATE.md](TROUBLESHOOTING_DAILY_UPDATE.md)：每日更新舊版排錯導引，原文見[封存版本](../09_archive/TROUBLESHOOTING_DAILY_UPDATE_HISTORY.md)。

- [產業指數更新摘要（歷史）](../09_archive/INDUSTRY_INDEX_UPDATE_SUMMARY_HISTORY.md)
- [合併與大盤指數摘要（歷史）](../09_archive/MERGE_AND_MARKET_INDEX_SUMMARY_HISTORY.md)
- [SQLite 雙軌相容指南（2026-06 歷史版）](../09_archive/SQLITE_STORAGE_GUIDE_HISTORY_20260602.md)
- [CSV 全量重建指南（歷史版）](../09_archive/DATA_REBUILD_GUIDE_HISTORY.md)
- [舊版推薦分析流程（歷史）](../09_archive/RECOMMENDATION_ANALYSIS_DATA_FLOW_LOGIC_HISTORY.md)：保存舊 CSV／`ui_app` 流程；現況請讀上方系統架構。
- [每日更新故障排除舊指南（歷史）](../09_archive/TROUBLESHOOTING_DAILY_UPDATE_HISTORY.md)：保留舊路徑與命令作為追溯；目前排錯請看操作手冊第 12 節。

現行使用方式請看 [操作手冊](../07_guides/APPLICATION_MANUAL.md) 與上方每日更新指南；現行模組邊界看 [系統架構](../01_architecture/system_architecture.md)。
