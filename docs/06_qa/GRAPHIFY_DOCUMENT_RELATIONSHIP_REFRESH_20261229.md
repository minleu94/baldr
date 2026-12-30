# Graphify 文件關聯刷新（2026-12-29）

本輪以文件導航為範圍，更新本機 Graphify 圖譜與 Obsidian `docs` vault 的入口關聯。產品行為、金融資料、Gate、排程及程式碼均未修改。導覽入口見[文件知識圖維護指南](../00_core/DOCUMENTATION_GRAPH_GUIDE.md)。

## 範圍與來源

- 固定基線為 HEAD `041e0895369ac3cd13f90b39c8eca0d28be335d1`。
- Production Python、測試路徑與一般文件使用固定 HEAD Git blobs。只有 `DOCUMENTATION_GRAPH_GUIDE.md`、`FEATURE_DOCUMENT_MAP.json` 與 `docs/06_qa/README.md` 使用本輪明示工作樹 overlay。其他既有未提交內容未納入，也未覆寫。
- 文件快照含 1,766 份文件、1,634 個 production Python source 與 2,257 個測試檔路徑。測試只建立檔案節點，沒有抽取測試 AST 或 imports。
- Graphify 0.9.11 使用本機 API。10 月通過基線中有 789 個逐檔 SHA-256 相同的 production source 沿用 AST，845 個新增或變更 source 重抽，0 個舊 source 刪除。Markdown 標題、明示連結與 Feature Map 關係重新建立。
- 未執行 semantic extraction，未傳送內容至外部服務，未產生 HTML 或 Obsidian 匯出檔。Graphify input／output token 均為 0。

## 圖譜與驗證

本機 ignored 輸出位於 `output/qa/baldr_documentation_reorganization_20261229/`。核心檔案為 `graphify-out/graph.json`、`graphify-out/GRAPH_REPORT.md`、`graphify_input_manifest.json`、`graphify_build_summary.json` 與 `graphify_final_verification.json`。Graphify query smoke test 已指定隔離圖路徑，結果保存在同目錄 `query_smoke_refresh.txt`、`query_smoke_guide.txt` 與 `query_smoke_receipt.txt`。

| 驗證項目 | 結果 |
| --- | ---: |
| Graph 節點 | 72,661 |
| Graph 邊 | 213,768 |
| 社群 | 3,836 |
| Markdown 標題 | 17,270 |
| Feature Map features | 13 |
| Feature Map 關係列 | 1,169，預期、artifact 與 graph 完全相符 |
| Feature Map 指向快照外的路徑 | 53，保留為參照節點並列入診斷 |
| Graph dangling／缺端點 edges | 0／0 |
| verifier | `passed=true`，errors 為空 |

AST 合併後有 48,762 個 unique AST nodes，138,376 條完整端點 AST edges。另有 12,578 條 AST edges 的端點未出現在合併節點中，均保留於 `graphify_runs/ast_combined_v2/unresolved_ast_edges.json` 供診斷，沒有送進最終 Graph。舊根目錄 `graphify-out/` 和 `graphify-out/memory/` 的 metadata 前後相同。

Markdown link 掃描記錄 17,136 個 repo-local inline links，其中 12,033 個在本輪凍結輸入內解析，5,103 個目標不在凍結輸入集合。多數指向被刻意排除的 ignored output、repository root 檔案或其他快照外路徑。這個診斷代表 Graphify 本輪沒有來源內容可建目標節點，不單獨證明 repository 路徑不存在。

## Obsidian 關聯核對

使用 Obsidian 1.16.2 桌面 App 與官方 CLI 檢視 `docs` vault。Graph Guide 的 outgoing links 包含本頁，Guide 有 8 個 backlinks，其中包括本頁。QA receipt 的 outgoing link 指向 Guide，並有 2 個 backlinks，來自 Guide 與 QA README。Graphify query smoke test 也從本頁檔名節點走到 QA README 與 Guide。

Obsidian `docs` vault 目前列出 2,167 個 unresolved targets 與 192 個 orphan notes。Orphans 中有 102 個位於 `09_archive`、88 個位於 `ui_audit`，另有 `agents` 與 `Baldr_Documents.base` 各 1 個。Unresolved 清單含大量指向 repository root code／ignored output 的相對路徑，這些目標在 `docs` vault 範圍外，不能直接當作 repository 內失效連結。Obsidian vault 設定未修改。

既有 repository-wide Markdown 掃描在 1,721 份 tracked Markdown 上記錄 3,203 項，包含 2,604 個 missing-target findings、598 個 escaped/out-of-root findings 與 1 個 missing-heading finding。多數集中在歷史封存、原件快照與 output 參照。本輪沒有擴大成歷史連結遷移或封存資料修復。

## 保留界線

根目錄舊 `graphify-out/`、歷史 Graphify 輸出、Obsidian 設定與其他未提交修改均保留。未執行產品測試，因本輪只建立文件導航圖並驗證輸入、連結關係與圖譜輸出。圖譜是導覽輔助，不證明文件語意、產品行為、測試通過或 Gate 接受。
## 2026-12-30 延伸核對

### 基線與封存連結

