# Round6 官方季報 PDF 直接列項回填（2026-11-15）

## 範圍與結論

### 2026-11-15 AIA 欄位順序複核 v5：17 列追加

- 對 v4 留下的 20 列候選用官方 PDF 報表期別標題及同列代碼／數值順序複核；17 列在 current-period 欄位唯一，3 列維持隔離（1326／2024-Q2 為比較期及稅基歧義；1314／2024-Q4 的 0.07 為停業部門 EPS 子項）。17 列均確認 PDF、Scrapling 收據、T57 crosswalk 與上傳時鐘，並重算金額單位；寫入前自然鍵均為空。
- 新增 17 列，涵蓋 1597、1219、1714、1201、1314、1538、1339，期間為 2024-Q2 至 2026-Q1。`announced_date` 保留中文主 PDF 上傳日；`available_date` 使用英文附件 T57 上傳日翌日。Evidence index SHA-256 `c7d6fb55fd6e0e77d2d86a326a91196904926cfa85f09f3b5325b4f4637aceee`；candidate CSV SHA-256 `5343ad7badb0beb2b31e1b44cba16c1a226ec53461ba9ba0830ca5eb68a3d49e`。
- 受控 writer 單一交易新增 17 列，12/12 欄位逐列精確讀回 17/17；正式表由 1,703,124 增至 1,703,141，`observed` 由 57,569 增至 57,586，Round6 累計正式列增至 57,420，`quick_check=ok`。正式收據在 `output/tasks/nonml-data-completion-20261114/round6_alias_aia_column_order_v5/formal_write_receipt.json`。
- 寫前快照為 4,260,728,832 bytes、SHA-256 `fef612c14ae5a69f86eea22de34682c9e7a707023cbaba60622aecf377d2aef6`，備份與正式 DB `quick_check=ok`。驗證新快照後輪替最舊一份；完整 DB 快照仍為 3 份，總計 12,782,112,768 bytes。只讀檢查不建立完整資料庫副本。T57 時鐘不推定 T164 歷史 PIT；固定 arena 未更新、未訓練模型。
- owned runner receipt 確認 child exit code 0、Job 無存活 PID、handle 關閉及 mutex 釋放。外層 runner 印出含中文日誌時遇到 Windows cp1252 編碼例外並回傳 1；正式 writer receipt 與 DB 讀回均另行核實成功，沒有重跑 writer。

### 2026-11-15 AIA 金額欄位幾何複核：19 列追加

- 重新檢查 v3 稽核中 39 列「代碼行有候選值、但未命中當期金額欄」項目。舊程式以金額欄標題中心固定 32 pt 半徑定位；依同一行數值 token 到最近 `AMOUNT` 標題中心重新判欄後，19 列唯一落在期別對應的當期金額欄，另 20 列落在比較欄或仍無法唯一定位，繼續隔離。逐筆核對英文 T57 PDF hash、Scrapling 擷取收據、中文主 PDF／英文附件官方上傳時間與代碼行；不使用 OCR 或公式推算。
- 新增 19 列（1110、1339、1524、1563、1597；涵蓋 2024-Q4 至 2026-Q1）。`announced_date` 保留中文主 PDF 上傳日；`available_date` 使用英文附件 T57 上傳日翌日。Evidence index SHA-256 `72dea4323fcc3380ef2ac59933f0ff8a9e28ec80575f91a0c186e044632aa19c`；candidate CSV SHA-256 `d98f7260385a1ab8e6864e16bd2de7e9d36206b3dd1ba26df2870a604c1fdaf2`；正式 source version `mops-t57-round6-alias-aia-geometry-v4|evidence_index_sha256=72dea4323fcc3380ef2ac59933f0ff8a9e28ec80575f91a0c186e044632aa19c`。候選自然鍵與正式表既有鍵衝突為 0。
- 受控 writer 單一交易寫入，12/12 欄位逐列精確讀回 19/19，`quick_check=ok`；正式表由 1,703,105 增至 1,703,124，`observed` 由 57,550 增至 57,569，Round6 累計正式列增至 57,403。收據位於 `output/tasks/nonml-data-completion-20261114/round6_alias_aia_geometry_v4/formal_write_receipt.json`。
- 寫前快照為 4,260,720,640 bytes、SHA-256 `8e74f4b765e3b2d3101145b9f4b56697412f437a48afab637c156c76ddf3d7a9`，backup 與正式 DB `quick_check=ok`。建立新快照並驗證後輪替最舊一份；完整 DB 快照仍為 **3 份**。只讀檢查不建立完整資料庫副本。英文 PDF 時鐘只證明引用版本可得，不推定 T164 歷史 PIT；固定 arena 未更新、未訓練模型。

### 2026-11-15 candidate-only AIA 幾何列：提交後補驗收

- 以官方英文 T57 PDF 幾何、列上代碼、當期金額、唯一跨季代碼映射及 Scrapling/hash-bound custody，對 1312／2024-Q4 與 1563／2025-Q4 產生 102 列候選（97 列符號一致、5 列按 PDF 列報符號）。候選 CSV SHA-256 `cd365dbe7fa1afebe0c4b0532a54b784ca592a69852733a2bbcca82a1eb1f383`；evidence index SHA-256 `2934f67834427eed80bf1ea01c4ae4aa5e24551a870acf40eb68a95061f99b76`。
- 受控 writer 已在單一交易提交 102 列；原程序隨後因讀回程式把 SQLite tuple 當具名欄位而退出（exit code 1），所以當時收據未完成。事後唯讀逐筆比對候選全部 11 個插入欄位及 source version：102/102 完全一致、同版本總數 102、重複／缺列 0；正式表由 1,703,003 增至 1,703,105，`observed` 由 57,448 增至 57,550，正式 DB `quick_check=ok`。這是提交後補驗收，並非原 writer 當時成功退出。
- 寫前快照 `round6_candidate_only_aia_audit_v1/twstock.db.pre_round6_candidate_only_aia_v1.bak` 為 4,260,663,296 bytes、SHA-256 `a53bc013aaa6137b4ccf961aa535c39f2e5249f95759560a47656f460962a6dc`，建立時 `quick_check=ok`。建立並驗證該快照後輪替一份最舊快照；目前保留 **3 份完整資料庫快照**，總計 12,781,973,504 bytes。後續只讀檢查不建立完整 DB 副本；正式批次共用一份寫前快照並在驗證後輪替，使完整快照維持 3 份。
- T57 PDF 可得時間只描述 PDF 版本，不推定歷史 T164 PIT。固定 arena 未更新，未訓練模型。事後核對收據在同目錄 `formal_write_receipt.json`；原始 writer 終止資訊保留於 `.codex_task/tasks/nonml/root/single_owned_qa_34bc3fceb0dc49c2a64d1bacb1ef71d7/receipt.json` 與 `stderr.log`。

