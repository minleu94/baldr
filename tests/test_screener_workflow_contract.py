from ui_qt.views.screener_workflow_contract import (
    ScreenerVersionIdentity,
    same_screener_version,
)


def test_version_comparison_requires_source_identity_not_just_date():
    result = ScreenerVersionIdentity("結果", "2026-11-10", "snapshot-a")
    assert same_screener_version(result, None) is None
    assert same_screener_version(
        result, ScreenerVersionIdentity("候選", "2026-11-10", None)
    ) is None
    assert same_screener_version(
        result, ScreenerVersionIdentity("候選", "2026-11-10", "snapshot-b")
    ) is False
    assert same_screener_version(
        result, ScreenerVersionIdentity("候選", "2026-11-10", "snapshot-a")
    ) is True
    assert same_screener_version(
        result, ScreenerVersionIdentity("候選", "2026-11-11", "snapshot-a")
    ) is None
    assert same_screener_version(
        result, ScreenerVersionIdentity("候選", "2026-11-10", " ")
    ) is None


def test_version_comparison_rejects_conflicting_explicit_data_dates():
    result = ScreenerVersionIdentity("結果", "2026-11-10", "snapshot-a", "2026-11-09")
    assert same_screener_version(result, ScreenerVersionIdentity("候選", "2026-11-10", "snapshot-a")) is True
    assert same_screener_version(result, ScreenerVersionIdentity("候選", "2026-11-10", "snapshot-a", "2026-11-09")) is True
    assert same_screener_version(result, ScreenerVersionIdentity("候選", "2026-11-10", "snapshot-a", "2026-11-08")) is None
