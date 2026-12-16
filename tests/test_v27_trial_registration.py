import gzip
import hashlib
import json
from pathlib import Path
from decimal import Decimal

import pytest

import ml_module.research_trial_registry as registry_module
from scripts.research.v27_trial_registration import PROFILES, plan, register_completed, register_planned

ROOT = Path(__file__).resolve().parents[1]


def inputs(worker):
    from scripts.research.v27_warmup_source import transform as warm_tree
    stage2 = (ROOT / 'output/tasks/ml-arena-stage2-20261123/src/stage2_features.py').read_bytes()
    result = {"worker.py": (ROOT / "colab_distribution" / worker).read_bytes(),
              "input_license_manifest.json": b"manifest", "stage2_features.py": warm_tree(stage2),
              "research_causal_price_features.py": (ROOT / 'ml_module/research_causal_price_features.py').read_bytes(),
              "causal_adjusted_prices.py": (ROOT / 'colab_distribution/causal_adjusted_prices.py').read_bytes(),
              "v27_fit_guard.py": (ROOT / "colab_distribution/v27_fit_guard.py").read_bytes()}
    if worker == 'v27_horizons.py':
        from scripts.research.v27_horizon_source import transform
        result['legacy.py'] = transform((ROOT / 'output/tasks/horizon-h180-h360-study-20261207/src/horizon_study_worker.py').read_bytes())
    return result


def test_plan_counts_are_not_actual_fit_counts():
    trees = plan(inputs("v27_tree_worker.py"), report_only=False)
    horizons = plan(inputs("v27_horizons.py"), report_only=True)
    assert len(trees) == 40
    # 所有理論組合均先登錄，無成熟窗口的組合不代表真的執行。
    assert len(horizons) == 112
    with pytest.raises(ValueError, match='unsupported fit guard'):
        plan({**inputs('v27_tree_worker.py'), 'v27_fit_guard.py': b'changed'}, report_only=False)
    with pytest.raises(ValueError, match="unsupported worker"):
        plan(inputs("v27_tree_worker.py"), report_only=True)
    with pytest.raises(ValueError, match="unsupported horizon source"):
        plan({**inputs("v27_horizons.py"), 'legacy.py': b'wrong'}, report_only=True)


def test_warmup_horizon_plan_preserves_distinct_source_provenance():
    from scripts.research.v27_horizon_source import transform
    historical = (ROOT / 'output/tasks/horizon-h180-h360-study-20261207/src/horizon_study_worker.py').read_bytes()
    ordinary = inputs('v27_horizons.py')
    warmed = {**ordinary, 'legacy.py': transform(historical, warmup=True)}
    first = plan(ordinary, report_only=True)
    second = plan(warmed, report_only=True)
    assert len(first) == len(second) == 112
    assert first['2022-H20:hgb']['source_hashes']['legacy.py'] != second['2022-H20:hgb']['source_hashes']['legacy.py']


def test_runner_selects_warmup_horizon_source_without_launch(monkeypatch, capsys):
    import sys
    import scripts.research.run_v27_trees as runner
    from scripts.research.v27_trial_registration import HORIZON_WARMUP

    monkeypatch.setattr(runner, 'inputs', lambda: {'worker.py': b'base', 'stage2_features.py': b'base'})
    monkeypatch.setattr(sys, 'argv', ['runner', '--horizons', '--warmup', '--max-cu', '1', '--run-id', 'dry-run'])
    runner.main()
    assert HORIZON_WARMUP in capsys.readouterr().out


@pytest.mark.parametrize('extra', [[], ['--horizons'], ['--adjusted']])
def test_private_runner_rejects_unwarmed_before_reading_or_starting(monkeypatch, extra):
    import sys
    import scripts.research.run_v27_trees as runner

    def unexpected_inputs():
        pytest.fail('unwarmed private run must fail before source reads or runtime allocation')

    monkeypatch.setattr(runner, 'inputs', unexpected_inputs)
    monkeypatch.setattr(sys, 'argv', ['runner', '--private-v27', '--max-cu', '1',
                                     '--run-id', 'unwarmed-test', *extra])
    with pytest.raises(ValueError, match='p0_legacy_unwarmed_execution_blocked'):
        runner.main()


@pytest.mark.parametrize('report_only', [False, True])
def test_direct_trial_rejects_unwarmed_before_budget_or_runtime(monkeypatch, tmp_path, report_only):
    import scripts.research.run_v27_trees as runner

    monkeypatch.setattr(runner, 'usage', lambda: pytest.fail('must reject before querying Colab'))
    files = inputs('v27_horizons.py' if report_only else 'v27_tree_worker.py')
    if not report_only:
        files['stage2_features.py'] = b'unwarmed source'
    with pytest.raises(ValueError, match='p0_unwarmed_'):
        runner.trial(tmp_path, files, Decimal(1), report_only=report_only)


