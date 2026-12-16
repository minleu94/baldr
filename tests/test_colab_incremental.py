"""增量研究的時間隔離、斷點及傳輸邊界。全部使用合成資料。"""
from copy import deepcopy
from datetime import date
import gzip
import json

import pytest

from colab_distribution.incremental_worker import encode, load, run, save, sha
from scripts.research.colab_shards import project, sessions, stamp
from scripts.research.run_colab_incremental import check, previous


def test_cli_selection_keeps_default_and_restricts_isolated_path(monkeypatch):
    from types import SimpleNamespace
    from scripts.research.run_colab_incremental import invoke
    calls = []
    monkeypatch.setattr('subprocess.run', lambda args, **kwargs: calls.append(args) or
                        SimpleNamespace(returncode=0, stdout=b'ok', stderr=b''))
    monkeypatch.delenv('BALDR_COLAB_CLI_RAM_MODULE', raising=False)
    monkeypatch.setenv('BALDR_COLAB_CLI', '/tmp/test-colab')
    assert invoke(['usage']) == 'ok'
    assert calls[-1][-2:] == ['/tmp/test-colab', 'usage']
    monkeypatch.setenv('BALDR_COLAB_CLI_RAM_MODULE', '/dev/shm/baldr-colab-run-0123456789')
    assert invoke(['usage']) == 'ok'
    assert 'PYTHONPATH=/dev/shm/baldr-colab-run-0123456789' in calls[-1]
    monkeypatch.setenv('BALDR_COLAB_CLI_RAM_MODULE', '/tmp/other')
    with pytest.raises(ValueError, match='invalid isolated'):
        invoke(['usage'])


def test_unscheduled_typhoon_closures_are_not_sessions(tmp_path, monkeypatch):
    calendar = tmp_path / 'calendar.json'
    calendar.write_text('{"parsed_rows": []}', encoding='utf8')
    monkeypatch.setattr('scripts.research.colab_shards.CALENDAR', calendar)
    monkeypatch.setattr('scripts.research.colab_shards.PIN', sha(calendar.read_bytes()))
    assert list(sessions(date(2026, 7, 9), date(2026, 7, 13))) == ['2026-07-09', '2026-07-13']
    assert list(sessions(date(2026, 10, 22), date(2026, 10, 27))) == ['2026-10-22', '2026-10-26', '2026-10-27']


def fixture(n):
    items = []
    blobs = {}
    for i in range(n):
        key = sha(str(i).encode())
        items.append([f"2026-12-{i+1:02d}", key])
        blobs[key] = gzip.compress(encode([[f"{j:032x}", 10000, 10000+i*j] for j in range(1, 6)]))
    return dict(policy="test", minimum=3, items=items), blobs


def test_append_and_cross_vm_resume(tmp_path):
    plan, blobs = fixture(8)
    old, _ = fixture(7)
    one, two = tmp_path / "one", tmp_path / "two"
    run(one, old, "put", dict(list(blobs.items())[:-1]))
    first = run(one, old, "train", {})
    check(old, first)
    anchor = deepcopy(first["resume"])
    pending = run(one, plan, "probe", {}, anchor)["missing"]
    assert pending == list(blobs)[-1:]
    run(one, plan, "put", {key: blobs[key] for key in pending})
    second = run(one, plan, "train", {}, anchor)
    assert second["processed_days"] == 1 and second["fit_days"] == 6
    assert [event['status'] for event in second['fit_events']] == ['planned', 'fit_succeeded']
    assert not run(one, plan, "probe", {})["missing"]
    assert run(one, plan, "train", {})["processed_days"] == 0
    pending = run(two, plan, "probe", {}, anchor)["missing"]
    assert pending == list(blobs)[-2:]
    run(two, plan, "put", {key: blobs[key] for key in pending})
    resumed = run(two, plan, "train", {}, anchor)
    assert {k: v for k, v in resumed.items() if k != 'fit_events'} == {
        k: v for k, v in second.items() if k != 'fit_events'}
    assert resumed['fit_events'][0]['attempt'] != second['fit_events'][0]['attempt']
    assert first["resume"] == anchor
    run(tmp_path, plan, "put", blobs)
    full = run(tmp_path, plan, "train", {})
    assert full["resume"] == second["resume"] and full["prediction_hash"] == second["prediction_hash"]
    save(tmp_path / sha(encode(old)), first)
    assert previous(tmp_path, plan) == (7, first)


