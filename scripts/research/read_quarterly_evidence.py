"""唯讀篩選 Round6 季報證據，不自動授予正式訓練資格。"""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import io
from pathlib import Path
import sys


PIN = "f282b7d4edc9e7ad5f3e56911f17c90cf6e91cc3d4ae3171fd7e0e3cfcc75403"


def read_asof(path: Path, decision: date, symbol: str, *, evidence_root: Path | None = None,
              retrospective_assumption: bool = False) -> list[dict]:
    return read_asof_many(path, decision, [symbol], evidence_root=evidence_root,
                          retrospective_assumption=retrospective_assumption)[symbol]


def read_asof_many(path: Path, decision: date, symbols: list[str], *,
                   evidence_root: Path | None = None, retrospective_assumption: bool = False) -> dict[str, list[dict]]:
    """單次讀取並驗證索引，批次內對每份原件只計算一次雜湊。"""
    result, _ = _read_asof_many(path, decision, symbols, evidence_root=evidence_root, isolate_errors=False,
                                retrospective_assumption=retrospective_assumption)
    return result


def read_asof_many_with_exclusions(path: Path, decision: date, symbols: list[str], *,
                                   evidence_root: Path | None = None,
                                   retrospective_assumption: bool = False) -> tuple[dict[str, list[dict]], dict[str, str]]:
    """單股資料或憑證錯誤時清空該股；索引整體雜湊失敗仍拒絕整批。"""
    return _read_asof_many(path, decision, symbols, evidence_root=evidence_root, isolate_errors=True,
                           retrospective_assumption=retrospective_assumption)


def _read_asof_many(path: Path, decision: date, symbols: list[str], *,
                    evidence_root: Path | None, isolate_errors: bool,
                    retrospective_assumption: bool) -> tuple[dict[str, list[dict]], dict[str, str]]:
    if retrospective_assumption is not True:
        raise ValueError('actual source observation clock is not established; explicit retrospective assumption required')
    if not symbols or len(set(symbols)) != len(symbols) or any(not s.strip() for s in symbols):
        raise ValueError("invalid symbol list")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("evidence index hash mismatch")
    result = {symbol: [] for symbol in symbols}
    excluded: dict[str, str] = {}
    checked: dict[Path, str] = {}
    with io.StringIO(raw.decode("utf-8-sig"), newline="") as stream:
        for row in csv.DictReader(stream):
            symbol = row["stock_code"]
            if symbol not in result or symbol in excluded:
                continue
            try:
                uploaded = datetime.fromisoformat(row["official_latest_pdf_upload_taipei"])
                if uploaded.utcoffset() != timedelta(hours=8):
                    raise ValueError("upload timezone must be Taipei")
                available = uploaded.date() + timedelta(days=1)
                if available > decision:
                    continue
                value = Decimal(row["normalized_value"])
                if not value.is_finite() or not row["primary_pdf_sha256"] or not row["listing_sha256"]:
                    raise ValueError("invalid row evidence")
                if evidence_root is not None:
                    references = [(row["primary_pdf_rel"], row["primary_pdf_sha256"]),
                                  (row["listing_rel"], row["listing_sha256"])]
                    for part in row["pdf_evidence"].split(";"):
                        filename, digest, _ = part.split(":", 2)
                        references.append((f"round6/raw/pdf/{row['period']}/{filename}", digest))
                    root = evidence_root.resolve()
                    for relative, expected in references:
                        candidate = (root / relative).resolve()
                        if not candidate.is_relative_to(root):
                            raise ValueError("evidence path escapes root")
                        if candidate not in checked:
                            checked[candidate] = hashlib.sha256(candidate.read_bytes()).hexdigest()
                        if checked[candidate] != expected:
                            raise ValueError("source evidence hash mismatch")
            except (ValueError, InvalidOperation, OSError) as exc:
                if not isolate_errors:
                    raise
                result[symbol] = []
                excluded[symbol] = 'invalid_or_unverified_quarterly_source'
                continue
            result[symbol].append({"period": row["period"], "statement": row["statement_type"],
                           "item": row["item_code"], "value": str(value), "basis": row["cum_vs_single"],
                           "available_date": available.isoformat(), "restated": row["is_restated"],
                           "pdf_sha256": row["primary_pdf_sha256"], "proof_verified": evidence_root is not None,
                           "availability_basis": "assumed_upload_next_day_not_observed_custody",
                           "actual_observed_at": None, "training_eligible": False, "formal_pit": False})
    return result, excluded


if __name__ == "__main__":
    import argparse
    import json
    parser = argparse.ArgumentParser()
    parser.add_argument('index')
    parser.add_argument('decision')
    parser.add_argument('symbol')
    parser.add_argument('evidence_root', nargs='?')
    parser.add_argument('period', nargs='?')
    parser.add_argument('--retrospective-assumption', action='store_true')
    args = parser.parse_args()
    rows = read_asof(Path(args.index), date.fromisoformat(args.decision), args.symbol,
                     evidence_root=Path(args.evidence_root) if args.evidence_root else None,
                     retrospective_assumption=args.retrospective_assumption)
    print(json.dumps({"symbol": args.symbol, "decision": args.decision, "rows": len(rows),
                      "periods": sorted({row["period"] for row in rows}),
                      "restated_rows": sum(row["restated"] == "true" for row in rows),
                      "retrospective_assumption": True, "training_eligible": False}, ensure_ascii=False))
    if args.period:
        from ml_module.research_quarterly_factors import factors
        print({key: str(value) for key, value in factors(rows, args.period, date.fromisoformat(args.decision)).items()})
