# 文件知識圖與維護入口

Graphify 是導航輔助；文件內容正確性、原驗收與 Scoped SSOT 不由圖譜成功決定。

目前文件導航以 [文檔索引](DOCUMENTATION_INDEX.md) 與各專區 README 為準；[2026-10-06 全文件目錄快照](../09_archive/DOCUMENTATION_CATALOG_20261006_HISTORY.md) 僅供追溯。圖譜用於跨文件／程式結構關係，來源事實仍應回讀原頁／原 code，不能把推論 edge 當完成證據。

## 最新文件關聯圖（2026-12-30）

本次依 Git 歷史中確認的 `R100` 改名關係，將 129 份封存 QA 中 421 條指向可取得目標的連結重定位。另有 21 條已缺失 output 產物的參照，也將相對路徑移回原預期 output 位置。合計更新 442 條連結，涉及 130 份封存文件，缺失產物未重建。pytest temporary artifact 亦標示為缺件，未用其他文件取代其內容。

任務啟動基線是 `9f91b0dc3dade8d2517f3004b9f421830d805219`。工作期間 HEAD 前進兩個 commit，最終 v4 Graphify snapshot 固定於最新 HEAD `74ff5f3f88a67f8591672134a5959edf99295889`，新圖與建圖收據存於 ignored `output/qa/baldr_documentation_relationship_repair_20261230_v4/`。圖為 `graphify-out/graph.json`，報告為 `graphify-out/GRAPH_REPORT.md`，固定輸入、build summary 與 verifier 分別記錄在同一輸出目錄。固定 HEAD 內容、本輪明列的文件 overlay 以外的 dirty 文件內容均排除。

舊收據所列 5,103 條「未於固定輸入中表示」不等於 5,103 條壞連結。另一份 2026-10-15 文件清晰度收據的 1,595 份文件、zero broken links 與 2,158 個圖譜外目標來自不同固定輸入與檢查方法，不直接比較為同一口徑。新圖仍是導覽用的本機 AST、Markdown 明示連結與 Feature Map 圖，沒有 semantic extraction 或外部傳輸。

完整圖譜計數、Markdown 連結診斷、Obsidian 最終計數與保留範圍見 [12-30 更新收據](../06_qa/GRAPHIFY_DOCUMENT_RELATIONSHIP_REFRESH_20261229.md)。

<a id="本輪文件整理的圖譜入口"></a>
## 前次文件關聯圖（2026-12-29）

本輪更新與範圍見[Graphify 文件關聯刷新收據（2026-12-29）](../06_qa/GRAPHIFY_DOCUMENT_RELATIONSHIP_REFRESH_20261229.md)。新版圖譜位於 ignored 本機輸出 `output/qa/baldr_documentation_reorganization_20261229/graphify-out/graph.json`，報告在同目錄的 `GRAPH_REPORT.md`，來源與驗證摘要見 `graphify_input_manifest.json`、`graphify_build_summary.json` 和 `graphify_final_verification.json`。查詢時明示 `--graph` 路徑，避免讀到根目錄舊圖。

來源以固定 HEAD `041e0895369ac3cd13f90b39c8eca0d28be335d1` 為基線，正式 Python、測試路徑及一般文件使用該版本 Git blobs；本輪只對 Graph Guide、Feature Map 與 QA README 保存具名工作樹 overlay，沒有納入其他既有未提交內容。Production Python 只重抽基線後新增或變更的檔案，其餘 AST 由已通過的 2026-10-15 本機 Graphify 分塊沿用。Markdown 標題與明示連結、Feature Map 關係每輪重建。QA 收據僅以檔名導航節點納入，以免圖譜自我引用摘要正文。

本輪使用 Graphify 0.9.11 本機 API，未做 semantic extraction、網路傳輸或 HTML／Vault 匯出。圖譜僅供導覽，節點、邊、社群與 unresolved 診斷數量見上方收據。根目錄 `graphify-out/` 與 Obsidian 的本機設定沒有改動。

## 2026-10-15 既有圖譜（歷史）

