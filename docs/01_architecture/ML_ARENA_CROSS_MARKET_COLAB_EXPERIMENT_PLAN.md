# 跨市場競技場與 Colab 實驗計畫

> 狀態：2026-11-11 首輪 E0–E3 本機資料整備完成（標記為 **`exploratory / not PIT`**）。已完成所有 9 類剩餘公司行動／開盤端點缺口之官方來源查證，產出整合候選旁表 **`v6`**（`5,940` 列）、**交付物 A（`E0–E3 v5` 本機探索輸入包）** 與 **交付物 B（來源與缺口證據包 `v1`）**，所有 8 份不可變基線（含 `v8`、`E0–E3 v4`、`v4`、`4743 v2`、`audit 144`、`v5`、`recon v1`、`v12`）均維持不變。`E0–E3 v5` 保持固定 `453,450` 列、30 個特徵與 `3,023` 個決策日不變，依 `sample_id` 併入 `v6` 後 `scoped_label_candidate = 445,867`、`unresolved_sample = 7,583`、`formal label-eligible = 0`、`historical_pit_qualified = false`、`2025 = development_only`、`holdout = unavailable`。未啟動訓練、上傳或正式資料寫入；產品方向與正式資格仍以 [Product Roadmap](../00_core/PRODUCT_ROADMAP_POST_REFACTOR.md) 與 [競技場規格](RESEARCH_ML_WORKFLOW_ROUTING_ARENA_SPECIFICATION.md) 為準。

> 2026-11-09 設計更新後資料複核：首輪 E0–E3 仍是同一台股樣本上的跨市場特徵消融，無須把後續 W1–W6 的專用輸入加入首輪矩陣。此前發現的 7 筆 `5314`／2025-03-31 TPEx 面額變更標籤已用精確 `0.05` 價格尺度因子按 `sample_id` 接入 v4；原成熟時間保留，v3 仍作不可變歷史父版。全域公司行動覆蓋與 label-comparability gate 仍未通過，eligible labels 仍為 0；詳[v4 輸入包與獨立讀回](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-e0e3-跨市場-arena-輸入包-v4)及[TPEx 重算候選旁表](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-tpex-面額變更標籤重算候選旁表-v1)。

## 1. 決策與目前邊界

首輪要回答：**在相同台股樣本與工作流下，美國市場資訊能否改善台股個股排序及風險表現？** 先比較特徵增量，再比較路由拓撲；不因有新資料而預設美股有效、重做標籤或改用美股 benchmark。評估對象是研究候選，結果可以是無增益或證據不足。

目前 Yahoo 的 `^GSPC`、`^IXIC`、`^SOX`、`^DJI`、`^RUT` 是本機隔離快照，歷史首次可得時間、修訂與用途權利未證明，標示 `pit_eligibility=ineligible`；不具歷史 PIT 資格，也未取得上傳 Drive／Colab 的權利證據。2026-11-09 已建立日期級 E1–E3 特徵旁表與共同樣本報告；這只支持帶明確假設的回溯探索。詳[來源資料報告](../03_data/YAHOO_INDEX_HISTORICAL_RESEARCH_DATASET_20261108.md)。台股 [v8 Top-150 候選包](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md)有 453,450 列，其中 439,927 列具成熟的 scoped-action 候選目標值；公司行動來源完整性及標籤價格可比性仍未通過，不能把這個數字稱為已確認的總報酬標籤。v4 輸入包將 439,927 列標成 `paired_e0_e3_feature_candidate`，並明列 `paired_e0_e3_label_eligible` 為 0；配對只表示資料欄位齊全，不表示標籤合格。樣本含 0050 ETF 415 列；E0–E3 日期旁表交集為 439,927 列，其中 0050 有 388 個成熟共同樣本。歷史身分、可成交狀態、成本與 TAIEX TRI 開盤 proxy 仍有限制，不能稱普通股專用或全市場淨績效。詳[v4 的分類與獨立讀回](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-e0e3-跨市場-arena-輸入包-v4)。

現有 Colab runner **僅支援 synthetic-demo 訓練**；v7、v8 各有固定 hash 的唯讀結構驗證器，不重建特徵、不授權訓練。v8 驗證器已在本機讀回固定 ZIP，87 項封裝、矩陣、核心特徵與時間／標籤檢查通過。E0–E3 v4 已在本機建置及獨立逐列讀回：453,450 筆樣本、30 個特徵、439,927 筆配對特徵候選、0 筆標籤合格；7 個 5314 目標採用精確面額修正，其餘模型值與成熟時間沿用 v3。五份 raw-path／action／event／halt companions 仍以 hash 綁定。loader／builder 不切分、不訓練，尚未整合到 Colab runner；評估、訓練指標與 checkpoint 仍待實作。任何驗證 PASS 都不代表來源權利、歷史 PIT、標籤資格或雲端用途已核准。參見[Colab 現況](../../colab_distribution/README_COLAB.md)。不能將合成示範中的 W1/W2/W3 當成本規格同名工作流。

## 2. 資格分流與停止條件

| Lane | 用途 | 啟動前條件 | 可作結論 |
|---|---|---|---|
| S：合成工程驗證 | Colab 環境、切分、抗洩漏、續跑與報表 | 全合成、無來源受限資料；固定 seed 與 fixture 預期 | 只證明測試範圍內的工程行為 |
| R：回溯探索 | 評估台股與美股候選的關聯與模型敏感度 | 每個資料源的本地研究用途已核准；到雲端前，原始資料、衍生特徵與輸出各自的儲存、傳輸及雲端處理權利均有證據；runner 與實驗契約經驗證 | 標記 research-only / not PIT；不得稱無前視、正式 OOS 或正式績效 |
| P：合格的前瞻研究 | 用決策前實際捕獲、可追溯版本的資料觀測 | 來源與雲端用途、逐版本可得時間、日曆、品質、凍結流程及獨立 QA 已核可，並自然累積成熟標籤 | 僅在獲核准範圍內解讀；不自動取得 formal clock 或 promotion 資格 |

任一來源的雲端或衍生用途未知即停止該資料上傳與雲端執行；不得以轉換、壓縮、特徵化或只上傳模型繞過限制。Yahoo 回溯快照無法事後補造歷史可得時間；若本地用途也未證明，R 的該來源一併停止。台股資料、benchmark、公司行動與衍生結果也要逐項核對權利，不能只檢查 Yahoo。空值保留 unknown；資料版本、hash 或時間檢查失敗即 fail closed。授權與 PIT 分別判定，兩者都不由工具成功下載推定。

