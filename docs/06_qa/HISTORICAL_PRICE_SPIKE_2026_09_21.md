# 2026-09-21 歷史價格尖峰稽核

> 本文依序保存 2026-09-21 唯讀稽核、9/22 受控修復與 9/23 後續計算修復的歷史紀錄。下文開頭的「沒有寫入」只適用於 9/21 稽核階段；不能用它判定後續是否已修復，也不能把價格修復推論為模型重訓或全庫來源驗收。

本次稽核針對 2026-05-20 的 1256、1477 價格異常，採唯讀 evidence；沒有寫入 formal SQLite、沒有執行修復、回填、collector 或 scheduler。原始稽核結果見 [no_merged_v2 evidence](../../output/qa/historical_price_spike_20260921/no_merged_v2/historical_price_spike_audit.json) 與 [merged baseline evidence](../../output/qa/historical_price_spike_20260921/historical_price_spike_audit.json)。

官方 response 的日期欄為 `20260520`，表題為 `115年05月20日 每日收盤行情(全部)`。完整已驗 hash response 與 canonical daily price 對照確認：

- 1256 官方／canonical：OHLC `185 / 189 / 183 / 183`，成交股數 `111,643`，方向 `-`、差 `0.50`；formal SQLite 與 corrupt backup 則為 `139 / 139 / 138.5 / 139`。
- 1477 官方／canonical：OHLC `212.5 / 217 / 210.5 / 213`，成交股數 `2,714,451`，方向 `+`、差 `3.00`；formal SQLite 與 corrupt backup 則為 `123 / 124.5 / 122.5 / 124.5`。
- canonical 全檔對照中 1,088 筆均可在完整官方 response 找到；numeric mismatch 為 0。嚴格值相等 1,082 筆，另 2 筆只有零漲跌時官方 `X` 與 canonical 空白的符號編碼差異。

5/20 的 TWSE SQLite↔canonical 差異共 868 筆，其中 865 筆為完整 numeric 差異，1538、2321、5906 為 OHLC 缺值列；三列在「官方 response 與 canonical CSV」之間的 OHLC 缺失 mask 一致，其他非缺值 numeric 欄位相等；SQLite 仍保留錯誤價格。另有 54 筆沒有 canonical 對應，維持暫不動。缺 OHLC 只記錄為缺值 evidence，不推論停牌。前後交易日及 2026 年 5–6 月其餘日期，未見同一 SQLite↔canonical 來源差異；historical backup 僅用於 5/20 的逐列對照。

官方證據是 2026-09-07 保存的 2026-05-20 retrospective capture：response／receipt hash 已驗證，但 `historical_decision_time_available=false`、`formal_training_allowed=false`、`promotion_eligible=false`；原先 33 檔 comparison custody 不包含 1256、1477，兩檔依完整 response raw rows 另行核對。因此它支持來源數值核對，不等同於當時決策時間的正式真值或已批准修復。

目前不修改 formal DB。任何修復須先由 owner 核准逐列來源與範圍，再以受控、可回滾方案執行；回滾證據與下游重算／模型影響評估另行建立，不能與來源核准混為同一步驟。

本輪 QA：historical spike focused tests `5 passed`（僅 cache permission warning），audit script 與 tests `py_compile` 通過；既有 UI0238e6b4 evidence 為 19 focused、UpdateView 84、validator 25 passed／4 skipped、mypy 638。

## Evidence

- [canonical full-response comparison](../../output/qa/historical_price_spike_20260921/official/canonical_full_response_comparison.json)
- [official capture verification](../../output/qa/historical_price_spike_20260921/official/official_capture_verification.json)
- [historical spike audit script](../../scripts/audit_historical_price_spike_20260921.py)
- [focused audit tests](../../tests/test_audit_historical_price_spike_20260921.py)

## 2026-09-22 使用者核准修復與下游邊界

