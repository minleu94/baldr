# 2330／2026-Q2 current-only 觀測與 T57 直接列回填（2026-11-15）

## 範圍與結論

以官方 MOPS T164 數值原件、XBRL row-code 原件及 EZSearch 公告事件建立 2330／2026-Q2 的 172 列 current-only observations，追加至正式 SQLite 的 `fundamental_current_observations`。其後依同期間官方 MOPS T57 中文合併財報 PDF，先寫入 137 列直接列，再補入一列經原件裁決符號口徑的 `7050`，並依附註十九映射補入 7 個資本公積項目，再依主表／現金流附表的明確合計式和代碼別名映射補入 12 列，並依報表代碼別名另補 2 列，再補 1 列英文 PDF 直接列示的毛利及 6 列現金流小計／重複現金映射；目前共 166 列位於 `fundamental_statement_items`。137+1 列使用 T57 direct source version，附註、主表合計及代碼映射各使用獨立 source version；皆綁定 T57 PDF 與上傳清冊雜湊，**不是**把後捕獲的 T164 回應冒充同期原件。其餘 6 列仍未寫入正式季報表，保留在 current-observation 研究列及原始稽核中。

正式 166 列依 `mops.t57sb01.statement_publication` 的官方上傳記錄及 `formal-availability.v2` 採用 `announced_date=2026-08-14`、保守 `available_date=2026-08-15`；品質為 `observed`。這表示正式基本面列自 2026-08-15 起可見，不表示它們在公告日盤中已可用。未重建或訓練 ML 競技場，固定 arena 包未變更。

數值來源捕獲於 `2026-11-14T21:28:56.019058Z`（台北時間 2026-11-15）；candidate 的 `numeric_available_date=2026-11-16`。EZSearch 公告事件時間 `2026-08-14T13:46:30+08:00` 與數值版本的本次成功讀取時間分開保存，沒有用公告鐘回填數值可得鐘。

## 來源與候選映射

- 原始研究候選：`output/tasks/nonml-data-completion-20261114/p2_2330_2026q2_batch_candidate_round3/20261115_p2_2330r3-sii-2330-2026q2/statement-pit-candidate.json`，SHA-256 `fccc7b4816957748e30a1da6bb8b2215180be63b23c29b8a99d530a35af607bc`；原始來源與公告事件收據由 Round3 manifest 綁定。
- Current-observation 候選：`output/tasks/nonml-data-completion-20261114/p2_2330_current_observations_candidate_v4/observations.csv`，SHA-256 `f606458c89ed5a9af86688ad7bf44dc48974d3ea74eaba8f531a66eee72927c7`；manifest 同時綁定原始 candidate SHA。value 逐列符合去除千分位逗號後的 `raw_value × value_scale`，172／172 個自然鍵唯一。
- 172 列包含 `balance_sheet` 57、`cash_flows_statement` 78、`income_statement` 37；單位為 170 列 `TWD`、2 列 `TWD_per_share`。
- 來源期別基礎為期末快照 57、年初至今累計 78、單季 37。現有 observation schema 沒有 `quarter_single` enum，故這 37 列映射為 `period_basis=unknown`；**全部 172 列均 `basis_verified=0`、`aggregate_feature_eligible=0`**。原始 basis、公告時間、row hash、content hash 及 availability-event hash保留在 source lineage 字串及原始 candidate JSON。
- 所有列的 `source_available_at` 使用 numeric source 的成功讀取時間；這是 current observation 時鐘，不是歷史公告版本可得時間。

## 受控寫入與驗證

- 使用 `scripts/apply_current_statement_snapshot.py` 的既有 `--apply` 路徑，目標限定為 2330／2026-Q2／指定 source version 的 172 個唯一 key，寫入 `fundamental_current_observations`。
- 寫入前正式庫同一 source version 為 0 列；該期現況 observations 為 161 列。writer 回報 `inserted_count=172`、`formal_statement_items_written=false`；寫入後該期現況 observations 為 333 列，正式 `fundamental_statement_items` 仍為 0 列。
- 寫入前 SQLite online backup：`F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/p2_2330_current_observations_write_v4/backup/twstock.before-current-statement-snapshot.sqlite`，4,227,637,248 bytes，SHA-256 `64880dcfbd126e66f74771a43cd6a650bf2f007f12ed8c18778204faee13b646`；writer 的備份 `quick_check` 通過。
- 172 列按候選逐欄讀回完全相同；正式 DB 寫入後 `PRAGMA quick_check=ok`。寫入後 DB 為 4,227,821,568 bytes，SHA-256 `b00dbbabe02112083b5616adc3ce8c10584304447b28a4a4e07174d0bf530d5a`。
- 專用 writer 的唯讀 review 為 `review_ready`；沒有執行 pytest、模型訓練或競技場包重建。

