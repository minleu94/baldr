import sys

from PySide6.QtWidgets import QApplication

from app_module.research_run_dtos import ResearchRunMetadataDTO
from ui_qt.views.research_lab.run_registry_compare_widget import RunRegistryCompareWidget
from app_module.research_run_comparison_service import ResearchRunComparisonService


def test_empty_registry_and_filtered_empty_offer_distinct_actions():
    app = QApplication.instance() or QApplication(sys.argv)
    widget = RunRegistryCompareWidget(object())
    calls = []
    widget.openBacktestRequested.connect(lambda: calls.append(True))
    assert widget.empty_registry_panel.isHidden()
    request = widget.begin_run_list_request()
    widget.apply_run_list_response(request, [])
    assert not widget.empty_registry_panel.isHidden()
    assert not widget.open_backtest_button.isHidden()
    assert widget.clear_filters_button.isHidden()
    widget.open_backtest_button.click()
    assert calls == [True]
    run = ResearchRunMetadataDTO(run_id="a", run_name="a", run_type="single_backtest", strategy_id="alpha")
    widget.apply_run_list_response(request, [run])
    widget.strategy_filter.setText("no match")
    assert not widget.empty_registry_panel.isHidden()
    assert widget.open_backtest_button.isHidden()
    assert not widget.clear_filters_button.isHidden()
    widget.clear_filters_button.click()
    assert widget.strategy_filter.text() == ""
    assert widget.run_list.count() == 1
    assert widget.empty_registry_panel.isHidden()
    widget.close()
    app.processEvents()


def test_condition_rows_and_service_share_unknown_state():
    app = QApplication.instance() or QApplication(sys.argv)
    widget = RunRegistryCompareWidget(object())
    first = ResearchRunMetadataDTO(run_id="a", run_name="a", run_type="single_backtest")
    second = ResearchRunMetadataDTO(run_id="b", run_name="b", run_type="single_backtest", original_input={"raw_params": {"fee_bps": 0}})
    frame = widget._build_params_diff([first, second]).set_index("parameter")
    assert frame.loc["fee_bps", "狀態"] == "？原值未齊"
    assert frame.loc["data_fingerprint", "狀態"] == "？原值未齊"
    assert ResearchRunComparisonService().evaluate_comparability([first, second]).condition_state == "未核齊"
    widget.close()
    app.processEvents()
