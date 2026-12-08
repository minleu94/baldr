# 跨工作流整合 QA 索引

> [回 QA 證據導覽](README.md)。本索引只供導覽。每份收據仍須按自身日期、範圍與限制判讀；目前狀態看 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md)，操作看 [APPLICATION_MANUAL](../07_guides/APPLICATION_MANUAL.md)。索引不代表 Gate 通過，也不改變 QA 原件的生命週期。

- [10/14補完最新交接：Increment18已驗證／Increment19未QA](BALDR_COMPLETION_HANDOFF_20261014_INCREMENT19.md)：checkpoint提交保存進度；P08候選等待至少8GiB可用RAM，不能當完整Gate。

## 整合主題地圖

| 主題 | 建議閱讀順序 | 範圍提示 |
|---|---|---|
| WP1–WP5 工作包 | [WP1–WP5 工作包收據索引](#wp1wp5-package-evidence-index) → [整合驗收清單](WP5_INTEGRATION_CHECKLIST_20260928.md) | 整合清單固定在 2026-09-28 的 HEAD；它不是目前整體狀態，也不代表全部工作包已通過。 |
| Task Loop integration | [08-B 中央整合與殘餘限制](TASK_LOOP_08_HANDOFF.md) → [01–07 歷史交接](../09_archive/README.md#2026-10-08-task-loop-01-07-historical-handoffs) | 01–07 的 bounded 工程收據已由 08-B 整合；正式來源接受、自然前瞻、真實 Paper fills、具名 Formal review 等外部 Gate 仍未因此完成。 |
| Continuity／跨頁 Decision Journey | [R1 Workbench QA](../09_archive/qa_2026_06_to_10/CONTINUITY_REVIEW_WORKBENCH_R1_QA_2026_09_15.md) → [9/15 bounded MainWindow acceptance 歷史](../09_archive/CROSS_PAGE_DECISION_JOURNEY_MAINWINDOW_2026_09_15.md) → [仍開放的跨頁 acceptance plan](../09_archive/qa_2026_06_to_10/CROSS_PAGE_DECISION_JOURNEY_ACCEPTANCE_PLAN_2026_09_15.md) → [9/14–15 bounded journey 收據歷史](../09_archive/README.md#2026-10-08-early-decision-and-industry-journey-receipts) → [pre-R1 gap audit 歷史](../09_archive/CONTINUITY_REVIEW_LOOP_GAP_AUDIT_2026_09_15.md) | Bounded MainWindow acceptance 使用 synthetic Market／Industry 與 Portfolio fixtures；它與 9/14 的有限 write-path／read-model／UI／storage activation／shutdown slices 都不關閉 open acceptance plan。R1 exact reminder projection 已有 QA；自然／正式 outcome 另行判讀。舊 gap audit 是 R1 前快照，不能當目前待辦。 |
| 2026-09 LUNA 三線整合歷史 | [A／C handoff 與 integration closeout](../09_archive/README.md#2026-10-08-luna-three-line-integration-history)；[B handoff](LUNA_B_HANDOFF_2026_09_07.md)、[pre-integration review](PROJECT_CONSOLIDATION_REVIEW_2026_09_07.md) 與 [V4 LUNA review／workspace closeout](../09_archive/qa_2026_06_to_10/V4_LUNA_REVIEW_AND_WORKSPACE_CLOSEOUT_2026_09_08.md) 保留原文 | A／C 與最終 closeout 已歸檔；QA 原件各自保留分支與日期範圍，工程整合不等於自然前瞻成熟或 V4 正式完成。 |

<a id="wp1wp5-package-evidence-index"></a>
### WP1–WP5 工作包收據索引

先看 [WP5 整合驗收清單](WP5_INTEGRATION_CHECKLIST_20260928.md)：它以固定 HEAD `2a85bc92019798668ef12f50ef87fb587d0dc58c` 彙整當時 WP1–WP5 的證據與缺口，不是目前 HEAD 的整體通過宣告。其餘收據只證明各自標示的 bounded 範圍；目前狀態請回到 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md) 與更新的具名 QA。

| 工作包 | 收據 |
|---|---|
| WP1 | [Daily chain revalidation](../09_archive/qa_2026_06_to_10/WP1_DAILY_CHAIN_REVALIDATION_20260928.md) · [Partial industry capture sync](../09_archive/qa_2026_06_to_10/WP1_PARTIAL_INDUSTRY_CAPTURE_SYNC_20260928.md) · [Real-child rehearsal](WP1_REAL_CHILD_REHEARSAL_20260928.md) |
| WP2 | [Industry index current provenance](../09_archive/qa_2026_06_to_10/WP2_INDUSTRY_INDEX_CURRENT_PROVENANCE_20260928.md) · [Industry index UI observation](../09_archive/qa_2026_06_to_10/WP2_INDUSTRY_INDEX_UI_OBSERVATION_20260928.md) |
| WP3 | [Watchlist QA](../09_archive/qa_2026_06_to_10/WP3_WATCHLIST_QA_20260928.md) |
| WP4 | [Fail-closed validation](../09_archive/qa_2026_06_to_10/WP4_FAIL_CLOSED_VALIDATION_20260928.md) · [Personal model assessment readback](../09_archive/qa_2026_06_to_10/WP4_PERSONAL_MODEL_ASSESSMENT_READBACK_20260928.md) |
| WP5 | [Current checkpoint](../09_archive/qa_2026_06_to_10/WP5_CHECKPOINT_CURRENT_20260928.md) · [Integration checklist](WP5_INTEGRATION_CHECKLIST_20260928.md) · [HEAD gap and pending diagnosis](../09_archive/qa_2026_06_to_10/WP5_HEAD_GAP_AND_PENDING_DIAGNOSIS_20260929.md) · [Commit handoff](WP5_COMMIT_HANDOFF_20260929.md) · [Official daily capture validator](../09_archive/qa_2026_06_to_10/WP5_OFFICIAL_DAILY_CAPTURE_VALIDATOR_20260929.md) · [Personal current observed activity qualification](WP5_PERSONAL_CURRENT_OBSERVED_ACTIVITY_QUALIFICATION.md) |

## 近期與跨主題收據

- [每日快照小時政策與 P03 隔離驗證（10/14 UTC）](BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md)：恢復來源核對、隔離 Scrapling、契約／consumer 施工與受影響 QA；原 P08 四個 FAIL 及完整 Gate 未接受保持。

| 要查的內容 | 證據入口 |
|---|---|
| 四用途整合、來源／ML/UI 的限界收尾 | [Astra engineering closeout（10/03–05）](ASTRA_ENGINEERING_CLOSEOUT_20261003.md) |
| Windows、資料、ML 與原生 UI 的三階段整合修復 | [Integration repair acceptance（10/02–03）](INTEGRATION_REPAIR_ACCEPTANCE_20261002.md) |
| V4.2 C 線每日決策工作台（9/12 歷史 handoff） | [封存 QA 原文](../09_archive/V4_2_C_DAILY_DECISION_WORKBENCH_QA_HANDOFF_2026_09_12_HISTORY.md) → [Coverage History Entry 123](../09_archive/DOC_COVERAGE_HISTORY_2026.md#coverage-entry-123)；整體跨頁 acceptance plan 仍開放，見上方 Continuity／跨頁 Decision Journey。 |
| BALDR 9/25–26 整合與 readiness 日期快照 | [Archive 專區](../09_archive/README.md#2026-10-08-baldr-september-integration-closeout-and-readiness-history)；目前產品／排程／ML 狀態看 Snapshot 與近期收據 |
| V6 Personalization contract 與工程／自然 evidence 分界 | [詳細 contract 與 C 線 completion audit](../09_archive/qa_2026_06_to_10/V6_PERSONALIZATION_CONTRACT_PLAN_2026_09_15.md)；目前產品／採用狀態以 Roadmap 與 Snapshot 為準 |

## 其他常用路徑

- **2026-09 決策工作台與 continuity dated audits**：查 [Archive 專區](../09_archive/README.md#2026-10-08-decision-workbench-and-continuity-audit-history)；當時的 gap 與 next-increment 判讀不代表目前優先序，現在狀態回 Snapshot／Roadmap。

## 補充收據索引（2026-10-10 治理補登共 17 份）

> 本區收錄經 2026-10-10 全量盤點查核之專屬 QA 驗收證據；各原件維持各自日期與範圍，不推升為目前全域狀態。

- [原產品計畫首波整合收據（2026-10-06）](BALDR_FIRST_WAVE_INTEGRATION_20261006.md)
- [B03–B14 第二波中央整合收據（2026-10-06）](BALDR_SECOND_WAVE_INTEGRATION_20261006.md)
- [C3／C4 relevant suite 預檢草稿（2026-09-25）](../09_archive/qa_2026_06_to_10/C3_C4_RELEVANT_SUITE_PREFLIGHT_DRAFT_20260925.md)
- [明示市場CSV consumer／CLI dev整合（2026-10-06）](../09_archive/qa_2026_06_to_10/MARKET_CSV_EXPORT_INTEGRATION_20261006.md)
- [R020 post-score 診斷與篩選舊行為 characterization](../09_archive/qa_2026_06_to_10/R020_POST_SCORE_DIAGNOSTICS_CHARACTERIZATION_20260924.md)
- [R020 Post-score Diagnostics Observer Slice](R020_POST_SCORE_DIAGNOSTICS_OBSERVER_20260925.md)
- [R020 後置 scorer 篩選政策特性化](R020_POST_SCORE_LEGACY_POLICY_CHARACTERIZATION_20260924.md)
- [R020 post-score legacy 語意回應切片（2026-09-25）](R020_POST_SCORE_LEGACY_SEMANTIC_RESPONSE_20260925.md)
- [R020 post-score 缺欄與 unsupported metric 的 legacy characterization](../09_archive/qa_2026_06_to_10/R020_POST_SCORE_UNSUPPORTED_METRIC_LEGACY_CHARACTERIZATION_20260925.md)
- [R020 跨 store 硬中止復原 QA（2026-09-25）](R020_PROCESS_CRASH_RECOVERY_HARD_EXIT_QA_20260925.md)
- [R020 實際 scorer 後置篩選特性化](../09_archive/qa_2026_06_to_10/R020_REAL_SCORER_FILTER_STAGE_CHARACTERIZATION_20260924.md)
- [R020 scorer 後置篩選 alias normalization helper](R020_STRATEGY_FILTER_NORMALIZATION_20260925.md)
- [R020 typed provider → replay handoff 獨立複核（2026-09-25）](../09_archive/qa_2026_06_to_10/R020_TYPED_HANDOFF_INDEPENDENT_REVIEW_20260925.md)
- [R030 架構邊界與擴充推演 QA](R030_EXTENSIBILITY_FIXTURE_QA_20260925.md)
- [Security Lifecycle Contract QA — 2026-09-15](../09_archive/qa_2026_06_to_10/SECURITY_LIFECYCLE_CONTRACT_QA_2026_09_15.md)
- [2026-10-05 有界語意審查與體驗接手](../09_archive/qa_2026_06_to_10/SEMANTIC_REVIEW_AND_EXPERIENCE_HANDOFF_20261005.md)
- [Shared Engineering Gates Triage（2026-09-15）](../09_archive/qa_2026_06_to_10/SHARED_ENGINEERING_GATES_TRIAGE_2026_09_15.md)
