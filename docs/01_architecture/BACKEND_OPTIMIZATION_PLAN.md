# baldr 後端效能與模組分工任務計畫

**目前進度（2026-12-05）**：B00／B01 已完成基線與契約交接；B04-A、B03 已實作，B04-B 完成拆量並保留原程式。B09 已在同一未提交工作樹完成指定整合測試及隔離重放，詳見 [B09 結案](../06_qa/B09_BACKEND_INTEGRATION_20261205.md)。下一次自然 Quick 的同次來源收據與 publisher 耗時仍待核對，不能用隔離結果替代。B02 等其他卡仍是候選；下一輪優先釐清 B04-B 逐股 CSV 的讀取、合併與寫出，先固定輸入並多次量測，再決定單一切片。每輪只選有實際成本或明確維護問題的責任邊界。

規劃基準為 2026-12-04 的本機 `dev` 提交 `bcb319a8f`。B00／B01 基於其後的 `bac8ccde4`，兩者只差 `.gitignore` 與 `git_exclusions.md`，產品程式相同。以下行數按 `bcb319a8f` 實體行計算。歷史耗時標明各自的版本與場景，現版耗時由 B00 補齊。工程主線依舊是每日 Advice、Evidence 與資料接受，後端工作承接已收尾的安全重構，只做支援這些流程或日常研究的維護切片。[六個月工程路線圖](../00_core/ROADMAP_6M_ENGINEERING.md) · [產品路線圖](../00_core/PRODUCT_ROADMAP_POST_REFACTOR.md) · [R031 收尾紀錄](../06_qa/R031_FINAL_REFACTOR_CLOSEOUT_20260925.md)

## 派工依據（B00 後）

下表數字取自 [B00 基線](../06_qa/B00_BACKEND_BASELINE_20261204.md)，只代表其具名快照與單一自然 run，不能推論為跨日分布。

| 目前可核對的事實 | 對派工的影響 |
|---|---|
| 12/04 Quick 於台北 20:20–20:46 執行，約 26 分鐘。推薦 21:10 啟動，且要求同次 Quick bundle 已完成；研究盤後截止為 21:00。全庫隔離重放中，TPEx 證據發布 865 列耗時 1,026.383 秒，TWSE 1,098 列只要 1.475 秒。`_read_sqlite_row` 的日期與代號條件都包了函式，`EXPLAIN QUERY PLAN` 為 `SCAN daily_prices`，抽樣每列 1.09–1.49 秒。[TPEx publication](../../data_module/tpex_daily_price_publication.py) · [排程紀錄](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md) | 這是每日主鏈最大的單項成本，排程餘裕約 14–24 分鐘，先開 B04-A。自然 run 沒有各 publisher 的獨立計時，自然 run 與隔離重放的秒數不能直接相減。 |
| `StockResearchReportReadService.read_report` 協調價格、技術、基本面、籌碼、保存來源與持倉。Qt 首讀傳 190 筆，服務預設價格上限 4,000。B00 全庫快照重訪：2330 中位數約 111–121 ms，6488 約 89–94 ms，缺資料代號約 32 ms。量測未含 Qt 繪圖，也未注入 Main 的 Portfolio、ML 等 providers。[服務](../../app_module/stock_research_report_service.py) · [既有 bench](../../scripts/bench_stock_research.py) | 目前不是瓶頸。B02 須先補 Main providers 與 Qt 繪圖分項再決定是否開卡。首讀、完整歷史與保存後重開各有獨立契約。單股小庫不能用來決定正式 DB 的索引。 |
| `UpdateService` 有 6,188 行。輕量 overview 與完整 status 的 SQLite 分支各自列出相同六組資料，但 CSV fallback 與 DTO 語意不同。全庫 overview 中位數約 1.1 秒，在 Qt 背景 worker 執行，Quick 每輪呼叫一次。[更新入口](../../app_module/update_service.py) · [狀態組裝](../../app_module/update_service_status_support.py) | 同一組來源要在兩處同步維護，B03 以結構卡處理。1.1 秒對使用者的影響要先確認呼叫頻率，再決定是否另開 SQL 效能卡。同一段程式出現在兩個入口，不代表單次操作執行了兩遍。 |
| 12/04 技術指標 step 耗時 6 分 42 秒，其中 SQLite 發布約 12 秒（235,569 列）。八月的 CSV probe 為計算四檔掃過 522 萬列，光讀取約 8.30 秒，計算約 27 毫秒。現版 SQLite 增量預設取 120 日加 60 日暖機。[指標 job](../../app_module/technical_indicator_job.py) · [舊量測](../06_qa/DATA_UPDATE_PERFORMANCE_BASELINE_2026_08_28.md) · [現行讀寫契約](current/data_storage_runtime.md) | B04-B 拆量查價、計算、CSV 與 SQLite。八月資料只能指出該記哪些計數，不能用來宣稱今天仍是同一瓶頸。 |
| P01 固定 1,000 檔合成母體曾比較兩個候選。四個 overlay 的篩選 p95 為 525.96 ms；後來的 component tuple 候選為 1,074.36 ms，排序也超過 300 ms 門檻。現版未重新量測。[固定矩陣與原始樣本核對](../06_qa/BALDR_P01_PATH_RENDER_DESIGN_ROOT_REVIEW_20261009.md) | 保留為效能回歸案例。先核對既存 profile 和來源版本，再對現版提出可驗證的修改。新版自訂篩選器有自己的 SQL 入口，兩者分開量。 |
| 12/04 推薦收據 passed、4 檔，Evidence 綁同一 result ID，但 exit 2、position health transition blocked。Paper producer passed，但 Evidence 讀到的來源 policy 為 blocked，event_write_status 為 pending。[專案快照](../00_core/PROJECT_SNAPSHOT.md) | 每日鏈先分「慢、缺件、正確拒絕」三種結果，缺件先走既有維運路線。用舊來源補值、降低驗證或把重放當成自然成功，都會把效能數字做錯。 |

