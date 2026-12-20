# W13 第一週交付與接續

## 12/18 工程收尾與啟動卡

**隔離工程已驗，正式啟動仍受阻。** 本節更新下表的 W01／02／05／06／07。Gate 5 維持 inconclusive，Gate 7 未啟動。所有演練皆為零 credit、零產品權重。基準 `b90b62d1ee32fbc55057d85b2e282fc607aa8efd`，保留原工作樹變更。

| 項目 | 本輪證據 | 下一個合格事件 |
|---|---|---|
| W01 | [實體冷載](../../ml_module/gate7_frozen_hgb.py) 釘選 attempt_08、2024-12-31、26 欄順序及原 300 檔轉換。512 列誤差 0。sklearn 1.6.1 → 1.8.0 仍有警告 | H20 排名 control 含季報欄，籌碼八欄留空。不得視為純價量新模型或多期校準通過 |
| W02 | 12/18 Quick `20261218-46884` 12 步 passed。Evidence `evidence-20261218T051503263806-258e84e7d44e4c7198ad9591d0b5e939` exit 0、業務 degraded，freshness 與 Paper health 來源未合格。沿用 qa12 `output/tasks/schedule-check-20261218/qa12/probe.log` 61 passed、1 skipped | 盤前 completion 缺件保留。新自然日核同批 trigger、exit、終態、來源日、digest、三檔 proof 及 witness，禁止補簽 |
| W05／06 | [同池收據](GATE7_W06_PAPER_EW_READBACK.md) 含 canonical config、8,700 筆行情、Top 10、五臂費後帳及缺件分母 | 等同截止產業情境、個別限制與撮合原件及成熟費後對照，Rule 暫不汰換 |
| W07 | [受控 adapter](../../data_module/gate7_shadow_adapter.py) 驗 HMAC、連續 T-1、split proof、受控路徑與特徵列。整鏈測試使用替身上游，分項驗真實模型、測試簽章及 proof | 環境預檢 `output/tasks/gate7-closure-20261218/guard/environment.log` 三個正式路徑檔案都缺。須有新連續 Ledger、同批 Rule／PIT、獨立核准的完整來源批次及具名校準政策 |

整合 218 passed `output/tasks/gate7-closure-20261218/full/summary.json` · 最後接線 78 passed、compile、quant guard、CLI `output/tasks/gate7-closure-20261218/release/summary.json`。兩組覆蓋重疊。前次重播錯誤與 SHA 清單保存在 execution_state `output/tasks/gate7-closure-20261218/execution_state.json`。W08–12、LightGBM、雲端訓練及上傳均為 DEFERRED_RESEARCH。

### Owner 兩項決議

1. **Gate 5 是否明確通過並凍結首發用途？** 待足量同池費後樣本、元件去留及監控證據。候選用途為 H20 排名，須指定產品 Rule 版本、政策及 V27 HGB 身分。Manual、scheduled、A0 不互相替代。否則維持現狀。
2. **是否核准指定版本和未來共同交易日開始自然 Shadow？** 前項 yes、來源及適用 readiness 通過後才送審。另留完整準備日，記錄 Owner ID、時間、activation hash 與允許的排程範圍。無 promotion 或配置授權。

### 啟動與回滾

