"""PIT taxonomy 受控來源擷取與來源完成時間協作。"""

from __future__ import annotations
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from data_module.pit_taxonomy_source_producer import PITTaxonomyBundleResult, _PITTaxonomyCaptureAttempt
    from data_module.pit_taxonomy_definition_adapter import OfficialClassificationDefinition


@dataclass(frozen=True)
class TaxonomyCapturePorts:
    datetime: Any
    OFFICIAL_COMPANY_SOURCE_DEFINITIONS: Any
    OfficialTaxonomyDefinitionError: Any
    PITTaxonomySourceError: Any
    PIT_TAXONOMY_CUTOFF: Any
    PIT_TAXONOMY_DEFINITION_ADAPTER_VERSION: Any
    PIT_TAXONOMY_TWSE_B1212_COMPOSITE_SOURCE_KIND: Any
    TAIPEI: Any
    _aware: Any
    _capture_configured_composite_source: Any
    _capture_configured_inactive_security_sources: Any
    _capture_configured_source: Any
    _component_available: Any
    _optional_mapping: Any
    _optional_text: Any
    _required_date: Any
    _required_text: Any
    build_daily_pit_taxonomy_bundle: Any
    parse_official_classification_definition: Any
    parse_official_twse_b1212_composite_classification_definition: Any


