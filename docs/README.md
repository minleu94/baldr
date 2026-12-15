# 文件入口

桌面整合複核請見 [UI 最終交接與未驗項目](UI_FINAL_GEMINI_HANDOFF.md)。

第一次接觸專案請先讀根目錄的[產品介紹](../README.md)，再依[快速開始](07_guides/QUICK_START.md)操作。目前能力與限制看[專案快照](00_core/PROJECT_SNAPSHOT.md)；換電腦看[首次安裝 Prompt](07_guides/FIRST_INSTALL_PROMPT.md)。本頁提供領域入口。

## 權威閱讀順序

1. [專案快照](00_core/PROJECT_SNAPSHOT.md)：唯一目前狀態入口。
2. [Roadmap Hub](00_core/DEVELOPMENT_ROADMAP.md)：依主題導向產品、工程與版本路線。
3. [產品方向](00_core/PRODUCT_ROADMAP_POST_REFACTOR.md)與[未來六個月工程路線](00_core/ROADMAP_6M_ENGINEERING.md)。
4. [目前系統架構](01_architecture/system_architecture.md)；未來架構請看[FINAL 目標架構](01_architecture/target_architecture_2026_09_22/FINAL_TARGET_ARCHITECTURE.md)。
5. 使用者操作請看[完整操作手冊](07_guides/APPLICATION_MANUAL.md)。
6. 各領域文件由[文檔索引](00_core/DOCUMENTATION_INDEX.md)導覽；日期化驗收見[QA 目錄](06_qa/README.md)，歷史紀錄見[Archive](09_archive/README.md)。

## 文件分類

| 目錄 | 用途 | 導覽 |
|---|---|---|
| `00_core/` | Scoped SSOT、路線圖與文件治理 | [核心文件](00_core/README.md) |
| `01_architecture/` | 現況架構、目標架構與模組邊界 | [架構文件](01_architecture/README.md) |
| `02_features/` | UI、功能、策略與研究說明 | [功能文件](02_features/README.md) |
| `03_data/` | 資料流程與維護 | [資料文件](03_data/README.md) |
| `04_broker_branch/` | 券商分點與籌碼資料 | [資料夾索引](04_broker_branch/README.md) |
| `05_phases/` | 歷史 Phase 設計 | [Historical / Reference](05_phases/README.md) |
| `06_qa/` | 測試、驗收與問題追蹤 | [QA 導覽](06_qa/README.md) |
| `07_guides/` | 安裝、操作與測試指引 | [指南](07_guides/README.md) |
| `08_technical/` | 技術備忘 | [技術文件](08_technical/README.md) |
| `09_archive/` | 已完成或過期文件的歷史追溯 | [封存目錄](09_archive/README.md) |
| `agents/`、`superpowers/`、`strategies/` | Agent 規範、設計追溯、策略說明 | [Agent](agents/README.md)、[Superpowers](superpowers/README.md)、[策略](strategies/README.md) |

根目錄 `AGENTS.md` 是 Codex 指令入口；[PROJECT_NAVIGATION.md](../PROJECT_NAVIGATION.md) 是開發者功能導航。文件生命週期與更新責任見[DOCUMENTATION_STRUCTURE](00_core/DOCUMENTATION_STRUCTURE.md)及[DOC_COVERAGE_MAP](00_core/DOC_COVERAGE_MAP.md)。

## 全清單、歷史與維護

[2026-10-06 全文件目錄（歷史快照）](09_archive/DOCUMENTATION_CATALOG_20261006_HISTORY.md)是當日 tracked 文件的盤點快照，不是即時清冊；新增文件或後續變更以目前目錄、各區 README 與 [DOCUMENTATION_INDEX](00_core/DOCUMENTATION_INDEX.md) 核對。[整理 manifest](09_archive/DOCUMENTATION_REORGANIZATION_MANIFEST_20261006.md)保存該輪歸檔與恢復紀錄。原日期化補充完整見[入口歷史](09_archive/DOCUMENTATION_ENTRY_HISTORY_20261006.md)，資料保留用途看[資產登記](03_data/STORAGE_ASSET_REGISTER_20261006.md)，知識圖使用看[Graphify 維護](00_core/DOCUMENTATION_GRAPH_GUIDE.md)。

後續修改依[產品變更流程](00_core/PRODUCT_CHANGE_WORKFLOW.md)及[功能與文件關聯](00_core/FEATURE_DOCUMENT_MAP.json)完成同步。本次拆分與原件去向見[處置清冊](09_archive/documentation_productization_20261012/README.md)；[治理狀態矩陣](00_core/DOCUMENT_GOVERNANCE_STATUS_MATRIX_20261011.md)及[逐檔路徑 manifest](00_core/DOCUMENT_GOVERNANCE_PATH_MANIFEST_20261011.csv)保存前次全文件核讀基線，不能作本次修改後的指紋。
