from datetime import date, datetime

from ml_module.research_issuer_identity import IssuerEpisode, qualify_identity
from ml_module.research_dynamic_universe import candidate_from_episodes


def test_ticker_reuse_and_overlapping_episodes():
    first = IssuerEpisode("1234", date(2010, 1, 1), date(2015, 1, 1), "source1",
                          available_at=datetime.fromisoformat("2009-12-31T12:00:00+08:00"))
    second = IssuerEpisode("1234", date(2020, 1, 1), None, "source2",
                           available_at=datetime.fromisoformat("2019-12-31T12:00:00+08:00"))
    assert qualify_identity("1234", date(2014, 1, 1), [first, second]) == first
    assert qualify_identity("1234", date(2015, 1, 1), [first, second]) is None
    assert qualify_identity("1234", date(2018, 1, 1), [first, second]) is None
    assert qualify_identity("1234", date(2021, 1, 1), [first, second]) == second
    assert qualify_identity("1234", date(2021, 1, 1), [second, second]) is None
    assert candidate_from_episodes("1234", date(2018, 1, 1), [first, second], ()) is None
    assert candidate_from_episodes("1234", date(2021, 1, 1), [first, second], ()).listing_date == second.listing


def test_future_roster_requires_explicit_retrospective_mode():
    decision = date(2026, 11, 6)
    episode = IssuerEpisode("2330", date(1994, 9, 5), None, "source",
                            coverage_through=date(2026, 11, 9),
                            available_at=datetime.fromisoformat("2026-11-09T04:22:00+08:00"))
    assert qualify_identity("2330", decision, [episode]) is None
    assert qualify_identity("2330", decision, [episode], allow_retrospective=True) == episode
    assert qualify_identity("2330", date(2026, 11, 9), [episode]) is None
    before = datetime.fromisoformat("2026-11-09T04:21:00+08:00")
    after = datetime.fromisoformat("2026-11-09T04:23:00+08:00")
    assert qualify_identity("2330", date(2026, 11, 9), [episode], decision_at=before) is None
    assert qualify_identity("2330", date(2026, 11, 9), [episode], decision_at=after) == episode
