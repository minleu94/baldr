"""逐標的核驗原件並統計單日季報研究因子覆蓋。"""
import csv
from collections import Counter
from datetime import date
from pathlib import Path
import sys

from ml_module.research_quarterly_factors import factors
from scripts.research.read_quarterly_evidence import read_asof


def main() -> None:
    if len(sys.argv) != 6 or sys.argv[5] != '--retrospective-assumption':
        raise ValueError('explicit --retrospective-assumption required; historical custody not established')
    index, root, decision, limit = Path(sys.argv[1]), Path(sys.argv[2]), date.fromisoformat(sys.argv[3]), int(sys.argv[4])
    with index.open(encoding="utf-8-sig", newline="") as stream:
        symbols = sorted({row["stock_code"] for row in csv.DictReader(stream)})[:limit]
    counts = Counter()
    for symbol in symbols:
        rows = read_asof(index, decision, symbol, evidence_root=root, retrospective_assumption=True)
        periods = sorted({row["period"] for row in rows}, reverse=True)
        income = [row for row in rows if row["statement"] == "income_statement" and row["proof_verified"]]
        single = {row["period"] for row in income if row["basis"] in ("single_quarter", "single_quarter_and_ytd")}
        if not income:
            counts["no_income_rows"] += 1
        elif not single:
            counts["no_single_quarter_income"] += 1
        elif not any(f"{int(p[:4])-1:04d}-{p[5:]}" in single for p in single):
            counts["no_matched_prior_year_quarter"] += 1
        for period in periods:
            values = factors(rows, period, decision)
            if values:
                counts.update(values.keys())
                counts["symbols_with_factor"] += 1
                break
        else:
            counts["no_factor"] += 1
    print({"decision": decision.isoformat(), "symbols": len(symbols), "coverage": dict(counts),
           "scope": "僅索引中標的；歷史可得日期為回溯假設，不得供訓練",
           "retrospective_assumption": True, "training_eligible": False})


if __name__ == "__main__":
    main()
