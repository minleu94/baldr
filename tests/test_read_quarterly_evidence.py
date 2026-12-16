from datetime import date
import hashlib
import pytest

from scripts.research import read_quarterly_evidence as module


def test_next_day_availability_and_basis(tmp_path, monkeypatch):
    path = tmp_path / "index.csv"
    path.write_text("stock_code,official_latest_pdf_upload_taipei,normalized_value,primary_pdf_sha256,listing_sha256,period,statement_type,item_code,cum_vs_single,is_restated\n"
                    "1110,2024-08-13T15:02:20+08:00,100,pdf,listing,2024-Q2,income,1000,single_quarter,false\n", encoding="utf8")
    monkeypatch.setattr(module, "PIN", hashlib.sha256(path.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match='observation clock'):
        module.read_asof(path, date(2024, 8, 14), "1110")
    assert module.read_asof(path, date(2024, 8, 13), "1110", retrospective_assumption=True) == []
    row = module.read_asof(path, date(2024, 8, 14), "1110", retrospective_assumption=True)[0]
    assert row["value"] == "100" and row["basis"] == "single_quarter"
    assert row['actual_observed_at'] is None and row['training_eligible'] is False
    assert row['availability_basis'] == 'assumed_upload_next_day_not_observed_custody'
    batch = module.read_asof_many(path, date(2024, 8, 14), ["1110", "2222"], retrospective_assumption=True)
    assert batch == {"1110": [row], "2222": []}
    with pytest.raises(ValueError, match="symbol"):
        module.read_asof_many(path, date(2024, 8, 14), ["1110", "1110"], retrospective_assumption=True)


def test_bad_visible_row_isolates_only_its_symbol_and_future_row_is_ignored(tmp_path, monkeypatch):
    path = tmp_path / 'index.csv'
    header = 'stock_code,official_latest_pdf_upload_taipei,normalized_value,primary_pdf_sha256,listing_sha256,period,statement_type,item_code,cum_vs_single,is_restated\n'
    good = '{},2024-08-13T15:02:20+08:00,100,pdf,listing,2024-Q2,income,1000,single_quarter,false\n'
    path.write_text(header + good.format('1110') + good.format('2222')
                    + '2222,2024-08-13T15:02:20+08:00,bad,pdf,listing,2024-Q2,income,2000,single_quarter,false\n'
                    + '1110,2025-08-13T15:02:20+08:00,bad,pdf,listing,2025-Q2,income,2000,single_quarter,false\n', encoding='utf8')
    monkeypatch.setattr(module, 'PIN', hashlib.sha256(path.read_bytes()).hexdigest())
    batch, excluded = module.read_asof_many_with_exclusions(path, date(2024, 8, 14), ['1110', '2222'], retrospective_assumption=True)
    assert len(batch['1110']) == 1 and batch['2222'] == []
    assert excluded == {'2222': 'invalid_or_unverified_quarterly_source'}
    with pytest.raises(ArithmeticError):
        module.read_asof_many(path, date(2024, 8, 14), ['1110', '2222'], retrospective_assumption=True)
    monkeypatch.setattr(module, 'PIN', 'invalid')
    with pytest.raises(ValueError, match='hash mismatch'):
        module.read_asof_many_with_exclusions(path, date(2024, 8, 14), ['1110', '2222'], retrospective_assumption=True)


def test_bad_source_hash_isolates_its_symbol(tmp_path, monkeypatch):
    path = tmp_path / 'index.csv'
    proof = tmp_path / 'proof.pdf'
    proof.write_bytes(b'proof')
    digest = hashlib.sha256(proof.read_bytes()).hexdigest()
    path.write_text('stock_code,official_latest_pdf_upload_taipei,normalized_value,primary_pdf_sha256,listing_sha256,period,statement_type,item_code,cum_vs_single,is_restated,primary_pdf_rel,listing_rel,pdf_evidence\n'
                    + f'1110,2024-08-13T15:02:20+08:00,100,{digest},{digest},2024-Q2,income,1000,single_quarter,false,proof.pdf,proof.pdf,proof.pdf:{digest}:x\n'
                    + f'2222,2024-08-13T15:02:20+08:00,100,wrong,{digest},2024-Q2,income,1000,single_quarter,false,proof.pdf,proof.pdf,proof.pdf:{digest}:x\n', encoding='utf8')
    pdf_dir = tmp_path / 'round6' / 'raw' / 'pdf' / '2024-Q2'
    pdf_dir.mkdir(parents=True)
    (pdf_dir / 'proof.pdf').write_bytes(b'proof')
    monkeypatch.setattr(module, 'PIN', hashlib.sha256(path.read_bytes()).hexdigest())
    batch, excluded = module.read_asof_many_with_exclusions(path, date(2024, 8, 14), ['1110', '2222'], evidence_root=tmp_path, retrospective_assumption=True)
    assert batch['1110'][0]['proof_verified'] is True and batch['2222'] == []
    assert '2222' in excluded
