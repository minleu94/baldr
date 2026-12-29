"""MainWindow 執行期路徑解析與受控演練報表載入（無 Qt／MainWindow 依賴）。"""

from __future__ import annotations

from collections.abc import Mapping
import os
from pathlib import Path
from typing import Any

from app_module.engineering_closure_dashboard_service import (
    EngineeringClosureDashboardService,
    EvidenceRehearsalDashboard,
)


def _env_path(environ: Mapping[str, str], key: str) -> Path | None:
    configured = environ.get(key)
    return Path(configured).expanduser().resolve() if configured else None


def default_theme_catalog_root(output_root: Path, *, repo_root: Path) -> Path:
    """選標準版本庫；不存在時只回退到已知的開發版 snapshots 位置。"""
    default = Path(output_root) / "theme_research_snapshots"
    if default.is_dir():
        return default
    known_snapshot_root = (
        repo_root
        / "output"
        / "tasks"
        / "baldr-post-completion-execution"
        / "snapshots"
    )
    if known_snapshot_root.is_dir():
        return known_snapshot_root
    return default


def default_workbench_replay_summary_path(config: Any) -> Path | None:
    """只接受固定歷史 replay reference fix JSON，不掃描其他目錄。"""
    output_root = getattr(config, "output_root", None)
    if output_root is None:
        return None
    candidate = (
        Path(output_root)
        / "evidence_pipeline"
        / "historical_replay_reference_fix_20260706"
        / "historical_replay_2026-01-06_2026-07-06_reference_fix.json"
    )
    return candidate if candidate.exists() else None


def research_console_projection_path(
    environ: Mapping[str, str] | None = None,
) -> Path | None:
    """只接受顯式 sanitized projection；不掃描 development 或正式資料目錄。"""
    return _env_path(environ if environ is not None else os.environ, "RESEARCH_CONSOLE_PROJECTION")


def p0_source_audit_path(environ: Mapping[str, str] | None = None) -> Path | None:
    """只接受顯式 P0 audit artifact；不掃描正式資料或 QA 目錄。"""
    return _env_path(environ if environ is not None else os.environ, "P0_SOURCE_CONTROL_CENTER_AUDIT")


def p0_source_decision_path(environ: Mapping[str, str] | None = None) -> Path | None:
    """只接受顯式 P0 owner decision artifact；不掃描正式資料或 QA 目錄。"""
    return _env_path(environ if environ is not None else os.environ, "P0_SOURCE_CONTROL_CENTER_DECISIONS")


def p0_license_evidence_path(environ: Mapping[str, str] | None = None) -> Path | None:
    """只接受顯式 P0 license candidate artifact；不掃描正式資料或 QA 目錄。"""
    return _env_path(
        environ if environ is not None else os.environ,
        "P0_SOURCE_CONTROL_CENTER_LICENSE_EVIDENCE",
    )


def program_readiness_path(environ: Mapping[str, str] | None = None) -> Path | None:
    """只接受顯式整體 readiness artifact；不掃描正式資料或暫存目錄。"""
    return _env_path(environ if environ is not None else os.environ, "PROGRAM_READINESS_ARTIFACT")


def monthly_revenue_availability_candidate_path(
    environ: Mapping[str, str] | None = None,
) -> Path | None:
    """只接受顯式月營收 availability candidate；不掃描正式資料或暫存目錄。"""
    return _env_path(
        environ if environ is not None else os.environ,
        "MONTHLY_REVENUE_AVAILABILITY_CANDIDATE",
    )


def data_update_status_path(
    config: Any,
    environ: Mapping[str, str] | None = None,
) -> Path | None:
    """資料更新時間軸只讀取明確 artifact；未設定時使用固定排程出口。"""
    configured = _env_path(environ if environ is not None else os.environ, "DATA_UPDATE_STATUS_ARTIFACT")
    if configured is not None:
        return configured
    output_root = getattr(config, "output_root", None)
    if output_root is None:
        return None
    return (Path(output_root) / "scheduled" / "data_update_quick" / "latest_status.json").resolve()


def data_freshness_status_path(
    config: Any,
    environ: Mapping[str, str] | None = None,
) -> Path | None:
    """資料 freshness 時間軸出口；不搜尋其他 latest_status。"""
    configured = _env_path(environ if environ is not None else os.environ, "DATA_FRESHNESS_STATUS_ARTIFACT")
    if configured is not None:
        return configured
    output_root = getattr(config, "output_root", None)
    if output_root is None:
        return None
    return (Path(output_root) / "scheduled" / "data_freshness" / "latest_status.json").resolve()


def data_update_history_path(
    config: Any,
    environ: Mapping[str, str] | None = None,
) -> Path | None:
    """資料更新 append-only history；只接受明確設定或固定排程出口。"""
    configured = _env_path(environ if environ is not None else os.environ, "DATA_UPDATE_HISTORY_ARTIFACT")
    if configured is not None:
        return configured
    output_root = getattr(config, "output_root", None)
    if output_root is None:
        return None
    return (Path(output_root) / "scheduled" / "data_update_quick" / "history.jsonl").resolve()


def tpex_status_path(
    config: Any,
    environ: Mapping[str, str] | None = None,
) -> Path | None:
    """TPEX 背景流程狀態出口；只使用固定 meta_data 檔案。"""
    configured = _env_path(environ if environ is not None else os.environ, "TPEX_REFRESH_STATUS_ARTIFACT")
    if configured is not None:
        return configured
    meta_data_dir = getattr(config, "meta_data_dir", None)
    if meta_data_dir is None:
        data_root = getattr(config, "data_root", None)
        if data_root is None:
            return None
        meta_data_dir = Path(data_root) / "meta_data"
    return (Path(meta_data_dir) / "tpex_full_refresh_status.json").resolve()


def controlled_rehearsal_dashboard(
    environ: Mapping[str, str] | None = None,
) -> EvidenceRehearsalDashboard | None:
    """讀取顯式設定的受控演練報表，不開啟任何資料庫。"""
    configured = (environ if environ is not None else os.environ).get("EVIDENCE_REHEARSAL_REPORT")
    if not configured:
        return None
    try:
        return EngineeringClosureDashboardService().load_rehearsal_report(Path(configured))
    except ValueError as error:
        return EvidenceRehearsalDashboard(
            tier="engineering_fixture",
            status="blocked",
            coverage=(),
            blockers=(f"controlled_rehearsal_report_unavailable:{error}",),
        )
