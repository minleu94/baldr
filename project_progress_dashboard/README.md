# Baldr 專案進度與接線 Dashboard

`index.html` 列出產品主導覽、子頁、頁內視圖、使用服務、畫面資訊來源、Gate 0–7 位置、局部交付狀態與目前缺口；另有逐項卡點責任、ML 架構層次、訓練收據、正式流程介入狀態，以及接到 Baldr 唯讀盤點服務的儲存狀態。

透過本機服務開啟 Markdown 證據時，瀏覽器會顯示唯讀文件原文，並定位網址指定的標題或明示錨點。原始 Markdown 內容中的程式碼與連結以文字呈現；需要依文件內連結繼續閱讀時，可用支援 Markdown 的編輯器開啟原檔。

截至 2026-11-04，Owner 接受 Gate 0 的既有 Safe Refactor Closeout 作為 Gate 1 前置，並接受 Gate 1 日常 Advice 的 read-only／paper 限定範圍。這不代表 Gate 3 正式來源／PIT／coverage 資格、Gate 2 production scheduler 或真實交易已接受。Gate board 不把限定範圍接受換算成全 Gate 或整體專案完成率。

## 卡點責任怎麼看

總覽和「未接通與阻塞」頁會讀取 `PROJECT_SNAPSHOT.md` 的 Next Steps 工作表，顯示工作、卡點、下一步、Gate、證據與下一棒；刷新會取得目前工作樹最新內容。標籤表示來源建議的下一棒，不代表工作已開工或已正式派工：

- **Codex 現在可推進**：有具名工程或唯讀查核工作，不需要先等 Owner 核准。
- **你現在要點頭**：只計入此刻已具備決策證據、確實要 Owner 決定的項目。
- **來源／時間等待**：缺官方原件、來源回應或自然成熟結果；按刷新不會補造證據。
- **證據備妥後交你**：Codex 先完成證據包，再由 Owner 做 UAT 或逐來源處置。
- **Gate 條件成熟後／選用**：目前不是正在等你批准的工作；依前置條件或你的產品需求再排入。

截至 2026-11-04，Gate 1 read-only／paper 日常 Advice 已由 Owner 限定範圍接受；來源／PIT／coverage 仍屬 Gate 3，不列作 Gate 1 未完成事項。Gate 2 已核對 2026-10-30、11-02、11-04 三個操作日及三個歷史週期的 Owner 覆盤簽認；但 wrapper exit 2、逐日具名 review、manual pipeline dry-run 與 recovery day binding 仍未補齊，scheduler 維持 disabled。卡點與下一棒由 Snapshot 工作表直接刷新；未知責任不會從 HTML 內嵌清冊或 Git 作者推定。

## 開啟與刷新

### 只看內嵌清冊

可直接以瀏覽器開啟 `index.html`。不啟動本機服務時，只能瀏覽 HTML 內維護的導覽與接線說明；Gate、責任、阻塞和目前主線會明確顯示未知，不拿舊清冊冒充現況。

### 從目前工作樹刷新

預設使用已由 Chrome 實際驗證可連線的穩定連接埠 `8767`，讓瀏覽器中的 Gemini 比較基線保持穩定。若無法使用，啟動器會依序嘗試穩定備用埠 `8768`，最後才請作業系統分配連接埠，並在終端顯示實際網址。Owner 個人追蹤與 Roadmap 草稿寫入工作區的同一份本機狀態檔，因此換瀏覽器來源或連接埠不會遺失。

在 repository 根目錄雙擊 `project_progress_dashboard/Open Dashboard.cmd`，或在 PowerShell 執行：

```powershell
.\.venv\Scripts\python.exe project_progress_dashboard/serve_dashboard.py --open
```

使用 `--open` 時會等 HTTP 請求迴圈就緒後再開啟瀏覽器。啟動器優先使用 repository 的 `.venv`；專案來源保持唯讀，唯一寫入是受限的 Owner 個人狀態 JSON。頁面載入時會自動刷新本機來源；之後按「刷新專案狀態」重新讀取來源，個人追蹤會保留。預設網址為 `http://127.0.0.1:8767/project_progress_dashboard/index.html`；若自動切換連接埠，以終端印出的 `Dashboard:` 網址為準。也可指定 `.\.venv\Scripts\python.exe project_progress_dashboard/serve_dashboard.py --port 8768 --open`。在服務終端按 Ctrl+C 停止。

