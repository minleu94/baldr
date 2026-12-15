import os
import sys
import json
from datetime import date
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate, QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QLabel, QListWidget, QPushButton, QStackedWidget, QMessageBox, QDateEdit, QTextEdit, QGroupBox, QDialog
import pandas as pd

from ui_qt.theme import MIDNIGHT_ANALYST, build_global_stylesheet
import ui_qt.views.update_view as update_view_module
from ui_qt.views.update_view import StatusCard, UpdateView
from app_module.update_status_history import append_update_status_history
from data_module.p0_source_contract_registry import P0_SOURCE_IDS



class _TestableUpdateView(UpdateView):
    def _check_data_status(self):
        return None


class FakeConfig:
    def __init__(self):
        self.use_sqlite = False
        self.data_root = Path(".")
        self.output_root = Path(".")
        self.profile = "test"
        self.log_dir = Path(".")
        self.db_file = Path("test.db")

class FakeUpdateService:
    def __init__(self):
        self.calls = []
        self.config = FakeConfig()
        self.scripts_dir = Path("scripts")

    def export_table_to_csv(self, table_name, target_path, start_date=None, end_date=None):
        self.calls.append(("export_table_to_csv", table_name, target_path, start_date, end_date))
        return {"success": True, "message": "export ok"}

    def check_data_status(self):
        self.calls.append(("check_data_status",))
        return self.check_data_overview()

    def check_data_overview(self):
        self.calls.append(("check_data_overview",))
        return {
            "daily_data": {"latest_date": "2026-05-19", "total_records": 100, "status": "ok"},
            "market_index": {"latest_date": "2026-05-19", "total_records": 10, "status": "ok"},
            "industry_index": {"latest_date": "2026-05-19", "total_records": 20, "status": "ok"},
            "broker_branch": {"latest_date": "2026-05-19", "total_records": 30, "status": "ok"},
            "technical_indicators": {"latest_date": "2026-05-19", "total_records": 40, "status": "ok"},
            "monthly_revenue": {"latest_date": "2026-05", "total_records": 244499, "status": "ok"},
        }

    def check_source_detail(self, source):
        self.calls.append(("check_source_detail", source))
        return {"latest_date": "2026-05-19", "total_records": 1, "status": "ok"}

    def update_daily(self, start_date, end_date):
        self.calls.append(("update_daily", start_date, end_date))
        return {"success": True, "message": "daily ok"}

    def update_tpex_daily_price(self, target_date):
        self.calls.append(("update_tpex_daily_price", target_date))
        return {
            "success": True,
            "message": "tpex ok",
            "tpex_rows": 1,
            "skipped_rows": 0,
            "source_date": target_date.replace("-", ""),
        }

    def update_tpex_daily_price_range(
        self,
        start_date,
        end_date,
        delay_seconds=1.0,
        sync_to_sqlite=False,
        force_refresh=False,
        break_on_repeated_source_date=False,
        twse_no_data_dates=None,
    ):
        self.calls.append((
            "update_tpex_daily_price_range",
            start_date,
            end_date,
            delay_seconds,
            sync_to_sqlite,
            force_refresh,
            break_on_repeated_source_date,
        ))
        return {
            "success": True,
            "message": "tpex range ok",
            "tpex_rows": 1,
            "skipped_rows": 0,
            "source_date": end_date.replace("-", ""),
        }

    def update_market(self, start_date, end_date):
        self.calls.append(("update_market", start_date, end_date))
        return {"success": True, "message": "market ok"}

    def update_industry(self, start_date, end_date):
        self.calls.append(("update_industry", start_date, end_date))
        return {"success": True, "message": "industry ok"}

    def update_broker_branch(self, start_date, end_date):
        self.calls.append(("update_broker_branch", start_date, end_date))
        return {"success": True, "message": "broker ok"}

    def merge_daily_data(self, force_all=False):
        self.calls.append(("merge_daily_data", force_all))
        return {"success": True, "message": "merge daily ok"}

    def merge_broker_branch_data(self):
        self.calls.append(("merge_broker_branch_data",))
        return {"success": True, "message": "merge broker ok"}

    def calculate_technical_indicators(
        self,
        target_stock=None,
        force_all=False,
        start_date=None,
        progress_callback=None,
        incremental_lookback_days=120,
    ):
        self.calls.append((
            "calculate_technical_indicators",
            target_stock,
            force_all,
            start_date,
            incremental_lookback_days,
        ))
        if progress_callback:
            progress_callback("technical indicators ok", 100)
        return {"success": True, "message": "technical ok"}

    def sync_source_to_sqlite(self, source, start_date=None, end_date=None):
        self.calls.append(("sync_source_to_sqlite", source, start_date, end_date))
        return {"success": True, "message": f"{source} sync ok"}

    def dry_run_mops_monthly_revenue_backfill(
        self,
        snapshot_file=None,
        availability_file=None,
        source_version=None,
        cancel_callback=None,
    ):
        self.calls.append((
            "dry_run_mops_monthly_revenue_backfill",
            str(snapshot_file) if snapshot_file else None,
            str(availability_file) if availability_file else None,
            source_version,
        ))
        return {
            "success": True,
            "ready_for_apply": True,
            "raw_row_count": 1848,
            "normalized_record_count": 1848,
            "diagnostic_count": 0,
            "message": "dry run ok",
        }

    def apply_mops_monthly_revenue_backfill(
        self,
        snapshot_file=None,
        availability_file=None,
        source_version=None,
        cancel_callback=None,
    ):
        self.calls.append((
            "apply_mops_monthly_revenue_backfill",
            str(snapshot_file) if snapshot_file else None,
            str(availability_file) if availability_file else None,
            source_version,
        ))
        return {
            "success": True,
            "applied": True,
            "inserted_count": 1848,
            "backup_file": "backup.db",
            "message": "apply ok",
        }


def app():
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication(sys.argv)
    return instance


def make_view():
    app()
    return _TestableUpdateView(FakeUpdateService())


