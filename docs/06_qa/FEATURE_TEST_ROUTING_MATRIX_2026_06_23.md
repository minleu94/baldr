# Feature-to-Test Routing Matrix (2026-06-23)

> 本文件是日期化清冊快照；各段的「Current／目前」數字只描述該段記錄時點，不代表目前工作樹。2026-10-10 的唯讀路徑／registry 差異見[文檔治理狀態矩陣](../00_core/DOCUMENTATION_STATUS_MATRIX_20261009.md)。

## 2026-10-06 machine refresh

> 此節是當日最終記錄的 1303 筆 registry 快照；同日 1284 是 R01 後的中間版本，當前工作樹另有未對帳差異，見上方矩陣。

R01 新增唯一 test 檔登錄為 service-oracle-research-backtest：原 Registry writer 合成保存→lookup/service same-bytes bounded reader→新程序、exact identity/DataFrame/source SHA/mtime oracle；所有 writer僅tmp fixture，無正式資料／Task／Native／fit。超容量／aggregate／取消／替換／消失／marked sidecar與lineage屬讀取服務驗證，不是direct UI bridge；舊1283分類、direct12、support/runner API不改。沿用64/256MiB caller budget，不降低20/200GiB reserve。原worker101 focused與73 adjacent/1skip按各自scope核raw，不累加為全App。中央入冊與 final union收據另存output/qa；歷史I156／P2節保留。

Recorded filesystem Python files at snapshot: `1303`
Recorded registry entries at snapshot: `1303`
Collected test cases at snapshot: not collected

| Category | Count |
|---|---:|
| `general-unit-keep-in-pytest` | 169 |
| `governance-doc-tooling` | 190 |
| `healthcheck-runner-owned` | 29 |
| `legacy-or-low-priority` | 3 |
| `manual-only` | 14 |
| `service-oracle-data-market` | 194 |
| `service-oracle-portfolio-decision-runtime` | 157 |
| `service-oracle-recommendation` | 197 |
| `service-oracle-research-backtest` | 134 |
| `slow-e2e-or-environment` | 11 |
| `ui-healthcheck-candidate-bridge` | 101 |
| `ui-healthcheck-direct-bridge` | 12 |
| `write-risk-dry-run-required` | 92 |


## 截至 2026-10-06 的 P2 具名測試快照

P2具名增量：只新增 `tests/test_baldr_personal_paper_producers.py` 一項 `service-oracle-portfolio-decision-runtime`；原1282個分類值／12 direct橋接／support與runner API保持。新檔採原P1填單→daily state/status→benchmark→B09新程序reader合成oracle；fixture明示tmp roots，無正式資料／Task／Native／fit。市場main／sidecars／hardlink／junction、create-only staging及readonlylegacy負例是oracle證據，不是direct UI bridge。

原I156凍結156＋P1具名1的收據不改，P2另列。P2原108 immutable與R1 delta26收據已核；中央R1關鍵18 pass及原hardlink拒絕，未重108或穩定UI union。metadata最後結果見 `output/qa/p2_inventory_final_20261006.json`，原13治理JUnit見 `output/qa/p2_governance_final_20261006.xml`；分類不等於全部runtime已過。ML六項仍等待各M包有限工程修補。

Current filesystem Python files: `1283`
Current registry entries: `1283`
Current collected test cases: 未執行

| 分類 | 數量 |
|---|---:|
| `general-unit-keep-in-pytest` | 169 |
| `governance-doc-tooling` | 190 |
| `healthcheck-runner-owned` | 29 |
| `legacy-or-low-priority` | 3 |
| `manual-only` | 14 |
| `service-oracle-data-market` | 192 |
| `service-oracle-portfolio-decision-runtime` | 155 |
| `service-oracle-recommendation` | 187 |
| `service-oracle-research-backtest` | 133 |
| `slow-e2e-or-environment` | 11 |
| `ui-healthcheck-candidate-bridge` | 97 |
| `ui-healthcheck-direct-bridge` | 12 |
| `write-risk-dry-run-required` | 91 |

## 2026-10-06 I156完整分類歷史對照

I156 一次完整補分類：凍結原156項（G0 8／G1 47／G2 33／G3 19／G4 49），另單列已採 P1 的1項新增測試；合計157個 exact paths。基準 source pins 以 ae5b080150043e71383952e4a3209d9d04b330e7／原 e185 scope 對照，source_id 的批准提交屬組外。每項依完整原碼、imports／fixture／真 assert／入口／讀寫副作用及隔離證據分類，沒有依檔名或僅 AST 代判。