以下由 repo 根目錄使用 PowerShell。日期與證據路徑來自受控交接。第一行預檢即使 exit 0 仍須讀 status。排程註冊與正式寫入不在本輪範圍。

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py scripts/inspect_prospective_activation_environment.py
& $py scripts/plan_prospective_formal_clock.py --now $now --owner-decision-timestamp $decisionAt --calendar-evidence $calendar --minimum-preparation-days 1
```

正式作業須先走 [PFS-07](../../data_module/prospective_formal_clock_activation.py) 凍結 Owner 批准的 manifest。依核准用途核對 [正式一次性入口](../../scripts/run_prospective_formal_activation_once.py) 的 `--help` 與輸入，不得把 fixture-only CLI 當正式啟動。deferred 只供預備，當日必重驗 strict。以下命令只寫指定任務隔離目錄，均不產生正式 credit。

```powershell
& $py -m scripts.capture_gate7_hgb --preopen-publication-root $publicationRoot
& $py -m scripts.capture_gate7_hgb --batch $batch --sha256 $approvedBatchHash
& $py -m scripts.capture_gate7_hgb --stop-activation $activationManifestHash
```

1. 台北 08:30 前執行第一條，驗現有三檔 proof，單次保存當日 witness。缺件、過時或雜湊改變就停。決策時才執行第二條，檢查五件雜湊、T-1、當日唯一性、零 credit 與禁用旗標。使用批次欄位範本 `output/tasks/gate7-closure-20261218/batch.template.json`，全部 SHA 使用 `sha256:<hex>`。核准 digest 必須來自獨立交接。特徵來源須先驗實際行情與季報版本，adapter 核逐列一致性及時鐘，不自行證明原始來源權利或重算來源。
2. 任何身分、時鐘、來源或成本異常，先停止後續呼叫，確認在途 Job 收尾，再以第三條封鎖該 activation 的隔離決策。保留所有決策與結算，核 Rule-only、alpha=0、無訂單、無 promotion。正式回滾只依 Owner 核准範圍停用新觸發並復原登記前匯出設定，核對原 cadence。禁止刪證據或重開舊版補日。
3. 逐日記錄自然日與未解曝險，成熟後另驗結算與原決策 hash。PFS-08 適用時需至少 20 真實日，H5／10／20／60 各至少 20 成熟且雙類別，後續另核 PFS-09／10。人工重播不得計日。

## 第一週原始交付基準

| 工作 | 已交付 | 仍待驗與恢復事件 |
|---|---|---|
| W01 | 排除 disabled identity。V27 HGB 封存 512 列重播誤差 0，已交 145/145 T-1 共同比較分數，LightGBM 封存 hash 相符 | LightGBM 待相容環境重播。正式候選需核具名用途、校準及來源資格 |
| W02 | 12/17 三條自然觸發已核，Quick 修正 59 項隔離回歸通過。12/18 A0 08:14 自然重試 PASS，08:20 witness 綁定同一鎖單 | QA 待 Quick／Evidence 新同日終態與官方來源 |
| W03 | 21 筆缺價已核原件，其中 18 筆正量均事後符合三源零股合計。12/07–08 結果已讀回，12/08／11 各補驗 1,998 檔獨立分母 | 週報原定義的全市場預期母體、當時交易別 custody、歷史 locator 及 12/07–08 封存排程日誌 |
| W04 | 20 檔差異已對帳。四檔皆有停買賣線索，已補核 6108／6870 換股時鐘及官方事件端點覆蓋缺口 | 6108／6870 待一手版本，四檔待交易狀態時鐘與逐列 PIT 接線 |
| W05 | 已核 scheduled Rule 與 Manual Rule 的不同身分及 Quick 行情血緣。12/18 進場梯次已在同一 T-1 截止重算 145 檔策略元件，29 檔有分數 | RecommendationService 後段情境與最終排序、成熟費後樣本與去留證據。Gate 5 inconclusive |
| W06 | 12/17、12/18 各交三臂 165 列目標權重，12/18 另交兩個 T-1 離線臂。12/17 兩市零股首筆價已讀回 145/145 檔，165 列可接續對帳。費率精度與帳本回歸已驗 | 共用決策截止、帶時點的撮合價量、處置、各臂成交換手成本及 H20 outcome |
| W07 | 隔離驗證 16 項通過。Ledger 共缺 23 個開市邊界。12/18 PIT 候選封存與同日分母各自讀回，1,999 檔代碼與市場完全相符 | 連續 Ledger、split PIT source-config proof custody 與正式 consumer、實體 challenger、受控 adapter 及具名用途演練 |
| W08 | 擬合 caller 定向核對、登錄 8 項通過，另以兩項替身測試補驗同一計畫單次認領與選模邊界，兩份 H20 報告已對帳完整毛觀察與缺失覆蓋 | 共用路徑治理、舊模型相容、同條件日淨值及 DSR 家族待驗 |
| W09 | 2,221 檔分組、246 日逐日對帳。6/08 單日候選重播先完整重現原版，補入後 20 日可排名股票日增加 13,656 | 正式金額單位、版本、逐日掛牌生命週期、PIT 資格及實際 V27 入口待驗 |
| W10 | 3,757 舊槽分層，3122 五槽重播待解。另交 2022 配對外折的 22 列股利對帳與 6 個模型槽的隔離開盤補價 | 舊 H20 407 槽維持未解。新版外折待可成交及當時版本，股利／除權待付款時鐘、權利及交付 |
| W11 | Stage 2 六包 SHA 核對；已核官方歷史入口、付費商品與原申購條款。新版 H20 雲端輸入 No-Go | 取得 2018–2022 可核版本的價量、事件及標籤，以及私人 Colab 研究用途權利 |
| W12 | 固定 H20 候選五檔 SHA 通過，訓練 254,185、預測 70,638 候選，外折結果擾動不影響輸出。No-Go | W06、W08–11 具合格證據後凍結實際輸入及設定 |
| W13 | 交付狀態及接續條件已彙整 | 依新證據更新各項，Gate 5／Gate 7 保持待驗 |

### 證據入口

- [模型、營運、來源及 Gate 5 接續](GATE_7_ASTRA_HANDOFF.md)
- [W06 同池讀回](GATE7_W06_PAPER_EW_READBACK.md)
- [W07 來源時鐘與結算讀回 QA](../../output/tasks/gate7-six-20261217/w07-source-time/summary.json)
- [W08／W11 擬合與權利](GATE_7_FIT_AND_COLAB_PREFLIGHT.md)
- [W09／W10 母體與結算](GATE7_P0_W09_W10_EVIDENCE.md)
- [W12 H20 執行資格](GATE7_W12_H20_GO_NO_GO.md)

### 接續派工

| 可並行工作 | 主責 | 恢復事件與驗收產物 |
|---|---|---|
| W01 模型冷載 | ML | 收到相容 LightGBM 環境或新的可信候選才復查。交模型 hash、cutoff、特徵順序、校準及固定列 parity |
| W02 自然營運 | QA／Execution | 新同日自然收據到達才讀回。交 Task instance、action exit、業務終態、來源日與 digest 的對照 |
| W03 覆盤後追蹤 | QA／Data Audit | 取得新週報、逐列交易別、母體清冊或歷史 EVTX 封存後各自恢復。交缺價及 Paper health 逐項進度和對應原件 |
| W04 代碼差異 | Data Audit | 收到官方身分、時鐘與交易狀態原件後更新 20 檔差異。交逐股可交易、限制及未決欄 |
| W05／W06 同池比較 | Quant／QA | 先有同截止的固定母體與 scheduled Rule 輸入，再接共用成交及成本，等 outcome 成熟。交三臂可重播帳本、缺失分母、費後比較與 Rule 去留 |
| W07 producer | Tech Lead／QA | W01 實體與同批 Ledger／PIT／Rule custody 到齊後送 adapter 驗證。交同日五件證據、重複拒絕及後到結算讀回 |
| W08 實驗治理 | ML／Quant | 入口版本或同契約逐試驗日淨值到位後，分別恢復相容與 DSR 家族稽核。交入口登錄對帳、舊 pin 冷載及選擇家族清冊 |
| W09、W10、W11 基礎證據 | Data Audit／Quant | 三項可並行。依新原件分別交逐日合格母體、逐槽成交與結算對帳、實際版本權利及來源矩陣 |
| W12／W13 收斂 | ML／Tech Lead | W12 等 W06、W08～11 的合格原件，交 H20 輸入凍結與 Go／No-Go 收據。W13 隨新證據交全項判定及 Owner 決策包 |

W06 保持第一個比較交付，W07 與 W08～11 的準備可同時做。現有 No-Go 下沒有 Colab 運算需開 runtime。日後若另獲授權且已驗實際輸入，先用單一私人 runtime，只有獨立批次可縮短關鍵路徑時才增加。

### 三個驗收時點

| 里程碑 | 目前證據與最早時點 |
|---|---|
| 研究可觀測 | 現已有 12/18 梯次 145 檔同池分數及五臂目標權重，V27 HGB 可用既有模型重播。進場證據須等當日同份行情與成交原件。該梯 H20 原定於 2027-01-19 退出，實際結果另受撮合、事件及費用證據影響 |
| 正式取證可開始 | Gate 5 明確 yes、具名用途與凍結基線／challenger、合格來源和 producer、適用 readiness 與另批授權均齊備後，依契約選定未來交易日。現無可靠日曆日期 |
| Gate 7 最早可能驗收 | PFS-08 適用時，從首筆合格決策日 T 算，H5／10／20／60 首筆最早 T+6／11／21／61 個交易日，各有 20 筆最早 T+25／30／40／80。後續仍須符合自然雙類別覆蓋、PFS-09／10 及具名用途審查。H120 與融合研究的成熟規則見交接 |

12/18 盤前至台北 08:59，W06 的新日價與結算尚無原件。Scope 內下一批執行核對依自然行情與收據恢復。W07 的 12/18 split bundle 收取截止已過，保留完整分母與 taxonomy，等新自然交易日的 proof。W11 已完成目錄及條款兩種查核，沒有新來源權利前停止重查相同商品頁。 [執行交接](GATE_7_ASTRA_HANDOFF.md)

Manual Rule 的同日分數已取得。W05／W06 接續條件為 scheduled Recommendation 的固定輸入與同池重播、共同成交及費用證據。W10 的指定五槽已重播待解狀態，等合格結算來源再恢復。新自然收據到達時重核 W02／W03。正式 clock、排程、資料上傳及訓練暫停。

### 原 P0 驗收對照

| 原 Task | 本輪可引用 | 尚缺原驗收產物 |
|---|---|---|
| 01 實驗治理 | W08 原報告 40＋108 次 fit、隔離登錄負向測試與舊 pin 盤點 | 仍使用的入口逐次登錄與拒絕驗證、完整 `registry_audit.json` 及有效 DSR 家族 |
| 02 籌碼資料 | W11 來源權利盤點與既有固定接合候選；前向 snapshot 可供核實收時鐘 | 2017 起同分母的 `chip_daily`、`credit_daily`、`source_conflicts` 及來源單位／版本核對 |
| 03 資格及覆蓋 | W09 逐日母體診斷、W12 分母及切分讀回 | 正式研究母體凍結後的 `qualification_ledger`、`mask_uint8`、`pit_coverage`、接縫與 cliff 驗收，以及實際 V27 入口讀回 |
| 04 母體、V32 與結算 | W04 當期身分線索、W09 2022 母體對帳、W10 舊 3,757 槽及待解案例 | 全期逐股生命週期與 V32 實際 worker、因果還原及暖機驗證、真實四態結算、未解曝險和分母差異 |
| 05 私人 Colab 實證 | W06 同池目標權重、W08 歷史報告可重用範圍、W12 隔離切分 No-Go | 合格輸入與真實 H20 外折，短／長天期及秩融合的 `frozen_predictions`、`trades`、`daily_nav`、`metrics`、`fit_receipts` 與原統計驗收 |

原 P0 Task 01～05 均仍開放。12/16 已同意的單一探索外折例外保留原條件，資料上傳與訓練仍待另批授權。 [原驗收契約](../00_core/ML_P0_EXECUTION_PLAN.md) · [執行狀態與原件入口](ML_P0_EXECUTION_STATUS.md)

### Owner 決策順序

| 拍板事項 | 送審觸發及應附原件 |
|---|---|
| Gate 5 及首個具名用途 | Quant 交同池費後結果及 Rule 元件去留、監控與 rollback。H20 排序目前是比較提案，已有 Manual Rule 重播只解決單一候選身分 |
| 既有 frozen challenger 或另建研究模型 | W01／W07 交可冷載實體、cutoff、校準、來源與 parity。若仍需另建，W11／W12 先交實際輸入權利及 Go／No-Go，資料上傳與訓練另請明確授權 |
| 正式啟動日 | Gate 5 明確 yes，Rule 與 challenger 身分凍結，依具名用途驗收 producer、受控來源及 readiness，才送未來交易日與 activation 版本 |

Archie 已確認的 12/07–13 人工覆盤維持原結論。缺價由 Data Audit 追蹤，Paper health 由 QA 追蹤，12/16–17 TWSE 由 Execution 在 12/14–20 週期核新自然收據。這三項現有跟進依原件恢復，無須重新請 Owner 決定。 [人工覆盤與下一週交接](GATE7_COMPARISON_AND_OWNER_REVIEW_20261217.md)
