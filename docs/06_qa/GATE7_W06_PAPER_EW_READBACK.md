# W06 同池 Paper／Equal Weight 首輪讀回

## 12/18 隔離工程驗收

[W05 重播](../../app_module/gate7_scheduled_replay.py) 透過已驗 query 取得 12/17 的 canonical 設定，沿用 scheduled runtime 轉換、StrategyConfigurator、staged evaluator 與 fixed 排名。12/16 截止的 145 × 60 bars 重播有 29 檔可評分，116 檔保留淘汰原因，前十依序為 3260、2471、3036、3702、7717、3035、2395、3661、3081、6526。產業時鐘與情境走隔離正反例，實際當日無完整產業版本，只能認列價格後段。[真實資料驗證](../../tests/test_gate7_scheduled_replay.py)

[W06 帳本](../../ml_module/gate7_paper_comparison.py) 原始 150 檔，Manual 與 A0 交集 145 檔固定 EW，scheduled 可評分數不改分母。四個 Top 10 加 EW 共 185 列。12/17 上一梯 165 列與兩市零股原件 hash 一致，缺首撮時量；12/18 四檔處置仍待當時限制及預收證據。舊目標 CSV 缺各臂同時可得證據，強制 observation-only。185 列均 pending，未公布淨報酬。

合成正例以每臂 NT$100,000、逐邊 4.98 bp 最低 20、稅費整元截位、普通股賣稅 30 bp、每邊滑價 15 bp 驗雙邊成交額、成本、現金與費後結果。整股數、零股盤中撮合、處置、公司行動與 H20 日曆各自檢查。無共用交易證據前不推估實際成交。[帳本測試](../../tests/test_gate7_paper_comparison.py) · 整合回歸 `output/tasks/gate7-closure-20261218/full/summary.json` · [啟動卡](GATE7_W13_DELIVERY.md)

以 [A0 12/16 鎖單](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/decision_20261216.json) 對帳當日研究母體。決策檔 SHA-256 為 `f831b69581f8001a6b5afb415141495fec419c8af9a93736efad5b008d48d45e`。母體以 `roster` 固定 150 檔，`signal_ranking` 有 148 檔，3491、6173 的分數未列。Top-10 全在母體。這批可供 A0 研究重播及 EW 對帳。Active Rule 與 Manual Rule 仍缺同母體、同時點的逐檔分數。

| 組別 | 目標權重 | 12/17 日價檔觀察 | 成交與 H20 狀態 |
|---|---|---|---|
| 研究 Equal Weight | 每檔 1/150，總和 1 | 150/150 有數字開盤欄 | 逐檔限制及成交待驗，未解保留原分母 |
| A0 鎖單 | 10 檔各 1/10 的隊列比較設定 | 10/10 有數字開盤欄，3529 鎖單標記處置 | 開盤欄是價格觀察。缺執行及限制證據時不推定成交 |

## 開盤欄對帳

已依 12/16 正式日常發布 terminal 的 `status_payload.development_output_root` 找回 Manual Rule 完整決策原件。其檔案 hash `118241ed…3725` 與 Rule receipt 的 lineage 一致，共 1,931 個候選。原件分數與 W06 重播的 147 個共同可評分代碼 **147/147 逐檔一致**。此補核支持重播分數確實對應當日保存的 Manual Rule 分數。Scheduled Recommendation 仍是另一個 Rule 身分。 [12/16 發布 terminal](../../output/formal_daily_publications/scheduler/receipts/4a5a164faddc45a8bf7a30d1708ed1a2.json)

既有 `research_sleeve_backtest.evaluate` 已用三臂目標名單作負向接線演練。逐列提供原始開盤觀察，在欠缺可成交及公司行動證據時保留 unverified。Manual 10、A0 10、EW 145 三臂均在首筆不合格報價拒絕整批，沒有產生成交、現金帳或 NAV。演練使用同一合成時鐘及測試費用設定，正式比較仍須鎖定實際可得截止及費用。帳本回歸 19 項通過，涵蓋不可成交留現金、防遞補、待退出持倉保留與公司行動應收。 [隔離 QA](../../output/tasks/gate7-six-20261217/w06-paper-custody/summary.json)

### 145 檔共同子集的進場對帳