def _write_p0_evidence_audit(path: Path) -> Path:
    payload = {
        "schema_version": "p0-source-evidence-audit.v1",
        "safety_flags": {
            "formal_oos_allowed": False,
            "production_blend_alpha_bp": 0,
            "production_allowed": False,
            "scheduler_allowed": False,
            "downstream_eligibility": "none",
            "human_decision": "requires_human_acceptance",
        },
        "machine_evidence_matrix": [
            {
                "source_id": source_id,
                "machine_status": "verified",
                "availability": "network_probed",
                "pit_status": "official_publication_timestamp_missing",
                "raw_row_count": 4,
                "accepted_row_count": 3,
                "blocked_row_count": 1,
                "provider": "official",
                "acquisition_route_id": "route.primary",
                "fallback_used": source_id == "tdcc_shareholding",
                "fallback_from_acquisition_route_id": (
                    "route.legacy" if source_id == "tdcc_shareholding" else None
                ),
                "acquisition_routes": [
                    {"route_id": "route.legacy"},
                    {"route_id": "route.primary"},
                ],
                "route_probe_statuses": [
                    {
                        "source_id": source_id,
                        "route_id": "route.primary",
                        "provider": "official",
                        "endpoint": "https://official/primary",
                        "implementation_status": "implemented_live_probe",
                        "attempt_kind": "selected",
                        "status": "observed",
                        "selected": True,
                        "fallback": False,
                    },
                    {
                        "source_id": source_id,
                        "route_id": "route.legacy",
                        "provider": "official",
                        "endpoint": "https://official/legacy",
                        "implementation_status": "implemented_live_fallback",
                        "attempt_kind": "not_attempted",
                        "status": "not_attempted",
                        "selected": False,
                        "fallback": False,
                    },
                ],
            }
            for source_id in P0_SOURCE_IDS
        ],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _write_p0_license_evidence(path: Path) -> Path:
    payload = {
        "schema_version": "p0-license-evidence-capture.v1",
        "candidate_only": True,
        "source_acceptance_granted": False,
        "license_accepted": False,
        "downstream_eligibility": "none",
        "formal_eligible": False,
        "production_ingestion_allowed": False,
        "production_scheduler_allowed": False,
        "targets": [
            {
                "license_evidence_url": "https://www.twse.com.tw/zh/terms/use.html",
                "source_ids": ["institutional_flows"],
                "status": "transport_error",
                "content_persisted": False,
            }
        ],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _write_p0_partial_license_evidence(path: Path) -> Path:
    payload = json.loads(_write_p0_license_evidence(path).read_text(encoding="utf-8"))
    payload["targets"][0]["status"] = "captured"
    payload["targets"][0]["content_sha256"] = "a" * 64
    payload["targets"].append(
        {
            "license_evidence_url": (
                "https://www.tpex.org.tw/web/inc/gtsm_disclaimer.php?l=zh-tw"
            ),
            "source_ids": ["institutional_flows"],
            "status": "http_error",
            "content_persisted": False,
        }
    )
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_update_view_projects_p0_routes_fallback_and_pit_into_status_table(tmp_path):
    audit_path = _write_p0_evidence_audit(tmp_path / "p0-audit.json")
    app()
    view = _TestableUpdateView(
        FakeUpdateService(),
        p0_source_audit_path=audit_path,
    )

    status = view._get_overview_status()
    view._on_status_checked(status)

    p0 = status["p0_source_control"]
    assert p0["status"] == "research_shadow"
    assert p0["rows"][9]["fallback_used"] is True
    assert view.p0_source_control_table.rowCount() == 13
    assert "route.primary" in view.p0_source_control_table.item(9, 2).text()
    assert "route.primary" in view.p0_source_control_table.item(9, 8).text()
    assert "已觀測" in view.p0_source_control_table.item(9, 8).text()
    assert "route.legacy" in view.p0_source_control_table.item(9, 8).text()
    assert "未嘗試" in view.p0_source_control_table.item(9, 8).text()
    assert "route.legacy" in view.p0_source_control_table.item(9, 3).text()
    assert "official_publication_timestamp_missing" in view.p0_source_control_table.item(0, 4).text()
    assert "downstream_eligibility=none" in view.p0_source_control_summary_label.text()
    assert view.p0_source_control_table.wordWrap() is True
    assert view.p0_source_control_table.textElideMode() == Qt.ElideNone
    assert view.p0_source_control_table.columnWidth(8) == 300


def test_p0_source_status_table_uses_error_token_for_blocked_provenance():
    view = make_view()

    view._render_p0_source_control_status(
        {
            "status": "audit_unavailable",
            "source_count": 1,
            "rows": [
                {
                    "source_id": "fixture_source",
                    "label": "Fixture source",
                    "governance_status": "blocked_provenance",
                }
            ],
        }
    )

    status_item = view.p0_source_control_table.item(0, 1)
    assert status_item is not None
    assert status_item.text().startswith("blocked_provenance")
    assert status_item.foreground().color() == QColor(MIDNIGHT_ANALYST.status_error)
    assert f"color: {MIDNIGHT_ANALYST.status_error}" in view.p0_source_control_summary_label.styleSheet()


def test_p0_source_selection_explains_deferred_decision_and_separate_evidence_gaps():
    view = make_view()
    view._render_p0_source_control_status(
        {
            "status": "research_shadow",
            "source_count": 1,
            "rows": [
                {
                    "source_id": "pit.quarterly_financials",
                    "label": "PIT 季財報",
                    "governance_status": "deferred",
                    "machine_status": "verified",
                    "audit_status": "observed_candidate",
                    "decision_status": "deferred",
                    "license_status": "not_accepted",
                    "downstream_eligibility": "none",
                    "blockers": [
                        "source_acceptance_deferred",
                        "license_not_accepted",
                    ],
                    "owner_actions": [
                        "Owner 決議已記錄為延後；補齊來源證據後再重新評估",
                        "維持 downstream_eligibility=none；不得自動接受或升級",
                    ],
                    "source_contract_requirements": [
                        "新鮮度：quarterly announcement and revision dates must be preserved",
                        "路徑：mops.ezsearch.statement_publication；可得日證據 official_announcement_timestamp",
                    ],
                }
            ],
        }
    )
    view.p0_source_control_table.setCurrentCell(0, 0)

    detail = view.p0_source_decision_detail_label.text()
    assert "已記錄延後決議（deferred）" in detail
    assert "Owner 已決議延後" in detail
    assert "Machine：verified" in detail
    assert "Machine 狀態不等於來源接受" in detail
    assert "quarterly announcement and revision dates" in detail
    assert "official_announcement_timestamp" in detail
    assert "取得 owner／reviewer 的明確 source acceptance 決議" not in detail


def test_update_view_projects_license_candidate_capture_status(tmp_path):
    audit_path = _write_p0_evidence_audit(tmp_path / "p0-audit-license.json")
    license_path = _write_p0_license_evidence(tmp_path / "p0-license.json")
    app()
    view = _TestableUpdateView(
        FakeUpdateService(),
        p0_source_audit_path=audit_path,
        p0_license_evidence_path=license_path,
    )

    status = view._get_overview_status()
    view._on_status_checked(status)

    institutional = status["p0_source_control"]["rows"][7]
    assert institutional["license_evidence_capture_status"] == "capture_transport_error"
    license_cell = view.p0_source_control_table.item(7, 6)
    assert license_cell is not None
    assert "capture_transport_error" in license_cell.text()
    assert "License 候選證據" in view.p0_source_control_summary_label.text()


def test_update_view_explains_partial_license_candidate_capture(tmp_path):
    audit_path = _write_p0_evidence_audit(tmp_path / "p0-audit-license-partial.json")
    license_path = _write_p0_partial_license_evidence(
        tmp_path / "p0-license-partial.json"
    )
    app()
    view = _TestableUpdateView(
        FakeUpdateService(),
        p0_source_audit_path=audit_path,
        p0_license_evidence_path=license_path,
    )

    status = view._get_overview_status()
    view._on_status_checked(status)

    institutional = status["p0_source_control"]["rows"][7]
    assert institutional["license_evidence_capture_status"] == "capture_partial"
    license_cell = view.p0_source_control_table.item(7, 6)
    assert license_cell is not None
    assert "capture_partial" in license_cell.text()
    assert "部分取得，仍需複核" in license_cell.text()


def test_update_view_shows_rejected_fallback_reason_and_date_provenance(tmp_path):
    audit_path = _write_p0_evidence_audit(tmp_path / "p0-audit-fallback-diagnostics.json")
    payload = json.loads(audit_path.read_text(encoding="utf-8"))
    rows = payload["machine_evidence_matrix"]
    rows[7].update(
        {
            "fallback_used": False,
            "fallback_attempted": True,
            "fallback_endpoint_id": "tpex:openapi:institutional",
            "fallback_acquisition_route_id": "tpex.institutional",
            "fallback_probe_outcome": "network_error",
            "fallback_error_type": "RuntimeError",
            "fallback_error": "transport failed",
        }
    )
    rows[8].update(
        {
            "fallback_used": False,
            "fallback_attempted": True,
            "fallback_endpoint_id": "tpex:openapi:credit",
            "fallback_acquisition_route_id": "tpex.credit",
            "fallback_probe_outcome": "date_mismatch",
            "fallback_requested_date": "2026-08-28",
            "fallback_observation_dates": ["2026-08-27"],
        }
    )
    audit_path.write_text(json.dumps(payload), encoding="utf-8")

    app()
    view = _TestableUpdateView(
        FakeUpdateService(),
        p0_source_audit_path=audit_path,
    )
    status = view._get_overview_status()
    view._on_status_checked(status)

    institutional_cell = view.p0_source_control_table.item(7, 3)
    credit_cell = view.p0_source_control_table.item(8, 3)
    assert institutional_cell is not None
    assert credit_cell is not None
    assert "已嘗試但未採用" in institutional_cell.text()
    assert "network_error" in institutional_cell.text()
    assert "tpex.institutional" in institutional_cell.text()
    assert "transport failed" in institutional_cell.toolTip()
    assert "date_mismatch" in credit_cell.text()
    assert "要求日：2026-08-28" in credit_cell.text()
    assert "觀測日：2026-08-27" in credit_cell.text()
    assert "Fallback：已嘗試 3／已採用 1／未採用 2" in view.p0_source_control_summary_label.text()


def test_update_view_distinguishes_stale_fallback_from_requested_date_data(tmp_path):
    audit_path = _write_p0_evidence_audit(tmp_path / "p0-audit-stale-fallback.json")
    payload = json.loads(audit_path.read_text(encoding="utf-8"))
    rows = payload["machine_evidence_matrix"]
    rows[7].update(
        {
            "machine_status": "degraded",
            "pit_status": "source_date_mismatch",
            "availability": "stale_fallback_observed",
            "probe_outcome": "official_no_data",
            "raw_row_count": 0,
            "accepted_row_count": 0,
            "fallback_used": False,
            "fallback_attempted": True,
            "fallback_probe_outcome": "date_mismatch",
            "fallback_requested_date": "2026-08-28",
            "fallback_observation_dates": ["2026-08-27"],
            "fallback_raw_row_count": 120,
            "fallback_accepted_row_count": 118,
            "fallback_schema_status": "matched",
        }
    )
    audit_path.write_text(json.dumps(payload), encoding="utf-8")

    app()
    view = _TestableUpdateView(
        FakeUpdateService(),
        p0_source_audit_path=audit_path,
    )
    view._on_status_checked(view._get_overview_status())

    status_cell = view.p0_source_control_table.item(7, 4)
    availability_cell = view.p0_source_control_table.item(7, 5)
    assert status_cell is not None
    assert availability_cell is not None
    assert "來源日期早於查詢日" in status_cell.text()
    assert "取得較早日期資料（非查詢日）" in status_cell.text()
    assert "較早日 fallback：accepted 118 / observed 120（2026-08-27）" in availability_cell.text()
    assert "不可當作查詢日資料" in availability_cell.text()


def test_update_view_marks_missing_p0_artifact_as_unavailable(tmp_path):
    app()
    view = _TestableUpdateView(
        FakeUpdateService(),
        p0_source_audit_path=tmp_path / "not-found.json",
    )

    status = view._get_overview_status()
    view._on_status_checked(status)

    assert status["p0_source_control"]["status"] == "audit_unavailable"
    assert view.p0_source_control_table.rowCount() == 13
    assert "讀取問題" in view.p0_source_control_summary_label.text()
    assert "P0 稽核 artifact 不存在" in view.p0_source_control_summary_label.text()


def test_update_view_projects_program_readiness_lanes(tmp_path):
    readiness_path = tmp_path / "program-readiness.json"
    readiness_path.write_text(
        json.dumps(
            {
                "schema_version": "program-readiness.v1",
                "status": "action_required",
                "generated_at": "2026-08-28T20:56:20+08:00",
                "boundary": {
                    "read_only": True,
                    "writes_allowed": False,
                    "broker_order_allowed": False,
                    "formal_oos_allowed": False,
                    "production_scheduler_allowed": False,
                },
                "workstreams": {
                    "p0": {
                        "status": "action_required",
                        "blockers": ["source_acceptance_decision_missing"],
                        "next_actions": ["完成 owner review"],
                        "external_input_required": True,
                        "details": {
                            "source_count": 13,
                            "accepted_count": 0,
                            "limited_count": 2,
                            "projection": {
                                "machine_status_counts": {
                                    "verified": 1,
                                    "degraded": 3,
                                }
                            },
                        },
                    },
                    "runtime": {
                        "status": "ready",
                        "blockers": [],
                        "next_actions": ["維持觀察"],
                        "external_input_required": False,
                    },
                    "evidence": {
                        "status": "waiting_for_external_input",
                        "blockers": ["insufficient_weekly_history_records"],
                        "next_actions": ["舊週需重新收集；核准不能補出證據。"],
                        "external_input_required": True,
                        "details": {
                            "readiness": {
                                "formal_credit_authorized": False,
                                "items": [
                                    {
                                        "item_id": "weekly_history",
                                        "observed_count": 0,
                                        "required_count": 3,
                                        "evidence": {
                                            "pending_collection_periods": [
                                                {"period_start": "2026-10-12", "period_end": "2026-10-18"},
                                                {"period_start": "2026-10-19", "period_end": "2026-10-25"},
                                            ],
                                            "pending_collection_reviewability": {
                                                "unreviewable_count": 2,
                                                "source_unavailable_count": 1,
                                                "coverage_missing_count": 2,
                                            },
                                        },
                                    }
                                ],
                            }
                        },
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    app()
    view = _TestableUpdateView(
        FakeUpdateService(),
        program_readiness_path=readiness_path,
    )

    status = view._get_overview_status()
    view._on_status_checked(status)

    assert status["program_readiness"]["status"] == "action_required"
    assert view.program_readiness_table.rowCount() == 7
    assert view.program_readiness_table.item(0, 0).text() == "P0 來源"
    assert view.program_readiness_table.columnCount() == 5
    assert "來源 13 項" in view.program_readiness_table.item(0, 2).text()
    assert "機器證據 4/13" in view.program_readiness_table.item(0, 2).text()
    assert "正式接受 0／限用途 2" in view.program_readiness_table.item(0, 2).text()
    assert "尚未提供來源接受決議" in view.program_readiness_table.item(0, 3).text()
    assert "source_acceptance_decision_missing" in view.program_readiness_table.item(0, 3).toolTip()
    assert "需補資料、實測或人工審查" in view.program_readiness_table.item(0, 4).text()
    assert view.program_readiness_table.item(2, 0).text() == "Paper Portfolio"
    assert "未提供可量化進度" in view.program_readiness_table.item(2, 2).text()
    assert "缺少Paper Portfolio盤點資料" in view.program_readiness_table.item(2, 3).text()
    assert "readiness_lane_not_supplied:paper" in view.program_readiness_table.item(2, 3).toolTip()
    assert view.program_readiness_table.item(0, 1).text() == "需處理"
    assert view.program_readiness_table.item(0, 1).toolTip() == "狀態代碼：action_required"
    evidence_row = next(
        row
        for row in range(view.program_readiness_table.rowCount())
        if view.program_readiness_table.item(row, 0).text() == "Evidence"
    )
    evidence_progress = view.program_readiness_table.item(evidence_row, 2).text()
    assert "真實週證據 0/3" in evidence_progress
    assert "待人工審核收集 2 筆（需重收 2；來源不可讀 1；覆蓋資訊缺件 2；分類可重疊）" in evidence_progress
    assert view.program_readiness_table.item(evidence_row, 4).text().startswith(
        "舊週需重新收集"
    )
    assert "整體狀態：需處理" in view.program_readiness_summary_label.text()
    assert "action_required" in view.program_readiness_summary_label.toolTip()


def test_update_view_opens_weekly_collection_details_read_only(monkeypatch, tmp_path):
    from ui_qt.views import update_view as update_view_module

    sidecar_path = tmp_path / "weekly-sidecar.sqlite"
    shown = {}

    monkeypatch.setattr(
        update_view_module,
        "build_weekly_approval_input",
        lambda path, **kwargs: {
            "pending_human_review_count": 1,
            "recollection_required_count": 0,
            "reviewable_pending_count": 1,
            "runbook_evidence": {
                "status": "incomplete_required_evidence",
                "verified_count": 0,
                "required_count": 11,
                "missing_count": 9,
                "partial_count": 2,
            },
            "records": [
                {
                    "period_start": "2026-10-12",
                    "period_end": "2026-10-18",
                    "collection_id": "ewc_ui_test",
                    "source_hash": "sha256:source",
                    "collection_status": "pending_human_review",
                    "reviewability_status": "reviewable_candidate",
                    "last_trading_date": "2026-10-16",
                    "reviewability_reasons": [],
                    "runbook_evidence": {
                        "status": "incomplete_required_evidence",
                        "verified_count": 0,
                        "required_count": 11,
                        "missing_count": 9,
                        "partial_count": 2,
                        "items": [
                            {
                                "evidence_id": "working_copy_smoke",
                                "label": "Working-copy smoke：重複執行與冪等收據",
                                "status": "missing",
                            },
                            {
                                "evidence_id": "source_coverage_snapshot",
                                "label": "來源 coverage 快照",
                                "status": "unverified",
                            },
                        ],
                    },
                    "collection_payload": {
                        "source_coverage": {
                            "status": "observed_no_basic_integrity_gaps",
                            "trading_day_count": 5,
                            "observed_row_count": 100,
                            "observed_symbol_count": 20,
                            "duplicate_symbol_rows": 0,
                            "incomplete_row_count": 0,
                        }
                    },
                }
            ],
        },
    )

    def capture_dialog(dialog):
        shown["title"] = dialog.windowTitle()
        shown["text"] = dialog.findChild(QTextEdit).toPlainText()
        return 0

    monkeypatch.setattr(QDialog, "exec", capture_dialog)
    app = QApplication.instance() or QApplication([])
    view = _TestableUpdateView(
        FakeUpdateService(),
        weekly_collection_sidecar_path=sidecar_path,
    )

    assert view.weekly_collection_sidecar_path == sidecar_path.resolve()
    view.weekly_collection_details_button.click()

    assert shown["title"] == "週 Evidence 收集明細與覆核"
    assert "ewc_ui_test" in shown["text"]
    assert "sha256:source" in shown["text"]
    assert "不授予 Gate credit" in shown["text"]
    assert "incomplete_required_evidence" in shown["text"]
    assert "Working-copy smoke" in shown["text"]
    assert "來源 coverage 快照" in shown["text"]
    view.close()


def test_update_view_loads_runbook_manifest_and_rebuilds_checklist(monkeypatch, tmp_path):
    from ui_qt.views import update_view as update_view_module

    sidecar_path = tmp_path / "weekly-sidecar.sqlite"
    manifest_path = tmp_path / "runbook-manifest.json"
    manifest_path.write_text("{}", encoding="utf-8")
    calls = []

    def build(path, **kwargs):
        calls.append((path, kwargs))
        return {
            "pending_human_review_count": 1,
            "recollection_required_count": 0,
            "reviewable_pending_count": 1,
            "runbook_evidence": {
                "status": "incomplete_required_evidence",
                "verified_count": 1 if kwargs.get("artifact_manifest_path") else 0,
                "required_count": 11,
                "missing_count": 8 if kwargs.get("artifact_manifest_path") else 9,
                "partial_count": 2,
            },
            "records": [{
                "period_start": "2026-10-12",
                "period_end": "2026-10-18",
                "collection_id": "ewc_ui_manifest",
                "source_hash": "sha256:source",
                "collection_status": "pending_human_review",
                "reviewability_status": "reviewable_candidate",
                "runbook_evidence": {
                    "manifest_status": "matched" if kwargs.get("artifact_manifest_path") else "not_supplied",
                    "manifest_sha256": "sha256:manifest" if kwargs.get("artifact_manifest_path") else None,
                    "items": [],
                },
                "collection_payload": {"source_coverage": {"status": "degraded"}},
            }],
        }

    monkeypatch.setattr(update_view_module, "build_weekly_approval_input", build)
    monkeypatch.setattr(
        update_view_module.QFileDialog,
        "getOpenFileName",
        lambda *_args, **_kwargs: (str(manifest_path), "JSON manifest (*.json)"),
    )
    app = QApplication.instance() or QApplication([])
    view = _TestableUpdateView(
        FakeUpdateService(),
        weekly_collection_sidecar_path=sidecar_path,
    )
    view.weekly_receipt_root = tmp_path

    def load_manifest_from_dialog(dialog):
        load_button = next(
            button for button in dialog.findChildren(QPushButton)
            if button.text() == "載入 Runbook 附件 manifest…"
        )
        load_button.click()
        assert "manifest" in dialog.findChild(QTextEdit).toPlainText().casefold()
        return 0

    monkeypatch.setattr(QDialog, "exec", load_manifest_from_dialog)
    view.weekly_collection_details_button.click()

    assert len(calls) == 2
    assert calls[0][1] == {"include_failed": False}
    assert calls[1][0] == sidecar_path.resolve()
    assert calls[1][1] == {
        "include_failed": False,
        "artifact_manifest_path": manifest_path.resolve(),
        "authorized_receipt_root": tmp_path,
        "authorized_recommendation_source_root": tmp_path,
    }
    view.close()


def test_update_view_records_candidate_only_human_review_decision(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QCheckBox, QComboBox, QDialogButtonBox, QLineEdit
    from ui_qt.views import update_view as update_view_module

    sidecar_path = tmp_path / "weekly-sidecar.sqlite"
    output_path = tmp_path / "evidence-weekly-review-ewc_ui_test.json"
    packet = {
        "schema_version": "evidence-weekly-approval-input.v1",
        "packet_status": "needs_named_owner_reviewer",
        "sidecar_path": str(sidecar_path.resolve()),
        "formal_credit_authorized": False,
        "production_scheduler_allowed": False,
        "candidate_only": True,
        "write_performed": False,
        "approved_projection_emitted": False,
        "records": [
            {
                "period_start": "2026-10-19",
                "period_end": "2026-10-25",
                "collection_id": "ewc_ui_test",
                "source_hash": "sha256:" + "a" * 64,
                "collection_status": "pending_human_review",
                "reviewability_status": "reviewable_candidate",
                "collection_payload": {
                    "source_coverage": {
                        "status": "degraded",
                        "trading_day_count": 4,
                        "observed_row_count": 7859,
                        "observed_symbol_count": 1987,
                        "duplicate_symbol_rows": 0,
                        "incomplete_row_count": 16,
                        "quality_findings": ["required_price_values_missing"],
                        "integrity_examples": [
                            {
                                "date": "2026-10-22",
                                "symbol": "2330",
                                "missing_fields": ["收盤價"],
                                "classification": "official_source_reports_missing_values",
                                "official_receipt_sha256": "sha256:" + "b" * 64,
                            }
                        ],
                        "integrity_examples_truncated": False,
                    }
                },
            }
        ],
    }
    decision_calls = []

    monkeypatch.setattr(
        update_view_module,
        "build_weekly_approval_input",
        lambda *_args, **_kwargs: packet,
    )
    monkeypatch.setattr(
        update_view_module.QFileDialog,
        "getSaveFileName",
        lambda *_args, **_kwargs: (str(output_path), "JSON decision (*.json)"),
    )
    monkeypatch.setattr(
        update_view_module.QMessageBox,
        "information",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        update_view_module.QMessageBox,
        "warning",
        lambda *_args, **_kwargs: pytest.fail("unexpected review warning"),
    )

    def write_decision(fresh_packet, fresh_sidecar_path, **kwargs):
        decision_calls.append((fresh_packet, fresh_sidecar_path, kwargs))
        output_path.write_text("candidate-only decision\n", encoding="utf-8")
        return output_path

    monkeypatch.setattr(
        update_view_module,
        "write_weekly_review_decision_artifact",
        write_decision,
    )

    def drive_dialog(dialog):
        if dialog.windowTitle() == "週 Evidence 收集明細與覆核":
            review_button = next(
                button
                for button in dialog.findChildren(QPushButton)
                if button.text() == "記錄具名覆核決定…"
            )
            assert review_button.isEnabled()
            review_button.click()
            return 0
        assert dialog.windowTitle() == "記錄週 Evidence 人工覆核"
        edits = dialog.findChildren(QLineEdit)
        assert len(edits) == 4
        for edit, value in zip(
            edits,
            ("Owner Example", "Portfolio Owner", "Reviewer Example", "Reviewer"),
        ):
            edit.setText(value)
        combo_boxes = dialog.findChildren(QComboBox)
        decision_picker = combo_boxes[-1]
        assert decision_picker.currentData() == "follow_up"
        decision_picker.setCurrentIndex(1)
        text_edits = dialog.findChildren(QTextEdit)
        assert len(text_edits) == 2
        note, candidate_detail = text_edits
        assert "品質摘要：degraded" in candidate_detail.toPlainText()
        assert "required_price_values_missing" in candidate_detail.toPlainText()
        assert "收據 hash（尚未核驗）" in candidate_detail.toPlainText()
        note.setPlainText("已檢查品質缺口；待補來源 evidence 後再追蹤。")
        confirmation = dialog.findChild(QCheckBox)
        assert confirmation is not None
        confirmation.setChecked(True)
        buttons = dialog.findChild(QDialogButtonBox)
        assert buttons is not None and buttons.button(QDialogButtonBox.Ok).isEnabled()
        buttons.button(QDialogButtonBox.Ok).click()
        return 1

    monkeypatch.setattr(QDialog, "exec", drive_dialog)
    app = QApplication.instance() or QApplication([])
    view = _TestableUpdateView(
        FakeUpdateService(),
        weekly_collection_sidecar_path=sidecar_path,
    )
    view.weekly_collection_details_button.click()

    assert output_path.read_text(encoding="utf-8") == "candidate-only decision\n"
    assert len(decision_calls) == 1
    fresh_packet, fresh_sidecar_path, fields = decision_calls[0]
    assert fresh_packet is packet
    assert fresh_sidecar_path == sidecar_path.resolve()
    assert fields["collection_id"] == "ewc_ui_test"
    assert fields["owner_name"] == "Owner Example"
    assert fields["reviewer_name"] == "Reviewer Example"
    assert fields["decision"] == "reviewed"
    assert "待補來源 evidence" in fields["note"]
    assert fields["output_path"] == str(output_path)
    view.close()


def test_update_view_exports_fresh_weekly_candidate_packet_without_overwrite(monkeypatch, tmp_path):
    from ui_qt.views import update_view as update_view_module

    sidecar_path = tmp_path / "weekly-sidecar.sqlite"
    output_path = tmp_path / "weekly-review-candidate.json"
    packet = {
        "schema_version": "evidence-weekly-approval-input.v1",
        "packet_status": "needs_named_owner_reviewer",
        "formal_credit_authorized": False,
        "production_scheduler_allowed": False,
        "candidate_only": True,
        "write_performed": False,
        "approved_projection_emitted": False,
        "records": [{"collection_id": "ewc_export_test", "source_hash": "sha256:" + "a" * 64}],
    }
    build_calls = []

    def build(path, **kwargs):
        build_calls.append((path, kwargs))
        return packet

    monkeypatch.setattr(update_view_module, "build_weekly_approval_input", build)
    monkeypatch.setattr(
        update_view_module.QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(output_path), "JSON packet (*.json)"),
    )
    monkeypatch.setattr(update_view_module.QMessageBox, "information", lambda *args, **kwargs: None)
    monkeypatch.setattr(update_view_module.QMessageBox, "warning", lambda *args, **kwargs: None)

    def export_from_dialog(dialog):
        export_button = next(
            button
            for button in dialog.findChildren(QPushButton)
            if button.text() == "匯出覆核候選 JSON…"
        )
        assert export_button.isEnabled()
        export_button.click()
        return 0

    monkeypatch.setattr(QDialog, "exec", export_from_dialog)
    app = QApplication.instance() or QApplication([])
    view = _TestableUpdateView(
        FakeUpdateService(),
        weekly_collection_sidecar_path=sidecar_path,
    )

    view.weekly_collection_details_button.click()

    saved = json.loads(output_path.read_text(encoding="utf-8"))
    assert saved == packet
    assert saved["formal_credit_authorized"] is False
    assert saved["production_scheduler_allowed"] is False
    assert saved["write_performed"] is False
    assert len(build_calls) == 2  # initial preview and fresh export readback
    assert all(call[1] == {"include_failed": False} for call in build_calls)
    view.close()


def test_update_view_does_not_export_candidate_removed_from_sidecar(monkeypatch, tmp_path):
    from ui_qt.views import update_view as update_view_module

    sidecar_path = tmp_path / "weekly-sidecar.sqlite"
    output_path = tmp_path / "stale-review-candidate.json"
    packet_with_candidate = {
        "records": [{"collection_id": "ewc_stale_test"}],
        "formal_credit_authorized": False,
        "write_performed": False,
    }
    packets = [packet_with_candidate, {"records": [], "packet_status": "no_pending_reviews"}]
    warnings = []

    monkeypatch.setattr(
        update_view_module,
        "build_weekly_approval_input",
        lambda *_args, **_kwargs: packets.pop(0),
    )
    monkeypatch.setattr(
        update_view_module.QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(output_path), "JSON packet (*.json)"),
    )
    monkeypatch.setattr(
        update_view_module.QMessageBox,
        "warning",
        lambda *args, **kwargs: warnings.append(args[2]),
    )
    monkeypatch.setattr(update_view_module.QMessageBox, "information", lambda *args, **kwargs: None)

    def export_from_dialog(dialog):
        button = next(
            item
            for item in dialog.findChildren(QPushButton)
            if item.text() == "匯出覆核候選 JSON…"
        )
        assert button.isEnabled()
        button.click()
        return 0

    monkeypatch.setattr(QDialog, "exec", export_from_dialog)
    app = QApplication.instance() or QApplication([])
    view = _TestableUpdateView(
        FakeUpdateService(),
        weekly_collection_sidecar_path=sidecar_path,
    )

    view.weekly_collection_details_button.click()

    assert not output_path.exists()
    assert len(warnings) == 1
    assert "沒有待審候選" in warnings[0]
    view.close()


def test_update_view_runs_live_program_readiness_with_p0_artifacts(monkeypatch, tmp_path):
    from datetime import datetime

    from scripts import inspect_program_readiness as readiness_module

    p0_audit_path = tmp_path / "p0-audit.json"
    p0_license_path = tmp_path / "p0-license.json"
    p0_decisions_path = tmp_path / "p0-decisions.json"
    p0_audit_path.write_text("{}", encoding="utf-8")
    p0_license_path.write_text("{}", encoding="utf-8")
    p0_decisions_path.write_text("{}", encoding="utf-8")
    observed = {}

    def inspect(**kwargs):
        observed.update(kwargs)
        return {
            "schema_version": "program-readiness.v1",
            "status": "action_required",
            "generated_at": "2026-10-24T12:00:00+00:00",
            "workstreams": {
                "evidence": {
                    "status": "action_required",
                    "blockers": ["recommendation_persisted_missing"],
                    "next_actions": ["保存推薦證據"],
                }
            },
            "boundary": {"read_only": True, "writes_allowed": False},
        }

    monkeypatch.setattr(readiness_module, "inspect_program_readiness", inspect)
    view = _TestableUpdateView(
        FakeUpdateService(),
        p0_source_audit_path=p0_audit_path,
        p0_license_evidence_path=p0_license_path,
        p0_source_decision_path=p0_decisions_path,
        program_readiness_live_inspection=True,
    )

    readiness = view._get_program_readiness()

    assert observed["data_root"] == Path(".")
    assert observed["output_root"] == Path(".")
    assert observed["p0_audit_path"] == p0_audit_path.resolve()
    assert observed["p0_license_evidence_path"] == p0_license_path.resolve()
    assert observed["p0_decision_path"] == p0_decisions_path.resolve()
    assert datetime.fromisoformat(observed["training_as_of"]).tzinfo is not None
    assert readiness["status"] == "action_required"
    assert readiness["workstreams"]["evidence"]["blockers"] == [
        "recommendation_persisted_missing"
    ]
    assert readiness["path"] is None
    assert readiness["read_only"] is True
    assert readiness["writes_allowed"] is False


def test_update_view_projects_explicit_data_update_timeline_and_steps(tmp_path):
    update_path = tmp_path / "update-status.json"
    freshness_path = tmp_path / "freshness-status.json"
    update_path.write_text(
        json.dumps(
            {
                "status": "passed",
                "run_id": "run-20260828",
                "started_at": "2026-08-28T08:30:00+08:00",
                "completed_at": "2026-08-28T09:00:00+08:00",
                "end_date": "2026-08-28",
                "steps": [
                    {"name": "下載", "status": "passed", "message": "完成"},
                    {"name": "SQLite", "status": "passed", "message": "同步 10 筆"},
                ],
            }
        ),
        encoding="utf-8",
    )
    freshness_path.write_text(
        json.dumps(
            {
                "status": "passed",
                "checked_at": "2026-08-28T09:05:00+08:00",
                "checks": {
                    "daily_prices_latest_date": "20260828",
                    "technical_indicators_latest_date": "20260828",
                    "data_update_quick_status": "passed",
                    "data_update_quick_checked_date": "2026-08-28",
                    "data_update_quick_expected_date": "2026-08-28",
                    "twse_daily_price_file_exists_for_latest_date": True,
                    "tpex_daily_price_file_exists_for_latest_date": True,
                },
            }
        ),
        encoding="utf-8",
    )
    view = _TestableUpdateView(
        FakeUpdateService(),
        data_update_status_path=update_path,
        data_freshness_status_path=freshness_path,
        tpex_status_path=tmp_path / "missing-tpex.json",
    )

    status = view._get_data_update_timeline()
    view._render_data_update_timeline(status)

    # 這個固定日期 fixture 在真實執行日超過 7 天後，時間軸會依法投影為
    # stale；兩種狀態都不影響本測試要驗證的欄位／步驟呈現。
    assert status["status"] in {"current", "stale"}
    assert "最後成功完成：2026-08-28T09:00:00+08:00" in view.data_update_timeline_summary_label.text()
    assert "目標資料日：2026-08-28" in view.data_update_timeline_summary_label.text()
    assert "明確路徑" in view.data_update_timeline_summary_label.text()
    assert "Freshness 檢查：完成（passed）" in view.data_update_timeline_summary_label.text()
    assert "Freshness 最新日：日價=20260828；技術指標=20260828" in view.data_update_timeline_summary_label.text()
    assert "Freshness 對應快速更新：完成（passed）" in view.data_update_timeline_summary_label.text()
    assert "Freshness 原始日檔：TWSE 日檔=存在；TPEx 日檔=存在" in view.data_update_timeline_summary_label.text()
    assert view.data_update_timeline_table.rowCount() == 2
    assert view.data_update_timeline_table.item(1, 0).text() == "SQLite"
    assert view.data_update_timeline_table.item(1, 1).text() == "完成（passed）"
    assert UpdateView._timeline_status_text("date_mismatch") == "日期不符"
    assert UpdateView._timeline_status_text("official_no_data") == "官方無資料"
    assert UpdateView._timeline_status_text("in_progress") == "進行中"
    assert UpdateView._timeline_status_text("schema_mismatch") == "格式不符"
    assert UpdateView._timeline_status_text("blocked_provenance") == "來源證據受阻"
    assert UpdateView._timeline_status_color("official_no_data") == MIDNIGHT_ANALYST.status_warning


def test_update_view_labels_p0_ratio_as_parser_acceptance_not_universe_coverage():
    view = make_view()

    assert view.p0_source_control_table.horizontalHeaderItem(5).text() == "解析通過率／Rows"
    display = view._format_p0_source_row(
        {
            "source_id": "institutional_flows",
            "label": "三大法人",
            "governance_status": "research_shadow",
            "machine_status": "verified",
            "acquisition_route_id": "twse.T86",
            "pit_status": "official_publication_timestamp_missing",
            "coverage_bp": 10000,
            "accepted_rows": 10,
            "observed_rows": 10,
            "blocked_rows": 0,
        }
    )

    assert "解析通過率 100.00%（accepted/observed）" in display[5]
    assert "accepted 10 / observed 10" in display[5]


def test_update_view_timeline_clears_old_steps_when_artifact_is_missing(tmp_path):
    view = _TestableUpdateView(
        FakeUpdateService(),
        data_update_status_path=tmp_path / "missing.json",
    )
    view._render_data_update_timeline(
        {
            "status": "current",
            "last_success_at": "2026-08-28T09:00:00+08:00",
            "steps": [{"name": "舊步驟", "status": "passed", "message": "舊結果"}],
            "diagnostics": [],
        }
    )
    assert view.data_update_timeline_table.rowCount() == 1

    missing = view._get_data_update_timeline()
    view._render_data_update_timeline(missing)

    assert missing["status"] == "missing"
    assert view.data_update_timeline_table.rowCount() == 0
    assert "最後成功完成：未提供" in view.data_update_timeline_summary_label.text()


def test_update_view_projects_append_only_data_update_history(tmp_path):
    update_path = tmp_path / "update-status.json"
    history_path = tmp_path / "history.jsonl"
    update_payload = {
        "status": "passed",
        "run_id": "run-current",
        "started_at": "2026-08-28T08:30:00+08:00",
        "completed_at": "2026-08-28T09:00:00+08:00",
        "start_date": "2026-08-17",
        "end_date": "2026-08-28",
        "steps": [],
    }
    update_path.write_text(json.dumps(update_payload), encoding="utf-8")
    append_update_status_history(
        history_path,
        {**update_payload, "status": "failed", "run_id": "run-old"},
        captured_at="2026-08-27T09:00:00+08:00",
    )
    append_update_status_history(
        history_path,
        update_payload,
        captured_at="2026-08-28T09:00:01+08:00",
    )

    view = _TestableUpdateView(
        FakeUpdateService(),
        data_update_status_path=update_path,
        data_update_history_path=history_path,
    )
    status = view._get_data_update_timeline()
    view._render_data_update_timeline(status)

    assert status["history"]["status"] == "current"
    assert status["history"]["record_count"] == 2
    assert "執行歷史：2 筆 append-only" in view.data_update_timeline_summary_label.text()
    assert view.data_update_timeline_history_table.rowCount() == 2
    assert view.data_update_timeline_history_table.item(0, 1).text() == "完成（passed）"
    assert view.data_update_timeline_history_table.item(0, 2).text() == "run-current"


def test_update_view_explains_missing_history_without_backfilling_latest(tmp_path):
    update_path = tmp_path / "update-status.json"
    update_path.write_text(
        json.dumps(
            {
                "status": "passed",
                "run_id": "run-before-history",
                "started_at": "2026-08-28T08:30:00+08:00",
                "completed_at": "2026-08-28T09:00:00+08:00",
                "end_date": "2026-08-28",
                "steps": [],
            }
        ),
        encoding="utf-8",
    )
    history_path = tmp_path / "history.jsonl"
    freshness_path = tmp_path / "freshness-status.json"
    freshness_path.write_text(
        json.dumps({"status": "passed", "checked_at": "2026-08-28T09:05:00+08:00"}),
        encoding="utf-8",
    )
    view = _TestableUpdateView(
        FakeUpdateService(),
        data_update_status_path=update_path,
        data_update_history_path=history_path,
        data_freshness_status_path=freshness_path,
    )

    status = view._get_data_update_timeline()
    view._render_data_update_timeline(status)

    # 時間軸 freshness 以執行當下的 7 天窗口判定；固定的 2026-08-28
    # fixture 可能在後續日期自然變成 stale，仍應保留缺 history 說明。
    assert status["status"] in {"current", "stale"}
    assert status["history"]["status"] == "missing"
    summary = view.data_update_timeline_summary_label.text()
    assert "新版 runner 尚未產生" in summary
    assert "不回填舊 latest" in summary
    assert view.data_update_timeline_history_table.rowCount() == 0


def test_update_view_date_controls_use_taiwan_market_date(monkeypatch):
    monkeypatch.setattr(
        "ui_qt.views.update_view.taiwan_market_today",
        lambda: date(2026, 8, 28),
    )

    view = make_view()

    expected = QDate(2026, 8, 28)
    assert view.end_date.date() == expected
    for key in ("daily", "market", "industry", "broker_branch"):
        assert getattr(view, f"{key}_end_date").date() == expected

    view.daily_end_date.setDate(QDate(2026, 1, 1))
    view._set_shared_end_date_today("daily")
    assert view.daily_end_date.date() == expected
    assert view.end_date.date() == expected


def test_update_view_shows_structured_sqlite_sync_result():
    view = make_view()

    rendered = view._set_sqlite_sync_status(
        {
            "success": True,
            "source": "daily_price_files",
            "table": "daily_prices",
            "synced_records": 1234,
            "message": "daily_price_files 已同步 SQLite",
        }
    )

    assert "SQLite 同步：完成" in rendered
    assert "來源 daily_price_files" in view.sqlite_sync_status_label.text()
    assert "table daily_prices" in view.sqlite_sync_status_label.text()
    assert "1,234 筆" in view.sqlite_sync_status_label.text()


def test_update_view_cancel_control_requests_cooperative_write_shutdown():
    view = make_view()
    worker = DeferredTaskWorker(lambda: None)
    worker.cancel_calls = []

    def cancel(*, cooperative=True, wait=False):
        worker.cancel_calls.append((cooperative, wait))

    worker.cancel = cancel
    view._start_worker(worker, operation_kind="write")

    assert view.cancel_update_btn.isHidden() is False
    view._request_current_worker_cancel()
    assert worker.cancel_calls == [(True, False)]
    assert view.cancel_update_btn.isEnabled() is False

    worker._running = False
    worker.cancelled.emit()

    assert view.cancel_update_btn.isHidden() is True
    assert view._worker_coordinator.has_active("write") is False


def test_source_detail_check_renders_daily_status_inside_source_page():
    view = make_view()

    view._on_source_detail_checked({
        "source": "daily",
        "status": {
            "daily_data": {
                "latest_date": "2026-06-22",
                "total_records": 123456,
                "status": "ok",
                "csv_file_count": 2890,
                "missing_dates": ["2026-06-18"],
                "warnings": ["TWSE 休市日已略過"],
            }
        },
    })

    text = view.daily_detail_status_label.text()
    assert "最新日期：2026-06-22" in text
    assert "SQLite 筆數：123,456" in text
    assert "CSV 日檔數：2,890" in text
    assert "缺漏日期：2026-06-18" in text


@pytest.mark.parametrize("source", ["market", "industry"])
@pytest.mark.parametrize(
    ("freshness_status", "latest_date", "expected_status"),
    [
        ("current", "2026-06-22", "狀態：正常"),
        ("lagging", "2026-06-19", "狀態：待更新"),
    ],
)
def test_index_source_detail_keeps_qualification_boundary_for_current_and_lagging(
    source, freshness_status, latest_date, expected_status
):
    view = make_view()
    source_key = {"market": "market_index", "industry": "industry_index"}[source]
    view._on_source_detail_checked(
        {
            "source": source,
            "status": {
                source_key: {
                    "latest_date": latest_date,
                    "freshness_reference_date": "2026-06-22",
                    "freshness_status": freshness_status,
                    "total_records": 10,
                    "status": "lagging" if freshness_status == "lagging" else "ok",
                }
            },
        }
    )

    text = getattr(view, f"{source}_detail_status_label").text()
    assert expected_status in text
    assert "狀態依據：本機筆數；新鮮度另按日線基準日判讀" in text
    assert "官方來源資格與逐列可得時鐘：未核實" in text
    if freshness_status == "lagging":
        assert "新鮮度基準日：2026-06-22（資料最新日：2026-06-19）" in text


def test_source_detail_check_renders_broker_branch_status_inside_source_page():
    view = make_view()

    view._on_source_detail_checked({
        "source": "broker_branch",
        "status": {
            "broker_branch": {
                "latest_date": "2026-06-22",
                "total_records": 98765,
                "date_count": 120,
                "dual_count": 55,
                "e_only_count": 10,
                "b_only_count": 5,
                "status": "warning",
            }
        },
    })

    text = view.broker_branch_detail_status_label.text()
    assert "最新日期：2026-06-22" in text
    assert "SQLite 筆數：98,765" in text
    assert "實際天數：120" in text
    assert "雙榜紀錄：55" in text


def test_force_merge_confirmation_uses_explicit_buttons_and_raw_csv_safety_copy(monkeypatch):
    view = make_view()
    captured = {}

    class CapturingMessageBox(QMessageBox):
        def exec(self):
            captured["text"] = self.text()
            captured["informative"] = self.informativeText()
            captured["buttons"] = [button.text() for button in self.buttons()]
            self._clicked_button = next(button for button in self.buttons() if "取消" in button.text())
            return QMessageBox.Cancel

        def clickedButton(self):
            return self._clicked_button

    monkeypatch.setattr("ui_qt.views.update_view.QMessageBox", CapturingMessageBox)

    view._execute_force_merge()

    assert "確認強制合併" in captured["buttons"]
    assert "取消" in captured["buttons"]
    assert "不會修改或刪除" in captured["informative"]
    assert "raw CSV 原始檔案" in captured["informative"]
    assert ("merge_daily_data", True) not in view.update_service.calls


def test_force_merge_confirmation_runs_merge_only_after_explicit_confirm(monkeypatch):
    view = make_view()
    calls = []
    monkeypatch.setattr(view, "_do_merge", lambda force_all=False: calls.append(force_all))

    class ConfirmingMessageBox(QMessageBox):
        def exec(self):
            self._clicked_button = next(button for button in self.buttons() if "確認強制合併" in button.text())
            return QMessageBox.Accepted

        def clickedButton(self):
            return self._clicked_button

    monkeypatch.setattr("ui_qt.views.update_view.QMessageBox", ConfirmingMessageBox)

    view._execute_force_merge()

    assert calls == [True]


def test_daily_merge_ui_surfaces_progress_callback(monkeypatch):
    from ui_qt.views import update_view

    class ProgressMergeService(FakeUpdateService):
        def merge_daily_data(self, force_all=False, progress_callback=None, cancel_callback=None):
            self.calls.append(("merge_daily_data", force_all))
            if progress_callback is not None:
                progress_callback("寫入每日整合檔", 42)
            return {"success": True, "message": "merge daily ok", "total_records": 2}

    class ProgressSynchronousTaskWorker(SynchronousTaskWorker):
        def start(self):
            self.started.emit()
            result = self.task_function(
                progress_callback=lambda message, percentage: self.progress.emit(message, percentage),
                cancel_callback=lambda: False,
            )
            self.finished.emit(result)

    monkeypatch.setattr(update_view, "ProgressTaskWorker", ProgressSynchronousTaskWorker)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)

    service = ProgressMergeService()
    view = make_view_with_service(service)
    view._do_merge(force_all=False)

    assert ("merge_daily_data", False) in service.calls
    assert "[每日合併 42%] 寫入每日整合檔" in view.log_text.toPlainText()
    assert view.progress_bar.maximum() == 100


def test_daily_merge_ui_distinguishes_no_op_from_completed_merge(monkeypatch):
    service = FakeUpdateService()
    view = make_view_with_service(service)
    captured: dict[str, str] = {}

    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda _parent, title, message: captured.update(title=title, message=message),
    )

    view._on_merge_finished(
        {
            "success": True,
            "no_op": True,
            "message": "沒有新資料需要合併；目前整合檔已是最新（最新日期：20260618）",
            "total_records": 1,
            "merged_files": 0,
        }
    )

    assert captured["title"] == "資料已是最新"
    assert "沒有新資料需要合併" in captured["message"]
    assert "未建立新的整合檔備份" in captured["message"]
    assert "無需合併" in view.log_text.toPlainText()
    assert "未建立新的整合檔備份" in view.log_text.toPlainText()


class StaleTechnicalUpdateService(FakeUpdateService):
    def check_data_overview(self):
        self.calls.append(("check_data_overview",))
        return {
            "daily_data": {"latest_date": "2026-05-20", "total_records": 100, "status": "ok"},
            "market_index": {"latest_date": "2026-05-19", "total_records": 10, "status": "ok"},
            "industry_index": {"latest_date": "2026-05-19", "total_records": 20, "status": "ok"},
            "broker_branch": {"latest_date": "2026-05-19", "total_records": 30, "status": "ok"},
            "technical_indicators": {"latest_date": "2026-05-19", "total_records": 40, "status": "ok"},
            "monthly_revenue": {"latest_date": "2026-05", "total_records": 244499, "status": "ok"},
        }


def make_view_with_service(service):
    app()
    return _TestableUpdateView(service)


def test_update_view_does_not_auto_scan_status_on_open():
    app()
    service = FakeUpdateService()

    view = UpdateView(service)

    assert service.calls == []
    assert view.check_status_btn.isEnabled()
    assert view.check_daily_ohlc_btn.isEnabled()
    assert "尚未執行全庫 OHLC 檢查" in view.daily_ohlc_check_status_label.text()


def test_daily_ohlc_check_is_manual_and_uses_background_task_worker(monkeypatch):
    view = make_view()
    service = view.update_service
    result = {
        "status": "partial",
        "scope": "all_existing_rows_in_sqlite_daily_prices",
        "checked_at": "2026-11-06T12:00:00+00:00",
        "total_records": 120,
        "complete_records": 70,
        "partial_records": 49,
        "all_ohlc_null_records": 1,
        "missing_field_counts": {"open": 1, "high": 2, "low": 3, "close": 4},
        "basis": "non_null_presence_only",
        "read_only": True,
        "reason": "只檢查欄位存在度。",
        "read_mode": "immutable_fallback",
        "warnings": ["目前使用唯讀快照。"],
    }
    calls = []

    def check_daily_prices_ohlc_completeness():
        calls.append("check")
        return result

    service.check_daily_prices_ohlc_completeness = check_daily_prices_ohlc_completeness
    DeferredTaskWorker.instances = []
    monkeypatch.setattr(update_view_module, "TaskWorker", DeferredTaskWorker)

    assert service.calls == []
    assert calls == []
    assert "僅檢查 SQLite daily_prices 已存在列" in view.check_daily_ohlc_btn.toolTip()

    view.check_daily_ohlc_btn.click()

    assert calls == []
    assert len(DeferredTaskWorker.instances) == 1
    worker = DeferredTaskWorker.instances[0]
    assert view.check_daily_ohlc_btn.isEnabled() is False
    assert "檢查執行中" in view.daily_ohlc_check_status_label.text()
    assert worker.task_function() is result
    worker.finished.emit(result)

    assert calls == ["check"]
    assert view.check_daily_ohlc_btn.isEnabled() is True
    assert view.check_daily_ohlc_btn.text() == "全庫 OHLC 檢查"
    summary = view.daily_ohlc_check_status_label.text()
    assert "檢查時間：2026-11-06T12:00:00+00:00" in summary
    assert "SQLite daily_prices 全表既有列；列數：120" in summary
    assert "完整／部分／全空列：70／49／1" in summary
    assert "開盤缺值 1｜最高缺值 2｜最低缺值 3｜收盤缺值 4" in summary
    assert "讀取模式：immutable_fallback" in summary
    assert "檢查提醒：目前使用唯讀快照。" in summary
    assert "不代表數值有效、市場覆蓋、來源資格或 PIT" in summary

    view._on_status_checked(
        {
            "daily_data": {
                "latest_date": "2026-11-05",
                "total_records": 120,
                "status": "ok",
            }
        }
    )
    assert (
        "檢查時間：2026-11-06T12:00:00+00:00"
        in view.daily_ohlc_check_status_label.text()
    )
    assert calls == ["check"]


def test_daily_ohlc_check_unknown_and_empty_results_are_not_promoted_to_complete():
    view = make_view()

    view._on_daily_ohlc_check_finished(
        {
            "status": "unknown",
            "scope": "all_existing_rows_in_sqlite_daily_prices",
            "checked_at": "2026-11-06T12:00:00+00:00",
            "total_records": None,
            "complete_records": None,
            "partial_records": None,
            "all_ohlc_null_records": None,
            "missing_field_counts": {
                "open": None,
                "high": None,
                "low": None,
                "close": None,
            },
            "basis": "non_null_presence_only",
            "read_only": True,
            "reason": "SQLite 資料庫不存在。",
        }
    )
    unknown_text = view.daily_ohlc_check_status_label.text()
    assert "狀態：未知" in unknown_text
    assert "原因：SQLite 資料庫不存在。" in unknown_text
    assert "完整／部分／全空列" not in unknown_text
    assert "OHLC 欄位缺值數" not in unknown_text
    assert "列數：0" not in unknown_text
    assert "缺值 0" not in unknown_text

    view._on_daily_ohlc_check_finished(
        {
            "status": "partial",
            "scope": "all_existing_rows_in_sqlite_daily_prices",
            "checked_at": "2026-11-06T12:00:30+00:00",
            "total_records": 4,
            "complete_records": 0,
            "partial_records": 0,
            "all_ohlc_null_records": 4,
            "missing_field_counts": {"open": 4, "high": 4, "low": 4, "close": 4},
            "basis": "non_null_presence_only",
            "read_only": True,
            "reason": "inconsistent status",
        }
    )
    inconsistent_text = view.daily_ohlc_check_status_label.text()
    assert "狀態：未知" in inconsistent_text
    assert "列數分類不一致" in inconsistent_text
    assert "列數：4" not in inconsistent_text

    view._on_daily_ohlc_check_finished(
        {
            "status": "empty",
            "scope": "all_existing_rows_in_sqlite_daily_prices",
            "checked_at": "2026-11-06T12:01:00+00:00",
            "total_records": 0,
            "complete_records": 0,
            "partial_records": 0,
            "all_ohlc_null_records": 0,
            "missing_field_counts": {"open": 0, "high": 0, "low": 0, "close": 0},
            "basis": "non_null_presence_only",
            "read_only": True,
            "reason": "daily_prices 是空表。",
        }
    )
    empty_text = view.daily_ohlc_check_status_label.text()
    assert "列數：0" in empty_text
    assert "分母 0，不計算完整率" in empty_text
    assert "開盤缺值 0｜最高缺值 0｜最低缺值 0｜收盤缺值 0" in empty_text
    assert "100%" not in empty_text


def test_daily_ohlc_check_error_keeps_unknown_reason_and_restores_button():
    view = make_view()
    view.check_daily_ohlc_btn.setEnabled(False)
    view.check_daily_ohlc_btn.setText("檢查中…")

    view._on_daily_ohlc_check_error("SQLite query failed")

    text = view.daily_ohlc_check_status_label.text()
    assert "狀態：未知" in text
    assert "原因：SQLite query failed" in text
    assert "完整／部分／全空列" not in text
    assert view.check_daily_ohlc_btn.isEnabled() is True
    assert view.check_daily_ohlc_btn.text() == "全庫 OHLC 檢查"


def test_scheduler_page_explains_artifact_scope_and_disabled_production_write():
    view = make_view()
    labels = [label.text() for label in view.findChildren(QLabel)]
    joined = "\n".join(labels)

    assert "只讀取明確的 scheduled artifacts" in joined
    assert "production_scheduler_allowed=false" in joined
    assert "單一工作；非整體 Scheduler 狀態" in joined
    assert "Simulated/Waiting for time" not in joined


def test_update_view_uses_workbench_navigation():
    view = make_view()

    assert isinstance(view.nav_list, QListWidget)
    assert isinstance(view.content_stack, QStackedWidget)
    assert [key for key, _label in view._nav_items] == [
        "all",
        "daily",
        "market",
        "industry",
        "broker_branch",
        "technical",
        "monthly_revenue",
        "institutional_flow",
        "credit_transaction",
        "tdcc_shareholding",
        "scheduler_status",
        "db_inspector",
    ]
    assert view.content_stack.count() == 12
    assert view.nav_list.currentRow() == 0


def test_update_view_reflows_for_narrow_viewport_without_changing_navigation():
    view = make_view()
    view.show()
    view.resize(390, 844)
    app().processEvents()

    assert view.workbench_layout.direction().name == "TopToBottom"
    assert view.nav_list.width() >= view.content_stack.width() - 2
    assert view.nav_list.maximumHeight() >= view.nav_list.minimumHeight()
    view.nav_list.verticalScrollBar().setValue(0)
    app().processEvents()
    assert view.nav_list.count() == 12
    assert view.nav_list.visualItemRect(view.nav_list.item(0)).top() >= 0
    assert (
        view.nav_list.visualItemRect(view.nav_list.item(4)).bottom()
        < view.nav_list.viewport().height()
    )
    assert view.nav_list.verticalScrollBar().maximum() > 0
    assert view._actions_layout.direction().name == "TopToBottom"
    assert all(
        button.sizePolicy().horizontalPolicy().name == "Expanding"
        for button in view._action_buttons
    )
    assert view._cards_layout.getItemPosition(0)[:2] == (0, 0)
    assert view._cards_layout.getItemPosition(1)[:2] == (0, 1)
    assert view._cards_layout.getItemPosition(2)[:2] == (1, 0)
    assert view._candidate_layout.getItemPosition(0)[:2] == (0, 0)
    assert view._candidate_layout.getItemPosition(1)[:2] == (1, 0)
    assert view.content_scroll.verticalScrollBar().maximum() > 0

    view.resize(900, 844)
    app().processEvents()

    assert view.workbench_layout.direction().name == "LeftToRight"
    assert view.nav_list.width() == 160
    assert view.nav_list.maximumHeight() > 190
    assert view._actions_layout.direction().name == "LeftToRight"
    assert all(
        button.sizePolicy().horizontalPolicy().name == "Fixed"
        for button in view._action_buttons
    )
    assert view._cards_layout.getItemPosition(0)[:2] == (0, 0)
    assert view._cards_layout.getItemPosition(5)[:2] == (1, 2)
    assert view._candidate_layout.getItemPosition(2)[:2] == (0, 2)


def test_tdcc_governance_page_exposes_latest_snapshot_candidate_command():
    view = make_view()

    tdcc_page = view.content_stack.widget(9)
    command_boxes = tdcc_page.findChildren(QTextEdit)

    assert any("--include-latest-tdcc" in box.toPlainText() for box in command_boxes)
    assert any("--sources tdcc" in box.toPlainText() for box in command_boxes)


def test_all_data_view_has_safe_update_primary_button():
    view = make_view()

    assert isinstance(view.quick_update_all_btn, QPushButton)
    assert view.quick_update_all_btn.text() == "快速更新 (跳過大型合併)"
    assert isinstance(view.safe_update_all_btn, QPushButton)
    assert view.safe_update_all_btn.text() == "安全更新 (完整 CSV + SQLite)"


def test_update_overview_desktop_shows_quick_update_on_first_screen():
    view = make_view()
    view.setStyleSheet(build_global_stylesheet())
    view.resize(1000, 680)
    view.show()
    app().processEvents()
    viewport = view.content_scroll.viewport()
    button = view.quick_update_all_btn
    assert viewport.rect().contains(button.rect().translated(button.mapTo(viewport, QPoint())))
    view.close()


def test_update_calendar_and_date_controls_fit_narrow_workbench():
    from PySide6.QtWidgets import QCalendarWidget

    view = make_view()
    view.setStyleSheet(build_global_stylesheet())
    view.resize(800, 680)
    view.show()
    app().processEvents()

    date_row = view._all_date_controls_layout.itemAt(0).layout()
    calendar = date_row.itemAt(2).widget()
    today = date_row.itemAt(3).widget()
    view.content_scroll.ensureWidgetVisible(calendar)
    app().processEvents()
    assert view.all_end_date.geometry().right() < calendar.geometry().left()
    assert calendar.geometry().right() < today.geometry().left()
    assert calendar.width() >= calendar.sizeHint().width()
    assert today.width() >= today.sizeHint().width()
    assert all(button.width() >= button.sizeHint().width() for button in view._action_buttons)

    calendar.click()
    app().processEvents()
    popup = view._calendar_popup
    assert popup.isVisible()
    assert calendar.screen().availableGeometry().contains(popup.geometry())
    date = QDate(2026, 11, 25)
    popup.findChild(QCalendarWidget).clicked.emit(date)
    assert not popup.isVisible()
    assert view.all_end_date.date() == view.daily_end_date.date() == date
    assert "～ 2026-11-25" in view.all_date_range_preview_label.text()
    view.close()


def test_all_data_actions_are_before_long_status_sections():
    view = make_view()
    action_group = view.findChild(QGroupBox, "updateImmediateActions")
    assert action_group is not None
    all_layout = view.all_page.layout()
    assert all_layout is not None
    timeline_group = view.data_update_timeline_table.parentWidget()
    assert all_layout.indexOf(action_group) < all_layout.indexOf(timeline_group)
    assert all_layout.indexOf(action_group) < all_layout.indexOf(view.p0_source_control_table.parentWidget())
    assert view._cards_layout.getItemPosition(5)[:2] == (1, 2)


def test_all_data_action_buttons_use_natural_width_in_wide_layout():
    view = make_view()
    assert all(
        button.sizePolicy().horizontalPolicy().name == "Fixed"
        for button in view._action_buttons
    )
    detail_buttons = (
        view.timeline_details_button,
        view.candidate_details_button,
        view.p0_details_button,
        view.readiness_details_button,
    )
    assert all(
        button.sizePolicy().horizontalPolicy().name == "Fixed"
        and button.text().startswith("展開：")
        for button in detail_buttons
    )
    view.timeline_details_button.setChecked(True)
    assert view.timeline_details_button.text().startswith("收合：")
    view.timeline_details_button.setChecked(False)
    assert view.timeline_details_button.text().startswith("展開：")
    all_layout = view.all_page.layout()
    assert all_layout is not None
    assert view._actions_layout.itemAt(view._actions_layout.count() - 1).spacerItem() is not None


def test_candidate_and_monthly_pages_expose_update_controls_near_top():
    view = make_view()

    monthly_page = view.content_stack.widget(6)
    monthly_fetch = monthly_page.findChild(QPushButton, "monthly_revenue_fetch_btn")
    assert monthly_fetch is not None
    assert monthly_fetch.text() == "抓取最新候選快照"
    assert any("預期" in label.text() for label in monthly_page.findChildren(QLabel))

    for row, source, expected_text in (
        (7, "institutional_flow", "更新至最新候選"),
        (8, "credit_transaction", "更新至最新候選"),
        (9, "tdcc_shareholding", "抓取最新週候選"),
    ):
        page = view.content_stack.widget(row)
        button = page.findChild(QPushButton, f"{source}_update_btn")
        assert button is not None
        assert button.text() == expected_text
        groups = page.findChildren(QGroupBox)
        operation_group = next(group for group in groups if group.title() == "資料檢查")
        info_group = next(
            group for group in groups if group.title() == "資料域狀態與治理說明"
        )
        page_layout = page.layout()
        assert page_layout is not None
        assert page_layout.indexOf(operation_group) < page_layout.indexOf(info_group)


def test_all_data_view_has_monthly_revenue_status_card():
    view = make_view()

    assert hasattr(view, "monthly_revenue_status_text")

    view._on_status_checked({
        "monthly_revenue": {
            "latest_date": "2026-06-30",
            "latest_period": "2026-06",
            "latest_available_period": "2026-05",
            "latest_available_date": "2026-06-17",
            "next_available_date": "2026-07-15",
            "pending_period_count": 1,
            "total_records": 246331,
            "status": "ok",
        }
    })

    text = view.monthly_revenue_status_text.toPlainText()
    assert "已匯入期別：2026-06" in text
    assert "目前可用期別：2026-05" in text
    assert "2026-07-15 起可用" in text
    assert "246,331" in text
    assert "月月營收資料" not in view.monthly_revenue_status_text.title_label.text()
    assert "月營收資料" in view.monthly_revenue_status_text.title_label.text()
    assert "最新可用日：" in view.monthly_revenue_status_text.date_label.text()
    assert "2026-06-17" in view.monthly_revenue_status_text.date_label.text()
    assert "2026-06" in view.monthly_revenue_status_text.extra_label.text()
    assert view.monthly_revenue_status_text.extra_label.wordWrap()
    assert "目前可用期別：2026-05" in view.monthly_revenue_status_text.extra_label.text()
    assert "待生效：1 個期別（2026-07-15 起可用）" in view.monthly_revenue_status_text.extra_label.text()
    assert "最新" in view.monthly_revenue_status_text.indicator_label.text()


def test_status_card_explains_lagging_source_freshness():
    view = make_view()

    view._on_status_checked({
        "daily_data": {
            "latest_date": "2026-08-28",
            "total_records": 100,
            "status": "ok",
            "freshness_status": "reference",
            "freshness_reference_date": "2026-08-28",
        },
        "technical_indicators": {
            "latest_date": "2026-08-27",
            "total_records": 90,
            "status": "lagging",
            "freshness_status": "lagging",
            "freshness_reference_date": "2026-08-28",
        },
    })

    text = view.technical_status_text.toPlainText()
    assert "狀態：待更新" in text
    assert "新鮮度基準日：2026-08-28（資料最新日：2026-08-27）" in text
    assert "待更新" in view.technical_status_text.indicator_label.text()


def test_status_card_does_not_turn_green_for_latest_text_when_status_is_error():
    app()
    card = StatusCard("測試")

    card.setPlainText("最新可用日：2026-06-17\n狀態：error: no such table")

    assert "異常" in card.indicator_label.text()
    assert MIDNIGHT_ANALYST.status_error in card.indicator_label.text()
    assert MIDNIGHT_ANALYST.status_success not in card.indicator_label.text()


def test_status_card_marks_localized_unavailable_as_abnormal():
    app()
    card = StatusCard("測試")

    card.setPlainText("最新日期：未知\n狀態：不可用")

    assert "異常" in card.indicator_label.text()
    assert MIDNIGHT_ANALYST.status_error in card.indicator_label.text()
    assert "待更新" not in card.indicator_label.text()


def test_global_status_error_clears_every_source_detail(monkeypatch):
    view = make_view()
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.Ok)

    sources = ("daily", "market", "industry", "broker_branch", "technical", "monthly_revenue")
    for source in sources:
        getattr(view, f"{source}_detail_status_label").setText("上一輪成功資料")

    view._on_status_error("SQLite 不可用")

    for source in sources:
        label_text = getattr(view, f"{source}_detail_status_label").text()
        assert "異常" in label_text
        assert "SQLite 不可用" in label_text
        assert "上一輪成功資料" not in label_text


def test_status_card_surfaces_immutable_snapshot_as_needs_confirmation():
    app()
    card = StatusCard("測試")

    card.setPlainText(
        "最新日期：2026-08-26\n"
        "總記錄數：10\n"
        "狀態：ok\n"
        "讀取模式：immutable_fallback\n"
        "提醒：可能只反映最後已提交內容"
    )

    assert "待更新" in card.indicator_label.text()
    assert MIDNIGHT_ANALYST.status_warning in card.indicator_label.text()
    assert "immutable_fallback" in card.extra_label.text()
    assert "可能只反映" in card.extra_label.text()


def test_status_card_surfaces_parser_ratio_in_extra_summary():
    app()
    card = StatusCard("P0")

    card.setPlainText(
        "最新日期：2026-08-28\n"
        "總記錄數：10\n"
        "解析通過率：100%（accepted/observed）\n"
        "狀態：candidate_available"
    )

    assert "解析通過率：100%（accepted/observed）" in card.extra_label.text()


def test_status_card_preserves_granular_non_success_states():
    app()

    cases = (
        ("partial", "部分完成", MIDNIGHT_ANALYST.status_warning),
        ("degraded", "需注意", MIDNIGHT_ANALYST.status_warning),
        ("action_required", "需處理", MIDNIGHT_ANALYST.status_warning),
        ("running", "進行中", MIDNIGHT_ANALYST.status_info),
        ("pending_human_review", "待人工覆核", MIDNIGHT_ANALYST.status_warning),
        ("not_computable_cost_ledger_missing", "尚不可計算", MIDNIGHT_ANALYST.status_warning),
        ("official_no_data", "官方無資料", MIDNIGHT_ANALYST.status_warning),
        ("blocked", "已阻擋", MIDNIGHT_ANALYST.status_error),
        ("not_configured", "未設定", MIDNIGHT_ANALYST.text_muted),
        (
            "blocked_insufficient_storage",
            "需處理",
            MIDNIGHT_ANALYST.status_error,
        ),
        (
            "direct_chain_storage_preflight_blocked",
            "需處理",
            MIDNIGHT_ANALYST.status_error,
        ),
    )
    for raw_status, label, color in cases:
        card = StatusCard("測試")
        card.setPlainText(f"最新日期：2026-08-28\n狀態：{raw_status}")

        assert label in card.indicator_label.text()
        assert color in card.indicator_label.text()


def test_status_card_placeholder_remains_unchecked_not_needs_update():
    app()
    card = StatusCard("測試")

    card.setPlainText("點擊「檢查資料狀態」以查看數據狀態")

    assert "未檢查" in card.indicator_label.text()
    assert MIDNIGHT_ANALYST.text_muted in card.indicator_label.text()
    assert "待更新" not in card.indicator_label.text()


@pytest.mark.parametrize(
    ("raw_status", "label", "color"),
    (
        ("ok", "最新", MIDNIGHT_ANALYST.status_success),
        ("unknown", "未檢查", MIDNIGHT_ANALYST.text_muted),
        ("candidate_available", "候選／研究", MIDNIGHT_ANALYST.status_error),
    ),
)
def test_status_card_uses_semantic_tokens_without_changing_raw_state(
    raw_status: str, label: str, color: str,
) -> None:
    app()
    card = StatusCard("測試")
    original = f"最新日期：2026-08-28\n狀態：{raw_status}"

    card.setPlainText(original)

    assert label in card.indicator_label.text()
    assert color in card.indicator_label.text()
    assert card.toPlainText() == original


def test_update_view_progress_never_moves_backwards():
    view = make_view()

    view._reset_progress()
    view._on_update_progress("外層流程", 88)
    view._on_update_progress("子流程回報", 5)

    assert view.progress_bar.value() == 88
    assert view._last_progress == 88


def test_update_view_exposes_current_manual_attempt_without_reusing_scheduler_result():
    view = make_view()

    assert "本次手動更新：尚未執行" in view.data_update_action_summary_label.text()

    view._active_update_operation = "安全更新"
    view._active_update_start_date = "2026-08-27"
    view._active_update_end_date = "2026-08-28"
    view._render_manual_update_summary(
        "failed",
        result={
            "success": False,
            "message": "market failed",
            "failed_step": "大盤指數更新",
            "warnings": ["每日股價已完成，未覆蓋本輪失敗步驟"],
        },
    )

    text = view.data_update_action_summary_label.text()
    assert "本次手動更新：失敗（failed）" in text
    assert "資料區間：2026-08-27 ~ 2026-08-28" in text
    assert "失敗步驟：大盤指數更新" in text
    assert "排程時間軸仍只讀取明確 status artifact" in text


def test_update_view_refreshes_manual_summary_on_update_error(monkeypatch):
    view = make_view()
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.Ok)

    view._active_update_operation = "每日股票數據"
    view._on_update_error("network timeout")

    text = view.data_update_action_summary_label.text()
    assert "本次手動更新：錯誤（error）" in text
    assert "network timeout" in text


def test_update_view_rechecks_status_after_partial_update_failure(monkeypatch):
    view = make_view()
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.Ok)
    checks = []
    view._check_data_status = lambda: checks.append("recheck")

    view._active_update_operation = "安全更新"
    view._on_update_all_finished(
        {
            "success": False,
            "failed_step": "大盤指數更新",
            "message": "market failed",
            "warnings": [],
        }
    )

    assert checks == ["recheck"]
    assert "本次手動更新：失敗（failed）" in view.data_update_action_summary_label.text()


def test_partial_status_payload_clears_stale_cards_instead_of_reusing_old_values():
    view = make_view()

    view._on_status_checked({
        "daily_data": {
            "latest_date": "2026-06-22",
            "total_records": 123,
            "status": "ok",
            "freshness_status": "current",
        }
    })

    assert "2026-06-22" in view.daily_status_text.toPlainText()
    assert "尚未檢查" in view.market_status_text.toPlainText()
    assert MIDNIGHT_ANALYST.text_muted in view.market_status_text.indicator_label.text()
    assert view.market_detail_status_label.text() == "尚未檢查此資料源狀態"


def test_global_status_refresh_updates_inline_source_summaries_too():
    view = make_view()

    view._on_status_checked({
        "daily_data": {
            "latest_date": "2026-06-22",
            "total_records": 123,
            "status": "ok",
        },
        "broker_branch": {
            "latest_date": "2026-06-21",
            "total_records": 456,
            "date_count": 2,
            "status": "ok",
        },
    })

    assert "2026-06-22" in view.daily_detail_status_label.text()
    assert "2026-06-21" in view.broker_branch_detail_status_label.text()


def test_global_status_refresh_updates_all_core_source_inline_summaries():
    view = make_view()

    view._on_status_checked({
        "daily_data": {"latest_date": "2026-06-22", "total_records": 123, "status": "ok"},
        "market_index": {"latest_date": "2026-06-22", "total_records": 456, "status": "ok"},
        "industry_index": {"latest_date": "2026-06-21", "total_records": 789, "status": "lagging"},
        "broker_branch": {"latest_date": "2026-06-22", "total_records": 12, "status": "ok"},
        "technical_indicators": {
            "latest_date": "2026-06-22",
            "total_records": 345,
            "file_count": 6,
            "status": "ok",
        },
        "monthly_revenue": {
            "latest_date": "2026-06-30",
            "latest_period": "2026-06",
            "latest_available_period": "2026-05",
            "latest_available_date": "2026-06-17",
            "next_available_date": "2026-07-15",
            "pending_period_count": 1,
            "total_records": 246331,
            "status": "ok",
        },
    })

    assert "最新日期：2026-06-22" in view.market_detail_status_label.text()
    assert "狀態：待更新" in view.industry_detail_status_label.text()
    assert "指標檔數：6" in view.technical_detail_status_label.text()
    assert "目前可用期別：2026-05" in view.monthly_revenue_detail_status_label.text()
    assert "待生效：1 個期別（2026-07-15 起可用）" in view.monthly_revenue_detail_status_label.text()


def test_candidate_source_pages_render_global_status_inline():
    view = make_view()

    assert hasattr(view, "institutional_flow_detail_status_label")
    assert hasattr(view, "credit_transaction_detail_status_label")
    assert hasattr(view, "tdcc_shareholding_detail_status_label")

    view._on_status_checked({
        "institutional_flow": {
            "latest_date": "2026-06-22",
            "total_records": 321,
            "status": "candidate_available",
            "disclaimer": "候選研究資料，不參與評分",
        },
        "credit_transaction": {
            "latest_date": "2026-06-21",
            "total_records": 123,
            "status": "MISSING",
        },
        "tdcc_shareholding": {
            "latest_date": "2026-06-20",
            "total_records": 45,
            "status": "unavailable",
        },
    })

    assert "最新日期：2026-06-22" in view.institutional_flow_detail_status_label.text()
    assert "狀態：候選可用" in view.institutional_flow_detail_status_label.text()
    assert "狀態：缺漏" in view.credit_transaction_detail_status_label.text()
    assert "狀態：不可用" in view.tdcc_shareholding_detail_status_label.text()


def test_global_status_error_clears_candidate_source_inline_summaries(monkeypatch):
    view = make_view()
    view._on_status_checked({
        "institutional_flow": {
            "latest_date": "2026-06-22",
            "total_records": 321,
            "status": "candidate_available",
        },
        "credit_transaction": {
            "latest_date": "2026-06-21",
            "total_records": 123,
            "status": "candidate_available",
        },
        "tdcc_shareholding": {
            "latest_date": "2026-06-20",
            "total_records": 45,
            "status": "candidate_available",
        },
    })
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.Ok)

    view._on_status_error("candidate status timeout")

    for source in ("institutional_flow", "credit_transaction", "tdcc_shareholding"):
        label = getattr(view, f"{source}_detail_status_label")
        assert "狀態：異常" in label.text()
        assert "candidate status timeout" in label.text()