## 資料與程式各由誰負責

沿用現行模組化單體。派工時先找到現有實作與 caller，再決定落點。一個檔案可以很大，只要它仍回答同一個領域問題、受同一組契約保護。拆分的理由應能寫成具體例子，例如「新增資料狀態來源要改兩個入口」或「修改基本面 SQL 會連帶碰觸報告保存來源路由」。單純把長方法搬到另一個巨大 mixin，無法解決這兩種問題。[目前系統架構](system_architecture.md) · [目標架構的 owner 與依賴方向](target_architecture_2026_09_22/FINAL_TARGET_ARCHITECTURE.md)

| 資產或工作 | 現有責任與後續放置原則 | 複核問題 |
|---|---|---|
| 原始行情、CSV、官方回應與修訂 | `TWStockConfig` 定位根目錄，來源 adapter 擷取及解碼。保留市場、原件、版本與觀測時間；一般市場讀取依既有 SQLite-first／明示 fallback。 | 能否從該列追到同一來源版本？缺件與修訂是否仍有各自的狀態？ |
| SQLite 查詢、同步與讀取投影 | 先找該功能的具名 reader／repository。現有 `app_module/sqlite_read_only.py` 提供唯讀連線；`data_module/db_manager.py` 初始化時會建 schema。寫入走原 writer 的交易、冪等與恢復流程。 | 查詢開啟缺失 DB 會發生什麼？同主鍵重試、來源修訂、WAL 變更、取消後看到哪個版本？ |
| 技術指標、決策與資產計算 | `analysis_module` 擁有公式與暖機；`decision_module` 擁有篩選／排名；`backtest_module` 擁有撮合與成本；`portfolio_module` 擁有持倉／帳本領域計算；`financial_module` 提供數值基礎。 | 同一輸入的排名、理由、交易、整數單位或 Decimal 值是否完全相同？ |
| 用例、DTO 與已保存結果 | `app_module` 組合來源、時鐘與政策。推薦沿 execute／save／persistence／queries，保存結果以同一次 execution 及其原件讀回。個股報告、Paper、Registry 各用原有保存端與版本 decoder。 | 目前資料修訂後，舊報告／舊 run 重開是否仍呈現當時的內容？ |
| 排程、研究與畫面 | CLI／runtime 負責啟動、取消、重試與收據；Qt 透過 application 使用結果。ML 的 prepared input、模型版本、研究用途與 formal 資格各沿原契約。 | 讀取狀態是否觸發 writer？逾期、未具資格或未完成的任務是否仍如實回報？ |