已從 Rule 重播分數及 A0 鎖單的交集產出 165 列目標權重帳。Manual Rule、A0 各 10 列且各為 1/10，EW 共 145 列且各為 1/145。三臂權重分別合計 1，全部可對應 12/17 日價的數字開盤欄。所有進場仍為 unverified，保留零正式 credit。

| 組別 | 目標列 | 鎖單通知涵蓋 12/17 的處置 | 受影響目標權重 |
|---|---:|---|---|
| Manual Rule | 10 | 3529 | 1/10 |
| A0 | 10 | 3529 | 1/10 |
| Equal Weight | 145 | 3529、6274、8046 | 3/145 |

處置日期取 A0 鎖單附件，6213 的通知截至 12/16。開盤欄只做進場價觀察，仍需核處置措施及撮合可行性。研究對照預留 Phase 0.5 費稅與 30bp 滑價的同條件驗證。Rule 為 12/16 13:25 台北決策，A0 資料鎖定時間為 12/17 07:50 台北。兩者價量訊號均截至 12/15，限制資訊的截止仍須統一。12/17 未見結算檔，該日晚間 audit 記 TPEx 公司行動來源 HTTP 522。留待新收據驗證，不能以日價模擬成已成交。

[目標權重 CSV](C:/Users/archi/.codex/visualizations/2026/12/16/01a28035-4fd9-7402-b61d-fe814d23082e/gate7_w06_intended_entries_20261217.csv) SHA-256 `cad37976c9acc4b1ee48e281c32e0f4d8dcc513ff5f99e6e3dc8bade466729bc`。見 [12/17 A0 audit](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/audit/20261217T214704_f719124e.json)。

Rule History 補核顯示 12/16 與 12/17 的 manifest 均為 complete，實際各發布一筆 rank 1，代號 1591，selection capacity 為 1。12/16 策略為 manual-rule-only-daily-rank-v1、政策 foreground-owner-bound-v1、score config 1a11086f…，台北 13:25:21 決策。1591 不在 A0 150 檔。12/17 machine Rule bundle 提供截至 12/16 的行情與身分。這些檔案可追溯 Rule 選擇，仍缺同母體、決策截止及完整分數。下批改驗上游 ranker 的可重播全分數輸出，停止重掃 History manifest。

[12/16 Rule History](../../output/formal_daily_publications/rule_history/2026-12-16/manifest.json) · [12/17 Rule History](../../output/formal_daily_publications/rule_history/2026-12-17/manifest.json)

### 固定來源排名重播

使用既有 bundle 驗證器和 Rule ranker 做唯讀重播。固定行情 window hash 為 `9be3ddb30bf846b7ed51bb824f18068714bb3ebd9bd638317f11e943c05ad46e`，行情截至 12/15。1,931 檔全池重現 1591、10,000 bp。A0 150 檔有 147 檔可在 Rule window 評分，0050、0052、0056 不在該 window。再與 A0 有分數的 148 檔相交後，有 145 檔兩臂均有分數。3491、6173 僅 Rule 有分數。保留原始 150 檔分母，145 檔是研究共同可評分子集。

| 145 檔共同子集 | 前十名 |
|---|---|
| Manual Rule | 2471、7765、3029、3529、4576、2395、2468、2464、3715、6285 |
| A0 | 7765、3529、2471、4576、3029、2345、2395、3715、6285、3661 |

前十名重疊 8 檔。共同子集 EW 各 1/145，另列 150 檔原始母體 EW。名單屬同股池排名診斷，決策截止、交易限制、成交與成本後結果仍待一致化。首次重播在研究名單未排序時被排名器拒絕，比照既有 sorted-and-unique 契約修正後通過。[147 檔分數與重播收據](../../output/tasks/gate7-six-20261217/rule-replay-v2/main.log)

以 `證券代號` 比對 12/17 的 [TWSE 日價](F:/Min/Python/Project/FA_Data/daily_price/20261217.csv) 及 [TPEx 日價](F:/Min/Python/Project/FA_Data/daily_price_tpex/20261217.csv) `開盤價` 欄，使用原始鎖單順序。12/17 的一般隔離 Paper snapshot 只有七筆部位，與 A0 cohort 不同。標記 degraded 且 formal_credit=false，不能用該 snapshot 替代本表的執行帳本。

