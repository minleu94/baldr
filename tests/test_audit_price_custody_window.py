from datetime import date, datetime

from scripts.research.audit_price_custody_window import available_receipts


def test_missing_roots_produce_no_candidates(tmp_path):
    assert available_receipts((tmp_path,), venue='twse', day=date(2026, 9, 14),
                              cutoff=datetime.fromisoformat('2026-12-11T21:20:00+08:00')) == []