每張實作卡只需為**實際碰到的資料**填一列交接紀錄，欄位為「來源與粒度、主鍵、來源／版本、可得日或台北時間、決策截止、品質與 NULL 語意、唯一 writer、現有 readers、保存與失效方式」。例如日價以市場來源、股票與交易日核對，月營收還要綁市場、公司、期別及公告／修訂版本，不能拿月末當作可得日。正式 DB、raw、可重建投影、已封存證據及本機 QA 各自維持原保存位置。索引、資料搬移、回補與 schema migration 如確有必要，另列精確範圍、備份、復原演練與授權。[資料與保存分冊](current/data_storage_runtime.md) · [每日來源快照契約](../03_data/DAILY_SOURCE_SNAPSHOT_CONTRACT.md)

以個股報告為例，檔案邊界可以直接從一次使用流程判斷：

| 使用流程 | 第一個要看的檔案 | 修改時要守住的責任 |
|---|---|---|
| 取得指定股票與截止日的資料 | [報告服務](../../app_module/stock_research_report_service.py)、[provider adapters](../../app_module/stock_research_report_provider_adapters.py) | 服務決定本次報告使用的 context 與 cutoff。個別資料查詢可依 section 漸進抽離，仍須回傳同一批來源說明。 |
| 將結果交給畫面 | [報告 DTO](../../app_module/stock_research_report_dtos.py) | 欄位、單位、缺值與來源狀態有唯一表示。讀取資料庫的責任留給 reader。 |
| 保存判斷並在日後重開 | [保存服務](../../app_module/stock_research_report_notes.py)、[snapshot codec](../../app_module/stock_research_report_snapshot_codec.py) | 保存端負責 Journal 與版本引用，codec 負責原投影的編解碼。即時查詢提速後，以新程序驗證舊報告仍可只靠原件重開。 |

## 開任務的順序

| 卡 | 優先與先決條件 | 一張卡的交付 |
|---|---|---|
| B00 現版基線 | 已交付（12/04），待驗收；Testing / QA 主責 | 可重現的工作負載、原始量測、已知缺件、第一名候選與理由 |
| B01 資料契約與責任盤點 | 已交付（12/05），待驗收；Tech Lead 主責、Data Audit 核資料 | 優先路徑的 caller／owner／資料表、相容性樣本、可寫檔案及驗收門檻 |
| B02 個股報告 | B00、B01；補 Main providers 後重排 | 一段已量出的讀取改善，或一次有理由的 reader 拆分 |
| B03 更新狀態 | B00、B01；結構卡，可與 B04-A 並行 | 六組 SQLite 狀態來源只有一處需要維護，兩種公開入口保持原語意 |
| B04-A TPEx 逐列證據讀回 | B00、B01；**目前第一個實作** | 讀回查詢可走索引的單一差異、publication 逐 byte 等價、同快照前後耗時 |
| B04-B 技術指標 | B00、B01；B04-A 之後 | 一種更新模式的一個昂貴階段，以及隔離發布的等價證據 |
| B05 千檔研究篩選 | B00、B01；固定來源與既存量測可追溯 | 一個候選版本的完整篩選、翻頁及排序矩陣 |
| B06 每日推薦或 replay | B00、B01；正常入口成本已定位 | 一個重複讀取或轉換的修正，及線上／歷史決策相容性證據 |
| B07 Paper、Formal 與 Evidence | B00、B01；先確認現行阻塞和 owner | 一段來源投影或唯讀收據核驗的責任界線；自然結果另記 |
| B08 回測或持倉 | B00、B01；正常研究流程有可重現延遲 | 一條已確認的回測載入或帳本投影改善 |
| B09 整合與結案 | 所有本輪**選中**的卡已交付或有具體延期理由 | 同版端到端驗證、前後對照、保留的大檔與下一輪排序 |

B02–B08 是可選切片，無須全開。B03 與 B04-B 都可能碰 `update_service.py`，B06 與 B07 都可能碰推薦輸出或排程契約，兩組內預設依序整合。B04-A 只寫 `data_module/tpex_daily_price_publication.py` 與其定向測試，可與 B03 並行；若 B04-A 需要改 `update_service.py`，須先由 root 重新指派 owner。不同 agent 可先讀不同路徑；寫入前由 root 指派唯一檔案 owner。共用 reader、composition、fixture 或文件若重疊，先合一張、重建另一張基準再繼續。重型 Python 驗證由 root 在同工作區序列執行。

