# 2024 年初上市行情部分日回補（2026-11-13）

## 範圍與正式寫入

依使用者授權，針對 2024-01-02、03、04、05、08、09、10 七日，只新增 TWSE 官方行情中四位數代號、原 `daily_prices` 不存在的股票／日期鍵。每日 1,009 列，共 **7,063 列**；其他市場既有列保留。這不是全市場所有證券或所有歷史缺口的完整性宣告。

原件為 `output/.cache_2024_jan_price_gap_v1/raw/twse_mi_index/` 的七個 JSON，逐檔 SHA-256、bytes 與既存擷取包的 `request_receipts.json` 相符；擷取包 SHA-256 為 `7cd369bf5ed9ed7e70a97d9e237b8b8c70db8b9cd69051858efc79a8b534e75a`。對 2024-01-11 上市錨點，本機與原件 1,000 個共同代碼的 OHLC／成交股數／成交金額合計 6,000 欄一致。歷史原件當時首次可得時間未知，不能授予歷史 PIT 資格。

正式寫入使用 `scripts/research/repair_2024_twse_partial_sessions.py`；計畫 SHA-256 `5ffae018c1363aba8f5eb68d06451d32b589f71962b0d1e232176b6816790c5d`。收據根為 `F:/Min/Python/Project/FA_Data/output/scheduled/historical_session_repair_receipts/20261113_twse_2024_partial_v1/`，SQLite 一致性備份 `sqlite_before.db` 的 SHA-256 為 `8d6083fcf5886141a43776dbc2f2f9ceb2bdb4931477833135941ec92d3702c8`，備份 `quick_check` 為 `ok`。正式 readback 逐欄核對新增 7,063 鍵及原有 **5,585 列**；14 列原件缺 OHLC，保留缺值。2330 與 2382 的七日收盤均可讀，本機 TAIEX 對照缺日均為 0。

補價計畫以歷史 session revision marker 綁定，來源先固定 query-only WAL 讀取快照；完整備份和 pending marker 先建於 receipt root 外，完成後才發布。重匯守衛拒絕丟失修復鍵及改變價量／漲跌方向。舊的整日修復回復程序不適用：這七天原本已有上櫃列。本次逐鍵回復前須先核對完整 after-state；後續技術資料若已改動，須先獨立、精確處理相依技指，不可覆蓋合法日更或強行回復。

## 技術資料與競技場限制

此次**沒有寫入或重算 `technical_indicators`**，也沒有覆寫每日 CSV。七天的 2330／2382 新價格列目前各缺七筆 MA20／MA60；2024-01-11 既有 MA20 的補價前原值／補價後完整前綴試算分別為 2330 `580.85 → 584.60`、2382 `208.60 → 213.90`，不得將舊均線當成補價後結果。

對 1,009 個代號，以補價前隔離快照及相同 causal kernel 試算 20 個欄位，使用 `rtol=1e-9, atol=1e-9` 比較，共約 **2,196,416 個既存指標欄位**受新價影響，另有 7,063 個新增價格鍵。68 個受影響欄的正式舊值與補價前 kernel 不一致，涉及六檔 ETF 的 DEMA30／ADX，尚未裁決；不可盲目整批覆蓋。試算是研究差異盤點，不是已發布的技指結果。正式 SQLite 與既有技術 CSV 尚未同步修復，遞迴指標不能只按 MA60 窗口截斷。

正式 receipt 綁定備份與補價計畫建立的隔離 shadow，逐格輸出 2024-01-02 起 **693,779 個日期鍵、1,009 檔**，另把 2,199,701 個較早前綴鍵納入計算與來源雜湊但不輸出。shadow 主檔 SHA-256 `49bfb263ec0a8fb99de08fa978c39c9c8e0153c8e2cf6d0bb38f7521197ac16a`，逐股來源證據 SHA-256 `09b59d637ad52ed6340c9a844d3799585662104f98af6b81c67fccf9d1342c92`；未執行 live CAS。使用同一容差，現有值與補價前完整前綴計算另有 **1,050,987 格不一致**，全部位於 2026 年、涵蓋 980 檔；其中只有上述 68 格的補價前後結果也超過容差，其餘 1,050,919 格不能歸因於此次補價。1,047,379 格是兩邊都有值但不一致，3,608 格為原值 NULL、計算有值；這是口徑差異盤點，不自動定性為來源錯誤。