def test_direct_trial_accepts_only_pinned_warmup_source_content():
    import scripts.research.run_v27_trees as runner
    from scripts.research.v27_horizon_source import transform

    tree = inputs('v27_tree_worker.py')
    runner._require_warmup_sources(tree, report_only=False)
    for name in ('stage2_features.py', 'research_causal_price_features.py', 'causal_adjusted_prices.py'):
        with pytest.raises(ValueError, match='p0_unwarmed_tree_source_blocked'):
            runner._require_warmup_sources({**tree, name: tree[name] + b'\n'}, report_only=False)
    horizon = inputs('v27_horizons.py')
    original = (ROOT / 'output/tasks/horizon-h180-h360-study-20261207/src/horizon_study_worker.py').read_bytes()
    horizon['legacy.py'] = transform(original, warmup=True)
    runner._require_warmup_sources(horizon, report_only=True)
    with pytest.raises(ValueError, match='p0_unwarmed_horizon_source_blocked'):
        runner._require_warmup_sources({**horizon, 'legacy.py': horizon['legacy.py'] + b'\n'}, report_only=True)


def test_planned_and_observed_completion_are_distinct_and_replay_safe(tmp_path, monkeypatch):
    monkeypatch.setattr(registry_module, "_RESEARCH_ROOT", tmp_path)
    path = tmp_path / "master_trial_registry_v2.jsonl"
    planned = plan(inputs("v27_tree_worker.py"), report_only=False)
    doc = {"candidate_only": True, "formal_pit": False, "promotion_eligible": False, "profiles": PROFILES,
           "folds": {"2022": {"train_rows": 10, "latest_train_exit": "2021-12-30",
                              "first": "2022-01-03", "fits": {"hgb_price": {}}}}}
    raw = gzip.compress(json.dumps(doc).encode())
    digest = hashlib.sha256(raw).hexdigest()
    with pytest.raises(ValueError, match='required plan missing'):
        register_completed(path, 'run', planned, raw, digest, report_only=False)
    assert register_planned(path, "run", planned) == 40
    assert register_planned(path, "run", planned) == 0
    altered = {**planned, '2022:hgb_price': {**planned['2022:hgb_price'], 'horizon': 5}}
    with pytest.raises(ValueError, match='required plan differs'):
        register_completed(path, 'run', altered, raw, digest, report_only=False)
    assert register_completed(path, "run", planned, raw, digest, report_only=False) == 1
    assert register_completed(path, "run", planned, raw, digest, report_only=False) == 0
    lines = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    assert sum(x["details"]["status"] == "completed" for x in lines) == 1
    assert sum(x["details"]["status"] == "planned_not_proof_of_fit" for x in lines) == 40
    with pytest.raises(ValueError, match="hash mismatch"):
        register_completed(path, "run", planned, raw, "0" * 64, report_only=False)


def test_completion_rejects_future_training_and_unknown_fit(tmp_path, monkeypatch):
    monkeypatch.setattr(registry_module, "_RESEARCH_ROOT", tmp_path)
    path = tmp_path / "master_trial_registry_v2.jsonl"
    planned = plan(inputs("v27_horizons.py"), report_only=True)
    doc = {"candidate_only": True, "formal_pit": False, "promotion_eligible": False, "profiles": PROFILES,
           "fits": [["2022-H20", "hgb", 10, "2022-01-03", "2022-01-03"]]}
    raw = gzip.compress(json.dumps(doc).encode())
    with pytest.raises(ValueError, match="overlapping"):
        register_completed(path, "run", planned, raw, hashlib.sha256(raw).hexdigest(), report_only=True)