本次依 Gemini Round6 B2 交付的 2024-Q2 至 2026-Q2 官方季報原件，先將可直接對帳且具穩定科目代碼的 **52,335 列**追加至正式 `fundamental_statement_items`，再將有 exact-name/code 與 PDF 相反符號 token 證據的 **1,793 列**按 PDF 列報符號追加。兩批涵蓋 936 個 `official_data_reconciled` 公司／季度鍵；候選來自推薦與模擬投組名單，不等於全市場歷史完整母體。

這些列是各自被引用的 MOPS T57 PDF 版本資料。T57 清單上傳時間只能證明該版 PDF 可取得，**不能推定同日 T164 結構化回應可取得，也不代表歷史 T164 PIT 已完成**。未重建 ML arena、未訓練模型、未改動 arena package。

## 候選範圍與語義

- Round6 B2 共 1,197 鍵（133 個標的 × 9 季）；936 鍵官方報表與 PDF 完成對帳。另 215 鍵維持 candidate-only，46 鍵 not-applicable，不在本次寫入範圍。
- 官方鍵的 PDF reconciliation 類別計數：`direct` 60,285、`direct_with_sign_convention_difference` 2,869、`code_alias` 5,192、`aggregate_subtotal` 4,966、`zero_vs_dash` 9,152、`unprinted_or_note_only` 74,028。這些列仍依各自語義處理，沒有一律升格。
- 初始 canonical direct 掃描有 **3,330 列**缺穩定科目代碼或標為 `UNMATCHED`；後續有 14 列唯一名稱映射並通過 PDF 同列核對後新增，235 列確認正式表已存在完全相同名稱和值，剩餘 **3,081 列**仍隔離。原始隔離清單保留於 `isolated_unmapped_direct_rows.csv`。
- 正式候選 52,335 列：資產負債表 15,176、綜合損益表 8,195、現金流量表 28,964。相同報表列項只保留一種 canonical basis：資產負債表為期末點值；損益表 Q1–Q3 為單季、Q4 為全年累計；現金流量表為當期累計（Q1 為單季）。basis 留存於 evidence index，不與累計值重複寫入。
- `TWD_thousand` 乘以 1,000 正規化為 TWD；`TWD_per_share` 保持原值。`announced_date` 使用該列引用 PDF 中最晚的官方上傳日期，`available_date` 保守延至次一日。

## 來源與來源時間核對

- 936 個官方鍵的主中文 PDF 均存在，並以 Round6 SHA manifest 或該檔 Round6 source manifest 雜湊核對；包含 Round6 key summary 未填主 PDF SHA 的 1440／2025-Q4，實際檔案由 Round6 manifest 綁定。
- 936 鍵均可在 Round5 已核驗的 MOPS T57 公司清單找到完全相同的 PDF 檔名與上傳時間；共使用 167 份清單，檔案雜湊符合 Round5 hash manifest。核對錯誤為 0。
- 寫入列的 `evidence_index.csv` 逐列記錄報表 basis、科目代碼、數值、列項所引用 PDF 名稱／SHA、MOPS 清單路徑／SHA 及上傳時間。該 index SHA-256 為 `f282b7d4edc9e7ad5f3e56911f17c90cf6e91cc3d4ae3171fd7e0e3cfcc75403`；正式 source version 為 `mops-t57-round6-pdf-direct-v1|evidence_index_sha256=f282b7d4edc9e7ad5f3e56911f17c90cf6e91cc3d4ae3171fd7e0e3cfcc75403`。
- 候選 CSV SHA-256：`e937170c762776554e6305bbdbb66a3f32668cebae3c60e02afc8b14c31bd35d`。完整產物位於 `output/tasks/nonml-data-completion-20261114/round6_direct_statement_pdf_v1/`。

### PDF 列報符號差異

- Round6 對帳將 2,869 列標為 `direct_with_sign_convention_difference`；其中 canonical basis 下有 1,793 列具穩定代碼、`exact_name_and_val`，且 `reconciliation_detail` 記錄在對應 PDF 主表頁找到精確相反符號數值。另 274 列 canonical rows 因代碼缺失／`UNMATCHED` 或非 exact code mapping 而隔離，位於 `round6_sign_convention_pdf_v1/isolated_sign_rows.csv`；另有 802 列替代／重複 basis 未選作正式列。
- 只對上述 1,793 列使用「PDF 顯示值 = T164 值 × -1」；單位換算仍為 `TWD_thousand × 1,000`。每列 evidence index 同時保留 T164 值、PDF 相反符號證據文字、列報值、PDF/listing SHA 與可得日。index SHA-256 `64919a7c5121cbf019c59a088357fd5161d99d5fc5b6459681172aa8b5af26a6`；candidate CSV SHA-256 `c6f465798ed6b5c9aacc5b9ce9e0160b3e5f442643c92b93aea5a25e87553109`。
- 符號批次寫入前 1,698,056 列；備份位於 `round6_sign_convention_pdf_v1/twstock.db.pre_round6_sign_v1.bak`，4,257,972,224 bytes，SHA-256 `a3a5de0a42f0d71ef0cf1f9089f60e2fb7ca9ef3e95bdb9996cdb8938fe43591`，備份 `quick_check=ok`。正式列新增 1,793，逐列讀回 1,793/1,793，寫後 `quick_check=ok`；收據在 `round6_sign_convention_pdf_v1/formal_write_receipt.json`。

### Canonical 符號差異 alias 補核

- 對 274 列原 canonical sign isolation 再檢查，其中 39 列有穩定代碼且屬 `alias_name_and_val`；另 3 列為 backtrack／name-only 方法。逐一要求官方 PDF 同一報表行出現相反符號數值與匹配列名，42 列均無同列命中，仍隔離；其餘 232 列缺碼或 mapping 方法不足，未放寬代碼條件。未新增正式列。

### 官方 PDF 同列精確代碼別名

