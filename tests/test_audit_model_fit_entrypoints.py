from scripts.research.audit_model_fit_entrypoints import inventory


def test_inventory_records_static_calls_and_parse_failures(tmp_path):
    scope = tmp_path / 'research'
    scope.mkdir()
    (scope / 'model.py').write_text('def go(model, x):\n    model.fit(x)\n    fit(x)\n    other(x)\n')
    (scope / 'bad.py').write_text('def broken(\n')
    report = inventory(tmp_path, scopes=('research',))
    assert report['scanned_files'] == 2 and report['call_sites'] == 2
    assert [item['kind'] for item in report['files'][0]['calls']] == ['attribute_fit', 'direct_fit']
    assert report['errors'] == [{'path': 'research/bad.py', 'error': 'SyntaxError'}]
    assert not report['promotion_eligible']