def test_source_detail_error_only_marks_the_requested_source(monkeypatch):
    view = make_view()
    view._on_status_checked({
        "daily_data": {
            "latest_date": "2026-06-22",
            "total_records": 123,
            "status": "ok",
            "freshness_status": "current",
        },
        "market_index": {
            "latest_date": "2026-06-22",
            "total_records": 456,
            "status": "ok",
        },
    })
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.Ok)

    view._on_source_detail_error("market", "network timeout")

    assert "2026-06-22" in view.daily_status_text.toPlainText()
    assert "最新" in view.daily_status_text.indicator_label.text()
    assert "error: network timeout" in view.market_status_text.toPlainText()
    assert "異常" in view.market_status_text.indicator_label.text()


def test_selected_date_range_uses_recent_ten_business_days_for_auto_updates():
    view = make_view()
    view.end_date.setDate(QDate(2026, 6, 30))
    view.lookback_days.setValue(10)

    assert view._get_selected_date_range() == ("2026-06-17", "2026-06-30")


def test_quick_update_all_uses_ten_business_day_window_for_daily_tpex_and_broker():
    view = make_view()
    view.update_service.config.use_sqlite = True
    view.end_date.setDate(QDate(2026, 6, 30))
    view.lookback_days.setValue(10)

    result = view._run_update_all(mode="quick", progress_callback=lambda message, pct: None)

    assert result["success"] is True
    assert ("update_daily", "2026-06-17", "2026-06-30") in view.update_service.calls
    assert any(
        call[:3] == ("update_tpex_daily_price_range", "2026-06-17", "2026-06-30")
        for call in view.update_service.calls
    )
    assert ("sync_source_to_sqlite", "daily_price_files", "2026-06-17", "2026-06-30") in view.update_service.calls
    assert ("update_broker_branch", "2026-06-17", "2026-06-30") in view.update_service.calls
    assert (
        "sync_source_to_sqlite",
        "broker_branch_files",
        "2026-06-17",
        "2026-06-30",
    ) in view.update_service.calls


