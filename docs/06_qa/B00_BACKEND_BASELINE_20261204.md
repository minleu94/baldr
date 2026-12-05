# B00 後端效能基線

基準提交 `bac8ccde459cc8eae1a872edaacd5adf5c5ca5f3`。量測於 Windows 10.0.26300、AMD Ryzen 7 9700X、16 邏輯處理器執行；Job 設定 8 GiB 與最多 12 程序。Python 依 repo `.venv`，OS page cache 與背景工作未控制。
實際版本為 Python 3.11.9、SQLite 3.45.1。

## 12/04 每日 Quick

同一份 Quick log 在 Pacific 時區記錄 04:20:28.804 開始 `sync_daily_prices_to_sqlite`，04:20:30.184 記錄 19,728 列 SQLite 同步，04:35:48.182 才記錄整步完成。耗時分別為約 1.38 秒及 919.38 秒。逐列證據發布在同步完成日誌之後執行。原收據記錄 TWSE 1,098 列與 TPEx 865 列來源證據均為 captured。[更新服務](../../app_module/update_service.py) · [Quick 入口](../../scripts/scheduled/run_daily_data_update_quick.py)

針對當日 TPEx 保存件的 865 列，以同日價格庫 19,728 列重現合併 frame 的候選匹配，全部唯一匹配，掃描約 1.21 秒。再抽 10 檔，以原 `_read_sqlite_row` 唯讀正式資料庫，各次約 1.09–1.49 秒，全部找到一列。資料庫當時 5,430,850 列，`EXPLAIN QUERY PLAN` 顯示 `SCAN daily_prices`。日期和代碼的精確等值查詢計畫可使用現有複合主鍵。這組抽樣支持「每筆讀回掃全表」是主要耗時候選；10 次不是當日 865 次的實測，也不能只靠乘法宣稱整步根因。日期標準化、SQLite 型別、重複鍵、來源版本及同次 atomic readback 語意須在 B01／B04 釐清。[逐列讀回](../../data_module/tpex_daily_price_publication.py) · [受控探針](../../scripts/qa_b00_tpex_frame_probe.py)

在全庫隔離快照重放同次來源，重建的合併 frame 為 19,728 列。TWSE 原 publisher 產出 1,098 列，耗時 1.475 秒；TPEx 原 publisher 產出 865 列，耗時 1,026.383 秒。兩者均返回 captured，Job exit 0、自然排空且無 timeout。此輪完整重放與 SQL 抽樣共同定位 TPEx 證據發布為耗時主要來源；原自然 run 中沒有各 publisher 的獨立計時，兩個環境的秒數不能直接相減。隔離重放使用複製的來源、快照與固定 written_at，未重執正式 writer。[重放程式](../../scripts/qa_b00_publication_replay.py)

Quick 全程 04:20:03–04:46:02，約 25 分 59 秒。技術指標 step 04:39:19.498–04:46:01.489，約 6 分 42 秒；其中 log 04:45:48.820 開始技術 SQLite 發布，04:46:00.837 記錄 235,569 列完成。券商分點更新 step 約 2 分 49 秒。以上為單一自然 run 的記錄，非跨日分布。

同日推薦 wrapper 在 Pacific 05:10:03 啟動，距 Quick 完成約 24 分鐘。以當日一次排程為頻率代理，日價同步是每日鏈目前最明顯的等待候選。單次運行不能預測下一交易日耗時；延遲估算與排程窗口不能替代自然 run 的來源資格判斷。

12/04 推薦收據為 passed、4 檔，Evidence 綁定同一 result ID，Evidence 從 05:15:03 至 05:15:54，exit 2，position health transition blocked。Paper 同日原始 terminal receipt 記載 run `4f5d1ed9424d40b0ac2869a51b030118`、snapshot `paper-main-20261204`、producer passed，UTC 00:25:02–00:30:13；Evidence 讀回相同 snapshot，但其來源 policy 為 blocked。Paper 收據的 event_write_status 是 pending，須保留此紀錄的狀態限制。推薦收據 checked_at 05:10:03，log mtime 為 05:10:44，後者僅為檔案時間，不作為精確執行耗時。

## 個股與更新狀態初測

