# B08 回測：日期別名與 next-open 撮合

**日期修復狀態：已完成定向驗證；本段不是效能 Gate。** B00 隔離 SQLite 的 2330、6488 價格均有有效、唯一、遞增的日期索引，但來源表另含全空的舊 `Date` 欄。原四均線 executor 將該空欄傳入因果指標日期檢查，兩股均回報「含無效日期」而無法產生訊號。後文另記 next-open 撮合優化。

修正只在 executor 已驗證日期索引後，移除全空的 `Date`、`date`、`trade_date`、`trading_date` 別名；部分缺值的日期欄仍須通過原檢查。沒有填補日期、變更成交時間、分數或交易規則。新增回歸修正前為 1 failed／1 passed，修正後四均線、既有保存重開、因果指標、回測時間線與唯讀來源合計 **65 passed**，executor mypy 無錯。程式來源 hash 已改變，既有保存件保留原來源身分，不重寫舊證據。

在同一隔離 SQLite 快照、固定策略與日期下，以修復後 executor 對照舊／新技術日期解析各三次：2330 有 21 筆成交、6488 有 18 筆，缺資料代號保留失敗結果；每股完整 report 的正規化摘要分別相同。2330 舊／新中位數約 0.159／0.158 秒，6488 約 0.151／0.161 秒；樣本太少，不能宣稱效能改善。這不是修復前後結果等價（修復前原本失敗），也不是正式績效、投資建議或 PIT 資格。

隔離 DB 在量測前後 SHA-256 為 `ab29498fef5468f11c929dc97e492eac4707d5f68b43fecb98866f889ed88d4e`。本機原始失敗及診斷在 `C:/Users/archi/.codex/visualizations/2026/12/06/01a24aec-7d46-7a50-b34c-1639a22e68e9/` 的 `b02-b08-bench-qa/b08_backtest.log`、`b02-report-benchmark/b08_date_debug_results.json`、`b08-ma-red-qa/summary.json`；修復後回歸與原始對照在 `b08-ma-green-qa/summary.json`、`b02-report-benchmark/b08_backtest_probe_results.json`。Job 均自然排空。

## 12/08 next-open 撮合逐列讀取

`BrokerSimulator._run_next_open` 原先每個交易日都由 pandas 建立一個 `Series`。現在對一般、欄名唯一且均為字串的標準 DataFrame，以原 `iterrows` 使用的同一份 `frame.values` 逐列提供欄位查詢；只在當前列判斷訊號、開盤、風控與成交，不預算後續列、不快取跨次行情或結果。重複欄名、非字串／多層欄名、DataFrame 子類，或 pandas `iterrows`／開盤讀取函式被替換時，仍走原 `iterrows`。legacy 同日收盤模式沒有改動。

合成對照逐欄核原 `Series` 與新讀取的數值型別；另對缺價、停牌、零量、nullable、Decimal、大整數、重複欄及無成交資料，以四種成本／風控／部位設定精確比較成交、現金、逐日權益與診斷，取消仍在同一列停止。定向與相鄰時間線、成交限制、Decimal 保存、四均線及 W 底回歸合計 **146 passed**；`broker_simulator.py` 的 scoped mypy 通過。另以合成行情實際執行 BacktestService，再透過研究保存與新 service 重開，逐欄核對權益、現金、持倉及交易表。第一次保存測試的行情只形成未結清部位，未覆蓋完整成交；調整合成行情後通過，兩次收據均保留。測試使用隔離資料，不授正式績效或 PIT 資格。

以同一 5,178,478,592-byte 隔離 B00 SQLite 快照、固定四均線策略與 2023-01-03～2026-12-04 區間，三個新程序各交錯執行原 `iterrows`／新讀取六次。兩股分別有 21／18 筆成交，缺資料代號維持原失敗結果；每個程序內兩模式的完整報告摘要一致，三個程序同股摘要亦一致。

| 獨立程序 | 2330 總耗時中位數：原→新 | 6488 總耗時中位數：原→新 |
|---|---:|---:|
| 1 | 165.119→107.406 ms | 166.868→114.673 ms |
| 2 | 159.046→100.791 ms | 158.864→103.832 ms |
| 3 | 159.249→102.603 ms | 162.381→101.483 ms |

兩股的端到端中位數分別改善約 35%–37% 及 31%–38%；每程序各模式僅六筆，不作跨程序 p95。另一次同程序資源探針中，兩股原／新每次讀取量中位數均分別為 5,009,608／4,874,440 bytes，寫入量中位數均為零；CPU 中位數分別由 156.25 ms 降為 93.75／101.56 ms，受 Windows 時間解析度限制。兩模式結束時工作集範圍重疊，整個程序 peak working set 為 215,416,832 bytes；該 peak 混合兩模式，不能據此宣稱各自峰值記憶體差額。

隔離 DB 在三程序開始前及結束後完整 SHA 均為 `ab29498fef5468f11c929dc97e492eac4707d5f68b43fecb98866f889ed88d4e`；量測時 broker source SHA-256 為 `cb16a73147756be4b196a9d4593fd43e5acb05be81bf76924819f08ffc8c3517`。新的保存件應記錄修改後來源身分，既有保存件不重寫。原始樣本、輸出 hash 與受控收據在本機上述目錄的 `b02-report-benchmark/b08_product_broker_run0{1,2,3}.json`、`b02-report-benchmark/b08_product_broker_resource_run01.json`、`b08-product-broker-benchmark-qa/summary.json`、`b08-product-broker-resource-qa/summary.json` 與 `b08-broker-persistence-qa/summary.json`、`b08-broker-persistence2-qa/summary.json` 與 `b08-broker-final-qa/summary.json`。這不是自然使用頻率、完整 Main、固定 EXE 或正式交易驗收。