def test_safe_update_all_uses_ten_business_day_window_for_core_sources():
    view = make_view()
    view.update_service.config.use_sqlite = True
    view.end_date.setDate(QDate(2026, 6, 30))
    view.lookback_days.setValue(10)

    result = view._run_update_all(mode="safe", progress_callback=lambda message, pct: None)

    assert result["success"] is True
    assert ("update_daily", "2026-06-17", "2026-06-30") in view.update_service.calls
    assert ("update_market", "2026-06-17", "2026-06-30") in view.update_service.calls
    assert ("update_industry", "2026-06-17", "2026-06-30") in view.update_service.calls
    assert ("update_broker_branch", "2026-06-17", "2026-06-30") in view.update_service.calls


def test_safe_update_all_skips_technical_when_current():
    view = make_view()
    progress = []

    result = view._run_safe_update_all(
        progress_callback=lambda message, pct: progress.append((message, pct))
    )

    assert result["success"] is True
    assert [call[0] for call in view.update_service.calls] == [
        "check_data_overview",
        "update_daily",
        "update_tpex_daily_price_range",
        "sync_source_to_sqlite",
        "update_market",
        "sync_source_to_sqlite",
        "update_industry",
        "sync_source_to_sqlite",
        "update_broker_branch",
        "merge_daily_data",
        "merge_broker_branch_data",
        "sync_source_to_sqlite",
        "check_data_overview",
        "check_data_overview",
    ]
    daily_call = next(call for call in view.update_service.calls if call[0] == "update_daily")
    assert any(
        call[:3] == ("update_tpex_daily_price_range", daily_call[1], daily_call[2])
        for call in view.update_service.calls
    )
    assert ("sync_source_to_sqlite", "daily_price_files", daily_call[1], daily_call[2]) in view.update_service.calls
    assert ("sync_source_to_sqlite", "market_index", None, None) in view.update_service.calls
    assert ("sync_source_to_sqlite", "industry_index", None, None) in view.update_service.calls
    assert ("sync_source_to_sqlite", "daily_data", None, None) not in view.update_service.calls
    assert ("sync_source_to_sqlite", "broker_branch", None, None) in view.update_service.calls
    assert not any(call[0] == "calculate_technical_indicators" for call in view.update_service.calls)
    assert result["completed_steps"][-2]["result"]["skipped"] is True
    assert progress[0][1] == 0
    assert progress[-1][1] == 100