在隔離 SQLite 樣本，固定個股報告時鐘為台北 2026-12-04 22:00，使用 `read_report(price_limit=190, include_saved_source_options=False, include_current_ownership=False)`。每個程序各跑 31 次，第一筆另列；五程序各 30 次重訪合計 150 筆。下表 p95 使用排序第 143 筆。更新狀態入口的 freshness 時鐘仍使用程式本身時鐘，不能當作固定時鐘的結果。

| 情境 | 每程序首筆中位數 | 重訪中位數 | 重訪 p95 |
|---|---:|---:|---:|
| 2330 報告 | 55.38 ms | 49.22 ms | 66.77 ms |
| 6488 報告 | 44.16 ms | 50.22 ms | 62.24 ms |
| 缺資料代號 999999 報告 | 24.86 ms | 24.57 ms | 31.84 ms |
| 更新 overview | 20.26 ms | 18.38 ms | 24.84 ms |

每個程序依序跑 2330、6488、缺資料及 overview，因此只有 2330 的首筆是該程序的第一個報告。這些數字不包含啟動、Qt 繪圖或全市場索引分布。隔離資料含 5,863 筆兩股價格、215,583 筆產業指數、15,442 筆分點資料；公司表未複製實際列。快照 SHA-256 為 `c97cb09ca9c0deae63392df79f6f7e6615ad6143d715e3b25e2744ca76679058`，量測後讀回相同。原始結果位於本機 `output/tasks/backend-baseline-20261204/evidence/run01/` 與 `evidence/multiprocess/`。

獨立 profile 共 12 次報告、4 次 overview。基本面區段 inclusive 中位數約 19.98 ms，服務的 `_query` 共 116 次。這些時間互相包含，診斷計時與混合三個代號的中位數只能協助定位。資料庫子集與 provider 缺件意味著它們不能推定正式資料使用者的等待時間。[量測程式](../../scripts/qa_b00_benchmark.py) · [快照建立](../../scripts/qa_b00_prepare_snapshot.py)

另以 SQLite backup 建立全庫隔離快照，5,430,850 筆日價、5,178,478,592 bytes，`quick_check=ok`；量測後 SHA-256 為 `ab29498fef5468f11c929dc97e492eac4707d5f68b43fecb98866f889ed88d4e`。來源 DB 的 size、mtime 與快照時間記錄於收據，未計算來源 5 GB 原檔完整 hash。五個程序各重訪 30 次，每個程序分別計算中位數及 nearest-rank p95，再列出五個結果的範圍：

| 公開入口 | 五輪中位數範圍 | 五輪 p95 範圍 |
|---|---:|---:|
| 2330 報告 | 111.41–111.99 ms | 126.54–138.85 ms |
| 6488 報告 | 89.43–90.75 ms | 102.45–114.95 ms |
| 缺資料報告 | 32.09–33.00 ms | 38.61–45.53 ms |
| 更新 overview | 1,094.21–1,116.06 ms | 1,128.28–1,226.86 ms |

獨立 4 次 overview profile 中，broker 狀態 311–365 ms、技術狀態 240–331 ms、月營收狀態 260–320 ms。各階段是 inclusive 計時，不將其相加當精確分解。第一輪之後隔離 output 加入來源重放的 artifacts，四個後續程序使用同一 DB 但 output 內容增加，故五輪分開呈現。Main 還會注入 Portfolio、condition monitor、ML、freshness、candidate DB 及 research snapshot，基準程式沒有配置這些提供者；報告執行時先後同程序使用三個代號，未控制 OS cache。這些耗時可作 SQLite 規模基線，完整 Main 等待時間未知。收據見本機 `output/tasks/backend-baseline-20261204/evidence/full-snapshot/`、`full-run/`、`full-multiprocess/`、`full-profile/`。

