"""只在記憶體查驗官方指定日信用資料路線，不寫入正式或候選資料庫。"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROUTES = {
    "twse": ("https://www.twse.com.tw/exchangeReport/MI_MARGN",
             {"response": "json", "date": "20261118", "selectType": "ALL"}),
    "tpex": ("https://www.tpex.org.tw/web/stock/margin_trading/margin_balance/margin_bal_result.php",
             {"l": "zh-tw", "o": "json", "d": "115/11/18"}),
}


def main() -> None:
    results = {}
    for name, (base, params) in ROUTES.items():
        url = base + "?" + urlencode(params)
        started = datetime.now(timezone.utc).isoformat()
        try:
            request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
            with urlopen(request, timeout=20) as response:
                body = response.read(12_000_001)
                if len(body) > 12_000_000:
                    raise ValueError("response too large")
                data = json.loads(body.decode("utf-8-sig"))
                tables = data.get("tables", [])
                results[name] = {"status": response.status, "observed_at_utc": started,
                                 "response_sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body),
                                 "response_date": data.get("date"), "stat": data.get("stat"),
                                 "table_row_counts": [len(t.get("data", [])) for t in tables if isinstance(t, dict)],
                                 "table_fields": [t.get("fields", []) for t in tables if isinstance(t, dict)],
                                 "rows_at_root": len(data.get("aaData", []))}
        except (HTTPError, URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            results[name] = {"observed_at_utc": started, "error_type": type(exc).__name__,
                             "status": getattr(exc, "code", None)}
    print(json.dumps({"requested_report_date": "2026-11-18", "routes": results,
                      "limitation": "只探測回應，未保存原始檔、未驗證逐列單位與歷史版本"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
