# 策略回測實驗室功能說明

> **狀態判讀：**日期化段落保留其記錄時點；本文不是目前操作或即時完成度權威。操作流程與限制以 [Application Manual](../07_guides/APPLICATION_MANUAL.md) 為準，整體目前狀態以 [Project Snapshot](../00_core/PROJECT_SNAPSHOT.md) 為準。

## 概述

原P07自有「三段轉折收縮」1.0.0已交固定124，沿原Registry／單股Backtest／Broker／保存與唯讀規則卡；來源／EXE正常Main與fresh有限驗證通過，金融輸出一致，不是完整家族或有效績效。SQLite／CSV合法千分位解析修復另以新run的`historical-price-numeric-text.v1`追溯，原資料與舊結果不改。凍結規則見[原計畫§5.7](../superpowers/plans/baldr_product_completion_plan_20261006.md#57-vcp-three-contractions)，實際操作與限制見[手冊](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#三段轉折收縮研究開發來源)。

原P07布林進階`baldr_bollinger_squeeze_v1@1.0.0`已交固定121工程候選：前列20列帶寬低點＋當列真突破＋20日含當日量比嚴格>1.5，中軌出場；沿原單股producer／Broker／Registry保存與規則卡，來源／EXE正常Main及fresh有具名證據。120原包不改，Native與完整家族資格另待；凍結規格見[原補完計畫§5.6](../superpowers/plans/baldr_product_completion_plan_20261006.md#56-bollinger-squeeze)，操作見[專節](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#布林帶寬低點突破研究開發分支)。

「策略回測」標籤已升級為完整的「實驗室/策略工作台」，支援反覆研究、知識累積、快速迭代。

### 2026-09-06 執行與保存契約

推薦回放預設 `next-session-open.v2`，單股／批次／固定組合的 next_open 路徑同樣以收盤訊號於後續有效且可交易的開盤成交；缺開盤、零量、停牌不回退 close。停損停利收盤確認後再於後續開盤退出，末端沒有 session 不合成清倉。期末 open 部位、未成交原因、已實現／未實現損益與 cancelled 狀態需分開判讀；固定組合仍是 per-stock 研究，沒有完整共享現金引擎。

新金融核心採 Decimal／整數單位，推薦 UI 使用所選費率／滑價、30 bp 賣出稅與 1000 股 lot；服務 API 未指定成本會揭露假設不足。Equal Weight 使用同 frozen selections、費稅及 session，不重新選股。明選 `legacy-same-day-close.v1` 才使用舊推薦收盤假設；舊結果保留原版本，不能宣稱符合 v2。

Registry 保存 frozen execution_contract／成本／terminal policy／status；建構與 query 不建 schema、不 reconcile，維護 owner 才可顯式恢復未完成保存。跨版本或 cancelled／partial 為 Incompatible；成本／稅／lot 差異為 Caution。損毀、缺檔、未知版本拒絕比較，不重算歷史。close-to-close forward outcome 是事後診斷，不能替代撮合 PnL；人工覆盤提案不授予 Formal credit 或 promotion。

後續來源版的 unmarked Research Registry 結果讀取，先核 equity／trades 的絕對路徑精確對應目前根下該 run 的 final path，拒絕根內連結／reparse，再沿原 SHA、取消與 byte budget 讀取。只複製索引不能借原根仍在的檔案冒稱搬移成功；不改舊 metadata、不換檔或重算。這是保存回訪的防錯修復，完整搬移及固定121更新尚未交付，見[保存路徑與搬移](../07_guides/manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#保存路徑與搬移開發分支)。

固定組合模式目前仍是固定清單的逐檔研究（`fixed_basket_stock`），不是共享現金、共同再平衡的 portfolio engine；排行榜與 Registry 類型會明確標示「固定組合（逐檔）」。

操作及排錯以 [Application Manual](../07_guides/APPLICATION_MANUAL.md) 為準；執行與 Registry 的歷史驗收細節見 [TASK-04](../09_archive/TASK_LOOP_04_HANDOFF.md)／[TASK-05](../09_archive/TASK_LOOP_05_HANDOFF.md)，跨卡整合與仍未完成的外部 Gate 見 [TASK-08](../06_qa/TASK_LOOP_08_HANDOFF.md)。離線研究不等於真實 fills、有效投資證據或 V4 closeout。

### 2026-10-14 Research Lab Paper 保存快照檢視契約

Paper 保存快照查找可選擇外部 artifacts root；缺少或無效的設定只停用 Paper 查找，不應阻斷其他 Research Lab 功能。版本來源沿用 Research Lab 的策略版本選取，不自動改選最新版本；查找仍須明示策略、版本、帳戶命名空間及含時區截止時間。結果最多列出 200 筆候選，截斷時須明示；使用者選取一筆保存快照後，才讀回對應卡片。此路徑唯讀，不自動選最新項目、不建立或更新保存資料。清單候選本身尚未核對；即使 exact 讀回成功，也不代表底層來源可得性或績效資格已驗證。工作區關閉時合作式取消未完成查找並拒收過期回覆。

## 已實作功能（優先級 1-4）

### 參數與評分治理

- 新版指標配置採 Fail-Closed：未知欄位、錯誤型態、越界值與跨欄位衝突會拒絕執行。
- disabled 指標不驗證、不計算、不產生空欄位。
- 推薦打分權重採三鍵整數 bp 契約，總和固定為 `10000 bp`；Regime 重分配後仍重新驗證。
- `TotalScore` / `FinalScore` 使用 Decimal 計算並量化至 `0.01` 分，供 fixed / quantile 門檻與重播使用。

### 推薦組合回測

推薦組合回測會在歷史日期重播推薦邏輯，形成一組股票持倉，並以同一筆初始資金計算組合績效。結果包含總覽、期間明細、個股貢獻、交易紀錄與推薦診斷，用於診斷歷史回放中的個股貢獻與推薦條件；這些診斷不單獨構成訊號或策略有效性證據。

這個功能與既有「一鍵送回測」不同：
- 既有一鍵送回測：把目前推薦結果中的股票清單送去做單檔或批次回測。
- 推薦組合回測：把 Profile/Config 送去回測頁，在每個歷史再平衡日重新跑一次推薦，依持有天數建立整組投資組合。

**使用方式**：
1. 在推薦頁執行推薦分析。
2. 點擊「送推薦組合回測」，把 Profile/Config 載入回測頁。
3. 在回測頁左側「推薦組合回測」區設定每次推薦檔數、每期候選上限、持有天數、重播頻率與資金配置。
4. 使用回測頁既有開始日期、結束日期與初始資金欄位。
5. 點擊「執行推薦組合回測」。
6. 在右側「推薦組合」結果頁查看期間明細、個股貢獻與交易紀錄。

**目前限制與建議**：
- 第一次驗證建議先用最近 1 個月、每期候選上限 20，確認有結果後再放大到 6 個月與候選 50/100。
- 已驗證 6 個月 / 每週重播 / Top 10 / 候選 50 可產生結果，但正式資料量大時仍需要等待約數分鐘。
- 目前已顯示整組報酬、最大回撤、交易檔數、平均持有天數、資金使用，並完整包含 Sharpe Ratio、Sortino Ratio 與 Monte Carlo P05/P50/P95 模擬報酬等組合層穩健性指標。
- 券商表現、營收資料與更多基本面/籌碼因子尚未接入，未來應以 factor/metric layer 擴充。

### ✅ 1. 策略預設 (Strategy Preset)

**使用者價值**：
- 一鍵重跑同策略同參數
- 建立策略庫（暴衝/穩健/長期看漲等）
- 與 Regime 切換策略配置接軌

**UI 位置**：
- 左側配置面板上方
- Preset 下拉選單：選擇已存的策略設定
- 儲存/載入/刪除按鈕

**後端實作**：
- `app_module/preset_service.py` - PresetService
- 儲存格式：JSON（含版本號、名稱、策略ID、參數、標籤、時間戳）
- 儲存位置：`{output_root}/backtest/presets/`

**使用方式**：
1. 配置策略參數
2. 點擊「儲存」→ 輸入預設名稱
3. 之後從下拉選單選擇預設 → 點擊「載入」

---

### ✅ 2. 選股清單 (Universe/Watchlist)

**使用者價值**：
- 回測不再只驗證單一股票，可驗證策略是否「可泛化」
- 支援：強勢股清單、本週產業清單、口袋名單
- 可做「同策略跑多檔」出總結

**UI 位置**：
- 左側「股票代號」區域
- 模式切換：單一股票 / 選股清單
- 清單來源：從下拉選單選擇已保存的 Watchlist

**後端實作**：
- `app_module/universe_service.py` - UniverseService
- 儲存格式：JSON（含名稱、代號列表、來源、篩選條件）
- 儲存位置：`{output_root}/backtest/watchlists/`
- 支援匯入/匯出 CSV

**使用方式**：
1. 切換模式為「選股清單」
2. 從下拉選單選擇已保存的清單
3. 視工作量勾選「並行執行」；小型清單會依門檻自動採循序執行
4. 執行回測；執行期間可按「取消」停止提交新工作，系統會等待已開始的工作安全結束

**並行與保存安全**：
- 批次回測使用 `ProcessPoolExecutor`，並限制同時送入的工作數量，避免大量清單造成記憶體暴增
- SQLite / Parquet 僅由主行程集中保存，子行程不直接寫入儲存層
- 循序與並行路徑皆使用 UUID 唯一 `run_id`，避免同秒執行時互相覆寫
- Windows spawn 子行程會顯式載入策略註冊模組，確保策略 Registry 完整

---

### ✅ 3. 回測結果保存 (Backtest Run Archive)

**使用者價值**：
- 每次回測都是一次實驗（run），可保存、標記、對照
- 累積「哪些參數組合真的有效」的知識庫
- 可追溯歷史結果

**UI 位置**：
- 執行按鈕旁「保存結果」按鈕（回測完成後啟用）
- 「實驗摘要」旁「保存這次回測」共用同一保存流程；一般視窗切到結果頁時仍可操作，並顯示未保存／原 Registry run ID／不可用原因
- 右側「比較」Tab → 回測歷史列表

**後端實作**：
- `app_module/research_run_service.py` - ResearchRunService，為新保存入口的唯一 owner
- `app_module/research_run_repository.py` - ResearchRunRepository，保存 SQLite metadata
- 儲存方式：SQLite metadata + Parquet 明細檔案
- 資料庫：`config.research_run_db_file`
- 檔案目錄：`config.research_run_parquet_dir`
- Legacy：`app_module/backtest_repository.py` 仍保留作歷史資料載入與 backfill 來源

**儲存內容**：
- 基本資訊：執行名稱、股票代號、日期範圍、策略ID、參數
- 成本設定：初始資金、手續費、滑價、停損/停利
- 績效指標：總報酬、年化報酬、夏普比率、最大回撤、勝率、交易次數等
- 追溯資料：資料截止日、資料 fingerprint、策略版本、參數合約版本、成本、成交假設、Universe
- 完整資料：權益曲線、交易明細（Parquet 格式）與 hash
- 治理狀態：storage_state、integrity_status、archive / promoted guard

**使用方式**：
1. 執行回測
2. 回測完成後，在設定或結果頁按保存；結果頁的入口只接受當次單股執行，不接受歷史讀回或推薦回放
3. 輸入執行名稱和備註
4. 系統寫入 Research Run Registry。後續可在「Registry 比較」子頁選取 2 至 5 個 registry run 進行 comparability 與結果並列檢視。

安全限制：

- 新一輪回測開始後，舊 pending result 不可保存。
- 已成功寫入 run 但畫面清單刷新失敗時，原 run ID 仍明示且保存入口停用，避免將 UI 刷新錯誤當成保存失敗再寫一份。
- hash 不符或 parquet 檔案不完整時，registry 載入會失敗並標示 integrity 問題。
- 已 promoted 的 run 不可 archive。Registry-based promotion 會先檢查 run 的 integrity、archive/promoted 狀態、參數合約版本與最低 validation gate；保存成功不代表一定可升級策略版本。

---

### ✅ 4. 多次結果比較 (Compare View)

**使用者價值**：
- 直接比較不同參數、期間、策略的結果
- 解決「不知道這次變好是因為參數、期間、或只是運氣」的問題

**UI 位置**：
- 右側「比較」Tab
- 回測歷史列表（支援多選）
- 比較結果表格

**比較指標**：
- 既有單股／批次 UI 比較表目前實作：總報酬率、年化報酬率、夏普比率、最大回撤、勝率、交易次數、期望值、獲利因子（`recommendation_portfolio` 另含 `Sortino Ratio` 與 Monte Carlo P05/P50/P95）。
- **實驗與策略 Go / No-Go 完整評估標準**見產品權威文件 [投資有效性指標：回測與實驗評估標準指標](../00_core/PRODUCT_ROADMAP_POST_REFACTOR.md#165-回測與實驗評估標準指標)（補齊 **扣費淨超額與 IR、Sortino & Calmar Ratio、MDD 與最長水下天數、單筆扣費淨期望值、中位數報酬與盈虧比、多空分期表現**，並要求去重疊或投組曲線口徑）。注意：`IR`、`Calmar`、最長水下天數、中位數報酬與多空分期目前尚未全部接入既有單股／批次比較 UI。

**使用方式**：
1. 切換到「比較」Tab
2. 在歷史列表中選擇多個結果（Ctrl/Command+點擊多選；可跨頁保留，最多 5 筆）
3. 點擊「比較選中」
4. 查看比較表格

### ✅ 4.1 Research Run Registry 比較

**使用者價值**：
- 比較不同 Research Run Registry run 前，先知道它們是否可直接比較。
- 避免資料 fingerprint、成交假設或 sizing mode 不同的 run 被誤當作同條件績效排名。

**UI 位置**：
- 策略回測 / Research Lab 右側結果面板的「Registry 比較」子頁。

**主要能力**：
- run type、strategy、tag 篩選。
- 分頁 run 列表。
- 2 至 5 個 run 多選；選取計數會顯示在清單下方，翻頁不會遺失已選 run，也可按「清除選取」。
- `batch_backtest_stock` 顯示為「批次股票回測」，`fixed_basket_stock` 顯示為「固定組合（逐檔）」；原始 run type 仍保留在 metadata。
- comparability badge：Comparable / Caution / Incompatible。
- 參數差異、metrics、Regime、保存 benchmark 與 normalized equity 表格。

**限制**：
- `Incompatible` 代表資料 fingerprint、execution 或 sizing mode 不一致，禁止直接績效比較。
- `Caution` 代表期間、Universe 或成本模型不同，只適合並列檢視，不適合做優劣排名。
- Benchmark attribution 只讀取 run 已保存的 `benchmark_results`，不重新抓取目前資料。
- Registry-based Promote Gate 已在 service 層接入；比較頁完成不代表任一 run 都可升級，仍需通過 Registry Gate。

### ✅ 4.2 批次結果與模式契約

- 批次摘要會分開顯示總標的、有效回測、Coverage（有效回測／總標的）、失敗／無交易，以及「獲利標的／有效回測」；後者是標的層級描述，不是交易筆勝率。排行榜的 `WinRate%` 只有在單檔交易明細有值時才代表交易筆勝率。CAGR／MDD 中位數會標示實際樣本數。
- 排行榜以 MDD 回撤幅度的絕對值排序；例如 `-10%` 優於 `-50%`，避免負數直接 ascending 造成反向排名。
- `strategy_research` 由使用者在左側明確選擇「參數最佳化」或「Walk-forward」其中一項，兩個進階操作互斥，執行按鈕會反映唯一動作。
- `recommendation_replay` 會顯示實際使用的資金、費用、滑價、停損／停利；成交固定為 `next-session-open.v2`，停損／停利固定為百分比模式且不可在回放中改成其他契約。離開回放模式會恢復原設定。

### ✅ 4.3 模式導向結果工作區與分析師診斷

- 結果面板以 semantic key 管理摘要、分析診斷、圖表、最佳化／驗證、Legacy 歷史、批次結果、推薦回放、研究 Registry 與證據覆盤；切換模式會只顯示相關頁並切到該模式的 primary 結果。批次／固定清單仍可由批次排行榜雙擊單檔，再 reveal 摘要與診斷，不會因模式篩選而丟失 drill-down。
- Responsive viewport：1366px 維持設定／結果左右分欄；寬度低於 1200px 改為上下流，並依可用高度重新分配 splitter，避免 1024×768 fixed window 把設定區壓成不可操作的窄欄。收合／展開只改變畫面空間，不改研究輸入或結果。
- 下方「主要執行」是唯一執行 CTA，會依模式與進階選擇明示單股、批次、固定清單逐檔、推薦回放、參數最佳化或 Walk-forward；保存、升級、匯出仍是次要動作。
- 「分析診斷」只使用當次報告或已保存 run 的 equity、trade、baseline 與 frozen metadata：曝險／現金使用率／Turnover（成交金額總和 ÷ 平均權益）以 bp 顯示；交易成本由 Trade fee／slippage 以初始資金為分母；rolling 僅有 trailing 20／60 且顯示 observation count；月度表採相鄰月末權益變化，第一個月沒有明確 initial capital／起始權益 anchor 時為 unknown。缺欄位顯示 unknown 與原因，絕不回抓市場資料或估算。
- `Legacy 歷史` 僅相容讀取舊 `BacktestRunRepository`，不是統一 Research evidence SSOT，不自動遷移或重算。`研究 Registry` 是正式研究 run 比較與 promotion evidence 入口；比較完成不等於可 promote。

### ✅ 4.4 最佳化穩定性摘要（探索性）

「最佳化／驗證」上方顯示目前保留 Top-N 的 objective top／median／worst、dispersion，以及各參數 unique count、數值範圍或 categorical values。摘要同時明示 `objective valid n / retained N`：缺少 objective 的 retained row 不會補成零，也不會混入 objective 統計。Top-5 concentration 定義為該參數在 Top-5 內最常見取值的 modal share，分母只計有值列並明示 `present/total`；它不是完整 parameter surface、confidence interval 或 OOS 證明，結果不足時顯示 insufficient，仍需另跑 Walk-forward／OOS。

---

## 資料結構

### 策略預設格式
```json
{
  "version": 1,
  "preset_id": "preset_20241201_120000",
  "name": "Baseline_60_40_confirm2_cd3",
  "strategy_id": "baseline_score_threshold",
  "params": {
    "buy_score": 60,
    "sell_score": 40,
    "buy_confirm_days": 2,
    "sell_confirm_days": 2,
    "cooldown_days": 3
  },
  "meta": {},
  "tags": ["穩健", "日線"],
  "created_at": "2024-12-01T12:00:00",
  "updated_at": "2024-12-01T12:00:00"
}
```

### 選股清單格式
```json
{
  "version": 1,
  "watchlist_id": "watchlist_20241201_120000",
  "name": "本週強勢股 Top 20",
  "codes": ["2330", "2317", "2454", ...],
  "source": "screening",
  "filters": {},
  "description": "從市場觀察篩選的強勢股",
  "created_at": "2024-12-01T12:00:00",
  "updated_at": "2024-12-01T12:00:00"
}
```

### Legacy 回測結果資料庫結構（歷史 schema）

> 以下 `runs` 表與 `output_root/backtest` 位置屬舊保存格式。現行保存讀回已由 Research Run Registry 承接；勿將此段當作新結果的資料庫契約。

- **runs 表**：舊格式儲存基本資訊和績效摘要
- **索引**：created_at, strategy_id, stock_code
- **檔案**：舊格式的 equity_curve 和 trade_list 以 Parquet 格式儲存

---

## 已實作功能（優先級 5-6）

### ✅ 5. 參數掃描/最佳化 (Grid Search)

**使用者價值**：
- 不用手動一直改 buy_score / confirm days
- 直接輸出 Top 20 組合，並且能一鍵把某組套用回主面板再跑一次（驗證）

**UI 位置**：
- 左側策略配置下方「參數最佳化」折疊區塊
- 每個參數可選：固定值 or 範圍
- 目標指標選擇：夏普比率 / 年化報酬率 / CAGR-MDD權衡
- 右側「最佳化」Tab 顯示結果表格

**後端實作**：
- `app_module/optimizer_service.py` - OptimizerService
- 支援參數範圍掃描（整數/浮點數）
- 自動生成參數網格並批量回測
- 按目標指標排序，返回 Top N 結果

**使用方式**：
1. 展開「參數最佳化」區塊
2. 為要掃描的參數設定範圍（例如 buy_score: 50~80 step 5）
3. 選擇目標指標
4. 點擊「執行參數掃描」
5. 在「最佳化」Tab 查看結果
6. 雙擊或選擇行後點擊「套用選中參數」將最佳參數套用到主表單

---

### ✅ 6. 防止過擬合 (Walk-forward)

**使用者價值**：
- 參數掃描如果只看同一段期間，很容易挑到"剛好適合那段"的參數
- Walk-forward 可以驗證策略在不同時期的穩定性

**UI 位置**：
- 左側「Walk-forward 驗證」折疊區塊
- 模式選擇：Train-Test Split / Walk-forward
- Train-Test Split：設定訓練/測試比例（預設 70/30）
- Walk-forward：設定訓練期/測試期/步進（月）

**後端實作**：
- `app_module/walkforward_service.py` - WalkForwardService
- Train-Test Split：單次切分驗證
- Walk-forward：滾動窗口驗證（多個 Fold）
- 計算退化程度和一致性指標

**使用方式**：
1. 展開「Walk-forward 驗證」區塊
2. 選擇驗證模式
3. 設定參數（比例或月份）
4. 點擊「執行驗證」
5. 查看結果摘要和退化分析

**結果解讀**：
- 舊版教學曾以 20%／50% 作示例分界；這些數字不是目前共用的穩定性門檻。`WalkForwardService` 與 `PerformanceAnalyzer` 的退化方向及零值處理不同，應按 [策略設計規格 §3.1](STRATEGY_DESIGN_SPECIFICATION.md#31-資料切分策略) 指明實際口徑並保留各 Fold 原始結果。
- 單一退化百分比或一致性比率不能獨立證明策略穩定、可 Promote 或適用於投資。

---

## 已實作功能（視覺化與圖表）

### ✅ 7. 回測視覺化
- Equity curve（權益曲線）：使用 QtWebEngine + HTML5 Canvas fast renderer，支援策略權益、normalized benchmark、買賣點 marker、hover crosshair。
- Drawdown curve（回撤曲線）：使用 Canvas area chart，顯示 zero baseline、最大回撤點與 peak-to-trough 區間。
- Trade return（交易報酬）：少於 10 筆交易時改以零軸發散的逐筆水平條／lollipop，直接標示每筆報酬；至少 10 筆才使用 zero-centered histogram。樣本少於 20 筆不顯示 95% VaR，並明示不宜把小樣本解讀為分布形狀；紅色代表虧損、綠色代表獲利。QtWebEngine 與 Matplotlib fallback 使用相同語義。
- Holding period distribution（持有天數）：使用實務區間桶 `1-5d`、`6-20d`、`21-60d`、`61d+`，避免細碎天數柱狀圖難以閱讀。
- Rendering fallback：QtWebEngine 不可用時，factory 會退回既有 Matplotlib widgets。
- 技術說明：`docs/08_technical/UI_QT_CHART_RENDERING.md`

### ✅ 8. 規格化 Excel 報告匯出

**使用者價值**：
- 將回測結果、交易明細、權益曲線，以及批次回測排行榜與推薦重播歷史，以高度規格化且易讀的 Excel 檔案保存。
- 支援單股回測、批次回測、推薦回放的 Excel 報告匯出。
- 提供完整的可追溯元數據與資料完整性宣告。

**UI 位置**：
- 實驗摘要、批次結果、推薦回放等標籤頁右側或底部，設有「匯出 Excel 報告 / 匯出批次 Excel / 匯出回放 Excel」等按鈕（回測完成後啟用）。

**後端實作**：
- `app_module/report_export_dtos.py`：定義不可變 payload DTO 快照，防範 UI 計算與資料漂移。
- `app_module/report_export_service.py`：負責 Excel 工作表格式化、邊界數值寫入、臨時檔儲存與原子替換，並提供缺失元數據標示為 `N/A` 的資料完整性追溯。

**安全防護設計**：
- **背景執行**：使用 `TaskWorker` 於背景執行 I/O 與檔案寫入，確保 UI 介面流暢不卡死。
- **原子替換**：在寫入時先建立臨時檔，成功寫入後再以原子替換方式寫入目標路徑，避免目標檔案損壞。
- **唯讀序列化**：匯出服務僅序列化已提供的 payload 資料，不進行策略、績效或金融指標的二次計算。

## 原優先級 8 待辦狀態（2026-10-10 核對）

### 回測引擎升級
- **已實作：持倉 sizing 模式**：包含全倉、固定金額與風險比例配置；操作說明見 [Application Manual 第 9 節](../07_guides/APPLICATION_MANUAL.md)。
- **已實作：市場限制**：回測撮合支援漲跌停與成交量限制；操作及結果判讀仍以 Application Manual 為準。
- **待另行核實：成本模型可切換**：本次未單獨確認目前 UI／服務是否提供可切換成本模型，不以舊 TODO 當作已實作證據。

---

## 技術架構

### 服務層
- `PresetService`：策略預設管理
- `UniverseService`：選股清單管理
- `ResearchRunService` / `ResearchRunRepository`：目前 Research Run Registry 的新增保存與查詢入口（SQLite metadata + Parquet 詳情）
- `BacktestRunRepository`：舊回測結果的相容讀取與 backfill 來源，不是新 Research Run 的保存入口
- `OptimizerService`：參數最佳化服務（Grid Search）
- `WalkForwardService`：Walk-forward 驗證服務
- `RecommendationReplayService`：歷史日期重播推薦邏輯
- `RecommendationPortfolioBacktestService`：推薦組合持有期、資金配置與績效彙整
- `RecommendationDataFrameProvider`：推薦 replay 的資料提供與候選集 prefilter

### UI 層
- `BacktestView`：擴展的回測視圖
  - 策略預設區塊
  - 選股模式切換
  - 結果保存
  - 比較視圖

### 資料儲存
- JSON：預設和清單（人類可讀；依目前維護流程操作）
- Research Run Registry：SQLite 保存 metadata，Parquet 保存大型 equity curve／trade 明細
- Legacy SQLite／Parquet：保留相容讀取與 backfill；不與 Registry 混為同一保存契約

---

## 使用流程範例

### 場景 1：測試新策略參數

1. **載入策略預設**
   - 選擇「Baseline_60_40_confirm2_cd3」
   - 點擊「載入」

2. **調整參數**
   - 修改 buy_score 從 60 到 70
   - 其他參數保持不變

3. **執行回測**
   - 輸入股票代號：2330
   - 設定日期範圍
   - 點擊「執行回測」

4. **保存結果**
   - 回測完成後，點擊「保存結果」
   - 輸入名稱：「Baseline_70_40_confirm2_cd3」
   - 輸入備註：「測試提高買入閾值」

5. **比較結果**
   - 切換到「比較」Tab
   - 選擇舊的「Baseline_60_40_confirm2_cd3」和新的「Baseline_70_40_confirm2_cd3」
   - 點擊「比較選中」
   - 查看哪組參數表現更好

6. **儲存最佳參數**
   - 如果新參數更好，點擊「儲存」建立新的預設

---

### 場景 2：參數最佳化

1. **設定參數範圍**
   - 展開「參數最佳化」區塊
   - 將 buy_score 設為「範圍」：50~80，步長 5
   - 將 sell_score 設為「範圍」：20~50，步長 5
   - 其他參數保持「固定值」

2. **執行參數掃描**
   - 選擇目標指標：「夏普比率」
   - 點擊「執行參數掃描」
   - 等待掃描完成（會自動測試所有組合）

3. **查看最佳結果**
   - 切換到「最佳化」Tab
   - 查看排名表格（按夏普比率排序）
   - 選擇排名第一的組合

4. **套用並驗證**
   - 雙擊或點擊「套用選中參數」
   - 參數自動填入主表單
   - 執行回測驗證

---

### 場景 3：驗證策略穩定性

1. **設定 Walk-forward 驗證**
   - 展開「Walk-forward 驗證」區塊
   - 選擇模式：「Walk-forward」
   - 設定：訓練期 6 個月，測試期 3 個月，步進 3 個月

2. **執行驗證**
   - 點擊「執行驗證」
   - 系統會自動進行多個 Fold 的驗證

3. **分析結果**
   - 查看摘要：平均退化、一致性
   - 查看詳細表格：每個 Fold 的表現
   - 舊版教學曾以退化 < 20% 作為良好示例；此門檻已撤回。請依本節「結果解讀」核對實際指標口徑，並保留各 Fold 結果，不單憑此比例判定穩定性。

---

## 注意事項

1. **資料路徑**：舊回測庫位於 output_root 的 backtest；新 Registry 使用 TWStockConfig 的 research_runs SQLite／Parquet 路徑，不共用市場 twstock.db。
2. **向後兼容**：現有回測功能完全保留，新功能為可選
3. **效能**：SQLite 適合中小型資料，未來可升級為 PostgreSQL
4. **取消語意**：取消為合作式軟取消；單股 next_open 可在 session 邊界停止，尚未開始的批次工作不再提交。已產生結果保留 cancelled／partial，不當完整成功比較。

---

## 較早的未來擴展清單（日期未標示）

> 以下保留較早版本的規劃項目，不代表目前待辦。本文上方與 2026-05-27 日期化記錄已描述推薦組合回測及其與推薦分析流程的整合；「策略組合回測」的具體範圍及 PDF 匯出現況未在本次重新核實，應以現行程式與具名 QA 證據判定。

- 策略組合回測（原清單項目；範圍與現況待核）
- 與推薦分析模組整合（後續本文已記錄推薦組合回測入口）
- 匯出報告（PDF 格式，現況待核）

 
## 2026-05-27 推薦組合穩健性指標

推薦組合回測總覽已納入 Sharpe Ratio、Sortino Ratio 與 Monte Carlo P05/P50/P95 模擬報酬，用於組合層穩健性判讀。

## 2026-05-27 推薦組合 Portfolio Value 圖表

推薦組合回測的 equity curve 已改為每日 mark-to-market：每個交易日以持倉股票當日或最近可用收盤價重估未實現損益，並加回已實現損益，形成 portfolio value。Backtest 的「推薦組合」結果頁新增 Portfolio Value 與 Drawdown 圖表；Portfolio Value 會嘗試透過既有 `ChartDataService` 載入大盤基準線，方便比較推薦 Profile/Config 相對大盤是否有效。

> **讀取範圍：**本段是 2026-05-27 的日期化功能記錄，描述執行推薦組合回測時的圖表行為；Registry 儲存結果的讀回不會重新抓取目前 benchmark，因此讀回畫面可能沒有基準線。操作與限制以 [Application Manual](../07_guides/APPLICATION_MANUAL.md) 的 Registry 說明為準。

## 2026-05-27 推薦組合停損停利與失敗診斷

推薦組合回測已接入 Backtest 頁既有的停損 (%) / 停利 (%) 設定。每檔推薦持倉會逐交易日檢查是否先觸發 stop_loss 或 take_profit；若都未觸發，才以 holding_period 出場。結果總覽同步顯示停損、停利、持有到期次數、虧損交易占比與最拖累股票，作為第一版策略失敗診斷。

## 2026-05-27 推薦組合 Research Run 保存

推薦組合回測曾新增獨立保存機制 `RecommendationPortfolioRunRepository`，使用 SQLite metadata 搭配 JSON 詳情檔案保存 profile/config、回測參數、summary、equity curve、期間持倉、個股貢獻與改善建議。Month 2 M2-B 後，新的 UI「保存結果」入口已改寫到統一 Research Run Registry；舊 repository 僅保留作歷史資料、載入相容與 backfill 來源。

## 2026-05-28 推薦組合 Research Run Promote

Legacy 已保存的推薦組合 research run 可透過 Backtest「推薦組合回測」區塊升級為策略版本。Month 2 M2-C 後，新 registry run 的 Promote 會走 Registry-based Promote Gate；該 Gate 讀取 registry metadata、validation metrics、資料完整性與參數合約版本，不再只讀單次 summary。策略版本 JSON 先以 temporary file 原子替換建立，Registry 回填失敗時會補償刪除 JSON；刪除失敗則標記 reconciliation required。

---

## 交易撮合、SOP 驗證與未來函數防禦機制 (Phase 3.5)

為了確保回測與真實台股交易環境相符，並提高策略的統計穩健性，系統引入了以下核心約束與安全防禦機制：

### 1. 台股交易撮合與 0 股拒絕交易限制
- **整股交易限制**：台股撮合模擬器（`BrokerSimulator`）嚴格執行台股交易規則，買入與賣出股數均必須是 **1000 股（一張）的整數倍**。
- **高價股 0 股拒絕交易現象**：
  - 當買進高價股（如台積電 2330，價格在 600~1000 元以上）時，單張起步資金需要 60 萬至 100 萬元以上。
  - 若使用者設定的**初始資金**或**固定金額（Sizing Amount）**低於買進一張所需的金額，模擬器在進行股數取整時，會將股數 `/ 1000 * 1000` 直接取整為 **0 股**，進而導致買入被拒絕而產生 **0 交易次數**。
- **解決方案**：
  - 調大初始資金（例如從 100 萬調高至 500 萬或 1000 萬）。
  - 若使用固定金額 Sizing，需將固定金額調高至大於標的股價 * 1000 元（例如 120 萬元以上），或直接切換回「全倉」模式。

### 2. SOP 驗證機制與 Promote 晉升限制

> **門檻界線：**下列「交易次數低於 10 筆」是 Phase 3.5 UI 的 SOP 前置檢查，不是完整 Registry Promote 資格。截至 2026-10-10，Month 6 Lifecycle Gate 的最低交易數為 20 筆；完整升級資格以 [Application Manual 第 9 節](../07_guides/APPLICATION_MANUAL.md) 為準。

- **樣本數限制 (交易次數 >= 10)**：
  - 為了防止過擬合或偶發的運氣成分，策略回測在完成時會執行 **Phase 3.5 SOP 驗證**。
  - 若總交易次數**低於 10 次**，SOP 驗證狀態會顯示為 **❌ FAIL**，提示「樣本不足，無法可靠判斷策略有效性」。
  - 當驗證狀態為 FAIL 時，系統會**自動禁用「Promote」按鈕**，禁止使用者將此策略參數晉升為正式版 Profile。
  - **解決方案**：拉長回測日期區間、調高 `sell_score` 以提高資金周轉、或是適度降低 `buy_score` 進場門檻。
- **Walk-forward 穩健性提醒**：
  - 若回測未經過滾動窗口（Walk-forward）驗證，系統會標註「尚未執行 Walk-forward 驗證，無法評估穩健性」的黃色警告，提示潛在的過擬合風險。
- **單筆交易記錄保留**：
  - 即使 SOP 驗證 FAIL 導致無法 Promote，使用者依然可以**右鍵點擊下方的交易明細表**，手動將個別交易「記錄到持倉管理 (Portfolio)」。

### 3. 圖形模式無未來函數 (Look-ahead bias) 防禦
打分引擎與圖形分析器實施了物理級的歷史切片與確認點觸發機制，確保回測的絕對嚴謹性：
- **滾動歷史切片 (Historic Slicing)**：
  打分引擎（`ScoringEngine`）在計算每個歷史日 `t` 的分數時，僅會傳入截至當日的子集 `df.iloc[:t+1]` 給 `PatternAnalyzer`。圖形算法完全看不到未來的任何價格走勢，達成嚴格的物理隔離。
- **突破確認觸發 (Breakthrough Confirmation)**：
  對於 W底、雙底等突破型圖形，系統絕不在波谷最低點（`end_idx`）直接計分。算法會沿著歷史進程尋找「突破中間峰值的突破確認日 `confirm_idx`」，並且**僅在確認日剛好等於當日 (`confirm_idx == t`) 時，才在當日觸發圖形分數貢獻**，往後 20 天線性衰減，徹底杜絕超前交易。
- **安全延遲 (Safety Delay)**：
  對於無明確突破參考點的非突破型圖形，若 `confirm_idx` 為空，則強制採用安全延遲 `end_idx + 2` 當作確認點。

### 4. Legacy 強制平倉紀錄與來源追溯

新 `next-session-open.v2` 不合成期末強制清倉；沒有後續可交易開盤時保留開放部位。舊結果中的「強制平倉」僅是當時研究撮合假設，不能稱作真實成交。既有手動 Portfolio 入口可保留回測來源備註與 `exit_reason="強制平倉"` 作研究追溯；它不構成 broker／Paper fills，不能匯入新的正式精確帳本或折抵成本後 Paper evidence。



## 更新記錄

- 2026-10-14：一般單股及批次回測的 Registry 保存入口保留 producer 已有的日期欄或 DatetimeIndex，避免 `index=False` 丟失曲線日期；拒絕缺日、重複、亂序及模糊／epoch 日期，原金額與圖形資料不改。較早已保存且缺日期的曲線不補造；本修正不提供版本化損益、幣別／成本資格或完整 P08 接受。

- 2026-10-10：核對原優先級 8 待辦與市場限制；成本模型可切換仍列為待另行核實，操作與完整 Gate 以 Application Manual 為準。
- 2026-09-06：同步 next-session-open.v2、取消／末端持倉、Registry 版本與顯式恢復；校正 legacy 強制平倉不等於真實 fills。

### P08 精確觀察的版本化 Registry 附件（2026-10-14）

新的單股 next-open 結果由原 Decimal loop 產生 frozen capture，保留初始本金、requested period、實際 observation 日期、完成／取消狀態、execution及既有具名 cost policy。完整走完 producer 不代表官方日曆完整；每日實現／未實現盈虧仍未推算。

`recommendation-portfolio-result.v2` 包含原 V1 canonical document、capture、原 status/reason、明示策略身份與可選 period precision。Registry 必須明示且精確比對本金 cents、requested 日期與 execution；附件和原 Parquet bytes 在同一 staging／CAS 綁定，create-only發布、reconcile、同id重送及strict public reader均沿原契約。V1 codec與DTO序列化不變；無capture仍讀V1，有觀察卻無capture拒絕保存。V2 full JSON最多16MiB，讀取受aggregate／cancel／來源stamp守衛約束。

策略版本或具名成本缺件仍保存capture及具體缺鍵，但precision為None；可建立的precision也明示currency/source/calendar及內容hash缺件，money_comparable及三項資格均false。它不是供應者簽章。具體QA見[本輪QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md)；正常Main與新PID只驗合成已保存附件讀回，完整期間、兩策略同股損益、UI保存／列表點擊、Native／EXE仍待。

超大整手股數的成本檢查以整數有界搜尋取代逐手遞減；每次仍呼原成本政策／最低費用／有效期限／Decimal捨入，先保留最大及相鄰一手原判定順序，取消不發completed結果。此項不改原P01效能FAIL或撮合契約。