- 對 Round6 `code_alias` 列只採用 `alias_name_and_val` 方法，且要求科目名稱與數值在同一官方 T57 PDF 報表行可核對；共 2,372 列通過，另 1,430 列因同列證據、穩定映射或股數語義不足隔離。候選逐列回連 Round6 原始 reconciliation，並驗證 PDF 與 T57 listing SHA manifest。
- 正式資料只寫入有穩定 item code 的 canonical basis；`TWD_thousand` 轉為 TWD，per-share 保留原值。evidence index SHA-256 `5e8ac2ae6adc4cf8ad47f3b9e5b940a758a90fd2cf0073a29468ffaae4d74519`；候選 CSV SHA-256 `cf476c2871e086817b9eb88bd92ede74b75421ee8e84e7a719d632156b345eb9`；產物位於 `output/tasks/nonml-data-completion-20261114/round6_alias_pdf_candidate_v1/`。
- 寫入前 1,699,849 列，候選自然鍵 2,372 個唯一且與既有表重疊為 0。備份 `twstock.db.pre_round6_alias_v1.bak` 為 4,258,951,168 bytes、SHA-256 `d03d958135311d2bce9b611124eaf468b0b6ee1ef2ae731b831b2994ba41c7dd`，備份 `quick_check=ok`；正式表增至 1,702,221 列，逐列讀回 2,372/2,372、寫後 `quick_check=ok`，收據位於 `formal_write_receipt.json`。
- 原 1,430 列隔離 alias 中，有 798 列帶官方 AIA/AIB 英文 PDF 附件。先後以大小寫不敏感的頁面標題辨識、科目代碼、來源值、金額欄位置及原解析期間 basis 對帳，共 308 列（298 損益表、10 資產負債表）在正確當期金額欄命中；其餘 490 列未通過，繼續隔離。
- 剩餘 490 列中，321 列在英文報表頁找不到相同科目代碼，130 列雖找到代碼但列上金額不同，39 列只在非當期金額欄出現同值；另 632 列沒有列出英文附件。這些列維持隔離，不用相似科目名或錯期別數值補寫。
- 英文附件若與中文主文衝突，仍以中文版本為準；本批僅在英文附件中科目代碼及正確期間金額欄直接命中時，才用作掃描中文列的補充證據。
- 308 列使用英文附件自身的 MOPS 上傳時間，`available_date` 保守設為上傳日次日；`announced_date` 保留主中文 PDF 上傳日。候選逐列核對 Round6 原解析、官方 T57 crosswalk、Round6 hash manifest 與 Scrapling 收據，沒有推定同期 T164 的歷史可得時間。v1 的 182 列 evidence index SHA-256 `f48da642424aab2f5395ced2d06b8340d7a9f7424ded7d487b1743e73a8988c3`、candidate SHA-256 `beb390cbad4a8815c176b1c24ab5142ba00908a86ba7b1ab05c29e44feed44d0`；v2 新增 126 列 evidence index SHA-256 `af9614a9f266d8672b788c728a056393c2ad74dc43b11cf38ad25eb1c2ca0ade`、candidate SHA-256 `b487a8e09e962d3064f70690117f6db002c8029996495cde2476ada137f8f08e`。產物與正式收據分別位於 `round6_alias_aia_audit_v1/` 與 `round6_alias_aia_audit_v2/`。
- v1 寫入前正式表 1,702,243 列，新增 182 列後為 1,702,425；v2 寫入前為 1,702,425 列、自然鍵衝突 0，新增 126 列後為 1,702,551。v2 備份 `twstock.db.pre_round6_alias_aia_v2.bak` 為 4,260,311,040 bytes、SHA-256 `a7ce5d5871c983cc57a812baac554a3c502ff49324e0d578ffc4fd8b251b4dfa`，備份與正式 DB `quick_check=ok`；v2 逐列讀回 126/126。`observed` 共 56,996 列。
- Round6 目前正式新增共 57,420 列（52,335 direct、394 唯一名稱映射 direct、1,793 精確符號差異、34 缺碼符號幾何列、2,372 中文同列 alias、344 英文附件代碼／金額同列 alias、7 sign-label alias、37 aggregate；另含兩個較早 PDF source-clock 版本及 102 列 candidate-only AIA 幾何列）；另有 1,086 列 alias 仍隔離（471 列有英文附件但未達同列／正確期別門檻，615 列沒有英文附件）。PDF 版本時鐘仍不等於 T164 歷史 PIT；固定 arena 未更新、模型未訓練。

### 缺碼 direct 列的唯一名稱映射

- canonical direct 缺碼列原有 3,330 筆。全市場同名唯一映射初掃得 249 列同時通過 PDF 同列名稱／數值；其中 235 列當時已在正式表完全相同，另 14 鍵（1326／2025-Q4）已追加。後續改用同公司、同報表類型、同中文名稱跨季度唯一代碼映射，辨認出 1,089 個已由正式表完全涵蓋的鍵，並找到 7 個新鍵通過同列證據；其餘 2,234 列仍因映射或 PDF 證據不足隔離。
- 14 列候選 index SHA-256 `8b1b0c3aa2466c984b60d8952fe31a66df7449a9a1ebd0e77d6b5e6781d69a41`，candidate CSV SHA-256 `ee18930c0d661e9436a2a0aa01cbe7ad6cf6e01877909a3f25c00a0b5f614a92`；完整掃描索引位於 `round6_direct_unmapped_pdf_candidate_v1/`，正式候選與收據位於 `round6_direct_unmapped_pdf_formal_candidate_v1/`。
- 寫入前 1,702,222 列。備份 `twstock.db.pre_round6_direct_unmapped_v1.bak` 為 4,260,208,640 bytes、SHA-256 `1d60d2cbd69a7e47090cd7a0f62961da61a85ab561eb4cbb17ac8054017370b4`，備份 `quick_check=ok`；新增 14 列，14/14 exact readback，寫後 `quick_check=ok`。

### 同公司跨季度的缺碼 direct 補回

- 在前述全市場名稱映射後，進一步以同一公司、同一報表類型、完全相同的中文科目名，從其他官方季度建立代碼映射。2,283 列取得唯一映射；其中 1,089 個自然鍵在本批寫入前已於正式表以相同名稱和值完整存在（包含前一批已新增的 14 列），本批再新增 7 列，其餘 direct 缺碼列仍隔離。
- 7 列包含 1326／2025-Q4 資產負債表 4 列，以及 1515、1802／2026-Q1 綜合損益表 3 列。Evidence index SHA-256 `89e6a525b8b6731863ce86807e2ac89be39f38ca2f19de4f8fcbeb9dc8b56b67`；candidate CSV SHA-256 `a396de5614adbd2bdda5b798a143b3b9af079defa4af8d54c36dab0527d9b7e1`。
- 寫入前 1,702,236 列；備份 `twstock.db.pre_round6_direct_issuer_map_v1.bak` 為 4,260,220,928 bytes、SHA-256 `5c91f0a303634d54dc1dddb0a90a076d0e4ea1683bda512dd6448ad57209fbbf`，備份與寫後 `quick_check=ok`；7/7 exact readback，正式表增至 1,702,243 列。資料仍為 PDF-bound，不推定同期 T164 PIT。

