from scripts.research.audit_revenue_twenty_version_clocks import summarize


def test_counts_versions_without_assuming_one_row_per_month():
    rows = [('2020-01', '2020-02-10', '2020-02-11', 'late'),
            ('2020-01', '2020-02-10', '2020-02-10', 'same'),
            ('2020-02', None, None, None)]
    result = summarize(rows)
    assert result['rows'] == 3 and result['distinct_periods'] == 2
    assert result['counts'] == {'version_recorded_after_announcement_day': 1,
                                'version_recorded_on_announcement_day': 1, 'announcement_missing': 1}
    assert result['sources']['<missing>'] == 1