## 3. 鎖定輸入、時間與標籤

1. **決策契約**：以 v8 現有 `decision_at`（15:00 Asia/Taipei）與逐列 `label_available_at` 為研究候選；T 日打分、T+1 開盤進場、T+21 開盤出場。主目標固定為 `forward_excess_return_total_return_bp`，沿用 v8 的 TAIEX TRI 開盤 proxy，記錄版本、hash、口徑與已知誤差；不將 proxy 稱為官方 TRI 開盤。v8 ZIP SHA-256 為 `f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103`。任何特徵須按其實際時鐘判斷，不能因台股 `decision_at` 存在就推定 Yahoo 歷史時間合格。
2. **跨市場日期 join**：正式／P lane 仍要求每個指數的 session close、availability、時區與核驗日曆；台股 T 日 15:00 不可使用美股 T 日資料。現有 sidecar v1 為 R lane 假設，明確採 `trade_date < decision_date` 的最近列，排除日期相同列，未稱 qualified as-of。Yahoo 的 midnight `source_timestamp` 不是收盤或發布時間，因此此 join 仍為 date-only exploratory alignment。
3. **新鮮度與缺失**：sidecar 保存來源交易日、來源 timestamp、來源列 hash、距台股決策日的曆日 age、品質狀態；Yahoo `session_close_at`、`available_at` 及官方日曆版本缺值／未建立，欄位不填造。已觀察 age 為 1–4 日。本資料整備沒有套最大 age 排除門檻；實驗前須預先登記門檻與超限處理。記錄各市場配對率、missing／stale 數；不補零。
4. **特徵候選**：每指數特徵公式已固定於 sidecar manifest：來源 `close` 的 1、5、20 session 報酬及最近 20 個單日簡單報酬之母體標準差，均以 Decimal 50 位精度、ROUND_HALF_EVEN 量化為整數 bp；需要歷史不足時保留 null。`adj_close` 缺失、價格調整狀態未核實，不標成 total-return feature。訓練折內才 fit 標準化、補值或特徵選擇。
5. **母體與標籤**：首輪以 v8 本機觀測 Top-150 做限定研究，保留原始 `sample_id`、標籤成熟狀態與缺失原因；不得以已知未來結果篩 universe。0050 及其他證券類型未完整判別，故首輪不得稱普通股限定；另做預先定義的 0050 排除敏感度，其他身分缺口明示。成本與成交限制未知，主結果僅 gross，淨績效維持 unknown。

**跨假橋接候選（後續獨立消融，不屬於 E0–E3）**：對同一 ticker，令前次與本次台股決策 cutoff 各自選得的合格美股收盤為 $P_{prev}$、$P_{now}$，計算 $(P_{now}/P_{prev}-1)\times10000$ bp，明訂 Decimal 與 rounding；另存兩個 session／版本／可得時間及日曆版本。`us_sessions_elapsed` 是兩個 cutoff 間按核驗日曆已完成的美股 session 數，而非僅數收到幾列；記錄已合格資料數、age 和缺失原因。所有中間 session、兩端價格與版本是否完整，按預註冊品質政策檢查。

| `us_bridge_state` | 條件與值 |
|---|---|
| `SINGLE_SESSION` / `MULTI_SESSION` | 期間分別有 1 / 多個已完成 session，必要來源價格、時間及版本合格，才計算報酬。 |
| `NO_NEW_SESSION` | 日曆證實兩 cutoff 間無已完成 session，且端點有效、新鮮度政策合格：報酬定義 0 bp，並明示無新交易；不得與有交易但平盤混淆。 |
| `LATE_UNAVAILABLE` | session 已完成但 cutoff 前的必要價格或可得時間尚無合格證據：報酬 unknown；不得假裝休市。 |
| `DATA_GAP` / `ENDPOINT_INVALID` | 來源缺列／時間未知，或端點無效、過舊：報酬 unknown；不得填 0。 |

後續修訂不得覆蓋原版本，另記版本與在 cutoff 時的可得狀態；不因後來抓到數值便判定當時可得。`available_at` 未知的 Yahoo 歷史快照僅可在 R lane 另列日期對齊假設、標示 not PIT，不能以這套欄位命名冒充合格證據。橋接特徵須另建版本化實驗組或與 E0–E3 作明確的二因子比較，不得混入既有 E1／E2／E3，否則指數增量與橋接增量不可分辨。現有 Yahoo sidecar v1 沒有核驗日曆、合格端點可得時間或完整中間 session 證據；本輪不產生 `us_bridge_state` 或橋接報酬欄位。取得符合本契約的資料後，再固定樣本鍵與品質政策；不預設提升績效。

## 4. 首輪比較矩陣

| 實驗 | 台股基礎輸入 | 額外美股候選 | 比較目的 |
|---|---|---|---|
| E0 | 固定的 v8 10 個核心特徵 | 無 | 凍結本地資料基線 |
| E1 | E0 | S&P 500、Nasdaq | 廣泛市場與科技環境增量 |
| E2 | E0 | E1＋費半 | 半導體環境的額外增量 |
| E3 | E0 | E2＋道瓊、Russell 2000 | 剩餘兩項增量，探索性次要比較 |

五指數以外的 VIX、產業 ETF 及產業映射均未在本批資料內，列後續，不假定已有可用來源。先用同一線性 Ridge 與同一 HistGradientBoosting 候選各自跑 E0–E3；模型、特徵公式、超參數與 seed 在預註冊固定。另以可重現的同日等權作持有績效參考；C0 現行規則只有能按相同日期、母體與資料時鐘重建時才比較，不能憑空補成已完成基線。路由、HMM、MoE 與更多演算法留第二階段，只有基線與資料資格清楚後再做；將特徵效果和路由效果拆開。

