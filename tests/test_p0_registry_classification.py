import pytest

from scripts.research.build_p0_registry_classification import INCREMENTAL_RUN, classify, incremental_bindings


def record(run, key, spec, status='planned'):
    return {'run_id': run, 'fit_key': key, 'spec': spec, 'details': {'status': status},
            'canonical_spec_hash': 'a' * 64}


def test_parent_hash_binding_and_market_input_claim_are_distinct():
    hashes = {'source.py': 'a' * 64}
    parent = record('s', 'planned:synthetic-smoke',
                    {'family': 'nested-synthetic-smoke', 'synthetic_only': True, 'source_hashes': hashes})
    bound = record('s-h20', 'outer:planned:x', {'input_hashes': hashes})
    wrong = record('s-h20', 'outer:planned:y', {'input_hashes': {'source.py': 'b' * 64}})
    market = record('m', 'planned:x', {'source_hashes': {'manifest': 'c' * 64}})
    output, counts = classify([parent, bound, wrong, market], [], {'manifest': 'c' * 64})
    assert counts == {'synthetic_declared': 2, 'unclassified': 1, 'market_source_declared': 1}
    assert output[1]['basis'] == 'parent_plan_and_matching_source_hashes'
    assert output[2]['category'] == 'unclassified'


def test_conflicting_source_claims_are_rejected():
    row = record('m', 'fit', {'synthetic_only': True, 'source_hashes': {'manifest': 'c' * 64}})
    with pytest.raises(ValueError, match='conflicting'):
        classify([row], [], {'manifest': 'c' * 64})


def test_incremental_binding_requires_paired_events_and_receipt():
    import json
    plan = record(INCREMENTAL_RUN, 'planned:incremental-run',
                  {'plan_sha256': 'p', 'minimum': 10, 'policy': 'policy'})
    rows = [plan]
    for index in range(6):
        for kind in ('planned', 'fit_succeeded'):
            rows.append(record(INCREMENTAL_RUN, f'{kind}:{index}', {'policy': 'policy', 'index': index}, kind))
    log = '\n'.join([json.dumps({'plan': 'p', 'minimum': 10}), f'session={INCREMENTAL_RUN}',
                     json.dumps({'reported_fit_events': 10}), json.dumps({'reported_fit_events': 2}),
                     json.dumps({'reported_fit_events': 0}), json.dumps({'active_after': 0})])
    summary = {'results': [{'status': 'pass', 'process_tree_closed': True, 'active_processes_before_close': 0,
                            'command': ['--authorized-prices', '--verify-increment']}]}
    keys = incremental_bindings(rows, log, summary)
    assert len(keys) == 13
    classified, _ = classify(rows, [], {'manifest': 'unused'}, keys)
    assert {row['category'] for row in classified} == {'incremental_price_source_claim'}
    rows[-1]['spec']['index'] = 100
    with pytest.raises(ValueError, match='pairs'):
        incremental_bindings(rows, log, summary)