### 合計／小計列的 PDF 同行驗證

- 對 4,966 個官方 `aggregate_subtotal` reconciliation rows，依 canonical basis、穩定科目代碼及官方 PDF 同一報表行同時命中列名與數值逐筆掃描。只有 3490／2025-Q4 資產負債表 `3200 資本公積合計` 一列通過；PDF 列示 344,954（TWD thousand），原始公式證據為 9 + 344,945 = 344,954。其餘 4,910 canonical rows 隔離（4,852 無同列命中、53 映射／方法不足、5 股數列），另有 55 個非 canonical basis 未納入候選，不因此判定來源數值錯誤。
- 唯一候選 natural key 與正式表無衝突；PDF/listing SHA manifest 與逐列同名同值核對通過。候選 index SHA-256 `0ae5f5f93378847bab7d07cdfefd6a904b972cdf26da66f52a96c2010594f40b`，candidate CSV SHA-256 `d45983bd53523d7727f3404ba9c02c27b9998144aa81eee910448a7f88af1898`。
- 寫入前 1,702,221 列；備份 `twstock.db.pre_round6_aggregate_v1.bak` 為 4,260,208,640 bytes、SHA-256 `50d79f8ee28b08cfda360cc4c96c181b23173a6ceffce359ff967c76020851af`，備份 `quick_check=ok`。正式新增 1 列、逐列讀回 1/1，寫後 `quick_check=ok`；收據位於 `formal_write_receipt.json`。Round6 累計 PDF-bound 正式列為 56,515，正式表共 1,702,222 列。
- 英文附件延伸後，aggregate subtotal canonical 隔離由 4,910 降至 4,877 列；初次保留的 53 列方法／映射不足、5 列股數及 55 個非 canonical basis 仍維持隔離。

### 現金流合計列的英文附件核對

- 對 1,211 列帶官方 AIA/AIB 英文附件、具有 exact code/name/value 的 canonical aggregate 候選，逐頁比對英文科目名稱、精確金額及當期欄位；只有 33 列通過，全部為現金流量表，另 1,178 列未找到同列英文名稱與金額證據並維持隔離。
- 33 列每筆都有已解析的 `exact_name_and_val` 科目映射及 `Exact T164 CF intermediate subtotal identity`，英文 PDF 同一報表列名稱和數值相同，數值為兩欄現金流表的左側當期累計金額。AIA/AIB 為中文主文的英文翻譯；若兩版衝突，以中文主文為準。未以公式推算或 OCR 補寫。
- 使用英文附件自身 MOPS 上傳時間，`available_date` 保守設為次日；`announced_date` 保留主中文 PDF 上傳日。逐列驗證 Round6 reconciliation、T57 crosswalk、PDF SHA manifest 與 Scrapling 收據。Evidence index SHA-256 `7bb9d7b24338614c512997f7bda18df362bdc202972d264758436a3ed61431ea`；candidate CSV SHA-256 `c4b4665f425384edc4a72a4babbc902ccec2557e9dc7b991c9171490a1ffa84e`；產物及正式收據位於 `output/tasks/nonml-data-completion-20261114/round6_aggregate_aia_audit_v2/`。
- 寫入前正式表 1,702,551 列、自然鍵衝突 0。備份 `twstock.db.pre_round6_aggregate_aia_v1.bak` 為 4,260,372,480 bytes、SHA-256 `19eea0e8f85104d2dfdd0423f46f6731b075ff72cfd72e77096d4321aa9b2507`，備份與寫後 `quick_check=ok`；新增 33 列，逐列讀回 33/33，正式表增至 1,702,584 列、`observed` 共 57,029 列。Round6 累計新增 56,863 列，其中 aggregate subtotal 共 34 列。PDF 發布時鐘仍不等於 T164 歷史 PIT，固定 arena 未更新、模型未訓練。

### 英文附件跨行科目名稱追查

- 為避免 PDF 排版換行造成漏抓，對上述 1,211 列英文附件候選另做跨最多三個相鄰文字行（基線間距不超過 16 pt）掃描；仍要求完整英文科目名稱、精確數值及現金流當期金額欄一致，且官方 PDF SHA、Round6 manifest 與 Scrapling 擷取收據吻合。不使用 OCR 或公式推算。
- 找到 35 列匹配，其中 33 列已由前批正式寫入；只新增 2 列：1410／2024-Q4 `A20000 Total adjustments` = -28,143,000 TWD、1410／2025-Q4 同項 = 50,540,000 TWD。兩列均為兩欄現金流量表最左側當期累計金額，中文主文仍優先於英文譯本。
- 新批 source version `mops-t57-round6-aggregate-aia-pdf-v2|evidence_index_sha256=8b868f133267c9403f0cfea60f3decc06ca1c2217b212ef13eced8eb65d3dfc5`；evidence index SHA-256 `8b868f133267c9403f0cfea60f3decc06ca1c2217b212ef13eced8eb65d3dfc5`，candidate CSV SHA-256 `a0677dd679fd9091ecb8a563237f7b18e7b726f33b7c7a48bc72d974d9e1b035`。產物與正式收據位於 `output/tasks/nonml-data-completion-20261114/round6_aggregate_aia_audit_v3/`。
- 寫入前 1,702,584 列，排除已存在自然鍵 33 筆後無新鍵衝突。備份 `twstock.db.pre_round6_aggregate_aia_v2.bak` 為 4,260,413,440 bytes、SHA-256 `1f40e548b30d63ae6740772a72d2aa8de1e7269b6e5358d6a227ba595f883fe9`；備份與寫後 `quick_check=ok`，新列 2/2 精確讀回。該批正式表達 1,702,586 列、`observed` 57,031 列；Round6 累計新增 56,865 列、aggregate subtotal 36 列，canonical aggregate 隔離為 4,875 列。PDF 發布時鐘不代表 T164 歷史 PIT；arena 未更新、模型未訓練。

### 中文 PDF 跨行小計追查