使用者已核准謹慎修復，並要求一併處理既有訓練模型。上述「未修改」是前一輪唯讀稽核的歷史狀態；本節記錄後續執行，不能用前一輪結果代替修復驗收。

修復範圍固定為 2026-05-20 的 868 筆官方／canonical 可核對價格列，以及這些股票從該日起的相依技術指標。54 筆沒有 canonical 的列保持原樣。官方缺 OHLC 的 1538／2321／5906 保留 SQL NULL，不補前日價格、不補 0，也不據此推論停牌。原始 daily CSV、corrupt backup、舊模型、凍結訓練資料與歷史決策產物均保留。

### 執行前回滾清單

| 變更 | 回滾方式 | 限制 |
| --- | --- | --- |
| 價格修復工具、PIT 修訂保護與測試 | 以本任務 commit 作針對性 revert | 不覆寫其他未提交變更；資料修復後不能只移除保護 |
| `daily_prices` 868 列 | 備份保存原庫；正常回滾依 receipt 的 before／after 逐列比對、transaction 還原指定欄位 | 不能用整庫備份覆蓋後來新增的資料；遇目標欄位漂移停止 |
| 相依技術指標與可變 cache | 保存 before values／原 cache，逐列核對後恢復 | 保留 5/20 前與範圍外資料，不覆蓋後續更新 |
| 模型／PIT 修訂保護 | 保留修訂記錄，待新版本資料與模型重新驗證 | 修復價格不代表既有模型已修好；禁止把晚到修訂標成事件日已知 |

SQLite 寫入前須取得既有 heavy-chain reservation、建立包含 WAL 的 online backup、驗證 quick_check 與目標 before rows。修訂 pending marker 先於 transaction 建立；receipt 保存來源 hash、修正時間與逐列 before／after。即使 DB 已 commit 而 receipt 寫入失敗，也不能靜默讓舊 PIT 建置繼續。

### 技術指標與模型判讀

隔離探針顯示，單日更正會影響後續 MA、RSI、MACD 等；部分遞迴指標差異延續到 9/21。865 檔完整目標 OHLC 的歷史 prefix 中，102 檔仍有其他 OHLC 缺值，因此舊 calculator 的 ffill／bfill 輸出不能直接當修復值。正式重算須明確保留缺值及暖機期，不使用未來價格反向補值。全 prefix 重算與原 cache 的差異也可能包含既有 seed／warmup 差異，不全部歸因於 5/20。

目前 calibration active pointer 是 `rule_only`。另有實際每日 shadow 使用的 derived h5 release，不能因為 formal／alpha 關閉就宣稱所有模型均未使用。需分開記錄目前用途、訓練來源與時間交集、修订後是否仍允許載入；舊 artifacts 的 bytes 不修改。若模型的 feature／label 訓練來源受到影響，後續必須使用新的 dataset／run identity 重建與重訓，既有績效不得直接移植到新版本。

### 價格正式 apply 與獨立驗收

正式 apply 於 `2026-09-22T07:30:49.544569+00:00` 完成，plan hash 為 `sha256:7f899b2d93f93ed8ee7124569c645f90e3fac893ed9177599797ecca2ddd0a87`。`DATA_ROOT/output/scheduled/daily_price_repair_receipts/20260520/historical_price_spike_20260921/` 保存 `sqlite_before_repair.db`（3,600,588,800 bytes）、`pending.json` 與 `receipt.json`。Pending 留存表示來源修訂需要下游重新驗證，不代表本次價格 transaction 尚未完成。

Root 另開 `mode=ro` 連線，驗證 receipt body hash、868 筆全欄 after values 與同日非目標 fingerprint：868／868 相符、mismatch 0、非目標 hash 不變。1256／1477 的 OHLC 與上述官方值一致；1538／2321／5906 的四個 OHLC 欄均為 NULL。自動 PIT marker 與已知 shadow 模型 hash 的唯讀檢查均回報 blocked，沒有載入真實模型。

