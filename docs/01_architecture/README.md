# 架構文件導覽

- [開發者導航](DEVELOPER_NAVIGATION.md)提供功能、服務與程式入口。

目前架構、target 背景與 target 實作設計分開閱讀。現況先看 [PROJECT_SNAPSHOT](../00_core/PROJECT_SNAPSHOT.md)；目標文件不得用來推定 current 能力或產品 Gate 已通過。

## 目前架構

- [目前系統架構](system_architecture.md)：系統用途、實際分層、主要資料流、儲存／排程邊界與不變條件。
- [目前架構分冊](current/README.md)：依工作區與 application、決策／研究／Portfolio、資料／保存／Runtime 三個主題閱讀穩定契約。
- [Application Manual](../07_guides/APPLICATION_MANUAL.md)：使用者操作入口、步驟、判讀、安全限制與排錯。
- [Runtime Observatory 規則](runtime_observatory_rules.md)：Runtime DTO、UI bridge、生命週期及依賴方向細節。
- [Midnight Analyst UI 設計系統與視覺債務](ui_design_system_midnight_analyst.md)：PySide6 深色主題 token、共用元件規範與現行視覺債務清單（頁面長相地圖見 [UI_AUDIT_MANIFEST](../ui_audit/UI_AUDIT_MANIFEST.md)）。
- [V2 月營收與研究 Paper 增量整合決策](BALDR_V2_SOURCE_PAPER_INTEGRATION_20261021.md)：新來源身份、用途接受及沿原帳本的人工確認／CAS 邊界；實際完成度以具名 QA 為準。

## 前端重構與效能治理

- [MainWindow 與 7,000 行以上模組重構計畫](UI_REFACTOR_NEXT_ROUND_PLAN_20261228.md)（2026-12-28）記錄下一輪優先順序、效能基線與責任切片驗收。

## 後端工程任務

[後端效能與模組分工計畫](BACKEND_OPTIMIZATION_PLAN.md) 提供現版量測起點、資料與檔案責任、可獨立派工的任務卡及驗收方式。B00／B01 基線與契約交接已交付；B03／B04-A 第一輪切片及 B09 同版驗證完成，12/07 Quick 耗時與限制記於 [B09](../06_qa/B09_BACKEND_INTEGRATION_20261205.md)。B04-B 目前只有拆量，整體計畫仍開放；下一步見計畫開頭。

[B01 資料契約與責任交接](B01_BACKEND_CONTRACT_HANDOFF.md) 固定 TPEx 逐列證據與更新狀態的呼叫、資料、相容性與驗收條件，供 B04 和 B03 使用。

## 目標架構與歷史重構專題（非現行程式結構）

> 本區 `target_architecture_2026_09_22/` 共包含 216 份文件（含大型任務實作報告如 `R020`、`R026`），屬目標設計與重構證據集合；查詢**目前實作**請回上方「目前架構」，勿將本區混為現行程式。

- [目標領域背景與 Current → Target 導覽](target_system_architecture.md)：描述方向及 target-only 限制，不授權新 package。
- [FINAL 目標實作設計](target_architecture_2026_09_22/FINAL_TARGET_ARCHITECTURE.md)：package owner、資料流、核心契約與遷移順序的唯一設計權威。
- [FINAL 分冊、DAG 與 task specs](target_architecture_2026_09_22/README.md)：查閱受控執行契約、驗證矩陣與風險登錄。這些文件描述設計和任務，不等於目前接受狀態。

## 產品定位與模型閱讀

[系統願景](system_vision_specification.md)維護 North Star、bounded Advice、evidence 要求、成功標準與 non-goals；產品能力優先序看 [Product Roadmap](../00_core/PRODUCT_ROADMAP_POST_REFACTOR.md)，工程順序看 [6M Roadmap](../00_core/ROADMAP_6M_ENGINEERING.md)。

ML 文件須分辨四條用途：

1. Recommendation ML Shadow 的目前資格看 Snapshot 與 current 分冊；長期領域 boundary 看 [Target ML Shadow](target_system_architecture.md#1011-ml-shadow-layer)。
2. Recommendation 排序與 Portfolio Allocation 如要進產品 Gate 7 正式取證，各須符合具名用途的條件。[產品 Gate](../00_core/PRODUCT_ROADMAP_POST_REFACTOR.md#15-六個月產品-gate) · [6M Gate 7](../00_core/ROADMAP_6M_ENGINEERING.md#11-gate-7ml-shadow-layer條件式) · [Gate 7 工程 QA](../06_qa/GATE_7_ML_SHADOW_ENGINEERING.md)
3. Personal H20 是個股研究路徑；其目前 evidence、PIT 與 maturity 限制看 Snapshot 及相關具名 QA。它不等於全域 Recommendation ML 或 Portfolio Allocation Gate 7。
4. 異質工作流競技場與動態路由：見 [RESEARCH_ML_WORKFLOW_ROUTING_ARENA_SPECIFICATION](RESEARCH_ML_WORKFLOW_ROUTING_ARENA_SPECIFICATION.md)，定義多階段條件門控、防過擬合機制與分層記分板的候選實驗規格。
   跨市場首輪比較、資料資格、Colab 執行與獨立驗證交接見[跨市場競技場與 Colab 實驗計畫](ML_ARENA_CROSS_MARKET_COLAB_EXPERIMENT_PLAN.md)。

## 歷史追溯

本架構入口不保存日期化工程流水。2026-10-12 核心文件整理前的完整原 bytes 位於 `docs/09_archive/documentation_productization_20261012/originals/`；封存位置、hash、引用替代及原章節映射由同批治理 manifest／mapping 維護。其他日期化架構切片按其主題連到 `docs/09_archive/` 或 `docs/06_qa/`，其當時 PASS／FAIL 不代替 Snapshot 的現況判讀。