## 任務卡

### B00　建立現版效能基線

- **狀態。** 基線已交付；B09 在同一全庫快照重核 SHA 與固定時鐘工作負載，結果見 [B09 結案](../06_qa/B09_BACKEND_INTEGRATION_20261205.md)。自然排程仍須另核，舊驗收過程中的失敗紀錄保留。
- **先量兩條。** 用固定時鐘與隔離資料，從正常 `read_report` 和 `UpdateService.check_data_overview` 量首次與重訪。個股樣本至少含有足夠歷史的上市股、上櫃股及資料缺漏股。先核對 bench 的來源根、表與索引分布、provider 和目前呼叫參數；資料準備、後端讀取與 Qt 繪圖分開計時。[個股既有 bench](../../scripts/bench_stock_research.py)
- **找每日主鏈的限制。** 唯讀比對同 run 的 Quick、技術指標、推薦、Paper 與 Evidence 收據，記錄階段耗時、可用窗口、等待來源、終態和缺件。證據不足就標 unknown。另列 P01、回測／持倉、ML shadow、儲存／Runtime 的實際使用頻率或可用代理指標，先查既有資料，有明顯成本才加情境。
- **交付。** 每個情境記錄公開入口、參數、HEAD、資料與環境指紋、樣本分母、原始樣本位置，以及能回答「慢在 SQL、讀檔、轉換、計算或保存的哪一段」的分項。用每次等待 × 每日次數、排程剩餘時間及錯改影響選第一名；沒有頻率資料就明列假設。允許調整既有量測程式以支援隔離輸入，此卡產品程式寫入範圍為空。

### B01　固定資料契約與拆檔邊界

- **狀態。** 契約交接已交付；B09 以同版 B04-A／B03 定向測試重核主要接點，收據與限制見 [B09 結案](../06_qa/B09_BACKEND_INTEGRATION_20261205.md)。B01 的 821.106 秒僅是下限，B04-A 仍以 60 秒及每列 p95 50 ms 為主門檻。
- **範圍。** 先替 B00 的第一名及 B03 畫出「UI／CLI → 公開服務 → reader／job → 資料或保存端」，補上舊版 caller、匯入別名、fixture 與測試替身。其餘路徑先列候選 owner，選入實作時再深入。Graphify 用於找 caller，最後用現版程式與指定測試核實。
- **交付。** 每條入選路徑留下前述資料紀錄、輸出範例、失敗／取消範例、最小寫入清單、同檔衝突及回退點。將大檔判成「保留」「可抽離一項職責」「先補基線」。例如 `formal_daily_input_producer.py` 有 7,226 行且含 preflight、來源核對與發布重試；`decision_module/recommendation/evaluate.py` 有 4,860 行且承載決策階段與型別。逐一回答哪兩種改動會互相牽動，再決定是否拆。[Formal producer](../../data_module/formal_daily_input_producer.py) · [推薦評估](../../decision_module/recommendation/evaluate.py)
- **驗收。** 下一位 agent 能由卡片直接指出哪個既有模組接收該職責、誰仍擁有公開入口、用哪份輸出證明行為等價。單純整理歸屬的卡，驗收看單一維護點、依賴方向、caller 相容與效能無回退。

### B02　個股報告的一段讀取

- **目前狀態。** B00 顯示報告重訪約 90–120 ms，暫不開卡。重開條件：補上 Main providers 與 Qt 繪圖分項後，首讀或重訪仍有可重現的等候問題。
- **入口與範圍。** 從 `StockResearchReportReadService.read_report` 計各 section 的 SQL 次數、列數及投影耗時。比較 Qt 首讀 190 筆、完整歷史、指定日期及保存後重開。以 B00 最昂貴的一段為限，例如價格／技術或基本面其中之一。需要拆檔才將具名查詢或純投影移交既有相關 adapter 或單一新檔；報告服務仍擁有 context、cutoff、取消與 section 組裝。
- **驗收。** 逐 section 比對 DTO、順序、缺值、來源版本、錯誤與限制。跨截止日修訂、缺表、取消、新程序重開原件各跑一次。190 筆的速度只用於首讀比較。現版 `include_current_ownership=False` 在持股讀取段控制 current TDCC 分支，相關測試須另外核對法人與信用的原有語意。以 [服務回歸](../../tests/test_stock_research_report_service.py)、[provider 契約](../../tests/test_stock_research_report_provider_contracts.py) 及[保存格式](../../tests/test_stock_research_report_snapshot_codec.py) 為起點。