價格工具 focused fixtures `6 passed`，涵蓋來源／row drift、額外 trigger 全交易回滾、逐列回滾保留後續寫入，以及 final receipt 寫入失敗仍保留 pending；py_compile 通過。模型 gate 整合 `55 passed`，全域 mypy `639 source files` 通過。程式 hash 與 pre-apply evidence 在 [修復前記錄](../../output/qa/historical_price_spike_20260921/repair_preapply_evidence_20260922.json)，模型測試詳見[模型 QA](../09_archive/qa_2026_06_to_10/PRICE_REPAIR_MODEL_IMPACT_2026_09_22.md)。

價格階段完成後，相依技術指標與 CSV cache 另依下節方案完成受控 apply；模型仍須使用新版本重建驗證，沒有重訓或解除隔離。

### 衍生資料修復的驗收條件

技術指標修復使用每檔股票完整 OHLC prefix 計算，但只更新 5/20 起既有的技術指標列。任一 OHLC 缺值即切段，下一段重新暖機；不使用 ffill、bfill 或補零。ATR 不在本次重算白名單，其他未知欄位與 5/20 前的指標保持原樣。這是供目前研究使用的事後重算，不把 9 月才取得的更正視為 5 月已知。

CSV 必須獨立保存原值，不能借用 SQLite 的 before values：五檔抽查發現 CSV 的 OHLC 為舊錯價，而技術指標表的中英文 OHLC aliases 是 NULL；MA5／ADX 則一致。彙總 `all_stocks_data.csv` 沒有 ADX 欄位，修復不得因此新增欄位。個股與彙總快取只處理既有日期／欄位交集，同一價格的中英文 aliases 須一致；原始 `daily_price/*.csv` 與 `stock_data_whole.csv` 不在快取修復範圍。

套用前須驗證計算使用的完整 daily OHLC prefix hash、逐欄 before values、剩餘磁碟容量及 online backup。CSV 分檔備份與修改 journal 必須保留各自原值及 hash；若部分檔案已替換而後續失敗，應依 journal 回復該批指定欄位，不以整庫或整檔舊備份覆蓋其他後續資料。最後逐欄讀回與 receipt 驗證通過，才可宣稱衍生資料修復完成。

抽查 evidence：[技術表與 CSV 結構／數值對照](../../output/qa/historical_price_spike_20260921/technical_cache_schema_comparison_20260922.json)、[研究報告實際讀取服務驗收](../../output/qa/historical_price_spike_20260921/stock_research_consumer_readback_summary_20260922.json)。後者涵蓋 1256／1477 及三檔官方缺價股票的 5/19、5/20、5/21，共 15 組讀取，並非僅驗證原始 SQL。

### 技術指標與快取正式 apply

`7aebf678` 保存已審查的修復工具與 13 項 focused fixtures；涵蓋分段暖機、來源漂移、CSV 個別原值、部分發布失敗、程序中止恢復與 final receipt 失敗後補寫。獨立 delta review 通過，py_compile、diff-check 與 quant guard（financial-float／look-ahead）通過；見[凍結程式 QA](../../output/qa/price_repair_20260921/technical_frozen_qa_summary_20260922.json)。未修改本次工作區中另一個 UI 任務的程式。

正式 apply 於 `2026-09-22T08:26:37.224486+00:00` 完成。計算來源為 868 檔、2,622,006 筆完整日期／OHLC prefix；修復範圍含 75,442 筆既有 technical rows，自 5/20 起更新 1,257,696 個指標欄位與 19,439 個來源欄位，合計 1,277,135 個 DB 欄位。138 筆受缺值影響的列保留 NULL；全 prefix 有缺 OHLC 的 279 檔與先前較窄探針的 102 檔範圍不同，不能直接相減或視為新增異常。

