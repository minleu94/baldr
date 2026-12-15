from datetime import datetime
import hashlib
import json

import pytest

from scripts.research.read_official_credit_capture import read_row, reconcile_adjacent, reconcile_report_pair


def test_first_observation_cutoff_and_raw_hash(tmp_path):
    fields = ["代號", "名稱"] + ["欄"] * 14
    row = ["2330", "test"] + ["1"] * 14
    doc = {"stat": "OK", "date": "20261118", "tables": [{"fields": fields, "data": [row]}]}
    raw = json.dumps(doc, ensure_ascii=False).encode()
    (tmp_path / "raw.json").write_bytes(raw)
    receipt = {"candidate_only": True, "formal_pit": False, "receipts": [{"venue": "twse", "requested_date": "20261118",
               "observed_at_utc": "2026-12-15T10:00:00+00:00", "file": "raw.json",
               "sha256": hashlib.sha256(raw).hexdigest(), "rows": 1}]}
    receipt_raw = json.dumps(receipt).encode()
    (tmp_path / "capture_receipt.json").write_bytes(receipt_raw)
    kwargs = dict(venue="twse", report_date="20261118", symbol="2330", receipt_sha256=hashlib.sha256(receipt_raw).hexdigest())
    assert read_row(tmp_path, **kwargs, decision_at=datetime.fromisoformat("2026-12-15T09:59:59+00:00")) is None
    item = read_row(tmp_path, **kwargs, decision_at=datetime.fromisoformat("2026-12-15T10:00:00+00:00"))
    assert item["margin_today_raw"] == 1 and item["formal_pit"] is False
    (tmp_path / "raw.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="source hash"):
        read_row(tmp_path, **kwargs, decision_at=datetime.fromisoformat("2026-12-16T00:00:00+00:00"))


def test_adjacent_reports_respect_both_capture_clocks_and_conflicts(tmp_path):
    fields = ['代號', '名稱'] + ['欄'] * 14
    entries = []
    for day, observed, today, previous in [('20261118', '2026-12-15T10:00:00+00:00', 100, 90),
                                           ('20261119', '2026-12-15T11:00:00+00:00', 110, 101)]:
        row = ['2330', 'test'] + ['1'] * 14
        row[6], row[5] = str(today), str(previous)
        row[12], row[11] = '5', '5'
        raw = json.dumps({'stat': 'OK', 'date': day, 'tables': [{'fields': fields, 'data': [row]}]},
                         ensure_ascii=False).encode()
        filename = day + '.json'
        (tmp_path / filename).write_bytes(raw)
        entries.append({'venue': 'twse', 'requested_date': day, 'observed_at_utc': observed,
                        'file': filename, 'sha256': hashlib.sha256(raw).hexdigest(), 'rows': 1})
    raw_receipt = json.dumps({'candidate_only': True, 'formal_pit': False, 'receipts': entries}).encode()
    (tmp_path / 'capture_receipt.json').write_bytes(raw_receipt)
    kwargs = dict(venue='twse', report_date='20261118', next_report_date='20261119', symbol='2330',
                  sessions=['2026-11-18', '2026-11-19'], receipt_sha256=hashlib.sha256(raw_receipt).hexdigest())
    early = reconcile_adjacent(tmp_path, **kwargs, decision_at=datetime.fromisoformat('2026-12-15T10:30:00+00:00'))
    assert early['values']['margin'] == {'status': 'missing_or_not_yet_observed', 'raw_value': None}
    later = reconcile_adjacent(tmp_path, **kwargs, decision_at=datetime.fromisoformat('2026-12-15T11:00:00+00:00'))
    assert later['values']['margin'] == {'status': 'source_conflict', 'raw_value': None}
    assert later['values']['short'] == {'status': 'equal_raw_proxy', 'raw_value': 5}
    batch_kwargs = {k: v for k, v in kwargs.items() if k != 'symbol'}
    batch = reconcile_report_pair(tmp_path, **batch_kwargs, symbols=['2330', 'missing'],
                                  decision_at=datetime.fromisoformat('2026-12-15T11:00:00+00:00'))
    assert batch['2330'] == later['values']
    assert batch['missing']['margin']['status'] == 'missing_or_not_yet_observed'
    evidence = reconcile_report_pair(tmp_path, **batch_kwargs, symbols=['2330', 'missing'], include_evidence=True,
                                     decision_at=datetime.fromisoformat('2026-12-15T11:00:00+00:00'))
    assert evidence['2330']['values'] == later['values']
    assert evidence['2330']['twse_preferred_prior_proxy']['margin_raw'] == 101
    assert evidence['2330']['values']['margin']['raw_value'] is None
    assert evidence['2330']['available_at'] == '2026-12-15T11:00:00+00:00'
    assert [item['source_sha256'] for item in evidence['2330']['sources']] == [entry['sha256'] for entry in entries]
    assert evidence['missing']['available_at'] is None and evidence['missing']['sources'] == [None, None]
    assert evidence['2330']['tier'] == 'C_proxy' and evidence['2330']['formal_pit'] is False
    from ml_module.research_credit_proxy_matrix import credit_proxy_rows
    rows, intervals = credit_proxy_rows(evidence, decision_at=datetime.fromisoformat('2026-12-15T11:00:00+00:00'),
                                        report_date='20261118', next_report_date='20261119')
    assert rows[0].day.isoformat() == '2026-12-15'
    assert [item.tier for item in intervals] == ['D', 'D', 'D', 'D']
    assert intervals[1].reason == 'same_day_evidence_not_day_safe'
    next_rows, next_intervals = credit_proxy_rows(evidence,
                          decision_at=datetime.fromisoformat('2026-12-16T00:00:00+08:00'),
                          report_date='20261118', next_report_date='20261119')
    assert next_rows[0].day.isoformat() == '2026-12-16'
    assert [item.tier for item in next_intervals] == ['D', 'C', 'D', 'D']
    with pytest.raises(ValueError, match='source evidence'):
        credit_proxy_rows(evidence, decision_at=datetime.fromisoformat('2026-12-15T10:30:00+00:00'),
                          report_date='20261118', next_report_date='20261119')
    earlier = reconcile_report_pair(tmp_path, **batch_kwargs, symbols=['2330'],
                                    decision_at=datetime.fromisoformat('2026-12-15T10:30:00+00:00'))
    assert earlier['2330'] == early['values']
    early_evidence = reconcile_report_pair(tmp_path, **batch_kwargs, symbols=['2330'], include_evidence=True,
                                           decision_at=datetime.fromisoformat('2026-12-15T10:30:00+00:00'))
    assert early_evidence['2330']['available_at'] is None and early_evidence['2330']['sources'][1] is None
    assert early_evidence['2330']['twse_preferred_prior_proxy']['margin_raw'] is None
    external = tmp_path / 'external'
    external.mkdir()
    (external / '20261119.json').write_bytes((tmp_path / '20261119.json').read_bytes())
    second_receipt = json.dumps({'candidate_only': True, 'formal_pit': False,
                                 'receipts': [entries[1]]}).encode()
    (external / 'capture_receipt.json').write_bytes(second_receipt)
    external_result = reconcile_report_pair(tmp_path, **batch_kwargs, symbols=['2330'], include_evidence=True,
                      next_folder=external, next_receipt_sha256=hashlib.sha256(second_receipt).hexdigest(),
                      decision_at=datetime.fromisoformat('2026-12-15T11:00:00+00:00'))
    assert external_result['2330'] == evidence['2330']
    with pytest.raises(ValueError, match='invalid symbols'):
        reconcile_report_pair(tmp_path, **batch_kwargs, symbols=['2330'], next_folder=external,
                              decision_at=datetime.fromisoformat('2026-12-15T11:00:00+00:00'))
    with pytest.raises(ValueError, match='adjacent'):
        reconcile_adjacent(tmp_path, **{**kwargs, 'next_report_date': '20261120',
                                       'sessions': ['2026-11-18', '2026-11-19', '2026-11-20']},
                           decision_at=datetime.fromisoformat('2026-12-16T00:00:00+00:00'))
