# TWSE 產業指數 69 日來源對帳與單列修正（2026-11-15）

## 範圍與結果

以 Gemini Round 7 保存的 TWSE `MI_INDEX_IND` 原始回應與 Scrapling 收據核對 2026-07-30 至 2026-11-10 的 69 個交易日。對每個日期，選用 HTTP 200、原件 SHA-256 相符且 `stat=OK` 的原始回應；23 個最初被重新導向的日期採用同意圖的成功 retry 原件。共核對 7,107 個官方價格／報酬指數列，其中 5,037 列能精確映射至正式 `industry_indices`；0 個來源鍵缺列，僅一個資料值不一致。

唯一差異是 2026-07-30 `鋼鐵類指數`：官方原件的收盤指數為 116.76，漲跌、漲跌點數與漲跌百分比均為 `--`；資料庫原值為 `116.76 / + / 0.0 / NULL`。在寫入前備份後，只將該列的 `漲跌`、`漲跌點數` 改為 `NULL`，收盤指數和既有 `漲跌百分比=NULL` 保持不變。精確讀回為 `116.76 / NULL / NULL / NULL`，正式 DB `PRAGMA quick_check=ok`。

此對帳使用事後保存的歷史原件，不宣稱首次可得時間、PIT 或正式來源用途接受。未改 69 日期以外資料，未重建 arena 固定包或訓練模型。

## 2017-05-01 休市日異常列清理

後續檢查發現 `industry_indices` 在 2017-05-01 保存了 67 個指數名稱列，但同日期 `daily_prices` 與 `market_indices` 均為 0 列。TWSE 官方 `MI_INDEX` 歷史端點 HTTP 200 回應標題指向 `106年05月01日 價格指數`，各資料表均為空；TPEx 官方 2017 休市表列明 May 1 (Monday) 為 Labor Day。這支持該日不是市場交易日，該日期的產業指數列不應留在正式資料表。

在正式寫入前，將 67 列逐列匯出並雜湊，確認正式表當前資料與候選完全一致；先建立 SQLite 備份，再只刪除日期 `20170501` 且六欄完全相符的 67 列。結果為 `industry_indices` 214,525→214,458 列、該日期殘留 0 列；備份與寫後 `PRAGMA quick_check=ok`。未更動其他日期或資料表。這是歷史資料校正，不推定 PIT 或來源資格。

- 官方 TWSE 原件：`output/tasks/nonml-data-completion-20261114/industry_index_20170501_cleanup/twse_mi_index_20170501.json`，HTTP 200，SHA-256 `b7cc78bb9ce21c82fd857c80d8341ba9f8d3dd663a5da302543c4ab64ad57022`。
- 官方 TPEx 休市表原件：`output/tasks/nonml-data-completion-20261114/industry_index_20170501_cleanup/tpex_holiday_schedule_2017.html`，HTTP 200，SHA-256 `7752845ea86d8193a744934f03e2da0f99507988d503f96f479774f11010c4a9`。
- 67 列逐列候選 CSV SHA-256：`1bae2c32d23ce423e36898f82da92ef367485ac0d5cb8dc0a94d910c2126ec20`；正式清理收據位於 `industry_index_20170501_cleanup/write_receipt.json`。
- 寫入前備份：`industry_index_20170501_cleanup/backup/twstock_before_20170501_industry_cleanup.db`，4,260,413,440 bytes，SHA-256 `28d82cf93b86e6849382f859d217f52ad28fef1b7d549f0f6c16bdf7f8257dc2`。

## 可追溯收據

- 官方原件、HTTP receipts 及逐列對帳摘要：`F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/industry_index_20260730_correction/official_indices_crosscheck_summary.json`
- 2026-07-30 官方原件 SHA-256：`8bcec65cb05905f368c3bec72d156b467954eeba45ef4b71c6711d1a849c0fd1`；來源收據 `http_status=200`。
- 寫入前 SQLite 備份：`F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/industry_index_20260730_correction/backup/twstock_before_20260730_steel_index_correction.db`；4,227,637,248 bytes；SHA-256 `70fdd1a93a4c3a51f90c7897d3b64c3eade014aeb36a3dacdb7f14af6a1995fd`；來源與備份 quick_check 均為 `ok`。
- 精確更新前後列與正式 DB 讀回：`F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/industry_index_20260730_correction/write_receipt.json`。
- Gemini 原始收據目錄：`.codex_task/tasks/nonml/gemini_official_sources_20261110/raw/p4_benchmarks_identity/mi_index_ind_daily/`。