### B03　更新頁的狀態讀取

- **交付狀態。** 已抽出單一六組 reader 來源，保留兩個入口與可替換接點；同版測試及固定時鐘結果見 B09。
- **定位。** 結構卡，目的是讓六組來源只剩一處維護。驗收看單一維護點、輸出等價與無可辨識回退，不另設效能改善門檻。overview 約 1.1 秒在背景 worker 執行，是否另開 SQL 效能卡，依呼叫頻率決定。
- **入口與範圍。** 從 `check_data_overview` 與 `check_data_status` 的 SQLite 成功分支抽出共同的六組來源讀取；先沿用既有 status support 與 freshness 組裝，保留公開 dict／DTO。CSV fallback、使用者明示的全庫 OHLC 檢查與更新 writer 有獨立責任。以實測決定是否需要下一張 SQL 效能卡。[現有實作](../../app_module/update_service.py)
- **驗收。** 用正常 DB、缺 DB、缺表、過期 receipt 及 CSV fallback 比對兩種公開入口。核對各自的 overview 標記、來源、count、錯誤與 freshness，確認查狀態不建表、不啟動排程。交付兩個 caller 都使用同一來源清單的證據，以及前後 SQL 數與耗時。[狀態測試](../../tests/test_update_service_status.py) · [狀態投影](../../tests/test_update_service_status_support.py) · [匯入契約](../../tests/test_update_service_import_contract.py)

### B04-A　TPEx 日價逐列證據讀回

- **交付狀態。** 已保留日期正規化與 CAST 並加上索引前綴；B09 同快照重放 SHA 相同，仍待自然 Quick 核對。
- **入口與範圍。** 由更新服務同步完成後呼叫的 `publish_sqlite_row_evidence → _read_sqlite_row` 進入。可寫範圍是 `data_module/tpex_daily_price_publication.py` 與 TPEx 定向測試；Quick、DB schema、TWSE publisher 與 consumer 只讀。首選候選是保留原本的日期正規化與 `CAST` 代號兩個條件，另加一個可走主鍵 `(證券代號, 日期)` 前綴的 `"證券代號" = ?`。仍然逐列開獨立唯讀連線並保留 DB 身分檢查，不改成批次查詢或共用連線。這樣混合日期格式的歧義判斷與提交時點語意都不變，B01 對 canonical 等值查詢和批次讀回的顧慮也不會發生。[TPEx publication](../../data_module/tpex_daily_price_publication.py) · [每日來源契約 Track B](../03_data/DAILY_SOURCE_SNAPSHOT_CONTRACT.md) · [B01 裁決](B01_BACKEND_CONTRACT_HANDOFF.md)
- **前提。** 在 B00 隔離快照確認 `PRAGMA table_info(daily_prices)` 的宣告型別與主鍵，並確認 `typeof("證券代號")` 沒有 BLOB。原因是 TEXT affinity 下整數或實數寫入時已轉成 TEXT，BLOB 是唯一會讓新條件與原 `CAST` 不等價的型別。若有 BLOB 或型別不符，停止並回到 B01 重新裁決。合併 frame 的線性比對（約 1.2 秒）、批次查詢、新增索引與 schema 變更都不在本卡。
- **驗收。** 前後各記一次 `EXPLAIN QUERY PLAN`，修改後應由 `SCAN daily_prices` 變為 `SEARCH ... USING INDEX sqlite_autoindex_daily_prices_1 (證券代號=?)`。在 B00 同一快照，用同次 19,728 列 merged frame 與固定 `written_at` 完整重放，publication body 的 bytes／SHA 應與 before 相同：865 列、資格欄均為 false、上層狀態不變。依 B01 相容案例補定向回歸，涵蓋相同正規化日期有多個實體鍵、前導零、NULL、零／一／多筆、DB 被替換及讀回中發生寫入。主指標是查詢計畫改為 SEARCH，且同快照 TPEx 發布不再主導 Quick 耗時。建議起點為 865 列發布 ≤ 60 秒、每列查詢 p95 ≤ 50 ms；before 重量後可依變異調整，並記錄理由。共同驗收的 20% 與 B01 的 821.106 秒只作下限。另在 publication 模組加一行只寫 log 的耗時紀錄，不改 receipt schema，供 B09 用自然 run 核對。[TPEx 來源測試](../../tests/test_tpex_daily_price_row_provenance.py) · [Quick 交接](../../tests/test_tpex_daily_price_quick_handoff.py) · [fetched-row 綁定](../../tests/test_daily_price_publication_fetched_row_binding.py)