869 份既有個股／彙總快取已發布，共處理 1,912,408 個欄位；這個計數包含已等於目標值的欄位，不等同於實際數值差異數。快取未涵蓋的日期及沒有的欄位維持不新增，receipt 分別記錄 missing cells 與 skipped columns，不能解讀成快取已補齊所有歷史日期。原始 daily CSV、`stock_data_whole.csv`、模型與歷史訓練產物保持原樣。

`DATA_ROOT/output/scheduled/technical_indicator_repair_receipts/20260520/historical_price_spike_20260921/` 保存 online backup、逐檔 cache backup、cell journals、pending 與 final receipt。Final body hash 為 `sha256:773795469f91ea7c526ef0237b3ce2feb886deb713e6ba970b0c45672292ce32`；technical backup hash 為 `sha256:c9e237273ae039e10817cd5d548c0b53abbbc64771d2c993bce7e370bdf74387`；使用的 dry-run manifest hash 為 `sha256:7cabe725d520bc68a5d8267bb5cb70daf471341f7b6a7d9aace19432580678cd`。Pending 狀態為 `receipt_written`，不表示仍有未提交 transaction。

精確執行命令、程式／輸入 hash、容量預檢與測試結果見 [technical pre-apply evidence](../../output/qa/price_repair_20260921/technical_indicator_preapply_evidence.json)。修復保留至少 200 GiB 磁碟餘裕；執行紀錄見 [apply log](../../output/qa/price_repair_20260921/technical_indicator_apply_20260520.log)。

獨立唯讀驗收另以 manifest 建立預期值，核對 868 檔：1,277,135 個 after cells 全部相符；同批受影響列中 2,117,755 個非修改欄位與修復前備份一致；869／869 快取 after hashes 相符，receipt、manifest 與 technical backup hash 均通過。SQL 使用既有索引，沒有逐股 CAST 全表掃描。完整結果見[獨立驗收](../../output/qa/price_repair_20260921/technical_indicator_repair_verification.json)。驗收程式最初的備份讀取權限與前導零代碼正規化問題已修正；未以 immutable fallback 或改動正式資料讓驗收通過。

驗收範圍不包含整個歷史資料庫或全部來源完整性認證。抽查發現 1538／2321／5906 的部分非 5/20 CSV 價格／符號與 daily NULL 不同；這些來源欄位不在本次 5/20 修復 allowlist，不能把此次通過解讀成所有日期的舊 CSV 補值問題均已排除。三檔的 5/20 官方缺價與本次指標 NULL 政策仍依修復清單驗證。

五檔補充抽查確認上述 19 個來源差異為修復前既有值：225 個選定 cache 欄位與各自備份逐欄比較均未改動。彙總快取尾端可見日期為 2026-06-29，不能把要求的 9/21 缺列當作此次修復新增的差異；其 920,610 個缺列欄位維持跳過，ADX 原本缺欄的 75,442 個位置也未新增。這些限制與 scope 外差異保存在[consumer baseline 補件](../../output/qa/price_repair_20260921/technical_indicator_repair_consumer_baseline_20260922.json)，後續需另做來源核對，不能直接以舊 CSV 補值作正式價格或訓練真值。

### 日常技術指標因果計算與發布邊界修復

2026-09-23 source 修復將日常 serial 與 process-pool 計算接到同一個純函式 `calculate_causal_indicators(frame)`。輸入必須是單一股票、日期遞增且無重複的完整 OHLC prefix；計算後才依 120 交易日或明確 `start_date` 切出發布列。現有欄名與計算參數保留，新增補齊 ATR；指標不再用 `ffill`、`bfill`、補零或全樣本 SAR 均值填暖機／缺價，OHLC gap 之後重新暖機。輸入 OHLC NULL 與 caller array 不會被改寫。