def test_safe_update_all_calculates_technical_when_stale():
    view = make_view_with_service(StaleTechnicalUpdateService())

    result = view._run_safe_update_all(progress_callback=lambda message, pct: None)

    assert result["success"] is True
    assert (
        "calculate_technical_indicators",
        None,
        False,
        None,
        120,
    ) in view.update_service.calls


def test_overview_check_uses_lightweight_service_contract():
    view = make_view()

    status = view._get_overview_status()

    assert status["daily_data"]["latest_date"] == "2026-05-19"
    assert view.update_service.calls == [("check_data_overview",)]


def test_source_detail_check_uses_detail_service_contract():
    view = make_view()

    detail = view._get_source_detail("broker_branch")

    assert detail == {"broker_branch": {"latest_date": "2026-05-19", "total_records": 1, "status": "ok"}}
    assert view.update_service.calls == [("check_source_detail", "broker_branch")]


def test_scheduler_detail_projection_updates_summary_and_raw_status_panel():
    view = make_view()

    view._render_source_detail_status(
        "scheduler_status",
        {
            "scheduler_status": {
                "status": "attention",
                "scheduler_state": "attention",
                "latest_date": "2026-08-28T12:00:00+00:00",
                "operation_count": 9,
                "core_ready_count": 2,
                "core_job_count": 6,
                "operational_count": 2,
                "guarded_count": 1,
                "attention_count": 5,
                "unavailable_count": 1,
                "scheduled_root": "C:/output/scheduled",
                "read_only": True,
                "operations": [],
            }
        },
    )

    summary = view.scheduler_status_detail_status_label.text()
    assert "排程狀態：需處理（attention）" in summary
    assert "核心工作就緒：2/6" in summary
    assert "邊界：唯讀" in summary
    assert "operation_count" in view.scheduler_status_log_box.toPlainText()
    assert "尚未提供各工作明細" in view.scheduler_status_log_box.toPlainText()