### T57 直接列正式回填

- 數值原件是 MOPS T57 `202602_2330_AI1.pdf`，9,323,383 bytes，SHA-256 `a9c56c17cba6ebd9aaaa0579c1e73eea53a14623e62916bbf26a1080107b78a3`；T57 清冊原件 SHA-256 `8bd5eee041686d46aabf39eaff8ac9bbd8edda4fe7c31c6c88369253f4aa7bdc`，列示上傳時間 `2026-08-14 13:59:44`（台北）、更正狀態「無」。清冊／PDF 原件與 Scrapling receipts 保存在 `.codex_task/tasks/nonml/gemini_official_sources_20261110/raw/p2_2330_2026q2/`。
- 只取 Round 2 `direct_verified` 且有逐列 PDF 語義核對的 137 列：資產負債表 41、綜合損益表 32、現金流量表 64。逐列 reconciliation 確認 137/137 的 row hash 與數值均對上 Round3 T164 candidate 及 projection-rebuilt crosswalk；137 列也全在 rebuilt crosswalk 的 138 個 `direct` 項目中。候選資料包與核對收據位於 `output/tasks/nonml-data-completion-20261114/p2_2330_q2_direct_t57_candidate_v1/`。
- 曾被 2026-11-10 source-row audit 判定脫離 projection 的 `candidate_disposition_table_172.json` **未用於本次選值或來源分類**。Round2 direct 集合沒有包含損益表 `7050`；初次回填時因 PDF 符號慣例差異排除，後續已依 T57 PDF 第 5 頁裁決並單列補入，詳下節。其他 34 列因合計、代碼別名、未獨立列示、零值／破折號或累計合計差異未寫正式表。
- 既有 `scripts/backfill_fundamental_statement_items.py` 唯讀 dry-run：`ready_for_apply=true`、137 筆、diagnostics=0、missing availability=0，預計品質 `observed=137`。正式寫入前限定期間自然鍵均無衝突；已建立 SQLite online backup，4,227,821,568 bytes，SHA-256 `c7843f7371fd43c2e32c3b2837f7a9cb3854f6676e62fdd4710e4fb78c763768`，backup `quick_check=ok`。
- 初次 writer 追加 137 筆後，正式讀回 137/137 的項目代碼、名稱、數值、公告日及可得日與候選完全一致；當時 `fundamental_statement_items` 共 1,645,692 列，其中舊資料 1,645,555 列為 `degraded`，初次 source version 的 137 列為 `observed`。初次寫後 DB `PRAGMA quick_check=ok`、4,227,932,160 bytes，SHA-256 `fa25518fc8e08cfed1e449f9b309a981a44dadc283d915a35d71c16075e20bbf`；後續新增的 7050 單列及最新全庫狀態見下節。
- 既有 `fundamental_current_observations` 本期仍有 333 列；本次追加的 T164 172 列仍全部 `basis_verified=0`、`aggregate_feature_eligible=0`，與 T57 正式列分開保留。

### `7050` 符號口徑裁決與單列追加