| 代號 | 開盤欄 |
|---|---:|
| 7765 | 461.0 |
| 3529 | 3500.00 |
| 2471 | 101.5 |
| 4576 | 252.5 |
| 3029 | 150.5 |
| 2345 | 1750.0 |
| 2395 | 695.0 |
| 3715 | 165.5 |
| 6285 | 246.0 |
| 3661 | 4715.0 |

鎖單預定退出為 2027-01-18。已完成同池候選及開盤欄交叉核對，實際成本、可成交性及淨績效尚無可認列結果。下一批須有同日 Rule 分數與可得時間、交易限制、成交費用、四態退出及共同時鐘。同一份 150 檔名單應保存分數缺值、未成交與未解曝險。未成交配置留現金，不能將 3491／6173 移出 EW 以提高覆蓋。只有具足夠真實可比樣本後才計算 Gate 5 績效。

### 本梯次驗收時鐘

12/17 逐列零股接帳表已讀回 165 個唯一策略／股票鍵。每列保留目標及行情 SHA、原開盤與首筆零股價、全日零股股數及處置期限。診斷股數均未超過同股全日股數；首筆撮合時間與股數留空，全部 165 列維持 pending 與零正式 credit。QA 收到有時點的撮合原件後可直接按策略、股票、交易日對帳。 [逐列 CSV](C:/Users/archi/.codex/visualizations/2026/12/16/01a28035-4fd9-7402-b61d-fe814d23082e/gate7_w06_odd_lot_execution_pending_20261217.csv) SHA-256 `e0afa3709de417383c40fb8f563ed574d0f5fcfaf20b91e52cf07f9ac433ef1e`。

12/17 兩市官方盤中零股日檔已回讀，資料日均為 20261217。145 檔共同池全數唯一命中且首筆價格、全日成交股數皆為正，上市 116、上櫃 29。零股首筆價與原日價開盤欄不同的列，Manual Rule 7/10、A0 8/10、EW 125/145。改用零股首筆價、沿用原配置診斷的本金與費用，三臂保留現金依序為 NT$4,045.97、NT$5,579.12、NT$34,032.04。EW 仍有 36 檔配置不足。已驗價格覆蓋與敏感度，首筆撮合時間、該筆可用量及處置可成交性仍待驗。兩份原件如下。

