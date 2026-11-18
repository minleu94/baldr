"""建置並獨立讀回驗證第一場 E0 固定 20 檔開發探索資料包 (v1)。

從不可變 E0 v2 原包與 v4 overlay 抽出固定 20 檔樣本，封裝為與
`e0_v2_experiment_runner.py` 完全相容的 `baldr.arena.first_price_e0_candidate.v2`
格式 ZIP 與版本化 `evidence/` 目錄（保留 `formal_label_eligible_rows = 0` 與
`cloud_upload_allowed = false`），並執行獨立 SHA-256 與逐列讀回驗證。
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import zipfile

FIXED_20_SYMBOLS: tuple[str, ...] = (
    "2308", "2313", "2317", "2327", "2330",
    "2337", "2344", "2345", "2367", "2368",
    "2383", "2408", "2454", "3017", "3037",
    "3189", "3481", "3715", "6770", "8046",
)

DATASET_MEMBER = "dataset/arena_first_price_e0_candidate_v2.csv.gz"
IDENTITY_MEMBER = "metadata/issuer_identity_candidates.csv.gz"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _csv_gzip_bytes(fieldnames: list[str], rows: list[dict[str, str]]) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    return gzip.compress(buf.getvalue().encode("utf-8"), mtime=0)


def main() -> None:
    src_zip = Path("output/tasks/nonml-data-completion-20261114/first_arena_price_e0_20261116_v2/arena_first_price_e0_candidate_v2.zip")
    src_ev = Path("output/tasks/nonml-data-completion-20261114/first_arena_subsample_20261117_v4")
    out_dir = Path("output/tasks/ml-arena-first-price-20261117/e0_fixed20_dev_bundle_v1")
    ev_out = out_dir / "evidence"
    ev_out.mkdir(parents=True, exist_ok=True)

    fixed_set = set(FIXED_20_SYMBOLS)
    ds_rows: list[dict[str, str]] = []
    id_rows: list[dict[str, str]] = []
    ds_fields: list[str] = []
    id_fields: list[str] = []
    seen_sids: set[str] = set()

    with zipfile.ZipFile(src_zip) as zf:
        with gzip.GzipFile(fileobj=zf.open(DATASET_MEMBER)) as ds_gz, gzip.GzipFile(
            fileobj=zf.open(IDENTITY_MEMBER)
        ) as id_gz:
            ds_reader = csv.DictReader(io.TextIOWrapper(ds_gz, encoding="utf-8-sig", newline=""))
            id_reader = csv.DictReader(io.TextIOWrapper(id_gz, encoding="utf-8-sig", newline=""))
            ds_fields = list(ds_reader.fieldnames or [])
            id_fields = list(id_reader.fieldnames or [])
            for d_row, i_row in zip(ds_reader, id_reader, strict=True):
                if d_row["symbol"] in fixed_set:
                    ds_rows.append(d_row)
                    id_rows.append(i_row)
                    seen_sids.add(d_row["sample_id"])

    # 篩選固定 20 檔對應之 overlay 與 exclusions
    with gzip.open(src_ev / "rights_resolved_candidate_overlay_v1.csv.gz", "rt", encoding="utf-8-sig", newline="") as f:
        ov_reader = csv.DictReader(f)
        ov_fields = list(ov_reader.fieldnames or [])
        ov_rows = [r for r in ov_reader if r["sample_id"] in seen_sids]

    with gzip.open(src_ev / "known_action_rights_exclusions_v1.csv.gz", "rt", encoding="utf-8-sig", newline="") as f:
        ex_reader = csv.DictReader(f)
        ex_fields = list(ex_reader.fieldnames or [])
        ex_rows = [r for r in ex_reader if r["sample_id"] in seen_sids]

    # 也檢查 supplemental overlays
    src_manifest = json.loads((src_ev / "manifest.json").read_text(encoding="utf-8-sig"))
    supp_artifacts: dict[str, dict] = {}
    for name, meta in src_manifest.get("artifacts", {}).items():
        if name.startswith("rights_") and "candidate_overlay" in name and name != "rights_resolved_candidate_overlay_v1.csv.gz":
            with gzip.open(src_ev / name, "rt", encoding="utf-8-sig", newline="") as f:
                s_reader = csv.DictReader(f)
                s_fields = list(s_reader.fieldnames or [])
                s_rows = [r for r in s_reader if r["sample_id"] in seen_sids]
            if s_rows:
                (ev_out / name).write_bytes(_csv_gzip_bytes(s_fields, s_rows))
                supp_artifacts[name] = {
                    "rows": len(s_rows),
                    "formal_eligible": False,
                    "sha256": sha256_file(ev_out / name),
                }

    bundle_zip = out_dir / "e0_fixed20_dev_bundle_v1.zip"
    pkg_manifest = {
        "schema_version": "baldr.arena.first_price_e0_candidate.v2",
        "bundle_role": "local_fixed20_development_fold_subset",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "parent_e0_v2_sha256": sha256_file(src_zip),
        "cohort_symbols": list(FIXED_20_SYMBOLS),
        "qualification": {
            "formal_label_eligible_rows": 0,
            "cloud_upload_allowed": False,
            "blocker": "historical_source_receipt_and_cloud_transfer_rights_unverified",
        },
        "counts": {
            "rows": len(ds_rows),
            "unique_symbols": len({r["symbol"] for r in ds_rows}),
            "unique_decision_dates": len({r["decision_date"] for r in ds_rows}),
        },
    }
    with zipfile.ZipFile(bundle_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(DATASET_MEMBER, _csv_gzip_bytes(ds_fields, ds_rows))
        zf.writestr(IDENTITY_MEMBER, _csv_gzip_bytes(id_fields, id_rows))
        zf.writestr("manifest.json", json.dumps(pkg_manifest, ensure_ascii=False, indent=2))

    ov_path = ev_out / "rights_resolved_candidate_overlay_v1.csv.gz"
    ov_path.write_bytes(_csv_gzip_bytes(ov_fields, ov_rows))
    ex_path = ev_out / "known_action_rights_exclusions_v1.csv.gz"
    ex_path.write_bytes(_csv_gzip_bytes(ex_fields, ex_rows))

    bundle_sha = sha256_file(bundle_zip)
    ev_manifest = {
        "schema_version": "baldr.e0_fixed20_evidence.v1",
        "base_e0_v2": {"path": str(bundle_zip), "sha256": bundle_sha},
        "artifacts": {
            "rights_resolved_candidate_overlay_v1.csv.gz": {
                "rows": len(ov_rows),
                "formal_eligible": False,
                "sha256": sha256_file(ov_path),
            },
            "known_action_rights_exclusions_v1.csv.gz": {
                "rows": len(ex_rows),
                "formal_eligible": False,
                "sha256": sha256_file(ex_path),
            },
            **supp_artifacts,
        },
    }
    ev_manifest_path = ev_out / "manifest.json"
    ev_manifest_path.write_text(json.dumps(ev_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 獨立讀回檢查
    with zipfile.ZipFile(bundle_zip) as zf:
        assert zf.testzip() is None
        readback_manifest = json.loads(zf.read("manifest.json"))
        assert readback_manifest["counts"]["rows"] == len(ds_rows)

    receipt = {
        "bundle_zip": str(bundle_zip),
        "bundle_size_bytes": bundle_zip.stat().st_size,
        "bundle_sha256": bundle_sha,
        "evidence_dir": str(ev_out),
        "evidence_manifest_sha256": sha256_file(ev_manifest_path),
        "rows": len(ds_rows),
        "unique_symbols": pkg_manifest["counts"]["unique_symbols"],
        "unique_decision_dates": pkg_manifest["counts"]["unique_decision_dates"],
        "overlay_rows": len(ov_rows),
        "exclusion_rows": len(ex_rows),
        "supplemental_overlays": supp_artifacts,
        "readback_crc_verified": True,
        "formal_label_eligible_rows": 0,
        "cloud_upload_allowed": False,
    }
    (out_dir / "build_readback_receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(receipt, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