- Round 2 原先將 `income_statement:7050` 留在 `direct_sign_convention_diff`：MOPS T164 XBRL 的 `FinanceCosts` 概念以正費用值 `3,085,049` 千元表達，T57 中文合併損益表第 5 頁則以 `(3,085,049)` 千元列報。此差異是會計概念值與報表列報符號不同，不是金額不符。
- 重新目視核對 hash-bound 官方 PDF 第 5 頁，代碼 `7050`「財務成本（附註二二）」列在損益表「營業外收入及支出」下，2026-04-01 至 2026-06-30 單季欄為 `(3,085,049)` 千元。正式 statement item 依來源報表呈現值保存，因此採 `-3,085,049,000` 元；沒有使用 T164 的正值費用概念。
- 候選只含 2330／2026-Q2／income_statement／7050 一列，仍使用原 T57 PDF 與清冊 source version。dry-run 為 1 normalized row、0 diagnostics、0 missing availability、`observed=1`；寫入前自然鍵 0 列、全庫 `quick_check=ok`。
- 受控 writer 寫入 1 列；正式讀回值、名稱、日期、來源版本與品質皆相符。正式 period row count 137→138。新備份 4,227,932,160 bytes、SHA-256 `931886ab443dfb95e29dfa8226daf0151071fcbed54a8ff989ceba6773528962`；備份 `quick_check=ok` 且精確保留寫入前 137 列。寫後正式 DB `quick_check=ok`、4,227,932,160 bytes、SHA-256 `89711be7b90ff8837e13115dbd534bc7ec1edb78333c913c25934fffed0662f3`。候選、前置收據與讀回收據在 `output/tasks/nonml-data-completion-20261114/p2_2330_q2_direct_t57_candidate_v2/`。

### 附註十九資本公積七項映射回填

- 重新目視檢查官方中文 T57 PDF 印刷頁 27–28 的附註十九。原件直接列示股票發行溢價 26,726,501、公司債轉換溢價 8,891,257、合併溢額 22,800,434、實際處分子公司股權價差 8,411,566、子公司權益變動 4,093,999、關聯企業權益變動 271,072、股東捐贈 11,280、逾時未領取股利 105,684、限制員工權利新股 979,046（單位均為新台幣仟元）。附註末列資本公積總額 72,290,839。
- 依 hash-bound Round2 item-code／PDF identity crosswalk 對映 MOPS row code；其中 3210 = 股票發行溢價 + 公司債轉換溢價（35,617,758），3250 = 股東捐贈 + 逾時未領取股利（116,964），其餘五列各對應附註一個列示項目。七個映射值逐列與 172-row crosswalk 數值相同，合計 72,290,839，與附註總額相符。沒有從總額反推分項；候選明列每一個來源數字及加總式。
- 為保留 mapping 的界線，7 列使用獨立 source version `mops-t57-ai1-2330-2026q2-note19-mapped-v1`；此版本識別的是 T57 附註到 MOPS code 的映射方式，不表示另一份財報修訂。announcement/availability 維持 2026-08-14／2026-08-15。
- 既有 backfill writer dry-run 為 7 normalized rows、0 diagnostics、0 missing availability、`observed=7`；寫入前 2330/Q2 為 138 rows、7 個自然鍵皆無衝突，全庫 `quick_check=ok`。寫入後 7/7 精確讀回、期間共 145 列；正式 DB 與備份 `quick_check=ok`。備份 4,227,932,160 bytes、SHA-256 `d17876e874596981f6f08e96744dee3e358a5e8d93d70334fe676f9000c079dd`；寫後 DB 4,227,940,352 bytes、SHA-256 `8381d20e4aa01f9ca4ff14ee8f0ffec3040d4f7ab44462fdc2caca7696247a79`。前置、候選與讀回收據在 `output/tasks/nonml-data-completion-20261114/p2_2330_q2_capital_surplus_note_candidate_v1/`。

### 官方 T57 主表合計與代碼映射追加 12 列