2026-10-15 文件整理使用隔離目錄 `output/qa/doc_clarity_graph_20261015/`。先看其中的 `graphify_final_verification.json`：只有 `passed=true` 才代表該輪建圖與來源核對完成；缺件或失敗時回到功能地圖與原文。完整圖在同目錄 `graphify-out/graph.json`，HTML 只顯示社群摘要。這些是 ignored 本機產物，換機缺件時依 manifest／recipe 重建，不作必要產品依賴。

這輪將固定 HEAD 的正式 Python 與明確雜湊的文件工作樹版本合成導航快照。Manifest 逐檔區分來源，不能稱為純提交快照，也不讀其他開發中的產品程式。新增試用入口、冷封存登記與 Feature Map 關聯納入；本輪 QA 摘要只設導航節點，正文為避免自我指紋循環另由最後文件檢查核對。來源變更後須重驗適用性。

查詢時明示這輪的圖，避免默認讀到根目錄歷史圖：

```powershell
# 重型建圖與 Windows 驗證仍依 shared_context 的 Job／mutex 規則。
$graphPython = (Get-Content graphify-out/.graphify_python -Raw).Trim()
& $graphPython -m graphify query "冷封存" --graph output/qa/doc_clarity_graph_20261015/graphify-out/graph.json
```

只抽取本機 AST、Markdown 明示連結與 Feature Map 明示責任；未做 semantic extraction 或跨分塊 import 全清單 reconcile。無法解析的關係保留診斷，不視為不存在。原 `graphify-out` 及 query memory 保留。處置與驗收見[本輪 QA](../06_qa/DOCUMENTATION_CLARITY_REPAIR_20261015.md)。

## 安全範圍

下方各日期區段是歷史 snapshot；只有各輪 manifest 與收據所固定的來源適用，不宣稱歷史圖已驗證後續正文。文件產品化的原處置保留於[處置映射](../09_archive/documentation_productization_20261012/README.md)。

只處理受控的 repo 文件與程式結構；exclude 私人／來源 DB、模型 bytes、備份、資料 roots、大型 output、raw QA 與安裝環境。既有 `{REPO}/graphify-out` 含 query memory／reflections／learning，不刪除、不覆蓋。每輪新結果與工具核驗放在日期化的 `output/qa/baldr_documentation_reorganization_YYYYMMDD/` 專用分區，維持 ignored，不 commit 巨型 graph/cache。

執行前核本機已安裝 graphify CLI／interpreter、輸入白名單、輸出位置與 network／模型行為。不得為建圖安裝不明套件、加金鑰、改權限或把資料送到新外部服務；需要這些動作時回報 exact action。本輪授權限定本機可核工具。semantic 關係與 AST／Markdown 明示連結分開，未實際 semantic 抽取就列為限制。

## 更新流程

1. 先完成 Coverage 與原文／唯一證據備份，保存 baseline HEAD、SHA 與移動 mapping。
2. 更新 Scoped SSOT／Manual／索引，再驗 local file links、anchor、重複文件、孤頁與衝突狀態。
3. 原 bytes 與歷史 receipts 保留，graph source list 排除敏感 roots；等待任何 cleanup writer terminal。
4. 使用已核工具向新輸出建圖，或在完整備份後依工具正式 incremental 流程更新；不得盲目覆蓋 query memory。
5. 保存 input manifest、命令／工具版本、nodes／edges／communities、diagnostics／token cost、輸出位置與 unknown。圖譜不提升產品 Gate。
6. 只 stage 本輪文檔／小型維護入口；新 graph JSON／HTML／cache／raw output 按 [Git exclusions](../agents/git_exclusions.md) 維持 ignored。

2026-10-06 的整理結果、當時限制與精確命令見[歷史驗收原文](../09_archive/DOCUMENTATION_REORGANIZATION_20261006_HISTORY.md)；它只代表該次 fixed HEAD snapshot。每輪仍須重新核對當前輸入、依賴與輸出。圖譜若未完成，必須明列 blocker，不能用另一份自製圖冒稱完整 Graphify semantic build。

## 本機受控方法（Graphify 0.9.11；Windows CLI shim 已修復）

2026-10-09 曾確認 `graphify-out/.graphify_python` 可載入 `graphifyy 0.9.11`，但 uv 產生的 `.exe` 回報 `uv trampoline failed to canonicalize script path`，`uv tool list` 也受工具鎖檔存取限制。2026-10-14 保留故障 `.exe` 為 `graphify.exe.uv-broken-20261014`，以 `graphify.cmd` 轉交同一 Python 模組後版本命令通過。只修復本機命令 shim，未升級 uv／Graphify，也未確認 trampoline 原始原因。每輪仍須重新核對工具。