def test_scheduler_initial_preview_uses_injected_freshness_artifact(tmp_path):
    freshness_path = tmp_path / "freshness-status.json"
    freshness_path.write_text(
        json.dumps(
            {
                "task": "test-freshness",
                "status": "passed",
                "checked_at": "2026-08-28T05:00:01+08:00",
                "checks": {
                    "daily_prices_latest_date": "20260828",
                    "technical_indicators_latest_date": "20260828",
                },
                "warnings": [],
                "errors": [],
                "read_only": True,
            }
        ),
        encoding="utf-8",
    )
    view = _TestableUpdateView(
        FakeUpdateService(),
        data_freshness_status_path=freshness_path,
    )

    preview = view.scheduler_status_log_box.toPlainText()
    assert "單一排程 artifact：資料新鮮度（非整體 Scheduler）" in preview
    assert "工作：test-freshness" in preview
    assert "日價最新日：20260828" in preview
    assert '"checks"' not in preview


def test_source_tabs_have_operational_content():
    view = make_view()

    # 排除最後一個 db_inspector 頁面，因為它的 layout 與 widgets 結構不同
    for row in range(1, view.content_stack.count() - 1):
        page = view.content_stack.widget(row)
        labels = page.findChildren(QLabel)
        buttons = page.findChildren(QPushButton)

        assert len(labels) >= 2
        assert buttons


def test_source_date_controls_use_clear_calendar_buttons():
    view = make_view()

    for key in ("daily", "market", "industry", "broker_branch"):
        date_edit = getattr(view, f"{key}_end_date")
        assert isinstance(date_edit, QDateEdit)
        assert not date_edit.calendarPopup()

    buttons = [button.text() for button in view.findChildren(QPushButton)]
    assert buttons.count("日曆") >= 4


class FailingMarketService(FakeUpdateService):
    def update_market(self, start_date, end_date):
        self.calls.append(("update_market", start_date, end_date))
        return {"success": False, "message": "market failed"}


def test_safe_update_all_stops_after_failed_core_step():
    app()
    view = _TestableUpdateView(FailingMarketService())

    result = view._run_safe_update_all(progress_callback=lambda message, pct: None)

    assert result["success"] is False
    assert result["failed_step"] == "大盤指數更新"
    assert [call[0] for call in view.update_service.calls] == [
        "check_data_overview",
        "update_daily",
        "update_tpex_daily_price_range",
        "sync_source_to_sqlite",
        "update_market",
    ]


class FailingTpexService(FakeUpdateService):
    def update_tpex_daily_price(self, target_date):
        self.calls.append(("update_tpex_daily_price", target_date))
        return {"success": False, "message": "tpex failed", "tpex_rows": 0}

    def update_tpex_daily_price_range(
        self,
        start_date,
        end_date,
        delay_seconds=1.0,
        sync_to_sqlite=False,
        force_refresh=False,
        break_on_repeated_source_date=False,
        twse_no_data_dates=None,
    ):
        self.calls.append((
            "update_tpex_daily_price_range",
            start_date,
            end_date,
            delay_seconds,
            sync_to_sqlite,
            force_refresh,
            break_on_repeated_source_date,
        ))
        return {"success": False, "message": "tpex failed", "tpex_rows": 0}


def test_safe_update_all_continues_but_reports_failure_when_tpex_fails_after_twse_success():
    app()
    view = _TestableUpdateView(FailingTpexService())

    result = view._run_safe_update_all(progress_callback=lambda message, pct: None)

    assert result["success"] is False
    assert result["failed_step"] == "TPEX 每日股價更新"
    assert result["warnings"] == ["TPEX 每日股價更新: tpex failed"]
    assert [call[0] for call in view.update_service.calls] == [
        "check_data_overview",
        "update_daily",
        "update_tpex_daily_price_range",
        "sync_source_to_sqlite",
        "update_market",
        "sync_source_to_sqlite",
        "update_industry",
        "sync_source_to_sqlite",
        "update_broker_branch",
        "merge_daily_data",
        "merge_broker_branch_data",
        "sync_source_to_sqlite",
        "check_data_overview",
        "check_data_overview",
    ]


def test_manual_daily_update_also_fetches_tpex_daily_price(monkeypatch):
    from ui_qt.views import update_view

    monkeypatch.setattr(update_view, "ProgressTaskWorker", SynchronousTaskWorker)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.Ok)

    view = make_view()
    view.daily_radio.setChecked(True)
    view.end_date.setDate(QDate(2026, 6, 16))
    view.lookback_days.setValue(10)

    view._execute_update()

    assert ("update_daily", "2026-06-03", "2026-06-16") in view.update_service.calls
    assert any(
        call[:3] == ("update_tpex_daily_price_range", "2026-06-03", "2026-06-16")
        for call in view.update_service.calls
    )


def test_update_view_with_config_instantiates_inspector_widget(tmp_path):
    from data_module.config import TWStockConfig
    from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget

    # 建立臨時路徑
    data_root = tmp_path / "data"
    output_root = tmp_path / "output"
    data_root.mkdir()
    output_root.mkdir()

    # 建立隔離的 config
    config = TWStockConfig(
        data_root=data_root,
        output_root=output_root,
        profile="test"
    )
    config.use_sqlite = True

    # 注入到 FakeUpdateService
    service = FakeUpdateService()
    service.config = config

    # 實例化 view
    app()
    view = _TestableUpdateView(service)

    # 驗證 sqlite_inspector_widget 是否被成功建立
    assert view.nav_list.count() == 12
    # 最後一頁應該是 SqliteInspectorWidget 的實例
    last_widget = view.content_stack.widget(11)
    assert isinstance(last_widget, SqliteInspectorWidget)