- 以 hash-bound 官方中文 T57 PDF 第 4 頁的列示項目重算 5 個資產／負債合計（1470、1900、2200、2300、2600），並將 T164 3100「股本合計」對應 PDF 3110「普通股股本」；金額與已保管的 Gemini Round 2 identity crosswalk 完全相同。損益表 7020 依已核定公式合併外幣兌換利益 419,968 與其他利益及損失 65,162,613，得 65,582,581 千元。
- 現金流量附表第 8–9 頁新增 A32230、A32990、B07600、B09900、C01200 五個明確合計項目；每筆公式與來源列、頁碼記錄在候選 manifest。這五筆維持 `year_to_date` 六個月累計 basis，沒有轉成 Q2 單季數。
- 12 列採獨立 source version `statement-aggregate-mapped-v1`，和 direct／note19 mapping 分開。既有 writer dry-run 為 12 normalized rows、0 diagnostics、0 missing availability；寫入前期間 145 列、候選鍵零衝突、quick_check=ok。寫入後 12/12 名稱、數值、公告日、可得日、品質及來源版本精確讀回，期間共 157 列；正式庫及備份 quick_check=ok。備份 SHA-256 `6d7acd2e0d1c20200590663ff8f0b0f1cba15c337a8c6858b45bc792464cfa6f`，寫後 DB SHA-256 `5f6f3a8cd3a3b601899f12da1e33d8511cd9deb17f90e7f68b6f744b22d73443`。候選、前置與讀回收據在 `output/tasks/nonml-data-completion-20261114/p2_2330_q2_statement_aggregate_mapped_candidate_v1/`。current-only observations 維持 333 列未變。

### T57 明確列名對應的 2 個報表代碼映射

- 官方 T57 PDF 第 5 頁直接列示 `7190 其他收入`，Q2 單季金額 1,846,711 千元；T164 將同一項目編碼為 `7010`。PDF 第 8 頁「稅前淨利」六個月累計 1,550,229,773 千元，對應 T164 現金流項目 `A00010`，並與同期間損益表稅前淨利相同。`A00010` 保持 `year_to_date`，沒有轉成單季值。
- 兩列使用獨立的 `statement-code-mapped-v1` source version。writer dry-run 為 2 normalized rows、0 diagnostics、0 missing availability；寫入前期間 157 列、零鍵衝突、quick_check=ok。寫入後 2/2 名稱、數值、日期、品質及版號精確讀回，期間共 159 列；備份與正式 DB quick_check=ok。備份 SHA-256 `d732e012a2d2c73711c2515169ed8c3a88d3343e5823b09531e075ecf84c26f6`；寫後 DB SHA-256 `6c32d73bf8b30f0e9165c81a52fccc4ea59af71567e1debf66acd16c562db3ea`。候選與收據在 `output/tasks/nonml-data-completion-20261114/p2_2330_q2_statement_code_alias_candidate_v1/`。

### 英文 T57 直接毛利列與現金流小計映射

- Round 5 修正 `5900` 的早期分類：hash-bound 官方英文 MOPS T57 第 5 頁獨立列示 `GROSS PROFIT 860,310,695` 千元，等於收入 1,270,380,250 減營業成本 410,069,555；Q2 單季值已直接寫入，使用綁定英文 PDF SHA-256 `130a10e725e3a46a4a60645d5a5359662b8f97ee6772c852cc71cfc0a6643394` 的獨立 source version。T164 同期結構化 payload 仍未證實。
- 英文 T57 第 8 頁列出的現金流細項可重算 `A20010`、`A31000`、`A32000`、`A30000`、`A20000` 五個 YTD 小計；每個公式均逐項重算並與 Round 5 crosswalk 數值完全相同。這些是明確的衍生小計映射，不宣稱 PDF 有獨立小計行；`A23700` 的破折號沒有寫成零列。另將 `E00210` 對應到第 10 頁直接列示的期末現金 3,134,218,213 千元。六列保留 `year_to_date` basis，均使用獨立的 `cashflow-derived-mapped-v1` source version。
- `5900` writer dry-run 1/1、零診斷，寫入前期間 159 列／零鍵衝突；寫後 1/1 讀回、期間 160 列，正式庫與備份 `quick_check=ok`。其後六列現金流 writer dry-run 6/6、零診斷，寫前期間 160 列／零鍵衝突；寫後 6/6 讀回、期間 166 列，正式庫與備份 `quick_check=ok`。5900 備份 SHA-256 `c1eade3cd00400ef51ca31be905e1e775e2fa90b98b93a5e303dc84a1ed2e33d`、寫後 DB SHA-256 `30b5c50dc543b145167561d0c873a696ac913078e7f036789f4facddd00b3d96`；現金流批次備份 SHA-256 `c2bd855d12adf28ebf9471bd4c46fad700de545c060590678865e2f5bc0aa99c`、寫後 DB SHA-256 `2a08144fc266389c3569350dd0acc5477f369b14d134f594b085f2c7a47ec8c4`。兩組候選與收據分別位於 `output/tasks/nonml-data-completion-20261114/p2_2330_q2_gross_profit_en_pdf_candidate_v1/` 和 `output/tasks/nonml-data-completion-20261114/p2_2330_q2_cashflow_subtotals_en_pdf_candidate_v1/`。