def test_runner_registers_before_launch_and_only_marks_reported_fits(tmp_path, monkeypatch):
    import scripts.research.run_v27_trees as runner

    task_root = tmp_path / "output" / "tasks"
    registry_dir = task_root / "p0-ml-research-20261215"
    registry_dir.mkdir(parents=True)
    registry = registry_dir / "master_trial_registry_v2.jsonl"
    out = tmp_path / "result"
    out.mkdir()
    monkeypatch.setattr(registry_module, "_RESEARCH_ROOT", task_root)
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner.time, "sleep", lambda _: None)
    doc = {"candidate_only": True, "formal_pit": False, "promotion_eligible": False, "profiles": PROFILES,
           "folds": {"2022": {"train_rows": 10, "latest_train_exit": "2021-12-30",
                              "first": "2022-01-03", "fits": {"hgb_price": {}}}}}
    report = gzip.compress(json.dumps(doc).encode())
    output = {"report.json.gz": report, **{f"{m}_{p}.joblib": b"test-model" for m in ("hgb", "lgbm")
                                          for p in ("combined", "full")}}
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in output.items()}
    states = iter([(Decimal(10), Decimal(0), 0), (Decimal(10), Decimal(0), 1),
                   (Decimal(10), Decimal(0), 0)])
    monkeypatch.setattr(runner, "usage", lambda: next(states))

    def invoke(args, source=None, timeout=60):
        if args[0] == "new":
            assert len(registry.read_text(encoding="utf8").splitlines()) == 40
            return ""
        if args[0] == "stop":
            return ""
        text = source.decode()
        if "training_proc_v27.poll()" in text:
            payload = {"rc": 0, "tail": ""}
        elif "files={p.name" in text:
            payload = {"files": hashes}
        elif "P=pathlib.Path" in text:
            payload = {"lgbm": "test", "sklearn": "test"}
        else:
            import ast
            import base64
            match = next(line for line in text.splitlines() if line.startswith('plan_b64='))
            proof = json.loads(base64.b64decode(ast.literal_eval(match.split('=', 1)[1])))
            assert proof['plan_status'] == 'registered_not_proof_of_fit'
            assert len(proof['fit_keys']) == 40
            assert proof['worker_sha256'] == hashlib.sha256(inputs('v27_tree_worker.py')['worker.py']).hexdigest()
            assert proof['session'] == args[args.index('--session') + 1]
            payload = {"pid": 123}
        return "BALDR=" + json.dumps(payload)

    monkeypatch.setattr(runner, "invoke", invoke)
    monkeypatch.setattr(runner, "transfer", lambda session, name, payload=None: output[name.split("/")[-1]])
    runner.trial(out, inputs("v27_tree_worker.py"), Decimal(1))
    records = [json.loads(line) for line in registry.read_text(encoding="utf8").splitlines()]
    assert len(records) == 41
    assert sum(row["details"]["status"] == "completed" for row in records) == 1


def test_runner_does_not_launch_when_registration_fails(tmp_path, monkeypatch):
    import scripts.research.run_v27_trees as runner
    import scripts.research.v27_trial_registration as registration

    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "usage", lambda: (Decimal(10), Decimal(0), 0))
    monkeypatch.setattr(registration, "register_planned", lambda *args: (_ for _ in ()).throw(ValueError("registry error")))
    calls = []
    monkeypatch.setattr(runner, "invoke", lambda args, **kw: calls.append(args[0]))
    with pytest.raises(ValueError, match="registry error"):
        runner.trial(tmp_path, inputs("v27_tree_worker.py"), Decimal(1))
    assert "new" not in calls and "stop" not in calls
    monkeypatch.setattr(registration, "register_planned", lambda *args: 0)
    with pytest.raises(ValueError, match="already registered"):
        runner.trial(tmp_path, inputs("v27_tree_worker.py"), Decimal(1))
    assert "new" not in calls and "stop" not in calls


def test_transfer_error_exposes_only_safe_categories(monkeypatch):
    import scripts.research.run_v27_trees as runner
    from types import SimpleNamespace

    monkeypatch.delenv('BALDR_COLAB_CLI_RAM_MODULE', raising=False)
    monkeypatch.setattr(runner.subprocess, 'run', lambda *args, **kwargs: SimpleNamespace(
        returncode=1, stdout=b'', stderr=b'SSLError RECORD_LAYER_FAILURE secret-token-123'))
    with pytest.raises(RuntimeError) as exc:
        runner.transfer('baldr-test', 'synthetic', b'fixture')
    assert 'categories=tls' in str(exc.value)
    assert 'secret-token-123' not in str(exc.value)


def test_verify_planned_rejects_missing_or_changed_plan(tmp_path, monkeypatch):
    from ml_module import research_trial_registry
    from scripts.research.v27_trial_registration import register_planned, verify_planned
    monkeypatch.setattr(research_trial_registry, '_RESEARCH_ROOT', tmp_path.resolve())
    registry = tmp_path / 'master_trial_registry_v2.jsonl'
    planned = {'fold:model': {'model': 'synthetic'}}
    with pytest.raises(ValueError, match='required plan missing'):
        verify_planned(registry, 'run', planned)
    register_planned(registry, 'run', planned)
    verify_planned(registry, 'run', planned)
    with pytest.raises(ValueError, match='required plan differs'):
        verify_planned(registry, 'run', {'fold:model': {'model': 'changed'}})

