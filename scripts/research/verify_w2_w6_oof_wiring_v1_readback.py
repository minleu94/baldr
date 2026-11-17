"""W2／W6 OOF 接線契約與因果成熟索引 v1 獨立讀回驗證腳本。

驗證項目：
1. ZIP CRC 與 SHA-256 核對、JSON Schema 與 manifest 完整性；
2. 嚴格確認 `oof_predictions_included=False`，無任何假造 OOF 數值或假 IC；
3. 從真實 E0-E3 v5 獨立逐列重算並核對 3,023 決策日之 `matured_prior_decision_date_count`、
   `fully_matured_prior_decision_date_count` 與 `cumulative_matured_scoped_samples_at_T`；
4. 實測 `validate_oof_and_wiring.py`：確認合法樣本通過，並注入非真實標記 (`is_real_model_oof=false`) 與
   未來標籤洩漏 (`train_max_label_available_at > decision_at`) 負案例確認皆被拒絕。
"""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import datetime
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
PACK_DIR = ROOT / "output/ml_arena_w2_w6_oof_wiring_schema_20261111_v1"
PACK_ZIP = PACK_DIR / "arena_w2_w6_oof_wiring_schema_v1.zip"
E0_E3_V5 = ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip"
RECEIPT_OUT = ROOT / "output/tasks/baldr-arena-next-data-packs-20261111/evidence/w2_w6_oof_wiring_v1_readback_verification.json"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _sha256_member(zf: ZipFile, member: str) -> str:
    h = hashlib.sha256()
    with zf.open(member) as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def main() -> int:
    actual_sha = _sha256_file(PACK_ZIP)
    sidecar_sha = (PACK_DIR / f"{PACK_ZIP.name}.sha256").read_text(encoding="ascii").strip().split()[0]
    receipt = json.loads((PACK_DIR / "build_receipt.json").read_text(encoding="utf-8"))
    assert actual_sha == sidecar_sha == receipt["output_zip_sha256"]

    with ZipFile(PACK_ZIP) as zf:
        assert zf.testzip() is None
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["oof_predictions_included"] is False
        for mem, meta in manifest["artifacts"].items():
            assert _sha256_member(zf, mem) == meta["sha256"], f"sha_mismatch:{mem}"
        expert_manifest = json.loads(zf.read("w2_expert_feature_availability_manifest.json").decode("utf-8"))
        assert expert_manifest["oof_predictions_present"] is False
        for sch in ("schemas/oof_expert_predictions_schema.v1.json", "schemas/w6_hedge_weights_schema.v1.json", "schemas/w5_group_calibration_schema.v1.json"):
            json.loads(zf.read(sch).decode("utf-8"))
        validator_src = zf.read("validate_oof_and_wiring.py").decode("utf-8")
        with zf.open("w6_causal_maturity_date_index.csv.gz") as raw, gzip.GzipFile(fileobj=raw, mode="rb") as gz:
            idx_rows = list(csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")))

    assert len(idx_rows) == 3023
    # 獨立以 E0-E3 v5 驗算索引每一列
    avail_by_date: dict[str, list[datetime]] = defaultdict(list)
    dec_at_by_date: dict[str, datetime] = {}
    with ZipFile(E0_E3_V5) as e5, e5.open("arena_cross_market_e0_e3_model_matrix.csv.gz") as raw, gzip.GzipFile(fileobj=raw, mode="rb") as gz:
        for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
            d = row["decision_date"].strip()
            dec_at_by_date[d] = datetime.fromisoformat(row["decision_at"].strip())
            if row["forward_excess_return_total_return_bp"].strip() != "" and row["label_available_at"].strip() != "":
                avail_by_date[d].append(datetime.fromisoformat(row["label_available_at"].strip()))

    # 獨立以 E0-E3 v5 驗算索引每一列（使用 min/max 日期時間邊界與全成熟前綴和）
    date_bounds: list[tuple[str, int, datetime, datetime, list[datetime]]] = []
    for d_str in sorted(avail_by_date):
        ts_list = avail_by_date[d_str]
        date_bounds.append((d_str, len(ts_list), min(ts_list), max(ts_list), ts_list))

    partial_checked = 0
    for r in idx_rows:
        d = r["decision_date"]
        t_dt = dec_at_by_date[d]
        exp_any = 0
        exp_full = 0
        exp_cum = 0
        for pd_str, n_sc, mn_ts, mx_ts, ts_list in date_bounds:
            if pd_str >= d:
                break
            if mn_ts > t_dt:
                continue
            if mx_ts <= t_dt:
                exp_any += 1
                exp_full += 1
                exp_cum += n_sc
            else:
                cnt = sum(1 for ts in ts_list if ts <= t_dt)
                exp_any += 1
                exp_cum += cnt
        assert int(r["matured_prior_decision_date_count"]) == exp_any
        assert int(r["fully_matured_prior_decision_date_count"]) == exp_full
        assert int(r["cumulative_matured_scoped_samples_at_T"]) == exp_cum
        if r["partial_matured_boundary_dates_json"] != "[]":
            partial_checked += 1

    # 實測 validate_oof_and_wiring.py 正負案例
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        vp = td / "validate_oof_and_wiring.py"
        vp.write_text(validator_src, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("w2_w6_val", vp)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        good_csv = td / "good.csv"
        good_csv.write_text(
            "sample_id,symbol,decision_date,decision_at,label_available_at,expert_id,fold_id,train_max_label_available_at,y_pred_raw,is_real_model_oof\n"
            "s1,2330,2020-01-02,2020-01-02T15:00:00+08:00,2020-02-10T09:05:00+08:00,exp_a,f1,2020-01-02T09:05:00+08:00,0.01,true\n",
            encoding="utf-8",
        )
        assert mod.validate_oof_csv(good_csv)["status"] == "passed"

        fake_csv = td / "fake.csv"
        fake_csv.write_text(
            "sample_id,symbol,decision_date,decision_at,label_available_at,expert_id,fold_id,train_max_label_available_at,y_pred_raw,is_real_model_oof\n"
            "s1,2330,2020-01-02,2020-01-02T15:00:00+08:00,2020-02-10T09:05:00+08:00,exp_a,f1,2020-01-02T09:05:00+08:00,0.01,false\n",
            encoding="utf-8",
        )
        try:
            mod.validate_oof_csv(fake_csv)
            raise AssertionError("fake_oof_was_not_rejected")
        except ValueError:
            pass

        leak_csv = td / "leak.csv"
        leak_csv.write_text(
            "sample_id,symbol,decision_date,decision_at,label_available_at,expert_id,fold_id,train_max_label_available_at,y_pred_raw,is_real_model_oof\n"
            "s1,2330,2020-01-02,2020-01-02T15:00:00+08:00,2020-02-10T09:05:00+08:00,exp_a,f1,2020-01-03T09:05:00+08:00,0.01,true\n",
            encoding="utf-8",
        )
        try:
            mod.validate_oof_csv(leak_csv)
            raise AssertionError("causal_leak_was_not_rejected")
        except ValueError:
            pass

    out = {
        "status": "passed_w2_w6_oof_wiring_v1_readback",
        "archive": str(PACK_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "archive_sha256": actual_sha,
        "decision_dates_verified": len(idx_rows),
        "partial_boundary_dates": partial_checked,
        "negative_tests_rejected": ["is_real_model_oof=false", "train_max_label_available_at>decision_at"],
    }
    RECEIPT_OUT.parent.mkdir(parents=True, exist_ok=True)
    RECEIPT_OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
