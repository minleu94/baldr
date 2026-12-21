# Paper 逐筆結算（選項 A）設計規格與對平契約（2026-12-21）

> **狀態**：**設計規格完成，待 Owner 核准後實作**。`2026-12-21` 既有批次仍走選項 B（`missed_session_no_fill`）；現行正式 EOD 維持整包 fail-closed，未改變帳務行為。

## 1. 背景與問題

`1418`（東華）已於 `2026-12-08`、`12-10`、`12-14`、`12-15`、`12-21` 五次因當日僅零股成交（例如 12/21 全日 22 股、17 筆）、`daily_prices.open` 為 `NULL`，在 [paper_daily_execution_producer.py](../../data_module/paper_daily_execution_producer.py#L4437-L4452) 觸發整包 `PaperExecutionProducerError: daily_prices.open:1418 is missing`，拖累同批其他有正常整股開盤價的標的無法結算。

## 2. 兩類錯誤嚴格分界（不得混淆）

| 情境 | 判定條件（必須全部成立） | 處置 |
|---|---|---|
| **單筆無可成交開盤價**（`confirmed_no_tradable_open`） | 1. SQLite `daily_prices` 讀取成功且同日**整體市場交易日已驗證為開市**。<br>2. 該股票於 `execution_date` **有官方列**或官方原始行情收據可證明為「零成交／僅盤後零股無整股開盤價／官方暫停交易」。<br>3. `reference_date` 收盤價與流動性（成交量 > 0）已完整通過核對，且 `source_hash`、`identity`、`clock` 無異常。 | 僅將**該筆訂單**標記為 `no_fill`（`reason_code="confirmed_no_tradable_open"`、`filled_shares=0`、`gross_amount=0`、`commission=0`、`tax=0`）；其餘有正整股開盤價的標的依規則正常撮合。 |
| **來源故障／資料不完整／不可區分**（`source_failure_or_incomplete`） | 1. DB 缺檔、SQLite 錯誤、缺 `reference_date` 收盤或流動性列。<br>2. 找不到該股 `execution_date` **官方列**且無官方暫停／下市原件佐證。<br>3. `open <= 0` 或非有限值、`reference_price` 不符、`future`/`clock`/`identity`/`hash` 異常。 | **整包 fail-closed 阻擋**，不得降級為 `no_fill`，維持既有 `PaperExecutionProducerError`。 |

## 3. 帳務與資金約束規則（嚴格 `Decimal`／整數股）

1. **禁止裸 `float`**：全部價格、金額、手續費、證交稅、滑價與現金餘額維持 `Decimal` 量化（`MONEY_QUANTUM`）或整數最小單位。
2. **賣單先行、資金不得預支**：
   - 先結算賣單；若賣單標記 `no_fill`：
     - 原持倉**全數保留**（股數、平均成本與持倉 ID 不變）。
     - 釋放現金為 **`0`**。
   - 後結算買單；買單可用現金僅包含**期初現金 + 已成交賣單淨入帳金額**。若因賣單 `no_fill` 導致可用現金不足，買單必須依既有排序規則縮減至可買整股／零股單位或拒絕（`insufficient_cash_due_to_unfilled_sell`），禁止透支或假設賣出款已到帳。
3. **重跑冪等性**：
   - 每筆 `no_fill` 訂單亦寫入明確狀態紀錄（綁定 `portfolio_id`、`decision_date`、`execution_date`、`source_file_hash`、`symbol`、`side`、`reason_code`）。
   - 重跑相同批次時，既有已結算的成交與 `no_fill` 紀錄均**不可重複入帳**；若輸入雜湊變更則拒絕覆寫。
4. **獨立對平公式**（每批執行完成後強制驗算）：
   - `ending_cash == starting_cash + sum(sell_net_proceeds) - sum(buy_total_cost)`
   - `ending_shares[sym] == starting_shares[sym] + sum(buy_filled_shares[sym]) - sum(sell_filled_shares[sym])`
   - `sum(no_fill_orders.filled_shares) == 0` 且 `sum(no_fill_orders.fees_and_taxes) == 0`
   - 成交筆數、未成交筆數與阻擋筆數三者之和精確等於原凍結訂單總筆數。

## 4. 最小程式改動計畫（待核准後才動手）

1. 在 `data_module/paper_daily_execution_producer.py` 的行情讀取階段新增 `no_tradable_open_symbols: dict[str, str]`（僅收錄符合第 2 節第 1 列的標的與佐證理由），不放寬任何 `source_failure_or_incomplete` 例外。
2. 在撮合／帳本組裝階段對 `no_tradable_open_symbols` 產生 `status="no_fill"` 的零金額訂單列，套用第 3 節資金約束與對平斷言。
3. 保留既有 `--legacy-whole-batch-fail-closed` 退路；若需回退可立即切回。

## 5. 隔離驗證測試矩陣（上線前必過）

- `1418` 有當日列、僅 22 股零股成交、`open=None`，同批 `1325` 有正常開盤價 → `1418` `no_fill` 留倉、`1325` 正常成交，現金與持倉對平。
- 賣單 `1418` `no_fill`、買單 `1536` 依賴該賣出款 → `1536` 受可用現金約束縮減或拒絕，不產生負現金。
- DB 缺某股 `execution_date` 整列（無官方暫停原件）→ 維持整包 fail-closed 阻擋。
- 同一批重跑兩次 → 現金、持倉、費稅、成交與 `no_fill` 筆數完全一致（無重複入帳）。
- 與現有 `persist_missed_session_disposition` 不衝突：整批皆 `no_fill` 且跨日時仍保留稽核紀錄。
