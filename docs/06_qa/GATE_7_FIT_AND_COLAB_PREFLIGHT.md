# Gate 7 W08／W11 擬合與雲端輸入查核

基準為工作樹 HEAD `b90b62d1e`，查核範圍限原始碼、既有收據和指定檔案 SHA-256。**新版 H20 外折暫停上傳及擬合。** 未啟動 runtime、未預留 CU、未執行測試或模型。依 [P0 執行計畫](../00_core/ML_P0_EXECUTION_PLAN.md) 及[探索例外](ML_P0_EXPLORATORY_DECISION_20261216.md) 判定。

## W08 擬合前檢查

| 入口 | 本輪已驗 | 限制與恢復條件 |
|---|---|---|
| [巢狀樹模型](../../ml_module/research_nested_trees.py#L32) | 先驗 registrar、spec hash、訓練列數與 require_planned，再驗欄寬與有限值，L79 才 fit | 優先沿用。實跑前核對逐次持久登錄、成功／失敗與中斷未知對帳 |
| [樹模型 worker](../../colab_distribution/v27_tree_worker.py#L107)／[多天期 worker](../../colab_distribution/v27_horizons.py#L101) | 每個 reg.fit 前一行呼叫 require_fit。外層 [runner](../../scripts/research/run_v27_trees.py#L193) 使用 worker、guard 及計畫雜湊 | 計畫鍵不證明已完成，須配對回收的結果；禁止直接跳過 runner |
| 舊 CLI、五個舊函式庫與 current-restated | [登錄稽核](ML_P0_REGISTRY_AUDIT_20261216.md) 已載明舊入口拒絕與 current-restated 接線撤回 | 不派用於 P0。後者需隔離入口、拒絕無登錄擬合及舊 pin 冷載驗證，保留既有模型 |
| 其他共用訓練 | [配置](../../ml_module/allocation_training_service.py#L1468)、[OOC](../../ml_module/allocation_out_of_core_training_service.py#L2541)、[線性發行](../../ml_module/allocation_v3_linear_release.py#L1848) 有直接 fit | 先按實際 caller 判別是否進入 P0。不得由靜態命中推論已繞過登錄或封鎖產品 |

Task 01 仍開放。下一批只在取得可執行入口變更或新結果收據時核對差異。完整家族仍須試驗相關性、逐試驗報酬與去重依據，不能直接將 148 次歷史 fit 當獨立試驗。

### W08 補核派工路徑

| 入口 | 實際呼叫關係 | P0 處置 |
|---|---|---|
| Allocation core | `train_ml_allocation_copilot` 和 `train_ml_research_shadow_challenger` 可進共用 trainer。Matured replay builder 僅引用 helper，不能據 import 推定擬合 | 改走原 P0 登錄路徑。共用 trainer 的直接 fit 保持待治理 |
| Allocation OOC | `train_ml_allocation_out_of_core` 能由 `continue_ml_direct_ooc_after_store` 啟動，上游還有維護與排程 wrapper | 有排程可達路徑，實際啟用與本輪執行皆未認定。不得派作新版 H20 |
| Linear release | `build_ml_allocation_v3_linear_release` 是顯式 release 建構入口，共用模組仍有直接 fit | 維持既有 release 契約，P0 隔離盤點 |
| Bounded／current-restated | `current_stock_research_cycle` 可在無同輸入重用且條件具備時派 `train_bounded_restated_research`，後者到 AllocationTrainingService。另有 current-restated bridge 的直接 trainer 路徑 | 修復須從隔離派工邊界處理，先保護 pinned 模型。不可把「有重用路徑」當作永遠只推論 |
| Recommendation calibration | 日常 learning 與 rebuild candidate wrapper 可到 RecommendationCalibrationLearningRunner，選定訓練週期後呼叫 training_service.fit | 和 H20 股票排序分開治理。靜態可達仍須實際收據證明啟用 |

W08 以假 estimator、暫存帳本完成 8 項測試，涵蓋無 scope、損毀帳本、擬合前計畫讀回、成功／失敗、身分重用及登錄不可改寫。此收據只支持 Arena／Trial Registry 現行邊界。共用路徑、封存相容與 DSR 試驗家族仍待驗。[QA 原件](../../output/tasks/gate7-six-20261217/w08-registry-qa/summary.json)

同一 registrar 的持久計畫讀回及單次認領現由同一把程序內鎖保護。兩個執行緒共用同一計畫時，只有一個能進入假 estimator 的 fit。兩項定向測試、編譯及量化 guard 通過。[補驗收據](../../output/tasks/gate7-six-20261217/w08-single-claim-qa/summary.json)

### W08 候選報酬證據盤點

current-restated 冷載相容性分開核對。10/03 root acceptance JSON 的 SHA-256 符合已接受紀錄，直接逐檔重算其 16 個 `accepted_code_pins`，目前工作樹 3 項實體 bytes 命中、1 項只有轉 CRLF 的診斷版本命中、其餘 12 項兩種換行皆不同。近期改動的 `research_nested_registry.py` 不在該清冊。原接受收據具名模型 manifest 的路徑目前缺檔，足以排除直接用目前工作樹與該路徑重驗 cold-load。封存歷史兩次冷載仍可引用；本輪尚無相容遷移證據。待模型與其實際 source-pin manifest 提供後，才按原料驗冷載及同輸入 parity。 [10/03 原接受收據](../../output/qa/integration_20261002/ml_validation/root_phase3_ml_acceptance_20261003T070413001284Z.json) · [整合驗收](INTEGRATION_REPAIR_ACCEPTANCE_20261002.md)

固定樹模型報告 `result2` 保存每折 10 組的逐決策日 Top-10 毛報酬、代碼與缺失數。修復版多天期報告 `p0-repaired-20261215-r2` 保存 H20 三個模型逐日起始槽的總數、未知數、毛報酬與費用欄。其整體淨報酬狀態仍是 `unassessed`。以同一天所有候選 Top-10 皆完整、可讀毛報酬且無未知槽為診斷條件，日期交集如下。

| 決策年 | 日期交集 | 樹模型 10 組皆完整 | 多天期 H20 三組皆完整 | 兩份皆完整 |
|---|---:|---:|---:|---:|
| 2022 | 246 | 238 | 236 | 234 |
| 2023 | 239 | 234 | 228 | 228 |
| 2024 | 221 | 208 | 211 | 207 |
| 2025 開發段 | 404 | 386 | 390 | 382 |

定義完整日只用來定位可重用的診斷與缺失覆蓋，未用來刪除研究分母或計算績效。這些是 H20 持有窗按決策日起始的毛觀察。窗有重疊，兩份輸入特徵、成本及結算契約不同。無法形成 DSR／CSCV PBO 所需的同條件、逐候選日淨值矩陣，亦不能以 13 個候選欄或交集日期數推有效獨立試驗數。等合格帳本及預註冊的選擇家族齊備才恢復估計。

[樹模型原始報告](../../output/tasks/colab-trees-20261214/evidence/result2/report.json.gz) SHA-256 `0fde17f6991019fa84ddc84be9e26ec72aa6976850150bfdf090bff288197157`。 [修復版多天期原始報告](../../output/tasks/colab-horizons-20261214/evidence/p0-repaired-20261215-r2/report.json.gz) SHA-256 `23ec916c3eb8085cd9b51934b5f31724277608135c63a15175e66bbe94e03d57`。

## W11 來源與授權

### 2018–2022 官方封存候選

| 來源 | 已驗商品或端點範圍 | 執行資格待驗 |
|---|---|---|
| TWSE A05 每日收盤行情 | 商品自 2003-12-01 起，包含 OHLC、股數、金額、筆數。每日三個版本的交易種類範圍不同，單筆最長五年。 [TWSE A05 商品與條款入口](https://eshop.twse.com.tw/zh/product/detail/cfec9a1470e448ec91bfde006db361e8) | 需對齊原版指定版本及成交額範圍，保留每筆發布或修訂時鐘，另核雲端處理用途 |
| TPEx 不含定價歷史收盤查詢 | 官方有 2007 年 7 月起的歷史入口，W09／W10 的 2022/06/08 原件已驗個別日期與欄位。 [TPEx 歷史入口](https://www.tpex.org.tw/zh-tw/mainboard/trading/info/mi-pricing/historical.html) | 可作個別事後來源。整段原始版本、同口徑覆蓋與雲端用途尚待證 |
| TPEx 歷史盤後商品 | 上櫃股票統計資料的預告、除權息結果、信用餘額、暫停資訊及新版法人明細均列有早於 2018 的起始日。現行「上櫃股票當日彙總資訊」CSV 由 2026/03 才開始。 [統計商品與條款入口](https://eshop.tpex.org.tw/zh/product/detail/703BD71401F177340A45B08188F82BAD) · [當日彙總商品範圍](https://eshop.tpex.org.tw/zh/product/detail/2c92e0139c3b6a96019cb851ae8e03e5) | 價量須確認實際可供的舊檔名與欄位。事件、限制及法人需按檔案分驗版本、條款與權限 |

付費候選只有商品層級證據。將「私人 Colab、使用者專屬 runtime、上傳的最小投影、模型研究用途、原始及衍生物處理」納入實際條款核對後再送 Owner。現階段未購買、未收整段檔案，W11 維持 No-Go。

已讀 TWSE、TPEx 商品頁所連的原申購條款。兩者都區分訂購者內部使用與向資訊用戶傳輸，對其他第三方傳輸及取樣製作指數或其他衍生商品另有書面同意條件。已讀條款未明示單人私人 Colab、託管運算、資料暫存或模型研究衍生物的處理範圍。因此這兩條採購路線的查核結論為「商品存在，雲端權利未證」。恢復事件為提供方就實際 2018–2022 檔案版本及範圍，以書面確認可否移至僅本人可存取的託管 runtime、可否產出並保留模型／彙總結果、所需期限及顯名方式。若取得明確開放授權且可對回實際歷史 bytes 的替代來源，依該來源重核。此時不需 Owner 選購或重複授權。 [TWSE 網路訂購條款](https://eshop.twse.com.tw/zh/shopping/finishOrder?show=true&showTIP=) · [TPEx 會員申購條款](https://eshop.tpex.org.tw/zh/product/shoppingTerm)

### 公開來源替代路徑核對

| 市場 | 可定位的開放資料 | 已保存來源與差異 |
|---|---|---|
| TWSE | Dataset 11549 明列每日更新、OHLC、成交股數／金額，下載指向 `STOCK_DAY_ALL?response=open_data`。可作具名端點的逐日來源。 [官方資料集](https://data.gov.tw/dataset/11549) | 12/17 保存收據實際來源為 `/rwd/zh/afterTrading/MI_INDEX`。歷史回補及既有 Top-300 投影未做開放端點逐列歸屬 |
| TPEx | Dataset 11371 明列每日更新、同一組所需價量欄位，下載指向 `stk_wn1430_result.php?l=zh-tw&o=data&se=EW`。其母體同時含非普通股。 [官方資料集](https://data.gov.tw/dataset/11371) | 12/17 收據使用 `/www/zh-tw/afterTrading/otc`。2022-06-08 事後原件雖同為 `stk_wn1430_result.php`，實際為指定日期、`se=AL&o=json`，市場範圍及版本須由提供方確認 |

兩個資料集均列第 1 版開放授權。適用該授權的實際釋出資料可以依條款再利用及製作衍生物，並須明確顯名。未驗得 2018–2022 的整段具版本開放封存，因此新路徑只確認到具名逐日釋出，無法立即放行舊 H20 外折。取得新原件時保存 URI、資料日、取得時點、檔案 hash、資料集 ID、版本及提供者顯名。行情歷史回補、事件、下市結算獨立驗收。 [政府資料開放授權條款](https://data.gov.tw/license)

已核對資料集內所列下載 URL，瀏覽工具無法讀回該兩個 CSV 回應。本次範圍為目錄、欄位、授權及本機 receipt 比對。 [12/17 TWSE 收據](F:/Min/Python/Project/FA_Data/output/scheduled/daily_price_source_custody/twse/20261217/500d6d1033035598/receipt.json) · [12/17 TPEx 收據](F:/Min/Python/Project/FA_Data/output/scheduled/daily_price_source_custody/tpex/20261217/6532e75d9bb10c5a/receipt.json)

本機 [Stage 2 manifest](../../output/tasks/ml-arena-stage2-20261123/preflight/input_license_manifest.json) SHA-256 為 `c0fdd66c87c454fc1f1d3e9d9037a89171c96172ecd2e214d23e558ad2499104`。依 inputs[].path 逐一 Get-FileHash 比對 inputs[].sha256，6/6 相符。表列 hash 前綴，完整值依 manifest。

| 固定包 | SHA-256 前綴 | 壓縮 bytes |
|---|---|---:|
| Top-300 OHLCV | e6d62952d85e | 52,542,633 |
| TAIEX | fd074c20dcd2 | 25,487 |
| TRI MFI94U | 6da64ca6e4ec | 16,603 |
| TWSE／TPEx 公司行動 | 45303417d6a6 | 433,315 |
| 籌碼 | 4852fe7e17e9 | 36,514,695 |
| 季報 | 296f622eae0f | 24,344,277 |

既有書面範圍限本人的私人 Colab、六個固定 hash、Stage 2 V27–V31 個人離線研究。只能用 2022–2024 OOF 選模，2025–2026 限開發，禁用 final holdout、整庫、商用、公開散布及再授權。來源目錄映射仍未獨立確認，無正式 PIT 或晉級資格。本輪未授權上傳。

| [P0 manifest](ML_P0_MANIFEST.json) 的 role | 登錄 hash 前綴 | 新版 H20 處理 |
|---|---|---|
| h20_t1_exploratory_price_features_2018_2022 | 15d41f0e74ea | 價量逐列來源與雲端權利未解，即使不加法人仍阻塞 |
| h20_flow_fold_input_2018_2022 | 0e0fc844484e | 法人僅本機事後候選，未獲雲端使用權 |
| credit_factor_common_pool_outer_fold_evidence | 6fc7885e7097 | 僅本機切分比較摘要，不可上傳或擬合 |

僅當有新來源證明、明確涵蓋實際版本和用途的授權，或替代合格投影，才重開對應資料支線。先驗價格、母體、公司行動與退出，再獨立加欄。待另行允許執行後，首批限單一私人 runtime、按原 25 CU 帳本預留與結算，分區記錄 hash、上下載、程序讀寫與實體磁碟差量，同批重跑須零新增上傳及擬合。
