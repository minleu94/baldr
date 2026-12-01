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

- [資料回補需求清單與資料工程交接（2026-11-30）](DATA_BACKFILL_HANDOFF_20261130.md)：排除已放棄／延後項目後的回補清單，依解鎖研究排序（融資融券、借券、E17 中型池公司行動與身份沿革、法人、歷史產業分類等），並列出授權擷取、P0 Owner 決議與歷史可得時間等共通卡點。
- [Tier-1 PIT 每日輕量快照排程規格（MOPS 首版月營收＋08:00 前美股時鐘）](TIER1_PIT_MOPS_US_CLOCK_SNAPSHOT_SPEC.md)：定義零回測、create-only 的每日免費自建 PIT 快照規格，收集 MOPS 當日新公告月營收首版／更正分離與 08:00 前美股（`^SOX`、`^IXIC`、`^GSPC`）實時時鐘（僅供人工判讀不自動控倉）。
- [非 ML 公開資料補齊清單（2026-11-17）](NON_ML_PUBLIC_DATA_COMPLETION_REGISTER_20261117.md)：按專案目前使用的資料家族列正式覆蓋、明確缺口、免費來源、候選／例外狀態、產品影響與更新頻率；包括與第一場 Arena 的資料分工及本輪候選收據。
- [ML 競技場前瞻候選資料收集說明](../ML_ARENA_FORWARD_CAPTURE.md)：分開說明官方 TWSE ODL 固定 20 檔行情候選與本機 Fubon 候選收集。ODL schema v6 另以每次 5,000 列／2 MiB 上限保存 11549 Code／ClosingPrice breadth 輸入投影；這尚非已計算或合格特徵。兩路徑皆不產生合格標籤；來源授權、實際收件時點、09:05 TRI 開盤值與完整公司行動覆蓋分別記錄，不將候選收據升格為正式競技場輸入。
- [Yahoo Finance 海外指數日線研究候選資料](YAHOO_INDEX_HISTORICAL_RESEARCH_DATASET_20261108.md)：2026-11-08 擷取五個美國指數各 3,232 列的 2014-01-02 至 2026-11-06 日線，保存 CSV 與隔離 SQLite；授權未確認，缺歷史發布／修訂時間，標示 PIT-ineligible，不可接入正式決策。
- [E0-E3 跨市場 Arena 輸入包 v4](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-e0e3-跨市場-arena-輸入包-v4)：本機 hash-pinned R-lane 候選包，453,450 樣本／30 個特徵／3,023 決策日；439,927 個特徵配對候選，label-eligible 為 0。7 筆 5314 精確面額修正已按 `sample_id` 接入，父 v3 不變。另已完成 2,008 個雙端有開盤缺標籤窗口的封存來源精確對帳，0 命中；不代表無公司行動。權利欄位 audit 顯示 7,690 個樣本／7,697 個事件配對／505 個事件仍無法直接重算標籤；MOPS 旁表找到 8050 一事件的 149,253 股員工酬勞轉增資候選證據，及 3363／2023 現金增資的公告條款與 TPEx 事件逐項相符，兩者均未併入父包或新增合格標籤。詳[權利事件欄位對帳](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-權利對價未知事件的原件欄位對帳)與[MOPS 權利條款候選旁表](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-tpex-mops-權利條款原件候選旁表-v1)。
- [TPEx MOPS 權利條款原件候選旁表 v1](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-tpex-mops-權利條款原件候選旁表-v1)：保存 8050、5609、5274 的 3 個年度列表與 4 份公告明細，並映射 24 個 v8 樣本－事件配對；8050 的員工股數有來源證據但股數來源有細微差異，5609／5274 員工股數仍未解。父 v8／E0–E3 v4 與標籤成熟時間均未更改，沒有新增合格標籤。
- [TPEx MOPS 高配對數候選延伸 v2](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v2-高配對數候選延伸)：增加 1815／2026 的同日 MOPS 分派明細與 3363／2023 的錯日期 MOPS 明細；映射 40 個樣本－事件配對，仍未解決員工股數或加入新標籤。3363 的錯日期來源已由 v3 正確公告取代。
- [3363／2023 現金增資公告補證 v3](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v3-3363-現金增資公告補證)：MOPS 重大訊息明細確認 10,000,000 股、原股東／員工／公開承銷分配與 NT$52.80 發行價，除權日為 2023-10-17，與 TPEx 原列相符；仍不改父包標籤，員工酬勞轉增資欄維持 unknown。
- [3630／2019 現金增資條款補證 v4](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v4-36302019-現金增資條款補證)：兩份 MOPS 詳頁補出 25,000,000 股增資分配、員工現金認購與 NT$82.80 價格，映射 20 個 v8 樣本－事件列；員工酬勞轉增資欄仍 unknown，父標籤不變。
- [3680／2023 現金增資條款補證 v6](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v6-36802023-現金增資條款補證)：MOPS 詳頁補出 5,800,000 股增資分配、員工現金認購與 NT$300 價格，映射 20 個 v8 樣本－事件列；員工酬勞轉增資欄仍 unknown，父標籤不變。
- [9906／2024 除權公告補證 v7](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v7-99062024-除權公告補證)：MOPS 公告對齊 2024-09-10 除權事件，確認資本公積轉增資 NT$18,170,100 與 9/16 基準日，映射 20 個 v8 配對；配股率及員工酬勞轉增資股數仍 unknown，父標籤不變。
- [2892／2022 現金及股票股利條款補證 v8](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v8-28922022-現金及股票股利條款補證)：MOPS 每股現金 1 元、股票股利 0.20 元及日期條款與 TWSE 2022-08-04 事件相符；Decimal 參考價重建四捨五入後吻合。20 個父標籤仍排除，等待逐窗整合檢查。
- [1101／2018 除權息條款補證 v9](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v9-11012018-除權息條款補證)：發行人年報／股利頁的 NT$1.50 現金與 NT$1.00 股票股利條款可重建 TWSE 2018-07-26 參考價及權值加息值；映射 20 個父配對，未改標籤或成熟時間。
- [3016／2022 現金增資條款補證 v10](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v10-30162022-現金增資條款補證)：MOPS 公告確認 3,300,000 股、NT$82 發行價與 75／15／10 分配，對應 TWSE 2022-04-21 事件；映射 20 個父配對，原股東每股配額比率仍缺明列來源，父標籤不變。
- [3016／2017 現金增資條款補證 v11](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v11-30162017-現金增資條款補證)：MOPS 公告與發行人公開說明書確認 30,000,000 股增資、NT$29.80 發行價、增資前 244,401,315 股；可重建 TWSE 參考價與權值，映射 20 個父配對，父標籤不變。
- [TWSE 1101／3016 權利事件標籤候選旁表 v1](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-twse-11013016-權利事件標籤候選旁表-v1)：依官方條款與已捕獲的單一事件窗口，計算 40 個總報酬候選標籤；80 個股票開盤端點與 80 個 benchmark 日期均有值。候選不改父 v8、不增加正式合格標籤，全域來源覆蓋仍未通過。
- [TWSE 權利事件標籤候選旁表 v2](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-10-twse-權利事件標籤候選旁表-v2)：保留 v1 的 40 列並增加 3016／2017-12-08 的 20 列，共 60 個候選標籤；120 個股票開盤端點與 120 個 benchmark 日期均有值。父 v8 與正式 label-eligible 計數不變。
- [4114／4743 TPEx 候選旁表及 4743 v2 開盤補齊](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-11-41144743-tpex-權利條款與候選旁表補錄及-47432014-08-29-開盤端點與-mops-補齊-v4--4743-v2)：補登已存在之 4114／4743 條款與 v4（80 列，SHA-256 `9338ba57...`），並由 TPEx 三大官方端點及 MOPS 公告補齊 `4743/2014-08-29` 開盤 `63.80`，產出 `4743 v2`（20/20 候選、0 未解，SHA-256 `9780d272...`）。
- [TWSE TWT49U「權」144 事件條款稽核包 v1 與候選標籤旁表 v5](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-11-twse-twt49u權類-144-有鍵事件分批條款稽核與獨立候選旁表-v5)：完成 144 個有鍵「權」事件／2,268 配對之 `TWT49UDetail` 全數擷取（`263,925` bytes，SHA-256 `5576fc99...`），128 事件／1,976 配對公式精確吻合；整合 v4 (80)、4743 v2 (20) 與 126 淨新增 TWSE 事件 (1,888) 建立獨立旁表 **`v5`**（**1,988 列候選**、**382 組未解 TWSE「權」配對**，SHA-256 `ef01c42f...`）。4 個基線無鍵事件 (42 配對) 與 251 個「權息」事件 (3,957 配對) 維持未解範圍；父 v8、E0–E3 v4 與正式 label-eligible (= 0) 維持不變。
- [7,690 權利未知與 2,683 缺開盤端點跨粒度狀態重整 v1](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-11-7690-權利對價未知列與-2683-缺開盤端點列跨粒度狀態重整-v1)：獨立保存列／配對／事件三種不混算粒度之逐筆重整對帳（SHA-256 `b0c52c02...`）。
- [E0–E3 首輪全量來源查核、候選旁表 v6、輸入包 v5（交付物 A）與證據包（交付物 B）](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-11-e0e3-首輪全量來源查核候選旁表-v6輸入包-v5交付物-a與證據包交付物-b)：於不改動 8 份不可變基線前提下完成 Bucket 1–9 官方 TWSE／TPEx／MOPS 查證，產出 **`v6` scoped candidate 旁表**（`5,940` 列，SHA-256 `899762d7...`）、**交付物 A `E0–E3 v5` 本機探索輸入包**（`453,450` 列／`30` 特徵逐位元不變／`445,867` scoped candidate／`7,583` unresolved／`0` label-eligible，SHA-256 `69255f81...`，`2025=development_only`、`holdout=unavailable`）及**交付物 B 來源與缺口證據包 v1**（`1,247` 官方原始 HTTP 回應、逐事件／逐鍵處置表與獨立讀回收據，SHA-256 `f15ce9a9...`）。
- [TPEx 面額變更標籤重算候選旁表 v1](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-tpex-面額變更標籤重算候選旁表-v1)：5314／2025-03-31 面額 10 元降至 0.5 元，精確價格尺度因子 0.05；7 個候選值已整合進 E0–E3 v4，但仍非 label-eligible。全域公司行動來源覆蓋與標籤可比性 gate 仍未通過。
- [W1/W5 日期級市場狀態候選旁車 v1](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)：依新版後續市場狀態工作流，將 3,023 日 TAIEX 核心市場欄與 BFI82U 外資新／舊制度欄整理成一列／日，來源封包仍固定綁定 v8／E0-E3 v2；E0-E3 v3 只修正逐樣本 audit，模型矩陣與日期鍵不變。旁車不改首輪 E0-E3，BFI 盤中發布時間未知，仍非 PIT 合格特徵。
- [長歷史 ML 競技場研究候選資料包](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)：索引全體 observed-symbol v12、Top-150 各版、公司行動旁表與 E0–E3 資料包。Top-150 v8 是 E0–E3 v4 的台股母包，453,450 列含 439,927 筆成熟候選 gross 標籤；來源覆蓋及標籤可比性尚未通過。請依研究資料集文件中的日期、版本與 hash 選用，不混用歷史封包。
- [日期級全市場開盤端點抽查 v1](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-日期級全市場開盤端點抽查-v1)：保存三個股票日期鍵的四份 TWSE／TPEx 官方日行情回應；兩鍵因當日零成交沒有開盤，另一鍵兩市場均無精確代碼列。僅為抽樣，不能外推為 64 鍵全查；沒有新增標籤或改動父包。
- [官方現況名錄與 2014–2026 終止事件身份候選包](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-08-官方現況名錄與-20142026-終止事件身份候選包-v3)：已收 210 筆 TWSE／TPEx 終止事件，其中 2014–2023 有 179 筆；但只有終止事件與當前名錄，並非完整歷史上市櫃分母或證券 episode。候選 sidecar 綁定 v5 父包，尚未證明可直接替換 v8 身份欄。
- [Top-150 逐日原始 OHLCV 路徑候選旁表 v1](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-v8-top-150-逐日原始-ohlcv-路徑候選旁表-v1)：453,450 個樣本持有窗對接 3,066,438 列 raw daily OHLCV，供逐日持有、再平衡與換手資料接線；公司行動未套用，缺列不代表停牌，尚不能算總報酬、可成交或淨績效。
- [Top-150 公司行動／持有路徑對照旁表 v2](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-v8-top-150-公司行動持有路徑對照旁表-v2)：以 TAIEX session 對齊事件日並用不同 `source_event_id` 對父包計數；v1 已被取代。此旁表沒有套用因子，公司行動來源不完整，`label_comparability_gate_passed=false`。
- [TWSE 面額／ETF 分割事件補充交叉表 v3](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-twse-面額etf-分割事件補充交叉表-v3)：21 個候選事件中 9 個標的在 Top-150 樣本，6 個事件命中 91 個窗口，其中 85 個目前有成熟候選標籤；exact-key miss 不代表無相關事件，OHLC-complete 也不代表完整 OHLCV／可成交。比率未核准也未套用，`label_comparability_gate_passed=false`。
- [TWSE 外部事件因子身分補充對帳 v4](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-twse-外部事件因子身分補充對帳-v4)：21 筆 TWTB8U／TWTCAU 中有 6 筆以原件 hash＋代號／事件日／種類精確連到 v6 官方因子，覆蓋 91 個窗口（85 個成熟候選、6 個缺開盤）。v6/v8 標籤值與成熟時間逐列相同；只補 provenance，沒有新增合格標籤，總體行動來源與 label-comparability gate 仍未通過。
- [TPEx 公司行動來源缺口盤點](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-tpex-公司行動來源缺口盤點)：確認 exDailyQ 與 revivt 已有 2014–2026 候選原件；TPEx 歷史面額變更及 ETF 分割／反分割原件尚未在本機捕獲，不能把來源未命中當作沒有行動。
- [Top-150 公司行動／標籤裁決清冊 v1](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-top-150-公司行動標籤裁決清冊-v1)：453,450 列逐樣本對齊父 v8 標籤、公司行動狀態、raw OHLC 完整度及 TWSE 外部事件；439,927 個成熟值原樣保留，標籤可比性仍未通過、沒有套用調整因子。
- [Top-150 停復牌事件候選旁表 v2](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-top-150-停復牌事件候選旁表-v2)：TWSE／TPEx 2025–2026 觀察到 3,430 筆事件，與樣本窗口產生 392 列候選對照；僅按代號／日期 join、未驗 venue 或盤中影響，`daily_tradability_status_complete=false`。
- [TPEx 2014–2026 停復牌歷史原始候選包 v2](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-tpex-20142026-停復牌歷史原始候選包-v2)：13/13 年度查詢回應通過、保存 1,416 列；2014–2019 的 1,194 列舊 schema 欄位位置 unknown，2020–2026 的 222 列按欄名核對。v1 raw bytes 保留但其舊 schema 衍生統計已被 v2 取代；尚未與 v8 樣本窗口 join，不代表每日可交易狀態完整。
- [TPEx 2020–2024 停復牌窗口候選旁表 v1](ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-tpex-20202024-停復牌窗口候選旁表-v1)：從已存標準 schema 原件映射 146 筆事件至樣本路徑，形成 285 筆窗口候選／146 個 `sample_id`；不推定 venue、停牌區間或日級可交易狀態，且尚未綁入 E0–E3 bundle。
- **v7/v8 標的種類與身份限制**：已用 2026-10-08 官方 ISIN 全證券快照，對 v7 的 1,126 個代號產出候選旁表；v8 保留相同樣本列與身份欄位。旁表為 1,051 個 `common_equity`（435,040 列）、3 個 ETF（1,018 列）、2 個 TDR（217 列）；另 70 個代號（17,175 列）不在當前 ISIN 快照，但均有精確官方終止事件，且樣本日期均未晚於終止日。這 70 檔仍缺歷史掛牌起日；單日快照也不能回推完整歷史 `security_type` episode，v8 仍不能稱為普通股專用母體。旁表在 ignored `output/ml_arena_liquid150_security_type_snapshot_candidates_20261108_v1/`，建置器為 [`build_arena_liquid150_security_type_snapshot_candidates.py`](../../scripts/research/build_arena_liquid150_security_type_snapshot_candidates.py)。[`validate_arena_v7_zip.py`](../../colab_distribution/README_COLAB.md#v7-top-150-zipcolab-唯讀結構驗證) 只驗固定 v7 ZIP，不適用 v8；v8 建置收據見研究資料集文件。目前沒有 real-data training runner。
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