本機 `graphify` 命令由使用者 bin 的 `graphify.cmd` 轉交給已安裝工具環境的 Python 模組入口；需要不依賴該 shim 時，也可從 repo 根目錄明確使用記錄的 interpreter：

```powershell
$python = (Get-Content graphify-out/.graphify_python -Raw).Trim()
& $python -m graphify --version
& $python -m graphify query "<question>"
```

版本 smoke check 已回報 `graphify 0.9.11`。原 uv 產生的 `.exe` 備份保存在使用者 bin；如需回復，先移除本機 `graphify.cmd`，再將 `graphify.exe.uv-broken-20261014` 改回 `graphify.exe`。這會回復原故障入口。`uv tool list` 仍受本機工具鎖檔權限限制；沒有安裝套件或更改 uv。repo ignore 規則會排除 `output/` 下的 snapshot，普通 CLI 探測得到零輸入，不能當成功。因此建圖仍對複製到受控 input 的 Python 白名單使用正式本機 API：

```python
from graphify.extract import extract

# paths 是受控 snapshot 內明示的 Python Path 清單，不能是資料 root。
assert all(path.suffix == ".py" for path in paths)
result = extract(paths, cache_root=isolated_input, parallel=True, max_workers=4)
```

分區以同一明示清單／cache root 抽取 AST；若另做全清單 import reconcile，須保存獨立成功收據，未完成時保留跨 chunk 未解析診斷。Markdown links 另以 deterministic parser 抽取，須以 `posixpath.normpath` 折疊 `../`，再確認沒有超出 repo 與來源白名單。原 AST missing endpoints 清單保留，展示圖可以 scope filter，但必須同時報告剔除數與 unknown。

本機 recipe 保存在每輪 audit 的 `prepare_graphify_corpus.py`、`run_graphify_ast.py`、`merge_ast_chunks.py`、`build_documentation_graph.py` 與 `verify_graphify_out_unchanged.py`。這些是 ignored 輔助程式；換機器須先核 input／output 路徑與工具版本，或按本指南建立新 recipe，不把本機 cache 當必要產品依賴。原 Graphify 通用 `graphify update .` 模板不適用本 repo 保護範圍，不能直接在 repo root 使用。

## 2026-10-09 受控刷新結果

固定來源 HEAD 為 `217115f2348e3aa1cdaecce870b034fa66d34d65`。輸入 manifest 僅取自該 commit 的 Git blobs，包含 `docs/` 與 repo 根目錄的 1,475 份 Markdown／文字文件及 1,069 個正式 Python 檔；排除另一 Agent 的 `docs/06_qa/BALDR_F03_PREPARE_ROOT_FOLLOWUP_20261009.md`、`app_module/daily_market_technical_official_disposition_composite_bookmark_v1.py`、tests、scripts、examples、output、Graphify 舊目錄、資料庫、備份、資料根目錄及 untracked agent shared state。2,544 個輸入來源與固定 commit 一致。Manifest 的來源指紋為 `e92d4b74e4f4d8f9180bdc317e6d35e0830190d5fadeb83a063e5349b1583f75`。

使用 Graphify 本機 API 做 AST 結構抽取，另用確定性 Markdown parser 建立明示文件連結；沒有 semantic extraction，沒有 token 費用或 network transfer。全清單 reconcile 執行逾四分鐘未產生結果後停止，改合併 38 個分塊 AST；因此跨 chunk import 未 reconcile。診斷列出 8,116 條端點無法解析的 AST 邊，最後圖只保留來源與目標都存在的邊。這個結果適合導覽及提出回查問題，不是語義完整的程式關係圖或正文核讀證據。

最終圖有 35,299 個節點、102,233 條邊及 990 個 communities。Graph JSON、aggregate HTML、`GRAPH_REPORT.md`、diagnostics、unresolved edges、manifest 與 recipe 均保存在 ignored `output/qa/baldr_documentation_reorganization_20261009/`。原 `graphify-out` metadata 前後一致：7,000 files、26 directories、645,610,308 bytes，metadata SHA-256 為 `ee8800cce274fb1cab612471d0076d6c5e9858f2cda450d9484003dcd68aa911`；只核對 metadata，未讀取或雜湊原圖內容。