**後續 W1/W5 市場狀態資料準備**：另有一份獨立日期級候選旁車 `output/ml_arena_w1_w5_market_regime_sidecar_20261109_v1/arena_w1_w5_market_regime_sidecar_v1.zip`，建置時以 v8 與 E0–E3 v2 hash 固定輸入。v3 只更正逐樣本 audit 分類；v4 只修正 7 個目標候選，兩版都未改特徵矩陣與日期鍵，因此旁車值不需重算；此旁車仍獨立、不併入首輪 E0–E3，避免改變第一輪美股增量消融。它將 v8 的 TAIEX 20／60 日報酬、20 日實現波動、市場寬度縮成一列／決策日，並加入 BFI82U 舊制與拆分制外資 20 日 z 欄；3,023 個決策日與 v8／E0–E3 日期鍵完全相同。BFI 只有下一交易日日期對齊、沒有盤中發布時間，故仍是 not-PIT 候選；新舊制度欄位分開且保留缺值。W5 的個股歷史市值仍缺，旁車不會補出該欄。

**公平比較**：在目前 R-lane 候選階段，配對母體是 E0–E3 均有完整必要特徵與父 v8 成熟候選目標的共同 `sample_id`／決策日；它不是通過標籤品質 gate 的正式評估樣本。輸入包 v4 將 feature-paired candidate 與 label-eligible 分開：目前各組都是 439,927 筆特徵配對候選，而 `paired_e0_e3_label_eligible` 為 0；v4 另外按 `sample_id` 接入 7 筆 5314 面額修正候選，保留原成熟時間。來源旁表共同樣本報告中的 E0–E3 交集 loss 為 0；SHA-256、各組日期／標的數與 2025／0050 切片記於[旁表 manifest 與共同樣本報告](../03_data/YAHOO_INDEX_HISTORICAL_RESEARCH_DATASET_20261108.md#2026-11-09-e0-e3-yahoo-指數特徵旁表)。這只表示欄位覆蓋一致，不代表來源時鐘、標籤可比性或模型效果已通過。只有明確標記 exploratory 的敏感度用途才可讀取未合格候選目標；後續資料版本仍須重算交集與損失，E3 缺失不能被誤認為 E2 的收益。

未來工作流比較按預先登記的比較集合固定共同有效日期與 sample keys，逐工作流另報暖機折、首個有效日期、完整樣本與交集損失；不得讓後加的模型悄悄縮短既定主比較。新增工作流或改組合須新建版本、固定新交集並標示不可直接混比。

### R-lane 資料包與其他 Gate 的界線

| 工作 | 狀態 | 阻塞範圍 |
|---|---|---|
| E0–E3 本機候選資料包 | **`v5`（交付物 A）已封裝並通過獨立讀回**（`453,450` 列、`30` 特徵逐位元不變；承襲 `v4` `439,927` 列並併入 `v6` 旁表 `5,940` 列達 **`445,867` scoped candidate**，餘 `7,583` 列嚴格標為 `unresolved_sample`）；隨附 **交付物 B 來源與缺口證據包 v1**。`v4` 等既有基線原封保留。 | 本機探索資料包交付完成；只能按 **`R exploratory / not PIT`** 使用，`2025 = development_only`、`holdout = unavailable`。 |
| 真實資料 R-lane 實驗執行 | repo runner 仍是 synthetic-only，真實資料 folds、評分、checkpoint 與實驗契約未驗收。 | 阻塞用 repo 現有 runner 執行並產出可重現的 R-lane scorecard；不影響本機候選資料包。 |
| 正式 label/P-lane | 453,450 個特徵候選列（含 445,867 個 scoped label candidate）中，**`label-eligible` 仍為 `0`**；全域行動來源覆蓋、歷史 PIT 與標籤可比性均 `false`。 | 阻塞正式標籤／P-lane 結論；R-lane 候選比較只能明確標示為探索敏感度。 |
| 後續 W1–W6 | BFI 盤中時間、W5 歷史市值、W3 風險標籤、W6 成熟 OOF 輸入仍缺。 | 不阻塞首輪 E0–E3 特徵消融；只阻塞相應後續工作流。 |
| 投組淨績效 | 公司行動調整後每日價格、可交易／成交／成本與 benchmark 開盤口徑未閉環。 | 阻塞 P1 淨績效、drawdown 與 MDD；不阻塞特徵矩陣或資料載入檢查。 |
| Top-150 外推 | 母體不是歷史台灣 50／中型 100 成分名單，0050 排除敏感度仍需預註冊。 | 不阻塞 Top-150 限定探索；阻塞市場代表性主張。 |

## 5. 時間切分、評分與判讀

- **預註冊**：在看結果前固定資料／程式版本、日期範圍、特徵、共同樣本規則、折數、seed、Top-N、模型設定、主要指標、成本敏感度、切片及停止門檻。必須查明每段資料既往使用與保留狀態；2025 為永久 development-only，不能當獨立 holdout 或正式 OOS。不得自動把最後 18 個月稱為未見盲測：目前範圍、custody、污染與可用性均待核。沒有已確認且未使用的研究 holdout，就標 `holdout=unavailable`，不得宣稱盲測。
- **Walk-forward**：依決策日期而非股票列切折，同日全部樣本同一折；初始訓練至少五年，之後以預註冊的季度外層測試及擴張訓練窗為候選。訓練樣本須在對應測試決策開始前已成熟，且使用的 `label_available_at` 早於該邊界；任何標籤持有窗與驗證／測試窗重疊的訓練樣本 purge。若允許未來側訓練還須明定 embargo；首輪僅前向訓練，仍須記錄實際 purge 與邊界。內層調參、補值、標準化、校準和 OOF 全在外層訓練區內以時間順序執行，禁止跨折共用已 fit 物件；每個結果逐折保存樣本與日期邊界、成熟及重疊檢查。
- **多階段暖機與同分**：前向 OOF 不用後段資料回推前段；暖機不足的預測不補造，逐折保存樣本與首個可用日期。Isotonic 平台、截尾及 bp rounding 所致同分均應統計；不以分支內標準化分數跨分支破同分。Top-N 理論評估可均分邊界同分股的剩餘權重，但需另列可執行名單對照，避免把多於 N 檔的分數權重當作真實成交。共同次排序鍵須事先定義並檢查當時可得及引入的偏好。
- **期限與投組**：20 日標籤評估與持倉路徑分開；5 日目標權重再平衡及四批交錯 20 日持有為候選，明訂部位漂移、各批資金、重疊部位、成本與交易限制；5 日頻率下續留股票仍可能因恢復等權而交易。交錯候選報告起始偏移 0–4 的敏感度，成本或成交限制未知時淨結果為 unknown。
- **逐日價格輸入現況**：2026-11-09 已為 v8 建立獨立 raw OHLCV outcome-path sidecar，453,450 個持有窗可按 `sample_id + symbol + session date` 對接 3,066,438 列原始日價，供先驗證持倉／再平衡／換手計算接線。v2 E0–E3 輸入包 manifest 以 hash 綁定該路徑及公司行動、外部事件、停復牌 companion，但沒有把它們扁平化到模型特徵矩陣。公司行動尚未套用，缺列不能推作停牌；無每日可交易狀態、成交限制與成本，且 benchmark 仍為價格指數／開盤代理，因此不能報總報酬、淨值或最大回撤。細節見[逐日路徑資料包](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-v8-top-150-逐日原始-ohlcv-路徑候選旁表-v1)。
- **停復牌事件候選旁表**：2026-11-09 已將觀察到的 TWSE／TPEx 停復牌事件整理為獨立 v2 對照包，共 3,430 筆來源事件、392 筆樣本窗口候選列（199 個不同 `sample_id`）。連結只以代號與日期形成候選，未驗證交易市場且不推定盤中生效時點；`daily_tradability_status_complete=false`，所以它不補足逐日可交易狀態、成交限制或成本，也不改寫標籤。v1 已由 v2 取代，細節見[停復牌事件候選旁表](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-top-150-停復牌事件候選旁表-v2)。
- **公司行動／標籤價格可比性**：新增 v2 事件對照旁表，以 exact/next TAIEX session 對應生效日，並按不同來源事件 ID 核對父標籤計數；453,450 個父窗口的內部計數一致。此核對只覆蓋父包已捕獲的部分來源，沒有套用還原因子；沒有命中來源仍為 unknown。`source_action_coverage_complete=false`、`label_comparability_gate_passed=false`，因此當前成熟值仍是候選毛標籤，不能宣稱具可比總報酬價格基礎。v8 `rights_unknown_sample_events.csv.gz` 是事件覆蓋旁表，不保證已同步後續目標裁決；例如 6472/2022 與 2023 的 40 個配對已有文件補證並在矩陣列為 scoped 候選，6472/2025 的 20 個配對仍未知。判斷目標狀態以固定版本矩陣為準。旁表 v1 的進場日納入與事件群組計數錯誤已由 v2 取代，詳[事件對照資料包](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-v8-top-150-公司行動持有路徑對照旁表-v2)。
- **補充公司行動候選**：TWSE TWTB8U／TWTCAU 的 21 筆官方面額／ETF 分割參考事件中，有 9 個事件標的出現在 Top-150 歷史樣本，6 個事件命中 91 個窗口。v4 以原始來源紀錄 SHA-256 加代號／事件日／事件種類，將這 6 筆精確連到 v6 官方因子證據；91 個 v6/v8 目標值、標籤狀態及 `label_available_at` 逐列相同，其中 85 個仍是成熟候選、6 個缺股票開盤。0050 保留發行人支持的 4:1 因子 0.25；受價格跳動影響的參考價比例不作最終因子。這解決的是 6 個事件的身分／因子來源連結，不代表其他未匹配事件沒有行動，也沒有解除全域來源覆蓋或標籤可比性 gate。旁車不改 v8 或 E0–E3 模型矩陣；bundle v3 僅更新逐樣本 audit，沒有新增合格標籤。詳[v3 事件交叉表](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-twse-面額etf-分割事件補充交叉表-v3)及[v4 身分對帳](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-twse-外部事件因子身分補充對帳-v4)。
- **逐樣本公司行動／標籤裁決清冊**：另有 v1 sidecar 將 v8 全部 453,450 列依樣本鍵併上父標籤、捕獲行動狀態、raw OHLC 完整度及 TWSE 外部候選事件；439,927 個成熟目標值與時間原樣保留，91 個外部事件窗口中 85 個為成熟候選，沒有重算或套用比例。它將標籤與路徑缺口顯式分流，但 `source_action_coverage_complete=false`、`label_comparability_gate_passed=false` 仍成立；詳[標籤裁決清冊](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-top-150-公司行動標籤裁決清冊-v1)。
- **主指標與對照**：每日截面 Rank IC 的時間序列平均為首輪主要指標，先固定最少有效股票數；報告 E1−E0、E2−E1、E3−E2 配對差異。次指標包括 Top-N 毛超額報酬、換手、回撤、日期覆蓋與缺失率；Top-N 的再平衡、持倉重疊、等權及基準計算要先固定，不能把重疊的 20 日標籤直接串成每日組合報酬。淨值、成本及交易可行性未知時只顯示 unknown。
- **不確定性**：以日期為單位的配對差值做保留時間相關性的區塊 bootstrap，主區塊長度和重抽數預註冊；20／21 交易日為候選，5／10／42／63 日為敏感度候選，報告有效區塊數；不可假設任何固定長度必定充分。設定改變導致結論不穩定時如實降低結論，不以所有方向一致作機械式保證。不得把同日多股當獨立市場事件。按年度、預先定義的台股市場狀態與美股資料 age 分層，報告事件數、信賴區間及各折方向；稀少切片不宣稱顯著。E2 為主要增量問題，E1/E3 與其他指標列次要或探索性，避免多重比較後挑最佳結果。研究 holdout 若未實際存在就不能當驗收項。
- **裁決**：若 E2 對 E1 的配對增益不穩定、區間涵蓋無增益、少數事件主導或覆蓋損失過大，結論為 inconclusive／不採用，並保留全部預註冊比較；不以單一最高分決定贏家。研究結果不取得正式 OOS、實盤、策略有效性或 Gate credit。

## 6. Colab 執行設計（待實作）

1. **本機準備**：先完成各來源權利與研究用途清冊；記錄資料包 hash、授權證據、資料分類、PIT 狀態與可輸出範圍。以合成資料先驗證 runner；未取得雲端權利的資料不放 Drive 或 Colab。若權利只允許本機，僅能在合規的本機環境執行相同設計。
2. **不可變輸入**：每次 run 使用唯一 `run_id`、版本化唯讀封包與 manifest，逐項包含資料／sidecar hash、schema、日期、權利、特徵／標籤／日曆版本與研究資格；本機及 Colab 複製後各重算 hash，任一不符即停止。禁止覆寫原始包；任何修訂產生新版本與新 run。
3. **環境與資源**：將獲准上傳的封包從 Drive 一次複製到 `/content`，驗證後在本地工作目錄讀取；避免掛載 Drive 上的 SQLite 或密集隨機 IO。記錄 Python、套件鎖檔、OS、CPU／RAM／GPU、程式 commit 與 dirty diff identity、seed、開始結束時間與實測資源。首輪 sklearn 線性／樹模型採 CPU，先小樣本 smoke test，再依實測選 RAM；GPU 只在已實作且經相同資料與指標公平核對的演算法值得使用時另做基準，GPU 型號、RAM、價格、運行時間和背景執行不保證。
4. **可中斷與續跑**：以「實驗組 × 模型 × 外層折」作 checkpoint 單位，在雲端 runtime 本地建立不可變單一歸檔，內含 payload、manifest、內部 hash 與完整 identity；複製到已授權持久位置後，同 session 重讀只作初步檢查，不作跨 session 持久化證明。若使用 Drive 掛載，可視情況呼叫 `drive.flush_and_unmount()` 並記錄成功／失敗；該操作會卸載、可能失敗或中斷，不等於持久性保證。下一次 session 將歸檔重新複製到 runtime，驗證歸檔／內部 hash 與程式、套件、資料、fold、配置、seed identity 後才可復用；缺件或不符記錄失敗並隔離保留供查證，不刪原檔，另建新 run 或重算。不得依外部完成標記獨立判定成功；中斷可能遺失尚未持久化的折。
5. **回收產物**：產生 manifest、資格／限制清單、各折時間與樣本稽核、特徵 join 覆蓋、配對預測／指標、模型及校準 provenance、scorecard、日誌、資源與花費紀錄；逐檔 hash，明示可重現程度與允許輸出的權利。不得預設模型、衍生資料或抽樣預測可外傳；只能回收授權範圍內結果，包含受限資料的產物留在批准邊界。雲端暫存保留與刪除政策由資料權利及實際環境決定。
6. **失敗處置**：缺來源權利、資料 hash 不符、PIT 不合格的正式 lane、時間洩漏、標籤未成熟、fold 重疊、欄位不符或 checkpoint identity 不一致均停止受影響工作並輸出原因；不得靜默降級到 synthetic 或以 0 補資料。R lane 的 not-PIT 限制必須全程可見，不能改標為 P lane。

Google 的 [Colab FAQ](https://research.google.com/colaboratory/faq.html) 說明資源、閒置逾時、runtime 存活時間與可用 GPU 會變動；Drive 掛載依賴 runtime，可能因大量小檔、配額或連線造成 I/O 問題。故先複製封包到 runtime 暫存區、分批回存並核對 hash；不可假設 `/content` 永久存在、Drive 跨目錄搬移安全或某種硬體一定可用。掛載 Drive 會讓 notebook 程式碼可存取 Drive，執行前須審閱 notebook 與安裝依賴。以上為設計要求，不代表現有 notebook 已實作。

### 6.1 遠端操控選項與本機資源界線

| 方式 | 適用與限制 | 本機現況／下一步 |
|---|---|---|
| [Google Colab CLI](https://github.com/googlecolab/google-colab-cli) | 官方 CLI 可建立遠端 runtime、執行程式與管理檔案；完成認證後，日常流程可用命令驅動，無須模擬點擊。官方目前只支援 Linux／macOS；runtime／額度仍受可用性限制。 | 本機為 Windows，尚無 `colab` 命令；可先唯讀確認是否有可用 WSL Linux 或其他 Linux 主機。本次 WSL 清單命令回報 access denied，故是否存在可用 distro 未知。CLI、認證與雲端 session 均未配置或驗證。 |
| [Google Colab MCP](https://github.com/googlecolab/colab-mcp) | 本地 agent 與瀏覽器中 Colab session 的橋接，不必以 UI 自動化逐個操作 cell，但仍依賴瀏覽器 session；客戶端需支援 `notifications/tools/list_changed`，官方列 Gemini CLI、Claude Code、Windsurf，未列 Codex，Codex 相容性須實測。 | 本 session 未提供 Colab MCP 工具；本機有 `uv`／`uvx`，但沒有檢驗 MCP 安裝、Python ≥3.13、授權或連線。不得把工具存在與 account 能用混為一談。 |
| 既有 notebook 手動操作 | 需在瀏覽器開啟 notebook 與操作，作相容性 fallback | 目前可供合成示範，真實資料 runner 仍缺；不代表已完成遠端自動執行。 |

**建議驗證順序**：先在隔離環境確認 WSL/Linux 與權限，再驗證固定版本 CLI 和人類 Google 授權；首次登入或 Drive 同意可能需要使用者互動。先配置純 CPU、全合成的小型 smoke test，驗證命令執行、遠端檔案、資源上限與停止 runtime；不要直接把程式或資料同步至 Drive／Colab。CLI 的登入憑證與 VM 內的 Google／Drive 認證分開處理，不把 token、登入碼或個資寫進 notebook、log 或 repo。MCP 則獨立驗證客戶端動態工具支援及瀏覽器 session 連線；沒有實測前，兩條路皆為候選。

大型資料、訓練矩陣、中間檔及模型計算應留在合規的雲端 runtime／持久儲存；本機只保留程式、輕量設定與獲准的必要收據。資料若原先只在本機，初次傳輸仍需要讀本機檔案與網路緩衝，客戶端、WSL／快取及下載也會佔用少量本機資源；不能宣稱零本機 I/O 或 RAM。不要自動下載大型結果，雲端運算／儲存與回存各要有數量及成本預算。未取得資料雲端用途權利或完成 PIT gate 時，CLI／MCP 只能跑合成資料，不能以遠端運算繞過來源限制；雲端仍有記憶體限制、runtime 回收與 checkpoint 需求。

### 6.2 資源與輸出控制（待實作）

以合成資料逐步 smoke test，再決定 fold 並行數、RAM 與最大未保存工作量；記錄雲端 runtime 硬體、系統可用記憶體、程序樹峰值、每折執行與 checkpoint 時間、資料大小與實際 CU／費用。以可設定的預算 fail closed，不採未經實測的固定 15%／70% 或保證分鐘數。不得用本機大型矩陣測試代替雲端測量。跨假報酬在精確 Decimal／整數邊界量化，保存可為 null 的整數 bp 與 quality 欄；供 sklearn 等研究套件的浮點轉換只在隔離模型邊界發生，不回流正式策略數值。

Notebook、CLI 輸出、日誌、錯誤訊息與自動保存的 cell output 皆只輸出經權利允許的最小資訊；例外攔截不保證覆蓋所有輸出，須以合成 fixture 檢查。聚合數據、模型和預測明細各自仍須授權；掛載 Drive 前審查程式與相依套件，不假設資料夾可限制整個 notebook 的權限。

**交 Gemini 審查的 Colab 問題**：請具體指出本設計對目前 Colab runtime／Drive 行為與用量限制有無錯誤；評估檔案複製、雜湊讀回、checkpoint 完成標記在中斷或同步延遲下的失敗情境；建議 CPU／RAM smoke test、每折記憶體及執行時間預算的量測方式；核對 notebook 授權與輸出含敏感／受限資料的風險。請提供官方來源、適用方案與日期，並區分已實作、建議和未驗證假設。

## 7. 實施順序與交付驗收

| 階段 | 交付 | 通過條件／目前狀態 |
|---|---|---|
| 0 治理 | 來源／衍生／雲端權利矩陣、歷史區間使用清冊、時鐘及版本清冊 | 有具名依據；目前 Yahoo 時鐘、授權與雲端用途未證明 |
| 1 工程 | 合成 fixture、as-of join、切分及計算器測試，Colab smoke 與中斷續跑 | 假日、DST、提早收盤、晚到／修訂、缺值、同日洩漏及 identity mismatch 均可重現拒絕或正確處理；目前待實作 |
| 2 資料與 runner | 各來源可使用性報告、凍結台股 v8／美股旁表、真實資料 runner | v8、Yahoo sidecar v1、action/label disposition v3 與 E0–E3 v4 已 hash-pin；v4 獨立讀回 453,450 列、30 個特徵欄、439,927 筆 E0–E3 paired feature candidates、0 筆 label-eligible，並按 `sample_id` 接入 7 筆 5314 精確面額修正候選，保留成熟時間及來源 audit。全域公司行動來源覆蓋與 label-comparability 仍 false；不得把配對候選稱為合格標籤。全樣本納入／裁決 audit 與 Yahoo 來源追溯表不進模型特徵；raw path、action、TWSE、halt/resume companions 分別 hash-pin，但仍不具還原總報酬、每日可交易或成本資格。v8 固定 ZIP 的獨立 validator 已本機 87/87 項通過。Yahoo availability、日曆與 max-age 仍未知；Colab real-data runner／訓練流程仍待實作。validator 不等於來源、PIT、標籤或訓練資格 |
| 3 預註冊與實驗 | 版本化配置、E0–E3 配對結果與全數失敗紀錄 | 相同有效樣本及 folds、時間隔離與主要指標可獨立重算；目前 not run |
| 4 決策與複核 | 原始 scorecard、限制、獨立驗證意見 | 審核是否值得進入路由研究；無權自動升格正式決策 |

**獨立驗證者檢查清單**：

- 核對規格與 roadmap 的權威邊界；指出實驗日期是否碰到已使用資料、2025 的 development-only 或未確認 holdout。
- 抽查美台雙日曆／夏令／提前收盤、台灣 15:00 截點、假日舊值 age，以及 `available_at` 未知時的 fail-closed；檢查修訂版本與來源／雲端權利證據。
- 以樣本鍵重建 E0–E3 共同樣本及覆蓋損失，確認 v8 的 ETF、公司行動缺口、benchmark proxy、成熟與 gross-only 限制沒有消失。
- 保留全數 453,450 個 v8 樣本的原始標籤狀態、目標是否存在、E0–E3 配對納入原因及原始 `label_available_at`；Yahoo 來源日期、row hash、曆日 age、availability／session-close unknown 與 not-PIT 標記另以 `decision_date` 稽核，不併入模型特徵。
- 驗證逐折訓練／測試日期、標籤區間與成熟時間、purge、同日分組，以及預處理／選模／校準均未跨越折邊界；核對配對指標和區塊 bootstrap。
- 用合成 fixture 驗證 OOF 暖機、共同交集及 loss、校準 ties／截尾與分數權重、5 日／20 日持倉現金流、橋接三類缺件及 cutoff、W6 IC 真實成熟時鐘；每例有期望結果與負向檢查。
- 中斷重啟並修改輸入／配置，確認 checkpoint 不錯誤復用；檢查輸出 hash、軟體環境、全組結果與負結果均可追溯。
- 使用全合成資料分別實測 CLI 或 MCP 的 session 啟動、身份與連線、遠端執行位置、CPU／RAM、本機 I/O、授權範圍、有限輸出、意外中斷及跨 session 歸檔驗證；flush、重掛或下載失敗要可辨識，不以同 session 讀回宣稱持久。真實資料執行前另核各來源雲端與衍生用途。
- 每項給 pass／fail／not_run 及具名證據；區分文件審查、合成工程測試、來源權利、歷史 PIT、前瞻成熟與正式 Gate，不由任何單項 PASS 推導其他項通過。

本計畫已有 v8／Yahoo 日期旁表、逐樣本 action/label disposition v3、E0–E3 輸入包 v4、TPEx 面額重算候選旁表 v1 與獨立逐列讀回證據；v4 已接入 7 筆精確目標修正候選，模型特徵與共同樣本不變。2,008 個雙端有價缺標籤窗口已與 v8 因子、TWSE／TPEx 既有來源按持有窗精確 join，已封存事件命中 0；不重複掃描這批原件，也不把未命中解讀為無公司行動。新的權利欄位 audit 對 7,690 個未知樣本列、7,697 個樣本－事件配對及 505 個事件分類：現有原件沒有可直接重算的權利標籤；原記錄的 21 個 TWSE 明細鍵／307 個配對已由年度原件覆核為 144／2,268 有一般明細鍵、4／42 無鍵（「權息」組未覆核）；v1–v8 已逐件覆核九個 TWSE／TPEx 事件與 144 個不重複配對：8050 的員工酬勞轉增資 149,253 股有直接證據但仍有比率差；3363 的錯日期股利公告已由正確現金增資公告補證；9906／2024-09-10 的 MOPS 除權公告確認資本公積轉增資 NT$18,170,100 及基準日，但配股率與員工酬勞轉增資股數未列；2892／2022-08-04 的 MOPS 現金與股票股利條款可重建出與 TWSE 相同的參考價，但 20 個父樣本尚未整合。1815、5609、5274、3363、3630、3680、9906、2892 的員工酬勞轉增資數量仍未由已捕獲的精確公告列明，其中 3680 的股東認購條款和參考價候選已與 TPEx 核對。另有 65 個行動窗口列／64 個股票日期鍵缺有效開盤，現有本機原件沒有新增完整配對；607 列另屬其他不完整或不合格原因。來源 coverage 與 label-comparability gate 仍為 false、合格標籤仍為 0。真實資料 runner 未實作；W／投組 gate 另列，不重建 E0–E3 特徵矩陣。詳[資料集缺口及 2,008 窗口對帳](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#r-lane正式標籤與後續工作的阻塞範圍)及[權利事件欄位對帳](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-權利對價未知事件的原件欄位對帳)。

2026-11-09 後續新增 MOPS 原件旁表 v4：3630／2019 TPEx 除權事件對應 20 個 v8 樣本－事件列；兩份 MOPS 詳頁補出 25,000,000 股現金增資分配與 NT$82.80 認購價，員工現金認購為 2,500,000 股，股東認購比率與 TPEx 差 0.00000001 股／千股。員工酬勞轉增資數量仍未明，故 20 個父樣本維持原排除狀態；全域公司行動來源覆蓋、label-comparability 及 label-eligible 狀態不變。旁表 SHA-256 `33e57c8d7e9430132120922bfdb2c610b5d720da1c556787843cb36ebc0de8e1`，見[3630／2019 條款補證](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v4-36302019-現金增資條款補證)。

2026-11-09 另完成缺開盤日級端點抽查 v1：四份 TWSE／TPEx 官方日行情回應核對三個缺口鍵，其中兩鍵當日零成交、沒有開盤價，另一鍵在兩市場回應都沒有精確代碼列。抽查沒有新增正開盤，只涵蓋 3／64 個鍵；完整缺口仍是 65 列／64 鍵，父包與 label-eligible 數量不變。旁表 SHA-256 `33ab49f1f85cb7aefefa2bc95a3313fc94620d09f3d186ed6799a2ff87844c8e`，見[日期級端點抽查](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-日期級全市場開盤端點抽查-v1)。

2026-11-09 新增 MOPS 原件旁表 v6：3680／2023-10-18 對應 20 個 v8 樣本－事件配對，確認 5,800,000 股現金增資之員工、承銷與股東分配及 NT$300 認購價；重建參考價四捨五入後與 TPEx 相符。員工酬勞轉增資數量及每千股比率細差仍未解，故 20 個父樣本維持排除；七個 TPEx 事件／104 個不同配對已逐件覆核，但全域公司行動來源覆蓋、label-comparability 與 label-eligible 狀態不變。旁表 SHA-256 `bc4b8bc2d9515bb0b79b84eaa88b3df79752b490013a656b6bd99142f91e6f0e`，見[3680／2023 條款補證](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v6-36802023-現金增資條款補證)。

2026-11-09 新增 MOPS 原件旁表 v7：9906／2024-09-10 除權公告精確映射 20 個 v8 樣本－事件配對，確認資本公積轉增資 NT$18,170,100、交易日及基準日；每股配股率與員工酬勞轉增資股數未列，故不改父標籤。八個 TWSE／TPEx 事件／124 個不同配對已逐件覆核；全域公司行動來源覆蓋、label-comparability 與 label-eligible 狀態不變。旁表 SHA-256 `a8ed8dbd1876e9afe7ac63ec539603138e4046e685b540a051cd008a15f9e248`，見[9906／2024 除權公告補證](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v7-99062024-除權公告補證)。

2026-11-09 新增 MOPS 原件旁表 v8：2892／2022-08-04 對應 20 個 v8 樣本－事件配對，確認每股現金股利 NT$1.00、股票股利 NT$0.20 及其日期；以 TWSE 前收盤重建之參考價候選與官方 25.44 元吻合。20 個父樣本仍待逐窗整合，沒有更新目標或成熟時間；九個 TWSE／TPEx 事件／144 個不同配對已逐件覆核，全域公司行動來源覆蓋及 label-comparability 狀態不變。旁表 SHA-256 `eb16873bf6f77eaa935989e4ddc4f3ba3515da92090f6c67779abc007fcba1f9`，見[2892／2022 股利條款補證](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v8-28922022-現金及股票股利條款補證)。

2026-11-09 續作新增兩個 TWSE 條款旁表，累計更新為十一個事件／184 個不同樣本－事件配對。v9 1101／2018-07-26 的發行人現金與股票股利條款可重建官方參考價及權值加息值；v10 3016／2022-04-21 的 MOPS 公告確認 3,300,000 股現金增資、NT$82 發行價與員工／原股東／公開承銷配額，但未直接列原股東每股配額比率。兩事件各映射 20 個 v8 父配對，仍保留父標籤、因子及成熟時間；沒有新增 label-eligible 樣本，全球 action coverage 與 label-comparability gate 仍為 false。詳[1101 條款補證](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v9-11012018-除權息條款補證)與[3016 條款補證](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v10-30162022-現金增資條款補證)。

同次續作另產出 TWSE 1101／3016 scoped action-label 候選旁表 v1，將 40 個已覆核的樣本－事件配對接上 80 個股票開盤端點及 80 個 benchmark 日期，以調整後股票開盤比率對 TAIEX TRI 開盤代理計算整數 bp 超額報酬，成熟時間維持 exit date 09:05。候選 ZIP SHA-256 `c8d1cc988d4573344395454d9cf12644d934650ec635e7ccd18bdefa3929dc75`；v8 父列仍排除，E0–E3 v4 與正式 DB 未改，新增正式 label-eligible 為 0。這是兩個事件旁表的候選結果，不代表全域公司行動來源完整、標籤可比性或 PIT 通過；詳[標籤候選旁表](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-09-twse-11013016-權利事件標籤候選旁表-v1)。

2026-11-10 新增 v11 條款旁表：3016／2017-12-08 的 MOPS 公告與發行人 2017 公開說明書確認總增資 30,000,000 股、發行價 NT$29.80、增資前普通股 244,401,315 股；依總發行股數／增資前股數重建的參考價與權值四捨五入後符合 TWSE，因子亦與 v8 相同。此事件映射 20 個 v8 配對，父標籤仍排除；v1–v11 累計為十二個事件／204 個不同樣本－事件配對。另產出 scoped label 候選旁表 v2，包含 60 列、120 個股票開盤端點與 120 個 benchmark 日期，ZIP SHA-256 `e96edd4683615a3a121914ad8f002caf120fc5a5e0a06ff2aae3a75294a025d4`。v8 父包、E0–E3 v4 與正式 DB 均未變，正式 label-eligible 增量仍為 0；全域 action coverage、label comparability 與 PIT gate 未通過。詳[3016／2017 條款補證](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#v11-30162017-現金增資條款補證)及[標籤候選旁表 v2](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-10-twse-權利事件標籤候選旁表-v2)。

2026-11-11 接續完成 TPEx `4114/2014-08-15`／`4743/2014-08-25` 既有旁表盤點、TWSE `TWT49U`「權」144 有鍵事件條款全面稽核、以及獨立權利候選旁表 **v5**：
- 已補登既存在本機之 `v4` 候選旁表（80 列，納入 `4114/2014-08-15` 與官網頁實測 `45.20`，SHA-256 `9338ba57fb635aa207cc310ca64ef3eba56e16be6d856f4121f942c70c32a1b0`）及 `4743 v1`（19 候選 + 1 缺端點）；並從 TPEx 三官方端點一致擷取 `4743/2014-08-29` 開盤 **`63.80`** 與三份 MOPS ROC 103 年公告，建置 `4743 v2`（`9780d2725ce556b4d116bcf7cae9ff43f5787502c0c9c3d48a47e7461cf34cec`），達成 20/20 候選列、0 未解。
- 分 6 批完成 TWSE `TWT49U`「權」**144 個有鍵事件／2,268 組配對**的官方 `TWT49UDetail` 擷取與 Decimal 核對，封裝為 `output/arena_twse_twt49u_quan_144_terms_audit_20261111_v1.zip`（SHA-256 `5576fc9969b5186b845e08fc911cef2f99871e2d0211fe2e124700dd730b6eb0`）：**128 事件／1,976 配對**公式精確核對通過、8 事件屬 1 位數顯示精度待公告補證、6 事件公式歧義或負權值現增、2 事件含員工紅利轉增資；**4 個基線無鍵事件／42 組配對**（雖新版 `twt49u_2026.json` 已有鍵但本輪嚴格維持排除）與 **251 個「權息」事件／3,957 組配對**留在未解範圍。
- 產出整合版獨立候選旁表 **`output/arena_rights_label_candidates_20261111_v5.zip`**（SHA-256 `ef01c42fac24784641c47b7280ac64c74a824bada53561999465353633399a8c`）：共 **1,988 列唯一 `sample_id` 候選（131 事件）**及 382 組 TWSE「權」未解配對；同步產出跨粒度狀態重整包 `output/arena_rights_and_open_status_reconciliation_20261111_v1.zip`（SHA-256 `b0c52c0280c207ea0d163de077f5aa36fbae04451795f8dac9d1f8f6784dc52d`），區分 feature candidate (439,927)、v5 scoped label candidate (1,988) 與正式 label-eligible (**仍為 0**)，E0–E3 v4 及 v8 不改寫、未訓練或上傳。詳[TWSE 144 事件稽核與 v5 旁表](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-11-twse-twt49u權類-144-有鍵事件分批條款稽核與獨立候選旁表-v5)。

2026-11-11 本輪首輪 E0–E3 剩餘缺口查核與本機資料包交付完成（所有 8 份基線 ZIP 原封維持不變）：
- 建立 **`output/arena_rights_label_candidates_20261111_v6.zip`**（`711,868` bytes，SHA-256 `899762d79ce7850ec979b70cb157584dcd8132ca41f69e07746fec4a2024b01a`）：繼承 `v5` `1,988` 列並淨新增 `3,952` 列唯一 `sample_id`（Bucket 1 `197`、Bucket 2 `44`［含 `3665` 雙行動 7 列］、Bucket 3 `2886` 補開盤 `4`、Bucket 4 無鍵 `32`、Bucket 5 權息 `3,382`、Bucket 6 TPEx `290`、Bucket 9 TPEx `3260/4123/5263` 補開盤 `3`），共 **`5,940` 列 scoped candidate**；原 7,690 權利未知母體維持未解 **`1,753` 列**（對帳 `5,937 + 1,753 = 7,690`）；配對粒度對帳 `1,988 + 3,959 + 1,753 = 7,700`；新增正式 `label-eligible` = `0`。
- 建立 **交付物 A — `output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip`**（`52,403,419` bytes，SHA-256 `69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74`，標記 **`exploratory / not PIT`**）：維持固定 `453,450` 列、`30` 特徵（與 `v4` 逐位元雜湊 `f1ae5eb578ccee63091f70e68b26d28bd10f585cdc819ae28fb955df480c7feb` 一致、0 audit 欄混入）及 `3,023` 決策日（`2014-04-08..2026-11-06`），明確提供四態與缺值遮罩：**`feature_candidate = 453,450`、`scoped_label_candidate = 445,867`、`unresolved_sample = 7,583`、正式 `label-eligible = 0`**；`2025 = development_only`、`holdout = unavailable`。
- 建立 **交付物 B — `output/arena_e0_e3_source_and_gap_evidence_20261111_v1.zip`**（`37,250,244` bytes，SHA-256 `f15ce9a94928a900961e21df59946521a357407c9e8b9364ece6e428aa58bd20`）：封存 **`1,247` 份**官方 HTTP 原始回應、`520` 列逐事件與 `83` 查詢鍵開盤端點處置表、Bucket 7 (`64` 鍵與 `2886` 4 鍵去重後 `68` 鍵、0/64 可補) / Bucket 8 (`2,008` 窗口 0 命中) / Bucket 9 (`607` 不完整開盤列／`572` 鍵)、全成員 SHA-256 及受控獨立讀回收據（`e0_e3_deliverables_readback_v1.json`）。詳[本輪首輪全量資料整備報告](../03_data/ML_ARENA_HISTORICAL_RESEARCH_DATASET.md#2026-11-11-e0e3-首輪全量來源查核候選旁表-v6輸入包-v5交付物-a與證據包交付物-b)。
