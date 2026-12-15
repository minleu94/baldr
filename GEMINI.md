# Gemini CLI／Antigravity 平台適配

Gemini CLI 匯入 [AGENTS.md](AGENTS.md)。Antigravity 依平台機制載入共用入口。

@./AGENTS.md

## 平台差異

- Antigravity 的任務細則位於 `.agent/rules/*.md`，角色適配位於 `docs/agents/antigravity/`。規則須使用平台支援的有效 `trigger`；使用 `model_decision` 時提供 `description`。適配文件只指回 `docs/agents/skills_registry.md` 與角色權威卡。
- 平台載入行為或格式變更時，先核實該平台當前官方文件，再同步此適配與 Antigravity README；不得據單一平台的匯入行為推論另一平台。
