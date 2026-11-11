from __future__ import annotations

from datetime import date

from data_module.fundamental_availability import FORMAL_AVAILABILITY_CONTRACT_VERSION
from data_module.fundamental_statement_availability_sources import (
    STATEMENT_AVAILABILITY_COLUMNS,
    load_statement_availability_overrides,
    load_statement_availability_overrides_csv,
    load_statement_availability_overrides_csv_files,
)
from decision_module.factors.fundamental_adapters import (
    source_diagnostics_to_factor_diagnostics,
)
from decision_module.factors.statement_factor_adapters import (
    statement_availability_quality,
)
from decision_module.factors.factor_dtos import FactorQuality


_HASH = "a" * 64


def _formal_row(**overrides: str) -> dict[str, str]:
    row = {
        "stock_code": "2330",
        "statement_type": "income_statement",
        "period": "2024-Q1",
        "as_of_date": "2024-03-31",
        "announced_date": "2024-05-10",
        "available_date": "2024-05-11",
        "source": "manual.statement_available_date_mapping",
        "source_version": "statement-availability-2026-06-17",
        "target_source_version": "",
        "availability_contract_version": FORMAL_AVAILABILITY_CONTRACT_VERSION,
        "evidence_class": "official_announcement",
        "source_hash": f"sha256:{_HASH}",
        "revision": "1",
        "parent_revision": "",
    }
    row.update(overrides)
    return row


def test_load_statement_availability_overrides_preserves_formal_announcement_contract():
    result = load_statement_availability_overrides([_formal_row()])

    override = result.overrides[("2330", "income_statement", "2024-Q1")]

    assert override.stock_code == "2330"
    assert override.statement_type == "income_statement"
    assert override.period == "2024-Q1"
    assert override.as_of_date == date(2024, 3, 31)
    assert override.announced_date == date(2024, 5, 10)
    assert override.available_date == date(2024, 5, 11)
    assert statement_availability_quality(override) == FactorQuality.OBSERVED
    assert override.evidence_class == "official_announcement"
    assert override.source_hash == f"sha256:{_HASH}"
    assert override.revision == 1
    assert override.provenance_mode == "formal_v2"
    assert result.diagnostics == ()


def test_mops_mapping_requires_numeric_statement_target_version():
    row = _formal_row(
        source="mops.ezsearch.statement_publication",
        target_source_version="",
    )

    result = load_statement_availability_overrides([row])

    assert result.overrides == {}
    assert result.diagnostics[0].code == (
        "fundamental_statement_availability.target_source_version_missing"
    )


def test_document_listing_mapping_requires_numeric_statement_target_version():
    row = _formal_row(
        source="mops.document_listing.statement_publication",
        target_source_version="",
    )

    result = load_statement_availability_overrides([row])

    assert result.overrides == {}
    assert result.diagnostics[0].code == (
        "fundamental_statement_availability.target_source_version_missing"
    )


def test_t57_mapping_requires_numeric_statement_target_version():
    row = _formal_row(
        source="mops.t57sb01.statement_publication",
        target_source_version="",
    )

    result = load_statement_availability_overrides([row])

    assert result.overrides == {}
    assert result.diagnostics[0].code == (
        "fundamental_statement_availability.target_source_version_missing"
    )


def test_document_listing_and_t57_accept_version_bound_formal_rows():
    for source in (
        "mops.document_listing.statement_publication",
        "mops.t57sb01.statement_publication",
    ):
        result = load_statement_availability_overrides(
            [
                _formal_row(
                    source=source,
                    target_source_version="numeric-statement-v1",
                )
            ]
        )

        override = result.overrides[("2330", "income_statement", "2024-Q1")]
        assert override.source == source
        assert override.target_source_version == "numeric-statement-v1"
        assert result.diagnostics == ()


def test_mops_revision_chain_rejects_multiple_numeric_target_versions():
    first = _formal_row(
        source="mops.ezsearch.statement_publication",
        target_source_version="numeric-v1",
    )
    second = _formal_row(
        source="mops.ezsearch.statement_publication",
        target_source_version="numeric-v2",
        source_hash=f"sha256:{'b' * 64}",
        revision="2",
        parent_revision="1",
    )

    result = load_statement_availability_overrides([first, second])

    assert result.overrides == {}
    assert result.diagnostics[-1].code == (
        "fundamental_statement_availability.target_source_version_ambiguous"
    )


def test_t57_revision_chain_rejects_multiple_numeric_target_versions():
    first = _formal_row(
        source="mops.t57sb01.statement_publication",
        target_source_version="numeric-v1",
    )
    second = _formal_row(
        source="mops.t57sb01.statement_publication",
        target_source_version="numeric-v2",
        source_hash=f"sha256:{'b' * 64}",
        revision="2",
        parent_revision="1",
    )

    result = load_statement_availability_overrides([first, second])

    assert result.overrides == {}
    assert result.diagnostics[-1].code == (
        "fundamental_statement_availability.target_source_version_ambiguous"
    )


def test_load_statement_availability_overrides_degrades_retroactive_baseline():
    result = load_statement_availability_overrides(
        [
            {
                "stock_code": "2330",
                "statement_type": "income_statement",
                "period": "2024-Q1",
                "as_of_date": "2024-03-31",
                "announced_date": "",
                "available_date": "2026-06-17",
                "source": "manual.retroactive_statement_baseline_mapping",
                "source_version": "statement-retroactive-baseline-2026-06-17",
            }
        ]
    )

    override = result.overrides[("2330", "income_statement", "2024-Q1")]

    assert override.announced_date is None
    assert override.available_date == date(2026, 6, 17)
    assert statement_availability_quality(override) == FactorQuality.DEGRADED
    assert override.provenance_mode == "retroactive_baseline"
    assert result.diagnostics == ()


