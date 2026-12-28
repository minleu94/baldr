from scripts.scheduled.retry_missing_tpex_before_freshness import needs_retry
from scripts.scheduled.paper_execution_retry_runner import _gate_retryable
from scripts.scheduled.run_daily_data_update_quick import _sync_daily_price_files_with_twse_evidence
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from scripts.scheduled import retry_missing_tpex_before_freshness as recovery


def test_recovery_only_same_terminal_missing_date():
    status = {"status": "passed_with_warnings", "end_date": "2026-12-28",
              "steps": [{"name": "update_tpex_daily_prices",
                         "result": {"failed_dates": ["20261228"]}}]}
    assert needs_retry(status, "20261228")
    assert not needs_retry(status, "20261229")
    assert not needs_retry({**status, "status": "running"}, "20261228")
    assert not needs_retry({**status, "steps": []}, "20261228")


def test_paper_waits_for_tpex_freshness_but_not_unknown_failure():
    blockers = [
        "freshness_required_source_not_current:sqlite.daily_prices:partial",
        "freshness_required_source_not_current:tpex.daily_prices.raw:stale",
        "freshness_required_source_date_not_target:tpex.daily_prices.raw:actual",
        "freshness_lane_warning_unclassified:sqlite_daily_prices_raw_reconciliation_partial",
        "freshness_lane_warning_unclassified:tpex_daily_price_file_missing:20261228",
        "freshness_lane_warning_unclassified:source_freshness_degraded:tpex.daily_prices.raw",
        "freshness_lane_warning_unclassified:source_freshness_degraded:sqlite.daily_prices",
        "freshness_status_not_passed:degraded",
        "source_file_missing:example.csv",
        "source_file_set_incomplete",
    ]
    assert _gate_retryable({"blockers": blockers})
    assert not _gate_retryable({"blockers": blockers + ["identity_mismatch"]})
    assert not _gate_retryable({"blockers": ["freshness_status_not_passed:degraded"]})


def test_recovery_reuses_only_prior_pinned_twse_diagnostics(tmp_path, monkeypatch):
    original = {"status": "passed_with_warnings", "end_date": "2026-12-28",
                "steps": [
                    {"name": "update_twse_daily_prices", "status": "passed",
                     "result": {"source_diagnostics": [{"manifest": "original"}]}},
                    {"name": "update_tpex_daily_prices", "result": {"failed_dates": ["20261228"]}},
                ]}
    prior = tmp_path / "prior.json"
    prior.write_text(json.dumps(original), encoding="utf-8")
    monkeypatch.setenv("BALDR_TPEX_RECOVERY_PRIOR_QUICK", str(prior))

    class Service:
        def sync_source_to_sqlite(self, *args, **kwargs):
            return kwargs

    result = _sync_daily_price_files_with_twse_evidence(
        Service(), start_date="2026-12-28", end_date="2026-12-28",
        steps=[{"name": "update_twse_daily_prices", "result": {}},
               {"name": "update_tpex_daily_prices", "result": {
                   "source_custody": [{"row_projection_manifest": {"status": "captured"}}]}}],
    )
    assert result["row_evidence_source_diagnostics"] == [{"manifest": "original"}]
    assert result["row_evidence_tpex_source_diagnostics"][0]["row_projection_manifest"]["status"] == "captured"


def test_recommendation_waits_for_late_recovery_start(tmp_path, monkeypatch):
    target = datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y%m%d")
    monkeypatch.setattr(recovery, "__file__", str(tmp_path / "scripts/scheduled/recovery.py"))
    monkeypatch.setenv("DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("OUTPUT_ROOT", str(tmp_path / "output"))
    quick = tmp_path / "output/scheduled/data_update_quick/latest_status.json"
    quick.parent.mkdir(parents=True)
    quick.write_text(json.dumps({"status": "passed_with_warnings", "end_date": target,
                                 "steps": [{"name": "update_tpex_daily_prices",
                                            "result": {"failed_dates": [target]}}]}))
    calls = []

    def sleep(seconds):
        calls.append(seconds)
        quick.write_text(json.dumps({"status": "passed", "end_date": target}))

    monkeypatch.setattr(recovery.time, "sleep", sleep)
    assert recovery.wait_for_recovery() == 0
    assert calls == [15]
