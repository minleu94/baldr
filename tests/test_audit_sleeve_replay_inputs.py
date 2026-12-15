from datetime import date, timedelta

from scripts.research.audit_sleeve_replay_inputs import inspect, valid_bar


def test_grouped_decimal_prices_are_parsed_without_accepting_malformed_grouping():
    assert valid_bar(["3,785.00", "0", "0", "3,830.00", "0", "0"])
    assert not valid_bar(["3,78.00", "0", "0", "3,830.00", "0", "0"])


def test_counts_missing_prices_and_recorded_actions_without_selecting_performance():
    days = [(date(2022, 1, 1) + timedelta(days=i)).isoformat() for i in range(23)]
    symbols = [str(i) for i in range(10)]
    bundle = {"top300_by_day": {d: symbols for d in days},
              "prices": {s: {d: ["10", "10", "10", "10", "100", "1000"] for d in days} for s in symbols}}
    fit = {"daily": {days[0]: {"top": symbols}}}
    report = {"candidate_only": True, "formal_pit": False,
              "folds": {fold: {"fits": {"hgb_combined": fit, "lgbm_combined": fit}}
                        for fold in ("2022", "2023", "2024", "2025")}}
    actions = {"events": [{"event_date": days[4], "symbol": symbols[0]}]}
    counts = inspect(report, bundle, actions)["counts"]["hgb_combined:2022"]
    assert counts["total_matured"] == 1
    assert counts["action_in_window"] == 1
    assert counts["no_missing_or_recorded_action"] == 0
    del bundle["prices"][symbols[1]][days[5]]
    counts = inspect(report, bundle, actions)["counts"]["hgb_combined:2022"]
    assert counts["missing_price_window"] == 1
    assert counts["missing_intermediate"] == 1
    assert counts["missing_entry"] == 0
    assert counts["missing_exit"] == 0
    assert counts["both_missing_and_action"] == 1
