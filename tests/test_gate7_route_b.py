"""Route B 時鐘邊界與既有資料唯讀相容性檢查。"""
from datetime import datetime, timedelta
import os
import pytest

from scripts import gate7_route_b as route
from data_module.gate7_shadow_adapter import _split_matches, validate_daily_pit_taxonomy_bundle
from development_module.manual_rule_only_decision import load_read_only_daily_price_window


@pytest.mark.parametrize("offset", [0, 234567, 1000000])
def test_tick_records_real_clock_or_rejects(tmp_path, monkeypatch, offset):
    boundary = datetime(2099, 1, 1, 9, tzinfo=route.TZ)
    actual = boundary + timedelta(microseconds=offset)
    monkeypatch.setattr(route, "wait_until", lambda _: actual)
    path = tmp_path / "receipt.json"
    if offset >= 1000000:
        with pytest.raises(ValueError, match="missed decision"):
            route.decision_tick(boundary, path, {})
        assert not path.exists()
    else:
        assert route.decision_tick(boundary, path, {}) == boundary
        assert route._read(path)["observed_at"] == actual.isoformat()


@pytest.mark.skipif(os.getenv("GATE7_ROUTE_B") != "1", reason="local isolated plan")
def test_planned_clock_read_only(tmp_path):
    root = route.BASE / "clock-20261221"
    config = root / "switch.json"
    now = datetime.fromisoformat("2026-12-19T12:00:00+08:00")
    report = route.inspect(config, now=now)
    assert report["status"] == "ready_for_future_activation" and not report["strict_ready"]
    with pytest.raises(ValueError, match="natural activation"):
        route.inspect(config, now=now, strict=True)
    assert route.inspect(config, now=now + timedelta(days=2))["status"] == "strict_required"
    clock = route.load_clock_manifest(root / "clock/manifest.json", now=now)
    symbols = route._read(root / "metadata/universe_symbols.json")
    window = load_read_only_daily_price_window(route.MARKET, decision_session=clock.activation_trading_day)
    assert window.data_as_of_date == report["previous_trading_day"]
    candidates = route.rank_rule_only_candidates(window, eligible_symbols=tuple(symbols))
    assert len(candidates) == len(symbols)
    print("T-1", window.data_as_of_date, "rankable", len(candidates))


@pytest.mark.skipif(os.getenv("GATE7_ROUTE_B") != "1", reason="local archive")
def test_existing_proof_scope_without_publishing(tmp_path):
    root = route.BASE / "clock-20261221"
    stamp = datetime.fromisoformat("2026-12-18T11:00:00+08:00")
    bundle = route.PUB / "pit_taxonomy_preopen_split_v2/2026-12-18/bundle_manifest.json"
    assert validate_daily_pit_taxonomy_bundle(
        bundle, decision_at=stamp.replace(hour=8, minute=30), now=stamp)["rule_scope_compatible"]
    split = route._read(bundle)
    symbols = route._read(root / "metadata/universe_symbols.json")
    clock = route.load_clock_manifest(root / "clock/manifest.json",
                                      now=datetime.fromisoformat("2026-12-19T12:00:00+08:00"))
    hashes = dict(bundle=route.file_sha256(bundle), witness="test-only")
    receipt = tmp_path / "fixture.json"
    route.put(receipt, dict(clock_manifest_hash=clock.manifest_hash, decision_second=stamp.isoformat(),
                            data_through="fixture", hashes=hashes, symbols_hash=route.payload_hash(symbols),
                            denominator_hash=route.payload_hash(sorted(split["symbols"])),
                            universe_hash=split["universe_hash"]))
    batch = dict(hashes=dict(hashes, decision_receipt=route.file_sha256(receipt)), expected_symbols=symbols,
                 sessions=["fixture", "test-only"])
    args = (batch, {}, clock, dict(decision_receipt=receipt), stamp)
    assert _split_matches(split, *args)
    assert not _split_matches(dict(split, symbols=symbols), *args)
    assert not _split_matches(dict(split, scores_bp=[]), *args)
    print("verified split", len(symbols), len(split["symbols"]))