### B04-B　每日更新與技術指標

- **交付狀態。** 僅完成拆量，沒有產品程式變更；約 250／277 秒位於逐股 CSV 最新日讀取與合併保存兩段，彼此區段不同，內部分項不可重複加總。這是下一輪候選，尚無達標的修改後證據。
- **入口與範圍。** 沿 `UpdateService.calculate_technical_indicators → TechnicalIndicatorJob.run` 分計查價、正規化、分組、指標、CSV、SQLite 與發布收據。先測預設 SQLite 增量，另以隔離樣本對照新股無歷史檔、指定起日與全量模式。只改被 profile 證實昂貴的一段；單一 writer、原 worker 上限及取消邊界照既有契約。[既有 job](../../app_module/technical_indicator_job.py) · [既有批次 probe](../../scripts/qa_technical_indicator_full_batch.py)
- **驗收。** 固定同一行情修訂與交易日，對照每股可發布日期、暖機後各欄、缺值、失敗名單、列數與收據。隔離驗證中斷取消、失敗後重試及第二次相同輸入的冪等性。同步列出 CPU、讀取量與端到端耗時；若成本在讀取就優先改讀取。[R028 回歸](../../tests/test_r028_technical_indicator_job.py) · [發布界線](../../tests/test_technical_indicator_publication_scope.py) · [因果指標](../../tests/test_causal_technical_indicators.py)

### B05　固定千檔母體的研究篩選

- **入口與範圍。** 先讀既有 profile 與候選來源，區分 `select_stock_codes` 的全域 selection、`read_selection_page` 的 materialization、逐件來源驗證。只處理其中一個已定位成本。固定相同的 1,000 檔母體、資料 pins、完整篩選／排序及頁面；含零命中、跨段與有結果的篩選。封存來源無法核對時保留原結論，另列新版基線的不可比條件。[V4 查詢入口](../../app_module/daily_market_technical_universe_v4_query.py) · [P01 原門檻](../06_qa/BALDR_1000_STOCK_PERFORMANCE_NEXT_GATE_20261009.md)
- **驗收。** 沿原五個 cold 程序、一個 warm 程序、三類 operation 各 30 筆，逐類列 nearest-rank p95，原門檻各自嚴格小於 300 ms；另報冷啟至首頁。驗全域順序、分母、排除理由、取消及來源變動立即失效。新自訂選股 SQL 若成為 B00 第一名，應以它自己的公開入口、資料與等價測試另開卡。[V4 查詢測試](../../tests/test_daily_market_technical_universe_v4_query.py) · [自訂選股入口](../../app_module/screener_custom_engine.py)

### B06　推薦與 replay 的資料準備

- **入口與範圍。** 分別追 `RecommendationService.execute_recommendation`、既有 application execute 與 `RecommendationReplayService.run_snapshot`。按一次執行統計每股 provider 次數、來源核驗、filter／ranking、編碼與保存。擇一條改善；若合併查詢，須保留同一 cohort、逐列來源時鐘與既有候選限制。[推薦入口](../../app_module/recommendation_service.py) · [執行用例](../../app_module/recommendation/execute.py) · [歷史入口](../../app_module/recommendation_replay_service.py)
- **驗收。** 固定時鐘與來源，逐股對照排序與 tie-break、Why／Why Not、拒絕、零入選、warnings、版本及保存後讀回。另測數字型 YYYYMMDD、晚於 cutoff 的資料、prefilter 與 candidate limit。沿用 `parse_stock_dates()`、原精度與 decoder；原有強制逐列驗證照跑。[執行相容性](../../tests/test_recommendation_execution_state_characterization.py) · [歷史 replay](../../tests/test_recommendation_historical_replay.py) · [排程日期角色](../../tests/test_scheduled_recommendation_date_roles.py)