- TWSE TWTC7U 1,388 列，SHA-256 `28cae6a9afca7ff637c928ab9809cc505bb6aad5fe9bad0b8469b1079795bb89`。 [官方查詢](https://www.twse.com.tw/rwd/zh/afterTrading/TWTC7U?date=20261217&response=json) · [本機原件](C:/Users/archi/.codex/visualizations/2026/12/16/01a28035-4fd9-7402-b61d-fe814d23082e/gate7_w06_odd_lot_twse_20261217.json)
- TPEx oddQuote 1,017 列，SHA-256 `bea2fcadaa1a7ee98b48471b61d961e650f31a8f45d670c9144b0a7dc10400e2`。 [官方查詢](https://www.tpex.org.tw/www/zh-tw/afterTrading/oddQuote?date=2026%2F12%2F17&response=json) · [本機原件](C:/Users/archi/.codex/visualizations/2026/12/16/01a28035-4fd9-7402-b61d-fe814d23082e/gate7_w06_odd_lot_tpex_20261217.json)

**零股來源已驗到制度及欄位，逐筆原件待驗。** 盤中零股有自己的撮合階段，首輪由 09:10 起，個股可能因延長撮合另有時鐘。前述一股情境沿用日價開盤欄，只能量化配置；要用零股執行口徑，前向進場須另驗該階段第一筆合格價量。TWSE 的 TWTC7U 日檔可提供第一次成交價及全日成交量，公開歷史入口可定位；TPEx 也有盤中零股每日收盤行情與盤中撮合揭示。日檔層級只能支持價格或覆蓋診斷，逐列成交須有撮合時點、當時可得數量、處置與預收條件，以及未成交和現金的對帳。先用已有來源核第一筆價量及兩市覆蓋，缺同時點證據的標的保留 pending。 [TWSE 撮合規則](https://twse-regulation.twse.com.tw/ENG/EN/law/DAT0201.aspx?FLCODE=fl007115) · [TWSE 歷史入口](https://www.twse.com.tw/en/trading/historical/twtc7u.html) · [TWTC7U 欄位](https://eshop.twse.com.tw/zh/product/detail/0000000076a82f740176b1af54b5001c) · [TPEx 盤中零股制度](https://www.tpex.org.tw/zh-tw/mainboard/trading/rules/odd-lot.html) · [TPEx 每日行情](https://www.tpex.org.tw/zh-tw/mainboard/trading/info/odd-lot/pricing.html)

以 12/17 上一梯的三臂開盤欄做配置壓力測試。165 列與兩市日價逐列相符，目標檔 SHA 與上表一致。用 NT$10 萬單袖、15 bp 買邊滑價、4.98 bp 手續費、整元截位與最低 NT$20，不遞補。這是事後價格診斷，未套處置撮合或逐筆委託限制。

| 一股為單位 | 可配置檔數 | 資金不足檔數 | 模擬名目金額 | 模擬手續費 | 保留現金 |
|---|---:|---:|---:|---:|---:|
| Manual Rule | 10 | 0 | NT$95,898.05 | NT$200 | NT$3,901.95 |
| A0 | 10 | 0 | NT$94,231.19 | NT$200 | NT$5,568.81 |
| Equal Weight | 109 | 36 | NT$63,587.88 | NT$2,180 | NT$34,232.12 |

同資金假設下改用千股單位，三臂皆無可配置標的。Equal Weight 一股情境保留約 34.23% 現金，其中 36/145 目標權重無法買入，其餘現金來自已可配置標的的股數取整等差額。接正式可比較的研究帳本前須明定成交單位及其適用的時段原件，保留現金與曝險差距，再讀費後結果。TWSE／TPEx 日價 SHA-256 分別為 `38468e500e5bd0798c59e74551d7f508f66629d64140a6589f8d8a16ac5100e4`、`7ef6e25c23025f91ab8837c4c15e402fd52781b4a1b07c29778b7be1acfbe1c0`。

隔離帳本現將配置不足以買一股並支付手續費的標的，明列為 `insufficient_allocation`。該標的配置保留現金，其餘標的依原等權配置下單。以兩檔各配置 NT$100 的案例驗證，報價 NT$90 的標的因最低費 NT$20 跳過，另一檔成交 NT$80，餘額 NT$100。21 項帳本測試、編譯與量化檢查通過。此收據可供接帳區分資金不足與行情、處置及退出阻塞。 [隔離 QA](../../output/tasks/gate7-six-20261217/w06-unaffordable-entry-qa/summary.json)

五臂已合併成一份進場驗收投影，185 個唯一的策略／股票列，各臂目標權重合計 1。逐列載有目標原件及市場狀態 SHA、價量末日、預定進出場與已驗處置條件。九列有處置，均保留撮合與預收查核；所有列的執行證據維持 pending，零正式 credit。12/18 台北 08:49 查核時，當日兩市日價與 A0 結算尚無檔。新原件到達後以此表逐列接入，保留同股跨臂身分與各自現金帳。 [進場驗收 CSV](C:/Users/archi/.codex/visualizations/2026/12/16/01a28035-4fd9-7402-b61d-fe814d23082e/gate7_w06_execution_readback_input_20261218.csv) SHA-256 `7fbffa4bf60b60f17bb495f3b8edc67b53f2a21fef786cc2137492d01e3e3545`。

V27 HGB control 的 T-1 逐股分數轉為第五個離線研究對照。取 145 檔子集排名前十，各 1/10，總權重讀回精確等於 1。與 Manual Rule、A0 的前十均無交集，與 scheduled Rule 離線前十重疊 3081。進場日期間 6274 為處置股，占該臂 1/10。Top-10 等權是為了與同池策略比較採用的研究設定。模型原生收據各臂仍按原 Top-5 或混合規格保留。此表沿用原 300 檔轉換後的分數，正式資格、成交與費後結果待驗。 [V27 研究目標權重 CSV](C:/Users/archi/.codex/visualizations/2026/12/16/01a28035-4fd9-7402-b61d-fe814d23082e/gate7_w06_v27_hgb_t1_intended_entries_20261218.csv) SHA-256 `8fcd492268e2d1295bb016af15104c409942c0c999a4ae2b27179344190866ee`。

A0 自然研究帳本自 12/01 至 12/17 的 12 份 `SETTLED` 日收據皆已重算 SHA-256 並與 manifest 相符。合計 120 筆全為買進。逐檔重算買進量等於淨量，價格等於原開盤觀察，賣量、抵銷量與抵銷比例全為零。這已驗最初累積期帳本，仍無自然雙邊可供驗抵銷費用。現有鎖單首個原定退出日為 12/30。只有在退出與新買進同股、同日、同價且皆有可驗成交時，才會產生第一批可驗的非零抵銷。 [A0 順序清冊](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/manifest.jsonl)

已讀回原 Phase 0.5 的獨立驗收與 settled replay。重算報告 SHA-256 `60845b5a51ba8c9885bf84eb5e314b47918f73394bbad7c7f7f00de4cedd2418` 與 gate 的鎖定值一致。原 A0／A1／A2 兩段期間共六組均有日 NAV、成交及延後退出 parity，gate 記 3,456 筆配對帳本日、173 股日權利事件對帳。跨袖抵銷可沿用其驗收契約：同股同日同價，抵銷量為買賣較小者，逐日淨方向保持一致，抵減不得超過原成本，未平倉數須對回買賣腿。原收據適用當時凍結名單與 21 槽帳本，這批 145 檔四臂須另驗逐腿與源時鐘。 [獨立驗收](../../output/tasks/ml-arena-sweep-20261129/evidence/phase05/phase05_gate.json) · [六組 parity 日誌](../../output/tasks/ml-arena-sweep-20261129/qa/phase05-settled/settled-replay.log)

隔離袖子帳本現已支援 Decimal 手續費基點及可選的整元費稅截位。預設沿用原整分行為。以 4.98 bp、最低 NT$20、賣方稅 30 bp 的固定案例，NT$100,000 成交逐腿手續費均為 NT$49，賣方稅 NT$300，測試確認淨現金。帳本及消費端隔離回歸 31 項通過，編譯與量化 guard 均通過。此修改解決費率精度與費稅截位。Phase 0.5 原 A0 固定名目、退出計費與跨袖抵銷仍有各自契約，尚未等價驗收。 [31 項隔離 QA](../../output/tasks/gate7-six-20261217/w06-fractional-cost-qa/summary.json)

原 Phase 0.5 費用拆解已用程式常數和 Decimal 重算。對普通股，原方法以 TWD 100,000 估算手續費，使用 0.0498% 後取整 TWD 49，最低 TWD 20；賣方證交稅 TWD 300。來回 30 bp 均拆為逐邊 15 bp，合為買 19.9 bp、賣 49.9 bp、基礎來回 69.8 bp，原 A0 另套實際退出與抵銷時的成本口徑。這些是固定研究程式參數。本批修正前，隔離 `CostPolicy` 的純手續費率只收整數 bp，無法精確表示 4.98 bp 原率或 4.9 bp 基準估算，而且費用取分的做法不同。若要沿用原 Phase 0.5，先使用可保存精確費率與取整規格的實作，或把近似費率清楚列為另一個研究情境。 [Phase 0.5 拆解](../../output/tasks/ml-arena-sweep-20261129/trace_replay.py#L121) · [費率常數](../../financial_module/banktaiwan_cost_policy.py#L21)

費用口徑補核。12/17 的 A0 原始結算十筆均為買入，逐筆以 Decimal 驗 `shares × open` 對回 slot `basis`，十筆全數相符且全部是標準化零碎股數。原 A0 以開盤價分配份額，於退出時計入買賣成本及跨袖抵銷回饋。隔離 `research_sleeve_backtest` 則對每個買賣方向各施用 `slippage_bp`，按整股計成交，進場即扣手續費及最低費，退出另扣證交稅。其目前逐袖執行，未提供原 A0 的跨袖抵銷。下一個比較驗收點是共用模擬本金、股數與成交單位、每邊滑價、最低費、稅及抵銷政策凍結。若 30 bp 指來回，直接把 30 填入逐邊欄會變成來回約 60 bp。可沿用 A0 的開盤與持倉觀察，四臂費後數字須依同一套帳本重算。 [A0 原結算](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/settlement_20261217.json) · [隔離帳本](../../ml_module/research_sleeve_backtest.py)

12/18 五臂最低手續費敏感度已用目標 CSV 的固定 SHA-256 與隔離帳本的 Decimal 計費函式重算。診斷情境假設 H20 總本金 NT$200 萬，每袖單邊成交名目 NT$10 萬，每股各有一筆等額成交，手續費 4.98 bp、整元向下取整、最低 NT$20。四個 Top-10 臂單邊各 NT$200（20 bp），145 檔 Equal Weight 單邊 NT$2,900（290 bp）。單筆名目至少 NT$42,168.68 才會計至 NT$21。估算只含手續費，撮合、股數、抵銷、滑價與稅留待執行證據；NT$200 萬僅作診斷。接帳時須先固定共用本金與成交單位，逐臂列出命中最低費的訂單數、未下單權重與保留現金，才能解讀 EW 的費後差距。 [五臂輸入 CSV](C:/Users/archi/.codex/visualizations/2026/12/16/01a28035-4fd9-7402-b61d-fe814d23082e/gate7_w06_execution_readback_input_20261218.csv)

另將 W05 的同截止 scheduled Rule 離線前十名轉為第四臂的逐股目標權重，10 檔各 1/10，讀回合計精確為 1。按既有進場日狀態原件，7717 的處置覆蓋此臂 1/10。原三臂對照仍取原 CSV。第四臂與三臂共用 145 檔可評分母體，後續比較須用相同撮合、預收、費稅、滑價與退出契約。全部列仍為執行待驗與零正式 credit。 [第四臂目標權重 CSV](C:/Users/archi/.codex/visualizations/2026/12/16/01a28035-4fd9-7402-b61d-fe814d23082e/gate7_w06_scheduled_rule_t1_intended_entries_20261218.csv) SHA-256 `41e23fa1fd435286e1128105302b25cd7d22954bf83c972ceec37f83df03e1cc`。

已讀回兩梯 CSV 並驗證 SHA，按同一臂逐股以有理數比較目標權重。以下用半數絕對權重差計單向名單變動，兩梯各臂權重總和皆為 1。

| 比較臂 | 兩梯重疊 | 單向目標權重變動 | 新增 | 移出 |
|---|---:|---:|---|---|
| Manual Rule | 6/10 | 2/5 | 3661、5274、6526、7717 | 2464、2468、3529、3715 |
| A0 | 7/10 | 3/10 | 5274、6925、7717 | 3661、3715、6285 |
| Equal Weight | 143/145 | 2/145 | 7717、8099 | 4977、6271 |

以上為相鄰梯次的選擇差，供成交與成本核對。H20 策略以每日 1/20 袖子建帳，實際換手須由當日進場、到期退出、跨袖抵銷與未解部位計算。

12/18 共同池與當日已驗的 [盤前 split taxonomy bundle](../../output/formal_daily_publications/pit_taxonomy_preopen_split_v2/2026-12-18/bundle_manifest.json) 逐股對帳。145 檔全在雙市場分母、taxonomy eligible 清單與 Rule 母體交集，皆為普通股，其中上市 114、上櫃 31。A0 原始 150 檔中，0050、0052、0056 在該分母之外。另兩檔 3491、6173 在分母內且符合普通股資格，缺的是 A0 分數。保留這兩種缺口以便後續核完整母體覆蓋。這是盤前 bundle 的身分對帳。08:20:29 完成的分類未回推為兩臂原決策當時已知，正式 PIT proof 與共用截止仍待驗。

12/18 梯次的逐股目標權重已另存，從兩份已核 SHA 的鎖單／分數原件依排序重建。CSV 讀回 165 列，Manual Rule、A0、EW 分別為 10／10／145 檔，每臂用分數表示的權重總和精確等於 1。全部列維持 `execution_status=unverified`、`formal_credit=false`。此檔供 QA 與後續撮合收據逐列對帳。 [12/18 目標權重 CSV](C:/Users/archi/.codex/visualizations/2026/12/16/01a28035-4fd9-7402-b61d-fe814d23082e/gate7_w06_intended_entries_execution_20261218.csv) SHA-256 `ee17d52bee9ca0c3a9c425ab3950ab77cb43f50a8d9f19c84faf087500febcb8`。

下一梯 [12/17 A0 鎖單](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/decision_20261217.json) 預定 12/18 進場、2027-01-19 退出。與上一梯逐股比對，Top-150 重疊 148 檔，新增 7717、8099，移出 4977、6271。兩梯各 148 檔有訊號，均缺 3491、6173。Top-10 重疊 7 檔，新進 5274、6925、7717，移出 3661、3715、6285。新梯次須重建同日共同池，不沿用前一梯的 145 檔交集。

12/18 進場 Top-10 的 3529 與 7717 都有處置旗標。7717 的通知自 12/18 生效至 12/29，因此只出現在進場日選股限制，未列入 `per_symbol_restriction_notices` 的決策日全池摘要。驗收時分別保存決策日狀態及進場日撮合限制，並對 EW 全池另核進場日限制。 [A0 欄位產生邏輯](../../output/tasks/ml-arena-a0-phase3-20261130/a0_paper.py)

已用 A0 鎖單引用的 [市場狀態原件](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/raw/status_recovery/cms_20261217T134505747761Z-e604f9fc8e/snapshot.json) 與既有 `status_flags`，逐股套用至 12/18 進場日。snapshot SHA-256 `7bc628243f930914dea4344468b1427a7971f153d3b79249887427821195c491` 與鎖單一致，台北 12/17 21:46:44 保存，八項來源均成功。Manual Rule 的處置股為 7717，影響目標權重 1/10。A0 為 3529、7717，影響 2/10。共同 EW 為 3529、6274、7717、8046，影響 4/145。共同 145 檔皆有狀態列，未見暫停或終止旗標。A0 原 150 檔有 0050、0052、0056 三檔缺狀態列。這批只證綁定原件涵蓋與處置窗。進場時實際撮合、成本與成交仍待核，三檔缺狀態不得預設可成交。

再循 snapshot 的 `raw_path` 重算上市／上櫃名錄、停復牌、處置與終止上市櫃共八個原始回應。8/8 HTTP 200，檔案長度與 SHA-256 均與 snapshot 及鎖單三方相符。上市名錄原件資料日 12/16，上櫃 12/17。處置原件明列四檔皆約兩分鐘人工撮合。3529、7717 逐筆預收全額價金或證券；6274、8046 在單筆 10 或累計 30 交易單位以上觸發同一要求。這些是 12/18 共同撮合模型應核對的條件，實際排隊與成交仍待交易時段原件。 [上市處置原件索引](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/raw/status_recovery/cms_20261217T134505747761Z-e604f9fc8e/snapshot.json)

從 12/17 日常發布 terminal 的 `development_output_root` 讀回 Manual Rule 當日 1,931 筆 `candidate_scores`。檔案 SHA-256 `8ac5889ee3351a01f869dfee3b1746cff9e473eda104d67616ff034ce2a007ce` 與同日 Rule receipt 相符。逐檔交集為新梯次 145 檔。分母 150 中，0050、0052、0056 缺 Rule 分數，3491、6173 缺 A0 分數。沿用各臂原件排序及同分順序，Manual 前十為 2471、4576、7717、7765、3661、3029、6285、6526、2395、5274，與 A0 重疊七檔。新梯次共同 EW 目標權重各 1/145，另保留 A0 原母體覆蓋。Manual Rule 決策為 12/17 台北 13:25:55，兩臂價量訊號均以 12/16 為末日。共用可得截止、scheduled Rule、撮合、費用及 H20 outcome 仍待驗。 [12/17 發布 terminal](../../output/formal_daily_publications/scheduler/receipts/65ed387cd5d34b26a37aaaf640a8e85b.json) · [同日 Rule receipt](../../output/formal_daily_publications/rule_history/2026-12-17/receipt.json)

12/18 08:14 自然補送的 [12/17 A0 研究結算](../../output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective/settlement_20261217.json) 已驗檔案 SHA-256 `602f735fee06cafd58123a77085371dab804da6c22f6361f16dc1a9361ad651f` 與 manifest 一致。其 `decision_sha256` 符合 12/16 鎖單，十筆 slot 10 研究 Paper 買進的代碼與開盤報價均與本頁 A0 對照一致，含處置標記的 3529。此增量支持 A0 原帳本的進場建模。3529 的共通撮合可行性與 Manual Rule／EW 的執行、成本及 H20 退出仍待三臂同契約證據。

鎖單原件的 `decision_date`、`execution_date`、`planned_exit` 分別為 12/16、12/17、2027-01-18。12/17 起可核進場面，逐列驗共同截止、三檔處置措施及可成交時鐘，有合格證據後才形成執行帳本。H20 的結果最早在原定退出日有可用的退出及費用證據時核驗。遇延後退出、未收到公司行動款項或成交待確認，原部位和曝險保留待解。1/18 是這一份 A0 鎖單的預定退出日。三臂比較仍須先證明共同契約，Gate 5 仍需足量可比梯次。
