# PROJECT_SNAPSHOT（目前狀態）

> **文件維護原則（2026-12-20 瘦身整理）**：本檔只保留「現在是真的」的現況摘要、現行入口、Next Steps、逐項證據評估與硬性限制。日期化逐輪紀錄與完整 QA 過程一律留在 `docs/06_qa/`，正文僅放一行摘要與連結，**禁止再於標題下方無限堆疊長段落增量**。
> **歷史完整原件**：2026-11-13 ～ 2026-12-16 瘦身前完整原 bytes 已逐位元組保存於 [PROJECT_SNAPSHOT.md（2026-12-20 封存原件）](../09_archive/doc_cleanup_20261220/originals/PROJECT_SNAPSHOT.md)（SHA-256 `1734D562875060F216B73BDF5B55F389E71C49AE6BC72923B9C59BECE8358BC9`）；更早基線（2026-11-04 前）見 Git commit `1e76f2fdb49e05c4dd378898b851734c2a7e7876`。

**階段與決策**：產品完成度與 Gate 契約見 [PRODUCT_ROADMAP_POST_REFACTOR.md](PRODUCT_ROADMAP_POST_REFACTOR.md)；工程順序見 [ROADMAP_6M_ENGINEERING.md](ROADMAP_6M_ENGINEERING.md)；長期成熟度見 [VERSION_ROADMAP_V2_1_TO_V4_0.md](VERSION_ROADMAP_V2_1_TO_V4_0.md)。

## 近期關鍵動態（2026-12-28）

**UI 重構與卡頓治理。** 本機 dev 已整合 Main、Workbench、Recommendation、Portfolio 四檔重構，富邦握手改用可取消的子程序。實際 dev 啟動與六路由切換心跳最大間隔分別 0.438、0.594 秒；後續台北 12/29 實測富邦已連線並讀到四卡行情與加權分鐘 K，日 K hover、MA 暖機與兩位小數修復回歸通過；固定 EXE 仍待確認。Owner 已授權追加 12/28 手動研究快照 dds_45a5aa8ba025ec8a（78 筆、既有 77 筆未變，degraded、research-only）。獨立每日快照工作已啟用，台北 22:30，既有 Evidence 擷取排程維持停用，首次自然執行待驗。見[快照恢復收據](../06_qa/DECISION_SNAPSHOT_REFRESH_20261228.md)。下一輪 Main 及四個 7,000 行以上檔案已整合至本機 dev：MainWindow 1,480 行，4,798 個追蹤 Python 檔中無 ≥7,000 行；自選 Qt 關閉排空異常已獨立修復。完整應用程式六路由與四種日 K 區間實測自然退出，最大 Qt gap 1.64 秒，四項題材既有基線失敗保留。固定 EXE 與長時間盤中仍待驗。[前輪 QA](../06_qa/UI_QT_FOUR_TARGET_REFACTOR_RECEIPT_20261228.md) · [本輪獨立 QA](../06_qa/NEXT_ROUND_REFACTOR_RECEIPT_20261228.md)

**12/28–30 排程修復進展。** 12/28 TPEx 缺日已專項授權補回官方原件、874 列 CSV 與 SQLite，12/29 自然 Quick 雙市 1,980 列及 TAIEX、A0 37 筆鏈／170 腿／第 18 筆 GitHub 見證驗證通過。Paper 12/28 以原凍結推薦零成交終態接續帳本，12/29→12/30 真實凍結推薦已核對，12/30 自然取證與結算尚待。正式 10/11 月營收已授權補回 3,739 筆並逐列讀回，2314 缺可信歷史公告保留。Owner 已核准嚴格可驗證的未來缺漏自動追加。新增台北 15:30 T57 官方直接財報列批次與 19:00 基本面營收／公告／現況補試；正式財報直接列實際持續補入缺失公司的官方 PDF/XBRL 同值項目，保留原 degraded 列及不可驗證完整範圍。首次自然執行和 PIT／Paper／A0 仍待追蹤。[排程驗收與收據](../07_guides/BALDR_AUTOMATION_COMMON.md)。