def _capture_configured_daily_pit_taxonomy_bundle_impl(
    *,
    config: Mapping[str, object],
    bundle_root: Path,
    capture_date: date,
    decision_at: datetime,
    now: datetime,
    expected_symbols: Sequence[str],
    universe_hash: str,
    universe_hash_symbols: Sequence[str],
    scores_bp: Sequence[int],
    rank_order: Sequence[str],
    clock_id: str,
    clock_manifest_hash: str,
    clock_payload: Mapping[str, object],
    universe_identity_payload: Mapping[str, object],
    company_raw_payloads: Mapping[str, bytes],
    company_http: Mapping[str, Mapping[str, object]],
    universe_symbols_payload: object | None = None,
    scope_binding: Mapping[str, object] | None = None,
    fetch_source: Callable[[str], object] | None = None,
    now_provider: Callable[[], datetime] | None = None,
    attempt_writer: _PITTaxonomyCaptureAttempt | None = None,
    ports: TaxonomyCapturePorts,
) -> PITTaxonomyBundleResult:
    """由明確 source config 在 cutoff 前抓取並建立 taxonomy bundle。

    這是 preopen wrapper 使用的唯一便利入口。它不接受設定檔中的手寫
    ``mapping``；分類名稱由保存的官方 bytes 產生。``fetch_source`` 僅是
    隔離測試 seam，正式執行會使用 bounded HTTPS GET。``now`` 代表
    request start；有 URL source 時，所有 fetch 完成後才以 ``now_provider``
    （正式執行預設 real UTC clock）取得 bundle completion，不能把 source
    metadata 的 completion 回寫成 start。classification config 的
    ``effective_from`` 是官方分類適用日，不是 HTTP／頁面 publication date；
    PDF 必須另外提供可重驗的 applicability evidence，否則 runtime 拒絕。
    """

    datetime = ports.datetime
    OFFICIAL_COMPANY_SOURCE_DEFINITIONS = ports.OFFICIAL_COMPANY_SOURCE_DEFINITIONS
    OfficialTaxonomyDefinitionError = ports.OfficialTaxonomyDefinitionError
    PITTaxonomySourceError = ports.PITTaxonomySourceError
    PIT_TAXONOMY_CUTOFF = ports.PIT_TAXONOMY_CUTOFF
    PIT_TAXONOMY_DEFINITION_ADAPTER_VERSION = ports.PIT_TAXONOMY_DEFINITION_ADAPTER_VERSION
    PIT_TAXONOMY_TWSE_B1212_COMPOSITE_SOURCE_KIND = ports.PIT_TAXONOMY_TWSE_B1212_COMPOSITE_SOURCE_KIND
    TAIPEI = ports.TAIPEI
    _aware = ports._aware
    _capture_configured_composite_source = ports._capture_configured_composite_source
    _capture_configured_inactive_security_sources = ports._capture_configured_inactive_security_sources
    _capture_configured_source = ports._capture_configured_source
    _component_available = ports._component_available
    _optional_mapping = ports._optional_mapping
    _optional_text = ports._optional_text
    _required_date = ports._required_date
    _required_text = ports._required_text
    build_daily_pit_taxonomy_bundle = ports.build_daily_pit_taxonomy_bundle
    parse_official_classification_definition = ports.parse_official_classification_definition
    parse_official_twse_b1212_composite_classification_definition = ports.parse_official_twse_b1212_composite_classification_definition

    request_started_at = _aware(now, "request_started_at")
    cutoff = datetime.combine(capture_date, PIT_TAXONOMY_CUTOFF, tzinfo=TAIPEI)
    if request_started_at.astimezone(TAIPEI).date() != capture_date:
        raise PITTaxonomySourceError(
            "taxonomy request start date does not match capture_date"
        )
    if request_started_at >= cutoff:
        raise PITTaxonomySourceError("taxonomy request must start before Taipei 08:30")
    if now_provider is not None and not callable(now_provider):
        raise PITTaxonomySourceError("now_provider must be callable")
    live_fetch_performed = False
    if not isinstance(config, Mapping):
        raise PITTaxonomySourceError("PIT taxonomy source config must be an object")
    classification_config = config.get("classification")
    security_config = config.get("security")
    if not isinstance(classification_config, Mapping):
        raise PITTaxonomySourceError("PIT taxonomy classification config is missing")
    if not isinstance(security_config, Mapping):
        raise PITTaxonomySourceError("PIT taxonomy security config is missing")
    definitions: dict[str, OfficialClassificationDefinition] = {}
    classification_payloads: dict[str, bytes] = {}
    classification_http: dict[str, Mapping[str, object]] = {}
    classification_component_payloads: dict[str, dict[str, bytes]] = {}
    classification_component_http: dict[
        str, dict[str, Mapping[str, object]]
    ] = {}
    company_market_scopes = {
        OFFICIAL_COMPANY_SOURCE_DEFINITIONS[str(key)].market
        for key in company_raw_payloads
        if str(key) in OFFICIAL_COMPANY_SOURCE_DEFINITIONS
    }
    for market in sorted(company_market_scopes):
        spec = classification_config.get(market)
        if not isinstance(spec, Mapping):
            raise PITTaxonomySourceError(
                f"PIT taxonomy classification config missing: {market}"
            )
        if "mapping" in spec:
            raise PITTaxonomySourceError(
                f"PIT taxonomy classification config cannot contain hand-written mapping: {market}"
            )
        source_kind = str(spec.get("source_kind") or "").strip()
        if source_kind == PIT_TAXONOMY_TWSE_B1212_COMPOSITE_SOURCE_KIND:
            (
                raw,
                http,
                fetched,
                component_payloads,
                component_http,
            ) = _capture_configured_composite_source(
                spec,
                source_name=f"classification:{market}",
                fetch_source=fetch_source,
                attempt_writer=attempt_writer,
            )
            classification_component_payloads[market] = component_payloads
            classification_component_http[market] = component_http
        else:
            raw, http, fetched = _capture_configured_source(
                spec,
                source_name=f"classification:{market}",
                fetch_source=fetch_source,
                attempt_writer=attempt_writer,
            )
        live_fetch_performed = live_fetch_performed or fetched
        if fetched and _component_available(http, f"classification:{market}") < request_started_at:
            raise PITTaxonomySourceError(
                f"classification:{market} completion predates request start"
            )
        if fetched and source_kind == PIT_TAXONOMY_TWSE_B1212_COMPOSITE_SOURCE_KIND:
            for component_name, component_metadata in component_http.items():
                if _component_available(component_metadata, f"classification:{market}:{component_name}") < request_started_at:
                    raise PITTaxonomySourceError(
                        f"classification:{market}:{component_name} completion predates request start"
                    )
        classification_payloads[market] = raw
        classification_http[market] = http
        source_id = _required_text(spec.get("source_id"), f"classification.{market}.source_id")
        source_version = _required_text(
            spec.get("source_version"), f"classification.{market}.source_version"
        )
        classification_version = _required_text(
            spec.get("classification_version"),
            f"classification.{market}.classification_version",
        )
        effective_from = _required_date(
            spec.get("effective_from"), f"classification.{market}.effective_from"
        )
        effective_date_basis = _optional_text(
            spec.get("effective_date_basis"),
            f"classification.{market}.effective_date_basis",
        )
        effective_date_evidence = _optional_mapping(
            spec.get("effective_date_evidence"),
            f"classification.{market}.effective_date_evidence",
        )
        try:
            if source_kind == PIT_TAXONOMY_TWSE_B1212_COMPOSITE_SOURCE_KIND:
                definitions[market] = parse_official_twse_b1212_composite_classification_definition(
                    base_raw_payload=raw,
                    change_raw_payload=component_payloads["change_notice"],
                    revision_history_raw_payload=component_payloads["revision_history"],
                    current_regulation_raw_payload=component_payloads["current_regulation"],
                    classification_version=classification_version,
                    source_id=source_id,
                    source_version=source_version,
                    effective_from=effective_from,
                    effective_date_basis=effective_date_basis,
                    effective_date_evidence=effective_date_evidence,
                    require_effective_date_evidence=True,
                )
            else:
                parser_version = str(
                    spec.get("parser_version") or PIT_TAXONOMY_DEFINITION_ADAPTER_VERSION
                )
                definitions[market] = parse_official_classification_definition(
                    raw,
                    market_scope=market,
                    classification_version=classification_version,
                    source_id=source_id,
                    source_version=source_version,
                    effective_from=effective_from,
                    parser_version=parser_version,
                    effective_date_basis=effective_date_basis,
                    effective_date_evidence=effective_date_evidence,
                    require_effective_date_evidence=raw.startswith(b"%PDF"),
                )
        except OfficialTaxonomyDefinitionError as error:
            raise PITTaxonomySourceError(
                f"official classification definition cannot be parsed: {market}"
            ) from error

    security_payloads: dict[str, bytes] = {}
    security_http: dict[str, Mapping[str, object]] = {}
    for key, value in sorted(security_config.items(), key=lambda item: str(item[0])):
        payload_key = _required_text(str(key), "security source key")
        if not isinstance(value, Mapping):
            raise PITTaxonomySourceError(
                f"PIT taxonomy security config is invalid: {payload_key}"
            )
        raw, http, fetched = _capture_configured_source(
            value,
            source_name=f"security:{payload_key}",
            fetch_source=fetch_source,
            attempt_writer=attempt_writer,
        )
        live_fetch_performed = live_fetch_performed or fetched
        if fetched and _component_available(http, f"security:{payload_key}") < request_started_at:
            raise PITTaxonomySourceError(
                f"security:{payload_key} completion predates request start"
            )
        security_payloads[payload_key] = raw
        security_http[payload_key] = http
    if not security_payloads:
        raise PITTaxonomySourceError("PIT taxonomy security config is empty")

    inactive_security_sources: dict[str, dict[str, object]] = {}
    if attempt_writer is not None:
        inactive_security_sources, inactive_live_fetch = (
            _capture_configured_inactive_security_sources(
                config=config,
                capture_date=capture_date,
                request_started_at=request_started_at,
                fetch_source=fetch_source,
                attempt_writer=attempt_writer,
            )
        )
        live_fetch_performed = live_fetch_performed or inactive_live_fetch

    license_scope_value = config.get("license_scope")
    license_scope = (
        {str(key): item for key, item in license_scope_value.items()}
        if isinstance(license_scope_value, Mapping)
        else None
    )
    if license_scope and license_scope.get("formal_acceptance_granted") is True:
        for field in ("acceptance_id", "accepted_by", "decision_at"):
            if not isinstance(license_scope.get(field), str) or not str(
                license_scope.get(field)
            ).strip():
                raise PITTaxonomySourceError(
                    "formal taxonomy license acceptance requires named decision evidence"
                )
    completion_now = request_started_at
    if live_fetch_performed or now_provider is not None:
        completion_value = (
            now_provider()
            if now_provider is not None
            else datetime.now(timezone.utc)
        )
        completion_now = _aware(completion_value, "completion_now")
        if completion_now < request_started_at:
            raise PITTaxonomySourceError(
                "taxonomy completion clock moved before request start"
            )
    capture_attempt_binding = (
        attempt_writer.seal_inputs() if attempt_writer is not None else None
    )
    return build_daily_pit_taxonomy_bundle(
        bundle_root=bundle_root,
        capture_date=capture_date,
        decision_at=decision_at,
        now=completion_now,
        expected_symbols=expected_symbols,
        universe_hash=universe_hash,
        universe_hash_symbols=universe_hash_symbols,
        scores_bp=scores_bp,
        rank_order=rank_order,
        clock_id=clock_id,
        clock_manifest_hash=clock_manifest_hash,
        clock_payload=clock_payload,
        universe_identity_payload=universe_identity_payload,
        company_raw_payloads=company_raw_payloads,
        company_http=company_http,
        classification_payloads=classification_payloads,
        classification_definitions=definitions,
        classification_http=classification_http,
        classification_component_payloads=classification_component_payloads,
        classification_component_http=classification_component_http,
        security_raw_payloads=security_payloads,
        security_http=security_http,
        license_scope=license_scope,
        universe_symbols_payload=universe_symbols_payload,
        scope_binding=scope_binding,
        capture_started_at=request_started_at,
        capture_attempt_binding=capture_attempt_binding,
        inactive_security_sources=inactive_security_sources,
    )
