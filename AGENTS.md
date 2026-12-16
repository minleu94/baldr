# baldr 共用 Agent 入口

先讀[跨平台共用安全與工程硬規則](docs/agents/shared_context.md)，依[角色路由](docs/agents/skills_registry.md)選讀權威卡。多階段、跨角色或交接讀 [Team](docs/agents/skills/team.md)。Codex 使用 [baldr-product-workflow](.agents/skills/baldr-product-workflow/SKILL.md)。Gemini 與 Antigravity 只在 `GEMINI.md`、`.agent/rules/` 適配平台差異。

## 開工順序

1. 核對授權、HEAD、工作樹與驗收目標。涉及現況、進度、風險、排程、資料或承接時讀 `docs/00_core/PROJECT_SNAPSHOT.md` 相關摘要。歷史交接按主題查閱。
2. 依[漸進閱讀](docs/00_core/PRODUCT_CHANGE_WORKFLOW.md#任務上下文與漸進閱讀)使用 `document_control context`，從路徑、標題或 symbol 按 Level 0–4 深入。閱讀領域與履職 kind 分開，唯讀用 `--inspect-file`。Feature Map／Manifest 由工具處理。明示 Unknown 和預算略過，回查正文及原始 QA。
3. 依實際差異重核角色、風險、測試與文件。Root 複核交付。Stage 或 commit 前讀 [Git 排除清單](docs/agents/git_exclusions.md)。

## 護欄與驗證索引

- [工作邊界與資料保護](docs/agents/shared_context.md#工作邊界與資料保護)
- [量化精度與 Look-ahead bias](docs/agents/shared_context.md#量化精度與時間安全)
- [變更驗證、UI 檢查與文件交付](docs/agents/shared_context.md#變更驗證與文件交付)
- [Python 驗證程序、Job 與資源](docs/agents/shared_context.md#python-驗證程序與資源)
- [Git、分支與工作樹](docs/agents/shared_context.md#git分支與工作樹)

## 任務狀態與交接

本機任務狀態入口為 `output/tasks/<task_id>/task.json`。依[狀態與遷移](docs/agents/shared_state/README.md)判定何時建立，並查閱[任務狀態與並行所有權](docs/agents/shared_context.md#任務狀態與並行所有權)。

## 條件式權威文件

產品 Gate、來源、工程順序、架構、手冊與外部研究依[主題權威](docs/agents/shared_context.md#權威與更新)。手冊先看[指南章節地圖](docs/07_guides/README.md)。程式入口見 [Agent Context](AGENT_CONTEXT.md)。Vault、Canvas、Properties 或文件關聯圖使用 [Obsidian Skill](.agents/skills/baldr-obsidian-workflow/SKILL.md)。
