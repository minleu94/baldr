import pytest

from ui_qt.views.watchlist.candidate_filter import apply_candidate_row_filters


class _Table:
    def __init__(self):
        self.enabled = True
        self.changed = []

    def updatesEnabled(self):
        return self.enabled

    def setUpdatesEnabled(self, value):
        self.enabled = value

    def setRowHidden(self, row, hidden):
        self.changed.append((row, hidden))


def test_fast_section_filter_keeps_identity_and_distinct_counts():
    entries = [
        ("2330", "2330", "台積電", "manual", "自選", "a", False, False),
        ("2330", "2330", "台積電", "recommendation", "推薦", "b", True, True),
        ("0050", "0050", "元大", "manual", "自選", None, False, False),
        ("2317", "2317", "鴻海", "bookmark", "收藏", "c", False, True),
    ]
    table, hidden = _Table(), [False] * 4
    counts = {"reviewed": 0, "unknown": 0}
    matching, eligible, codes, stats = apply_candidate_row_filters(
        entries, "2330", {"a": "reviewed"}, "all", counts, lambda row: True,
        "pure_self", True, table, hidden,
    )
    assert (matching, eligible, codes) == (1, 2, {"2330", "0050"})
    assert stats == ("pure_self", 1, 1, 2, 2, 0, 0, 2)
    assert counts == {"reviewed": 1, "unknown": 1}
    assert hidden == [False, True, True, True]
    assert table.enabled


def test_custom_section_receives_verified_bookmark_marker():
    seen = []
    def section(row):
        seen.append(row)
        return row["research_bookmark"] is not None
    entries = [("2330", "2330", "name", "research", "來源", "a", True, True)]
    table, hidden = _Table(), [False]
    matching, eligible, _, _ = apply_candidate_row_filters(
        entries, "", {}, "all", {"unknown": 0}, section, None, False, table, hidden,
    )
    assert (matching, eligible) == (1, 1)
    assert seen == [{"證券代號": "2330", "source": "research", "來源": "來源", "research_bookmark": {"schema_version": "cached"}}]


def test_table_updates_are_restored_even_if_row_update_fails():
    class FailingTable(_Table):
        def setRowHidden(self, row, hidden):
            raise RuntimeError("failure")
    table = FailingTable()
    with pytest.raises(RuntimeError, match="failure"):
        apply_candidate_row_filters(
            [("2330", "2330", "name", "manual", "自選", None, False, False)],
            "nomatch", {}, "all", {"unknown": 0}, None, None, False, table, [False],
        )
    assert table.enabled
