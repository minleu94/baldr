# 營運與測試 QA 索引

> [回 QA 證據導覽](README.md)。本索引只供導覽。每份收據仍須按自身日期、範圍與限制判讀；目前狀態看 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md)，操作看 [APPLICATION_MANUAL](../07_guides/APPLICATION_MANUAL.md)。索引不代表 Gate 通過，也不改變 QA 原件的生命週期。

[12/04 B00 後端效能基線](B00_BACKEND_BASELINE_20261204.md)：同次日價來源證據在全庫隔離快照的重放、個股報告與更新總覽量測，以及下一個責任盤點的優先順序。

[12/05 B09 後端同版整合結案](B09_BACKEND_INTEGRATION_20261205.md)：B04-A／B03 同版回歸與固定快照重放；12/07 同次 Quick 收據記錄 TPEx 858 列、4.127 秒。來源與 Gate 資格未因此升格。

[12/08 B09 後端接續整合](B09_BACKEND_CONTINUATION_20261208.md)：技術指標至推薦保存、更新總覽至個股報告的隔離同程序串接，以及各切片未完成門檻與自然來源界線。

[12/07 B04-B 技術指標增量](B04B_TECHNICAL_INCREMENTAL_20261207.md)：固定隔離資料三組完整前後量測、中斷重試失配守衛、逐欄對照及有限同版整合；不代表自然排程或完整產品驗收。

[12/07 B05 千檔研究篩選](B05_TECHNICAL_UNIVERSE_20261207.md)：現版固定母體診斷的篩選 p95 為 329.877 ms，尚未達 300 ms；六種原型無足夠收益，未變更產品程式。

[12/07 B06 推薦歷史重播](B06_REPLAY_DATA_PREPARATION_20261207.md)：逐股分組優化、定向回歸及隔離技術指標→canonical child 保存／重開；自然推薦與正式來源仍須另驗。

[12/08 B07 Owner 規則母體版本](B07_OWNER_UNIVERSE_8183_20261208.md)：依 Owner 決定只移除 8183，建立 12/09 生效的 1,931 檔新版本並讀回；自然來源與 Evidence 仍待確認。

[12/07 B02 個股報告診斷](B02_STOCK_REPORT_DIAGNOSTIC_20261207.md)：固定隔離資料與合成持倉的五程序讀取及離屏繪圖，不代表完整 Main 或正式資料。

[12/07–12/08 B08 回測](B08_MA_BACKTEST_DATE_ALIAS_20261207.md)：修復全空舊 `Date` 欄阻擋有效索引，並驗證 next-open 逐列讀取的隔離效能、成交、精度與回退。

[12/08 後端優化 Gemini 交接](BACKEND_OPTIMIZATION_GEMINI_HANDOFF_20261208.md)：已交付切片、B05／B07／B09 剩餘驗收與正式資料、工作樹及受控驗證邊界。

[12/07 推薦保存 Windows 長路徑](RECOMMENDATION_WINDOWS_LONG_PATH_20261207.md)：保存、no-follow、forward 來源讀回與深路徑排程相鄰回歸已驗；完整實際 forward 發布與固定 EXE 未驗。

[10/27 Storage Overview metadata reuse](BALDR_STORAGE_OVERVIEW_METADATA_REUSE_20261027.md)：4,000 個合成檔案與 junction 的 40 組交錯 A/B 中，輸出 digest 相同，`Path.is_symlink` 呼叫 4,003→0；p50 90.8447→12.1794 ms、p95 97.8380→14.1697 ms。聚焦測試 14 passed／1 skipped；只代表暫存檔案樹，不外推正式資料或端到端 UI 延遲。