### B07　Paper、Formal 與 Evidence 的讀寫界線

- **先盤點後變更。** 從 `build_daily_formal_input_preflight`、`run_daily_formal_input_producer` 和 `daily_operations_status.classify_manifest` 追一份同 run receipt。標出來源取得、Paper 帳本讀回、純驗證、發布與重試各自的 owner。遇到當日缺件先交回現有維運 owner，保留 blocked 原因。[Formal producer](../../data_module/formal_daily_input_producer.py) · [Paper producer](../../data_module/paper_daily_execution_producer.py) · [營運讀回](../../app_module/daily_operations_status.py)
- **實作條件與驗收。** 只在 B01 有具體耦合或 B00 有成本證據時，把一項可獨立驗證的投影抽到具名模組。原 producer 保留發布與交易所有權。隔離 fixture 測同 run、錯 run、過期年曆、缺快照、重試及部分發布；比對 cash、fills、receipt／artifact 綁定、退出碼及下游 hold。自然排程資格只由既有同次自然收據判讀。[Formal 測試](../../tests/test_formal_daily_input_producer.py) · [Paper 測試](../../tests/test_paper_daily_execution_producer.py) · [狀態分類](../../tests/test_daily_operations_status.py)

### B08　回測或持倉的一條熱路徑

- **入口與範圍。** B00 指向回測時，從 `BacktestService.run_backtest` 分量價格／指標讀取、策略與 `BrokerSimulator.run`；指向持倉時，從 Portfolio service 追到 `rebuild_ledger_projection`。一張實作卡只選一個情境；優先減少同一輪重讀或轉換。[回測服務](../../app_module/backtest_service.py) · [撮合](../../backtest_module/broker_simulator.py) · [帳本投影](../../portfolio_module/core.py)
- **驗收。** 固定日期、策略、資料版本和成本，以既有結果逐筆對成交日期／價格、費用、滑價、現金、部位、逐日 NAV／PnL、缺資料及 benchmark 對齊。分別測無成交與跨日持倉；既有研究浮點展示容差須具名，核心金額沿 Decimal／整數精確比較。[回測時間線](../../tests/test_backtest_timeline_contract.py) · [唯讀來源](../../tests/test_backtest_read_only_source.py) · [帳本測試](../../tests/test_formal_portfolio_ledger.py)

### B09　同版整合與停止條件

- B04-A 合入後，以下一個自然 Quick 的同次收據與 publisher 耗時 log 核對每日鏈的排程餘裕；隔離重放不能代替自然結果。
- Root 在實際整合版本重跑各入選卡的代表工作負載及相鄰 consumer。例如 B04+B06 一起合入時，用同一隔離資料跑 Quick 輸入到推薦保存再重開；B02+B03 一起合入時，驗證同一程序先查狀態再開個股，更新來源版本後讀到應有的新舊資料。保留前後基準 SHA、原始收據及各卡回退點。
- 交付表逐卡列「修改位置、行為比對、耗時／資源差值、現有門檻、尚未覆蓋情境、owner」。若優化無法重現收益、責任沒有更清楚、或任一金融／資料契約出現未解釋差異，撤回該切片並記錄原因。未選中的大檔附保留理由。下輪只從仍有量測或維護證據的項目開卡。

## 所有實作卡的共同驗收