原1125個分類值、12條 direct bridge 精確集合、support API／runner／原13治理 assertions 保持。兩個 support helper 只補 general-unit metadata、依原規則仍 not-collected，沒有擴 PYTEST_SUPPORT_FILES；UI candidate／service oracle 不等於 direct runner executed coverage。

G3 F4 release 的真 MainWindow 證據保留，但833–837及905–919固定 ROOT QA 與共用 receipt/failure 可覆寫，中央裁決 write-risk-dry-run-required；G4三組 env screenshot writer／repo-output probe 同樣分列寫入風險。G4尾15協作原欄位錯位未採，Sol按源碼修正並通過 allowed category 檢查。Windows Native／cmd／lock、child env、外部 freshness readonly 等條件只記錄未知，沒有新豁免、正式Task/DB/模型資格。

收據：`output/qa/i156_owner_acceptance_20261006.json` 保存157個來源 pins、每項分類理由、五份完整 evidence SHA與中央裁決；最後一次 metadata audit 使用 skip-pytest-collection，原13治理測試分開核對。此分類沒有執行凍結156或P1新測試，沒有全庫 pytest collection。真實結果以 `output/qa/i156_inventory_final_20261006.json` 及 `output/qa/i156_governance_final_20261006.xml` 為準。ML boundary六既有違例仍 FAIL；9Stage／24UX／七有限closed與性能例外不變。

Current filesystem Python files: `1282`
Current registry entries: `1282`
Current collected test cases: 未執行

| 分類 | 數量 |
|---|---:|
| `general-unit-keep-in-pytest` | 169 |
| `governance-doc-tooling` | 190 |
| `healthcheck-runner-owned` | 29 |
| `legacy-or-low-priority` | 3 |
| `manual-only` | 14 |
| `service-oracle-data-market` | 192 |
| `service-oracle-portfolio-decision-runtime` | 154 |
| `service-oracle-recommendation` | 187 |
| `service-oracle-research-backtest` | 133 |
| `slow-e2e-or-environment` | 11 |
| `ui-healthcheck-candidate-bridge` | 97 |
| `ui-healthcheck-direct-bridge` | 12 |
| `write-risk-dry-run-required` | 91 |

結構核對：filesystem1282／inventory1125→1282，原missing156＋已採P1新增1→0；stale0，direct12。Documentation counts 依同份 mapping 產生，最後 audit 結果另附原始收據。

| exact group | 凍結數量 | 新增數量 |
|---|---:|---:|
| G0-owner-support-governance | 8 | 0 |
| G1-ml-observed-restated | 47 | 0 |
| G2-sources-pit-scheduled | 33 | 0 |
| G3-personal-cow-portfolio | 19 | 0 |
| G4-ui-stock-history-research | 49 | 0 |
| 已採 P1 具名 supplement | 0 | 1 |

