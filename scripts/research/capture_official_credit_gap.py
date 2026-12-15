"""擷取公開歷史信用報表原件至隔離任務目錄，不回填時鐘或正式資料。"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/tasks/p0-ml-research-20261215/official_credit_gap_20261118_30_v1"
DAYS = ("20261118", "20261119", "20261120", "20261123", "20261124", "20261125", "20261126", "20261127", "20261130")
BASE = {"twse": "https://www.twse.com.tw/exchangeReport/MI_MARGN",
        "tpex": "https://www.tpex.org.tw/web/stock/margin_trading/margin_balance/margin_bal_result.php"}


def validate(data: dict, venue: str, day: str) -> dict:
    if venue not in BASE or data.get("date") != day or str(data.get("stat", "")).lower() != "ok":
        raise ValueError("回應日期、交易所或狀態不符")
    expected = 16 if venue == "twse" else 20
    candidates = [t for t in data.get("tables", []) if isinstance(t, dict) and len(t.get("fields", [])) == expected
                  and t.get("fields", [])[:2] == ["代號", "名稱"]]
    if len(candidates) != 1:
        raise ValueError("明細表欄位不符或不唯一")
    table = candidates[0]
    rows = table.get("data")
    if not isinstance(rows, list) or not rows or any(not isinstance(row, list) or len(row) != expected for row in rows):
        raise ValueError("明細列格式不符")
    keys = [str(row[0]).strip() for row in rows]
    if any(not key for key in keys) or len(set(keys)) != len(keys):
        raise ValueError("明細代碼缺失或重複")
    return {"rows": len(rows), "fields": table["fields"], "title": table.get("title"),
            "first_symbol": keys[0], "last_symbol": keys[-1]}


def capture(out: Path, days: tuple[str, ...]) -> None:
    # 僅建立新的任務資料夾，不覆寫原件或正式資料。
    if not out.resolve().is_relative_to((ROOT / "output/tasks/p0-ml-research-20261215").resolve()):
        raise ValueError("capture must stay in isolated task output")
    if not days or len(set(days)) != len(days):
        raise ValueError("invalid capture days")
    for day in days:
        if len(day) != 8 or not day.isascii() or not day.isdigit():
            raise ValueError("invalid date")
        datetime.strptime(day, "%Y%m%d")
    out.mkdir(parents=True, exist_ok=False)
    receipts = []
    for day in days:
        for venue in ("twse", "tpex"):
            roc = f"{int(day[:4])-1911}/{day[4:6]}/{day[6:]}"
            params = ({"response": "json", "date": day, "selectType": "ALL"} if venue == "twse"
                      else {"l": "zh-tw", "o": "json", "d": roc})
            url = BASE[venue] + "?" + urlencode(params)
            try:
                req = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
                with urlopen(req, timeout=20) as response:
                    raw = response.read(12_000_001)
                    if len(raw) > 12_000_000:
                        raise ValueError("回應過大")
                    observed = datetime.now(timezone.utc).isoformat()
                    parsed = json.loads(raw.decode("utf-8-sig"))
                    detail = validate(parsed, venue, day)
                    digest = hashlib.sha256(raw).hexdigest()
                    filename = f"{venue}_{day}_{digest}.json"
                    with (out / filename).open("xb") as stream:
                        stream.write(raw)
                    receipts.append({"venue": venue, "requested_date": day, "observed_at_utc": observed,
                                     "url": url, "http_status": response.status, "sha256": digest,
                                     "bytes": len(raw), "file": filename, **detail})
            except Exception as exc:
                # 保留失敗原因並繼續其他日期；未通過驗證的回應不視為原件。
                receipts.append({"venue": venue, "requested_date": day, "error_type": type(exc).__name__,
                                 "message": str(exc)[:160]})
            time.sleep(0.5)
    result = {"schema": "baldr.research.credit_gap_capture.v1", "requested_days": list(days),
              "candidate_only": True, "formal_pit": False, "promotion_eligible": False,
              "limitation": "擷取日證明最早本次已觀察，不能推定歷史發布或最初版本；資料單位與修訂尚待核對",
              "receipts": receipts}
    with (out / "capture_receipt.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    failed = [r for r in receipts if "error_type" in r]
    print(json.dumps({"requested": len(days)*2, "captured": len(receipts)-len(failed),
                      "failed": failed, "output": str(out), "formal_pit": False}, ensure_ascii=False))


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--next-session', action='store_true', help='另存 12/01 相鄰報表以核對 11/30')
    args = parser.parse_args()
    if args.next_session:
        capture(ROOT / 'output/tasks/p0-ml-research-20261215/official_credit_20261201_v1', ('20261201',))
    else:
        capture(OUT, DAYS)


if __name__ == "__main__":
    main()