來源重放完成後，在相同全庫與 output 再執行五個新程序，為 overview 的 freshness binding 與台北日期注入與個股報告相同的固定時鐘。各輪 30 次重訪，2330 的中位數範圍 112.32–120.61 ms、p95 128.28–135.29 ms；6488 為 90.41–94.25／99.75–108.19 ms；缺資料代號為 32.41–32.70／38.79–42.56 ms；overview 為 1,104.84–1,112.28／1,140.93–1,261.35 ms。此處的時鐘注入覆蓋 `UpdateService` 的 freshness binding 與台北今日日期，不代表全程序所有可能使用實際時間的元件都被凍結。程序環境仍有既存 `PHASE3C_CANDIDATE_DB_PATH`，overview 會把該設定交給 freshness binding；本隔離 output 沒有 freshness receipt，該情境不代表正式 candidate 整合。原始逐次值與 Job 清理收據在 `output/tasks/backend-baseline-20261204/evidence/full-fixed-clock/`。

## 路徑與優先順序

1. B01 先盤點 TPEx 日價逐列讀回的輸入型別、重複／異常格式與並行版本語意，再由 B04 設計等價的有界查詢與隔離前後量測。
2. 技術指標 6 分 42 秒值得拆量計算、CSV 發布與 SQLite，以同一次工作量比較。
3. 更新 overview 的全庫中位數約 1.1 秒，先以 B03 梳理狀態 owner，再依 profile 對具名 SQL 訂效能卡。是否影響實際使用須確認畫面呼叫頻率。
4. 個股基本面讀取保留為 B02 候選，須補 Main 注入的 provider 與來源後重排。

P01 的歷史千檔候選曾出現 filter p95 1,074.36 ms，適用該固定來源而非目前 HEAD；既有的 300 ms gate、完整母體與 fresh-source 核驗在 B05 重用前需重新固定。[P01 歷史收據](BALDR_P01_COMPONENT_TUPLE_MEMO_20261009.md)

| 其他候選 | 本輪找到的使用頻率或代理 | 目前效能證據 |
|---|---|---|
| P01 全母體篩選 | 由使用者在研究流程操作，實際每日次數未知 | 歷史固定來源矩陣有未達門檻結果，現版未重新量測。 |
| 回測／持倉 | 個人研究與手動持倉操作，實際每日次數未知 | 本輪未找到足以排序的同版耗時。 |
| ML Shadow | 12/03 排程稽核列出台北 21:20 Shadow，12/04 自然執行頻率以同次收據為準 | 研究與 shadow 各自有資格邊界，本輪未取得可比較的同版耗時。 |
| Storage／Runtime | 查詢／診斷由使用者操作，實際每日次數未知 | 10/27 Storage Overview 曾在 4,000 個合成檔案上量測；目前正式資料與 Main 耗時未知。 |

來源與證據見[排程稽核](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md)及[營運測試索引](OPERATIONS_TESTING_QA_INDEX.md)。這些未知項目保留於後續選卡判斷。

## 重現與交接

受控執行器依序呼叫 `scripts/qa_b00_snapshot_full.py --source <既有 SQLite> --destination <新隔離根>/sqlite/twstock.db`，再呼叫 `scripts/qa_b00_benchmark.py --root <隔離根> --samples 30`。原 run 的 publication 重放命令與 Job 限制在本機 `output/tasks/backend-baseline-20261204/evidence/publication-replay/summary.json`；它校驗 run ID、重建列數以及兩份 captured 結果。Quick 來源 latest receipt 變更後，重放須改用固定同次原件，不能默認套用新 receipt。量測腳本和收據保留原始逐筆時間，準備、讀取與 Qt 呈現的時間邊界分開；本次未跑 Qt 繪圖。原始市場資料仍由原來源根維護，隔離快照保留於任務目錄。

固定時鐘版本追加 `--freeze-overview`。資料與 QA receipts 的固定版本分別為：Quick receipt SHA-256 `582230e26e55185d790596dddddc4cc4971131b169f42ba85172bf323aab4ba4`，Recommendation `a6301b90daca454167c25dda075536d7e0e9c55f05315a606654a61f73f0abdf`，Evidence `88e0601384edb17ce8fb73e1a4134af4246d9d459c5a643caf930fd539fad525`，Paper terminal `e9afe6ed4b16b9313994f4934465a51de38dca8f204e1c654fb11289bfa432d0`。這些 hash 錨定本輪所讀內容，原 latest 之後可能更新。

本次工作未執行正式 writer。自然 log、唯讀抽樣、受控隔離量測分別表示不同證據範圍；原始資料、log 或收據的現行保留與後續版本狀態需重新讀回。
