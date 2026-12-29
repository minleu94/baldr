"""PIT taxonomy 分類定義的來源與時間正規化。"""

from __future__ import annotations
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from data_module.pit_taxonomy_source_producer import _NormalizedDefinitions
    from data_module.pit_taxonomy_definition_adapter import OfficialClassificationDefinition


@dataclass(frozen=True)
class TaxonomyDefinitionPorts:
    OfficialClassificationDefinition: Any
    PITTaxonomySourceError: Any
    OfficialTaxonomyDefinitionError: Any
    PIT_TAXONOMY_TWSE_B1212_COMPOSITE_SOURCE_KIND: Any
    _TWSE_B1212_COMPOSITE_COMPONENTS: Any
    _classification_component_relative_path: Any
    _component_available: Any
    _http_projection: Any
    _sha256_bytes: Any
    _validate_component_times: Any
    parse_official_classification_definition: Any
    parse_official_twse_b1212_composite_classification_definition: Any


def _normalize_definitions(
    value: Mapping[str, OfficialClassificationDefinition],
    *,
    company_source_by_market: Mapping[str, Mapping[str, object]],
    classification_payloads: Mapping[str, bytes],
    classification_http: Mapping[str, Mapping[str, object]],
    classification_component_payloads: Mapping[str, Mapping[str, bytes]] | None = None,
    classification_component_http: Mapping[
        str, Mapping[str, Mapping[str, object]]
    ]
    | None = None,
    observed: datetime,
    cutoff: datetime,
    capture_date: date,
    ports: TaxonomyDefinitionPorts,
) -> _NormalizedDefinitions:
    classification_definition_type = ports.OfficialClassificationDefinition
    PITTaxonomySourceError = ports.PITTaxonomySourceError
    OfficialTaxonomyDefinitionError = ports.OfficialTaxonomyDefinitionError
    PIT_TAXONOMY_TWSE_B1212_COMPOSITE_SOURCE_KIND = ports.PIT_TAXONOMY_TWSE_B1212_COMPOSITE_SOURCE_KIND
    _TWSE_B1212_COMPOSITE_COMPONENTS = ports._TWSE_B1212_COMPOSITE_COMPONENTS
    _classification_component_relative_path = ports._classification_component_relative_path
    _component_available = ports._component_available
    _http_projection = ports._http_projection
    _sha256_bytes = ports._sha256_bytes
    _validate_component_times = ports._validate_component_times
    parse_official_classification_definition = ports.parse_official_classification_definition
    parse_official_twse_b1212_composite_classification_definition = ports.parse_official_twse_b1212_composite_classification_definition

    if not isinstance(value, Mapping) or not value:
        raise PITTaxonomySourceError("classification definitions are required per market")
    raw_market_scopes = {
        company_source.get("market") for company_source in company_source_by_market.values()
    }
    if any(not isinstance(market, str) for market in raw_market_scopes):
        raise PITTaxonomySourceError("company source market scope is invalid")
    market_scopes = {str(market) for market in raw_market_scopes}
    missing = market_scopes - set(value)
    if missing:
        raise PITTaxonomySourceError(
            "classification definition missing for market: " + ",".join(sorted(missing))
        )
    sources: dict[str, dict[str, object]] = {}
    mappings: dict[str, dict[str, str]] = {}
    completion: dict[str, datetime] = {}
    definitions: dict[str, OfficialClassificationDefinition] = {}
    for market in sorted(market_scopes):
        definition = value.get(market)
        payload = classification_payloads.get(market)
        if not isinstance(definition, classification_definition_type) or payload is None:
            raise PITTaxonomySourceError(f"classification source component is incomplete: {market}")
        if definition.market_scope != market:
            raise PITTaxonomySourceError(
                f"classification definition market scope mismatch: {market}"
            )
        try:
            # Re-derive the mapping from the exact bytes that will be placed in
            # custody.  A caller-provided mapping is only a consistency claim;
            # it must not become an unverified hand-written taxonomy source.
            if definition.source_kind == PIT_TAXONOMY_TWSE_B1212_COMPOSITE_SOURCE_KIND:
                component_payloads = (classification_component_payloads or {}).get(market)
                component_http = (classification_component_http or {}).get(market)
                if not isinstance(component_payloads, Mapping) or not isinstance(
                    component_http, Mapping
                ):
                    raise PITTaxonomySourceError(
                        f"classification composite components are incomplete: {market}"
                    )
                if set(component_payloads) != set(_TWSE_B1212_COMPOSITE_COMPONENTS):
                    raise PITTaxonomySourceError(
                        f"classification composite raw components are incomplete: {market}"
                    )
                if set(component_http) != set(_TWSE_B1212_COMPOSITE_COMPONENTS):
                    raise PITTaxonomySourceError(
                        f"classification composite HTTP components are incomplete: {market}"
                    )
                base_component_payload = component_payloads.get("base_definition")
                if not isinstance(base_component_payload, bytes):
                    raise PITTaxonomySourceError(
                        f"classification composite base component is invalid: {market}"
                    )
                if payload != base_component_payload:
                    raise PITTaxonomySourceError(
                        f"classification composite base_definition payload does not match primary: {market}"
                    )
                base_http = component_http.get("base_definition")
                primary_http = classification_http.get(market)
                if not isinstance(base_http, Mapping) or not isinstance(primary_http, Mapping):
                    raise PITTaxonomySourceError(
                        f"classification composite base HTTP metadata is incomplete: {market}"
                    )
                if _http_projection(
                    base_http,
                    f"classification:{market}:base_definition",
                ) != _http_projection(primary_http, f"classification:{market}"):
                    raise PITTaxonomySourceError(
                        f"classification composite base HTTP metadata does not match primary: {market}"
                    )
                component_times = {
                    component_name: _component_available(
                        component_http[component_name],
                        f"classification:{market}:{component_name}",
                    )
                    for component_name in _TWSE_B1212_COMPOSITE_COMPONENTS
                }
                _validate_component_times(
                    component_times,
                    observed,
                    cutoff,
                    "classification composite",
                )
                definition = parse_official_twse_b1212_composite_classification_definition(
                    base_raw_payload=payload,
                    change_raw_payload=component_payloads["change_notice"],
                    revision_history_raw_payload=component_payloads["revision_history"],
                    current_regulation_raw_payload=component_payloads["current_regulation"],
                    classification_version=definition.classification_version,
                    source_id=definition.source_id,
                    source_version=definition.source_version,
                    effective_from=definition.effective_from,
                    mapping=definition.mapping,
                    effective_date_basis=definition.effective_date_basis,
                    effective_date_evidence=definition.effective_date_evidence,
                    require_effective_date_evidence=True,
                )
            else:
                definition = parse_official_classification_definition(
                    payload,
                    market_scope=market,
                    classification_version=definition.classification_version,
                    source_id=definition.source_id,
                    source_version=definition.source_version,
                    effective_from=definition.effective_from,
                    mapping=definition.mapping,
                    parser_version=definition.parser_version,
                    effective_date_basis=definition.effective_date_basis,
                    effective_date_evidence=definition.effective_date_evidence,
                    require_effective_date_evidence=payload.startswith(b"%PDF"),
                )
        except OfficialTaxonomyDefinitionError as error:
            raise PITTaxonomySourceError(
                f"classification mapping cannot be re-derived from raw bytes: {market}"
            ) from error
        available = _component_available(classification_http.get(market), market)
        all_available = [available]
        if definition.source_kind == PIT_TAXONOMY_TWSE_B1212_COMPOSITE_SOURCE_KIND:
            component_http = (classification_component_http or {}).get(market)
            if isinstance(component_http, Mapping):
                all_available.extend(
                    _component_available(item, f"classification:{market}:{name}")
                    for name, item in component_http.items()
                )
        available = max(all_available)
        _validate_component_times({market: available}, observed, cutoff, "classification")
        if definition.effective_from > capture_date:
            raise PITTaxonomySourceError(f"classification definition is not effective: {market}")
        raw_hash = _sha256_bytes(payload)
        if definition.source_kind == PIT_TAXONOMY_TWSE_B1212_COMPOSITE_SOURCE_KIND:
            path = _classification_component_relative_path(
                market,
                "base_definition",
                payload,
            ).as_posix()
        else:
            path = f"raw/{market}_industry_definition.{ 'pdf' if payload.startswith(b'%PDF') else 'raw' }"
        entry: dict[str, object] = {
            "source_id": definition.source_id,
            "source_version": definition.source_version,
            "classification_version": definition.classification_version,
            "market_scope": market,
            "path": path,
            "source_file_hash": raw_hash,
            "raw_hash": raw_hash,
            "content_bytes": len(payload),
            "http": _http_projection(classification_http[market], market),
            "available_at": available.isoformat(),
            "effective_from": definition.effective_from.isoformat(),
            "parser_version": definition.parser_version,
            "source_kind": definition.source_kind,
            "mapping": dict(definition.mapping),
        }
        if definition.effective_date_basis is not None:
            entry["effective_date_basis"] = definition.effective_date_basis
        if definition.effective_date_evidence is not None:
            entry["effective_date_evidence"] = dict(definition.effective_date_evidence)
        derived_metadata = classification_http[market].get("derived_metadata")
        if isinstance(derived_metadata, Mapping):
            entry["derived_metadata"] = dict(derived_metadata)
        if definition.source_lineage is not None:
            entry["source_lineage"] = dict(definition.source_lineage)
        if definition.source_kind == PIT_TAXONOMY_TWSE_B1212_COMPOSITE_SOURCE_KIND:
            component_payloads = (classification_component_payloads or {}).get(market)
            if not isinstance(component_payloads, Mapping):
                raise PITTaxonomySourceError(
                    f"classification composite raw components are missing: {market}"
                )
            entry["component_raw_paths"] = {
                component_name: _classification_component_relative_path(
                    market,
                    component_name,
                    component_payloads[component_name],
                ).as_posix()
                for component_name in _TWSE_B1212_COMPOSITE_COMPONENTS
            }
        sources[market] = entry
        mappings[market] = dict(definition.mapping)
        completion[market] = available
        definitions[market] = definition
    return {
        "definitions": definitions,
        "sources": sources,
        "mapping_by_market": mappings,
        "completion": completion,
    }
