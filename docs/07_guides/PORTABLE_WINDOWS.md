# baldr Windows 可攜版

2026-11-12 UX 後繼候選由固定 commit `fa5fd6dbd58827f1b53cd50c2367ed1b950303bb` 使用專案鎖定 Windows 環境建置，位於 `dist/candidate_fa5fd6dbd588_7146741c/baldr`，版本 `2026.11.12+fa5fd6dbd588`，EXE SHA-256 `e22ebcb34e77386af774588a4ff2e748ff63d09bdd47f4fc34d7f33448a69417`。Python／EXE 固定來源隔離比較通過，收據在本機 `output/qa/baldr_same_version_fa5fd6dbd588_9801cd04/same_version_receipt.json`；首次比較只因 Windows console 編碼失敗，UTF-8 重跑通過。使用者核准後曾從檔案總管開啟，Windows inventory 確認 Baldr 主視窗運行；無障礙樹可讀到新版首頁、過期保存判讀、行情資料日和共用快照身份。這次只完成首頁部分檢查，其他頁面仍未完整真人驗收。後續搜尋截斷提示已在 `abd26bb8a` 更新，但此候選早於該 commit，不包含該修改；需用鎖定依賴重建後才可提供含最新程式碼的候選。候選未簽章、尚未跨機驗收或通過完整產品 Gate，不取代既有試用版，也不能視為已發布。

後繼原始碼的個股互動圖依賴隨包 QtWebEngine、離線 Lightweight Charts 腳本與其授權及歸屬文件；建置規格明確收納這些資產。缺件或載入失敗時頁面退回原生圖，不以 CDN 下載補件。固定候選仍使用其原版本；開發工作樹的測試包不得冒充具固定 commit 身份的正式候選。

M156 後繼原始碼也把已驗開發版的標題與底部常駐列縮為日期加「開發版」，原 commit 與 dirty 不再常駐；未核實來源顯簡短警示。詳細建置與路徑仍可由版本標示提示核對。這只改目前原始碼，沒有重建下述固定 EXE、改建置偵測、簽章或正式來源資格。

後繼原始碼在 release 渠道的標題及狀態列先顯示人可讀版本與發布標記，完整版本、commit、dirty 及 lock metadata 仍可在提示核對；開發渠道保留開發身份。這項顯示調整沒有重建或替換下述固定候選，也不代表取得數位簽章、跨機或真人接受。

