# Forward outcome H10 到期補算（2026-11-15）

## 範圍與結果

Round 13 唯讀盤點找到 16 筆已成熟且身分完整的 `recommendation_included` 事件，事件日期為 2026-10-27 至 2026-10-30，均缺 H10 更新。以正式 `daily_prices` 的 14 檔股票、2026-10-27 至 2026-11-13 交易日 OHLC，對照 Scrapling 保存的交易所月行情：TWSE 13 檔與 TPEx 1569 各 14 個交易日，OHLC 共 784 個欄位逐欄吻合。1569 在 TWSE STOCK_DAY 無資料，改用 TPEx `tradingStock` 官方端點核對；TPEx 官方原件 HTTP 200，避免把錯市場端點當成有效來源。

| 事件日 | 代號 | H10 端點 | close-to-close forward return |
|---|---|---|---:|
| 2026-10-27 | 1225 | 2026-11-10 | 0 bp |
| 2026-10-27 | 1232 | 2026-11-10 | -63 bp |
| 2026-10-27 | 1235 | 2026-11-10 | -31 bp |
| 2026-10-27 | 1452 | 2026-11-10 | -459 bp |
| 2026-10-27 | 1471 | 2026-11-10 | -1,187 bp |
| 2026-10-27 | 1526 | 2026-11-10 | -647 bp |
| 2026-10-27 | 1532 | 2026-11-10 | -548 bp |
| 2026-10-27 | 1536 | 2026-11-10 | -1,650 bp |
| 2026-10-27 | 1582 | 2026-11-10 | -1,326 bp |
| 2026-10-27 | 1590 | 2026-11-10 | -702 bp |
| 2026-10-28 | 1316 | 2026-11-10 | -1,411 bp |
| 2026-10-28 | 1560 | 2026-11-11 | -1,937 bp |
| 2026-10-28 | 1569 | 2026-11-10 | +556 bp |
| 2026-10-29 | 1201 | 2026-11-12 | -405 bp |
| 2026-10-30 | 1201 | 2026-11-13 | -1,292 bp |
| 2026-10-30 | 1526 | 2026-11-13 | +122 bp |

受控 dry-run 16/16 可計算，沒有缺進場價、端點價或未成熟事件。正式 producer 只以 exact event IDs、`windows=(10,)`、`data_as_of_date=2026-11-13` 與完整 cohort identity 更新既有列：16 updates、0 creates，run `20261114T205632818572Z`，狀態 `passed_with_warnings`。正式 SQLite `PRAGMA quick_check=ok`；精確讀回 16 列均為 `ready / degraded`，報酬與端點日期已核對。

正式列保留 `corporate_action_source_not_ingested` 與 `trading_restriction_source_not_ingested`。來源 bundle `formal_source_contract_eligible=false`，availability unknown、PIT/training eligibility=false；因此這批不是 ML 樣本或可成交績效證據。沒有重建固定 arena bundle，也沒有訓練模型。

## 可追溯收據

- dry-run、來源對照與 Scrapling TWSE 原件：`F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/outcomes_h10_round13_dryrun/`
- Scrapling TPEx 1569 原件及收據：`.../outcomes_h10_round13_dryrun/official_sources/tpex_1569/`
- 寫入前 SQLite backup：`F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/outcomes_h10_round13_dryrun/backup/twstock_before_h10_round13.db`；4,227,637,248 bytes；SHA-256 `ff83d4644775e88c4ecf946a6bf80e42abc891819fa8d54bb646c4cec923aa88`；來源與備份 `quick_check=ok`。
- 正式 writer、source observations 與讀回收據：`F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/outcomes_h10_round13_apply/`
- 工作紀錄：`output/tasks/nonml-data-completion-20261114/task.json`
