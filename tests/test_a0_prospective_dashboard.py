"""A0 前瞻唯讀服務與 Qt 看板元件測試。"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app_module.a0_prospective_read_service import A0ProspectiveReadService
from ui_qt.views.runtime_view import RuntimeView
from ui_qt.widgets.a0_prospective_dashboard_widget import A0ProspectiveDashboardWidget


def _ensure_app() -> QApplication:
    inst = QApplication.instance()
    if inst is None:
        inst = QApplication(sys.argv)
    return inst


def test_a0_prospective_read_service_and_widget(tmp_path: Path) -> None:
    _ensure_app()
    prospective = tmp_path / "prospective"
    audit_dir = prospective / "audit"
    witness_dir = tmp_path / "witness"
    us_clock_dir = tmp_path / "us_clock"
    audit_dir.mkdir(parents=True)
    witness_dir.mkdir(parents=True)
    us_clock_dir.mkdir(parents=True)

    (prospective / "decision_20261130.json").write_text(
        json.dumps(
            {
                "decision_date": "2026-11-30",
                "execution_date": "2026-12-01",
                "data_cutoff_ts": "2026-12-01T05:10:52+08:00",
                "entry_slot_id": 19,
                "entry_slot_available": True,
                "planned_exit": "2026-12-30",
                "maturing_slot": {"slots": []},
                "data_as_of": {
                    "signal_role": "T-1",
                    "momentum_and_beta_latest_session": "2026-11-27",
                    "source_quote_session": "2026-11-30",
                },
                "per_symbol_restriction_notices": [
                    {
                        "symbol": "9933",
                        "status_on_decision_date": {"is_disposition": True},
                    }
                ],
                "signal_ranking": [
                    {
                        "rank": 1,
                        "symbol": "9933",
                        "liquidity_rank": 140,
                        "mom20_bp": "1942.604857",
                        "beta120": "0.4923",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (prospective / "settlement_20261201.json").write_text(
        json.dumps(
            {
                "execution_date": "2026-12-01",
                "netting": [
                    {
                        "symbol": "9933",
                        "action": "BUY",
                        "net_shares": "1000",
                        "net_amount_twd": "50000",
                        "legs_summary": "slot#19(+1000)",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (audit_dir / "NEEDS_REVIEW_20261201.json").write_text("{}", encoding="utf-8")
    (witness_dir / "witness_20261130T211247Z_abcd1234.json").write_text(
        json.dumps(
            {
                "status": "PUSHED_AND_READ_BACK",
                "repo": "minleu94/baldr-a0-time-witness",
                "commit_sha": "abcdef1234567890",
                "github_server_readback_at": "2026-11-30T21:12:50+00:00",
                "new_decisions": [{"externally_witnessed_before_cutoff": True}],
            }
        ),
        encoding="utf-8",
    )
    (us_clock_dir / "us_clock_20261201.json").write_text(
        json.dumps(
            {
                "execution_date": "2026-12-01",
                "bridge_state": "SINGLE_SESSION",
                "advisory_regime": "Normal",
                "advisory_note": "僅供人工判讀參考，不自動縮放或調整 A0 倉位。",
                "indices": {
                    "^SOX": {"status": "OK", "return_20d_bp": "120.5", "vol_20d_ann_pct": "22.1"},
                    "^IXIC": {"status": "OK", "return_20d_bp": "80.0", "vol_20d_ann_pct": "16.5"},
                    "^GSPC": {"status": "OK", "return_20d_bp": "50.0", "vol_20d_ann_pct": "12.3"},
                },
            }
        ),
        encoding="utf-8",
    )

    service = A0ProspectiveReadService(
        tmp_path,
        prospective_dir=prospective,
        witness_dir=witness_dir,
        us_clock_dir=us_clock_dir,
    )
    dto = service.load_snapshot()
    assert dto.availability == "ready"
    assert dto.locked_before_0830 is True
    assert dto.witness.status == "PUSHED_AND_READ_BACK"
    assert dto.needs_review_files == ("NEEDS_REVIEW_20261201.json",)
    assert len(dto.candidates) == 1
    assert dto.candidates[0].restriction_badge == "處置"
    assert len(dto.netting_rows) == 1
    assert dto.regime_light.advisory_regime == "Normal"

    widget = A0ProspectiveDashboardWidget()
    widget.render_snapshot(dto)
    assert "2026-11-30" in widget.status_banner.text()
    assert "PUSHED_AND_READ_BACK" in widget.witness_label.text()
    assert not widget.needs_review_banner.isHidden()
    assert widget.candidates_table.rowCount() == 1
    assert widget.netting_table.rowCount() == 1
    assert "不自動縮放" in widget.regime_title.text()

    view = RuntimeView()
    view.on_a0_dashboard_updated(dto)
    assert view.a0_dashboard_widget.candidates_table.rowCount() == 1
