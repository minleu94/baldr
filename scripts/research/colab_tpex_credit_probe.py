"""短暫 Colab 擷取單日公開 TPEx 原件，完成後釋放工作階段。"""
from __future__ import annotations

from decimal import Decimal, ROUND_CEILING
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import time

from scripts.research.capture_official_credit_gap import ROOT, validate
from scripts.research.colab_budget import initialize, reserve, settle
from scripts.research.run_colab_incremental import invoke, usage
from scripts.research.run_v27_trees import transfer

OUT = ROOT / "output/tasks/p0-ml-research-20261215/colab_tpex_credit_20261211_v1"
BUDGET = ROOT / "output/tasks/colab-budget-20261215/budget.sqlite"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=False)
    before, _, active = usage()
    if active or before < Decimal("1"):
        raise ValueError("colab busy or insufficient balance")
    session = "baldr-credit-" + secrets.token_hex(5)
    with sqlite3.connect(BUDGET) as budget:
        initialize(budget, 2500)
        reserve(budget, session, 100)
        try:
            invoke(["new", "--session", session], timeout=150)
            code = b'''import json, hashlib, datetime, urllib.request, urllib.parse
url = 'https://www.tpex.org.tw/web/stock/margin_trading/margin_balance/margin_bal_result.php?' + urllib.parse.urlencode({'l':'zh-tw','o':'json','d':'115/12/11'})
req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0','Accept':'application/json'})
with urllib.request.urlopen(req, timeout=30) as response:
    raw = response.read(12000001)
    if len(raw) > 12000000:
        raise ValueError('too large')
    observed = datetime.datetime.now(datetime.timezone.utc).isoformat()
    doc = json.loads(raw.decode('utf-8-sig'))
    if doc.get('date') != '20261211' or str(doc.get('stat','')).lower() != 'ok':
        raise ValueError('date or status mismatch')
    open('/content/baldr_tpex_credit_20261211.json','xb').write(raw)
    print('BALDR=' + json.dumps({'sha256':hashlib.sha256(raw).hexdigest(), 'bytes':len(raw), 'observed_at_utc':observed, 'status':response.status}))
'''
            output = invoke(["exec", "--session", session, "--timeout", "60"], code, 75)
            matches = re.findall(r"BALDR=(\{[^\n]+\})", output)
            if len(matches) != 1:
                raise ValueError("missing remote receipt")
            metadata = json.loads(matches[0])
            raw = transfer(session, "baldr_tpex_credit_20261211.json")
            if len(raw) != metadata["bytes"] or hashlib.sha256(raw).hexdigest() != metadata["sha256"]:
                raise ValueError("transfer hash mismatch")
            detail = validate(json.loads(raw), "tpex", "20261211")
            with (OUT / "tpex_20261211.json").open("xb") as stream:
                stream.write(raw)
            with (OUT / "receipt.json").open("x", encoding="utf8") as stream:
                json.dump({**metadata, **detail, "source": "tpex_legacy_public", "candidate_only": True,
                           "formal_pit": False, "promotion_eligible": False}, stream, ensure_ascii=False, indent=2)
            print(json.dumps({"captured": True, "rows": detail["rows"], "sha256": metadata["sha256"],
                              "observed_at_utc": metadata["observed_at_utc"]}, ensure_ascii=False), flush=True)
        finally:
            try:
                invoke(["stop", "--session", session], timeout=40)
            except (RuntimeError, TimeoutError, subprocess.TimeoutExpired):
                pass
            after = None
            for _ in range(3):
                try:
                    remaining, _, active = usage()
                    if active == 0:
                        after = remaining
                        break
                except (RuntimeError, ValueError, subprocess.TimeoutExpired):
                    pass
                time.sleep(3)
            if after is None:
                raise RuntimeError("could not confirm runtime release; budget remains reserved")
            if after <= before:
                spent = int(((before - after) * 100).to_integral_value(rounding=ROUND_CEILING))
                settle(budget, session, spent)
                print(json.dumps({"balance_before": str(before), "balance_after": str(after),
                                  "active": 0, "spent_centicu": spent}), flush=True)
            else:
                raise RuntimeError("usage balance inconsistent; budget remains reserved")


if __name__ == "__main__":
    main()