- 對先前 4,910 個 canonical aggregate 隔離列中具 exact code/name/value 的 4,805 列，改以官方主中文 PDF 逐份掃描整份主表頁，而非只比對同一抽取文字行；必須同時命中穩定科目代碼、完整中文科目名稱（允許 PDF 省略名稱中的括號補充語）、精確數值及正確當期欄。每份 PDF 均核對 Round6 PDF SHA manifest、Scrapling 擷取收據及 Round5 MOPS T57 清單檔名／上傳時間與 hash。不使用 OCR。
- 只有 1609／2025-Q1 現金流量表 `A20000 調整項目合計` 通過，當期欄為 132,009（TWD thousand）。其餘 4,799 列未通過；另 5 列來源雜湊／收據不一致，均保持隔離。
- 稽核 CSV SHA-256 `89ead27351a76f2882812b7a9cb59b11395740f8d745bdbdaea71e93f26d4658`；正式 evidence index SHA-256 `75aacd00d4610df2e3dbb295073b85496311a883a8c21546d06ac178b5e581bf`、候選 CSV SHA-256 `eefb995734472c00ddf2abc582831359bccd24eaf87aac6046c2d1a053a4ba02`。產物位於 `output/tasks/nonml-data-completion-20261114/round6_aggregate_cn_wrapped_audit_v1/` 與 `round6_aggregate_cn_wrapped_candidate_v1/`。
- 寫入前正式表 1,702,586 列，自然鍵衝突 0；唯一候選以官方中文 PDF 第 9 頁／科目代碼／名稱／當期金額逐行定位，Round5 T57 primary PDF 清單記錄的上傳時間為 `2025-05-14 15:43:45 +08:00`，`announced_date=2025-05-14`、保守 `available_date=2025-05-15`。備份 `twstock_before_round6_aggregate_cn_wrapped_v1.db` 為 4,260,413,440 bytes、SHA-256 `6bb81cca6710a1b856118c3dd79e1dc702735d27bda3bcb415c4bfa881613250`；備份與正式 DB `quick_check=ok`，1/1 精確讀回。正式表增至 1,702,587 列、`observed` 57,032 列；Round6 累計新增 56,866 列、aggregate subtotal 37 列，canonical aggregate 隔離降至 4,874 列。仍不推定 T164 歷史 PIT，arena 未更新、模型未訓練。

### 缺碼 direct 列的英文附件跨季度代碼映射

- 從同公司、同報表類型、完全相同中文列名跨 Round6 季度可唯一映射代碼，且先前中文 PDF 同列掃描未命中的候選中，對 1,336 列有唯一中文名稱映射的項目檢查官方 AIA 英文附件。只接受英文標籤（由該公司同報表同代碼的其他季度官方列取得）與精確數值同列，且數值位於正確當期金額欄；官方英文 PDF SHA、Scrapling 擷取收據、Round6 hash manifest、Round5 T57 官方清單檔案 hash 與上傳時間均逐鍵相符。不使用 OCR 或公式推算。
- 首輪 1,224 列有可核對的英文附件與唯一英文標籤；177 列唯一命中，其中 147 列資產負債表、30 列損益表，涵蓋 9 個代碼、全為 2025-Q4。另 19 列有多重匹配、1,028 列沒有同列名稱／當期值匹配；另 29 列英文標籤不唯一、83 列沒有英文附件，全部維持隔離。
- 新增 177 列正式列均由同公司跨季 exact-中文名唯一映射代碼，再由官方英文 PDF 同列英文名稱與數值核對。`announced_date` 使用主中文 PDF 官方清單上傳日；`available_date` 保守使用英文附件上傳日翌日。這只證明 PDF 版本可得，不推定 T164 歷史結構化資料可得時間。
- 稽核 CSV SHA-256 `1e9bd290f0c8ac0a57fe08f04b92d5e9080a733b331729c57f72ed556e4be6e8`；evidence index SHA-256 `3f42ae8e67d4c3fd77fc9de9a1a830de6062e8e37daab7c9de5a5cb420bf886e`；candidate CSV SHA-256 `e2cbea51ed3bc76b14d0a7c40b0aa768e769424621c2c128dd83734767369b8c`。產物與正式收據位於 `output/tasks/nonml-data-completion-20261114/round6_direct_missing_aia_audit_v1/`。
- 備份 `twstock.db.pre_round6_direct_missing_aia_v1.bak` 為 4,260,417,536 bytes、SHA-256 `59fc7b39708c2cdf55cabafa12cc8f5bf3d99594a80a008da0cab15a9c3dc7bd`，備份 `quick_check=ok`；寫入前正式表 1,702,587 列、寫後 1,702,764 列，177/177 精確讀回，寫後 `quick_check=ok`、`observed` 57,209 列。Round6 累計新增 57,043 列，其中缺碼 direct 唯一名稱映射共 198 列；direct 缺碼仍有 2,057 列隔離。固定 arena 未更新、模型未訓練。

### 會計括號負數抽取補查

- 複核首輪 AIA 文字層時發現 PyMuPDF 將會計負數 `(...)` 的左括號獨立抽成 token，首輪正規化未辨識 `29,385)` 等尾括號 token。補充解析時要求同一列同一高度、數字左方 80 pt 內有獨立 `(` token，再將數值解讀為負數；其餘代碼映射、PDF／收據雜湊、列名與當期金額欄條件不變。
- 追加 2 筆唯一列：1201／2025-Q4 損益表 `7000 營業外收入及支出合計` = -29,385,000 TWD；`8361 國外營運機構財務報表換算之兌換差額` = -62,042,000 TWD。首輪 177 列已核為正式表相同資料，不重複寫入；另有 2 列新成多重匹配，與原 19 列一起隔離。修正後總稽核為 179 列唯一命中、21 列多重命中、1,024 列未找到正確列值；另 29 列標籤不唯一及 83 列無英文附件維持隔離。
- v2 稽核 CSV SHA-256 `338628c4f065ca9be1df37a6ae38ee5996afe6d8bb1fac0eddf28facde3324cf`；candidate CSV SHA-256 `5519e8a3b48d8daea01d01e7d1d417fcf7ad6ed57add3d1576becdd275496283`；evidence index SHA-256 `653240411e93a53635b939d81d74f3105167ae56b263517844a43cc19abf9620`。產物與寫入收據位於 `output/tasks/nonml-data-completion-20261114/round6_direct_missing_aia_audit_v2/`。
- 備份 `twstock.db.pre_round6_direct_missing_aia_v2.bak` 為 4,260,528,128 bytes、SHA-256 `c1ab9332f100acdc69fc0333439d7b48e55985f092554a845ced89c4763d8da5`；備份與寫後 `quick_check=ok`，2/2 精確讀回。正式表由 1,702,764 列增至 1,702,766 列、`observed` 57,211 列；Round6 累計新增 57,045 列，其中缺碼 direct 唯一映射共 200 列，仍有 2,055 列 direct 缺碼隔離。固定 arena 未更新、模型未訓練。

### AIA PDF 重複標籤矩形去重

