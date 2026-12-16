"""V27 研究臂的交易日、缺值、來源與模型隔離測試。"""
import hashlib
import json
import sqlite3
from datetime import timedelta
from decimal import Decimal

import numpy as np
import pytest

from scripts.research.v27_observed import NAMES, VERSIONS, clock, factors, partial_factors, read_day, observed_arm

DAY = "2026-12-14"
STAMP = "2026-12-11T13:00:00+00:00"


def sample():
    return [({"quality": "degraded", "source_version": "twse-official-T86",
              "first_observed_at": STAMP, "available_at": STAMP,
              "foreign_investor_net": int(i >= 15), "investment_trust_net": -1},
             {"close": 10, "amount": 100}, clock(STAMP)) for i in range(20)]


def test_training_formula():
    assert factors(sample(), DAY) == [Decimal(".1"), Decimal(".025"), 5,
                                      Decimal("-.1"), Decimal("-.1"), 0]


def test_partial_window_keeps_only_five_day_features_when_old_row_missing():
    rows = sample()
    rows[0] = (None, None, clock(STAMP))
    values, reasons = partial_factors(rows, DAY)
    assert values == {NAMES[0]: Decimal(".1"), NAMES[3]: Decimal("-.1")}
    assert set(reasons) == {NAMES[1], NAMES[2], NAMES[4], NAMES[5]}
    rows[-1] = (None, None, clock(STAMP))
    assert partial_factors(rows, DAY)[0] == {}


@pytest.mark.parametrize("field,value", [
    ("available_at", "2026-12-11T21:00:01+08:00"), ("available_date", "2026-12-15"),
    ("first_observed_at", "2026-12-11T13:00:00"), ("source_version", "tpex-official-3itrade"),
    ("foreign_investor_net", None), ("quality", "rejected")])
def test_fail_closed(field, value):
    rows = sample()
    rows[0][0][field] = value
    with pytest.raises(ValueError):
        factors(rows, DAY)


def test_date_only_same_decision_day_excludes_only_affected_windows():
    rows = sample()
    rows[0][0]['available_date'] = DAY
    with pytest.raises(ValueError, match='invalid_availability'):
        factors(rows, DAY)
    values, reasons = partial_factors(rows, DAY)
    assert set(values) == {NAMES[0], NAMES[3]}
    assert set(reasons) == {NAMES[1], NAMES[2], NAMES[4], NAMES[5]}
    rows[0][0]['available_date'] = '2026-12-13'
    assert len(factors(rows, DAY)) == 6


def test_invalid_date_only_value_fails_closed():
    rows = sample()
    rows[0][0]['available_date'] = 'not-a-date'
    with pytest.raises(ValueError):
        factors(rows, DAY)


