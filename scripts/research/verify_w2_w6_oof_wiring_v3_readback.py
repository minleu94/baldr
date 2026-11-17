#!/usr/bin/env python3
"""
獨立讀回驗證腳本：arena_w2_w6_oof_wiring_schema_v3.zip（驗證 3,073 日、460,950 列、454,426 scoped 與反假造/反洩漏檢查）
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
W2_W6_V3_DIR = ROOT / "output/ml_arena_w2_w6_oof_wiring_schema_20261111_v3"
W2_W6_V3_ZIP = W2_W6_V3_DIR / "arena_w2_w6_oof_wiring_schema_v3.zip"
W2_W6_V3_SHA = W2_W6_V3_DIR / "arena_w2_w6_oof_wiring_schema_v3.zip.sha256"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    actual = sha256_file(W2_W6_V3_ZIP)
    assert actual == W2_W6_V3_SHA.read_text(encoding="ascii").strip().split()[0], "v3_sidecar_sha_mismatch"

    with ZipFile(W2_W6_V3_ZIP) as zv3:
        assert zv3.testzip() is None
        manifest = json.loads(zv3.read("manifest.json").decode("utf-8"))
        expert_m = json.loads(zv3.read("w2_expert_feature_availability_manifest.json").decode("utf-8"))
        val_code = zv3.read("validate_oof_and_wiring.py").decode("utf-8")
        rows = list(csv.DictReader(io.TextIOWrapper(gzip.open(zv3.open("w6_causal_maturity_date_index.csv.gz")), encoding="utf-8-sig")))

    assert manifest["oof_predictions_included"] is False
    assert expert_m["oof_predictions_present"] is False
    assert manifest["counts"]["decision_dates"] == len(rows) == 3073
    assert manifest["counts"]["e0_e3_v7_total_rows"] == 460950
    assert manifest["counts"]["e0_e3_v7_scoped_candidate_rows"] == 454426

    by_date = {r["decision_date"]: r for r in rows}
    assert by_date["2024-01-11"]["top150_candidate_rows_on_date"] == "150"
    assert '"prior_decision_date": "2025-06-16", "matured_count": 146, "total_scoped_count": 147' in by_date["2025-07-15"]["partial_matured_boundary_dates_json"]
    assert by_date["2025-07-16"]["partial_matured_boundary_dates_json"] == "[]"

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        vp = tmp / "val.py"
        vp.write_text(val_code, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("w2v3_val", vp)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        # Negative test 1: fake OOF rejected
        fake = tmp / "fake.csv"
        fake.write_text(
            "sample_id,symbol,decision_date,decision_at,label_available_at,expert_id,fold_id,train_max_label_available_at,y_pred_raw,is_real_model_oof\n"
            "observed-2330-2024-01-11,2330,2024-01-11,2024-01-11T15:00:00+08:00,2024-02-15T09:05:00+08:00,exp1,1,2024-01-11T09:05:00+08:00,0.01,false\n",
            encoding="utf-8",
        )
        try:
            mod.validate_oof_csv(fake)
            raise AssertionError("fake_not_rejected")
        except ValueError as exc:
            assert "non_real_oof" in str(exc)

        # Negative test 2: causal leak rejected
        leak = tmp / "leak.csv"
        leak.write_text(
            "sample_id,symbol,decision_date,decision_at,label_available_at,expert_id,fold_id,train_max_label_available_at,y_pred_raw,is_real_model_oof\n"
            "observed-2330-2024-01-11,2330,2024-01-11,2024-01-11T15:00:00+08:00,2024-02-15T09:05:00+08:00,exp1,1,2024-01-12T09:05:00+08:00,0.01,true\n",
            encoding="utf-8",
        )
        try:
            mod.validate_oof_csv(leak)
            raise AssertionError("leak_not_rejected")
        except ValueError as exc:
            assert "causal_leakage" in str(exc)

        # Positive test: accepts valid metadata targeting E0-E3 v7 2330-2024-01-11
        ok = tmp / "ok.csv"
        ok.write_text(
            "sample_id,symbol,decision_date,decision_at,label_available_at,expert_id,fold_id,train_max_label_available_at,y_pred_raw,is_real_model_oof\n"
            "observed-2330-2024-01-11,2330,2024-01-11,2024-01-11T15:00:00+08:00,2024-02-15T09:05:00+08:00,exp1,1,2024-01-11T09:05:00+08:00,0.01,true\n",
            encoding="utf-8",
        )
        res = mod.validate_oof_csv(ok, {"observed-2330-2024-01-11"})
        assert res["status"] == "passed"

    print(f"READBACK PASSED W2/W6 v3: sha256={actual}, dates={len(rows)}, scoped=454426, neg_tests_passed=2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
