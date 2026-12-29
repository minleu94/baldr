from app_module.update_csv_status import _summarize_csv_file, _tail_csv_date_summary


def test_csv_status_counts_records_and_limits_latest_date_to_tail(tmp_path):
    csv_file = tmp_path / "prices.csv"
    csv_file.write_text("日期,證券代號\n2026-01-05,2330\n2026-01-02,2317\n2026-01-03,1101\n", encoding="utf-8")
    assert _tail_csv_date_summary(csv_file, "日期", 2) == {"latest_date": "2026-01-03"}
    assert _summarize_csv_file(csv_file, "日期", 2) == {
        "total_records": 3, "start_date": "2026-01-05", "latest_date": "2026-01-03"
    }


def test_missing_csv_is_read_only_and_remains_unknown(tmp_path):
    csv_file = tmp_path / "missing.csv"
    assert _tail_csv_date_summary(csv_file, "日期") == {"latest_date": None}
    assert _summarize_csv_file(csv_file, "日期") == {"total_records": 0, "start_date": None, "latest_date": None}
    assert not csv_file.exists()