server 綁定 `127.0.0.1`，靜態文件僅限 dashboard 與 `docs/`。本機刷新唯讀取得 Git HEAD／分支／變更檔案數、Git version tags、`PRIMARY_NAVIGATION`／`PRODUCT_ROUTES`、Snapshot、產品與工程 Roadmap、成熟度 Roadmap、V2 Release Closeout QA、兩份具名 ML QA 收據，以及 Baldr 儲存維護頁使用的 `app_module.storage_overview.inspect_storage`。Owner 保存 API 僅讀寫 `project_progress_dashboard/.dashboard-state/owner-state.json`；不接受任意路徑、不連正式資料庫，也不會回寫權威 Roadmap。儲存根目錄透過純設定解析器讀取，包含市場資料、產品輸出、應用狀態與明示的 `dist` Trial 根；不建立產品資料目錄、不套用設定、不載入 Baldr app、不讀正式資料庫、不啟動更新／排程／訓練。

手動按「刷新專案狀態」時，每次都先從本機權威來源刷新；若 Gemini API key 已設定且狀態相較上次成功分析有實質變化，再以 loopback-only `POST /api/ai-insight` 請 Gemini 解讀差異、卡點與下一步候選。頁面載入時只做本機刷新，不呼叫模型。內容未變就重用上次成功摘要，不送 API 請求。刷新不依賴 AI，key 缺失、額度用完或 API 無法連線時，其他狀態照常顯示。對相同資料的 429 回應會冷卻 5 分鐘，503 等暫時性服務錯誤冷卻 1 分鐘；冷卻期間仍正常刷新本機資料。AI 不會寫入檔案、接受 Gate 或變更負責人。

### 設定 Gemini API key

1. 複製 `project_progress_dashboard/.env.local.example`，命名為 `project_progress_dashboard/.env.local`。
2. 用文字編輯器打開 `.env.local`，把 `GEMINI_API_KEY=` 後方的範例文字換成你在 Google AI Studio 建立的 API key。不要把 key 貼在對話、HTML 或 Git 裡；`.env.local` 已列入 `.gitignore`。
3. 若 Dashboard server 原先已在執行，先關閉並重新啟動一次以載入新版程式；之後儲存 key 檔，再按「刷新專案狀態」即可。server 每次分析時讀取此檔；若 key 留在使用者環境變數 `GEMINI_API_KEY`，則以環境變數為優先。模型預設為 `gemini-3.8-flash`，可在同一檔案以 `GEMINI_MODEL=` 指定其他模型。

