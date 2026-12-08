import pandas as pd

from analysis_module.technical_analysis.technical_date_support import (
    safe_convert_technical_dates,
)
from analysis_module.technical_analysis.technical_indicators import (
    TechnicalIndicatorCalculator,
)


def test_safe_convert_technical_dates_preserves_legacy_values_and_input() -> None:
    source = pd.Series(
        [
            "20260526",
            "2026/05/27",
            "2026-05-28 15:00:00",
            "bad-date",
            None,
            20260530.0,
            "NaT",
        ]
    )
    original = source.copy()
    expected = [
        "2026-05-26",
        "2026-05-27",
        "2026-05-28",
        None,
        None,
        "2026-05-30",
        None,
    ]

    result = safe_convert_technical_dates(source)
    facade_result = TechnicalIndicatorCalculator(logger=object())._safe_convert_date(
        source
    )

    assert result.tolist() == expected
    assert facade_result.tolist() == expected
    pd.testing.assert_series_equal(source, original)


def test_safe_convert_technical_dates_preserves_mixed_values_on_repeated_calls() -> None:
    source = pd.Series(
        ["2026-02-28", "2026/02/28", "20260228", "2026-2-3", "2026-02-30", None, "NaT", " 2026-02-28T15:30:00 "],
        index=[9, 2, 7, 4, 1, 8, 0, 3],
        name="dates",
    )
    expected = pd.Series(
        ["2026-02-28", "2026-02-28", "2026-02-28", "2026-02-03", None, None, None, "2026-02-28"],
        index=source.index,
        name="dates",
    )

    pd.testing.assert_series_equal(safe_convert_technical_dates(source), expected)
    pd.testing.assert_series_equal(safe_convert_technical_dates(source), expected)


def test_transient_date_parse_failure_is_not_reused(monkeypatch) -> None:
    import analysis_module.technical_analysis.technical_date_support as support

    real_datetime = support.datetime

    class TransientDateTime:
        attempts = 0

        @classmethod
        def strptime(cls, value, fmt):
            cls.attempts += 1
            if cls.attempts == 1:
                raise MemoryError("temporary parse failure")
            return real_datetime.strptime(value, fmt)

    monkeypatch.setattr(support, "datetime", TransientDateTime)
    support._parse_fixed_technical_date.cache_clear()
    try:
        source = pd.Series(["2026-02-28garbage"])
        assert support.safe_convert_technical_dates(source).tolist() == [None]
        assert support.safe_convert_technical_dates(source).tolist() == ["2026-02-28"]
    finally:
        support._parse_fixed_technical_date.cache_clear()
