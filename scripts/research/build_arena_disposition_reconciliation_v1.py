#!/usr/bin/env python3
"""建置 7,690 筆權利對價未知列與 2,683 筆缺標籤列之逐列／逐事件／逐配對狀態重整包 v1。

嚴格區分 `row_grain` (v8 sample_id 列數)、`pair_grain` (sample-event 配對數) 與 `event_grain` (事件鍵數)，
絕不跨粒度直接加總，並保持 v8 與 E0–E3 v4 不可變且 formal label-eligible = 0。
產物輸出於 `output/arena_rights_and_open_status_reconciliation_20261111_v1(.zip)`
及 `output/tasks/baldr-arena-data-completion-20261108-01/evidence/status_reconciliation_v1.json`。
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
V8_ZIP = ROOT / "output" / "ml_arena_liquid150_open_recovered_20261109_v8" / "arena_liquid150_full_candidate_matrix_v8.zip"
V5_ZIP = ROOT / "output" / "arena_rights_label_candidates_20261111_v5.zip"
AUDIT144_ZIP = ROOT / "output" / "arena_twse_twt49u_quan_144_terms_audit_20261111_v1.zip"
V4743_ZIP = ROOT / "output" / "arena_tpex_rights_label_candidates_4743_20140825_v2.zip"
SPOTCHECK_JSON = ROOT / "output" / "tasks" / "baldr-arena-data-completion-20261108-01" / "evidence" / "open_daily_endpoint_spotcheck_v1_readback.json"

OUT_DIR = ROOT / "output" / "arena_rights_and_open_status_reconciliation_20261111_v1"
OUT_ZIP = ROOT / "output" / "arena_rights_and_open_status_reconciliation_20261111_v1.zip"
EVIDENCE_SUMMARY = ROOT / "output" / "tasks" / "baldr-arena-data-completion-20261108-01" / "evidence" / "status_reconciliation_v1.json"

EXPECTED_V8_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_csv_gz(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with gzip.open(path, "wt", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    if OUT_DIR.exists() or OUT_ZIP.exists():
        raise FileExistsError(f"拒絕覆寫已存在產物: {OUT_DIR} / {OUT_ZIP}")
    assert _sha256_file(V8_ZIP) == EXPECTED_V8_SHA256

    v5_sha = _sha256_file(V5_ZIP)
    audit144_sha = _sha256_file(AUDIT144_ZIP)
    v4743_sha = _sha256_file(V4743_ZIP)
    spotcheck_data = json.loads(SPOTCHECK_JSON.read_text(encoding="utf-8"))

    # 讀取 v5 候選與未解視窗
    with zipfile.ZipFile(V5_ZIP) as z5:
        v5_cand_by_sid = {
            r["sample_id"]: r
            for r in csv.DictReader(io.TextIOWrapper(z5.open("rights_label_candidates.csv"), encoding="utf-8-sig"))
        }
        v5_unres_by_pair = {
            (r["sample_id"], r["event_key"]): r
            for r in csv.DictReader(io.TextIOWrapper(z5.open("unresolved_event_windows.csv"), encoding="utf-8-sig"))
        }

    with zipfile.ZipFile(AUDIT144_ZIP) as za:
        audit144_by_key = {
            r["event_key"]: r
            for r in csv.DictReader(io.TextIOWrapper(za.open("twt49u_quan_144_event_audit.csv"), encoding="utf-8-sig"))
        }

    # 讀取 v8 母體兩類未入標列與輔助表
    with zipfile.ZipFile(V8_ZIP) as z8:
        with gzip.open(z8.open("rights_unknown_sample_events.csv.gz"), "rt", encoding="utf-8-sig") as f:
            raw_rights_pairs = list(csv.DictReader(f))
        with io.TextIOWrapper(z8.open("source_recovery/open_capture_missing_label_candidates.csv"), encoding="utf-8-sig") as f:
            miss_cand_by_sid = {r["sample_id"]: r for r in csv.DictReader(f)}
        recovery_summary_v8 = json.loads(z8.read("target_audit/open_recovered_label_recovery_summary_v1.json").decode("utf-8"))

        rights_rows_v8: dict[str, dict] = {}
        missing_open_rows_v8: list[dict] = []
        with gzip.open(z8.open("arena_liquid150_full_candidate_matrix.csv.gz"), "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                st = r["label_status"]
                if st == "excluded_rights_consideration_unknown_in_holding_window":
                    rights_rows_v8[r["sample_id"]] = r
                elif st == "missing_stock_open_endpoint":
                    missing_open_rows_v8.append(r)

    assert len(rights_rows_v8) == 7690
    assert len(missing_open_rows_v8) == 2683

    # 一、7,690 筆權利對價未知列 (row vs pair vs event 粒度嚴格分流)
    pairs_by_sid: dict[str, list[dict]] = defaultdict(list)
    active_rights_pairs = []
    for p in raw_rights_pairs:
        if p["sample_id"] in rights_rows_v8:
            pairs_by_sid[p["sample_id"]].append(p)
            active_rights_pairs.append(p)
    assert len(pairs_by_sid) == 7690
    assert len(active_rights_pairs) == 7697

    rights_row_records = []
    row_class_counts = Counter()
    pair_class_counts = Counter()
    event_status_map: dict[str, dict] = {}

    for sid in sorted(rights_rows_v8):
        mr = rights_rows_v8[sid]
        plist = sorted(pairs_by_sid[sid], key=lambda x: f"{x['symbol']}:{x['effective_date']}")
        event_keys = [f"{p['symbol']}:{p['effective_date']}" for p in plist]
        venues = sorted({p["venue"] for p in plist})
        action_labels = sorted({p["action_label"] for p in plist})

        if sid in v5_cand_by_sid:
            cand = v5_cand_by_sid[sid]
            row_disposition = "scoped_candidate_verified_in_v5"
            detail_note = cand["terms_event_state"]
            cand_bp = cand["candidate_forward_excess_return_total_return_bp"]
            sidecar_ref = f"arena_rights_label_candidates_20261111_v5.zip ({cand['event_key']})"
        elif len(plist) > 1:
            row_disposition = "unresolved_multi_rights_event_window"
            detail_note = "; ".join(
                v5_unres_by_pair[(sid, ek)]["resolution_blocker"]
                if (sid, ek) in v5_unres_by_pair
                else "unprocessed_twse_quanxi_window"
                for ek in event_keys
            )
            cand_bp = ""
            sidecar_ref = "v5/unresolved_event_windows.csv + uncaptured_quanxi"
        else:
            p0 = plist[0]
            ek = event_keys[0]
            if (sid, ek) in v5_unres_by_pair:
                row_disposition = f"twse_quan_unresolved:{v5_unres_by_pair[(sid, ek)]['resolution_blocker']}"
                detail_note = v5_unres_by_pair[(sid, ek)]["resolution_blocker"]
                sidecar_ref = "v5/unresolved_event_windows.csv"
            elif p0["venue"] == "TWSE" and p0["action_label"] == "權息":
                row_disposition = "unresolved_scope_twse_quanxi_not_processed"
                detail_note = "twse_twt49u_quanxi_deferred_to_subsequent_round"
                sidecar_ref = "none"
            elif p0["venue"] == "TPEx":
                row_disposition = f"unresolved_scope_tpex_{p0['action_label']}_not_processed"
                detail_note = "tpex_rights_unknown_deferred_to_subsequent_round"
                sidecar_ref = "none"
            else:
                raise ValueError(f"未預期權利分類: {sid} {p0}")
            cand_bp = ""

        row_class_counts[row_disposition] += 1
        rights_row_records.append(
            {
                "sample_id": sid,
                "symbol": mr["symbol"],
                "decision_date": mr["decision_date"],
                "entry_date": mr["entry_date"],
                "exit_date": mr["exit_date"],
                "parent_label_status": mr["label_status"],
                "rights_pair_count_for_row": str(len(plist)),
                "action_event_count_holding20": mr["action_event_count_holding20"],
                "venues_json": json.dumps(venues, ensure_ascii=False),
                "action_labels_json": json.dumps(action_labels, ensure_ascii=False),
                "event_keys_json": json.dumps(event_keys, ensure_ascii=False),
                "row_disposition_v5": row_disposition,
                "resolution_detail": detail_note,
                "candidate_forward_excess_return_total_return_bp": cand_bp,
                "sidecar_reference": sidecar_ref,
                "formal_label_status_unchanged": "True",
            }
        )

    for p in active_rights_pairs:
        sid = p["sample_id"]
        ek = f"{p['symbol']}:{p['effective_date']}"
        if sid in v5_cand_by_sid and v5_cand_by_sid[sid]["event_key"] == ek:
            p_status = "scoped_candidate_verified_in_v5"
        elif (sid, ek) in v5_unres_by_pair:
            p_status = f"twse_quan_unresolved:{v5_unres_by_pair[(sid, ek)]['resolution_blocker']}"
        elif p["venue"] == "TWSE" and p["action_label"] == "權息":
            p_status = "unresolved_scope_twse_quanxi_not_processed"
        elif p["venue"] == "TPEx":
            p_status = f"unresolved_scope_tpex_{p['action_label']}_not_processed"
        else:
            raise ValueError(f"未預期配對分類: {sid} {ek}")
        pair_class_counts[p_status] += 1

        if ek not in event_status_map:
            event_status_map[ek] = {
                "event_key": ek,
                "venue": p["venue"],
                "symbol": p["symbol"],
                "effective_date": p["effective_date"],
                "action_label": p["action_label"],
                "source_event_id": p["source_event_id"],
                "pair_count_in_7690_rows": 0,
                "v5_candidate_pairs": 0,
                "unresolved_pairs": 0,
                "twt49u_144_formula_status": audit144_by_key[ek]["formula_status"] if ek in audit144_by_key else "",
                "event_disposition": "",
            }
        event_status_map[ek]["pair_count_in_7690_rows"] += 1
        if p_status == "scoped_candidate_verified_in_v5":
            event_status_map[ek]["v5_candidate_pairs"] += 1
        else:
            event_status_map[ek]["unresolved_pairs"] += 1

    event_rows_out = []
    event_disposition_counts = Counter()
    for ek in sorted(event_status_map):
        ev = event_status_map[ek]
        if ev["v5_candidate_pairs"] > 0 and ev["unresolved_pairs"] == 0:
            ev["event_disposition"] = "fully_scoped_candidate_in_v5"
        elif ev["v5_candidate_pairs"] > 0 and ev["unresolved_pairs"] > 0:
            ev["event_disposition"] = "partially_scoped_candidate_in_v5_with_remaining_window_blockers"
        elif ek in audit144_by_key:
            ev["event_disposition"] = f"twse_quan_144_non_promoted:{audit144_by_key[ek]['formula_status']}"
        elif ev["venue"] == "TWSE" and ev["action_label"] == "權":
            ev["event_disposition"] = "excluded_4_baseline_keyless_events"
        elif ev["venue"] == "TWSE" and ev["action_label"] == "權息":
            ev["event_disposition"] = "unresolved_scope_twse_quanxi_250_remaining"
        else:
            ev["event_disposition"] = f"unresolved_scope_tpex_{ev['action_label']}"
        event_disposition_counts[ev["event_disposition"]] += 1
        event_rows_out.append({k: str(v) for k, v in ev.items()})

    # 二、2,683 筆缺標籤列 (missing_stock_open_endpoint)
    missing_row_records = []
    missing_bucket_counts = Counter()
    missing_65_keys = set()
    spotchecked_keys = set()
    for r in spotcheck_data.get("results", []):
        if r.get("open_verified") or r.get("symbol"):
            spotchecked_keys.add((str(r["symbol"]), str(r["trade_date"] if "trade_date" in r else r["session_date"])))

    for mr in sorted(missing_open_rows_v8, key=lambda x: x["sample_id"]):
        sid = mr["sample_id"]
        mc = miss_cand_by_sid[sid]
        act_cnt = int(mr["action_event_count_holding20"])
        en_ok = mc["entry_candidate_status"] == "unique_positive_open"
        ex_ok = mc["exit_candidate_status"] == "unique_positive_open"

        if act_cnt == 0 and en_ok and ex_ok:
            bucket = "blocked_zero_event_count_does_not_prove_factor_one"
        elif act_cnt == 0 and not (en_ok and ex_ok):
            bucket = "not_recomputed_incomplete_stock_open_endpoints"
        elif act_cnt >= 1 and not (en_ok and ex_ok):
            bucket = "blocked_stock_open_endpoint_missing"
            if not en_ok:
                missing_65_keys.add((mr["symbol"], mr["entry_date"]))
            if not ex_ok:
                missing_65_keys.add((mr["symbol"], mr["exit_date"]))
        else:
            # 雙方開盤皆存在但因子/權利狀態阻擋 (v8 為 3 筆 TPEx 除權待核對或複合視窗)
            bucket = "blocked_by_action_factor_or_rights_status"

        missing_bucket_counts[bucket] += 1
        missing_row_records.append(
            {
                "sample_id": sid,
                "symbol": mr["symbol"],
                "decision_date": mr["decision_date"],
                "entry_date": mr["entry_date"],
                "exit_date": mr["exit_date"],
                "parent_label_status": mr["label_status"],
                "action_event_count_holding20": mr["action_event_count_holding20"],
                "entry_candidate_status": mc["entry_candidate_status"],
                "exit_candidate_status": mc["exit_candidate_status"],
                "twse_action_gap_target_status": mc["twse_action_gap_target_status"],
                "disposition_bucket": bucket,
                "formal_label_status_unchanged": "True",
            }
        )

    assert sum(missing_bucket_counts.values()) == 2683
    assert missing_bucket_counts["blocked_zero_event_count_does_not_prove_factor_one"] == 2008
    assert missing_bucket_counts["not_recomputed_incomplete_stock_open_endpoints"] == 607
    assert missing_bucket_counts["blocked_stock_open_endpoint_missing"] == 65
    assert missing_bucket_counts["blocked_by_action_factor_or_rights_status"] == 3

    summary = {
        "schema_version": "baldr.arena.rights_and_open_status_reconciliation.v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_archives": {
            "v8": {"path": V8_ZIP.relative_to(ROOT).as_posix(), "sha256": EXPECTED_V8_SHA256},
            "rights_candidates_v5": {"path": V5_ZIP.relative_to(ROOT).as_posix(), "sha256": v5_sha},
            "twt49u_quan_144_audit_v1": {"path": AUDIT144_ZIP.relative_to(ROOT).as_posix(), "sha256": audit144_sha},
            "tpex_4743_v2": {"path": V4743_ZIP.relative_to(ROOT).as_posix(), "sha256": v4743_sha},
        },
        "rights_unknown_reconciliation": {
            "grain_warning": "7,690 rows != 7,697 sample-event pairs because 7 sample_ids (3665-2014-06-30..07-08) intersect BOTH 3665:2014-07-10 (權息) and 3665:2014-07-30 (權).",
            "row_grain_total": len(rights_row_records),
            "row_grain_breakdown": dict(sorted(row_class_counts.items())),
            "pair_grain_total": len(active_rights_pairs),
            "pair_grain_breakdown": dict(sorted(pair_class_counts.items())),
            "event_grain_total": len(event_rows_out),
            "event_grain_breakdown": dict(sorted(event_disposition_counts.items())),
            "note_on_v5_total_rows": "v5 holds 1,988 rows total: all 1,988 belong to v8's 7,690 rights-unknown parent rows (80 v4 + 20 4743_v2 + 1,888 net-new TWSE 權), leaving 5,702 unique rows without candidate sidecar.",
        },
        "missing_open_reconciliation": {
            "row_grain_total": 2683,
            "mutually_exclusive_buckets": dict(sorted(missing_bucket_counts.items())),
            "blocked_stock_open_65_unique_missing_keys_count": len(missing_65_keys),
            "v8_recovery_summary_reference_counts": recovery_summary_v8["candidate_status_counts"],
            "note_on_4743_20140829": "observed-4743-2014-07-31 is inside v8's 7,690 rights-unknown rows (NOT the 2,683 missing-open bucket); it appeared as 1 unresolved row only inside 4743_v1 sidecar and is now resolved (open=63.80) in 4743_v2 and v5.",
        },
        "governance": {
            "parent_v8_modified": False,
            "e0_e3_v4_modified": False,
            "formal_label_eligible_rows": 0,
            "historical_pit_qualified": False,
            "global_source_action_coverage_complete": False,
            "global_label_comparability_gate_passed": False,
        },
    }

    OUT_DIR.mkdir(parents=True, exist_ok=False)
    _write_csv_gz(
        OUT_DIR / "rights_unknown_row_status_7690.csv.gz",
        list(rights_row_records[0].keys()),
        rights_row_records,
    )
    _write_csv_gz(
        OUT_DIR / "rights_unknown_event_status_505.csv.gz",
        list(event_rows_out[0].keys()),
        event_rows_out,
    )
    _write_csv_gz(
        OUT_DIR / "missing_open_endpoint_row_status_2683.csv.gz",
        list(missing_row_records[0].keys()),
        missing_row_records,
    )
    (OUT_DIR / "status_reconciliation_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (OUT_DIR / "README.md").write_text(
        "# Baldr 7,690 權利未知與 2,683 缺開盤端點狀態重整包 v1\n\n"
        "- 嚴格分開 `row`（列：7,690 與 2,683）、`pair`（樣本－事件配對：7,697）與 `event`（事件：505）三種粒度，不跨粒度直接加總。\n"
        "- `observed-3665-2014-06-30..07-08` 共 7 列同時落在 TWSE「權息」(`3665:2014-07-10`) 與 TWSE「權」(`3665:2014-07-30`)。\n"
        "- 正式 `label-eligible` 維持 `0`，`v8` 與 `E0–E3 v4` 維持完全不變。\n",
        encoding="utf-8",
    )

    members = sorted(p for p in OUT_DIR.rglob("*") if p.is_file())
    manifest = {
        "schema_version": "baldr.arena.rights_and_open_status_reconciliation_manifest.v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "members": {
            m.relative_to(OUT_DIR).as_posix(): {"bytes": m.stat().st_size, "sha256": _sha256_file(m)}
            for m in members
        },
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zout:
        for mf in sorted(p for p in OUT_DIR.rglob("*") if p.is_file()):
            zout.write(mf, arcname=mf.relative_to(OUT_DIR).as_posix())

    zip_sha = _sha256_file(OUT_ZIP)
    with zipfile.ZipFile(OUT_ZIP, "r") as zin:
        assert zin.testzip() is None
        with gzip.open(zin.open("rights_unknown_row_status_7690.csv.gz"), "rt", encoding="utf-8-sig") as f:
            r7690 = list(csv.DictReader(f))
        with gzip.open(zin.open("rights_unknown_event_status_505.csv.gz"), "rt", encoding="utf-8-sig") as f:
            e505 = list(csv.DictReader(f))
        with gzip.open(zin.open("missing_open_endpoint_row_status_2683.csv.gz"), "rt", encoding="utf-8-sig") as f:
            m2683 = list(csv.DictReader(f))
        assert len(r7690) == 7690 and len(e505) == 505 and len(m2683) == 2683

    summary["package_readback"] = {
        "zip_path": OUT_ZIP.relative_to(ROOT).as_posix(),
        "zip_bytes": OUT_ZIP.stat().st_size,
        "zip_sha256": zip_sha,
        "crc_check_passed": True,
        "verified_row_counts": {"rights_rows": len(r7690), "rights_events": len(e505), "missing_open_rows": len(m2683)},
    }
    EVIDENCE_SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Built", OUT_ZIP, "bytes=", OUT_ZIP.stat().st_size, "sha256=", zip_sha)


if __name__ == "__main__":
    main()