[10/27 Smart Money 範圍切換來源快取](BALDR_SMART_MONEY_SCOPE_CACHE_20261027.md)：139,400 列合成 SQLite 的服務層 A/B 中，Top 50／Bottom 50／全部範圍輸出摘要一致，暖切換 p50 由 1,042–1,075 ms 降至 110–703 ms；來源版本 churn 時淘汰舊輸出快取，9 個 All 版本壓力案例的峰值 RSS 由 1,912 MB 降至 597 MB，正式資料未讀寫，原生 GUI／Owner UAT 未做。

[10/27 FlowSignalEngine 單趟事件掃描](BALDR_FLOW_SIGNAL_SINGLE_PASS_20261027.md)：139,348 筆／1,631 檔的合成 A/B 中，Engine DTO 與完整物化 dashboard snapshot 逐欄一致；引擎 p50 −13.3%，物化來源服務 p50 −5.9%；沒有讀取正式資料。

[10/27 Smart Money 刷新保留快照狀態](BALDR_SMART_MONEY_REFRESH_RETAINED_SNAPSHOT_20261027.md)：刷新狀態明示目前與保留快照的週期／範圍／資料日，子查詢狀態彼此獨立；async／view 回歸 23 passed、必要 Workbench UI 97 passed、Update validator 25／0／4、修改檔 `py_compile` 通過；全指定 mypy 被既有 T164 bridge 語法錯誤中止，原生 GUI／Owner UAT 未做。

[10/27 Smart Money semantic overlap](BALDR_SMART_MONEY_SEMANTIC_OVERLAP_PROFILE_20261027.md)：60 日語意批次在 20 日重疊合成資料上少讀 33.33% 列、p50 −24.94%，逐欄輸出一致；實作回歸 42 passed、三模組 targeted mypy 通過。repo mypy 被既有 T164 bridge 語法錯誤阻斷，正式 DB timing 與原生 GUI／Owner UAT 未做。

## 近期營運與測試收據

[12/09 Gate 2 三週覆盤更正與風險提示邊界](GATE2_WEEKLY_SIGNOFF_AND_RISK_PROMPT_20261209.md)：三週 `coverage_only` working-copy 覆盤與每日 Evidence 15 交易日 `exit 2` 核實更正，`sector_rotation` 移出風險提示總品質連坐（57 passed）；不構成 Gate 2 Exit。

[12/08 Gate 2 唯讀週摘要](GATE2_WEEKLY_READONLY_REVIEW_20261208.md)：週收集接線、七日真實收據隔離預覽與 47 項回歸；首次自然摘要及人工審閱尚待執行。

[11/03 Gate 2 排程 outcome 容量與成熟度 dry-run](BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-11-03-三操作日-outcome-dry-run-與未發布年度行事曆分類修正)：修正 2,500×4 批次 manifest 容量及未來官方行事曆尚未發布的分類；8 筆三操作日事件、32 筆 pending 結果與觀察包 readback 已核，正式 DB 未寫入，Gate 2 仍有真實 Action Item／approval 待辦。

[10/26 Gate 2 隔離 recovery rehearsal 工具](BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-10-26-隔離-gate-2-recovery-rehearsal-工具)：合成 DB／projection 的 scratch 備份、故障注入與還原測試 3 passed；未操作真實 working-copy／Owner projection 或 Task Scheduler，不計 Gate credit。

[10/26 Gate 2 週報 Owner 覆核入口](BALDR_GATE2_WEEKLY_OWNER_REVIEW_WORKFLOW_20261026.md)：當時歷史週報具名覆核入口已可用，但實際週期尚未由 Owner 審查。後續 Archie 已接受並保存三週 history；其餘 Gate 2 工程待辦看[11/03 最新 Gate 2 QA](BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-11-03-三操作日-outcome-dry-run-與未發布年度行事曆分類修正)。

[10/25 Scheduled Evidence 受控 Replay 路徑隔離](BALDR_SCHEDULED_EVIDENCE_REPLAY_ISOLATION_20261025.md)：正式 recommendation 唯讀綁定與 scratch 輸出分離通過；乾跑為 `degraded`，0 errors／20 warnings、0 event writes，未形成 weekly review 或 Gate credit。