def test_fit_events_are_validated_and_registered(tmp_path, monkeypatch):
    from ml_module import research_trial_registry
    from ml_module.research_trial_registry import append_records, make_record
    from scripts.research import run_colab_incremental as cli
    plan, blobs = fixture(7)
    run(tmp_path / 'worker', plan, 'put', blobs)
    result = run(tmp_path / 'worker', plan, 'train', {})
    check(plan, result)
    bad = deepcopy(result)
    bad['fit_events'][1]['spec']['minimum'] += 1
    with pytest.raises(ValueError, match='invalid_fit_events'):
        check(plan, bad)
    missing = deepcopy(result)
    missing['fit_events'] = missing['fit_events'][:-2]
    with pytest.raises(ValueError, match='invalid_fit_events'):
        check(plan, missing)
    monkeypatch.setattr(research_trial_registry, '_RESEARCH_ROOT', tmp_path.resolve())
    monkeypatch.setattr(cli, 'REGISTRY', tmp_path / 'master_trial_registry_v2.jsonl')
    planned = make_record(run_id='test', fit_key='planned:incremental-run', spec={'kind': 'test'},
                          evidence={'source': 'synthetic'}, details={'status': 'planned'})
    append_records(cli.REGISTRY, [planned])
    assert cli.register_incremental_fits('test', result, planned) == len(result['fit_events'])
    assert cli.register_incremental_fits('test', result, planned) == 0
    rows = [json.loads(line) for line in cli.REGISTRY.read_text(encoding='utf8').splitlines()]
    assert len(rows) == 1 + len(result['fit_events'])


def test_fit_never_starts_if_remote_plan_cannot_be_saved(tmp_path, monkeypatch):
    from colab_distribution import incremental_worker as worker
    plan, blobs = fixture(6)
    worker.run(tmp_path, plan, 'put', blobs)
    original_persist = worker.persist
    calls = []
    def fail_plan(path, raw):
        if path.name == 'planned.json':
            raise OSError('cannot persist plan')
        return original_persist(path, raw)
    monkeypatch.setattr(worker, 'persist', fail_plan)
    monkeypatch.setattr(worker, 'fit', lambda stats: calls.append(stats))
    with pytest.raises(OSError, match='cannot persist plan'):
        worker.run(tmp_path, plan, 'train', {})
    assert not calls


def test_direct_incremental_fit_requires_matching_single_use_plan(tmp_path):
    from colab_distribution.incremental_worker import fit
    stats = [3, 1, 2, 5, 6]
    with pytest.raises(ValueError, match='plan_required'):
        fit(stats)
    attempt = 'a' * 32
    path = tmp_path / attempt / 'planned.json'
    path.parent.mkdir()
    plan = {'attempt': attempt, 'status': 'planned',
            'spec': {'family': 'incremental_ridge_closed_form', 'stats_sha256': sha(encode(stats))}}
    path.write_bytes(encode(plan))
    with pytest.raises(ValueError, match='plan_mismatch'):
        fit([3, 1, 2, 5, 7], planned_path=path)
    assert not (path.parent / 'claimed.json').exists()
    assert len(fit(stats, planned_path=path)) == 3
    with pytest.raises(FileExistsError):
        fit(stats, planned_path=path)


