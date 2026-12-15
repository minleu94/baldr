"""擷取單日官方 TPEx 法人報表，僅供回溯缺列診斷。"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/tasks/p0-ml-research-20261215/tpex_flow_20261209_v1"
BASE = "https://www.tpex.org.tw/web/stock/3insti/daily_trade/3itrade_hedge_result.php"


def validate(payload: dict) -> list[list]:
    if payload.get("date") != "20261209" or str(payload.get("stat", "")).lower() != "ok":
        raise ValueError("unexpected date or status")
    matches = [t for t in payload.get("tables", []) if isinstance(t, dict) and isinstance(t.get("data"), list)
               and t["data"] and all(isinstance(r, list) and len(r) >= 24 for r in t["data"])]
    if len(matches) != 1:
        raise ValueError("unexpected or ambiguous table")
    rows = matches[0]["data"]
    codes = [str(r[0]).strip() for r in rows]
    if any(not c for c in codes) or len(set(codes)) != len(codes):
        raise ValueError("invalid or duplicate code")
    return rows


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=False)
    url = BASE + "?" + urlencode({"l": "zh-tw", "o": "json", "d": "115/12/09", "se": "AL"})
    request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urlopen(request, timeout=30) as response:
        raw = response.read(12_000_001)
        if len(raw) > 12_000_000:
            raise ValueError("response too large")
        observed = datetime.now(timezone.utc).isoformat()
        payload = json.loads(raw.decode("utf-8-sig"))
        rows = validate(payload)
        digest = hashlib.sha256(raw).hexdigest()
        with (OUT / "tpex_20261209.json").open("xb") as stream:
            stream.write(raw)
        receipt = {"source_url": url, "http_status": response.status, "report_date": "2026-12-09",
                   "observed_at_utc": observed, "sha256": digest, "bytes": len(raw), "rows": len(rows),
                   "candidate_only": True, "formal_pit": False,
                   "limitation": "擷取時間在決策日後，不代表原始發布版本或歷史可得時間"}
        with (OUT / "receipt.json").open("x", encoding="utf8") as stream:
            json.dump(receipt, stream, ensure_ascii=False, indent=2)
        print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