def test_statement_availability_uses_factor_adapter_for_shared_source_diagnostics():
    result = load_statement_availability_overrides(
        [
            {
                "stock_code": "2330",
                "statement_type": "income_statement",
                "period": "2024-Q1",
                "as_of_date": "2024-03-31",
                "announced_date": "",
                "available_date": "",
                "source": "manual.retroactive_statement_baseline_mapping",
                "source_version": "statement-retroactive-baseline-2026-06-17",
            }
        ]
    )

    assert result.overrides == {}
    assert len(result.diagnostics) == 1
    diagnostic = result.diagnostics[0]
    assert diagnostic.code == "fundamental_availability.missing_available_date"
    projected = source_diagnostics_to_factor_diagnostics(result.diagnostics)
    assert projected[0].factor_name == "fundamental.availability"
    assert projected[0].message == diagnostic.message
    assert diagnostic.stock_code == "2330"


def test_load_statement_availability_overrides_rejects_local_first_seen_evidence():
    result = load_statement_availability_overrides(
        [
            _formal_row(
                source_version="statement-first-seen-observation-2026-06-17",
                evidence_class="local_first_seen",
            )
        ]
    )

    assert result.overrides == {}
    assert result.diagnostics[0].code == (
        "fundamental_statement_availability.first_observed_evidence_not_formal"
    )


def test_load_statement_availability_overrides_requires_revision_lineage():
    result = load_statement_availability_overrides(
        [_formal_row(revision="2", parent_revision="1")]
    )

    assert result.overrides == {}
    assert result.diagnostics[0].code == (
        "fundamental_statement_availability.formal_revision_chain_incomplete"
    )


def test_load_statement_availability_overrides_rejects_raw_statement_source():
    result = load_statement_availability_overrides(
        [
            {
                "stock_code": "2330",
                "statement_type": "income_statement",
                "period": "2024-Q1",
                "as_of_date": "2024-03-31",
                "announced_date": "",
                "available_date": "2024-05-11",
                "source": "financial_data.income_statement_csv",
                "source_version": "raw-v1",
            }
        ]
    )

    assert result.overrides == {}
    assert result.diagnostics[0].code == "fundamental_statement_availability.raw_csv_not_available_source"


def test_load_statement_availability_overrides_csv_reads_governed_file(tmp_path):
    mapping_file = tmp_path / "fundamental_statement_availability.csv"
    row = _formal_row()
    mapping_file.write_text(
        ",".join(STATEMENT_AVAILABILITY_COLUMNS)
        + "\n"
        + ",".join(row[column] for column in STATEMENT_AVAILABILITY_COLUMNS)
        + "\n",
        encoding="utf-8-sig",
    )

    result = load_statement_availability_overrides_csv(mapping_file)

    assert result.overrides[("2330", "income_statement", "2024-Q1")].available_date == date(
        2024, 5, 11
    )
    assert result.diagnostics == ()


def test_load_statement_availability_overrides_csv_keeps_legacy_manual_schema(tmp_path):
    mapping_file = tmp_path / "legacy_statement_availability.csv"
    row = _formal_row()
    legacy_columns = tuple(
        column for column in STATEMENT_AVAILABILITY_COLUMNS
        if column != "target_source_version"
    )
    mapping_file.write_text(
        ",".join(legacy_columns)
        + "\n"
        + ",".join(row[column] for column in legacy_columns)
        + "\n",
        encoding="utf-8-sig",
    )

    result = load_statement_availability_overrides_csv(mapping_file)

    assert result.overrides[("2330", "income_statement", "2024-Q1")].target_source_version is None
    assert result.diagnostics == ()


def test_load_statement_availability_overrides_csv_files_merges_and_deduplicates(
    tmp_path,
):
    first_file = tmp_path / "first.csv"
    second_file = tmp_path / "second.csv"
    first = _formal_row()
    second = _formal_row(
        stock_code="2317",
        period="2024-Q2",
        as_of_date="2024-06-30",
        announced_date="2024-08-09",
        available_date="2024-08-10",
        source_hash=f"sha256:{'b' * 64}",
    )

    for path, rows in ((first_file, [first]), (second_file, [second])):
        path.write_text(
            ",".join(STATEMENT_AVAILABILITY_COLUMNS)
            + "\n"
            + "\n".join(
                ",".join(row[column] for column in STATEMENT_AVAILABILITY_COLUMNS)
                for row in rows
            )
            + "\n",
            encoding="utf-8-sig",
        )

    result = load_statement_availability_overrides_csv_files(
        (first_file, second_file, first_file)
    )

    assert set(result.overrides) == {
        ("2330", "income_statement", "2024-Q1"),
        ("2317", "income_statement", "2024-Q2"),
    }
    assert result.diagnostics == ()


def test_load_statement_availability_overrides_csv_reports_missing_file(tmp_path):
    result = load_statement_availability_overrides_csv(
        tmp_path / "missing_fundamental_statement_availability.csv"
    )

    assert result.overrides == {}
    assert result.diagnostics[0].code == "fundamental_statement_availability.mapping_file_missing"