**2027/3/15 目標首發，3/31 最後期限。** Owner 核准 Paper 採整股加零股，每個比較組維持新台幣 10 萬元，另列理論等權。Scheduled Rule T-1 為優先產品候選，Manual Rule 與 A0 保留比較，Gate 5 維持 `inconclusive`。H60 可在首發後繼續觀察，AI 權重維持零，正式採用另行核准。Gate 2–7 隔離交付 3cd287ac0 已保存於 refs/archive/worktrees-20261228/gate2_7_engineering 及離線 Git bundle，待恢復、驗收與核准後再依差異合併；正式 Gate 7 啟動待核准，Route B 排程照舊。[Q1 交付期限](ROADMAP_6M_ENGINEERING.md#q1-launch)

**隔離交付 `248acb7df` 部分通過。** Codex 獨立重跑 179 項全過，包含兩個首撮反例及 Paper 每日服務函式的雙腿帳本演練。新增原件核對測試失敗。原始行情仍為 10 元、雜湊一致時，讀回仍接受清單改為 1 元。現有每日命令尚未傳入雙腿參數，兩市各自的整股與零股真實盤中原件尚未完成端到端驗收。

**隔離交付 `7cd8f55c1` 部分通過。** 獨立重跑 22 檔，294 通過、3 跳過。前輪四個缺陷均通過等價驗收，原版 4 通過、1 失敗，失敗處為錯股正確擋下後仍索引成功帳本。新增首撮驗收兩案均失敗，10:05 行情快照被視為首撮，開盤瞬間零量被視為官方無成交。四天期隔離演練可接受，Gate 5 維持 `inconclusive`。依留存雙市年曆、每日一批且無缺件推算，H20 要在 3/15 或 3/31 完成 20 批，理論最晚起跑日分別為 1/6、1/22。

**隔離交付 `6aaac009f` 部分通過。** 原回歸獨立重跑 287 通過、3 跳過。新增驗收 1 通過、4 失敗，分別為 Paper 接受錯股證據、零股對帳接受整股證據、Gate 7 歷史摘要計入未來成熟結果，以及 TPEx 解析漏掉 2026/6/19 休市。185 筆清冊已對平，135 筆缺首撮證據、9 筆缺處置證據、41 筆僅為資金不足估算，已確認成交 0 筆。

**排程近況。** G6 已啟用，G9／Bank 停用。12/24 盤前和晚間實際結果待自然收據。[排程紀錄](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md#2026-12-23-晚間自然排程覆核)

**2026-12-16 Evidence／Paper 查核交接**。12/16 自然 Evidence 的 1104 綁定與下游讀回通過，外層因 Quick 臨時休市公告查詢逾時而失敗；後續隔離重驗外層 exit 0、仍 degraded。月營收跨快照數值、Q3 原件、產業成份及 Paper 身分仍有各自未驗項；最新狀態須再查同次收據。原件位置與續查範圍見 [Evidence／Paper 來源查核與接續](../06_qa/EVIDENCE_SOURCE_RECOVERY_HANDOFF_20261216.md)。

| 日期 | 主題 | 摘要 | 證據／收據 |
|---|---|---|---|
| 2026-12-15 | ML 資料風險與 P0 進度 | 歷史法人包以 T+1 推算可得日，尚未證明當時版本一致；原實驗保留為探索、不授 PIT／晉升。暖機版 Colab 40 次擬合讀回完成，P0／Gate 7 未結束。 | [ML_P0_WORKING_EVIDENCE_20261215.md](../06_qa/ML_P0_WORKING_EVIDENCE_20261215.md) |
| 2026-12-14 | ML 多持有期 / V27 / Colab 增量 | 8 持有期 108 次擬合長期跨段不穩；V27 24 欄 LightGBM 排序均高但前十毛超額未穩勝，保留為前瞻候選；Colab 增量試行驗證單特徵 Ridge 跨 VM 續跑。 | [COLAB_HORIZONS](../06_qa/COLAB_HORIZONS_20261214.md) · [COLAB_V27_TREES](../06_qa/COLAB_V27_TREES_20261214.md) · [COLAB_INCREMENTAL_IO](../06_qa/COLAB_INCREMENTAL_IO_20261214.md) · [ML_ARENA_INVENTORY](../06_qa/ML_ARENA_INVENTORY_20261214.md) |
| 2026-12-14 | 個股研究接線修復與非 PIT 補齊 | 修復 `fundamental_current_observations` 依 `kind` 分查、月營收近 12 月拼接與估值接線；單批寫入非 PIT／`degraded` 季報、估值、法人與 TDCC（正式 PIT 與 12/03 信用政策不變）。 | [STOCK_RESEARCH_DATA_WIRING_AND_BACKFILL_20261214.md](../06_qa/STOCK_RESEARCH_DATA_WIRING_AND_BACKFILL_20261214.md) |
| 2026-12-14 | Evidence／Paper 隔離回放與缺價結案 | Quick TDCC 子程序改用 UTF-8；Paper 過窗缺價以唯讀證據追加無成交終態，寫帳後綁定失敗保留原帳務並追加結案（`formal_credit=false`）。 | [排程稽核 Runbook](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md#2026-12-14-evidence-與-paper) |
| 2026-12-09 ～ 12-11 | Gate 2 自然乾跑與 Gate 3 P0 拍板 | 12/09 台北 Evidence 達 11/16 以來首個交易日自然 `exit 0`（`degraded`），12/10 連二日 `exit 0`；三週歷史覆盤均 `coverage_only`。Owner 拍板六類 P0 來源方向。 | [Gate 2 週簽核](../06_qa/GATE2_WEEKLY_SIGNOFF_AND_RISK_PROMPT_20261209.md) · [Gate 3 P0 清冊](../06_qa/GATE3_P0_SOURCE_STATUS_LEDGER_20261209.md) |
| 2026-12-08 | 富邦即時看盤（開發分支） | 新增即時看盤工作區，支援五組純自選（每組最多 50 檔）、台美大盤對比、五檔與離線分鐘圖；固定 EXE、盤中真實負載仍待驗。 | [BALDR_FUBON_REALTIME_WATCH_20261208.md](../06_qa/BALDR_FUBON_REALTIME_WATCH_20261208.md) |

> 2026-11-13 ～ 2026-12-08 之逐日細節（B07 8183、Windows 排程清冊、UI 三批複核、11 月資料補齊、ML Arena ODL 等）完整保留於[封存原件](../09_archive/doc_cleanup_20261220/originals/PROJECT_SNAPSHOT.md)。

## 四大領域現況摘要

| 領域 | 狀態摘要 | 權威／索引入口 |
|---|---|---|
| 產品 Gate 0–3 與操作閉環 | 主線為 **Gate 2**（每日 Evidence 與跨週真實 Owner 覆盤）；Gate 3 六類來源研究用途已裁決，正式資格待審。尚未通過正式產品 Gate 驗收。 | [Product Roadmap](PRODUCT_ROADMAP_POST_REFACTOR.md) · [Gate 2–7 缺口核對](../06_qa/GATE_2_TO_7_STATUS_AUDIT_20261208.md) |
| MOPS 月營收、季報 PIT 與 P0 品質 | 2330/2026-Q2 季報與月營收 degraded keys 仍有未升格／缺公告列；正式 PIT 表不得混用非 PIT 回補資料。 | [資料品質盤點](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md) · [2330 Q2 QA](../06_qa/BALDR_2330_Q2_CURRENT_SNAPSHOT_20261115.md) · [月營收缺口](../06_qa/BALDR_MONTHLY_REVENUE_STATEMENT_GAPS_20261108.md) |
| UI/UX 與視覺化（PySide6） | 19 頁地圖（含即時看盤）與靜態掃描債務已於 2026-12-20 核對；`realtime_market_view.py` 尚待補拍基準截圖；部分大型 View 仍含寫死 hex 與英文 `Ok`/`Cancel`。 | [UI 頁面地圖](../ui_audit/UI_AUDIT_MANIFEST.md) · [設計系統與債務](../01_architecture/ui_design_system_midnight_analyst.md) · [UX QA 索引](../06_qa/PRODUCT_UX_QA_INDEX.md) |
| L2 產業題材與 V2 交付基線 | 固定試用包 02–13 與 143 存於 `output/trial/`（見下節）；V2 候選階段性收尾收據已存檔，不等同完整真人或金融資格驗收。 | [V2 Closeout](../06_qa/BALDR_V2_RELEASE_CLOSEOUT_20261021.md) · [題材日常 QA](../06_qa/BALDR_THEME_DAILY_QA_20261018.md) |

---

## 現在有哪些入口

- **日常操作與研究主程式**：`ui_qt/main.py`（操作指南見 [QUICK_START.md](../07_guides/QUICK_START.md)、[APPLICATION_MANUAL.md](../07_guides/APPLICATION_MANUAL.md)、[FIRST_INSTALL_PROMPT.md](../07_guides/FIRST_INSTALL_PROMPT.md)、[TRIAL_VERSION_GUIDE.md](../07_guides/TRIAL_VERSION_GUIDE.md)）。
- **固定試用包與每日研究包（存於 `BaldrStorage/repo-output` junction，供具名範圍重現與比對）**：
  - **每日研究與首次設定全新包出口（143）**：[Launch-Baldr.cmd](../../output/trial/Baldr-Daily-Research-143/Launch-Baldr.cmd)（僅接受全新包本機首次設定出口；已用 state、跨機、私人帳與其他 DPI 不外推）。驗證收據見 [BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment143-setup-work-scheduling)（含 [increment138](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment138-first-trial-setup)、[increment139](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment139-quanta-monthly-sales)、[increment140](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment140-archive-byte-reuse)、[increment141](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment141-full-trial-exe)）。
  - **題材研究歷史試用包（02–13）**：
    - 研究13（預設推薦研究包）：[Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-13/Launch-Baldr.cmd)、[TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-13/TRIAL_GUIDE.md)、[KNOWN_ISSUES.md](../../output/trial/Baldr-Theme-Research-13/KNOWN_ISSUES.md)
    - 研究12：[Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-12/Launch-Baldr.cmd)、[TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-12/TRIAL_GUIDE.md)、[KNOWN_ISSUES.md](../../output/trial/Baldr-Theme-Research-12/KNOWN_ISSUES.md)
    - 研究11：[Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-11/Launch-Baldr.cmd)、[TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-11/TRIAL_GUIDE.md)、[KNOWN_ISSUES.md](../../output/trial/Baldr-Theme-Research-11/KNOWN_ISSUES.md)
    - 研究10：[Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-10/Launch-Baldr.cmd)、[TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-10/TRIAL_GUIDE.md)、[KNOWN_ISSUES.md](../../output/trial/Baldr-Theme-Research-10/KNOWN_ISSUES.md)
    - 研究09：[Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-09/Launch-Baldr.cmd)、[TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-09/TRIAL_GUIDE.md)、[KNOWN_ISSUES.md](../../output/trial/Baldr-Theme-Research-09/KNOWN_ISSUES.md)
    - 研究08：[Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-08/Launch-Baldr.cmd)、[TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-08/TRIAL_GUIDE.md)、[KNOWN_ISSUES.md](../../output/trial/Baldr-Theme-Research-08/KNOWN_ISSUES.md)
    - 研究07／05／03／02：[07 TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-07/TRIAL_GUIDE.md)、[05 Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-05/Launch-Baldr.cmd)、[05 TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-05/TRIAL_GUIDE.md)、[03 TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-03/TRIAL_GUIDE.md)、[02 Launch-Baldr.cmd](../../output/trial/Baldr-Theme-Research-02/Launch-Baldr.cmd)、[02 TRIAL_GUIDE.md](../../output/trial/Baldr-Theme-Research-02/TRIAL_GUIDE.md)
    - 試用包 QA 總表見 [BALDR_THEME_DAILY_QA_20261018.md](../06_qa/BALDR_THEME_DAILY_QA_20261018.md)。
- **使用流程已有成果與限制對照**：

| 使用流程 | 已有成果 | 下一個出口／尚有限制 |
|---|---|---|
| 市場與個股 | 市場狀態、四股價格／技術；三公司五列半年比較，2382 新增同表月營收與增減率 | 正式 `daily_prices` 唯讀讀回截至 2026-11-10（5,388,277 列、2,218 檔）；UI／1,951 檔研究樣本有各自資料日，不代表整表最新；1,918 列四個 OHLC 全空，其中 979 列有成交量。至 11/09 的 1,916 鍵候選來源聯集仍全無正 OHLC；11/10 新增 1538（8 股成交但官方列 OHLC `--`）及 2314（零成交，TWSE 公告自當日起暫停交易）兩鍵，均沒有可安全回填四價；新日鍵尚未納入歷史 crosswalk。歷史 253 鍵成交量全為 0，分屬九個週六；TWSE／TPEx 當日官方原件與收據 18/18 雜湊相符，確認九日均為有效市場日期，來源原件於 2026-09-23 回補、非當時 PIT，故這些列屬零成交／無價格觀測，不能刪列或補造 OHLC；正式來源接受與品質狀態尚待閉合。其中兩個正成交量樣本可精確對應盤後零股成交，不能把零股價灌入一般盤 OHLC。另以同日期／代碼精確鍵交叉核對 `technical_indicators`，歷史 1,916 個鍵皆有對應列，但完整四價為 0，不能作回填來源。現階段安全補價數為 0；其餘來源口徑與資料資格依逐鍵證據判定，不以候選快照代替歷史 PIT。詳[2026-11-10 OHLC 與市場指數來源讀回](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-10-ohlc-market-index-source-readback)及[零股時段分流樣本](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-09-零股時段分流樣本)。月營收 719 個舊版 `degraded` keys 中已有 35 個 observed 替代 keys（含最新 2 筆 3712 更正版），另 684 個無 observed 替代列；`2330/2026-Q2` 有 166 筆 T57 PDF-bound 正式項目，另 Round6 已寫入 57,420 筆跨 936 個官方核對鍵項目；T164 current-observations 本期共 333 筆，其中新增 172 列仍為 basis 未驗證、aggregate feature eligibility=false；2330 剩餘 6 個候選列未升格。詳[Round6 季報 PDF 回填 QA](../06_qa/BALDR_ROUND6_QUARTERLY_STATEMENT_BACKFILL_20261115.md)。 |
| 價格選股與收藏 | 宣告 1,989／處理 1,951／排除 38，可設條件、同源個股、2–5 股比較、收藏及重開 | 5 筆 `UNKNOWN`；公司名錄用途與來源 clock 未接受，不稱正式真 N 或歷史 PIT |
| 清單、持倉與情境 | 持倉在四卡下方，唯一精確代號／名稱互補，回個股可重載；初次情境有隔離證據 | 私人帳／真人及真策略 Paper 同日原件仍待，不以手動成本造 NAV |
| 回測、保存與比較 | 原單股規則、結果、返回及新程序重開；2–5 個同股同窗保存策略可看逐日意圖，附三筆示範 | 研究樣本不等於策略有效（[原推薦結果與保存策略的判讀](../07_guides/TRIAL_VERSION_GUIDE.md#原推薦結果與保存策略的判讀)）。SOP／Baseline FAIL、Walk-forward、成本／來源權威、PIT 及完整雙策略績效未開 |
| 推薦結果追蹤 | outcome row coverage 已補 H5／H10／H20；仍待可追溯的取價原因及 P12 歷史時序／修訂限制 | 286 個事件中，原缺件 215 個事件已於 2026-11-09 各追加 H5／H10／H20 1 列，正式 Evidence DB 現有 929 列 outcome（原 284＋新增 645）；新增列全為 `ready`／`degraded`，公司行動與交易限制警告均保留，18 列另缺產業基準，不能作正式 ML 標籤。215 個事件的 H60 尚未追加；截至 2026-11-10 正式行情截點，唯讀 dry-run 有 63 列成熟可計算（全 degraded）、152 列仍未成熟、0 列缺價，另 5 列缺產業 benchmark。來源警告全保留，不代表標籤接受或 ML 資格。11/06 原四類候選來源在 19 個 Forward 窗口 0 個候選命中；另次 TWSE 處置／注意補抓在 5/19 窗口找到 14 筆候選列，但 38 個警告仍全開。已存 71 個事件的 H60 有 28 列因缺 2027 官方年曆而維持 calendar-unknown。TWSE OpenAPI 沒有文件化日期參數；UI 日期查詢候選只在 TWSE 窄窗口做 bounded 擷取，來源完整性與歷史可得時間未知；TPEx 11395／11396 當前快照比對 0/19 窗口，不能關閉警告。詳[11/09 H5/H10/H20 append 收據](../../.codex_task/tasks/nonml/root/recommendation_outcome_append_645_receipt_20261109.json)、[TPEx Open Data 當前快照](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-tpex-current-snapshot-window-crosscheck)、[H60 最新唯讀成熟度重算](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-10-h60-成熟度重算資料截點-2026-11-10)、[官方市場事件候選補抓](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-official-market-event-candidate-capture)與[TWSE 處置／注意候選補抓](../06_qa/BALDR_DATA_QUALITY_INVENTORY_20261025.md#2026-11-06-twse-disposition-attention-candidate-capture)。 |
| 首次設定與搬移 | 143 固定 EXE／自有 runtime 及具名名錄；本機新位置完成驗證，啟動器正反 SHA 已核 | 只接受全新包本機出口；已用 state、跨機、私人帳與其他 DPI 未驗 |

---

## 目前工程狀態與限制

- **後端優化（2026-12-08）**：B03 狀態 reader 收斂與 B04-A TPEx 逐列讀回優化的本輪切片已完成。Quick `run_id=20261207-25664` 同次來源 bundle 已捕獲；TPEx 發布 858 列、4.127 秒，Quick 終態為 `passed_with_warnings`，唯一警告是 `tdcc_current_ownership_child_not_captured`。Bundle 的 `natural_success`、formal、PIT、training eligibility 仍為 false，因此此證據只支持 publisher 執行耗時，不代表來源接受。B04-B 已實作 CSV 日期快讀、固定日期解析快取與逐股增量失配守衛；最終版本三組隔離對照中位數為 280.517→219.418 秒，輸出 hash 一致，讀取約增加 2.51 GB；有限同版整合已通過。整個後端優化計畫尚未完成。詳見[後端優化計畫](../01_architecture/BACKEND_OPTIMIZATION_PLAN.md)、[B04-B QA](../06_qa/B04B_TECHNICAL_INCREMENTAL_20261207.md)與[B09 後續讀回](../06_qa/B09_BACKEND_INTEGRATION_20261205.md)。
- **後端待收斂項目（2026-12-08）**：B02 個股報告的標準持倉 provider 改用同次持倉與總投入投影，固定隔離樣本的中位數改善約 15%–16%，完整 Main 未驗。[B02 QA](../06_qa/B02_STOCK_REPORT_DIAGNOSTIC_20261207.md)。B05 固定千檔母體的現版篩選診斷 p95 約 329.877 ms，高於 300 ms；後續純 Python 候選在實際程式的 warm 篩選 p95 為 313.199 ms，收益有限且未穩定達標，已撤回。原生候選仍待安全與可攜打包驗證。[診斷與限制](../06_qa/B05_TECHNICAL_UNIVERSE_20261207.md)。B08 的 next-open 撮合逐列讀取已優化；三個新程序兩股隔離回測中位數改善約 31%–38%，成交與報告摘要相同，相關回歸 146 passed，含實際回測結果保存重開；完整 Main、固定 EXE 與正式績效未驗。[B08 QA](../06_qa/B08_MA_BACKTEST_DATE_ALIAS_20261207.md)。B06 歷史 replay 的逐股切分已優化並通過定向與隔離技術指標→保存串接測試，合成資料三組對照中位數改善約 42%–44%，自然推薦與正式來源未驗。[B06 QA](../06_qa/B06_REPLAY_DATA_PREPARATION_20261207.md)。12/07 Evidence 綁定已通過的推薦，但 health source 身分未核實、transition 規則政策來源狀態無效，Evidence 終態 failed。12/08 08:00 的自然 Rule source 仍沿舊版執行，唯一缺口為 `8183`，因此 blocked。Owner 已選擇只移除該股並採用 1,931 檔；新版本已建立並核對，自 12/09 生效，舊版保留。Rule 日曆判斷與來源證據已改為同次離線觀測，合成資料的新版 Rule producer／consumer 串接通過。[B07 版本 QA](../06_qa/B07_OWNER_UNIVERSE_8183_20261208.md)。12/09 08:00 台北的候選 Rule source 已產出 1,931 檔 bundle。當日晚間 Evidence 乾跑走完，整體仍為 `degraded`。[12/09 Rule source 收據](../06_qa/B07_OWNER_UNIVERSE_8183_20261208.md#1208-quick-與-1209-盤前自然讀回) · [12/09 Evidence 收據](../06_qa/GATE2_WEEKLY_SIGNOFF_AND_RISK_PROMPT_20261209.md#dec09-natural-evidence-receipt) · [後端計畫](../01_architecture/BACKEND_OPTIMIZATION_PLAN.md#b07paperformal-與-evidence-的讀寫界線)
- **Evidence 晚間讀回（2026-12-08 台北）**：同日推薦 `passed`，Evidence wrapper `failed`／exit 2；Paper health refresh 已通過、health source 為 `degraded`，transition 仍因舊版 Rule source blocked。六筆隔離 Paper 列的穩定進場身分仍未證實；子 pipeline exit 0 但業務狀態 `degraded`，有 `risk_prompt_not_ready`。當時 12/09 生效的新母體尚待自然來源與 Evidence 收據。詳見 [B07 晚間讀回](../06_qa/B07_OWNER_UNIVERSE_8183_20261208.md#2026-12-08-晚間-evidence-唯讀核對)與 [Gate 2–7 缺口核對](../06_qa/GATE_2_TO_7_STATUS_AUDIT_20261208.md)。
- **環境與驗證基準**：Windows + `.venv\Scripts\python.exe`；變更後須依範圍執行定向 `pytest`、相關 `mypy` 與 `scripts/document_control.py` 檢查（共同硬規則見 [shared_context.md](../agents/shared_context.md)，多代理交接紀錄見 [handoff_log.md](../agents/shared_state/handoff_log.md)）。
- **資料庫與雙軌邊界**：
  - 正式資料根目錄預設為 `F:/Min/Python/Project/FA_Data`（`TWStockConfig`）。
  - 本次工作系列唯一獲 Owner 授權寫入正式庫之項目為 QA 收據具名記錄的 Equal Weight benchmark 六筆 append 與單列具名修補；**未授權全量自動回補或正式排程背景寫入**。

<a id="current-gate-worklist"></a>

**本輪只完成首撮原件到 Paper 帳本的流程。** 讀回時從原件重算首撮並拒絕不符清單，將整股＋零股接入現有 Paper 每日命令，用 TWSE／TPEx 真實盤中原件驗到隔離帳本對平。Gemini 分批提交並重跑 Codex 新增測試後交回驗收。185 筆歷史原件與分類保留，正式切換與合併暫緩，Route B 排程維持原狀。[Q1 交付期限](ROADMAP_6M_ENGINEERING.md#q1-launch)

| ID | Gate | 階段 | 下一棒 | 狀態 | 工作項目 | 卡點 | 下一步 | 證據 |
|---|---:|---|---|---|---|---|---|---|
| `gate2-runbook-evidence` | 2 | `now` | `codex` | `in_progress` | 每日 Evidence 與每週 Owner 覆盤 | 12/23 Evidence 子流程 exit 0，外層因過期設定造成 Rule 來源阻擋。歷史三週僅 coverage_only。 | 以 12/24 新設定核對自然收據。累積 3 個合格操作日、3 次真實週覆盤及綁定操作日的復原演練。 | [週簽核與自然日收據](../06_qa/GATE2_WEEKLY_SIGNOFF_AND_RISK_PROMPT_20261209.md) |
| `gate3-p0-source-review` | 3 | `handoff` | `codex` | `open` | 逐來源定義可用範圍與資料缺口 | 優先核 Paper 與四天期需要的行情、限制、公司行動及雙市年曆。 | 從留存原件重算首撮價量與狀態，拒絕原件與清單不一致的資料。兩市整股與零股的真實盤中重驗待補。 | [Gate 3 P0 來源狀態清冊](../06_qa/GATE3_P0_SOURCE_STATUS_LEDGER_20261209.md) |
| `gate3-forward-observation` | 3 | `waiting` | `external` | `waiting` | Gate 3 候選來源 Shadow／Forward 觀察 | 逐來源合格觀察日及正式使用資格待核。 | 累積並核對自然交易日（現行觀察目標至少 15 日），再逐來源作具名的接受、限制、拒絕或延後決議。 | [候選觀察與操作日證據](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md) |
| `gate4-paper-policy-evidence` | 4 | `now` | `codex` | `in_progress` | 共用 Paper／Policy 與 Equal Weight 對照 | 整股＋零股已通過每日服務函式的隔離帳本對平、回滾及防重複入帳。每日命令接線與真實盤中原件驗收待補。歷史 185 筆已確認成交 0 筆。 | 用現有每日命令讀取兩市合格首撮原件，驗證雙腿撮合，對平隔離帳本的成交、持倉、現金、費稅、損益及 NAV。 | [Gate 4 工程規格](ROADMAP_6M_ENGINEERING.md#8-gate-4portfolio-coach-v1) · [Paper 現況查核](../06_qa/GATE_2_TO_7_STATUS_AUDIT_20261208.md) |
| `gate4-full-portfolio-coach` | 4 | `optional` | `codex` | `open` | 手動持倉 Portfolio Coach | 屬可選範圍，以具名手動持倉與風險設定為輸入。 | 有實際持倉使用需求且共用證據齊備時，以可成交的 target／current／gap 驗收完整 Coach。 | [Gate 4 工程規格](ROADMAP_6M_ENGINEERING.md#8-gate-4portfolio-coach-v1) |
| `gate5-frozen-rule-baseline` | 5 | `now` | `codex` | `in_progress` | 凍結產品規則對照與第一批訊號去留 | Scheduled Rule T-1 為優先產品候選。現有決策包欠缺可比費後績效，維持 inconclusive。 | 12/31 前首次審查，齊件即提前。按共同池與每組 10 萬元比較可執行等權，另列理論等權，供 Owner 裁決。 | [五組進場清冊](../06_qa/GATE7_W06_PAPER_EW_READBACK.md) |
| `gate6-position-thesis-evidence` | 6 | `waiting` | `codex` | `waiting` | 部位身分、進場論點、失效與出場追溯 | 隔離分支已接入交易限制。舊部位進場身分缺件。 | 用新 Paper 成交串接進場理由、失效條件、狀態和退出結果。舊列保留降級。 | [Gate 6 工程規格](ROADMAP_6M_ENGINEERING.md#10-gate-6position-health-exit-engine-v1) · [隔離 Paper 查核](../06_qa/GATE_2_TO_7_STATUS_AUDIT_20261208.md) |
| `gate7-shadow-qualification` | 7 | `now` | `codex` | `in_progress` | 正式 Shadow 取證資格 | 正式觀察 0/20 日，H5、H10、H20、H60 各 0/20。12/28 H20 研究試跑另有隔離 XML 預覽待核准，尚未註冊。 | 歷史摘要時間截點已修，H5／H10／H20／H60 每日 CLI 隔離演練可接受。正式時鐘待原前置與核准，H60 可延續至首發後。 | [Gate 7 工程入口](../06_qa/GATE_7_ML_SHADOW_ENGINEERING.md) · [候選交付覆核](../07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md#2026-12-22-gate-7-候選交付覆核) |
| `arena-horizon-comparison-rerun` | 5 | `later` | `codex` | `open` | 競技場 H180／H360 等中長線規則重驗 | 原結果按未來標籤篩候選，等權基準與成本亦待更正。短長線選股與盤勢分流保留為研究構想。 | Gate 2 取證資源有餘裕且截點名單、報酬與費用來源可驗後，先做隔離最小測試，再按新版本重驗短長線規則與固定對照。 | [H180／H360 稽核與重驗條件](../06_qa/ML_ARENA_MULTI_HORIZON_H180_H360_STUDY_20261207.md#horizon-evidence-correction) |
| `arena-e17-midcap-scout` | 5 | `later` | `codex` | `waiting` | E17 中型池探路及後續研究構想 | 先驗 A0 累積 5–10 個自然日的運作證據。E15、既有 H5 價量樹及台美風險自動縮倉維持既有研究裁決。 | 有研究需求時沿 E17 規格建 ranks 151–300 的單獨比較。免費籌碼及 E14 產業上限接續原研究順序。 | [H5 退役與 E17 規劃](../06_qa/ML_ARENA_H5_RETIREMENT_AND_E17_SCOUT_PLAN_20261130.md) · [競技場已結案研究](../02_features/ML_ARENA_SUMMARY_AND_A0_DASHBOARD_SPEC.md) |
| `q2-2330-semantic-map` | 3 | `later` | `unknown` | `open` | `2330/2026-Q2` 季報候選對帳與資格 | 2026-11-10 稽核已否定脫離 projection 的舊 `candidate_disposition_table_172.json`；本次重核確認 Round2 direct 137 列的 row hash／數值與最新 T164 candidate 及 projection-rebuilt crosswalk 172/172 對齊，且 137 列全包含於 rebuilt direct 集合。這 137 列、一列依官方 T57 PDF 第 5 頁裁決符號的 7050、七列附註十九資本公積項目，以及 12 列主表／現金流合計與代碼映射、2 列報表代碼別名、1 列英文 PDF 直接毛利及 6 列現金流小計／重複項映射，均已以 PDF-bound source versions 寫入正式季報表，available_date=2026-08-15；另 6 列（4 個零值／破折號候選及 2 個股數備忘）仍未升格。T164 同期 HTTP body、其他 6 列語義與完整來源鏈仍未完成；不得把 T57 PDF 版正式列宣稱為同期 T164 payload。 | 只針對剩餘 6 列逐項重建官方 PDF row semantics／basis 與來源版本；保留 T164 同期 response 未取得的界線。若要供 ML arena 消費，再另行生成並驗證特徵候選包；不沿用固定舊包。 | [2330／2026-Q2 季報資料 QA](../06_qa/BALDR_2330_Q2_CURRENT_SNAPSHOT_20261115.md) |
| `monthly-revenue-3712-selector` | 3 | `later` | `unknown` | `open` | 月營收 `3712` selector 與剩餘公告事件缺口 | `3712/2026-01..02` 更正詳頁已有兩筆 `observed` 新版本（2026-11-10 起可得），原 static snapshot 兩列仍為 `degraded`；719 個舊版 degraded keys 中 684 個尚無 observed 替代列，35 個已具 observed 替代版本。 | 繼續研究 selector 與剩餘缺公告事件；不把新版本公告時鐘借給舊 snapshot，revision 只對應精確 source version；負責人未在 Snapshot 明定，保持待確認。 | [2026-11-09 月營收精確鍵對照與 3712 更正回填](../06_qa/BALDR_MONTHLY_REVENUE_STATEMENT_GAPS_20261108.md#2026-11-09-所有-degraded-key-對照本機-f22-harvest) |

<a id="gate-evidence-assessment"></a>

**逐項證據評估（供 Dashboard 顯示）**：本表只記錄已有明確範圍與證據的評估。未列出的 Gate Exit Criteria、成熟度條件或版本 closeout 一律顯示 `unknown`；不得由相鄰 Gate、相關 QA 或路線圖存在推定通過。條件文字須與其權威 Roadmap 完全相符，來源文字變更後原評估不再匹配。

| Claim ID | 類型 | 範圍 | 權威條件（原文） | 狀態 | 評估日期 | 範圍／判讀 | 證據 |
|---|---|---|---|---|---|---|---|
| `gate2-opday-capture` | `gate-evidence` | `2` |  | `proven` | `2026-11-04` | 已核對 2026-10-30、11-02、11-04 三個操作日事件；只證明工程 capture 與數量門檻，不給正式 evidence credit。 | [2026-11-04 Gate 2 工程證據與剩餘界線](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md#2026-11-04-gate-2-操作日工程證據與剩餘界線) |
| `gate2-history-coverage` | `gate-evidence` | `2` |  | `proven` | `2026-11-04` | 三個歷史週期有 Owner `coverage_only` 覆盤；尚未形成跨週真實 Owner 節奏，不可視為 Gate 2 完成。 | [Gate 2 每週 Owner 覆盤流程](../06_qa/BALDR_GATE2_WEEKLY_OWNER_REVIEW_WORKFLOW_20261026.md) |
| `gate2-natural-dry-run-dec09` | `gate-evidence` | `2` |  | `proven` | `2026-12-09` | 當日自然乾跑 `exit 0`／`degraded`，證明單日可執行。 | [12/09 自然乾跑讀回](../06_qa/GATE2_WEEKLY_SIGNOFF_AND_RISK_PROMPT_20261209.md#dec09-natural-evidence-receipt) |
| `gate2-operating-loop` | `gate-criterion` | `2` | Evidence loop 可在無 UI 手動補資料下重複運行並接受人工 review。 | `unmet` | `2026-12-09` | 12/09 乾跑已完成，仍缺重複操作日的合格收據、具名逐日覆核與 recovery day binding。 | [Gate 2 週簽核與自然乾跑](../06_qa/GATE2_WEEKLY_SIGNOFF_AND_RISK_PROMPT_20261209.md) |
| `gate2-write-mode` | `gate-criterion` | `2` | Production evidence write-mode 如獲批准，只保存 evidence；不自動交易、不套 lifecycle action。 | `unknown` | `2026-12-09` | 自然乾跑收據的 `production_scheduler_allowed=false`，條件式寫入仍待獨立批准與驗收。 | [12/09 自然乾跑讀回](../06_qa/GATE2_WEEKLY_SIGNOFF_AND_RISK_PROMPT_20261209.md#dec09-natural-evidence-receipt) · [Owner 排程核准條件](PRODUCT_ROADMAP_POST_REFACTOR.md#21-owner-decisions-and-remaining-external-dependencies) |
| `gate3-observation-implementation` | `gate-evidence` | `3` |  | `proven` | `2026-11-04` | forward observation chunk cap 與觀察可見度摘要已實作；只代表候選觀察工具，不代表資料來源接受。 | [Gate 3 觀察可見度與操作日證據](../06_qa/BALDR_GATE2_WORKING_COPY_AND_GATE3_OBSERVATION_VISIBILITY_20261026.md) |
| `gate3-source-status` | `gate-criterion` | `3` | 每個 P0 source 有可稽核狀態，不再只有「planned / ready」模糊語彙。 | `unmet` | `2026-12-09` | 六類來源已登記研究用途，逐來源版本覆蓋、觀察收據與正式 downstream 資格仍待完整查核。 | [P0 來源狀態清冊](../06_qa/GATE3_P0_SOURCE_STATUS_LEDGER_20261209.md) |
| `gate3-accepted-feature` | `gate-criterion` | `3` | Accepted Feature 才能供 formal decision layer；未接受來源維持 `research_candidate`。 | `unmet` | `2026-12-09` | 候選事件已用於隔離可信度診斷，具名正式來源的可用範圍待驗。 | [P0 來源狀態清冊](../06_qa/GATE3_P0_SOURCE_STATUS_LEDGER_20261209.md) |
| `maturity-v22-weekly-review` | `maturity-criterion` | `V2.2` | 真實 weekly periods 與人工 review。 | `unmet` | `2026-12-09` | 11/16–12/06 的三份簽核均為 `coverage_only`，action items 為 0，仍待真實跨週覆盤。 | [Gate 2 三週覆盤簽核](../06_qa/GATE2_WEEKLY_SIGNOFF_AND_RISK_PROMPT_20261209.md) |

---

## 產品與系統入口

- **UI 主入口**：`ui_qt/main.py`（PySide6 桌面應用程式）。
- **核心治理與契約入口**：
  - 產品完成度與 Gate 契約：[PRODUCT_ROADMAP_POST_REFACTOR.md](PRODUCT_ROADMAP_POST_REFACTOR.md)
  - 六個月工程路線圖：[ROADMAP_6M_ENGINEERING.md](ROADMAP_6M_ENGINEERING.md)
  - 現行系統架構與模組邊界：[system_architecture.md](../01_architecture/system_architecture.md)、[current/README.md](../01_architecture/current/README.md)
  - 月營收全範圍契約：[MONTHLY_REVENUE_FULL_SCOPE_CONTRACT.md](../03_data/MONTHLY_REVENUE_FULL_SCOPE_CONTRACT.md)
  - 操作手冊與開始使用：[APPLICATION_MANUAL.md](../07_guides/APPLICATION_MANUAL.md)、[QUICK_START.md](../07_guides/QUICK_START.md)

---

## 重要限制

- **嚴禁把工程驗證當作產品或量化驗收**：Historical replay、readiness、dry-run、shadow、Paper、合成資料或測試 `PASS`，均**不能**代替真實來源憑證、有效策略績效、真人 UAT 接受、自然交易日成熟或 production ML 資格。程式碼／EXE 可啟動也不授上述接受。
- **金融精度與防未來函數（PIT）**：金融計算維持 `Decimal`／整數 `bp`；決策當下可得性（`as_of`）、來源用途、原 Baseline `FAIL` 與各 Gate 門檻維持；**缺值、未知與 `degraded` 嚴禁補零或冒充 `0.0`**。
- **外部缺件各自隔離判定**：TPEx 年度日曆授權、TPEx 法人 API、官方文件／單位／用途、歷史 PIT、真 N、完整雙策略績效、Native／EXE 及 Paper／forward 自然成熟分別獨立判定（Owner 已裁決延後之 11 項 P0 外部來源見 [Owner 決策表](PRODUCT_ROADMAP_POST_REFACTOR.md#21-owner-decisions-and-remaining-external-dependencies)）。
- **排程與正式資料保護**：正式 `FA_Data` 的排程寫入執行紀錄仍為 `0`；Task Scheduler 中工程 capture 時間窗的存在，不等於正式 writer 已核准或啟用。未經 Owner 明確授權，禁止啟用無人值守正式寫入排程。
- **冷歸檔與 `output/` 連結邊界**：本檔保留之 `../../output/...` 試用包與任務收據連結全數登記於 `docs/03_data/COLD_ARCHIVE_REFERENCE_REGISTRY.json`，實體位於 `BaldrStorage/repo-output` NTFS junction，僅供具名重現與稽核追溯，不作為日常新增知識的存放處。\n

2026-11-20：Quick、Evidence、G6／G9／Bank 及盤前／盤後交接等 15 個啟用中的每日排程已固定台北時間；Quick 為 20:20，Evidence 為 21:15。Windows 在 Pacific 夏令時間會顯示不同本地時刻，應依含 offset 的 trigger 換算；排程註冊相符不等於自然業務成功，須核同次收據。原三個停用項及週收集未變更。