發布資料也與 CSV 的合併歷史分離：SQLite 只 upsert 本輪已成功保存的股票／日期 keys，僅更新本輪提供的欄位；部分股票、日期範圍、currentity、失敗或取消都不會清空全表。SQLite delete／upsert 位於同一交易。`all_stocks_data.csv` 的局部更新按相同 keys 合併並保留其他 rows／欄位；只有明確全市場 force-all、所有股票均成功且無缺資料或取消才可全量替換。SQL 發布例外回報失敗，供重試判讀。

唯讀數據證據取自 research-only run02 snapshot `twstock_snapshot_run02.db`（3,602,477,056 bytes，SHA-256 `38ab1d1dfd201285ed817c8e94f689f91a50b39dc30cdbb8a90a49b7ce898771`），只以 `mode=ro` 連線及 `PRAGMA query_only=ON` 查詢，沒有寫 formal D 或改 snapshot。2026-05-20 `daily_prices` 中 1256 OHLC 為 `185 / 189 / 183 / 183`，1477 為 `212.5 / 217 / 210.5 / 213`；1538、2321、5906 的四個 OHLC 欄均為 SQL NULL。對截至 5/20 的 3,000／3,005 個有效歷史列重算，因果核心得出 1256／1477 ATR `6.815193`／`7.905839`，而 snapshot 現存 technical rows 的同日 ATR 為 NULL；三檔缺 OHLC 樣本的同日指標維持 NULL。

暖機成本以同一 kernel、每股票三次取中位數、只計已載入 DataFrame 的計算時間量測：1256 完整 3,000-row prefix 為 16.237 ms，末 120 rows 為 2.192 ms；1477 完整 3,005-row prefix 為 14.597 ms，末 120 rows 為 1.915 ms。其餘缺價樣本的完整 prefix 為 18.100–21.286 ms，120-row slice 為 2.604–2.799 ms。120-row 計算在 1256 的 EMA30、DEMA30、ADX 與 ATR 相對完整 prefix 分別差 `+0.004604`、`-0.050204`、`+0.058788`、`+0.000147`；1477 分別差 `-0.012296`、`+0.039324`、`-0.008439`、`-0.000674`。這是五股票樣本的 kernel-only 成本量測，不等同於全市場 I/O benchmark 或 formal DB 驗收。

source focused tests 覆蓋 future suffix 不影響過去值、整段計算後再切增量／currentity 發布、warmup 與 OHLC gap、ATR／ADX、custom period 復暖機、date／股票鍵驗證、輸入不突變，以及 SQLite／彙總 CSV 局部更新保留、交易 rollback 與 SQL failure 回報。這是源碼修復與 research-only 證據，並未再次執行正式技術資料套用或重訓模型。

Root 於整合提交 `09f0eb56` 再驗證實際服務：從同一唯讀快照取上述五檔共 15,378 筆價格，建立隔離 SQLite／CSV，刻意將最近七個交易日的指標設成錯值後，分別呼叫 sequential 與兩個 process worker 的 currentity 更新。兩條路徑均成功修正 35 筆發布列，20 個指標在 SQLite 與個股 CSV 中皆與完整歷史計算相同（允許 NaN，數值容差 `1e-12`）；15,344 個非發布 keys（包含另一股票的 sentinel）保持不變。服務耗時分別為 1.207 秒與 3.099 秒；小樣本的多程序啟動成本較高，不能據此推論全市場效能。整合工作區本機 receipt：`output/qa/model_repair_review/service_canary_run02/receipt.json`，SHA-256 `7dc4620f5046d4c9dc94d96f2e3952627e483880ada5b8e5cb9cf91e2fe7cae6`。正式 D 資料未寫入。

Root 整合回歸執行 causal kernel、publication scope、source quality、release adapter 與 inference 五個測試檔，結果 `84 passed`；僅有 joblib 無法取得實體核心數、改採邏輯核心的警告一則。模型仍須另外完成修訂資料集、真實 fitting、保留資料評估及日常接線，以上結果不表示模型重訓完成。
