from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest


COLAB_DIR = Path(__file__).resolve().parents[1] / "colab_distribution"
if str(COLAB_DIR) not in sys.path:
    sys.path.insert(0, str(COLAB_DIR))

from baldr_arena.e0_candidate_v2_readonly_adapter import (  # noqa: E402
    CandidateBundleError,
    FEATURE_FIELDS,
    audit_candidate_bundle,
)


DATASET_MEMBER = "dataset/arena_first_price_e0_candidate_v2.csv.gz"
IDENTITY_MEMBER = "metadata/issuer_identity_candidates.csv.gz"
BASE_FIELDS = (
    "sample_id", "decision_date", "symbol", "entry_date", "exit_date",
    "label_status", "label_available_at", "core_features_available_at_basis",
    "cost_policy_status", "execution_feasibility_status", *FEATURE_FIELDS,
)
IDENTITY_FIELDS = ("sample_id", "decision_date", "symbol", "venue_assignment_status")
KEY_FIELDS = ("sample_id", "symbol", "decision_date", "entry_date", "exit_date")


def _csv_gzip_bytes(fields: tuple[str, ...], rows: list[dict[str, str]]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return gzip.compress(output.getvalue().encode("utf-8"), mtime=0)


def _external_gzip(path: Path, fields: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    path.write_bytes(_csv_gzip_bytes(fields, rows))


def _make_fixture(tmp_path: Path) -> tuple[Path, Path]:
    dates = [
        "2020-01-01", "2020-01-02", "2020-01-03", "2020-01-06",
        "2020-01-07", "2020-01-08", "2020-01-09",
    ]
    statuses = [
        "research_candidate_scoped_action_total_return_excess",
        "research_candidate_scoped_action_total_return_excess",
        "excluded_rights_consideration_unknown_in_holding_window",
        "research_candidate_scoped_action_total_return_excess",
        "research_candidate_scoped_action_total_return_excess",
        "research_candidate_scoped_action_total_return_excess",
        "research_candidate_scoped_action_total_return_excess",
    ]
    base_rows = []
    identity_rows = []
    for index, (decision_date, status) in enumerate(zip(dates, statuses, strict=True)):
        sample_id = f"sid-{index}"
        row = {
            "sample_id": sample_id,
            "decision_date": decision_date,
            "symbol": "2330",
            "entry_date": decision_date,
            "exit_date": "2020-01-03" if index < 2 else "2020-01-06" if index < 4 else "2020-02-04",
            "label_status": status,
            "label_available_at": "2020-02-05T00:00:00+00:00",
            "core_features_available_at_basis": "declared_cutoff",
            "cost_policy_status": "not_available_gross_only",
            "execution_feasibility_status": "unknown_not_collected",
        }
        row.update({field: "1" for field in FEATURE_FIELDS})
        base_rows.append(row)
        identity_rows.append({
            "sample_id": sample_id,
            "decision_date": decision_date,
            "symbol": "2330",
            "venue_assignment_status": "current_roster_listing_date_covers_decision_date",
        })

    dataset_bytes = _csv_gzip_bytes(BASE_FIELDS, base_rows)
    identity_bytes = _csv_gzip_bytes(IDENTITY_FIELDS, identity_rows)
    data_path = tmp_path / "base.zip"
    with zipfile.ZipFile(data_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(DATASET_MEMBER, dataset_bytes)
        archive.writestr(IDENTITY_MEMBER, identity_bytes)
        archive.writestr("manifest.json", json.dumps({
            "schema_version": "baldr.arena.first_price_e0_candidate.v2",
            "qualification": {"formal_label_eligible_rows": 0},
            "counts": {"rows": len(base_rows)},
        }))

    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    sample = base_rows[2]
    overlay = {
        **{field: sample[field] for field in KEY_FIELDS},
        "candidate_label_status": "research_candidate_scoped_action_total_return_excess",
        "historical_pit_qualified": "false",
    }
    _external_gzip(evidence_dir / "rights_resolved_candidate_overlay_v1.csv.gz", (*KEY_FIELDS, "candidate_label_status", "historical_pit_qualified"), [overlay])
    excluded = {
        **{field: base_rows[3][field] for field in KEY_FIELDS},
        "action_path_candidate_status": "captured_rights_consideration_unknown",
    }
    _external_gzip(evidence_dir / "known_action_rights_exclusions_v1.csv.gz", (*KEY_FIELDS, "action_path_candidate_status"), [excluded])
    (evidence_dir / "manifest.json").write_text(json.dumps({
        "base_e0_v2": {"sha256": hashlib.sha256(data_path.read_bytes()).hexdigest()},
    }), encoding="utf-8")
    return data_path, evidence_dir


def test_candidate_bundle_reads_overlay_and_previews_purged_split(tmp_path: Path) -> None:
    data_path, evidence_dir = _make_fixture(tmp_path)

    result = audit_candidate_bundle(
        data_path=data_path,
        evidence_dir=evidence_dir,
        minimum_train_dates=3,
        test_date_count=1,
        purge_trading_days=1,
    )

    assert result["read_status"] == "passed"
    assert result["rights_overlay_rows"] == 1
    assert result["candidate_only_rows_after_overlay_and_exclusions"] == 6
    assert result["formal_eligible_rows"] == 0
    assert result["model_training_performed"] is False
    assert result["split_preview"]["test_distinct_dates"] == 1
    assert result["split_preview"]["train_label_end_max"] < result["split_preview"]["test_decision_start"]


def test_candidate_bundle_fails_closed_when_not_enough_candidate_dates(tmp_path: Path) -> None:
    data_path, evidence_dir = _make_fixture(tmp_path)

    with pytest.raises(CandidateBundleError, match="not enough candidate dates"):
        audit_candidate_bundle(
            data_path=data_path,
            evidence_dir=evidence_dir,
            minimum_train_dates=100,
            test_date_count=1,
            purge_trading_days=1,
        )


def test_candidate_bundle_fails_closed_on_base_hash_mismatch(tmp_path: Path) -> None:
    data_path, evidence_dir = _make_fixture(tmp_path)
    manifest_path = evidence_dir / "manifest.json"
    manifest_path.write_text(json.dumps({"base_e0_v2": {"sha256": "0" * 64}}), encoding="utf-8")

    with pytest.raises(CandidateBundleError, match="SHA-256"):
        audit_candidate_bundle(data_path=data_path, evidence_dir=evidence_dir, minimum_train_dates=3, test_date_count=1, purge_trading_days=1)


def test_candidate_bundle_fails_closed_on_overlay_key_mismatch(tmp_path: Path) -> None:
    data_path, evidence_dir = _make_fixture(tmp_path)
    overlay_path = evidence_dir / "rights_resolved_candidate_overlay_v1.csv.gz"
    with gzip.open(overlay_path, "rt", encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    rows[0]["symbol"] = "9999"
    _external_gzip(overlay_path, (*KEY_FIELDS, "candidate_label_status", "historical_pit_qualified"), rows)

    with pytest.raises(CandidateBundleError, match="sample key mismatch"):
        audit_candidate_bundle(data_path=data_path, evidence_dir=evidence_dir, minimum_train_dates=3, test_date_count=1, purge_trading_days=1)
