---
name: baldr-product-workflow
description: "在 baldr repository 開發、修復、整理文件、驗證功能或安排首次安裝與移機時，依任務影響選擇專案角色並完成測試、文件同步及交接。"
---

# baldr 產品工作流程 v2.0

1. 依 [AGENTS.md](../../../AGENTS.md) 確認成果、授權與驗收範圍，重用有效上下文。純查詢交付證據及限制，遵守唯讀要求。
2. 依[角色路由](../../../docs/agents/skills_registry.md)選卡，核對變更路徑、依賴與領域契約。多階段、跨角色或交接讀 [Team](../../../docs/agents/skills/team.md)。任務狀態依[持久化條件](../../../docs/agents/shared_state/README.md)。
3. 按[變更流程](../../../docs/00_core/PRODUCT_CHANGE_WORKFLOW.md)完成影響分析、授權內的實作、驗證及文件同步。交付前重核實際差異與原始證據，說明未完成事項和恢復點。角色切換不代表獨立審查。

首次安裝或移機讀 [Prompt](../../../docs/07_guides/FIRST_INSTALL_PROMPT.md) 和 [Runbook](../../../docs/07_guides/MACHINE_BOOTSTRAP_RUNBOOK.md)。`bootstrap-plan` 僅供審核，不授權註冊、啟用或觸發排程。
