# baldr 共用 Agent 入口

先讀[跨平台共用安全與工程硬規則](docs/agents/shared_context.md)，依[角色路由](docs/agents/skills_registry.md)選讀權威卡。多階段、跨角色或交接讀 [Team](docs/agents/skills/team.md)。Codex 使用 [baldr-product-workflow](.agents/skills/baldr-product-workflow/SKILL.md)。Gemini 與 Antigravity 只在 `GEMINI.md`、`.agent/rules/` 適配平台差異。

## 開工順序

1. 核對授權、HEAD、工作樹與驗收目標。涉及現況、進度、風險、排程、資料或承接時讀 `docs/00_core/PROJECT_SNAPSHOT.md` 相關摘要。歷史交接按主題查閱。
2. 依[漸進閱讀](docs/00_core/PRODUCT_CHANGE_WORKFLOW.md#任務上下文與漸進閱讀)使用 `document_control context`，從路徑、標題或 symbol 按 Level 0–4 深入。閱讀領域與履職 kind 分開，唯讀用 `--inspect-file`。Feature Map／Manifest 由工具處理。明示 Unknown 和預算略過，回查正文及原始 QA。
3. 依實際差異重核角色、風險、測試與文件。Root 複核交付。Stage 或 commit 前讀 [Git 排除清單](docs/agents/git_exclusions.md)。

## 條件式權威文件

產品 Gate、來源、工程順序、架構、手冊與外部研究依[主題權威](docs/agents/shared_context.md#權威與更新)。UI 由 `ui_qt/main.py` 進入，手冊先看 `docs/07_guides/README.md` 章節地圖。Vault、Canvas、Properties 或文件關聯圖使用 [Obsidian Skill](.agents/skills/baldr-obsidian-workflow/SKILL.md)。