## 與 Round 2 PDF 對照的逐列銜接

2026-11-15 將目前寫入的 172 列 candidate 與 Gemini Round 2 的獨立 PDF semantic audit 依 `statement_type + item_code` 做精確 join。172/172 個 key、TWD 數值及 `period_basis` 完全一致；14 列官方項目名稱不同，逐列雙名稱保留，沒有以名稱相似度合併或改值。可重現交叉表位於 `output/tasks/nonml-data-completion-20261114/p2_2330_crosswalk_reconciliation_v1/row_crosswalk.csv`，SHA-256 `a34108df56103b015ccc8bd80ccd76ad864468c38f63b6f36f70ec93e196ad66`；manifest 綁定目前 candidate 與 Round 2 CSV／summary 的雜湊。

Round 2 原始對照分類為：137 列 direct verified、7 列資產負債／損益合計、2 列代碼別名、17 列 PDF 無獨立列示、4 列零值／破折號差異、1 列符號慣例差異、4 列六個月累計現金流合計驗證。其後已用原件裁決並寫入 7050 符號差異，以及從 17 列無獨立主表列項中，以附註十九對映寫入 7 列資本公積細項；後續依官方 PDF 將 5 個資產負債合計、1 個股本代碼別名、1 個損益合計、1 個股利收取合計及 4 個六個月累計現金流合計寫入，附註十九另有 7 列資本公積映射；期間共 166 列正式項目，另外 6 列仍保留限制：4 個 T164=0/PDF破折號候選（3320、8317、A23700、B01500），以及兩個股數備忘項目（3998、3999）。小計公式映射與 5900 英文版直接列已另行核驗；其餘 6 列不以未披露值推定零。

2026-11-15 另以 Scrapling 取得 SEC EDGAR accession `0001046179-26-000541` 的 EX-99.1 官方合併財報附件（HTTP 200，4,841,971 bytes，SHA-256 `fc2d9fc8ae6e980b2acee2bc1ba53f17b1c9bfe6be2271e48ed3fe2ba9a98ac2`）。與既有 Round 2 列語義分類 join 後，172 列中 154 列的精確數值 token 出現在 SEC 附件全文；其中 137 列為既有 `direct_verified` 且都找到數值 token。此處是全文數值 token 命中，並非對 SEC 每一個 HTML statement row 重新做列級語義解析；其餘合計、別名、無獨立列示、零值／破折號及符號差異仍維持原分類。逐列研究 crosswalk 為 `output/tasks/nonml-data-completion-20261114/p2_2330_sec_6k_crosswalk_v1/row_crosswalk.csv`，SHA-256 `7cc5773ee51e219a9635beaf12ac020f1c08c5752cde3620a44f6778277187b8`；raw、Scrapling receipt 與 manifest 在相鄰 task output。

SEC filing detail 顯示接受時間 `2026-08-14 06:02:33 ET`，該時區時間換算為台北 `2026-08-14 18:02:33+08:00`。SEC 文件說明接受時間與文件首次可在 sec.gov 取得的時間不是同一個時間戳，且不保證上網延遲；因此這次 SEC 附件可作官方數值交叉核對，但不單獨提供精確的首次公開可得時鐘，也不回填 T164 HTTP response。這次研究沒有改動正式 DB、available date、basis/PIT 標記或競技場包。

## 限制與後續

正式資料目前涵蓋 166 個 T57 PDF 主表／附註／合計及代碼映射項目，仍不能代表完整 172 列季報候選已完成。其餘 6 列未進 `fundamental_statement_items`；T164 本身仍沒有 2026-08-14 同期 HTTP response，因此不得把正式 T57 PDF source version 宣稱為同期 T164 source version。current-observation 的 172 列仍維持 `basis_verified=0`、`aggregate_feature_eligible=0`。競技場固定 ZIP 未更新、模型未訓練；ML 消費若要納入季報仍須另行更新與驗證特徵資料包。
