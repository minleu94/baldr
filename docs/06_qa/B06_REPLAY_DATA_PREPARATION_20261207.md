# B06 推薦歷史重播：逐股資料準備

**狀態：已實作並完成定向及隔離串接驗證；自然排程與完整產品驗收尚未完成。** 本次只調整 replay provider 的逐股資料切分，未改候選數、日期解析、排序、分數、精度或來源資格判定。

## 變更與定向契約

原流程對每一候選股反覆掃描整個行情 frame。現在先依正規化代號建立一次位置索引，再依原始首見順序與原候選上限逐股取資料；每股仍經既有日期解析、cutoff 與 scorer。新增測試涵蓋整數／字串代號、重複 index、未到 available_date 的列、原輸入及 attrs 不變、排序和零候選上限。

修正後執行 replay、數值差異、history preflight、filter shadow／legacy、portfolio parity、provider handoff 與 execution state 等測試：**119 passed、1 skipped**。這些定向測試不等於自然排程、所有推薦功能或 PIT 來源資格的驗收。

## 固定合成資料對照

以固定 500 股 × 170 日、候選上限 200、合成 scorer 與固定時鐘，在 12 個新程序各交錯執行三次舊版及三次現版；比較逐股 scorer 輸入與順序、frame index／型別／attrs、DTO 與診斷 hash，兩種資料情境各自全部相同。舊版 provider SHA-256 `e30bcf375c1256877f79e15fc87b4decfda83f9db0e36608bd11a79be44412eb`；現版 SHA-256 `a56e92b3261e1111250e474347095d48c5fb30c4a747923806ad1e1286a5bec0`。

| 固定行情 | 舊版中位數 | 現版中位數 | 減少 | 舊／新程序峰值 working set 中位數 |
|---|---:|---:|---:|---:|
| 數字型 YYYYMMDD | 0.886 秒 | 0.493 秒 | 44.4% | 236,310,528／236,294,144 bytes |
| 混合日期與重複 index | 0.892 秒 | 0.516 秒 | 42.1% | 241,778,688／242,245,632 bytes |

這是小樣本、合成行情與 scorer 的資料準備量測，不是實際 scorer、完整推薦、自然排程或跨程序 p95。量測使用的 scorer 未建立 canonical child execution，不能用此 hash 宣稱 canonical child 完整等價。混合日期沿既有 parser 發出推斷警告，未隱藏。

另以同一隔離 SQLite 建立兩股各 190 日行情，實際執行技術指標發布、內建 scorer 的歷史 replay、canonical child 保存與重開；固定隨機呼叫識別後，保留及移除 cutoff 後資料的完整 decision 相同。此單次串接驗證含實際 provider 與保存，但行情是合成 fixture，並非自然 Quick bundle 或正式來源驗收。另以同版執行技術指標、typed replay、UI lineage、排程及保存定向回歸 **167 passed、3 skipped**；三項因本機無建立符號連結權限略過，另以 junction 補測 root no-follow。

本機原始收據及樣本位於 `C:/Users/archi/.codex/visualizations/2026/12/06/01a24aec-7d46-7a50-b34c-1639a22e68e9/` 的 `b06-final-tests-qa/summary.json`、`b06-final-benchmark-qa/summary.json`、`b06-final-benchmark/`、`backend-integrated-qa/summary.json` 及 `long-forward-red-b09-qa/summary.json`。後者仍保留另一路 forward 長路徑的修正前失敗；上述已完成 Job 均自然排空，路徑僅為本機保存位置。