source-based community labels 只描述主要來源檔，AST 的 INFERRED 關係是靜態 heuristic，不是 LLM 或 runtime／測試事實。超過 5000 nodes 只用 aggregate HTML；原 JSON、diagnostics、raw cohesion 與圖譜 snapshot SHA 維持 ignored。

## 2026-10-11 前次刷新（歷史）

全 docs 基線分類與逐檔清冊見[文件治理狀態矩陣](../09_archive/document_governance_baseline_20261011/DOCUMENT_GOVERNANCE_STATUS_MATRIX_20261011.md)及[逐檔路徑 manifest](../09_archive/document_governance_baseline_20261011/DOCUMENT_GOVERNANCE_PATH_MANIFEST_20261011.csv)；各線路的演進、閉環、狀態證據與待核處置見[開發線路矩陣](../09_archive/document_governance_baseline_20261011/DEVELOPMENT_LINE_EVOLUTION_MATRIX_20261011.md)。線路矩陣與導覽修訂已精確路徑提交；本輪最終 Graphify 使用其後的 clean HEAD，且只取 clean tracked 文件及核准的正式 Python 原始碼，dirty／受保護路徑不讀取、不納入。

前一批固定於 `fbb698aa` 的刷新與 build summary 保存在 ignored `output/qa/baldr_documentation_reorganization_20261011_final2/`；較早固定於 `ecfb720b` 的結果留在 `output/qa/baldr_documentation_reorganization_20261011/`。這些是 10/11 的歷史輸出。每次後續文件修訂都須另建獨立 run 目錄，不覆寫前次結果或根目錄既有 `graphify-out`；每批的輸入 manifest 與 build summary 記錄實際 HEAD、來源指紋、Graphify 版本、nodes／edges／communities 及 diagnostics。本流程使用本機 AST 與確定性 Markdown 連結，不做 semantic extraction 或 network transfer；圖譜仍是導航輔助，不提升任何產品 Gate。

## 2026-10-12 全治理範圍後刷新

所有文件修訂、逐檔清冊與矩陣提交後才刷新 Graphify。早期的 `output/qa/baldr_documentation_reorganization_20261012_governed_final/` 曾排除受保護補完計畫、預期 1,516 份文件；那是當時的暫時範圍。前輪 `d929e003` 的定版驗證實際納入該計畫的已提交 Git blob，為 1,517 份文件，收據在 `output/qa/gf613_verification/`。歷史輸出不覆寫；不把另一任務正在編輯的未提交內容納入 snapshot，也不修改該內容。

本次五項治理修復新增一份 QA 收據；最新定版驗收入口為 ignored `output/qa/gov5gf2/graphify_final_verification.json`，固定 HEAD 必須與最後提交一致，只有 `passed=true` 才成立。預期 1,518 份文件及 1,087 個 production Python 檔：文件包含 `docs/` 受控類型及 `docs/` 外全部 26 份 tracked Markdown；僅排除狀態矩陣與逐檔 manifest 兩份 self-reference 輸出。開發線路矩陣、補完計畫的已提交 blob 均納入；不以 Graphify 內容提升產品 Gate。tests／scripts／examples 的程式、既有圖譜、DB、備份及資料根不抽 AST，其中屬治理範圍的 tracked Markdown 仍納入文件節點。

`6d18a4d6` 的 production code 已於 `output/qa/gov5gf/` 重新抽取本機 AST。只改文件的後續定版可以重用這次抽取，但必須先驗前次收據通過、所有 code path／blob OID map 完全相同，並記錄原 AST hash／來源 HEAD；任一程式碼不符即拒絕重用。Markdown links 每次重新抽取，不以舊文件圖取代新導覽。build summary 與最終 verifier 核來源 fingerprints、local links、dangling／missing endpoints，未解析 AST edges 另列診斷；chunk imports 未 reconcile，不宣稱語義完整性。原 root `graphify-out` metadata 必須前後不變。HTML 僅社群摘要，完整關聯保存 JSON；本機 AST／明示 links 無 semantic model 或 network transfer。
