"""擷取並解析 MOPS `t05st01` 員工酬勞／不提撥公告明細（補強 TPEx Bucket 6 缺乏員工紅利轉增資欄位事件）。

從 `mops_capture_v1/raw/t05st01/{sym}_roc{year}.html` 中找出與員工酬勞／紅利／不提撥相關之公告按鈕，
使用 `curl.exe` POST `https://mopsov.twse.com.tw/mops/web/ajax_t05st01` (`step=2`) 取得完整公告內文、
保留原始 HTML 與 SHA-256，並嚴格區分「明確全數現金發放／不提撥」與「發行新股轉增資／不明確」。
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
MOPS_DIR = OUTPUT / "arena_e0_e3_gap_audit_work_20261111_v1" / "mops_capture_v1"
RAW_DIR = MOPS_DIR / "raw"
DETAIL_DIR = RAW_DIR / "t05st01_detail"
OUT_JSON = MOPS_DIR / "t05st01_employee_comp_details.json"

MOPS_T05_DETAIL_URL = "https://mopsov.twse.com.tw/mops/web/ajax_t05st01"


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _strip_html(html: str) -> str:
    txt = re.sub(r"<script[^>]*>.*?</script>", " ", html, flags=re.S | re.I)
    txt = re.sub(r"<style[^>]*>.*?</style>", " ", txt, flags=re.S | re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = txt.replace("&nbsp;", " ")
    return " ".join(txt.split())


def _curl_post(url: str, body: str, referer: str) -> tuple[int, bytes, str | None]:
    for attempt in range(1, 4):
        try:
            res = subprocess.run(
                [
                    "curl.exe",
                    "-sS",
                    "--max-time",
                    "25",
                    "-H",
                    f"Referer: {referer}",
                    "-H",
                    "Content-Type: application/x-www-form-urlencoded; charset=UTF-8",
                    "-d",
                    body,
                    url,
                ],
                capture_output=True,
            )
            if res.returncode == 0 and len(res.stdout) > 200:
                return 200, res.stdout, None
            err = res.stderr.decode("utf-8", errors="replace") if res.stderr else f"rc={res.returncode}"
            if attempt < 3:
                time.sleep(1.5 * attempt)
                continue
            return 0, res.stdout, err
        except Exception as exc:
            if attempt < 3:
                time.sleep(1.5 * attempt)
                continue
            return 0, b"", str(exc)
    return 0, b"", "unreachable"


def _extract_emp_buttons(html: str) -> list[dict[str, str]]:
    btns: list[dict[str, str]] = []
    for line in re.findall(r"<tr[^>]*>((?:(?!<tr).)*?)</tr>", html, re.S | re.I):
        if not ("員工酬勞" in line or "員工紅利" in line or "不提撥" in line or "不分配員工" in line):
            continue
        if "限制員工權利" in line or "員工認股權" in line or "庫藏股轉讓員工" in line or "收買限制員工" in line:
            continue
        seq_m = re.search(r"seq_no\.value='([^']+)'", line)
        time_m = re.search(r"spoke_time\.value='([^']+)'", line)
        date_m = re.search(r"spoke_date\.value='([^']+)'", line)
        co_m = re.search(r"co_id\.value='([^']+)'", line)
        tk_m = re.search(r"TYPEK\.value='([^']+)'", line)
        if not (seq_m and time_m and date_m and co_m and tk_m):
            continue
        plain = _strip_html(line)
        btns.append(
            {
                "co_id": co_m.group(1),
                "typek": tk_m.group(1),
                "spoke_date": date_m.group(1),
                "spoke_time": time_m.group(1),
                "seq_no": seq_m.group(1),
                "list_snippet": plain[:240],
            }
        )
    return btns


def _classify_emp_detail(plain: str) -> str:
    # 嚴格分類：必須在公告主旨與內容中確認是否有發行股票或全數現金／不提撥
    if any(k in plain for k in ("轉增資發行新股", "發行新股案", "股票酬勞", "以發行新股方式", "發放股票")):
        # 注意有些公司標題寫 "全數以現金發放" 但仍含標準問答文字；檢查具體數額說明
        if "不發放" not in plain and "0股" not in plain.replace(" ", ""):
            return "stock_employee_bonus_issued"
    if any(k in plain for k in ("不提撥", "不分配", "不發放員工酬勞", "未發放員工酬勞", "均以現金", "全數以現金", "均採現金", "以現金發放", "全數現金", "皆以現金")):
        if "轉增資發行新股" in plain:
            return "ambiguous_mentions_both_cash_and_new_shares"
        return "explicit_cash_only_or_zero_allocation"
    return "ambiguous_requires_manual_text_review"


def main() -> None:
    DETAIL_DIR.mkdir(parents=True, exist_ok=True)
    mops_res = json.loads((MOPS_DIR / "mops_exact_terms_results.json").read_text(encoding="utf-8"))

    targets: list[dict[str, Any]] = []
    seen_btns: set[tuple[str, str, str, str]] = set()
    for ev in mops_res:
        if ev["group"] not in ("bucket6_tpex_remaining", "bucket1_twse_quan_non_exact", "bucket9_3_tpex_rows"):
            continue
        t05_rel = ev.get("t05st01_list_path", "")
        if not t05_rel:
            continue
        p = MOPS_DIR / t05_rel
        if not p.exists():
            continue
        btns = _extract_emp_buttons(p.read_text(encoding="utf-8", errors="replace"))
        for b in btns:
            bk = (b["co_id"], b["spoke_date"], b["spoke_time"], b["seq_no"])
            if bk not in seen_btns:
                seen_btns.add(bk)
                targets.append({"event_key": ev["event_key"], "group": ev["group"], **b})

    print(f"找到相關員工酬勞／紅利 MOPS t05st01 明細公告數: {len(targets)}")
    out_rows: list[dict[str, Any]] = []
    class_counts: Counter[str] = Counter()

    for idx, t in enumerate(targets, 1):
        fname = f"{t['co_id']}_{t['spoke_date']}_{t['spoke_time']}_seq{t['seq_no']}_{t['typek']}.html"
        fpath = DETAIL_DIR / fname
        body = (
            f"firstin=true&TYPEK={t['typek']}&co_id={t['co_id']}"
            f"&spoke_date={t['spoke_date']}&spoke_time={t['spoke_time']}&seq_no={t['seq_no']}&step=2"
        )
        if fpath.exists() and fpath.stat().st_size > 200:
            raw_bytes = fpath.read_bytes()
            code, err = 200, None
        else:
            code, raw_bytes, err = _curl_post(MOPS_T05_DETAIL_URL, body, "https://mopsov.twse.com.tw/mops/web/t05st01")
            fpath.write_bytes(raw_bytes)
            time.sleep(0.35)
        plain = _strip_html(raw_bytes.decode("utf-8", errors="replace"))
        cls = _classify_emp_detail(plain)
        class_counts[cls] += 1
        out_rows.append(
            {
                **t,
                "http_status": code,
                "error": err,
                "raw_path": f"raw/t05st01_detail/{fname}",
                "sha256": _sha256_bytes(raw_bytes),
                "classification": cls,
                "plain_text": plain[:1800],
            }
        )

    OUT_JSON.write_text(
        json.dumps(
            {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "total_notices": len(out_rows),
                "classification_counts": dict(class_counts),
                "notices": out_rows,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print("完成 t05st01 員工酬勞明細擷取! 分類計數:", dict(class_counts))


if __name__ == "__main__":
    main()