- v2 剩餘的多重匹配中，有些是 PDF 文字層對同一個科目標籤回傳多個重疊矩形，並非多個金額列。v3 以「同頁、同當期欄中心、數值文字矩形完全相同」去重；數值文字座標不同的候選仍列為歧義，不採用。
- 去重後共有 198 個唯一列項命中，1,024 列未匹配，仍有 2 列真正歧義、29 列英文標籤不唯一、83 列無 AIA 附件。扣除先前已寫入或已由正式資料完全覆蓋的 181 個鍵後，本批新增 17 列（13 資產負債表、4 損益表），涵蓋 2025-Q4 與 2026-Q1。AIA 英文標籤由同公司同報表同代碼的 Round6 官方列建立；每筆仍須英文標籤與精確數值落在正確當期欄，並核對 PDF、Scrapling 收據、Round6 manifest 與 Round5 T57 清單雜湊。
- 稽核 CSV SHA-256 `aa51298a381af43be32a53cb136d7f6692d7de1a18c13863854e9623bf696e6a`；candidate CSV SHA-256 `9b2faabcc0dfd49c55a8ac37749e945375d16800e8f9cb84d397f98abfb9453`；evidence index SHA-256 `9d27e7f882f0c5c521f4304c1129a64e54f17e8a73ecd243be6d6c214094d4f9`。產物與正式收據位於 `output/tasks/nonml-data-completion-20261114/round6_direct_missing_aia_audit_v3/`。
- 寫入前正式表 1,702,766 列、候選自然鍵衝突 0。備份 `twstock.db.pre_round6_direct_missing_aia_v3.bak` 為 4,260,528,128 bytes、SHA-256 `68a9d834de212c02b49ae50ca1e5159208861d904590a371474c9bdc12735817`，備份與正式 DB `quick_check=ok`；新增 17 列，17/17 精確讀回。正式表增至 1,702,783 列、`observed` 57,228 列；Round6 累計新增 57,062 列，其中缺碼 direct 唯一映射共 217 列，仍有 2,038 列 direct 缺碼隔離。PDF 發布時鐘不代表 T164 歷史 PIT；固定 arena 未更新、模型未訓練。

### PDF 幾何同列復核補回一筆

- `no_same_pdf_line_label_and_value` 隔離項目中，另以 PDF 字詞座標核對 1101／2025-Q4 資產負債表一列。官方英文 T57 PDF 第 8 頁的 `Financial assets at fair value through profit or loss` 與 `1,694,895` 位於相同基線（垂直差 0 pt）；Round6 中文列名稱「透過損益按公允價值衡量之金融資產－流動」在同公司同報表其他 8 季均唯一映射至 item code `1110`。
- T57 listing 記錄英文附件於 2026-04-30 18:48:38（台北）上傳；`announced_date=2026-04-30`、`available_date=2026-05-01`。來源金額 1,694,895 TWD thousand 轉為 1,694,895,000 TWD。來源 PDF、listing、字詞座標、跨季代碼核對與 SHA-256 綁定於 `output/tasks/nonml-data-completion-20261114/round6_pdf_row_geometry_v1/`。
- 寫入前正式表 1,702,783 列、自然鍵衝突 0、`quick_check=ok`；備份 `twstock.db.pre_round6_pdf_row_geometry_v1.bak` 為 4,260,532,224 bytes，SHA-256 `8c7b28cbc56c2030f1e1e4ba0fbf7c646b825520e61bdcf7462194cb68afa267`，備份 `quick_check=ok`。正式新增 1 列，逐欄精確讀回 1/1，正式表增至 1,702,784 列，寫後 `quick_check=ok`。PDF 版本發布時鐘不代表歷史 T164 首次可得時間；固定 arena 未更新、模型未訓練。

### 同 PDF 幾何列批次補回四筆

