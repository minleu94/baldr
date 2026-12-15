from datetime import datetime

from ml_module.research_price_versions import reconcile_versions


def test_earliest_equal_version_selected_and_conflict_stays_pending():
    cutoff = datetime.fromisoformat('2026-12-16T00:00:00+00:00')
    def source(price, stamp):
        return {'day': '2024-01-24', 'known_at': cutoff.isoformat(), 'rows': {'a': {'open_raw': price,
                'close_raw': '10', 'observed_at': stamp, 'source_sha256': 'a' * 64}}, 'pending': ['b'],
                'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
    early = source('10', '2026-11-12T00:00:00+00:00')
    later = source('10.0', '2026-12-15T00:00:00+00:00')
    result = reconcile_versions({'early': early, 'later': later}, day='2024-01-24', symbols=['a', 'b'], known_at=cutoff)
    assert result['rows']['a']['observed_at'] == early['rows']['a']['observed_at']
    assert result['rows']['a']['matching_sources'] == ['early', 'later'] and result['pending'] == ['b']
    later['rows']['a']['open_raw'] = '11'
    changed = reconcile_versions({'early': early, 'later': later}, day='2024-01-24', symbols=['a', 'b'], known_at=cutoff)
    assert changed['pending'] == ['a', 'b'] and len(changed['conflicts']['a']) == 2