68 格另與 `formal_technical_repair_receipts/20260923_run02` 對照：六檔截至 2026-09-23 的完整 OHLC／成交股數前綴，run02 source 與本次補價前備份逐日期 0 差；run02 computed 的 68 格皆與本次補價前 kernel 近似一致，與目前 SQLite 值皆不一致。六份 run02 staged CSV 的 SHA 均與 run02 manifest 相符，逐格亦支持相同結果；現行個股技術 CSV 的 68 格則均與目前 SQLite 相同。故可確認相同行情下存在 run02 發布後的技術值漂移；本輪未重算 25.7 GB computed.sqlite 的全檔 SHA，此定位不等於正式發布修復。

其後比對 2026-10-24 18:07Z 前像與 18:45Z 後像；兩份 manifest 及各六檔 CSV 均核到原 SHA。前像的 68 格與 run02 一致，後像則全部偏離；該期間有 UpdateService 的 120 日增量技指發布。使用 SHA 已驗的前像 SQLite `f25b947b6bca4f3b0f37f0a08e2793a53991ec7c42718e67486c60f17b8b3da1`，依當時 180 個市場日輸入（2026-01-22 至 10-22）重算，**68／68 與後像一致**（同一容差）。本輪目前 causal kernel 的函式 AST 與已保存的當時算法檔及其三個核心解析函式相同；實驗使用目前套件環境，不能冒稱完整重播當時所有依賴。這支持有限歷史暖機是該次差異的計算原因；當時期間有多次寫入及其後續更新，不能僅憑此指定每一筆目前值的最後 writer，也不能將 1,050,987 格全數歸因於同一輪。

E0–E3 v7 與 P1 routing 既有固定 ZIP／checkpoint 不因本次 DB 寫入自動改變；它們原本使用封存 v12 加八日候選 overlay。若未來以上述回補後 DB 重新製作來源，必須先逐鍵對帳，不能再直接疊加舊 overlay 或沿用舊 hash／checkpoint。新歷史 session marker 保留 `historical_pit=false` 並令相關 PIT gate fail-closed；既有只接受單一固定 session marker 的候選 profile 需重新版本化，不可修改舊 pin 以冒認同版。

## 驗證

- 部分日修復、既有整日修復及重匯 guard：**71 passed**。含原其他市場保留、方向四態、來源鍵衝突、備份失敗、pending 恢復、WAL 併發與相依技指漂移拒絕。
- 技指解析、舊 R028 pin／隔離 fixture、causal kernel 與技術 staging：**67 passed**。合法千分位在前處理保留；錯誤分組與缺值保留缺值。原 R028 固定 pin 對目前漂移來源仍 fail-closed，未變更舊驗證 pin。
- 使用正式庫的獨立 SQLite 副本完成全部 7,063 鍵插入、讀回及逐鍵回復；既有行情快照一致。全 Job 記憶體／程序上限和排空狀態依本機受控 QA 記錄。
- 寫入後正式 SQLite `PRAGMA quick_check` 為 `ok`；這是物理結構快速檢查，不代表全部歷史資料、來源資格或技指一致性通過。
- 實際正式 readback 原件及影子差異記錄位於本次 visualization 工作區的 `chart_qa/formal_price_readback.log`、`technical_impact_all.json`、`technical_mismatch_detail.json`。全專案 mypy 另有四個非本次檔案的七項錯誤；不可稱全專案型別驗證通過。

固定 EXE、正常 UI 真人驗收、技指正式回補、CSV 同步、歷史 PIT、正式 ML 標籤與新競技場重訓均未由上述結果證明。