157項 exact paths／分類理由與完整 source pins 以 [目前 machine refresh](TEST_INVENTORY_HEALTHCHECK_CLASSIFICATION_2026_06_23.md#2026-10-06-machine-refresh) 及中央原始收據為準。下方 I20及第二波是當時範圍，不覆蓋本次最新清冊。


## 2026-10-06 I20 有限清冊對照

固定 base `917f6af0387a4d9944b261eddbc0c46e84cf34b2` 的有限 metadata 登錄：filesystem `1281` 不變，inventory `1105→1125`，missing `176→156`，stale `0`、documentation count drift `0`；skip-pytest-collection audit overall **failed**。獨立 worktree 另保留基準已有兩筆 ignored LUNA raw 檔的歷史 link 缺件。原 direct bridge 精確 12 paths 不變；既有完整 stable UI union 沿用，本包未重跑、不增加 UI／Native／Formal／training 資格。source_id 三檔仍等待直接批准。

本包僅核 imports／fixtures／assert／實際入口與副作用後分類，未執行那20個測試；candidate/oracle 不是 executed coverage。原 missing176只消去這20，剩156仍需中央另鎖 scope，不擅自批量分類、刪測試或 xfail。精確逐檔分類、source pin 與理由見 [I20 machine refresh](TEST_INVENTORY_HEALTHCHECK_CLASSIFICATION_2026_06_23.md#2026-10-06-i20-machine-refresh-歷史)。

| 用途 | 本包 exact subset | 既有分類／delta | 執行邊界 |
|---|---|---|---|
| 市場入口名單聯動 | `test_daily_market_cohort_main_bridge.py` | UI candidate +1 | 真 QWidget/harness＋隔離 fixture；不進 direct runner。 |
| 研究 cohort／feature／method／收藏／capability／篩選與consumer | `test_daily_market_cohort_projection.py`、`test_daily_market_feature_snapshot.py`、`test_daily_market_method_contract.py`、`test_daily_market_research_bookmark.py`、`test_daily_market_research_capabilities.py`、`test_daily_market_research_screener.py`、`test_daily_market_snapshot_consumer.py` | recommendation oracle +7 | 合成 DTO／tmp source及persistence；未知與 research-only 原界線保留。 |
| 市場快照出版／repository與明示基準來源 | `test_daily_market_snapshot_producer.py`、`test_daily_market_snapshot_repository.py`、`test_rule_research_benchmark_adapter.py` | data/market oracle +3 | 隔離資料 integrity/pin/readback，synthetic subprocess 不是正式來源接受。 |
| 研究基準整合／daily owner／公平比較／forward／label | `test_rule_research_benchmark_integration.py`、`test_rule_research_daily_owner.py`、`test_rule_research_fair_comparison.py`、`test_rule_research_forward_isolated.py`、`test_rule_research_forward_outcome.py`、`test_rule_research_forward_outcome_reader.py`、`test_rule_research_label_readiness.py` | research/backtest oracle +7 | 合成 sealed receipts／Decimal或整數bp／明示policy；無Task、真train或Formal。 |
| import boundary與公平比較CLI | `test_rule_research_fair_boundary.py`、`test_rule_research_fair_comparison_cli.py` | governance tooling +2 | tmp source與synthetic config；no fit／no registry writer。 |

上述 basename 均在 `tests/`；全20 exact path 以 classification 表／TEST_INVENTORY 為準。本 lane raw manifest 保存 delta、分類理由、base/head blobs與hash，`output/qa/i20_inventory.json` 是metadata收據，collection skipped。


## 2026-10-06 已採中央 caller 與後續契約路由

新增七個具名分類：B07 research_history、B13 model_input_adapter 為 research/backtest oracle；B09 personal_portfolio、B14 shadow_control、central_personal_composition 為 portfolio/decision/runtime oracle；B11 family_catalog 為一般 unit；central_chart_composition 為 UI candidate。原 direct bridge 12 不變。B07 caller budget／父 view 關閉核中央5案例；B09 route+paths／Paper pair／Journey 分離與中央圖表原紀錄 bounded reader／stale worker／aware 新紀錄 clock 核同版19案例。lane 摘要與中央落地收據分報，不把 B07 無 raw log 的舊154/54/11報告升為可核收據。

標準 UI 推薦確認仍缺可信 source_id 三檔接線，待直接批准；既有缺 source/account/clock 不補造。B14 evidence composition 尚在獨立 lane；最後穩定樹 mandatory union 待上述落定。以下第二波段落保留其當期範圍。

## 2026-10-06 第二波新增差異路由

B03首頁／Update／Runtime：test_baldr_b03_market_home、test_baldr_b03_update_runtime及原market/runtime tests，核unknown日期／collapsed refresh／exact來源。B04兩個新test_baldr_b04_*核保存選擇及理由/查看狀態CAS／cancel／同源revision。B05新chart_markers／chart_marker_reader與原payload/viewport核原保存record→獨立pins→markers→newprocess、缺account/clock/stale拒。B06 portfolio_summary及原portfolio/declared/navigation核三帳/估值unknown/注入pair。

B10 private_review/evidence_composition、原decision-quality/weekly/history/CLI及personal_notes_backup核私人Review route、query-only市場refs、每connect custody、create-only notes backup/restore、新程序原hash讀回。B12 daily_runtime＋原daily_owner/storage/snapshot producer/repo核calendar/terminal/hash/clock、zero-exit/timeout/cancel/CAS writer、deepUnicode/emoji與角色20/200GiB reserve，不用短路徑假冒深回歸。

以上僅candidate／oracle，test_inventory新增14具名分類，directbridge數12不變。四用途完整journey、B05main／B09composition及B07/B11/B13/B14 final採納後，中央穩定版依序Workbench→update validator→full roots mypy→changed compile／quant一次。首波固定樹與lane focused不能代替新union。Native／真人／正式write/migration/Task/ACL/fit未執行；[第二波收據與剩餘](BALDR_SECOND_WAVE_INTEGRATION_20261006.md)。

## 2026-10-06 原計畫首波增量路由

B01：`test_ml_shadow_boundary_cli`／`test_model_registry_readonly`核exact symbols與拒writer、import/DTO無data IO；repo舊8仍guard fail。V5 summary足／缺＋hover核日期/OHLCV/變化/基本面與ML未知。B03：`test_baldr_b03_market_home`與`test_ui_qt_market_regime_view`核四用途、當下／保存身份分流、defaultcollapsed／expanded兩次refresh、完整indicators／unknown/error。中央穩定版依序Workbench85、update validator、全roots mypy與changed compile；不把targeted替全gate。B08 helper沿personal path guard，B02同版deep canonicalDB/suffix/newprocess/hardlink另驗，不用短根替代。真結果與未驗邊界見[首波QA](BALDR_FIRST_WAVE_INTEGRATION_20261006.md)。

## 2026-10-06 label readiness測試路由

`tests/test_rule_research_label_readiness.py`與`tests/test_rule_research_label_readiness_cli.py`驗sealed source／全母體分母、版本政策、缺件／未成熟、固定時序界線、取消重試、跨method/source與新程序一致；連同既有forward/source/store/reader/benchmark及`test_ml_historical_contracts`／`test_ml_purged_walk_forward`回歸。深fixture用短user Temp；沒有UI變更、Native或fit驗收。fullmypy／changed compile／quant／diff與數字見[QA](UX22_LABEL_READINESS_20261006.md)。


## 2026-10-06 UX21 benchmark接線測試路由

`test_rule_research_benchmark_adapter`＋`test_rule_research_benchmark_integration`驗typed設定、source／basis／period／availability／pins與成本保存；既有`test_rule_research_forward_outcome`／`test_rule_research_forward_isolated`／`test_rule_research_forward_outcome_reader`／`test_rule_research_daily_owner`驗core、null相容與日報；`test_ui_qt_forward_outcome_receipt`／`test_ui_qt_parent_receipt_dialog`驗readonly顯示、cancel／retry／return／stale。deep parent使用短user Temp避免Windows260路徑超限。UI仍強制Workbench／validator／fullmypy、changed compile／quant。[公開市場唯讀與fixture分報](UX21_BENCHMARK_SOURCE_STORE_UI_20261006.md)。

## 2026-10-06 UX08 同版保存圖表測試路由

新增`test_saved_stock_technical_chart`／`test_ui_qt_saved_stock_chart`；改動service先跑`test_stock_research_report_service`／`test_stock_research_chart_payload`／`test_stock_research_technical_history`／`test_stock_research_shared_feature_consumer`／`test_ui_qt_stock_research_report`，producer／repository／screener及parent capture／daily owner／forward isolated驗相容；rank bookmark flow／source recovery／navigation驗最新研究與來源返回。深parent fixture用短authorized Temp避免Windows路徑超限。UI後強制Workbench／update validator／完整mypy與changed Python compile、quant。[251案例去重及raw收據](UX08_SAVED_CHART_READBACK_20261006.md)。

## 2026-10-06 第一版有限工程封存路由

`scripts/qa_validate_first_version_release.py`重用F4 actual MainWindow隔離三程序，唯讀既有250次保存與當下容量；須保留原raw案例，不重跑producer／舊Native／已接受性能。context補驗使用`test_ui_qt_stock_research_navigation`／`test_stock_research_source_recovery`／`test_stock_research_ml_scope_context`／`test_research_bookmark_main_bridge`／`test_ui_qt_research_context_status`。MainWindow修改後仍強制Workbench／update validator／完整mypy；有限工程、完整UX與外部接受分界見[封存的UX24收據](../09_archive/UX24_FIRST_VERSION_ENGINEERING_SEAL_20261006.md)。

> **Scope**: 本文件是 Testing / QA Agent 所使用的功能對應測試路由矩陣（Feature-to-Test Routing Matrix），定義六大高頻 UI 工作區之測試橋接、對照測試路徑與模式支援。
>
> **角色定義與權威來源**：
> - 本文件僅作為測試路由之知識庫與對照矩陣，不包含 Agent 角色與行為定義。
> - 完整與權威的 Agent 角色定位、職責與工作流程，請參見 [testing_qa_agent.md](../agents/testing_qa_agent.md)。

---

## 1. 測試路由基本原則

Testing / QA Agent 接收到功能驗證請求後，將其映射到系統的六大高頻 UI 工作區之一，並根據本矩陣決策測試模式與稽核需求：
- **Quick Mode**：僅包含執行時間短、無龐大外部/資料依賴、安全無副作用的測試。
- **Full Mode**：包含較重型的 UI 聯動、跨頁 workflow、多 Research Run 比較或較複雜的計算。
- **條件式資料稽核**：僅於涉及真實資料演算、回測正確性校驗、或判定 SQLite / CSV 欄位與資料新鮮度時，方條件式觸發 Data Audit Agent 支援；純 UI smoke / contract 測試則不予觸發。

---

## 2. 六大高頻 UI 功能測試路由矩陣

### 2.1 UpdateView / 資料更新頁

* **Direct Bridge 測試** (可立即執行)：
  * `tests/test_ui_qt_update_view_workbench.py` (id: `ui-update-workbench`)
  * `scripts/qa_validate_update_tab.py` (id: `qa-update-tab`)
* **Candidate UI 測試** (待進一步橋接)：
  * 無
* **Service Oracle 測試** (邏輯驗證)：
  * `tests/test_update_service_status.py`
* **Manual-only / 尚未自動化缺口**：
  * 真實向 TWSE/TPEX 抓取資料時的進度條顯示、長任務取消流程、SQLite 資料同步的對話框確認。
* **是否安全可跑 Quick**：
  * **是** (僅限 `ui-update-workbench` 單元測試；QA validation 腳本必須跑 `Full`，因為它會執行較完整的元件載入與模擬)。
* **資料稽核政策 (Data Audit Policy)**：
  * **條件式觸發 (Conditional)**。執行 UI 佈局 smoke 測試時不觸發；僅於需要比對 SQLite db schema 與 daily price CSV 整合狀態時，才需觸發 Data Audit。

---

### 2.2 Daily Decision Desk / 每日決策

* **Direct Bridge 測試** (可立即執行)：
  * `tests/test_ui_qt_decision_desk_view.py` (id: `ui-decision-desk`)
* **Candidate UI 測試** (待進一步橋接)：
  * `tests/test_ui_qt_decision_desk_main_integration.py`
* **Service Oracle 測試** (邏輯驗證)：
  * `tests/test_decision_desk_dashboard_service.py`
  * `tests/test_decision_desk_risk_prompt_service.py`
  * `tests/test_decision_desk_service.py`
  * `tests/test_decision_desk_ui_contract.py`
* **Manual-only / 尚未自動化缺口**：
  * 各種不同降級狀態（如籌碼缺失、指標過期）在 UI 上的視覺警示排版、Why Not 按鈕點擊後彈出說明的文字可讀性。
* **是否安全可跑 Quick**：
  * **是** (使用 `ui-decision-desk` 驗證元件狀態與 DTO binding)。
* **資料稽核政策 (Data Audit Policy)**：
  * **條件式觸發 (Conditional)**。純 UI smoke 測試不觸發；若需要核實 decision desk 警示所關聯 the watchlist risk 或持倉資料的真偽時才觸發。

---

### 2.3 Research Lab / 策略回測

* **Direct Bridge 測試** (可立即執行)：
  * `tests/test_ui_qt_research_workflow.py` (id: `ui-research-workflow`)
  * `tests/test_ui_qt_run_registry_compare.py` (id: `ui-run-registry-compare`)
* **Candidate UI 測試** (待進一步橋接)：
  * `tests/test_ui_qt_research_lab_mode_driven_ui.py`
  * `tests/test_ui_qt_research_lab_workbench_copy_text.py`
  * `tests/test_ui_qt_research_run_save.py`
* **Service Oracle 測試** (邏輯驗證)：
  * `tests/test_research_lab_mode_taxonomy.py`
  * `tests/test_research_result_presentation.py`
  * `tests/test_research_run_repository.py`
  * `tests/test_research_run_service.py`
* **Manual-only / 尚未自動化缺口**：
  * 回測進度條與 cancel 按鈕的執行緒安全退出、自訂策略參數滑桿的 resize 佈局是否會吃掉文字、Equity Curve 圖表的雙擊放大功能。
* **是否安全可跑 Quick**：
  * **否** (回測策略涉及繁重計算、並行運算與大量 SQLite I/O，建議限於 `Full` 模式跑橋接測試)。
* **資料稽核政策 (Data Audit Policy)**：
  * **條件式觸發 (Conditional)**。純 UI 佈局或回測頁面切換等 UI smoke 測試不需要觸發；僅於需要確認歷史價格完整性、回測邏輯正確性、或判定是否存在 look-ahead bias 時，才需觸發 Data Audit。

---

### 2.4 Market Regime / 市場觀察

* **Direct Bridge 測試** (可立即執行)：
  * `tests/test_ui_qt_market_regime_view.py` (id: `ui-market-regime-view`)
* **Candidate UI 測試** (待進一步橋接)：
  * 無
* **Service Oracle 測試** (邏輯驗證)：
  * `tests/test_walkforward_service.py` (包含 regime label & hysteresis 驗證)
* **Manual-only / 尚未自動化缺口**：
  * 規則匹配度 tooltip 是否與手冊規範的「不是勝率」一致、Regime 分類明細下拉的排版。
* **是否安全可跑 Quick**：
  * **否** (市場狀態判定需要完整的大盤指標與歷史收盤價，計算較繁重，應歸在 `Full` 模式)。
* **資料稽核政策 (Data Audit Policy)**：
  * **條件式觸發 (Conditional)**。UI smoke 測試不觸發；若要核實 Regime 計算數值的真實來源與一致性時才觸發。

---

### 2.5 Smart Money Flow / 主力流向

* **Direct Bridge 測試** (可立即執行)：
  * `tests/test_ui_qt_smart_money_flow_view.py` (id: `ui-smart-money-flow`)
* **Candidate UI 測試** (待進一步橋接)：
  * 無
* **Service Oracle 測試** (邏輯驗證)：
  * `tests/test_smart_money_semantic_service.py`
  * `tests/test_broker_branch_decode.py`
  * `tests/test_broker_flow_units.py`
* **Manual-only / 尚未自動化缺口**：
  * 點擊「下鑽詳細主力流向」與持倉/個股聯動的高亮、多日分點統計排序。
* **是否安全可跑 Quick**：
  * **否** (主力流向需讀取大量券商進出資料，磁碟 I/O 量大，應歸在 `Full` 模式)。
* **資料稽核政策 (Data Audit Policy)**：
  * **條件式觸發 (Conditional)**。主力流向之資料來源為 `broker_flow_dir` 目錄、SQLite `broker_flows` 資料表、以及券商分點基礎資料（非寫死單一 Parquet 解析）。當需要稽核這些分點資料之欄位完整性、主鍵約束以及 ETF 排除代號之 schema 一致性時，才需觸發 Data Audit。

---

### 2.6 Run Registry Compare / 策略比較

* **Direct Bridge 測試** (可立即執行)：
  * `tests/test_ui_qt_run_registry_compare.py` (id: `ui-run-registry-compare`)
* **Candidate UI 測試** (待進一步橋接)：
  * 無
* **Service Oracle 測試** (邏輯驗證)：
  * `tests/test_research_run_comparison_service.py`
* **Manual-only / 尚未自動化缺口**：
  * 橫向跨 run 參數對比、Normalized Equity 曲線 Matplotlib 渲染。
* **是否安全可跑 Quick**：
  * **否** (比較多組 Research Run 需要讀取並載入 SQLite Run metadata 與 Parquet 明細，應限於 `Full` 模式)。
* **資料稽核政策 (Data Audit Policy)**：
  * **從不觸發 (Never)** (純粹比較回測 Registry 數值，無額外外部資料稽核需求)。

---

## 3. 2026-07-13 System Integration 測試路由

| 範圍 | 路由 | 說明 |
|---|---|---|
| `tests/test_cross_workstream_system_integration.py` | slow E2E / environment | 依固定 A→C→E1→D→B→E2→F dependency order 驗證跨流契約；不放 Quick。 |
| `tests/test_verify_system_execution_blueprint.py` | governance / docs / tooling | 純 JSON verifier、malformed input 與 fail-closed contract；可獨立 focused 執行。 |
| `tests/test_full_app_healthcheck_test_inventory.py` | healthcheck-owned contract | 保護 inventory 完整性；新增測試必須先分類，不得以未登錄測試繞過 healthcheck。 |
| Broker latency、P0、PIT、market visibility、corporate action | service oracle / data-market | 需要真實資料判讀時才觸發 Data Audit；正式 DB 一律唯讀並比對 integrity。 |
| `ml/` focused unit tests | general unit / keep in pytest | 僅驗證 shadow contract、split、identity、drift 與 gate；不得宣稱 formal OOS 或 production。 |
| Smart Money async UI | candidate UI bridge | 驗證 loading、stale-result、error recovery 與 UI responsiveness；真實大量 broker I/O 留在 Full。 |

跨流失敗必須回到擁有該 contract 的 workstream 修正。整合 adapter／verifier 不得補缺值、把 `degraded` 改成 ready、放寬 source acceptance／ML promotion Gate，或用 fixture 折抵 forward evidence、real artifact 與人工／時間條件。


### 2026-10-06 UX21 actual source/store/daily

| 變更範圍 | 必跑 |
|---|---|
| current-observed source／atomic outcome／日報 | tests/test_rule_research_forward_isolated.py、test_rule_research_forward_outcome.py、test_rule_research_forward_outcome_reader.py、test_rule_research_observation_acceptance.py、test_rule_research_daily_owner.py |
| parent outcome receipt UI | tests/test_ui_qt_parent_receipt_dialog.py、test_ui_qt_forward_outcome_receipt.py；既有 Workbench、qa_validate_update_tab、全 source roots mypy |

實際來源及來源不可得驗證：[UX21收據](UX21_SOURCE_STORE_DAILY_20261006.md)。長Windows SHA路徑測試使用短Temp basetemp，原失敗保留。


### 2026-10-06 UX22 公平比較

focused：`test_rule_research_fair_comparison.py`／`test_rule_research_fair_comparison_cli.py`／`test_rule_research_fair_boundary.py`；regression：ML historical evaluator、feature builder、shadow DTO及label readiness。驗同源／固定target／共同分母、缺candidate與不可比較、未來資料拒絕、取消重試、JSON有界與新程序readback。未改UI，不重跑Native／效能或已接受工作臺gate；完整ML boundary原HEAD八條違例另記基線，不覆寫其他owner。詳UX22_FAIR_COMPARISON_20261006。


### UX23 隔離 shadow 工程狀態（2026-10-06）

Focused 路由：`tests/test_rule_research_shadow_acceptance.py`、`tests/test_rule_research_shadow_acceptance_cli.py`、`tests/test_rule_research_shadow_acceptance_boundary.py`；同源比較回歸走 `tests/test_rule_research_fair_comparison.py`。驗缺候選／模型版本與非法 lifecycle／失敗回退、明示停止、取消／來源重驗／殘件、duplicate／新程序 exact read。無 UI 改動，不重開已接受效能／Native gate；全 repo boundary 八條既有違例另報，不等於通過。證據見 [UX23 QA](UX23_SHADOW_ACCEPTANCE_20261006.md)。


### 2026-10-06 UX08 推薦保存圖表入口與驗證

[推薦writer→保存圖／精確表收據](UX08_RECOMMENDATION_SAVED_CHART_20261006.md)；Manual入口／步驟／參數／缺件／安全／排錯同步。新增pure helper15案例、writer／新程序／scheduled日期／來源失配及實際offscreen取消重試stale；既有execution、daily保存圖、read service／projection／技術歷史／shared consumer／研究畫面／scheduled日期，去重182相關案例。Workbench85／validator25+4skip／mypy819／compile／quant通過。UX08整項partial，viewport／CSV lanes未採納，不新增done。


### 2026-10-06 UX08 viewport UI測試路由

controller34及新增test_ui_qt_chart_viewport11案例，實際放大／平移／重設、缺價槽hover／None斷線、identity差異／unknown／empty／已淘汰控制、取消重試stale返回／保存新view全量／重畫fallback；既有研究UI／技術歷史／保存來源／投影／navigation，共115通過。擴充V5兩項以96ebcb33原UI重現基線失敗，不改無關summary。mandatoryWorkbench85→validator25/4skip→mypy820、compile／quant。[證據](UX08_VIEWPORT_INTEGRATION_20261006.md)。


### 2026-10-06 市場CSV consumer／CLI路由

test_market_csv_export62／test_export_market_csv_cli26／test_personal_data_paths104，共192通過；長UTF16／surrogate／no-op或錯名publish guard新10，深root CSV／CLI88再驗不增案例。包含preview不寫、來源pins接受／修訂拒絕、publication race／取消partial、來源bytes/stat不變。完整mypy821／CLI targeted3與compile4；不改UI不重跑其gate，不修3個普通open COW長路徑問題，使用新短fixture全套過。[收據](../09_archive/qa_2026_06_to_10/MARKET_CSV_EXPORT_INTEGRATION_20261006.md)。


2026-10-06 B14 composition已採：test_baldr_b14_shadow_evidence_composition 為portfolio/decision/runtime oracle，53案例raw/JUnit與兩路原報告／synthetic控制收據核對，不重跑原port47。父層明示先驗已准固定樹：四用途增量→Workbench→update validator→full roots mypy；source_id三檔仍blocked，後續若批准僅重受影響子集。176未登錄是其他工程分類缺口，並非全倉豁免；具名有限後續scope交父層裁定。


同版c9d57fc7已准樹結果：四用途delta64、Workbench85、validator25/4skip、full roots mypy839、100 changed compile／quant通過。原固定樹lane收據各有scope，不累加案例； source_id三檔blocked不計通過。next有限工程scope及原9/24對照見[BALDR移交](BALDR_CLOSEOUT_STATUS_20261006.md)。


## 2026-10-06 A01/A02/A03 中央接線分類

- `tests/test_baldr_a01_bbands_upper.py`：`service-oracle-data-market`。
- `tests/test_baldr_a03_personal_model_daily.py`：`write-risk-dry-run-required`。
- `tests/test_baldr_a02_h20_gross_model.py`：`service-oracle-recommendation`。

A01 是隔離 SQLite→版別 snapshot→個股讀回／capture oracle；A02 是 pinned H20 gross 契約與受控 loader oracle；A03 含固定 repo QA 收據、合成 child process 與排程 CLI，需明示隔離／dry-run 路由。三者均不新增 direct bridge、不豁免 pytest，也不表示 Native、正式 Task、自然成熟或全 App 通過。中央原始收據見 `output/qa/baldr_real_model_intake_20261006/`；分類不替代 runtime 驗證。


2026-10-06/07 tests/test_personal_h20_activation.py：service-oracle-recommendation；隔離Temp的配置preview/CAS/revision conflict/alias/publication fault與disabled rollback，未操作Task或真model。無direct新增；首輪sandbox ancestor讀回紅收據保留，同guard允許環境重驗。來源/配置單元驗證不代表產品consumer或每日閉環已完成。


2026-10-06/07 中央 H20 Task hook：tests/test_personal_h20_daily_hook.py 登錄 service-oracle-recommendation；原 current-observed CLI 增 opt-in/pending-entry 接線回歸。68 focused passed/3.55s，無 direct bridge 新增，未呼真 fit/model/Task。新 hook port 測試與原 capture tests 不代替 leaf 公開 store、產品 UI 或正式啟用驗證。

### 2026-10-07 Taipei 個人 H20 consumer 整合

個人模型根明示 FA_Data/personal/recommendation_h20；精確配置CAS與原預測public reader、中央全cohort daily manifest pins／product reference、個股摘要背景readback已接線。三leaf current-observed tests分類service-oracle-recommendation，product evidence test為UI candidate；inventory1293／recommendation193／UIcandidate98／direct12。分類不授runtime credit。詳細操作／限制以 Manual9.9.1i與BALDR_PERSONAL_MODEL_ACTIVATION_INTEGRATION_20261006.md為準。真clock跨日不可回填，原global資格與七有限closed／性能例外不變，pending自然結果不是工程gate。


### 2026-10-07 中央三包與產品接線清冊增量

H20C01 兩新測試：cohort 為 service-oracle-recommendation，widget 為 UI candidate；H20N01 batch／CLI 及中央 natural hook 為 recommendation oracle；中央 cohort mount／route 為 UI candidate。BB view 為 UI candidate，bookmark codec 為 data-market oracle。八檔精確入冊，原分類值／support／runner API及 direct12 保持。合成保存、來源 pins、背景 generation、exact 返回、v2 hash相容與自然 pending／matured工程不代表正式/PIT/自然品質或 Native 資格。

前輪 f344c0d7 的 tests/test_baldr_daily_bbands30_upper.py 本輪補精確登錄 portfolio-decision-runtime oracle；來源版號 guard 測試已完成，補分類不宣稱重跑該 gate。總1302，missing／stale／docdrift待本輪audit核。


2026-10-07 BBP01 已依直接真人批准採入本機 dev；原全母體 v3 test 登記為 portfolio-decision-runtime oracle。該次記錄為 1303 檔／1303 項、direct12 不變；前段 1302 是三包整合歷史時點，最終 metadata audit 收據另存中央 QA。這些數字是當時快照；2026-10-10 工作樹路徑與 registry 的未對帳差異見[狀態矩陣](../00_core/DOCUMENTATION_STATUS_MATRIX_20261009.md)。
