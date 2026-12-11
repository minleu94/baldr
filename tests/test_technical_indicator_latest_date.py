"""技術指標最新日期的快速讀取與既有 CSV 語意。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from app_module import technical_indicator_csv_dates
from app_module.technical_indicator_recovery import read_csv_latest_calendar_date
from app_module.update_service import UpdateService


def _legacy_latest(path: Path) -> str | None:
    try:
        dates = pd.read_csv(
            path,
            encoding="utf-8-sig",
            usecols=["日期"],
            on_bad_lines="skip",
            engine="python",
        )
        if dates.empty:
            return None
        parsed = pd.to_datetime(dates["日期"], errors="coerce")
        parsed = parsed[pd.notna(parsed)]
        return None if parsed.empty else parsed.max().strftime("%Y-%m-%d")
    except Exception:
        return None


@pytest.mark.parametrize(
    "body",
    [
        "日期,代號\n2026-02-10,2330\n2026-01-01,2330\n2026-02-10,2330\n",
        "日期,代號\n2026-02-30,2330\n2026-02-10,2330\n",
        "日期,代號\n20261201,2330\n20261202,2330\n",
        '日期,名稱\n"2026-01-02","名稱,附註"\n2026-02-01,其他\n',
        '日期,名稱\n2026-01-02,"跨\n行"\n2026-02-01,其他\n',
        "日期,代號\n2026-01-01,2330\n2026-03-01,2330,多欄\n2026-02-01,2330\n",
        "代號,日期\n2330,2026-01-01\n2330,2026-02-01\n",
        "日期,日期,代號\n2026-01-01,2026-03-01,2330\n",
        "日期,代號\n\n2026-02-01,2330\n",
        "日期,代號\n",
        "",
    ],
)
def test_latest_date_matches_legacy_for_standard_and_unusual_csv(
    tmp_path: Path, body: str
) -> None:
    path = tmp_path / "indicators.csv"
    path.write_text(body, encoding="utf-8-sig")
    expected = _legacy_latest(path)
    service = object.__new__(UpdateService)

    assert service._get_indicator_latest_date(path) == expected


def test_latest_date_uses_fast_path_for_standard_csv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "indicators.csv"
    path.write_text("日期,代號\n2026-02-01,2330\n2026-01-01,2330\n", encoding="utf-8-sig")

    def forbidden(*args, **kwargs):
        raise AssertionError("標準檔案不應呼叫原 CSV 解析器")

    monkeypatch.setattr(pd, "read_csv", forbidden)
    service = object.__new__(UpdateService)
    assert service._get_indicator_latest_date(path) == "2026-02-01"


def test_latest_date_falls_back_for_large_or_unreadable_csv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "indicators.csv"
    path.write_text("日期,代號\n2026-02-01,2330\n", encoding="utf-8-sig")
    monkeypatch.setattr(technical_indicator_csv_dates, "_MAX_FAST_CSV_BYTES", 8)
    calls = []
    original = pd.read_csv

    def recording_read_csv(*args, **kwargs):
        calls.append(kwargs.get("engine"))
        return original(*args, **kwargs)

    monkeypatch.setattr(pd, "read_csv", recording_read_csv)
    service = object.__new__(UpdateService)
    assert service._get_indicator_latest_date(path) == "2026-02-01"
    assert calls == ["python"]

    path.write_bytes(b"\xff\xfe\x00")
    assert service._get_indicator_latest_date(path) is None
    assert service._get_indicator_latest_date(tmp_path / "missing.csv") is None


@pytest.mark.parametrize(
    ("body", "force_spool"),
    [
        ("日期,代號\n2026-12-03,2330\n2026-12-04,2330\n", False),
        ("日期,代號\n20261203,2330\n20261204,2330\n", False),
        ('日期,名稱\n"2026/12/03","跨\n行"\n"2026/12/04",其他\n', True),
    ],
)
def test_publication_dates_reuse_one_file_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str, force_spool: bool,
) -> None:
    path = tmp_path / "indicators.csv"
    path.write_text(body, encoding="utf-8-sig")
    expected = _legacy_latest(path), read_csv_latest_calendar_date(path)
    if force_spool:
        monkeypatch.setattr(technical_indicator_csv_dates, "_MAX_FAST_CSV_BYTES", 8)
    original = Path.open
    opens = []

    def track_open(target, mode="r", *args, **kwargs):
        if target == path:
            opens.append(mode)
        return original(target, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", track_open)
    assert technical_indicator_csv_dates.read_technical_csv_dates(path) == expected
    assert opens == ["rb"]