def test_receipt_cutoff_and_corruption():
    day = STAMP[:10]
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE phase3c_source_observations(source, decision_date, observed_at,
        observation_hash, row_count, source_versions, diagnostic_json, canonical_payload_json)""")
    raw = json.dumps(dict(schema_version="phase3c-canonical-observation.v1", observation_at=STAMP,
                          rows=[dict(stock_code="2330", decision_date=day)]))
    digest = "sha256:" + hashlib.sha256(raw.encode()).hexdigest()
    diag = dict(status="RECONCILED", conflict_key_count=0, decision_date=day, observation_hash=digest)
    conn.execute("INSERT INTO phase3c_source_observations VALUES(?,?,?,?,?,?,?,?)",
                 ("institutional", day, STAMP, digest, 1, json.dumps(sorted(VERSIONS)), json.dumps(diag), raw))
    assert read_day(conn, day, clock(STAMP), {"2330"})[1]["hash"] == digest
    with pytest.raises(ValueError, match="missing_or_late"):
        read_day(conn, day, clock(STAMP) - timedelta(seconds=1), {"2330"})
    conn.execute("UPDATE phase3c_source_observations SET canonical_payload_json='{}'")
    with pytest.raises(ValueError, match="unverified"):
        read_day(conn, day, clock(STAMP), {"2330"})
    conn.close()


def test_shadow_isolated(monkeypatch, tmp_path):
    db = tmp_path / "candidate.db"
    sqlite3.connect(db).close()
    monkeypatch.setenv("PHASE3C_CANDIDATE_DB_PATH", str(db))
    sessions = [(clock(STAMP).date() - timedelta(days=i)).isoformat() for i in range(19, -1, -1)]
    rows = dict(zip(sessions, sample()))
    def reader(conn, day, cutoff, symbols):
        return {"a": rows[day][0]}, {"observed_at": STAMP}
    monkeypatch.setattr("scripts.research.v27_observed.read_day", reader)
    class Model:
        def predict(self, matrix):
            raise AssertionError("合格少於五檔時不可呼叫模型")
    base = np.full((2, len(NAMES)), np.nan)
    audit = observed_arm(DAY, dict(decision_date=DAY, materialized_at_utc=DAY+"T10:00:00Z"),
                         ["a", "b"], sessions+[DAY], {d: {"a": rows[d][1]} for d in rows},
                         NAMES, base, lambda col: col, Model())
    assert audit["status"] == "blocked" and audit["qualified"] == 1
    assert audit["reason"] == "insufficient_eligible_universe"
    assert np.isnan(base).all() and not audit["promotion_eligible"]


def test_ineligible_symbols_are_removed_before_ranking_and_prediction(monkeypatch, tmp_path):
    db = tmp_path / 'candidate.db'
    sqlite3.connect(db).close()
    monkeypatch.setenv('PHASE3C_CANDIDATE_DB_PATH', str(db))
    sessions = [(clock(STAMP).date() - timedelta(days=i)).isoformat() for i in range(19, -1, -1)]
    rows = dict(zip(sessions, sample()))
    valid = ['a', 'b', 'c', 'd', 'e']
    def reader(conn, day, cutoff, symbols):
        return {symbol: rows[day][0] for symbol in valid}, {'observed_at': STAMP}
    monkeypatch.setattr('scripts.research.v27_observed.read_day', reader)
    class Model:
        def predict(self, matrix):
            assert matrix.shape == (5, len(NAMES))
            assert np.isfinite(matrix).all()
            return np.arange(5)
    base = np.full((6, len(NAMES)), np.nan)
    prices = {day: {symbol: rows[day][1] for symbol in valid} for day in rows}
    audit = observed_arm(DAY, dict(decision_date=DAY, materialized_at_utc=DAY+'T10:00:00Z'),
                         valid + ['z'], sessions + [DAY], prices, NAMES, base, lambda col: col, Model())
    assert audit['status'] == 'scored' and audit['qualified'] == 5
    assert set(audit['top5']) == set(valid) and 'z' in audit['excluded']
    assert np.isnan(base).all()


def test_observed_arm_maps_factors_by_name_into_stage2_column_order(monkeypatch, tmp_path):
    db = tmp_path / 'candidate.db'
    sqlite3.connect(db).close()
    monkeypatch.setenv('PHASE3C_CANDIDATE_DB_PATH', str(db))
    sessions = [(clock(STAMP).date() - timedelta(days=i)).isoformat() for i in range(19, -1, -1)]
    rows = dict(zip(sessions, sample()))
    symbols = ['a', 'b', 'c', 'd', 'e']
    def reader(conn, day, cutoff, selected):
        return {symbol: rows[day][0] for symbol in symbols}, {'observed_at': STAMP}
    monkeypatch.setattr('scripts.research.v27_observed.read_day', reader)
    # 固定 Stage 2 的 5/20 欄先於兩個 streak，與 NAMES 的排列不同。
    names = [NAMES[0], NAMES[1], NAMES[3], NAMES[4], NAMES[2], NAMES[5]]
    class Model:
        def predict(self, matrix):
            np.testing.assert_allclose(matrix, np.tile([.1, .025, -.1, -.1, 5, 0], (5, 1)))
            return np.arange(5)
    prices = {day: {symbol: rows[day][1] for symbol in symbols} for day in rows}
    audit = observed_arm(DAY, dict(decision_date=DAY, materialized_at_utc=DAY+'T10:00:00Z'),
                         symbols, sessions + [DAY], prices, names,
                         np.full((5, len(names)), np.nan), lambda column: column, Model())
    assert audit['status'] == 'scored'


def test_eligible_reranking_preserves_market_values_and_ties():
    from scripts.research.v27_observed import _rerank_eligible
    from scipy.stats import rankdata
    def rank(values):
        return 2 * (rankdata(values, method='average') - 1) / (len(values) - 1) - 1
    matrix = np.array([[-1., 7.], [0., 7.], [0., 7.]])
    result = _rerank_eligible(matrix, ['price', 'market_return_20'], rank)
    np.testing.assert_allclose(result[:, 0], [-1., .5, .5])
    np.testing.assert_allclose(result[:, 1], [7., 7., 7.])
    np.testing.assert_allclose(matrix[:, 0], [-1., 0., 0.])


def test_credit_formula_and_wrong_market():
    from scripts.research.v27_observed import credit_factors
    series = sample()
    assert credit_factors(series, 2000, 1000) is None
    for row, _, _ in series:
        row["source_version"] = "tpex-official-3itrade"
    assert credit_factors(series, 0, 1000) is None
    assert credit_factors(series, 2000, 1000) == (Decimal("0.5"), Decimal("4.925"))


def test_credit_diagnostic_scores_only_complete_credit_universe(monkeypatch):
    from scripts.research import v27_observed as module
    names = list(NAMES) + list(module.CREDIT)
    symbols = ['a', 'b', 'c', 'd', 'e', 'z']
    found = {'old': {s: 100 for s in symbols[:-1]}, 'new': {s: 90 for s in symbols[:-1]}}
    monkeypatch.setattr(module, 'credit_endpoints', lambda *args: (found, {}))
    monkeypatch.setattr(module, 'credit_factors', lambda series, old, new: (Decimal('0.1'), Decimal('0.2')) if old else None)
    class Model:
        def predict(self, matrix):
            assert matrix.shape == (5, len(names))
            return np.arange(5)
    audit = {'excluded': {}}
    module.credit_diagnostic(audit, ['old', 'new'], clock(STAMP), symbols, {s: [] for s in symbols},
                             np.zeros((6, len(names))), names, lambda col: col, Model())
    assert audit['credit_qualified'] == 5
    assert set(audit['credit_top5']) == set(symbols[:-1])


def test_credit_source_date_and_hash(tmp_path):
    from scripts.research.v27_observed import credit_endpoints
    day = STAMP[:10]
    raw = tmp_path / "raw" / day / "input.json"
    raw.parent.mkdir(parents=True)
    raw.write_text(json.dumps([dict(Date="1151211", SecuritiesCompanyCode="1234",
                                    MarginPurchaseBalance="17")]))
    source = dict(verified_source_date=day, source_key="tpex_11387_margin_balance",
                  native_unit="lots", kind="credit_balance", observed_at=STAMP,
                  raw_file=raw.relative_to(tmp_path).as_posix(), row_count=1,
                  raw_sha256=hashlib.sha256(raw.read_bytes()).hexdigest())
    daily = tmp_path / "daily" / "credit_sbl_snapshot_20261211.json"
    daily.parent.mkdir()
    daily.write_text(json.dumps(dict(snapshot_date=day, generated_at=STAMP, sources=[source])))
    entry = dict(track="credit_sbl", prev_entry_sha256="", snapshot_date=day,
                 daily_sha256=hashlib.sha256(daily.read_bytes()).hexdigest())
    (tmp_path / "manifest.jsonl").write_text(json.dumps(entry))
    ends = ["2026-11-13", day]
    assert credit_endpoints(tmp_path, ends, clock(STAMP))[0] == {day: {"1234": 17000}}
    assert not credit_endpoints(tmp_path, ends, clock(STAMP) - timedelta(seconds=1))[0]
    raw.write_text("[]")
    with pytest.raises(ValueError, match="credit_raw_hash"):
        credit_endpoints(tmp_path, ends, clock(STAMP))