V2後繼候選支援明選包外 `RESEARCH_PAPER_EVIDENCE_BINDING_PATH` 與外部固定 `RESEARCH_PAPER_EVIDENCE_BINDING_SHA256`，兩欄必須成對；未選或核驗失敗不開啟正向模擬。帳戶與成本原件另循原`PAPER_CONTRACT_ARTIFACTS_ROOT`及PERSONAL路由，不隨EXE自動建立或複製私人金融狀態。操作與限制見[完整手冊](APPLICATION_MANUAL.md#保存研究的人工確認-paper-模擬)。本輪候選與Source／EXE身份只依[補完驗收](../06_qa/BALDR_V2_FINAL_COMPLETION_20261021.md)及具名本機收據判讀，下方舊候選保持原範圍。

目前 V2 本機技術候選為 `dist/candidate_a65d2b2b4fd5_cb32716d/baldr`，版本 `2026.10.21+a65d2b2b4fd5`。保留完整資料夾，以 `Launch-Baldr.cmd` 啟動，操作見包內 `GUIDE.md`；state 為本task獨立 `r132_candidate_state`，已準備四個受限真樣本，不需再次 prepare。`--check launch-info` 可核啟動身份。QA115 同版、QA117 真 frozen Main UI 保存與 fresh 對照、QA118 啟動器 prepare0／check0／錯SHA拒絕3、QA120 1280×760／125%的17路由及另三尺寸首頁通過；QA121只重開同一筆記補驗150%完整來源識別，不再保存。EXE SHA `0417d9c1c2d6a812a55b777974be623f2a23bac49e874f0dc218d31a8410c9d4`；11檔交付收據 SHA `720f6b02a26a719a47f7b02b686d45e7af6cb7eb93acda72d2ac4eeab6e19240`。原工具失敗與沿用前版證據的範圍見[V2驗收紀錄](../06_qa/BALDR_V2_PRODUCT_ACCEPTANCE_20261020.md#研究證據對照候選交付qa113121)。本機位置綁定、未簽章，五旅程 PARTIAL、Native停止／真人待驗及金融限制保持；正常關閉後可從保留的412ca、2b或研究13原啟動器回退，各用原state、不合併或遷移。未替換active delivery或清理舊包。

保留回退候選為 `dist/candidate_412ca3e5fe4f_95e7e445/baldr`，版本 `2026.10.21+412ca3e5fe4f`，使用包內 `Launch-Baldr.cmd`／`RESEARCH_GUIDE.md` 及獨立 `r114_candidate_state`。QA107另補同一固定EXE的125% offscreen檢查：1280×760的17路由、另三尺寸首頁通過；QA100同版、QA101啟動器prepare／check／錯SHA拒絕與17路由、QA103真frozen Main題材上一／下一及原選列返回first/fresh通過；範圍及原工具失敗見[V2驗收紀錄](../06_qa/BALDR_V2_PRODUCT_ACCEPTANCE_20261020.md#題材導航候選交付qa098103)。EXE SHA `68cfa7673abbbc7a2d148246bfd00897bca70a8299c04c5c54a708ed3adfeedd`；交付收據 SHA `8c677527f2a6a3723cafb816939e338d32d94c292716e16e48a319911c2c993a`。本機位置綁定、原生停止／真人待驗及金融限制保持；先正常關閉本版，再從舊2b或研究13原啟動器回退，各自state不合併、不遷移。未替換active delivery或刪除舊包。

保留前版技術候選為 `dist/candidate_2b164aede953_1dff24ee/baldr`，版本 `2026.10.21+2b164aede953`，包含儲存盤點、首頁原報告回訪與推薦頁關閉修復。用該資料夾的 `Launch-Baldr.cmd` 啟動，`--prepare` 只準備受限樣本並核設定，`--check launch-info` 只檢查設定。它已通過 Python／EXE 同版、真 frozen 原件回訪／儲存頁、啟動器正反 SHA，以及 1280×760／DPR1.5 的 17 路由；首頁另驗 1500×900、1440×900、1920×1080。原生／真人接受及完整五旅程仍依[V2 驗收紀錄](../06_qa/BALDR_V2_PRODUCT_ACCEPTANCE_20261020.md)。本包使用本任務 `r74_candidate_state` 與四股／固定題材樣本，未匯入私人帳、正式資料或排程；本機位置綁定不表示跨機可攜。README、RESEARCH_GUIDE 與交付收據列精確位置及限制；舊 e369、研究13及 active delivery 保持。

候選的 `qa233a-two-stock-population.json` 與 README 另提供兩股研究重現步驟：從「產製新研究版本」明選範例、核對隔離價庫及截止時間，再至「價格母體」查詢、比較、開個股並返回。JSON 只宣告2317／2330及2026-09-23研究範圍；請沿 README 的實體 F 槽路徑選檔，勿改原來源時鐘。這段另已在前版2b EXE由QA098正式產生來源、QA100 fresh同源讀回／比較／個股返回限定驗證；不外推新版412ca3另一次producer或歷史PIT接受。

V2 工程候選由完整固定 commit 建置；可明示 `packaging/build_windows.py --commit <完整40字元SHA> --version-date 2026.10.21`。版本日期必須是有效 `YYYY.MM.DD`，不依建置機時鐘；不指定時保留舊日期以相容既有流程。候選輸出仍標為 `built_not_validated`，需另做同版與產品驗證，日期及 release 渠道字樣本身不代表接受。

QA090 已另驗同一新 EXE 讀取既有官方 producer 兩股來源，完成條件、比較、同源個股及原查詢／頁／列返回與正常關閉；不是 EXE 內產製來源的整段驗收。價庫／來源／Journal 保持，availability unknown 與 PIT=false 不變，原生／真人仍待。最新交付收據及原失敗依上述 V2 驗收紀錄。

可攜版供不安裝 Python 的 Windows 使用者啟動桌面 UI。使用與下載時一併提供的完整 `baldr` 資料夾，內含 `baldr.exe` 與 `_internal`；不要只複製 exe。版本、commit 與候選／發布狀態須看該份交付隨附的 metadata 和驗收收據，本指南不指定目前最新 exe。

開發來源新增富邦即時看盤及其打包設定，現有固定 EXE 不會因此自動更新。若之後建立新可攜版，仍須以該版實際建置及驗收結果確認 SDK、圖表資產與行情功能；富邦權限及本機憑證另依[即時看盤設定](manuals/DATA_AND_MARKET_RESEARCH.md#即時看盤)確認，既有憑證不會由此功能自動移機。新版富邦 SDK 握手以 launcher 的模組執行入口派生子程序，固定 EXE 必須另外驗收握手成功、逾時取消以及無殘留程序。

目前[143試用包](TRIAL_VERSION_GUIDE.md)含自有runtime、技術原件與139研究資料，另含task具名顯示名錄。首次啟動前放妥整包，雙擊`Launch-Baldr.cmd`建立自有state；本機新位置實測537.875秒／600秒，正常固定EXE／同版新程序與啟動器正反SHA限定通過。舊139、141c及私人帳保持；已用state、其他收藏家族與跨機仍待，詳[143 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment143-setup-work-scheduling)。

## 已保存研究更換輸出根

F07價格收藏可在完整技術來源恢復後，明選原清單、兩個外部SHA與原ID另建新副本；原清單完整bytes保留，新來源產生新ID並記映射。新清單只含明選價格收藏，其他家族與私人帳不自動搬移。操作見[收藏新副本](MACHINE_BOOTSTRAP_RUNBOOK.md#明選價格研究收藏的新副本來源工具)，原125啟動器及完整環境仍沒有自動改設定。

一般已保存推薦現在可用同一來源複製工具的 `--include-recommendations` 明選加入，legacy／canonical 原件不重新編碼；不加選項仍是原三個store。副本在原「推薦分析 → 讀取可用來源 → 選來源 → 讀取」回訪，既存125 EXE已限定驗正常Main與新程序；外部ML收據依賴未核時拒絕所選批次，回測仍可依原scope另作新副本。操作與已知限制見[Runbook](MACHINE_BOOTSTRAP_RUNBOOK.md#保存研究的新副本來源工具)與[129 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment129-recommendation-output-copy)。這是來源工具的增量，沒有替換125 EXE或搬整個試用環境。

來源工具已可為研究Registry、舊單股回測與舊推薦組合建立新副本，只重綁新索引的結果檔路徑，原金融檔不重寫。操作、預算、授權與失敗隔離見[Runbook](MACHINE_BOOTSTRAP_RUNBOOK.md#保存研究的新副本來源工具)。來源Main及既存125 EXE已驗新根原規則／結果、返回及新程序；125沒有打入這個新來源工具，不應直接以舊EXE呼叫該腳本。

technical v4另有[完整來源複製與封存恢復](MACHINE_BOOTSTRAP_RUNBOOK.md#技術來源的新副本與封存恢復來源工具)，逐bytes保留原snapshot／manifest與原plan／receipt，另建新定位鏈。明選1,951檔的匯出、移位恢復、公開查詢及既存125 EXE正常Main／比較／收藏／fresh已限定驗證，原600秒FAIL保留。恢復須使用外部固定收據SHA，不能只改根或手改原JSON；既存收藏仍綁原來源，不自動改簽。

這兩項來源工具不使整個試用包變成可攜。行情、一般推薦外部依賴與既存收藏的來源映射、私人帳及其他主機仍依完整清冊；不只換launcher冒稱完成移機。目前本機試用入口統一看[目前指定試用版](TRIAL_VERSION_GUIDE.md)，下方日期化候選留作歷史。

已移位的研究副本另可依[研究封存恢復](MACHINE_BOOTSTRAP_RUNBOOK.md#已移位研究封存的恢復)使用外部固定收據SHA建立新根；只重綁已知SQLite路徑，金融原件不重編。來源Main與新程序已限定驗原規則／結果及返回，詳[137 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment137-research-archive-restore)。這解除研究store搬動後仍綁舊根的工程缺口，固定134與整包可攜的未驗邊界保持。

## 首次設定

143沿上方試用指南使用包內啟動器首次設定；以下步驟供一般可攜版自訂外部資料根。

1. 將完整資料夾放在你有寫入權限的位置，保留來源包的所有檔案。
2. 若是新使用者，先建立自己專用且位於程式包外的行情與輸出目錄；不要複製別人的 DB、私人持倉或模型。
3. 可在 `%LOCALAPPDATA%\baldr\config.json` 指定兩個絕對路徑，或用 `BALDR_CONFIG` 指定另一份 JSON。設定檔欄位範例如下：

   ```json
   {
     "DATA_ROOT": "D:/My Baldr/market",
     "OUTPUT_ROOT": "D:/My Baldr/results",
     "THEME_RESEARCH_CATALOG_ROOT": "D:/My Baldr/theme-research"
   }
   ```

   `THEME_RESEARCH_CATALOG_ROOT` 是選用欄位，指向已存在的題材研究版本目錄；也可設同名環境變數。它只指定 UI 查找本機既有版本的位置，不建立或更改快照，也不提升來源用途、金融資格或歷史 PIT 資格。V2 題材頁在設定此根後可載入最新可讀 `price-v1`；`flow-v2` 仍須明選原 manifest。未設定時可在頁面明選目錄或歷史 manifest。目錄選擇成功後，應用可保存本機目錄偏好。其他同名環境變數優先於 JSON。程式不自動讀 `.env`。`DATA_ROOT` 與 `OUTPUT_ROOT` 分別設定；只改一個不會連動另一個。
4. 關閉程式後編輯設定，再啟動 `baldr.exe`。到「數據更新」檢查路徑、資料日期和缺件；確認來源授權後再更新。
5. 檢查更新結果中的 status、資料日期與 warnings。`passed_with_warnings` 仍需閱讀警告；missing、unknown、stale 與零筆不可互相代替。

現行 source 版也可從 `ui_qt/main.py` 啟動。source 與 portable GUI 都支援各自的環境設定流程；正式排程有獨立的 wrapper/action 契約，換 GUI 啟動方式不會默默把 Task Scheduler 的 CMD 改成 EXE。排程遷移須依[排程運維與搬機指南](SCHEDULE_OPERATIONS_AND_MIGRATION.md)逐項處理。

<a id="啟動載入畫面與圖示"></a>

## 啟動問題與圖示檢查

開發來源的固定來源ZIP建置已補Windows長路徑I/O邊界：短解壓根附加長member時亦使用extended形式，再逐檔核原bytes；外部commit、canonical路徑、SHA及原封存拒絕守衛不改。這是建置修正，不代表120資料可搬移；其v4分段收據與保存索引仍有絕對路徑綁定，不能只改啟動器或重寫原收據。原P14完整移機／保存搬移及其他主機驗收保持未完成。

載入進度只表示 UI 初始化，不表示行情新鮮度或排程成功。按 Esc／Alt+F4 會在安全階段邊界要求取消；單一同步初始化呼叫仍須先返回，既有 worker 也要合作式收尾。缺少載入背景圖時仍應保留可讀進度；啟動失敗請依該交付包標示的位置查看錯誤與 App log。

可攜版使用 `app_icon.png`，並在建立視窗前設定 `Baldr.TechnicalAnalysis` AppUserModelID，不修改 registry。Windows 釘選或圖示快取可能暫時保留舊圖；先核對交付包本身，不要把快取外觀當成程式版本證據。完整歷史行為說明見[原手冊封存章節](../09_archive/documentation_productization_20261012/originals/docs/07_guides/PORTABLE_WINDOWS.md#啟動載入畫面與圖示)。

進階日曆用途接受亦可在上述config.json或同名環境變數成對指定`CALENDAR_DAILY_ACCEPTANCE_BINDING_PATH`／`CALENDAR_DAILY_ACCEPTANCE_BINDING_SHA256`，配置檔須在程式包、正式資料與輸出之外。缺設定時保持停用；來源owner先核官方用途，外部SHA只固定該接受檔。此接點已有source及固定`675bea26`候選EXE的合成Main／fresh同版證據；真雙市場接受與正式配置仍未成立。詳[Registry手冊](manuals/RECOMMENDATION_AND_RESEARCH_LAB.md#registry-雙-run-完整期間診斷)與[具名候選QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment31固定來源候選exe與registry同版旅程)。

## 個人資料與模型

新使用者先保持私人資料和模型設定未啟用。既有使用者只能沿用已驗證的資料來源與身份：`PERSONAL_DATA_ROOT` 與 `PERSONAL_WATCHLIST_SOURCE`、`PERSONAL_JOURNAL_ROOT` 與 `PERSONAL_JOURNAL_MODE`、`PERSONAL_STORE_ROOT` 與 `PERSONAL_STORE_MODE` 要按其原契約成對設定。模型 policy 與 H20 activation 是不同設定空間，指定路徑不會自動訓練或啟用模型。

ML registry、runtime 狀態與行情根目錄分開解析；研究 registry 的 `RESEARCH_STATE_ROOT` 是其 repository root，不是 `OUTPUT_ROOT`。模型檔案存在只代表檔案在場，仍需核 lineage、source/account、cutoff、hash 與使用資格。DPAPI authority 不能直接複製成新電腦可用授權；新機需由原可信流程重新註冊。不要搬 authentication token、password、broker credential、Codex `auth.json` 或私聊 session database。

可攜版的背景程序與日誌會依版本契約寫入設定的輸出路徑；啟動時先核對畫面列出的實際設定。如果畫面無資料，先核對資料根、來源日期與 status receipt，不要以 fixture、latest 檔名或別人的模型補值。

## 子程序與排錯

- 可攜入口支援 `baldr.exe scripts/scheduled/<原腳本>.py <原參數>` 與 `baldr.exe -m <模組> <原參數>`。參數與 dry-run／preflight／execute gate 仍依原腳本；不要省略 CMD wrapper 所含的多段執行、環境、timeout 或 flags。
- 既有正式 Task 沿原 Python／CMD wrapper 管理；安裝可攜版本身不註冊、啟用、手動觸發或替換任何 Task。
- 若 Windows 顯示 SmartScreen 或簽章警告，先核對交付來源與簽章資訊；本指南不要求繞過系統保護。
- 首次無字或缺資料時，確認整個資料夾存在、JSON 為 UTF-8、roots 是程式包外的可寫絕對路徑。無 console 的 stdout／stderr 和 App 日誌依該交付版列出的實際位置核對。
- 長路徑、主機上的 Qt／Windows 差異、私人模型與自然排程執行都要依具名 QA 範圍判讀；在別台 Windows 主機啟動成功不由這份文件推定。

V2 候選回退時，先正常關閉候選，再用原研究13入口 `output/trial/Baldr-Theme-Research-13/Launch-Baldr.cmd` 啟動。各自保留原目錄與 state，不匯入、合併或複製候選資料到研究13、正式或私人資料根；不需刪包或執行資料還原。

## 歷史日常研究修正版試用（Increment66）

本機試用入口為 `output/trial/Baldr-Daily-Research-66/Launch-Baldr.cmd`。雙擊啟動；在命令列加 `--check` 只核 EXE SHA、版本和隔離設定，不開 GUI。固定來源 `ec5c9573360891595bb395fa7bbb934077c6d4c0`，版本 `2026.10.06+ec5c95733608`；候選完整目錄 `dist/candidate_ec5c95733608_44024cd5/baldr`，EXE SHA-256 `f6eb269748fe8bf711535bac7811507dc61cb889929dee4fc30f3d73e4514494`。請從本次入口啟動並保留完整候選資料夾與 `state/`，不要只複製 EXE。逐步操作、已知問題與證據分見試用入口同目錄 `TRIAL_GUIDE.md`、`KNOWN_ISSUES.md`、`DELIVERY_RECEIPT.json`。

這份包使用新隔離價庫，四股價格截至 2026-09-23、大盤截至 2026-10-14；技術封存仍唯讀依賴原 BaldrTrial 本機絕對路徑。新 `state/` 不含使用者舊持倉／清單／回測，沒有移機保證。來源與同版 EXE 的 Windows Main／fresh 已限定驗四股篩選、兩股比較、收藏重開、兩筆隔離持倉及兩個原 `1.0.0` 單股策略保存／歷史／返回；其他內含的後續研究家族未由本次 Native／EXE 旅程接受。這是未簽章本機試用候選，不是發布、真人或跨機、歷史 PIT、完整績效或完整產品 Gate；原 `0f644faa`、`4b530`、`9fa` 包與正式資料未替換。詳[Increment66 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment66日常研究修正版候選依原計畫04)。

## 試用回報修正預覽（Increment59）

本機直接使用`output/trial/Baldr-Feedback-Preview-59/Launch-Baldr.cmd`；`--check`只核對固定EXE及輸出啟動設定，不開GUI。固定來源`0f644faa0d48417fa21d7c05c59b965cd06fc884`，候選`dist/candidate_0f644faa0d48_5a011727/baldr`，EXE 56,210,840 bytes、SHA-256 `d88d9ee9e6097bb0cdcb77bc8f9d209848ab3d1e0a32a05c80adaf4ababc5b99`；應保留整個資料夾。入口同目錄的`TRIAL_GUIDE.md`、`KNOWN_ISSUES.md`與交付收據列實際操作及範圍。

這份後續開發預覽含價格研究三步引導／股票順序修正、持倉表前移、兩原策略的當次規則封存及先前第二階段增量；不是只回移UI的窄版。新輸出、Registry與私人狀態在入口`state/`，不搬舊清單、持倉或run；技術來源仍唯讀引用原固定根，請勿移動／重簽。四股行情截至2026/09/23，大盤截至10/14，價格方向缺件仍未提供。

Windows原生自動化已在固定來源與EXE各完成四股查詢、持倉空QA帳版面、兩策略正常保存／歷史／規則／返回及新程序重開；原件／金融投影一致，archive／依賴鎖／共同啟動probe另通過。未改市場／觀察清單旅程沿原證據，未宣稱本EXE全部功能重跑、使用者真帳、真人、跨機、簽章、歷史PIT或完整Gate。原4b530窄版、9fa與active_delivery保持，詳[Increment59 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment59試用回報固定候選與同版出口)。

## 後續開發候選的限定驗證

固定來源50ddb6401238850f4c782f0d99494341d28ffc66的開發候選位於本機dist/candidate_50ddb6401238_9dfeb5e8/baldr，EXE為56,188,224 bytes，SHA-256為84a14003fa9f1de5ae2856c950b6b66c1d469856b4218b9005c983b9c768c033。保留整個baldr資料夾；以本頁「首次設定」的外部設定檔解析資料／輸出／研究Registry根，再啟動該資料夾內baldr.exe。不要只搬EXE、套用測試fixture為正式資料，或把開發包寫進現有試用入口。

這份包已通過固定archive／依賴鎖與共用啟動比較，另驗Windows原生畫面的兩條保存讀回流程：已保存TPEx法人批次加精確diagnostics用途接受，以及已保存Paper配置研究的明確登錄→Registry→個股→返回。各自在來源版與EXE關閉後用新程序重開；用途／資料缺件仍拒讀，沒有改正式資料或排程。步驟分見[法人用途](manuals/DATA_AND_MARKET_RESEARCH.md#tpex法人用途接受與重開後續開發分支)、[配置登錄](manuals/WATCHLIST_AND_PORTFOLIO.md#登錄研究紀錄與跨頁重開)。

這是本機開發驗收候選，未簽章、未經真人或跨機驗收；P06使用原合成帳戶，不能代替真實帳本或完整來源資格。TPEx只限所列diagnostics，歷史PIT、評分與交易用途維持不可用。完整來源、原生範圍及收據見[Increment55 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment55p13p14固定候選native與同版出口)。既有4b530四流程試用包、原dist/baldr及active_delivery均保留。
## 2026-10-15 固定來源候選

另有固定來源`675bea262f8d25a1d5a8ade2762b7285fd11451b`的隔離候選`dist/candidate_675bea262f8d_07965800/baldr`，EXE SHA `b05f96456f36dc44036ca0688399b0cb5a85262f4a073c74a879f5ea6c970e26`。它通過原同版隔離probe與新增年度日曆binding／原Registry雙run重開、比較、返回及新程序旅程；沒有替換下表原交付或更新active_delivery。該證據仍是合成offscreen，未簽章、未驗Native真人或真實市場完整績效，不據此認定安裝／其他主機／完整產品Gate通過。完整來源與收據依[Increment31 QA](../06_qa/BALDR_DATA_POLICY_IMPLEMENTATION_20261014.md#increment31固定來源候選exe與registry同版旅程)。

## 2026-10-06 交付與驗收歷史

以下只描述 2026-10-06 兩份具名檔案，供追溯原始 build／QA；它們不是目前版本清單、下載指引或新機通過證據。

| 歷史產物 | 身份 | 當時記錄 |
|---|---|---|
| 原交付 `dist/baldr/baldr.exe` | build date `2026.10.06`；52,301,884 bytes；SHA-256 `ab0c72ef1c98f906e3d7ef14d440490ea4bf238aa53f959597636ddc2b1b263e` | 原交付仍未包含首波增量。 |
| 首波候選 `dist/candidate_4b40788bea9e_dd7335f7/baldr/baldr.exe` | source commit `4b40788bea9e74b5d5207d3d81b1e1c80394b7d6`；52,413,416 bytes；SHA-256 `6015311ff93286fa045ff04ed2a82284f812ed009cd48db79db435a2ef344410` | 固定來源候選的相同版本比較記錄見[首波 QA](../06_qa/BALDR_COMPLETION_FIRST_WAVE_20261006.md)。 |

當時具名隔離 QA 記錄了空資料設定提示、九工作區、Unicode／空格工作目錄、multiprocessing、取消與重新執行等項目；也明列 canonical 推薦保存結果重開受 no-follow guard 阻擋。Native 真人操作、真實私人模型、正式 Task 自然 run 與其他 Windows 機器未由該包驗收。該次 PASS 僅對應原 QA 指定的版本、來源和 fixture，不可外推為目前 exe、正式安裝或其他主機已通過。

## 第一版本機試用候選（2026-10-15）

依原補完計畫§0.3凍結四條主要旅程；固定來源`9fa4518c2aca87beaddef75a2b29165722da6a6c`，候選`dist/candidate_9fa4518c2aca_bdb37750/baldr`，EXE SHA `3b0c93147979b72bd4560b4bd1262e23e86b68d8ae8e8df4357d7d213f6e06fe`。本機直接使用`output/trial/Baldr-V1/Launch-Baldr.cmd`，入口先以.NET SHA核EXE再以專用config啟動；`--check`只輸出launch-info，已驗隔離設定，不需Python。原dist/baldr與active_delivery未替換。

四股試用副本、V4來源與個人狀態根位於本owner明示的BaldrTrial隔離根，實際絕對路徑在交付config.json；不要移動來源或套用正式資料根。TRIAL_GUIDE.md列四流程、來源日期／成本與問題，DELIVERY_RECEIPT.json、BUNDLE_INVENTORY.json及INPUT_INVENTORY.json保存固定身份。這是未簽章的本機候選；不是發布、其他主機安裝或真人接受。新機仍沿原安裝Runbook，不直接複製私人根／排程／帳戶。