任務啟動基線是 `9f91b0dc3dade8d2517f3004b9f421830d805219`。工作期間 HEAD 前進兩個 commit，分別為 `3983c641757d3574b07264257267a85cbc6c2368` 與 `74ff5f3f88a67f8591672134a5959edf99295889`。本輪最終 v4 Graphify snapshot 固定於 `74ff5f3f88a67f8591672134a5959edf99295889`。前次 v2 固定於 `9f91b0dc3dade8d2517f3004b9f421830d805219`，兩輪數量差異同時包含兩個 commit 與文件 overlay 變化，不宜解讀為單一修復的獨立效果。

Git 歷史確認 `df3ff73593a63ccc37100e2a7b52d6ac5d8dc53f` 將這批 QA 以 R100 改名移到 `docs/09_archive/qa_2026_06_to_10/`。本輪核對 442 個連結目的地更新，分布於 130 份封存文件。365 個目的地在 repository 內存在，56 個透過本機 `output` junction 存在，另外 21 個歷史 output 產物目前缺件。這 21 個仍保留原預期 output 路徑，沒有重建或替換內容。封存資料集文件中的 pytest-owned temporary artifact 也改成明確缺件說明，沒有假造替代檔。

新增 `docs/09_archive/qa_2026_06_to_10/README.md`，以 168 個連結導覽該資料夾的其餘 168 份 Markdown。連同索引本身共有 169 份 Markdown。`docs/09_archive/README.md` 已連到這個索引，保留 2026-11-23 的 169 份歷史封存紀錄與 2026-12-29 的 92 份 Markdown orphan 掃描日期口徑。逐位元組 `originals/` 未修改。

### Graphify v4

本輪 Graphify 0.9.11 使用本機 API，沒有 semantic extraction 或網路傳輸。隔離輸出與 verifier 收據位於 `output/qa/baldr_documentation_relationship_repair_20261230_v4/`。最終驗證為 `passed=true`，錯誤為空，resolved Markdown pairs 都已存在於 graph，dangling 與 missing endpoint edges 均為 0。Feature Map 的 1,169 列與圖譜關係相符。

| 項目 | v2，HEAD 9f91 | v4，HEAD 74ff |
| --- | ---: | ---: |
| Graph nodes | 72,677 | 72,665 |
| Graph edges | 214,317 | 214,192 |
| Communities | 3,717 | 3,708 |
| Markdown scanned | 17,317 | 17,311 |
| Markdown resolved | 12,576 | 12,595 |
| Markdown unresolved | 4,741 | 4,716 |
| 文件輸入筆數 | 5,662 | 5,663 |

v4 verifier 同時確認 1,634 個 production Python AST、2,259 個 test file-only nodes、13 個 Feature Map features、1,169 個 Feature Map 關係列，以及 root `graphify-out/` 與 memory metadata 均未改變。Graphify query `RECLAIM_MANIFEST_20261022` 找到 18 個相鄰節點，包含現行 Track C README、封存回收 QA、manifest 與保留政策，輸出保存於 `query_smoke_track_c_final.txt`。Verifier 記錄一份非本輪 overlay 的 `docs/07_guides/BALDR_SCHEDULED_AUDIT_RUNBOOK.md` 有既存工作樹差異。該文件內容未納入快照，critical entry documents 沒有 drift。

2026-10-15 收據中的 1,595 份頁面、0 broken links 與 2,158 個圖譜輸入外目標採用不同快照與檢查方式，不與本輪 unresolved count 當成同一指標。

### Obsidian 關聯

使用 Obsidian 1.16.2 桌面 App 與官方 CLI 檢查 `docs` vault。桌面檢視確認最新版 Graph Guide 已出現，反向連結面板顯示 9 個來源，包含本頁 QA 收據。CLI 顯示 Graph Guide 有 10 個 outgoing links，QA README 有 60 個 backlinks，容量 QA 有 1 個 backlink，封存索引有 1 個 backlink，Track C README 有 1 個 backlink，`Baldr_Documents.base` 有 1 個 backlink。

目前有 89 個 orphan entries，其中 88 個是 `ui_audit` 截圖 PNG，另 1 個是既有 `agents/shared_state/active_task.yaml`。目前 `09_archive` 沒有 orphan note。共有 2,094 個 unresolved targets，與 v2 的清單逐項相同。清單包含指向 repository root code 與 output 的 vault 外參照，不能直接視為 repository 內失效文件連結。Obsidian 的 `.obsidian` 設定沒有改動。

### 文件檢查與保留界線

對本輪主要文件入口與索引的 `document_control check` 通過，錯誤為空。完整 139 個明列 overlay 路徑的檢查回報 56 項，全數是歷史封存文件指向 repository 外 `../../../output/...` 的越界參照，沒有其他錯誤。這些 output artifacts 位於 vault 與 repository link checker 根目錄之外，故保留歷史引用並列為限制。

另恢復 Graph Guide 歷史章節錨點 `本輪文件整理的圖譜入口`，使 2026-10-15 QA 的既存 fragment link 仍能定位。最終 `git diff --check` 退出碼為 0，沒有輸出。85 份文件的換行格式已依 Git 預期恢復並再次檢查，詳細清單在本輪隔離收據 `line_ending_normalization_receipt.json`。`tests/test_document_control.py` 未執行成功，因專案 `.venv` 與 Graphify pinned Python 都沒有 pytest，受控 runner 只使用專案 `.venv`。沒有安裝依賴，也沒有執行產品測試。既有未提交程式與文件內容均保持，`docs/06_qa/track_c/README.md` 的既存修正作為明列 overlay 保留。
