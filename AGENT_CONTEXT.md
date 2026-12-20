# Agent／Developer 快速導航

baldr 是台股研究與投資決策工作台。開工依 [AGENTS.md](AGENTS.md)。

## 系統分層

```mermaid
flowchart TD
  UI["PySide6 UI"] --> App["Application services"]
  App --> Research["Decision / Backtest / Portfolio / ML"]
  App --> Runtime["Runtime 與排程"]
  Research --> Data["Data services 與 SQLite"]
  Runtime --> Data
```

## 目錄與模組地圖

| 入口 | 職責 |
|---|---|
| `baldr_launcher.py`、`ui_qt/main.py`、`packaging/` | Windows 啟動、PySide6 composition 與打包 |
| `app_module/` | 工作區服務、跨領域流程、read model 與 DTO |
| `decision_module/`、`analysis_module/` | 策略、篩選與評分，以及市場與技術分析 |
| `backtest_module/`、`financial_module/` | 交易模擬、績效指標與金融計算 |
| `portfolio_module/` | 持倉、部位與配置研究 |
| `ml_module/`、`colab_distribution/` | ML 研究、訓練與推論支援，以及隔離研究的 Colab 分發 |
| `data_module/`、`runtime/` | 資料來源、SQLite 與設定，以及任務、治理事件和執行狀態 |
| `artifact_contracts/` | 跨程序或跨環境交換的研究產物契約 |
| `development_module/`、`project_progress_dashboard/` | 開發研究與實驗支援，以及工程進度視圖 |
| `scripts/`、`tests/`、`mcp_servers/` | 維護與排程入口、驗證案例及 MCP 工具 |

## UI 工作區地圖

`ui_qt/main_window_coordinator.py` 定義導覽群組、ProductRoute 與對應的 workspace key。殼層與導覽行為從 `ui_qt/v2_shell.py` 查起。

**修改或優化介面前先讀**：
- [UI 頁面地圖（UI Audit Manifest）](docs/ui_audit/UI_AUDIT_MANIFEST.md)：19 頁長相、區塊、對應檔案、痛點與截圖對照
- [資料視覺化盤點](docs/ui_audit/DATA_VIZ_WORKFLOW_INVENTORY.md)：資料庫持有量 × 圖表呈現斷點 × 操作摩擦
- [Midnight Analyst 設計系統](docs/01_architecture/ui_design_system_midnight_analyst.md)：色彩 tokens、QSS、元件規範與現行視覺債務清單

| 導覽群組 | ProductRoute 標籤 |
|---|---|
| 今日總覽 | 今日總覽 |
| 即時看盤 | 即時看盤 |
| 探索與研究 | 市場分析、產業與題材、綜合選股、個股查詢 |
| 我的投資 | 自選與名單、持倉管理、模擬帳與配置、研究紀錄與覆盤 |
| 策略實驗室 | 策略庫、回測分析、績效比較、ML 研究 |
| 系統管理 | 資料與更新、系統狀態與診斷、儲存維護 |

## 主要資料流與儲存

- 來源擷取與正規化經 `data_module/` 落到資料根目錄或 SQLite，再由 application services 提供研究與 UI 讀取。資料根由 `data_module/config.py` 的 `TWStockConfig` 與 `DATA_ROOT` 決定。
- `runtime/` 管理執行脈絡，排程入口見 `scripts/scheduled/`。本機大型輸出可能經 BaldrStorage junction 轉接。位置與來源邊界見[系統架構](docs/01_architecture/system_architecture.md)及[共用資料保護規則](docs/agents/shared_context.md#工作邊界與資料保護)。
- 保存研究證據經 `app_module/research_paper_evidence_binding.py` 綁定原件，再由 `research_paper_producer.py` 接入既有 Paper 流程。詳見[來源與 Paper 整合](docs/01_architecture/BALDR_V2_SOURCE_PAPER_INTEGRATION_20261021.md)。

## 回測、Paper、ML 與驗證

- 回測入口為 `app_module/backtest_service.py`，成交模擬與績效計算分別從 `backtest_module/broker_simulator.py`、`backtest_module/performance_metrics.py` 查起。
- 保存研究 Paper 使用 `StrategyPaperAccountService` 與 `PaperTradeLedgerRepository`，研究管線標記 `formal_credit=false`。
- ML 的 candidate、shadow 與 Gate 7 各有獨立證據及接受條件，依 [ML P0 執行計畫](docs/00_core/ML_P0_EXECUTION_PLAN.md)與[目前狀態](docs/00_core/PROJECT_SNAPSHOT.md)判讀。
- 驗證入口為 `scripts/run_bounded_qa.py`，適用測試與資源要求見 [AGENTS.md](AGENTS.md#護欄與驗證索引)。

## 里程碑導覽

連結核對基準為 `dev` @ `0c970ed8c`（2026-12-16）。

| Gate／里程碑 | 權威文件 |
|---|---|
| 產品 Gate 0–3 與操作閉環 | [Project Snapshot](docs/00_core/PROJECT_SNAPSHOT.md)、[產品方向](docs/00_core/PRODUCT_ROADMAP_POST_REFACTOR.md) |
| ML P0／Gate 7 | [ML P0 執行計畫](docs/00_core/ML_P0_EXECUTION_PLAN.md)、[Project Snapshot](docs/00_core/PROJECT_SNAPSHOT.md) |
| V2 開發分支與版本里程碑 | [Project Snapshot](docs/00_core/PROJECT_SNAPSHOT.md)、[版本 Roadmap](docs/00_core/VERSION_ROADMAP_V2_1_TO_V4_0.md) |
| 工程順序與演進 | [6 個月工程路線](docs/00_core/ROADMAP_6M_ENGINEERING.md) |

## 文件導覽

| 主題 | 入口 |
|---|---|
| 現況與優先序 | [Project Snapshot](docs/00_core/PROJECT_SNAPSHOT.md)、[Roadmap Hub](docs/00_core/DEVELOPMENT_ROADMAP.md) |
| 現行架構與功能定位 | [系統架構](docs/01_architecture/system_architecture.md)、[開發者導航](docs/01_architecture/DEVELOPER_NAVIGATION.md)、[Feature Map](docs/00_core/FEATURE_DOCUMENT_MAP.json) |
| 操作與文件分類 | [操作手冊](docs/07_guides/APPLICATION_MANUAL.md)、[文件入口](docs/README.md)、[中央索引](docs/00_core/DOCUMENTATION_INDEX.md) |