- 同一官方英文附件第 8 頁再核對 4 列：`1120` 透過其他綜合損益按公允價值衡量之金融資產－流動、`1136` 按攤銷後成本衡量之金融資產－流動、`1150` 應收票據淨額、`1170` 應收帳款淨額。各列英文標籤與金額分別在同一 PDF 基線，中文名稱在同公司同報表其他 8 季均唯一映射至相同代碼；TWD thousand 轉為 TWD。
- 4 列來源、頁面座標、官方附件／T57 清單雜湊與代碼映射保存在 `output/tasks/nonml-data-completion-20261114/round6_pdf_row_geometry_v2/`。寫入前正式表 1,702,784 列、候選自然鍵衝突 0、`quick_check=ok`；備份 `twstock.db.pre_round6_pdf_row_geometry_v2.bak` 為 4,260,532,224 bytes，SHA-256 `db5ae368351ea7c93806327fe318f869f56b51dbe83a428016f7cdf98437a431`，備份 `quick_check=ok`。新增 4 列、4/4 精確讀回，正式表增至 1,702,788 列，寫後 `quick_check=ok`；`observed` 為 57,233 列。T57 PDF 上傳時間只證明此 PDF 版本，並未推定歷史 T164 首次可得時間。
- 其後只讀掃描同公司同季其餘資產負債表候選：51 列中排除 24 個已存在自然鍵、4 個頁內重複金額及 1 個負值；另 22 列的金額在對應報表頁只出現一次，英文列名與金額同基線，且中文列名跨季代碼唯一。正式候選含 `1180/1210/130X/1517/1535/1550/1760/1840/2100/2110/2126/2130/2230/2280/2540/2550/2570/2580/3200/3300/3400/31XX`，逐列證據在 `round6_pdf_row_geometry_v3/`。
- v3 寫入前正式表 1,702,788 列、自然鍵衝突 0、`quick_check=ok`；備份 `twstock.db.pre_round6_pdf_row_geometry_v3.bak` 為 4,260,536,320 bytes，SHA-256 `b2b53bf8af06042854ad721df56e03337aa94af3aad36c4cd16e61072a17d621`，備份 `quick_check=ok`。新增 22 列、22/22 精確讀回，正式表增至 1,702,810 列，寫後 `quick_check=ok`；`observed` 為 57,255 列。
- 另於同報告損益表頁 9 與綜合損益頁 10，以相同規則核實 8 筆：`4000/5000/6100/6200/6300/6900/7100/8720`。頁內金額重複、負值、跨季代碼不唯一或標籤未與值同基線的項目均未採用；這 8 筆在頁面金額唯一、英文列名和值同基線、中文列名跨季代碼唯一且正式自然鍵不存在。證據位於 `round6_pdf_row_geometry_v4/`。
- v4 寫入前正式表 1,702,810 列、候選自然鍵衝突 0、`quick_check=ok`；備份 `twstock.db.pre_round6_pdf_row_geometry_v4.bak` 為 4,260,552,704 bytes，SHA-256 `b42d4186a55df61100b8a482002f987050db9d67b41ac6a609236363c98ef83b`，備份 `quick_check=ok`。新增 8 列、8/8 精確讀回，正式表增至 1,702,818 列，寫後 `quick_check=ok`；`observed` 為 57,263 列。
- v5 在同公司同季現金流量表頁 13–15 新增 28 列正值資料，包括營業調整、營運／投資／籌資活動及期末現金列；每列英文標籤與精確金額同基線、金額在所引報表頁唯一，中文列名跨季映射代碼唯一。產物位於 `round6_pdf_row_geometry_v5/`。寫入前正式表 1,702,818 列；備份 `twstock.db.pre_round6_pdf_row_geometry_v5.bak` 為 4,260,556,800 bytes，SHA-256 `7b8c9409d5275406eadf755c065957414b66d78b1b813ed6f7414b848a6b7715`，備份 `quick_check=ok`；新增 28 列、28/28 精確讀回，正式表增至 1,702,846 列，寫後 `quick_check=ok`。
- v6 另新增 29 列負值現金流資料；每列 PDF 明確以括號列負值，且符號、標籤、金額同基線，金額頁內唯一並且 item code 跨季唯一。歧義候選（包括重複數字、跨列標籤或代碼不唯一）繼續隔離。產物位於 `round6_pdf_row_geometry_v6/`。寫入前正式表 1,702,846 列；備份 `twstock.db.pre_round6_pdf_row_geometry_v6.bak` 為 4,260,577,280 bytes，SHA-256 `f71a04daff62bb3864c7d54dde10321e1b2450c582521e33c8b4d5f01ede4b87`，備份 `quick_check=ok`；新增 29 列、29/29 精確讀回，正式表增至 1,702,875 列，寫後 `quick_check=ok`；`observed` 為 57,320 列。
- v7 將同一 PDF 幾何流程套用至中興電（1513）2025-Q4 資產負債表，核實 47 列。每列英文科目與金額同基線、金額於所引報表頁唯一、中文名稱跨季唯一映射代碼；官方英文 PDF 於 2026-04-28 15:51（台北）上傳，`available_date=2026-04-29`。產物位於 `round6_pdf_row_geometry_v7/`。寫入前正式表 1,702,875 列、候選自然鍵衝突 0；備份 `twstock.db.pre_round6_pdf_row_geometry_v7.bak` 為 4,260,593,664 bytes，SHA-256 `fd15c2b564b152d84c1f04991bed9ce40597a42bd85b3871a4e4caa28db6444b`，備份 `quick_check=ok`。新增 47 列、47/47 精確讀回，正式表增至 1,702,922 列，寫後 `quick_check=ok`；`observed` 為 57,367 列。
- v8 延伸至中興電（1513）2025-Q4 綜合損益表，7 列英文標籤／金額同基線且跨季科目代碼唯一。產物位於 `round6_pdf_row_geometry_v8/`；寫入前正式表 1,702,922 列。備份 `twstock.db.pre_round6_pdf_row_geometry_v8.bak` 為 4,260,622,336 bytes，SHA-256 `78c358740969412fc600fffb302a612a34ee1593aa5a779f890a6e86b39b8552`；備份與寫後 `quick_check=ok`，新增 7 列、7/7 精確讀回，正式表增至 1,702,929 列，`observed` 為 57,381 列。
- v9 延伸至同一公司的 2025-Q4 現金流量表，31 列同基線標籤／金額及唯一科目代碼通過核對。產物位於 `round6_pdf_row_geometry_v9/`；寫入前正式表 1,702,929 列。備份為 4,260,622,336 bytes，SHA-256 `ae3e6697e21d66ca85a2d269c95702557cb28be6801685dd0cc97e46b85c0de2`；備份與寫後 `quick_check=ok`，31/31 精確讀回，正式表增至 1,702,960 列，正式資料庫唯讀統計 `observed` 為 57,405 列。Round6 列數為 57,239；v8/v9 均只依 T57 PDF 上傳時間，不推定 T164 歷史首次可得時間。

### 缺碼符號差異列的英文標籤別名幾何複核 v1/v2

- 對原 274 列 canonical sign isolation 中帶缺碼項目，沿用唯一同公司／同報表／同中文列名跨季代碼；再檢查官方英文 T57 PDF 主表當期金額欄。只接受目標代碼、同代碼英文標籤的明確同義列名，以及精確反號金額同處一個視覺列；官方 PDF、Scrapling 收據、Round6 hash manifest 與 Round5 T57 清單逐份核對，不使用 OCR 或公式推算。
- v1 新增 16 列；v2 再新增 18 列，涉及 1201、1219、1437、1504、1532 的 2025-Q4 損益表。v2 幾何稽核 CSV SHA-256 `5587c15fc0859021029c2ed762765d9545f8c9366257a1bbb54f7c59c6cc21cf`；evidence index SHA-256 `fb2972b5d25228724e421699c588c9e69234816707d0651bbf52afddf2248d34`；candidate CSV SHA-256 `a81db5a4de069940b8b27de6c60285e179ec299585eaf1a8baf3a399e6d43b0f`。產物位於 `output/tasks/nonml-data-completion-20261114/round6_sign_label_alias_audit_v2/`。
- v2 寫入前正式表 1,702,976 列、`observed` 57,421 列、自然鍵衝突 0。寫入前線上備份為 4,260,646,912 bytes，SHA-256 `bac2ccc238969bc530b6e61053d7ef026e6aafe6da02661cfcd9f64f6ad25bf0`，備份與寫後 `quick_check=ok`；18/18 精確讀回，正式表增至 1,702,994 列、`observed` 57,439 列。Round6 累計新增 57,273 列，canonical sign isolation 降至 240 列。T57 PDF 發布日只證明 PDF 版本可得，不推定 T164 歷史首次可得時間；固定 arena 未更新、模型未訓練。
- 按 Owner 備份上限，寫入前輪替最舊的任務基準快照，並保留最近回復點與新寫入前快照；目前本任務完整 DB 快照共 5 份。輪替清單見 `output/tasks/nonml-data-completion-20261114/backup_rotation_20261115.json`。


### Sign-label alias v3/v4 與合併正式批次