請先在 AI Studio 確認 key 所屬專案仍為 Free tier。Google AI Pro 是消費者訂閱；API 的模型存取、配額與收費依 API 專案設定。程式不會替你判斷或限制專案的付費 tier。免費服務提交的提示與回覆可能用於改善 Google 產品，請勿在 Dashboard 內容或 key 檔加入密碼、憑證或非必要的原始資料。詳見 [Gemini API 配額與計費](https://ai.google.dev/gemini-api/docs/billing)及 [Gemini API 條款](https://ai.google.dev/gemini-api/terms)。

有狀態變化的手動刷新會送給 Gemini：Git 分支／版本／變更數、UI route 名稱、Dashboard 子頁服務／來源／缺口摘要、Snapshot 工作清冊、逐項 Gate 與成熟度條件狀態、兩份 ML 收據摘要，以及不含絕對路徑或容量數字的儲存盤點狀態。不送正式資料庫、股票原始資料、Owner 個人 Roadmap 草稿或 API key。AI 只看到這份有限摘要，**不會自行開啟引用的 QA／Roadmap 原文**；每項主張仍應沿連結核對。

儲存盤點每次頁面載入或手動刷新執行一次，沒有背景輪詢。資料根目錄只顯示整個磁碟總量／可用量；同一磁碟上的多個路徑不可相加。`dist` 盤點沿用服務上限：最多 64 個版本、共用 4,096 個項目。缺少或不可讀的盤點根會明確顯示未完成；連結、不可讀項目或超限會標記部分量測。Dashboard 不會清理、刪除或修改任何檔案。

## 檔案選擇

- **HTML** 呈現導覽、服務／來源、缺口、版本、Gate、Roadmap 個人草稿、ML 層次、訓練收據與篩選。
- **JSON** 存 dashboard 的離線清冊與本機刷新回應；子頁追蹤及 Roadmap 個人草稿可分別匯出／匯入 JSON。
- **CSV** 匯出 route 的服務、來源、缺口及個人追蹤欄位，供試算表整理。
- **Python 標準函式庫 HTTP server** 提供 loopback-only 唯讀刷新 API，不需安裝額外套件。
- **Gemini API** 僅在手動刷新且 key 已設定時分析受限狀態摘要；API key 留在本機 server，不送至瀏覽器。
- **Windows CMD 啟動器** 提供雙擊開啟方式；服務只在使用者啟動時執行，不安裝常駐背景工作。
- **Markdown** 保留使用方式；專案現況與資格以 Snapshot、架構文件及具名 QA 為準。

## 個人追蹤

在子頁卡片展開「我的追蹤」，設定未盤點、進行中、已完成、阻塞或延後，並寫負責人／下一步／日期。啟動本機 server 後，狀態保存在被 Git 忽略的 `.dashboard-state/owner-state.json`，同一工作區中可跨瀏覽器與連接埠使用；不會回寫程式、資料庫或 Gate。直接用 `file://` 開啟時才退回瀏覽器 localStorage。

- 下載 CSV：匯出 route 與個人追蹤欄位。
- 匯出追蹤 JSON：備份個人狀態與備註，不含 dashboard 來源清冊。
- 匯入追蹤 JSON：從備份還原個人狀態。

瀏覽器會把 `file://` 和 `http://127.0.0.1` 視為不同儲存來源。若曾在 `file://` 填寫追蹤，先匯出 JSON，再於 localhost 頁面匯入；資料不會自動搬移。

## 版本與開發方向

「版本與開發方向」分頁在本機刷新後唯讀整理正式 Git tag、V2 candidate QA、V2.1–V4.0 成熟度要求、Gate 0–7、Product Roadmap 的輔助工具規劃，以及 Snapshot 中的延後／研究候選。各來源項目保留分類與原始文件連結，不以重複清單取代權威 Roadmap。總覽主線日期、Gate、責任摘要及阻塞清單使用同一份刷新結果。Gate 狀態摘要只顯示該 Gate 在 Snapshot 分類列的對應範圍；Gate 0 不會借用 Gate 1 的 UAT 證據，延後工作也不會被當作 Gate 的立即下一步。未連線時顯示未知，刷新失敗時明確標示沿用上次成功結果。歷史進展時間軸是整理過的歷史摘要，不冒充即時刷新結果。

- Git tag、候選 Build ID、Source commit、Roadmap 條件及 QA 摘錄分層顯示。RC 自動驗證、Gate 局部證據或成熟度要求不會被合併成正式 Release 接受。
- Gate 整體分類從 Snapshot「狀態分類與全域驗收總覽」讀取；Gate Exit Criteria 從工程 Roadmap 逐項讀取，只有 Snapshot「逐項證據評估」中範圍與條件都精確相符的 claim 才會對應。缺少 claim、來源文字改變或重複 claim 都維持「未知」並提示解析警示。
- V2.1–V4.0 每項能力與 Closeout 條件分開顯示「已證實／尚未滿足／未知」。只有獨立的版本 closeout claim 才代表版本成熟度判定；Gate 局部 QA 不會自動映射到成熟度版本，也不以 Gate 編號推定版本依賴。
- 每個來源顯示文件修改時間與 SHA-256 前綴，並提供原始文件連結。hash 用於辨識來源內容變化，不代表已驗收。未被自動解析的 Markdown 語意仍需沿原文核對。
- 版本、Gate、Exit Criteria 評估與責任工作表依每次刷新重讀；子頁服務／來源仍含人工維護清冊。刷新失敗會保留上次成功的版本／Gate 資料並標示過期。Snapshot 工作表是人工維護的現況權威；Dashboard 只投影，不會替 Owner 或 Codex 重分責任。

### Owner 個人規劃草稿

Roadmap 清單可勾選候選、明確批准個人規劃意向、調整順序、選擇目標成熟度版本、搜尋／篩選、填個人備註，並將個人狀態設為候選、延後或取消。批准需再確認；它只代表 Owner 的規劃方向，**不承諾正式版本、不改寫權威 Roadmap，也不派發 Agent**。

- 草稿以 `baldr-roadmap-draft-v3` 保存在被 Git 忽略的 `project_progress_dashboard/.dashboard-state/owner-state.json`，並附來源 ID／標題／連結清冊；產品項目 ID 依來源位置與正規化名稱產生，不會因 Markdown 表格重排而改配到另一項。成熟度版本保留版本 ID；v1／v2 備份仍可匯入。
- 固定連接埠不是資料持久化前提：同一工作區的不同連接埠與瀏覽器都讀取同一份 Owner 狀態檔。舊 localStorage 首次啟動時會遷移；直接以 `file://` 開啟或本機保存 API 不可用時才使用該瀏覽器副本。JSON 匯入／匯出仍可用於備份或移機；舊 `v1` 項目保留原始識別碼，不按名稱靜默重新配對。
- 匯入會先確認並取代目前草稿；若匯入檔含 Owner 已批准標記，還會再次詢問是否保留。來源清冊已變更的舊項目會保留原識別碼、備註與來源資訊並標示，不會靜默丟棄。
- 本機檔只保存個人追蹤與規劃草稿，不是產品決策收據或正式 Roadmap。Dashboard 其他 Agent 可透過同一工作區閱讀該份草稿；跨工作區不會同步，Owner 批准也不會自動開始工作。

## ML 狀態如何解讀

H20 個人模型與 restated allocation H5 是不同 lane：

- **H20 個人 gross-head lane**：A02 QA 僅有合成 artifact，未做真實 fit；A03 每日個人模型收據也明定 `auto_fit_performed=false`、`formal_order_allowed=false`。即時訓練進度目前未知，server 不監看執行中的訓練程序。
- **Restated allocation H5 research lane**：QA 記錄 2026-09-23 的特定訓練作業已完成，dataset 3,496,189 列、final fit 3,468,254 列。這個 100% 只代表該作業的終態，不代表 H20 lane 或整體 ML 專案完成。資料為 restated research，文件標示 `historical_pit=false`；評估結果不支持升格。
- **正式介入**：H20 入口可供研究檢視；正式 Advice／配置沒有 ML credit，自動下單未啟用。研究畫面可見，不等於模型已改變正式決策。

要顯示目前正在跑的訓練百分比，訓練 runner 還需要產生 versioned progress receipt，描述 run identity、資料集、已完成工作量與 completed／failed／cancelled 終態；沒有收據時 dashboard 顯示未知，不用舊作業填值。

## 來源與狀態界線

- 按刷新時，路由名稱／ID／workspace 來自 `ui_qt/main_window_coordinator.py`。已盤點 route 保留人工核對的服務、來源與缺口描述；新 route 會提示待盤點，不會猜資料來源。
- 儲存位置與容量來自純設定解析及 `inspect_storage`；`dist` 版本大小是有界盤點結果，不是整個磁碟使用量，也不代表版本可刪除。
- Git 變更只顯示檔案數，不列出其他工作中的檔名或 diff。
- 最新 Snapshot 工作清冊、Gate 狀態分類與逐項 Evidence claim 會刷新；route 卡內的服務、資訊來源和未接通狀態仍是人工核對的 dashboard 清冊。總覽 Gate 卡與「版本與開發方向」Gate 狀態使用同一份刷新投影。
- 卡點責任與交接時機由 Snapshot Next Steps 工作表人工維護；刷新負責讀出最新列，不會自動重分責任。Snapshot 未寫明下一棒時顯示「待確認」。
- server 不查正式 DB、外部服務、排程、執行中的 app 或 trainer；H20 即時訓練進度在沒有 runner receipt 時保持未知。刷新時間是 dashboard 讀取時間，不代表資料本身都是最新。
- UI 接線、資料品質／PIT、工程 QA、產品 Gate、自然成熟與 Owner 接受是不同層次，不用頁數或測試數量加總成完成率。

## 更新清冊

HTML 內 `dashboardData` JSON 提供 route／ML 敘述與無 server 時的靜態頁面骨架；沒有本機刷新時，Gate 和責任清冊會顯示未知，不拿內嵌舊資料冒充目前狀態。若 Snapshot 或 Scoped SSOT 顯示服務、缺口、資格或證據已改，應人工核對後更新對應 route／ML 清冊，再保留可追溯 QA 連結。刷新可偵測 UI route 變動；新增 route 會顯示待補視圖、服務、資訊來源與接受狀態的提示。

## 驗證狀態

- `tests/test_project_progress_dashboard.py`：16 passed；`tests/test_ui_qt_update_view_workbench.py`：102 passed；`scripts/qa_validate_update_tab.py`：25 通過、0 失敗、4 略過（使用隔離暫存資料）。修改的 Python 檔通過 `py_compile`，Dashboard server 定向 mypy 無問題，inline JavaScript 通過 Node `--check`。
- 控制中心測試會驗證 Gate／成熟度逐項證據、責任與阻塞清冊、來源連結、刷新 payload、AI context 遮罩及 Gemini 請求快取條件；本輪沒有對 Gemini API 發出實際請求。
- Loopback 瀏覽器 QA 曾確認 7 個分頁、Roadmap 草稿新增／排序／版本／備註／重載／匯出；本輪因 Windows 拒絕建立 loopback 連線，未能重開瀏覽器重驗刷新與視覺畫面。Chrome 的檔案選擇器匯入仍未做瀏覽器端到端實測；未開啟「Allow access to file URLs」。
- 全專案 mypy 檢查 1,167 個來源檔時回報兩項錯誤：`app_module/task_scheduler_receipt_binding.py:314` 的 `int | None` 排序型別，以及 `app_module/gate2_operation_day_package.py:278` 傳入 `_validate_event_chain` 的 `Any | None`。Dashboard 定向檢查無錯；本輪沒有修改上述模組。
- 上述 Qt 回歸和全專案型別檢查不代表本 Dashboard 的產品驗收或 Gate 接受；Gate 2 與正式產品資料未變更。