[10/25 MOPS Q2 PIT availability 補件](BALDR_PROGRAM_READINESS_LIVE_UI_20261025.md#2026-10-25-mops-q2-pit-availability-補件)：bounded EZSearch 捕獲 718 個有效 availability projection，P0 季報來源從 machine missing 變為 candidate verified；仍是 research-only，未核准財報數值用途或 downstream。

[10/24 TPEx＋TWSE coverage 校正及 10/23 P0 probe](BALDR_PROGRAM_READINESS_LIVE_UI_20261025.md#2026-10-23-最近應有交易日-13-source-bounded-refresh)：月營收兩來源各為 `limited`，coverage 893/893 與 1086/1086；最近應有交易日的 13-source probe 為 10 degraded／3 missing，合併投影為 2 limited／11 blocked_provenance、0 accepted、0 downstream。

[10/24 TPEx 月營收 machine-evidence producer](BALDR_PROGRAM_READINESS_LIVE_UI_20261025.md#2026-10-24-tpex-月營收-machine-evidence-producer)：893/893 解析有效、quality 10000 bp；以官方上市日對齊報告日後 coverage 893/893。machine scope 只限 research-shadow／diagnostics，歷史 PIT 與其餘 P0 Gate 仍未完成。

[10/24 Gate 1 Advice 分類缺口修正](BALDR_ADVICE_CLASSIFICATION_20261024.md)：Professional Mode 只有明確 promoted 策略可列為正式 Advice；聚焦測試 17 passed。此為分類契約修正，不代表 Gate 1／正式來源／PIT／ML／Owner UAT 整體接受。

[10/24 P0 即時盤點與 readiness 輸入接線](BALDR_PROGRAM_READINESS_LIVE_UI_20261025.md#2026-10-24-p0-即時盤點與-readiness-輸入接線)：官方 P0 live routes 在本機 DNS 解析失敗；Runtime staging transaction／rollback 通過但正式路徑權限仍未驗證；更新頁 readiness 已接收同頁配置的 P0 證據檔。狀態與未完成 Gate 仍依收據及 Snapshot 判讀。
[10/25 MOPS 原件資格重核](BALDR_PROGRAM_READINESS_LIVE_UI_20261025.md#2026-10-25-mops-現有原件與-p0-candidate-資格重核)：本機有 2026-Q2 current-restated 季報資料，但歷史 PIT／母體旗標不合格，不能當成 P0 季報 candidate；官方 DNS 本輪仍失敗。
[10/24 Gate 續清：P0、效能與 technical canary](BALDR_PROGRAM_READINESS_LIVE_UI_20261025.md#2026-10-24-gate-續清-p0-官方回應效能基線與-technical-單股-canary)：外網受控 P0 audit 13-source 結果、兩項 latency baseline、worker recovery、broker HTTP canary 與 0050 production canary；performance 暫無 blockers，仍待真實排程觀察。

[10/25 Workbench Advice 空結果判讀修正](BALDR_WORKBENCH_ADVICE_EMPTY_STATE_20261025.md)：帶警告與無警告的空 Advice DTO 現在分開說明，已知診斷碼摘要白話化、原始警告仍完整可查；UI 聚焦及共用 QA 通過，Gate／來源資格不變。

[10/24 正式市場資料新鮮度重核與 bounded recovery](BALDR_LIVE_MARKET_FRESHNESS_RECHECK_20261024.md)：技指已用受驗證的 D→F 磁碟代號映射更新至 10/22，canonical receipt passed、computation evidence verified；SQLite 增量略過全歷史 aggregate。2026-10-26 再查 TWSE 2330／10/23，MI_INDEX 無資料、STOCK_DAY 最後 10/22，正式 SQLite／CSV 亦無該列；只核一檔，不外推全市場。擷取器現會保存不可晉升的官方無資料診斷收據，不能形成行情列或 ML overlay 證據。整體 runner `passed_with_warnings`，因 10/23 TAIEX／industry 無可用來源列；formal-source／historical-PIT eligibility 仍 false。

10/25 官方公開頁交叉核對仍只見行情列至 10/22；開休市日曆與 TPEx 營業日公告支持保留 10/23 交易日判讀，但未證明缺源原因，詳同份新鮮度收據。

[10/24 Formal／Paper 輸入路徑唯讀重核](BALDR_FORMAL_INPUT_PATH_RECHECK_20261024.md)：正確的三個 Formal 路徑變數已設定但指向不存在的 D 槽資料夾；目前資料根目錄對應目錄為空；Paper 輸入路徑未設定。未執行 producer 或修改環境。

10/25 03:38 進一步重核：Formal User／Process 路徑指向不可被新 consumer 接受的 `clock-20260819`，映射後三個 `DATA_ROOT` 輸入目錄皆為空；Paper 路徑仍未設定，舊資料庫只核 metadata、不接受為目前帳戶來源。未執行 preflight 或寫入，詳[同份重核收據](BALDR_FORMAL_INPUT_PATH_RECHECK_20261024.md)。

[10/24 每日決策旅程與推薦 artifact QA](BALDR_DAILY_DECISION_NEXT_ACTION_20261024.md)：每日旅程與 R012 保存／讀回 70 passed／3 skipped；Windows 路徑與 create-only 發布修復，正式來源及 ML Gate 不變。

[10/24 Data Update 離線閉環與路徑防護 QA](BALDR_DAILY_UPDATE_OFFLINE_CLOSED_LOOP_QA_20261024.md)：合成 SQLite 寫入與技術指標讀回通過；4 項 live/download/merge 跳過，較廣 guard/publication 批次未通過，正式來源與 ML Gate 不變。

10/25 同份收據另記 TWSE 當次查無資料警告改為「休市狀態未確認」；runner focused 32 passed／2 skipped、兩檔 `py_compile` 通過，避免把未回資料當作已核實休市原因。

[10/13晨間／晚間排程查核與工程修正](BALDR_SCHEDULE_REPORT_REPAIR_20261013.md)：日曆刷新終態、Evidence狀態診斷、Paper NULL open、Forward lock preflight、G9/H20逾時與Bank query unknown；原來源缺件、失敗及自然資格分開。

| 要查的內容 | 證據入口 |
|---|---|
| 產品文件入口、角色路由、同步工具與移機計畫 | [10/15 文件理解負擔修復](DOCUMENTATION_CLARITY_REPAIR_20261015.md)：冷封存登記、責任同步、現行入口與圖譜；前輪見 [10/12 文件產品化驗收](DOCUMENTATION_PRODUCTIZATION_ACCEPTANCE_20261012.md)。只驗各輪文件與維護工具，不代表產品 Gate 或自然排程接受。 |
| 個人 H20 中央母體接線與完整自然迴路試跑 | [10/12 自然迴路 QA](BALDR_NATURAL_LOOP_TRIAL_20261012.md)；真來源隔離試跑、歷史缺日及自然成熟分開判讀。 |
| Paper 身分延續與 G9 官方日曆 operation 契約修正 | [10/12 排程契約修正](BALDR_SCHEDULE_CONTRACT_REPAIR_20261012.md)；工程回歸與自然排程／來源資格分開，原失敗收據保留。 |
| 指定時點的排程修復、失敗與後續補充 | [10/09 排程與 Codex automation 修正](BALDR_SCHEDULE_REMEDIATION_20261009.md) → [全排程共用唯讀稽核 Runbook](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md) → [10/08 修復](BALDR_SCHEDULE_REPAIR_20261008.md) → [9/30 bounded repair](SCHEDULED_OPERATIONS_REPAIR_20260930.md) → [9/29 完整 21-task inventory](SCHEDULED_OPERATIONS_REPAIR_20260929.md) → [9/17 A 線狀態審查歷史](../09_archive/A_OPERATIONS_LATEST_STATUS_REVIEW_2026_09_17_HISTORY.md) → [9/14 週資料受託審查歷史](../09_archive/README.md#2026-10-09-914-排程與週資料受託審查歷史)；日期化收據不代表目前 scheduler readiness。 |
| Formal scheduler readiness audit（9/20） | [current-only 唯讀審查](FORMAL_SCHEDULER_READINESS_AUDIT_2026_09_20.md) | 只描述 2026-09-20 的實際觀測與 decision date，不代表下一交易日或目前 scheduler readiness，也沒有執行排程或寫入。 |
| Gate 2–7 工程交接與外部驗證 | [Engineering Control Center](GATE_2_TO_7_ENGINEERING_CONTROL_CENTER.md) → [External Validation Register](GATE_2_TO_7_EXTERNAL_VALIDATION_REGISTER.md) → [Gate 7](GATE_7_ML_SHADOW_ENGINEERING.md)；Register 是 append-only 外部驗證登錄，當前狀態看 Snapshot 與對應 Gate。 |
| 測試資產候選與保留判斷 | [結案報告](../09_archive/TEST_ASSET_CONSOLIDATION_CLOSEOUT_2026_09_17.md) → [V2 方法補正](../09_archive/TEST_ASSET_RELATIONSHIP_AUDIT_2026_09_17_V2.md) → [V1 撤回紀錄](../09_archive/TEST_ASSET_RELATIONSHIP_AUDIT_2026_09_17.md)；139 組／1,107 檔為 bounded 範圍，不代表完整測試母體 |
| 根目錄殘留檔盤點與處置邊界 | [2026-10-09 root review](BALDR_ROOT_RESIDUAL_FILES_REVIEW_20261009.md)；僅盤點與比較需求，未移動或刪除檔案，也不構成後續清理授權 |
| 固定來源封存的 Git identity probe 修正（10/08） | [固定來源封存不探測上層 Git](BUILD_ARCHIVE_NO_GIT_PROBE_20261008.md)；原診斷仍為 failed，修正只讓有 Git 標記的來源根讀取 Git 身分，沒有放寬 QA 子程序限制 |

## 其他常用路徑

- **排程與自動化**：[10/09 修正與最新回讀](BALDR_SCHEDULE_REMEDIATION_20261009.md) → [10/08 修復](BALDR_SCHEDULE_REPAIR_20261008.md) → [10/07 修復](BALDR_SCHEDULE_REPAIR_20261007.md) → [10/06 稽核](BALDR_SCHEDULE_AUDIT_20261006.md)；共用唯讀查核步驟見[排程稽核 Runbook](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md)，需要歷史初始狀況再讀 [9/30 收據](SCHEDULED_OPERATIONS_REPAIR_20260930.md)，8/27 舊 health snapshot 已移至 [Archive](../09_archive/README.md#2026-10-09-qa-historical-snapshots-scheduler-health-and-ux08-controller)。
- **Data Update 效能基線**：[2026-08-28 量測與平行化邊界](DATA_UPDATE_PERFORMANCE_BASELINE_2026_08_28.md)；目前操作見 [Application Manual](../07_guides/APPLICATION_MANUAL.md)。基線明示 production workers／併發尚未由該次 probe 授權，後續使用前須查現行 Snapshot 與排程 QA。
- **策略／評分 Walk-forward 比較**：[Walk Forward Comparison Report](WALK_FORWARD_COMPARISON_REPORT.md)。報告只有 10 檔、單一策略及指定成本設定的 bounded 樣本；應按報告條件判讀，不代表全市場或所有策略效能。
- **測試路由與人工驗收**：[Feature-to-test routing matrix](FEATURE_TEST_ROUTING_MATRIX_2026_06_23.md)、[Full App healthcheck coverage mapping](FULL_APP_HEALTHCHECK_COVERAGE_MAPPING_2026_06_24.md)、[test inventory healthcheck classification](TEST_INVENTORY_HEALTHCHECK_CLASSIFICATION_2026_06_23.md)、[早期 Full App healthcheck（已歸檔）](../09_archive/FULL_APP_HEALTHCHECK_2026_06_16.md)、[歷史 V1 release checklist](../09_archive/V1_RELEASE_CHECKLIST_2026_06_30.md)。Coverage mapping 是目前人工驗收／workbench 範圍索引；16 日報告只是早期 smoke 快照。
- **Evidence scheduler approval rehearsal**：[V2.2 Phase 5 simulated rehearsal package](V2_2_PHASE5_APPROVAL_REHEARSAL_PACKAGE_2026_07_07.md)；Application Manual 仍引用此材料供準備審核包，內容不代表正式 approval，也不啟用 scheduler。
- **歷史工程閉環與沿用契約**：[V3.3 Engineering closeout](V3_3_ENGINEERING_CLOSEOUT_2026_07_12.md) 仍被外部驗證登記、Control Center 與 Manual supplements 引用為 Daily／Weekly／Monthly／Maturity／Failure 操作契約；引用契約時需回核現行 Manual／Snapshot。 [V4 daily evidence handoff（9/12 歷史）](../09_archive/V4_DAILY_EVIDENCE_LOOP_HANDOFF_2026_09_12_HISTORY.md) 是日期化交接，所列自然成熟、benchmark、fills 與部署後確認事項仍依現行 Gate／Snapshot 判讀。V1.5–V2.0 milestone QA 見[歷史專區](../09_archive/README.md#v15v20-qa-milestones)；V2.1–V2.5 readiness／closeout 見[第二歷史專區](../09_archive/README.md#v21v25-historical-readiness-and-closeout)；Program Readiness 與測試資產舊稽核亦已歸檔。現行 P0 source register 仍在本目錄；V2.3 batch principle approval 與 FinMind audit 已移至 [Archive](../09_archive/README.md#2026-10-08-v2-3-data-source-decision-receipts)，QA 舊路徑保留相容導引。歷史 roadmap 見[歸檔版本史](../09_archive/VERSION_ROADMAP_V1_1_TO_V2_0_HISTORY.md)。
- **V4 9/7 bounded release／data／三面向 QA（歷史）**：當日 data／machine／ML 收據與[三面向實作交接](../09_archive/README.md#v4-2026-09-07-bounded-evidence)保留各自範圍與未完成 Gate；資料後續收尾見 [10/03 closeout](FINAL_DATA_CLOSEOUT_AND_COMMIT_20261003.md)，目前狀態仍看 Snapshot／Gate 7／Manual。
- **V4 9/8 Formal／ML／Ops handoffs（歷史）**：三份 owner handoff 已移入 [Archive 專區](../09_archive/README.md#2026-10-08-v4-next-handoff-history)；Formal bootstrap 的後續讀回見 [9/30 repair](SCHEDULER_FORMAL_BOOTSTRAP_REPAIR_20260930.md)，目前排程狀態看 Snapshot／近期 QA，操作看 Manual。
- **V4 9/8 Data／Direct／Stock Research handoffs（歷史）**：三份詳細 handoff 已移至 [Archive 專區](../09_archive/README.md#2026-10-08-v4-data-direct-and-stock-research-handoff-history)；資料後續看 [10/03 closeout](FINAL_DATA_CLOSEOUT_AND_COMMIT_20261003.md)，個股報告操作看 Manual／H20 QA，ML／Direct 狀態看 Snapshot。
- **V4 9/8 工作區清理（歷史）**：[當日檔案盤點](../09_archive/WORKSPACE_FILES_AND_CLEANUP_2026_09_08.md)與[清理收尾](../09_archive/V4_WORKSPACE_CLEANUP_CLOSEOUT.md)已移入 Archive；本機 `output/` 的逐檔 manifest 沒有提交，不隨封存文件提供。當日容量不是目前 inventory，清理原始 QA 暫存也沒有 bytes backup。
- **9/26 工作區分批提交驗證（歷史）**：[完整收據](../09_archive/WORKSPACE_BATCHED_COMMIT_VALIDATION_20260926_HISTORY.md)保留當日分支、focused 測試與工具處置；該次結果不是 repository-wide pytest、正式資料或排程驗收，也不代表目前工作區狀態。
- **Post-V1 Evidence Pipeline（2026-07，歷史）**：當時的 event store、forward outcome、review 與 scheduler 收據已集中於 [Archive 專區](../09_archive/README.md#post-v1-evidence-pipeline-qa)；目前狀態看 Snapshot，操作看 Manual 與最新排程 QA。唯有 [multi-day dry-run record](POST_V1_EVIDENCE_PIPELINE_MULTI_DAY_DRY_RUN_RECORD.md) 仍保留在本目錄作為可續寫登記表，因 readiness reader 解析此固定路徑的日期列，morning-check 操作指南也指定在此填寫；它不代表目前 scheduler 核准。Archive 同名檔是凍結快照，詳見 [Coverage History Entry 119](../09_archive/DOC_COVERAGE_HISTORY_2026.md#coverage-entry-119)。
- **Broker Flow 效能歷史收據（2026-07）**：[原始 dashboard failed gate → 後續 semantics scoped pass](../09_archive/README.md#2026-07-broker-flow-and-ui-closeout)；兩份收據保留各自的母體、測量與 gate 範圍。
- **2026-06／07 一次性 QA、工程 closeout 與 audit**：依主題於 [Archive 專區](../09_archive/README.md#2026-10-08-early-qa-closeouts)查找；Evidence Rehearsal runbook、Full App coverage mapping、External Validation Register 與現行狀態文件仍留在目前入口。
- **Post-V1 Evidence Pipeline 已執行計畫／規格**：原文與 QA 收據分別收於 [Archive 歷史索引](../09_archive/README.md#2026-10-08-post-v1-engineering-plans-and-specs) 與 [QA 收據索引](../09_archive/README.md#post-v1-evidence-pipeline-qa)；Scheduler Approval plan/spec 已移至 [Archive 專區](../09_archive/README.md#2026-10-09-post-v1-scheduler-approval-plan-spec)，原路徑保留導引。工程 plan 的 17/17 項已勾選，正式排程仍未核准／未啟用。
- **歷史流程與文件治理紀錄**：2026-09-27 branch/worktree 與文件整併紀錄、2026-09-21 legacy recommendation failure review、9/30 唯讀服務取消收據已移至 [Archive 歷史入口](../09_archive/README.md#qa-historical-process-failure-review-20261009)；10/06 全 repo 文檔整理驗收是固定 HEAD 的歷史快照，見[封存報告](../09_archive/DOCUMENTATION_REORGANIZATION_20261006_HISTORY.md)，現行生命週期規則以 [DOCUMENTATION_STRUCTURE](../00_core/DOCUMENTATION_STRUCTURE.md) 為準。首批歸檔判定見 [Coverage History Entry 097](../09_archive/DOC_COVERAGE_HISTORY_2026.md#coverage-entry-097)，R029 成對歸檔與 hash 見 [Entry 098](../09_archive/DOC_COVERAGE_HISTORY_2026.md#coverage-entry-098)，取消 QA 的當次範圍與 SHA 見 [Entry 104](../09_archive/DOC_COVERAGE_HISTORY_2026.md#coverage-entry-104)。
- **1477 Native 取消、重試、保存與新程序讀回（2026-10-05，歷史）**：[封存驗收原文](../09_archive/NATIVE_1477_RETRY_READBACK_ACCEPTANCE_20261005_HISTORY.md)保留 generation 2 取消、generation 3 重試、保存新身份、新程序讀回，以及來源日期、artifact 日期、run identity、index hash 四項拒絕。此收據只驗收單次 Native 操作鏈，不代表 ML 正式資格、PIT 或交易資格；原 QA 路徑留短導引。bytes／SHA 見 [Coverage History Entry 132](../09_archive/DOC_COVERAGE_HISTORY_2026.md#coverage-entry-132)。
- **Batch9 最小續接 handoff（2026-10-05，歷史）**：[封存全文](../09_archive/MINIMAL_CONTINUATION_HANDOFF_20261005_HISTORY.md)保存多批次 append-only 工程交接及各時點的驗收／未解限制；較早狀態由後續段落更正，不能當目前任務或 Gate 清單。原 QA 路徑留短導引；目前狀態與順序看 [Snapshot](../00_core/PROJECT_SNAPSHOT.md)／[Baldr 產品補完計畫](../superpowers/plans/baldr_product_completion_plan_20261006.md)。bytes／SHA 見 [Coverage History Entry 133](../09_archive/DOC_COVERAGE_HISTORY_2026.md#coverage-entry-133)。

## 補充收據索引（2026-10-10 治理補登共 16 份）

> 本區收錄經 2026-10-10 全量盤點查核之專屬 QA 驗收證據；各原件維持各自日期與範圍，不推升為目前全域狀態。

- [BankTaiwan 首次排程學習執行失敗紀錄（2026-09-15）](BANKTAIWAN_FIRST_SCHEDULED_RUN_FAILURE_2026_09_15.md)
- [C2 current union pytest 基線（2026-09-25）](C2_CURRENT_UNION_PYTEST_BASELINE_20260925.md)
- [Evidence dry-run 日期序列化 QA（2026-10-02）](EVIDENCE_DRY_RUN_DATE_SERIALIZATION_QA_20261002.md)
- [Evidence dry-run read-only and Exit business-date QA — 2026-10-02](EVIDENCE_DRY_RUN_READONLY_EXIT_DATE_QA_20261002.md)
- [2026-10-05 每日鏈容量與接線修正](HEARTBEAT_CHAIN_REPAIR_20261005.md)
- [2026-09-21 歷史價格尖峰稽核](HISTORICAL_PRICE_SPIKE_2026_09_21.md)
- [明示市場 CSV consumer 工程 lane](MARKET_CSV_EXPORT_CONSUMER_LANE_20261006.md)
- [2026-09-21 全市場跨日價格稽核](PRICE_JUMP_AUDIT_2026_09_21.md)
- [原計畫階段 0 首包：來源與效能基線](PRODUCT_STAGE01_PERFORMANCE_BASELINE_20261005.md)
- [階段1限定效能修正驗證（2026-10-05）](PRODUCT_STAGE1_PERFORMANCE_IMPROVEMENT_20261005.md)
- [晨間排程、資料接線與 Evidence 契約修復 QA（2026-09-21）](SCHEDULED_DATA_CONTRACT_REPAIR_2026_09_21.md)
- [Freshness 與 Quick 收據身分綁定（2026-10-01）](SCHEDULER_FRESHNESS_QUICK_BINDING_20261001.md)
- [TWSE／TPEx 季度 OpenAPI 研究觀測器 QA（2026-10-01）](SCHEDULER_QUARTERLY_OPENAPI_RESEARCH_CAPTURE_20261001.md)
- [2026-10-03 剩餘排程診斷與信用交易受控恢復](SCHEDULER_REMAINING_DIAGNOSIS_20261003.md)
- [每週 MOPS 公告候選 custody 與來源讀回 QA（2026-10-01）](SCHEDULER_STATEMENT_CUSTODY_REPAIR_20261001.md)
- [MOPS 每日月營收候選排程 QA（2026-10-29）](MOPS_DAILY_SNAPSHOT_CAPTURE_QA_20261029.md)
- [測試暫存同盤可還原隔離收尾](TEST_TEMP_REVERSIBLE_ISOLATION_20261005.md)