- v3 從跨季度同公司／同報表／相同中文名稱的唯一代碼映射候選中，逐列要求官方 PDF 同一幾何行的英文標籤、當期反符號金額、PDF/listing hash、Scrapling receipt 與來源時鐘一致；7 列通過。v4 對其餘 22 列重核後沒有新增安全候選：2 列與 PDF 明列代碼衝突，5 列只有同值而列名無法唯一映射，其餘未達同列或名稱條件。
- 合併批次另納入 1522／2026-Q1 的兩個較早官方 PDF source-clock 版本（8316、8710）。該 PDF 第 7 頁直接列出科目代碼和值；上傳時間為 2026-05-13，保守 `available_date=2026-05-14`。原有同值的 2026-07-09 版本保留，沒有覆寫或改早其時鐘。
- 單一受控交易新增 9 個正式列版本（7 個 sign-label alias + 2 個較早 source-clock versions）。`fundamental_statement_items` 由 1,702,994 增至 1,703,003；`observed` 由 57,439 增至 57,448；Round6 累計新增 57,282，canonical sign isolation 由 240 降至 233，direct 缺碼隔離仍為 1,861。9/9 精確讀回；正式 DB 與寫前線上備份 `quick_check=ok`。候選 CSV SHA-256 `25b0ba4b8edcf112819b33e965194f63bc05799e3145d88dfd6e1a3405ba1f7d`；evidence bundle SHA-256 `c9c9b253cd0b06ba5e803741fdc226e47eb81c0ab21a6dbc90a70d000dcd9a6f`；write receipt SHA-256 `3c3ecef65bc3f982299f1f141b4097f846cf8ff9490d5db407b2341c1575ef9a`。
- 寫前快照 `round6_formal_batch_20261115/twstock.db.pre_round6_formal_batch_v1.bak` 為 4,260,663,296 bytes，SHA-256 `1c55119830213a3f051bd71de9f032e8b8aacecf7fd332fbfe68d181349225bb`。T57 PDF 時鐘不證明 T164 同期可得時間或 PIT；未更新 arena、未訓練模型。
- 本輪將資料根目錄與任務輸出中的完整 SQLite 快照由 20 份輪替至 3 份（另有正式運作中的 active DB），淘汰 18 份、回收 70,001,922,048 bytes。最新保留快照包含本批寫入前快照；目前 C 可用 131.96 GiB、F 可用 249.79 GiB。後續正式批次採「先淘汰最舊一份，再建立一份」；唯讀稽核不建立資料庫備份。輪替清單及逐檔資料見 `output/tasks/nonml-data-completion-20261114/backup_rotation_20261115.json` 與 `storage_audit_20261115.json`。

## 備份、正式寫入與讀回

- direct 批次寫入前 `fundamental_statement_items` 為 1,645,721 列、`PRAGMA quick_check=ok`；候選自然鍵 52,335 個唯一，與既有正式表自然鍵重疊為 0。
- 寫入前 SQLite online backup 位於 `output/tasks/nonml-data-completion-20261114/round6_direct_statement_pdf_v1/twstock.db.pre_round6_direct_v1.bak`，4,227,969,024 bytes，SHA-256 `d8d229816e797daf3d3a64c7a84a7c1c8cb4de89c01854bba5c95204e2933a8b`；備份含基本面列 1,645,721，備份 `quick_check=ok`。
- 專用 writer 以單一交易新增 52,335 列。正式表由 1,645,721 增至 1,698,056；同一 source version 精確逐列讀回 52,335/52,335，所有候選欄位一致；寫後 `PRAGMA quick_check=ok`。收據在 `formal_write_receipt.json`。
- 符號差異批次後正式表再增至 **1,699,849 列**，其中 `degraded=1,645,555`、`observed=54,294`；這包含既有 2330／2026-Q2 的 166 列及本次 Round6 54,128 列。兩種 source version 分開保存。
- 第一次 writer 嘗試在正式表寫入前因 SQLite 暫存鍵表的隱式交易而中止，未寫入正式列；修正交易邊界後重用並驗證同一份前置備份，再完成正式批次。

### 缺碼 direct 的兩筆重複標籤裁決

- 在 3,330 筆 canonical direct 缺碼列中，v4 仍有兩筆 AIA 英文 PDF 多重命中。重新檢視既有 Round6 原件，不重新下載 PDF，也沒有建立額外原始資料副本。
- 1219／2025-Q4 損益表 `8500 本期綜合損益總額`：PDF 第 15 頁有兩處同名、同值 `(565)`；第一處與列印代碼 `8500` 同基線，第二處是歸屬段落後重複呈現的總額。只採有明確代碼的主表列，記為 `-565,000 TWD`。
- 1436／2025-Q4 資產負債表 `3110 普通股股本`：PDF 第 7 頁 `Ordinary shares` 與 `1,941,518` 同列。第二次模糊命中其實是 `Advances on ordinary shares` 的子字串，掃描幾何還把下一列 `Total share capital` 的相同金額錯配給它；此列不採用。最終值為 `1,941,518,000 TWD`。
- 兩列均核對同公司、同報表、同中文名稱的跨季唯一代碼映射；官方 T57 中英文 PDF、檔案收據、Round6 hash manifest、Round5 issuer listing hash 與期間均一致。保守可得日採英文 PDF 上傳日翌日；這只證明 PDF 版本可得，不宣稱 T164 歷史 PIT。Evidence index SHA-256 `03dddd88e1de592e6aa450a8cd0a3fbe525846293745a03a005a5c84fcb1d11a`；candidate CSV SHA-256 `85edc00b5f9e1a4162210207e090514c6a44a5e5cc1f87b00619dea2c8513fb2`；候選與正式收據位於 `output/tasks/nonml-data-completion-20261114/round6_direct_missing_resolved_v1/`。
- 寫入前正式表 1,703,141 列、自然鍵衝突 0。單一正式批次新增 2 列，12 欄逐列精確讀回 2/2，寫後 `quick_check=ok`；正式表增至 1,703,143 列、`observed` 增至 57,588 列，Round6 累計新增 57,422 列。寫前快照 4,260,741,120 bytes、SHA-256 `f7b33428e8835c7a42293d9fd1faaf28c45a9f59739b3382e5d0afcd84d9b264`；輪替最舊快照後完整 DB 快照維持 3 份。獨立唯讀讀回及完整快照計數均通過；固定 arena 未更新、模型未訓練。

## 後續界線

目前仍有 Round6 的 1,859 列 direct 缺碼隔離、233 列 canonical 符號差異候選、802 列替代／重複 basis、1,086 列 alias、4,874 列 canonical aggregate、55 個 noncanonical basis、未印列項及 215 個 candidate-only 鍵待評估；9,152 列零值／破折號未直接轉零。Round6 累計正式新增 57,422 列，`observed` 為 57,588 列；正式 `fundamental_statement_items` 共 1,703,143 列。全部非 ML 缺口尚未完成。下一步逐類審核有來源支持的其他項目，再回頭核對月營收與公司名錄等工作流。若要供 ML arena 使用，必須另行確認 PIT 與特徵口徑並產生新候選包；本次正式回填本身不使資料取得 ML 資格。
