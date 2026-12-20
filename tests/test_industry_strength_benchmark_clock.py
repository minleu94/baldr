from datetime import date
from decimal import Decimal
from types import SimpleNamespace
import json

from app_module.industry_strength_service import (
    IndustryStrengthService,
    SQLiteIndustryStrengthDataProvider,
)


def test_benchmark_evidence_must_be_known_by_decision_and_match_close(tmp_path, monkeypatch):
    output = tmp_path / "output"
    status = output / "scheduled/data_update_quick/latest_status.json"
    status.parent.mkdir(parents=True)
    status.write_text(json.dumps({"steps": [{"name": "sync_market_index_to_sqlite",
        "status": "passed", "result": {"row_evidence": {"id": "test"}}}]}), encoding="utf-8")
    provider = SQLiteIndustryStrengthDataProvider(tmp_path / "market.sqlite", output_root=output)
    service = IndustryStrengthService(config=SimpleNamespace(data_root=tmp_path), provider=provider)
    row = SimpleNamespace(close=Decimal("100"), first_observed_at="2026-12-15T14:00:00+08:00")
    monkeypatch.setattr("app_module.industry_strength_service.read_taiex_market_index_evidence",
                        lambda **kwargs: SimpleNamespace(status="unknown", reason_code="no_explicit_capture"))
    monkeypatch.setattr("app_module.industry_strength_service.read_saved_taiex_market_index_evidence",
                        lambda **kwargs: SimpleNamespace(status="attested", row=row)
                        if kwargs["source_date"] == "2026-12-15" else SimpleNamespace(status="unknown", row=None))

    observed = service._benchmark_available_at
    assert observed(date(2026, 12, 15), Decimal("100"), "2026-12-15T13:59:59+08:00") is None
    assert observed(date(2026, 12, 15), Decimal("100"), "2026-12-15T14:00:00+08:00") == row.first_observed_at
    assert observed(date(2026, 12, 15), Decimal("101"), "2026-12-15T14:00:00+08:00") is None
    assert observed(date(2026, 12, 15), Decimal("100"), "2026-12-15T14:00:00") is None
    assert observed(date(2026, 12, 16), Decimal("100"), None) is None