1. **同條件比較。** 先記 before 再改程式。固定股票母體／日期、資料版本、時鐘、輸出模式、機器與依賴。區分新程序冷啟、同程序重訪及 OS 檔案快取狀態。互動路徑建議至少 5 個 fresh 程序、30 次 warm 操作；昂貴批次先做至少 3 組配對，列逐次數字與中位數，小樣本不報 p95。原有更嚴格的矩陣優先。固定時鐘須同時注入 `UpdateService` 的 freshness binding 與台北今日日期（B00 的 `--freeze-overview`），並記錄 `PHASE3C_CANDIDATE_DB_PATH` 等會影響結果的環境變數。
2. **預先寫下通過條件。** 每卡一個主指標，例如首讀 p95、每次查詢數或每日批次總耗時，附 CPU、峰值記憶體、讀取量和失敗率。沒有既有門檻時，建議效能卡以主指標改善至少 20% 且超過基線波動、相鄰路徑耗時及峰值記憶體回退不超過 10% 作起點；結構卡只驗責任改善、輸出等價與無可辨識回退。B00／B01 可依量測成本和變異在實作前訂出更合適數值，記錄理由。B04-A 另依卡內主指標。原 P01 與各產品 Gate 的門檻依原文件。
3. **證明輸出與時間安全。** 同輸入比較完整有序輸出、來源、版本、品質、NULL、失敗與取消；含舊保存件。時間戳或 run ID 有自然差異時，先固定可注入的時鐘，列出其餘容許差異及欄位關聯。PIT 逐列符合 `available_date <= decision_date`，有小時契約時再驗 aware cutoff。策略、排序、持倉與成本保持既有整數／Decimal 精度。
4. **按成本選方法。** SQL 慢先在唯讀副本記錄參數、列數與 `EXPLAIN QUERY PLAN`，再評估批次查詢、欄位投影或索引。疑似快取收益先證明重讀；若採用，界定同次操作／session、資料版本與時鐘、大小上限、錯誤和取消處理，以及修訂、WAL 或工作階段結束的失效測試。原來源核驗仍須成立。
5. **可回退、可交接。** 每卡一個可獨立撤回的程式差異，保留公開方法、import、DTO、schema 與舊資料讀回。回退演練在隔離 checkout／fixture 做；正式資料根、排程註冊及交易權限不列入本計畫的實作範圍。B00 的全庫隔離快照（`output/tasks/backend-baseline-20261204/`，約 4.9 GB）是 B04-A 與 B03 的 before oracle，保留至 B09 結案，刪除須另行明確授權。量測優先使用 `scripts/run_bounded_qa.py` 與既有量測程式；確需新腳本時，沿用 `scripts/qa_<卡號>_*.py` 命名，列在任務收據中，提交前依 [Git 排除清單](../agents/git_exclusions.md) 決定去留。Root 依 [共用規則](../agents/shared_context.md) 用 bounded runner 序列跑編譯、定向 pytest 與適用的量化／型別／UI 驗證。按 [產品變更流程](../00_core/PRODUCT_CHANGE_WORKFLOW.md) 同步實際變動的 current 分冊與操作手冊。

## 可直接貼給 agent

驗收 B00／B01 可直接貼：

> 在 baldr 依 AGENTS.md 與 docs/01_architecture/BACKEND_OPTIMIZATION_PLAN.md 驗收 B00 與 B01。收據位於 output/tasks/backend-baseline-20261204 與 output/tasks/backend-contract-b01-20261205。核對目前 HEAD、可重跑命令能否在同一隔離快照重現、原始樣本與 SHA 是否讀回一致、確認未執行正式 writer，並以現版程式核實 B01 的呼叫路徑與 136 passed 收據。逐項回報通過、不符與未驗項目，不修改產品程式。

實作卡複製下段，填入卡號與前置收據：

> 在 baldr 依 AGENTS.md 與 docs/01_architecture/BACKEND_OPTIMIZATION_PLAN.md 執行【卡號】。前置交接位於【task ID／收據路徑】。核對目前 HEAD、前置卡的資料版本與適用範圍，先列可寫檔案、相鄰 caller 和驗收條件。僅處理該卡選中的一項責任，沿用既有 owner、公開接口和資料資格。完成卡片要求的量測或等價驗證，回報前後數字、原始收據、Git 差異、回退點與未驗項目。若證據支持保留原實作，交付理由與基線即可。

每張卡的 root 使用各自的 `output/tasks/<task_id>/task.json`。既有任務為 `backend-baseline-20261204`（B00）與 `backend-contract-b01-20261205`（B01）；後續卡沿用 `backend-<卡號>-<日期>`，並將具體收據路徑交給下一張。計畫引用的 QA 只對其具名版本有效；當前未實測效能、未取得的自然收據、未走查的領域都留給對應卡核驗。
