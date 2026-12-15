# Agent／Developer 快速導航

baldr 是一套可驗證、可回溯、可演化的台股研究與投資決策工作台。這份文件只導覽穩定入口，不保存日期化 readiness、任務狀態或第二套工作流程。

## 開始任務

依 [AGENTS.md](AGENTS.md) 開工，按任務查閱[角色路由](docs/agents/skills_registry.md)。

## Scoped SSOT

依[主題權威](docs/agents/shared_context.md#權威與更新)定位現況、產品、工程、架構、操作及研究。文件位置與生命週期見[中央索引](docs/00_core/DOCUMENTATION_INDEX.md)及[文件結構](docs/00_core/DOCUMENTATION_STRUCTURE.md)。日期化歷史只供相關主題追溯。

## 主要程式入口

- PySide6 UI：`ui_qt/main.py`
- Application services：`app_module/`
- Decision domain：`decision_module/`
- Backtest：`backtest_module/`
- Portfolio：`portfolio_module/`
- Runtime：`runtime/`
- Data、SQLite 與設定：`data_module/`
- QA／維護工具：`scripts/`

資料路徑、量化精度、Look-ahead bias、程序管理、Git 與未提交變更等共同硬規則見 [`docs/agents/shared_context.md`](docs/agents/shared_context.md)。Antigravity／Gemini CLI 的平台適配見 [`GEMINI.md`](GEMINI.md) 及 `.agent/rules/`。

## 任務狀態

多階段本機任務狀態位於 `output/tasks/<task_id>/task.json`，建立與 legacy singleton 所有權見 [`docs/agents/shared_state/README.md`](docs/agents/shared_state/README.md)。它不取代 Snapshot 或其他產品狀態權威。

## 更新記錄

- 2026-10-12：改為穩定入口與 Scoped SSOT 導覽，不複製完整必讀清單、硬規則或日期化任務狀態。