def test_revision_and_missing_source(tmp_path):
    plan, blobs = fixture(8)
    run(tmp_path, plan, "put", blobs)
    before = run(tmp_path, plan, "train", {})
    plan["items"][-2][1] = sha(b"replacement")
    with pytest.raises(FileNotFoundError):
        run(tmp_path, plan, "train", {})
    run(tmp_path, plan, "put", {plan["items"][-2][1]: list(blobs.values())[0]})
    after = run(tmp_path, plan, "train", {})
    assert after["processed_days"] == 2 and after["run_id"] != before["run_id"]
    # 前一日已結算的標籤會改變今日模型，但前一日當時的模型仍須相同。
    assert after["model"] != before["model"]
    def at_seven(p):
        return run(tmp_path, dict(p, items=p["items"][:7]), "train", {})
    assert at_seven(plan)["model"] == at_seven(fixture(8)[0])["model"]
    # 再修改最後一日，驗證只重算一天，模型不含當日才成熟的標籤。
    plan["items"][-1][1] = sha(b"last")
    run(tmp_path, plan, "put", {plan["items"][-1][1]: list(blobs.values())[1]})
    final = run(tmp_path, plan, "train", {})
    assert final["processed_days"] == 1 and final["model"] == after["model"]
    with pytest.raises(ValueError, match="resume_version"):
        run(tmp_path, plan, "probe", {}, before["resume"])


def test_integrity(tmp_path):
    plan, blobs = fixture(4)
    run(tmp_path, plan, "put", blobs)
    key = next(iter(blobs))
    (tmp_path / "shards" / key).write_bytes(b"bad")
    with pytest.raises(ValueError, match="shard_hash"):
        run(tmp_path, plan, "train", {})
    save(tmp_path / "test", {"one": 1})
    (tmp_path / "test").write_text('{"body":{},"sha256":"bad"}')
    with pytest.raises(ValueError, match="checkpoint_hash"):
        load(tmp_path / "test")


def test_projection_and_late_row(tmp_path):
    day = "2026-12-01"
    cutoff = stamp(day+"T21:20:00+08:00")
    path = tmp_path / "rows"
    row = dict(entity_id="2330", event_date=day, family="daily_prices", private="do_not_export",
               schema_version="ml-pit-observation.v1", available_at=cutoff.isoformat(),
               source_available_at=cutoff.isoformat(), quality_blocked_mask=[], staleness_mask=[],
               values=[dict(scale=2, unit="TWD/share", feature_id="daily_prices."+k, value_int=123)
                       for k in ("開盤價", "收盤價")])
    def make():
        data = gzip.compress(encode(row))
        path.write_bytes(data)
        return project(day, (path, sha(data), 1, cutoff), b"secret")[0]
    alias, o, c = json.loads(gzip.decompress(make()))[0]
    assert len(alias) == 32 and alias != "2330" and o == c == 123
    row["available_at"] = day+"T21:20:01+08:00"
    with pytest.raises(ValueError, match="inconsistent"):
        make()


def test_no_calendar_guessing(monkeypatch, tmp_path):
    calendar = tmp_path / "calendar"
    calendar.write_bytes(encode(dict(parsed_rows=[dict(Date="2026-12-25", Name="放假", Description="")])))
    monkeypatch.setattr("scripts.research.colab_shards.CALENDAR", calendar)
    monkeypatch.setattr("scripts.research.colab_shards.PIN", sha(calendar.read_bytes()))
    assert list(sessions(date(2026, 12, 24), date(2026, 12, 27))) == ["2026-12-24"]
    with pytest.raises(ValueError, match="calendar"):
        list(sessions(date(2026, 12, 24), date(2027, 1, 2)))


def test_interrupted_put_and_skip(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from scripts.research import run_colab_incremental as cli
    plan, blobs = fixture(7)
    run(tmp_path, plan, "put", dict(list(blobs.items())[:4]))
    def call(p, op, payload, resume):
        return run(tmp_path, p, op, payload, resume), 1
    monkeypatch.setattr(cli, "project", lambda key, secret: (blobs[key], 5, 0))
    result, totals = cli.sync(plan, {k: (k,) for k in blobs}, b"x", call)
    assert totals["shards"] == 3 and result["processed_days"] == 7
    monkeypatch.setattr(cli, "inventory", lambda *args: (plan, blobs))
    monkeypatch.setattr(cli, "usage", lambda: pytest.fail("unexpected network call"))
    args = SimpleNamespace(start="a", end="b", state=tmp_path, minimum=3, verify_resume=False, audit_manifest=False,
                           run=True, authorized_prices=False)
    with pytest.raises(ValueError, match="authorization"):
        cli.execute(args, b"x")
    save(tmp_path / "receipts" / result["plan_sha256"], result)
    cli.execute(args, b"x")