def test_background_tpex_refresh_does_not_force_technical_all(monkeypatch, tmp_path):
    from ui_qt.views import update_view

    captured = {}

    class FakePopen:
        def __init__(self, cmd, **kwargs):
            captured["cmd"] = cmd
            self.pid = 12345

        def poll(self):
            return None

    monkeypatch.setattr(update_view.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)

    view = make_view()
    view.tpex_refresh_state_file = tmp_path / "tpex_full_refresh_status.json"
    view._execute_background_tpex_refresh()

    assert "--sync-sqlite" in captured["cmd"]
    assert "--technical-force-all" not in captured["cmd"]


def test_background_tpex_status_is_visible_and_write_failure_is_fail_closed(monkeypatch, tmp_path):
    from ui_qt.views import update_view

    view = make_view()
    view.tpex_refresh_state_file = tmp_path / "state.json"
    view._write_tpex_background_status({"status": "running", "message": "fetching"})

    assert "執行中" in view.tpex_background_status_label.text()
    assert "fetching" in view.tpex_background_status_label.text()

    started = {"value": False}

    def fake_popen(*args, **kwargs):
        started["value"] = True
        raise AssertionError("狀態檔失敗時不應啟動背景程序")

    monkeypatch.setattr(update_view.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(view, "_write_tpex_background_status", lambda payload: False)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.Ok)

    view._execute_background_tpex_refresh()

    assert started["value"] is False
    assert view.tpex_background_btn.isEnabled()


def test_tpex_cancel_marker_does_not_overwrite_child_terminal_receipt(tmp_path):
    """UI marker request must not race with the child-owned status writer."""

    view = make_view()
    view.tpex_refresh_state_file = tmp_path / "state.json"
    view._tpex_cancel_file = tmp_path / "state.json.cancel"
    view._write_tpex_background_status({"status": "running", "message": "fetching"})

    class TerminalAfterMarkerProcess:
        pid = 54321

        def __init__(self):
            self.poll_count = 0

        def poll(self):
            self.poll_count += 1
            return None if self.poll_count == 1 else 0

    class InterleavingCancelPath:
        def __init__(self, path: Path, state_path: Path):
            self.path = path
            self.state_path = state_path
            self.parent = path.parent

        def exists(self):
            return self.path.exists()

        def write_text(self, *args, **kwargs):
            result = self.path.write_text(*args, **kwargs)
            self.state_path.write_text(
                '{"status": "done", "cancel_requested": true}',
                encoding="utf-8",
            )
            writes.append("marker")
            return result

    process = TerminalAfterMarkerProcess()
    view._tpex_background_process = process
    writes = []
    # The child may publish its terminal receipt immediately after the marker
    # write.  Simulate that interleaving before the next observer poll.
    view._tpex_cancel_file = InterleavingCancelPath(
        tmp_path / "state.json.cancel",
        view.tpex_refresh_state_file,
    )
    assert view._request_tpex_background_cancel() is True
    assert json.loads(view.tpex_refresh_state_file.read_text(encoding="utf-8"))["status"] == "done"
    assert writes == ["marker"]


@pytest.mark.parametrize(
    "terminal_state",
    [
        {"status": "done"},
        {"status": "cancelled", "cancel_requested": True, "cancel_completed": True},
    ],
)
def test_tpex_nonzero_exit_overrides_stale_terminal_receipt(tmp_path, terminal_state):
    view = make_view()
    view.tpex_refresh_state_file = tmp_path / "state.json"
    view._tpex_cancel_file = tmp_path / "state.json.cancel"
    view.tpex_refresh_state_file.write_text(
        json.dumps(terminal_state),
        encoding="utf-8",
    )

    class FailedProcess:
        pid = 54322

        def poll(self):
            return 7

    view._tpex_background_process = FailedProcess()
    assert view._observe_tpex_background_process() is False

    state = json.loads(view.tpex_refresh_state_file.read_text(encoding="utf-8"))
    assert state["status"] == "failed"
    assert state["cancel_completed"] is False
    assert state["process_exit_code"] == 7
    assert "退出碼=7" in state["message"]
    assert view._tpex_process_exit_code == 7
    assert view._tpex_background_process is None


def test_monthly_revenue_tab_runs_mops_dry_run(monkeypatch, tmp_path):
    from ui_qt.views import update_view

    monkeypatch.setattr(update_view, "TaskWorker", SynchronousTaskWorker)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.Ok)

    view = make_view()
    snapshot = tmp_path / "mops_monthly_revenue_snapshot_2026-05_2026-06-16.csv"
    snapshot.write_text("market,period,stock_code\n", encoding="utf-8")
    view.monthly_revenue_snapshot_input.setText(str(snapshot))
    view.monthly_revenue_availability_input.setText("availability.csv")

    view._execute_monthly_revenue_backfill(apply=False)

    assert view.update_service.calls[-1] == (
        "dry_run_mops_monthly_revenue_backfill",
        str(snapshot),
        "availability.csv",
        "mops-static-snapshot-monthly-revenue-2026-06-16",
    )


def test_monthly_revenue_tab_uses_user_facing_chinese_labels():
    view = make_view()

    labels = [label.text() for label in view.content_stack.widget(6).findChildren(QLabel)]
    buttons = [button.text() for button in view.content_stack.widget(6).findChildren(QPushButton)]

    assert "候選快照（可選另一份）：" in labels
    assert "歷史可用日對照（系統預設）：" in labels
    assert "系統資料版本（自動，不需命名）：" in labels
    assert "只更新現況研究（獨立流程）" in [
        group.title()
        for group in view.content_stack.widget(6).findChildren(QGroupBox)
    ]
    assert view.monthly_revenue_snapshot_input.isReadOnly()
    assert view.monthly_revenue_availability_input.isReadOnly()
    assert view.monthly_revenue_source_version_input.isReadOnly()
    assert "先檢查，不寫入" in buttons
    assert "確認後寫入歷史月營收" in buttons
    assert all("Dry-run" not in text for text in labels + buttons)
    assert all("SQLite" not in text for text in labels + buttons)
    assert all("source_version" not in text for text in labels + buttons)


def test_monthly_revenue_tab_keeps_snapshot_directory_out_of_candidate_field(
    tmp_path,
    monkeypatch,
):
    service = FakeUpdateService()
    service.config.output_root = tmp_path
    view = make_view_with_service(service)

    assert view.monthly_revenue_snapshot_input.text() == ""
    assert view.monthly_revenue_source_version_input.text() == ""
    assert "目前沒有可用候選快照" in view.monthly_revenue_candidate_hint_label.text()
    assert str(tmp_path / "monthly_revenue_mops_snapshots") in (
        view.monthly_revenue_candidate_hint_label.text()
    )

    warnings = []
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda _parent, title, message: warnings.append((title, message)) or QMessageBox.Ok,
    )
    view._execute_monthly_revenue_backfill(apply=False)

    assert warnings and warnings[0][0] == "尚無月營收候選快照"
    assert not any(
        call[0] == "dry_run_mops_monthly_revenue_backfill"
        for call in service.calls
    )


def test_monthly_revenue_tab_uses_latest_csv_candidate_without_exposing_directory(
    tmp_path,
):
    service = FakeUpdateService()
    service.config.output_root = tmp_path
    snapshot_dir = tmp_path / "monthly_revenue_mops_snapshots"
    snapshot_dir.mkdir()
    candidate = snapshot_dir / "mops_monthly_revenue_snapshot_2026-07_2026-08-28.csv"
    candidate.write_text("market,period,stock_code\n", encoding="utf-8")

    view = make_view_with_service(service)

    assert view.monthly_revenue_snapshot_input.text() == str(candidate)
    assert view.monthly_revenue_source_version_input.text() == (
        "mops-static-snapshot-monthly-revenue-2026-08-28"
    )
    assert "目前候選：" in view.monthly_revenue_candidate_hint_label.text()


def test_monthly_revenue_fetch_result_replaces_empty_candidate_path(
    tmp_path,
    monkeypatch,
):
    service = FakeUpdateService()
    service.config.output_root = tmp_path
    view = make_view_with_service(service)
    candidate = tmp_path / "mops_monthly_revenue_snapshot_2026-08_2026-08-29.csv"
    candidate.write_text("market,period,stock_code\n", encoding="utf-8")
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)
    monkeypatch.setattr(view, "_check_source_detail", lambda *args, **kwargs: None)

    view._on_monthly_revenue_candidate_finished(
        {"success": True, "output_csv": str(candidate), "message": "候選已建立"}
    )

    assert view.monthly_revenue_snapshot_input.text() == str(candidate)
    assert view.monthly_revenue_source_version_input.text() == (
        "mops-static-snapshot-monthly-revenue-2026-08-29"
    )
    assert "目前候選：" in view.monthly_revenue_candidate_hint_label.text()


def test_monthly_revenue_tab_requires_confirmation_before_apply(monkeypatch, tmp_path):
    from ui_qt.views import update_view

    monkeypatch.setattr(update_view, "TaskWorker", SynchronousTaskWorker)
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.Ok)

    view = make_view()
    snapshot = tmp_path / "mops_monthly_revenue_snapshot_2026-05_2026-06-16.csv"
    snapshot.write_text("market,period,stock_code\n", encoding="utf-8")
    view.monthly_revenue_snapshot_input.setText(str(snapshot))
    view.monthly_revenue_availability_input.setText("availability.csv")

    view._execute_monthly_revenue_backfill(apply=False)
    view._execute_monthly_revenue_backfill(apply=True)

    assert any(call[0] == "apply_mops_monthly_revenue_backfill" for call in view.update_service.calls)


def test_monthly_revenue_apply_preview_is_invalidated_when_input_changes(monkeypatch, tmp_path):
    from ui_qt.views import update_view

    monkeypatch.setattr(update_view, "TaskWorker", SynchronousTaskWorker)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)
    warnings = []
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda _parent, title, message: warnings.append((title, message)) or QMessageBox.Ok,
    )
    view = make_view()
    snapshot = tmp_path / "mops_monthly_revenue_snapshot_2026-05_2026-06-16.csv"
    snapshot.write_text("market,period,stock_code\n", encoding="utf-8")
    view.monthly_revenue_snapshot_input.setText(str(snapshot))
    view.monthly_revenue_availability_input.setText("availability.csv")

    view._execute_monthly_revenue_backfill(apply=False)
    assert view.monthly_revenue_apply_btn.isEnabled()

    view.monthly_revenue_availability_input.setText("changed-availability.csv")
    assert view.monthly_revenue_apply_btn.isEnabled() is False
    view._execute_monthly_revenue_backfill(apply=True)

    assert warnings and warnings[-1][0] == "請先檢查候選"
    assert not any(
        call[0] == "apply_mops_monthly_revenue_backfill"
        for call in view.update_service.calls
    )

def test_safe_update_all_runs_conservative_sequence_sqlite():
    view = make_view()
    view.update_service.config.use_sqlite = True
    progress = []

    result = view._run_safe_update_all(
        progress_callback=lambda message, pct: progress.append((message, pct))
    )

    assert result["success"] is True
    assert [call[0] for call in view.update_service.calls] == [
        "check_data_overview",
        "update_daily",
        "update_tpex_daily_price_range",
        "sync_source_to_sqlite",
        "update_market",
        "sync_source_to_sqlite",
        "update_industry",
        "sync_source_to_sqlite",
        "update_broker_branch",
        "merge_daily_data",
        "merge_broker_branch_data",
        "sync_source_to_sqlite",
        "check_data_overview",
        "check_data_overview",
    ]
    assert ("sync_source_to_sqlite", "broker_branch", None, None) in view.update_service.calls


class FakeInspectorService:
    def __init__(self, total=250):
        self.total = total
        self.last_query = {}

    def is_enabled(self):
        return True

    def get_tables(self):
        return ["daily_prices", "broker_flows"]

    def get_distinct_column_values(self, table_name, column_name, limit=500):
        if table_name == "broker_flows" and column_name == "分點名稱":
            return ["凱基台北", "美商高盛"]
        return []

    def get_table_info(self, table_name):
        return {
            "success": True,
            "table_name": table_name,
            "total_records": self.total,
            "columns_count": 5,
            "earliest_date": "2026-05-01",
            "latest_date": "2026-05-30"
        }

    def get_table_schema(self, table_name):
        return pd.DataFrame([{"cid": 0, "name": "日期", "type": "TEXT"}])

    def query_table_data_count(self, **kwargs):
        return self.total

    def query_table_data(self, table_name, **kwargs):
        self.last_query = kwargs
        limit = kwargs.get("limit", 100)
        return pd.DataFrame([{"日期": f"2026-05-{i:02d}", "證券代號": "2330"} for i in range(min(limit, 10))])


class SynchronousTaskWorker:
    def __init__(self, task_function, *args, **kwargs):
        self.task_function = task_function
        self.args = args
        self.kwargs = kwargs

        class DummySignal:
            def __init__(self, name):
                self.name = name
                self.slots = []
            def connect(self, slot):
                self.slots.append(slot)
            def emit(self, *args):
                print(f"[DummySignal] emitting {self.name}")
                for slot in self.slots:
                    slot(*args)

        self.started = DummySignal("started")
        self.finished = DummySignal("finished")
        self.error = DummySignal("error")
        self.progress = DummySignal("progress")
        self.cancelled = DummySignal("cancelled")
        self.native_thread_finished = DummySignal("native_thread_finished")

    def deleteLater(self):
        pass

    def start(self):
        try:
            print("[SynchronousTaskWorker] start called")
            self.started.emit()
            print("[SynchronousTaskWorker] calling task_function")
            result = self.task_function(*self.args, **self.kwargs)
            print("[SynchronousTaskWorker] task_function finished, emitting finished")
            self.finished.emit(result)
            print("[SynchronousTaskWorker] finished emitted successfully")
        except Exception as e:
            print(f"[SynchronousTaskWorker] error: {e}")
            self.error.emit(str(e))
        finally:
            self.native_thread_finished.emit()

    def isRunning(self):
        return False

    def disconnect(self):
        pass

    def wait(self):
        pass


class DeferredTaskWorker:
    instances = []

    def __init__(self, task_function, *args, **kwargs):
        self.task_function = task_function
        self.args = args
        self.kwargs = kwargs

        class DummySignal:
            def __init__(self):
                self.slots = []

            def connect(self, slot):
                self.slots.append(slot)

            def emit(self, *args):
                for slot in list(self.slots):
                    slot(*args)

        self.finished = DummySignal()
        self.error = DummySignal()
        self.cancelled = DummySignal()
        self._running = False
        DeferredTaskWorker.instances.append(self)

    def start(self):
        self._running = True

    def isRunning(self):
        return self._running

    def wait(self):
        self._running = False

    def disconnect(self):
        raise AssertionError("running workers must not be disconnected")


def test_update_view_detail_refresh_does_not_cancel_running_merge(monkeypatch):
    from ui_qt.views import update_view

    DeferredTaskWorker.instances = []
    monkeypatch.setattr(update_view, "ProgressTaskWorker", DeferredTaskWorker)
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)

    view = make_view()
    view._execute_merge()
    merge_worker = DeferredTaskWorker.instances[-1]

    view._check_source_detail("market", force=True)

    assert merge_worker.isRunning()
    assert len(view._active_workers) == 2


def test_update_view_rejects_second_write_while_merge_is_running(monkeypatch):
    from ui_qt.views import update_view

    DeferredTaskWorker.instances = []
    monkeypatch.setattr(update_view, "ProgressTaskWorker", DeferredTaskWorker)
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)

    view = make_view()
    view._execute_merge()
    first_worker = DeferredTaskWorker.instances[-1]

    view._execute_merge()

    assert len(DeferredTaskWorker.instances) == 1
    assert first_worker.isRunning()
    assert view._worker_coordinator.has_active("write") is True

    first_worker._running = False
    first_worker.finished.emit({"success": True, "message": "merge ok"})
    assert view._worker_coordinator.has_active("write") is False


