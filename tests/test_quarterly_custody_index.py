from scripts.research.build_quarterly_custody_index import refs


def test_refs_include_all_pdf_sources_without_duplicates():
    row = {'primary_pdf_rel': 'round6/raw/pdf/2024-Q2/a.pdf', 'primary_pdf_sha256': 'a',
           'listing_rel': 'round5/list.html', 'listing_sha256': 'l', 'period': '2024-Q2',
           'pdf_evidence': 'a.pdf:a:2024-01-01T12:00:00+08:00;b.pdf:b:2024-01-02T12:00:00+08:00'}
    assert refs(row) == {('round6/raw/pdf/2024-Q2/a.pdf', 'a'),
                         ('round6/raw/pdf/2024-Q2/b.pdf', 'b'), ('round5/list.html', 'l')}
