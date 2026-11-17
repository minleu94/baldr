#!/usr/bin/env python3
"""Independent full readback & negative causal boundary verifier for W2/W6 Wiring v2."""
from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
W2_DIR = ROOT / "output/ml_arena_w2_w6_oof_wiring_schema_20261111_v2"
W2_ZIP = W2_DIR / "arena_w2_w6_oof_wiring_schema_v2.zip"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    actual_sha = sha256_file(W2_ZIP)
    side_sha = (W2_DIR / f"{W2_ZIP.name}.sha256").read_text(encoding="ascii").strip().split()[0]
    assert actual_sha == side_sha

    with zipfile.ZipFile(W2_ZIP) as z2:
        assert z2.testzip() is None
        manifest = json.loads(z2.read("manifest.json").decode("utf-8"))
        qmd = z2.read("quality_report.md").decode("utf-8")
        val_src = z2.read("validate_oof_and_wiring.py").decode("utf-8")
        rows = {
            r["decision_date"]: r
            for r in csv.DictReader(io.TextIOWrapper(gzip.open(z2.open("w6_causal_maturity_date_index.csv.gz")), encoding="utf-8-sig"))
        }

    assert len(rows) == 3073
    assert "2024-01-24" in rows and "2024-04-16" in rows
    assert manifest["oof_predictions_included"] is False
    assert "2025-07-15T23:59:59+08:00" in qmd
    assert "146/147" in qmd and "147/147" in qmd

    r_0715 = json.loads(rows["2025-07-15"]["partial_matured_boundary_dates_json"])
    assert {"prior_decision_date": "2025-06-16", "matured_count": 146, "total_scoped_count": 147} in r_0715
    assert rows["2025-07-16"]["partial_matured_boundary_dates_json"] == "[]"

    # Load validate_oof_and_wiring.py from ZIP and run negative + positive tests
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        vmod_path = tp / "validate_oof_and_wiring.py"
        vmod_path.write_text(val_src, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("v_oof", vmod_path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules["v_oof"] = mod
        spec.loader.exec_module(mod)

        # Positive test
        good_csv = tp / "good.csv"
        good_csv.write_text(
            "sample_id,symbol,decision_date,decision_at,label_available_at,expert_id,fold_id,train_max_label_available_at,y_pred_raw,is_real_model_oof\n"
            "observed-2330-2024-01-24,2330,2024-01-24,2024-01-24T15:00:00+08:00,2024-03-01T09:05:00+08:00,exp1,f1,2024-01-24T09:05:00+08:00,12.5,true\n",
            encoding="utf-8",
        )
        res = mod.validate_oof_csv(good_csv, {"observed-2330-2024-01-24"})
        assert res["status"] == "passed"

        # Negative test 1: fake OOF rejected
        fake_csv = tp / "fake.csv"
        fake_csv.write_text(
            "sample_id,symbol,decision_date,decision_at,label_available_at,expert_id,fold_id,train_max_label_available_at,y_pred_raw,is_real_model_oof\n"
            "observed-2330-2024-01-24,2330,2024-01-24,2024-01-24T15:00:00+08:00,2024-03-01T09:05:00+08:00,exp1,f1,2024-01-24T09:05:00+08:00,12.5,false\n",
            encoding="utf-8",
        )
        try:
            mod.validate_oof_csv(fake_csv, {"observed-2330-2024-01-24"})
            raise AssertionError("fake_oof_should_fail")
        except ValueError:
            pass

        # Negative test 2: causal leakage rejected (e.g. 4763 maturing 23:59 used at 15:00!)
        leak_csv = tp / "leak.csv"
        leak_csv.write_text(
            "sample_id,symbol,decision_date,decision_at,label_available_at,expert_id,fold_id,train_max_label_available_at,y_pred_raw,is_real_model_oof\n"
            "observed-2330-2025-07-15,2330,2025-07-15,2025-07-15T15:00:00+08:00,2025-08-12T09:05:00+08:00,exp1,f1,2025-07-15T23:59:59+08:00,12.5,true\n",
            encoding="utf-8",
        )
        try:
            mod.validate_oof_csv(leak_csv, {"observed-2330-2025-07-15"})
            raise AssertionError("causal_leakage_should_fail")
        except ValueError:
            pass

    print(
        json.dumps({
            "status": "passed_w2_w6_oof_wiring_v2_readback",
            "zip_sha256": actual_sha,
            "decision_dates": len(rows),
            "w6_min20_ready_dates": manifest["counts"]["w6_min20_matured_dates_ready_count"],
            "partial_boundary_dates": manifest["counts"]["partial_boundary_decision_dates_count"],
            "verified_2025_07_15_partial": r_0715,
            "verified_2025_07_16_full": True,
            "negative_tests_passed": ["reject_non_real_oof", "reject_23_59_59_causal_leak"],
        }, ensure_ascii=False, indent=2)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
