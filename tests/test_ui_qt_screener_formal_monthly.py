from contextlib import contextmanager

import pytest
from PySide6.QtWidgets import QApplication

pytest_plugins = ("test_daily_market_technical_official_disposition_revenue_archived_source_v3",)

from data_module.recommendation_current_fundamental_provider import RecommendationCurrentFundamentalProvider
from tests.test_ui_qt_daily_market_technical_official_disposition_revenue_view_v2 import _wait
from tests.screener_formal_monthly_fixtures import seed_formal_yoy_rows
from ui_qt.views.daily_market_technical_official_disposition_revenue_view import (
    DailyMarketTechnicalOfficialDispositionRevenueView, DailyRevenueSourceConfigV2,
)


@pytest.fixture(autouse=True)
def _isolated_protected_roots(tmp_path, monkeypatch):
    """所有隱含根均使用互不重疊的非 junction 測試目錄。"""
    roots = {}
    for name in ("DATA_ROOT", "OUTPUT_ROOT", "RESEARCH_STATE_ROOT",
                 "PERSONAL_DATA_ROOT", "PERSONAL_STORE_ROOT", "PERSONAL_JOURNAL_ROOT"):
        root = tmp_path / ("isolated-" + name.lower())
        root.mkdir()
        assert root.resolve() == root
        monkeypatch.setenv(name, str(root))
        roots[name] = root
    return roots


class _FixtureCalendar:
    @contextmanager
    def read_operation(self, *, allow_online_probe=False):
        yield self

    def is_official_trading_day(self, day):
        return True, "test calendar"


def test_monthly_ui_binds_formal_quality_to_archived_result_and_bookmark(archive_environment, monkeypatch, _isolated_protected_roots):
    env = archive_environment
    app = QApplication.instance() or QApplication([])
    source_fact = env.exact.page.rows[0].monthly_entry.source_fact
    current, comparator = source_fact.current, source_fact.comparator
    assert current is not None and comparator is not None
    formal = env.temp / "ui-formal.sqlite"
    seed_formal_yoy_rows(formal, current, comparator)
    base = RecommendationCurrentFundamentalProvider(
        db_file=env.provider.db_file, output_root=env.provider.output_root,
        monthly_source_root=env.provider.monthly_source_root,
        calendar_cache_path=env.provider.calendar_cache_path,
        temporary_closure_path=env.provider.temporary_closure_path,
    )
    config = DailyRevenueSourceConfigV2(
        provider=base, protected_roots=(_isolated_protected_roots["DATA_ROOT"], _isolated_protected_roots["OUTPUT_ROOT"]),
        reader_factory=lambda _cutoff: env.reader,
        exact_reader_factory=lambda _pin, _cutoff: env.reader,
        use_archived_sources=True,
        source_roots=(env.temp / "daily-source" / "daily-twse", env.temp / "daily-source" / "daily-tpex"),
        formal_monthly_quality_database=formal,
        owner_calendar_factory=_FixtureCalendar,
    )
    research, operations = env.temp / "ui-research", env.temp / "ui-operations"
    research.mkdir()
    operations.mkdir()
    view = DailyMarketTechnicalOfficialDispositionRevenueView(
        env.bundle.bundle_root, operation_root_parent=operations,
        monthly_artifact_root=research, daily_source_config_v2=config,
    )
    settled = []
    bookmarks = []
    view.operationSettled.connect(lambda kind, ok: settled.append((kind, ok)))
    view.bookmarkPrepared.connect(bookmarks.append)
    try:
        view.yoy_filter_enabled.setChecked(True)
        view.yoy_threshold_input.setText("0")
        view.refresh_catalog()
        _wait(app, lambda: len(settled) == 1, seconds=180)
        assert settled[-1][1], view.status_label.text()
        _wait(app, view._can_start, seconds=180)
        view.catalog_list.setCurrentRow(0)
        view.open_selected_candidate()
        _wait(app, lambda: len(settled) == 2, seconds=180)
        assert settled[-1][1], view.status_label.text()
        result = view.current_result
        assert result is not None and result.counts.visible_count == 1
        assert "monthly_formal_quality_identity_sha256" in dict(result.source_pins)
        assert "degraded" in view.summary_label.text()
        assert "可計算 1" in view.summary_label.text()
        assert "Owner 核准 T+1" in view.summary_label.text()
        snapshot = view.screener_workflow_snapshot()
        assert snapshot.result_version is not None
        assert snapshot.result_version.data_date != snapshot.result_version.decision_date
        assert "Owner 核准 T+1" in (snapshot.quality or "")
        with monkeypatch.context() as patch:
            def unexpected_rescan(_result):
                raise AssertionError("refresh must use already projected quality counts")
            patch.setattr(type(result), "monthly_formal_quality_counts", property(unexpected_rescan))
            assert "可計算 1" in (view.screener_workflow_snapshot().quality or "")
        assert current.period in str(view.table_model.index(0, 3).data())
        assert "正式" in str(view.table_model.index(0, 3).data())
        assert view.select_stock_code("1000")
        view.show_selected_detail()
        assert "本次篩選使用正式月營收" in view.detail_text.toPlainText()
        assert "Owner 核准 T+1" in view.detail_text.toPlainText()
        assert current.raw_source_version in view.detail_text.toPlainText()
        view.prepare_bookmark()
        _wait(app, lambda: len(settled) == 3, seconds=180)
        assert settled[-1][1] and len(bookmarks) == 1
        assert bookmarks[0].saved_recipe.base_recipe.monthly_formal_quality_identity_sha256
        assert view.restore_bookmark(bookmarks[0])
        _wait(app, lambda: len(settled) == 4, seconds=180)
        assert settled[-1][1], view.status_label.text()
        assert view.current_selected_row is not None and view.current_selected_row.stock_code == "1000"
    finally:
        view.begin_shutdown()
        _wait(app, view.begin_shutdown, seconds=180)
        view.close()
        app.processEvents()