def test_sqlite_inspector_rapid_requests_keep_running_workers_alive(monkeypatch):
    from ui_qt.widgets import sqlite_inspector_widget

    DeferredTaskWorker.instances = []
    monkeypatch.setattr(sqlite_inspector_widget, "TaskWorker", DeferredTaskWorker)

    app()
    from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget

    widget = SqliteInspectorWidget(FakeInspectorService(total=250))
    widget.current_table = "daily_prices"

    widget._request_page(load_schema=False)
    widget._request_page(load_schema=False)

    assert len(DeferredTaskWorker.instances) == 2
    assert len(widget._active_workers) == 2


def test_sqlite_inspector_next_page_uses_offset(monkeypatch):
    from ui_qt.widgets import sqlite_inspector_widget
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(sqlite_inspector_widget, "TaskWorker", SynchronousTaskWorker)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.Ok)

    app()
    print("[Test] app() initialized")
    from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget
    service = FakeInspectorService(total=250)
    widget = SqliteInspectorWidget(service)
    widget._adjust_table_header = lambda *args, **kwargs: None
    widget.current_table = "daily_prices"
    widget.page_size = 100
    widget.current_page = 2
    print("[Test] calling _request_page")
    widget._request_page(load_schema=False)
    print("[Test] _request_page returned")

    assert service.last_query.get("offset") == 100



def test_filter_reload_resets_to_first_page(monkeypatch):
    from ui_qt.widgets import sqlite_inspector_widget
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(sqlite_inspector_widget, "TaskWorker", SynchronousTaskWorker)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.Ok)

    app()
    from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget
    service = FakeInspectorService(total=250)
    widget = SqliteInspectorWidget(service)
    widget._adjust_table_header = lambda *args, **kwargs: None
    widget.current_table = "daily_prices"
    widget.current_page = 4
    widget.stock_code_input.setText("2330")
    widget._load_current_table_data()

    assert widget.current_page == 1


def test_sqlite_inspector_uses_calendar_date_filters(monkeypatch):
    from ui_qt.widgets import sqlite_inspector_widget
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(sqlite_inspector_widget, "TaskWorker", SynchronousTaskWorker)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.Ok)

    app()
    from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget
    service = FakeInspectorService(total=250)
    widget = SqliteInspectorWidget(service)
    widget._adjust_table_header = lambda *args, **kwargs: None
    widget.current_table = "daily_prices"

    assert isinstance(widget.date_input, QDateEdit)
    assert not widget.date_input.calendarPopup()
    assert widget.date_input.text().strip() == ""

    widget._request_page(load_schema=False)
    assert service.last_query.get("date_str") is None

    widget._set_single_date_today()
    widget._request_page(load_schema=False)
    from ui_qt.utils.date_format import taipei_qdate
    assert service.last_query.get("date_str") == taipei_qdate().toString("yyyy-MM-dd")

    widget.date_input.setDate(QDate(2026, 5, 29))
    widget._request_page(load_schema=False)
    assert service.last_query.get("date_str") == "2026-05-29"


def test_sqlite_inspector_date_pickers_default_blank_but_calendar_opens_today():
    app()
    from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget

    service = FakeInspectorService(total=250)
    widget = SqliteInspectorWidget(service)
    from ui_qt.utils.date_format import taipei_qdate
    today = taipei_qdate()

    assert widget._date_filter_value(widget.date_input) == ""
    assert widget._date_filter_value(widget.start_date_input) == ""
    assert widget._date_filter_value(widget.end_date_input) == ""
    assert widget.date_input.text().strip() == ""
    assert widget._calendar_page_date(widget.date_input) == today
    assert widget._calendar_page_date(widget.start_date_input) == today
    assert widget._calendar_page_date(widget.end_date_input) == today

    widget._set_single_date_today()
    widget.start_date_input.setDate(QDate(2026, 5, 1))
    widget.end_date_input.setDate(QDate(2026, 5, 29))
    widget._clear_all_dates()

    assert widget._date_filter_value(widget.date_input) == ""
    assert widget._date_filter_value(widget.start_date_input) == ""
    assert widget._date_filter_value(widget.end_date_input) == ""


def test_sqlite_inspector_date_pickers_have_enough_width_for_full_dates():
    app()
    from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget

    widget = SqliteInspectorWidget(FakeInspectorService(total=250))

    assert widget.date_input.minimumWidth() >= 122
    assert widget.start_date_input.minimumWidth() >= 122
    assert widget.end_date_input.minimumWidth() >= 122
    assert widget.date_input.maximumWidth() <= 132
    assert widget.start_date_input.maximumWidth() <= 132
    assert widget.end_date_input.maximumWidth() <= 132
    calendar_button_texts = [button.text() for button in widget.findChildren(QPushButton)]
    assert calendar_button_texts.count("日曆") >= 3


def test_sqlite_inspector_stock_filters_are_wide_enough_for_placeholders():
    app()
    from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget

    widget = SqliteInspectorWidget(FakeInspectorService(total=250))

    assert widget.stock_code_input.minimumWidth() >= 112
    assert widget.stock_code_input.maximumWidth() >= 112
    assert widget.stock_name_input.minimumWidth() >= 145
    assert widget.stock_name_input.maximumWidth() >= 145


def test_sqlite_inspector_broker_branch_filter_uses_dropdown(monkeypatch):
    from ui_qt.widgets import sqlite_inspector_widget
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(sqlite_inspector_widget, "TaskWorker", SynchronousTaskWorker)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.Ok)

    app()
    from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget
    service = FakeInspectorService(total=250)
    widget = SqliteInspectorWidget(service)
    widget._adjust_table_header = lambda *args, **kwargs: None

    widget._on_table_changed("broker_flows")
    assert widget.broker_branch_combo.findText("凱基台北") >= 0
    assert widget.broker_branch_combo.maxVisibleItems() >= 20
    assert widget.broker_branch_dropdown_btn.text() == "展開"
    from ui_qt.theme.tokens import MIDNIGHT_ANALYST
    assert f"background-color: {MIDNIGHT_ANALYST.surface_2}" in widget.broker_branch_dropdown_btn.styleSheet()
    assert widget.broker_branch_dropdown_btn.minimumHeight() >= 26

    widget.broker_branch_combo.setCurrentText("凱基台北")
    widget._request_page(load_schema=False)

    assert service.last_query.get("broker_branch") == "凱基台北"


def test_sqlite_inspector_header_sort_requests_server_order(monkeypatch):
    from ui_qt.widgets import sqlite_inspector_widget
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(sqlite_inspector_widget, "TaskWorker", SynchronousTaskWorker)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.Ok)

    app()
    from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget
    service = FakeInspectorService(total=250)
    widget = SqliteInspectorWidget(service)
    widget._adjust_table_header = lambda *args, **kwargs: None
    widget.current_table = "daily_prices"
    widget._request_page(load_schema=False)

    widget._on_preview_header_clicked(0)

    assert service.last_query.get("sort_column") == "日期"
    assert service.last_query.get("sort_order") == "asc"
    assert widget.current_page == 1





def test_pandas_table_model_handles_duplicate_display_columns_without_series_error():
    from ui_qt.models.pandas_table_model import PandasTableModel
    from PySide6.QtCore import Qt

    df = pd.DataFrame([[1, 2]], columns=["漲跌", "漲跌"])
    model = PandasTableModel(df)

    assert model.data(model.index(0, 0)) == "1"
    assert model.data(model.index(0, 1)) == "2"
    assert model.data(model.index(0, 0), Qt.ToolTipRole) == "1"
    assert model.data(model.index(0, 1), Qt.ToolTipRole) == "2"
    assert model.headerData(0, Qt.Horizontal, Qt.ToolTipRole) == "漲跌"
    assert model.headerData(1, Qt.Horizontal, Qt.ToolTipRole) == "漲跌"


def test_pandas_table_model_tooltips_preserve_long_strings_and_list_values():
    from PySide6.QtCore import Qt
    from ui_qt.models.pandas_table_model import PandasTableModel

    long_text = "來源狀態與資料限制：" + "完整內容需要可以由提示讀取。" * 8
    df = pd.DataFrame(
        {
            "完整來源與治理說明": [long_text],
            "標籤": [["正式觀測", "唯讀", "人工覆核"]],
        }
    )
    model = PandasTableModel(df)

    assert model.data(model.index(0, 0), Qt.DisplayRole) == long_text
    assert model.data(model.index(0, 0), Qt.ToolTipRole) == long_text
    assert model.data(model.index(0, 1), Qt.ToolTipRole) == "正式觀測, 唯讀, 人工覆核"
    assert model.headerData(0, Qt.Horizontal, Qt.ToolTipRole) == "完整來源與治理說明"


def test_stale_worker_result_is_ignored():
    app()
    from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget
    import pandas as pd
    service = FakeInspectorService(total=250)
    widget = SqliteInspectorWidget(service)
    widget._active_request_id = 2
    widget._on_table_data_loaded(
        {
            "request_id": 1,
            "table_name": "daily_prices",
            "load_schema": False,
            "info": None,
            "schema": None,
            "filtered_count": 0,
            "preview": pd.DataFrame(),
        }
    )
    assert widget.preview_model is None




def test_all_tab_date_controls_sync_across_subtabs_and_execute_update_uses_business_days(monkeypatch):
    from ui_qt.views import update_view

    monkeypatch.setattr(update_view, "ProgressTaskWorker", SynchronousTaskWorker)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.Ok)

    view = make_view()
    view.all_end_date.setDate(QDate(2026, 6, 16))
    view.all_lookback.setValue(10)

    assert view.daily_end_date.date() == QDate(2026, 6, 16)
    assert view.market_end_date.date() == QDate(2026, 6, 16)
    assert view.industry_lookback.value() == 10
    assert view.broker_branch_lookback.value() == 10
    assert "2026-06-03 ～ 2026-06-16" in view.all_date_range_preview_label.text()

    view.market_radio.setChecked(True)
    view._execute_update()
    assert ("update_market", "2026-06-03", "2026-06-16") in view.update_service.calls


def test_daily_tab_has_ohlc_entry_and_ohlc_check_updates_summary_and_log(monkeypatch):
    from ui_qt.views import update_view

    class OhlcService(FakeUpdateService):
        def check_daily_prices_ohlc_completeness(self):
            return {
                "scope": "all_existing_rows_in_sqlite_daily_prices",
                "basis": "non_null_presence_only",
                "read_only": True,
                "status": "complete",
                "checked_at": "2026-11-17T12:00:00+08:00",
                "total_records": 100,
                "complete_records": 100,
                "partial_records": 0,
                "all_ohlc_null_records": 0,
                "missing_field_counts": {"open": 0, "high": 0, "low": 0, "close": 0},
            }

    monkeypatch.setattr(update_view, "TaskWorker", SynchronousTaskWorker)
    view = make_view_with_service(OhlcService())
    assert hasattr(view, "daily_tab_check_ohlc_btn")
    assert hasattr(view, "daily_tab_ohlc_status_label")

    view.daily_tab_check_ohlc_btn.click()

    assert "全庫 OHLC 檢查" in view.data_update_action_summary_label.text()
    assert "狀態：" in view.daily_tab_ohlc_status_label.text()
    assert "100" in view.daily_ohlc_check_status_label.text()
    assert "全庫 OHLC 檢查完成" in view.log_text.toPlainText()


def test_check_data_status_guards_reentrant_and_hero_cards_start_unchecked():
    view = make_view()
    for card in view._core_domain_cards.values():
        assert card["badge"].text() == "待檢查"

    class RunningDummyWorker:
        def isRunning(self):
            return True

    called = []
    view._status_check_worker = RunningDummyWorker()
    view._start_worker = lambda *args, **kwargs: called.append(True)
    view._check_data_status()
    assert called == []


def test_ohlc_check_does_not_replace_running_update_summary(monkeypatch):
    from ui_qt.views import update_view

    monkeypatch.setattr(update_view, 'TaskWorker', SynchronousTaskWorker)
    view = make_view()
    view._active_update_operation = '安全更新'
    view._active_update_start_date = '2026-06-01'
    view._active_update_end_date = '2026-06-10'
    view._render_manual_update_summary('running', message='下載中', progress=30)
    original = view.data_update_action_summary_label.text()
    monkeypatch.setattr(view, '_has_active_write_worker', lambda: True)
    view.update_service.check_daily_prices_ohlc_completeness = lambda: {'status': 'unavailable'}
    view._check_daily_prices_ohlc_completeness()
    assert view.data_update_action_summary_label.text() == original
    assert view._active_update_operation == '安全更新'
    assert '全庫 OHLC 檢查未知' in view.log_text.toPlainText()


def test_monthly_revenue_has_check_button_and_nav_hides_footer_on_db_inspector():
    view = make_view()
    monthly_page = view.content_stack.widget(6)
    assert any(
        btn.text() == "檢查此資料源狀態"
        for btn in monthly_page.findChildren(QPushButton)
    )

    view.nav_list.setCurrentRow(11)
    assert view.sqlite_sync_status_label.isHidden() is True
    assert view.log_group.isHidden() is True

    view.nav_list.setCurrentRow(0)
    assert view.sqlite_sync_status_label.isHidden() is False
    assert view.log_group.isHidden()
    assert not view.log_toggle.isHidden()
    view._log("測試更新失敗", error=True)
    assert view.log_toggle.isChecked()
    assert not view.log_group.isHidden()
    view.log_toggle.click()
    assert view.log_group.isHidden()


def test_merge_and_tech_calc_restore_button_labels_and_refresh_status(monkeypatch):
    from ui_qt.views import update_view

    class MergeTechService(FakeUpdateService):
        def merge_daily_data(self, force_all=False, progress_callback=None, cancel_callback=None):
            self.calls.append(("merge_daily_data", force_all))
            return {"success": True, "no_op": False, "total_records": 20, "merged_files": 1}

        def merge_broker_branch_data(self, progress_callback=None, cancel_callback=None):
            self.calls.append(("merge_broker_branch_data",))
            return {"success": True, "total_records": 8, "merged_branches": ["9200"]}

        def calculate_technical_indicators(
            self,
            target_stock=None,
            force_all=False,
            start_date=None,
            lookback_days=120,
            progress_callback=None,
            cancel_callback=None,
        ):
            self.calls.append(("calculate_technical_indicators", target_stock, force_all))
            return {"success": True, "total_stocks": 1, "success_count": 1, "fail_count": 0}

    monkeypatch.setattr(update_view, "ProgressTaskWorker", SynchronousTaskWorker)
    monkeypatch.setattr(update_view, "TaskWorker", SynchronousTaskWorker)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)

    svc = MergeTechService()
    svc.config.use_sqlite = True
    view = make_view_with_service(svc)
    view._do_merge(force_all=False)
    assert view.merge_btn.text() == "合併每日股價"
    assert view.force_merge_btn.text() == "強制重新合併所有每日股價"
    assert ("sync_source_to_sqlite", "daily_price_files", None, None) in view.update_service.calls

    view._execute_merge_broker_branch()
    assert view.merge_broker_branch_btn.text() == "合併券商分點"
    assert ("sync_source_to_sqlite", "broker_branch", None, None) in view.update_service.calls

    view._execute_calculate_technical_indicators()
    assert view.calculate_tech_btn.text() == "計算技術指標"
    assert "計算技術指標" in view.data_update_action_summary_label.text()


def test_update_view_800x680_wraps_date_controls_and_keeps_action_labels_visible():
    view = make_view()
    view.resize(800, 680)
    view.show()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()

    assert view._responsive_narrow is True
    assert view._all_date_controls_layout.direction().name == "TopToBottom"
    assert view._actions_layout.direction().name == "TopToBottom"
    assert "選定更新範圍：" in view.all_date_range_preview_label.text()
    for btn in (view.quick_update_all_btn, view.safe_update_all_btn, view.check_daily_ohlc_btn):
        assert btn.isVisible()
        assert btn.width() >= btn.fontMetrics().horizontalAdvance(btn.text())
    view.close()
