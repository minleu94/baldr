"""Validated current-restated research invocation and CLI argument contract."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ResearchInvocationPorts:
    _aware_iso: Any
    _sha256_file: Any
    _strict_date: Any
    resolve_ml_research_output_path: Any


class CurrentRestatedResearchError(ValueError):
    """current-restated 研究輸入或 artifact 違反明確時鐘／整數契約。"""


@dataclass(frozen=True, slots=True)
class CurrentRestatedResearchInvocation:
    """舊排程入口共同傳遞的已釘選研究輸入；不代表正式推薦 cohort。"""

    source_context_path: Path
    source_context_sha256: str
    outcome_receipt_path: Path
    outcome_receipt_sha256: str
    raw_publication_manifest_sha256: str
    raw_dataset_manifest_sha256: str
    outcome_feature_registry_sha256: str
    b_consumption_receipt_path: Path
    b_consumption_receipt_sha256: str
    b_candidate_manifest_sha256: str
    b_adapted_manifest_sha256: str
    b_feature_registry_sha256: str
    model_manifest_path: Path
    model_manifest_sha256: str
    model_bundle_sha256: str
    current_symbols: tuple[str, ...]
    current_event_date: str
    b_current_observation_freeze: str
    inference_at: str | None
    output_root: Path

    def __post_init__(self) -> None:
        """Canonicalize pinned digests for direct and CLI construction alike.

        The CLI parser already strips an optional ``sha256:`` prefix. Scheduled
        callers also construct this value directly from receipts, which retain
        that prefix. Store one canonical bare-hex representation so the same
        verified bytes compare identically on either call path.
        """

        digest_fields = (
            "source_context_sha256",
            "outcome_receipt_sha256",
            "raw_publication_manifest_sha256",
            "raw_dataset_manifest_sha256",
            "outcome_feature_registry_sha256",
            "b_consumption_receipt_sha256",
            "b_candidate_manifest_sha256",
            "b_adapted_manifest_sha256",
            "b_feature_registry_sha256",
            "model_manifest_sha256",
            "model_bundle_sha256",
        )
        for field_name in digest_fields:
            value = getattr(self, field_name)
            object.__setattr__(
                self,
                field_name,
                _plain_sha256(value, f"invocation.{field_name}"),
            )

    def stable_binding_payload(self) -> dict[str, Any]:
        """回傳 parent／child 可比較的來源身分；排除每次執行的 inference clock。"""

        return {
            "schema_version": "current-restated-source-row-research-binding.v1",
            "mode": "source_row_outcome_research",
            "source_context_sha256": self.source_context_sha256,
            "outcome_receipt_sha256": self.outcome_receipt_sha256,
            "raw_publication_manifest_sha256": self.raw_publication_manifest_sha256,
            "raw_dataset_manifest_sha256": self.raw_dataset_manifest_sha256,
            "outcome_feature_registry_sha256": self.outcome_feature_registry_sha256,
            "b_consumption_receipt_sha256": self.b_consumption_receipt_sha256,
            "b_candidate_manifest_sha256": self.b_candidate_manifest_sha256,
            "b_adapted_manifest_sha256": self.b_adapted_manifest_sha256,
            "b_feature_registry_sha256": self.b_feature_registry_sha256,
            "model_manifest_sha256": self.model_manifest_sha256,
            "model_bundle_sha256": self.model_bundle_sha256,
            "current_symbols": list(self.current_symbols),
            "current_event_date": self.current_event_date,
            "b_current_observation_freeze": self.b_current_observation_freeze,
            "historical_pit_eligible": False,
            "formal_calibration_performed": False,
            "model_training_performed": False,
            "verified_model_reused": True,
        }

    def child_arguments(self) -> list[str]:
        """將相同外部 pins 轉成既有 Legacy learning child 的 CLI 參數。"""

        values = (
            ("--research-context-file", self.source_context_path),
            ("--research-context-sha256", self.source_context_sha256),
            ("--research-outcome-receipt", self.outcome_receipt_path),
            ("--research-outcome-receipt-sha256", self.outcome_receipt_sha256),
            ("--research-raw-publication-manifest-sha256", self.raw_publication_manifest_sha256),
            ("--research-raw-dataset-manifest-sha256", self.raw_dataset_manifest_sha256),
            ("--research-outcome-feature-registry-sha256", self.outcome_feature_registry_sha256),
            ("--research-b-consumption-receipt", self.b_consumption_receipt_path),
            ("--research-b-consumption-receipt-sha256", self.b_consumption_receipt_sha256),
            ("--research-b-candidate-manifest-sha256", self.b_candidate_manifest_sha256),
            ("--research-b-adapted-manifest-sha256", self.b_adapted_manifest_sha256),
            ("--research-b-feature-registry-sha256", self.b_feature_registry_sha256),
            ("--research-model-manifest", self.model_manifest_path),
            ("--research-model-manifest-sha256", self.model_manifest_sha256),
            ("--research-model-bundle-sha256", self.model_bundle_sha256),
            ("--research-current-symbols", ",".join(self.current_symbols)),
            ("--research-current-event-date", self.current_event_date),
            ("--research-b-current-observation-freeze", self.b_current_observation_freeze),
            ("--research-output-root", self.output_root),
        )
        result = ["--current-restated-research-only"]
        for flag, value in values:
            result.extend((flag, str(value)))
        if self.inference_at is not None:
            result.extend(("--research-inference-at", self.inference_at))
        return result


# Keep the established serialization path while re-exporting from the bridge.
CurrentRestatedResearchError.__module__ = "ml_module.current_restated_research_bridge"
CurrentRestatedResearchInvocation.__module__ = "ml_module.current_restated_research_bridge"

def add_current_restated_research_arguments(
    parser: argparse.ArgumentParser,
    *,
    include_reference_snapshot: bool = False,
) -> None:
    """為既有入口加入成對的 explicit opt-in 與完整來源 pins。"""

    parser.add_argument(
        "--current-restated-research-only",
        action="store_true",
        help="只執行隔離的 source-row outcome research sidecar，不啟動正式校準／推薦。",
    )
    parser.add_argument("--research-context-file", type=Path, default=None)
    parser.add_argument("--research-context-sha256", default=None)
    parser.add_argument("--research-outcome-receipt", type=Path, default=None)
    parser.add_argument("--research-outcome-receipt-sha256", default=None)
    parser.add_argument("--research-raw-publication-manifest-sha256", default=None)
    parser.add_argument("--research-raw-dataset-manifest-sha256", default=None)
    parser.add_argument("--research-outcome-feature-registry-sha256", default=None)
    parser.add_argument("--research-b-consumption-receipt", type=Path, default=None)
    parser.add_argument("--research-b-consumption-receipt-sha256", default=None)
    parser.add_argument("--research-b-candidate-manifest-sha256", default=None)
    parser.add_argument("--research-b-adapted-manifest-sha256", default=None)
    parser.add_argument("--research-b-feature-registry-sha256", default=None)
    parser.add_argument("--research-model-manifest", type=Path, default=None)
    parser.add_argument("--research-model-manifest-sha256", default=None)
    parser.add_argument("--research-model-bundle-sha256", default=None)
    parser.add_argument("--research-current-symbols", default=None)
    parser.add_argument("--research-current-event-date", default=None)
    parser.add_argument("--research-b-current-observation-freeze", default=None)
    parser.add_argument("--research-inference-at", default=None)
    parser.add_argument("--research-output-root", type=Path, default=None)
    if include_reference_snapshot:
        parser.add_argument("--research-reference-snapshot-result-id", default=None)
        parser.add_argument("--research-reference-snapshot-cohort-hash", default=None)
        parser.add_argument("--research-reference-snapshot-output-path", type=Path, default=None)
        parser.add_argument("--research-reference-snapshot-output-sha256", default=None)


def parse_current_restated_research_invocation_impl(
    args: argparse.Namespace,
    *,
    repository_root: Path | None = None,
    now: datetime | None = None,
    ports: ResearchInvocationPorts,
) -> CurrentRestatedResearchInvocation | None:
    """驗證 CLI opt-in 的完整 pin group；default run 不受新增欄位影響。"""
    _aware_iso = ports._aware_iso
    _sha256_file = ports._sha256_file
    _strict_date = ports._strict_date
    resolve_ml_research_output_path = ports.resolve_ml_research_output_path


    argument_fields = (
        "research_context_file",
        "research_context_sha256",
        "research_outcome_receipt",
        "research_outcome_receipt_sha256",
        "research_raw_publication_manifest_sha256",
        "research_raw_dataset_manifest_sha256",
        "research_outcome_feature_registry_sha256",
        "research_b_consumption_receipt",
        "research_b_consumption_receipt_sha256",
        "research_b_candidate_manifest_sha256",
        "research_b_adapted_manifest_sha256",
        "research_b_feature_registry_sha256",
        "research_model_manifest",
        "research_model_manifest_sha256",
        "research_model_bundle_sha256",
        "research_current_symbols",
        "research_current_event_date",
        "research_b_current_observation_freeze",
        "research_inference_at",
        "research_output_root",
    )
    supplied = [
        name for name in argument_fields if getattr(args, name, None) is not None
    ]
    enabled = getattr(args, "current_restated_research_only", False)
    if not isinstance(enabled, bool):
        raise CurrentRestatedResearchError("research opt-in flag must be bool")
    if not enabled:
        if supplied:
            raise CurrentRestatedResearchError(
                "research pins require --current-restated-research-only"
            )
        return None
    required_fields = tuple(
        name for name in argument_fields if name != "research_inference_at"
    )
    missing = [name for name in required_fields if getattr(args, name, None) is None]
    if missing:
        raise CurrentRestatedResearchError(
            "research-only mode is missing required pins: " + ", ".join(missing)
        )

    def _path_argument(name: str, role: str) -> Path:
        value = getattr(args, name)
        if not isinstance(value, Path):
            raise CurrentRestatedResearchError(f"{role} path must be a Path")
        try:
            path = resolve_ml_research_output_path(
                value,
                repository_root=repository_root,
                access="read",
            )
        except (OSError, TypeError, ValueError) as exc:
            raise CurrentRestatedResearchError(f"{role} path is outside approved research output") from exc
        if path.is_symlink() or not path.is_file() or path.resolve(strict=True) != path:
            raise CurrentRestatedResearchError(f"{role} must be a regular research file")
        return path

    def _digest_argument(name: str) -> str:
        return _plain_sha256(getattr(args, name), name)

    context_path = _path_argument("research_context_file", "source context")
    outcome_receipt_path = _path_argument("research_outcome_receipt", "Direct receipt")
    b_receipt_path = _path_argument("research_b_consumption_receipt", "B consumption receipt")
    model_manifest_path = _path_argument("research_model_manifest", "model manifest")
    symbol_text = getattr(args, "research_current_symbols")
    if not isinstance(symbol_text, str) or not symbol_text:
        raise CurrentRestatedResearchError("research current symbols must be comma-separated text")
    symbols = tuple(symbol_text.split(","))
    if (
        not symbols
        or len(symbols) > 16
        or any(not symbol or symbol != symbol.strip() for symbol in symbols)
        or len(set(symbols)) != len(symbols)
        or any(not all(character.isalnum() for character in symbol) for symbol in symbols)
    ):
        raise CurrentRestatedResearchError("research current symbol list is invalid")
    event_date = getattr(args, "research_current_event_date")
    if not isinstance(event_date, str):
        raise CurrentRestatedResearchError("research current event date must be ISO text")
    _strict_date(event_date, "research_current_event_date")
    b_freeze_text = getattr(args, "research_b_current_observation_freeze")
    b_freeze = _aware_iso(b_freeze_text, "research_b_current_observation_freeze")
    actual_now = now or datetime.now(timezone.utc)
    if actual_now.tzinfo is None or actual_now.utcoffset() is None:
        raise CurrentRestatedResearchError("validator clock must be aware")
    actual_now = actual_now.astimezone(timezone.utc)
    if b_freeze > actual_now:
        raise CurrentRestatedResearchError("B current-observation freeze is later than the actual clock")
    inference_value = getattr(args, "research_inference_at")
    inference_text: str | None = None
    if inference_value is not None:
        if not isinstance(inference_value, str):
            raise CurrentRestatedResearchError("research inference clock must be ISO text")
        inference = _aware_iso(inference_value, "research_inference_at")
        if inference > actual_now:
            raise CurrentRestatedResearchError("research inference clock is later than the actual clock")
        inference_text = inference.isoformat()
    output_value = getattr(args, "research_output_root")
    if not isinstance(output_value, Path):
        raise CurrentRestatedResearchError("research output root must be a Path")
    try:
        output_root = resolve_ml_research_output_path(
            output_value,
            repository_root=repository_root,
            access="write",
        )
    except (OSError, TypeError, ValueError) as exc:
        raise CurrentRestatedResearchError("research output root is outside approved output/ml_research") from exc
    if output_root.is_symlink() or output_root.is_file():
        raise CurrentRestatedResearchError("research output root must be a non-reparse directory path")

    expected_file_pins = (
        (context_path, "research_context_sha256"),
        (outcome_receipt_path, "research_outcome_receipt_sha256"),
        (b_receipt_path, "research_b_consumption_receipt_sha256"),
        (model_manifest_path, "research_model_manifest_sha256"),
    )
    normalized_file_pins = {
        field: _digest_argument(field) for _path, field in expected_file_pins
    }
    for path, field in expected_file_pins:
        if _sha256_file(path) != normalized_file_pins[field]:
            raise CurrentRestatedResearchError(
                f"{field} does not match the input file's current bytes"
            )

    return CurrentRestatedResearchInvocation(
        source_context_path=context_path,
        source_context_sha256=normalized_file_pins["research_context_sha256"],
        outcome_receipt_path=outcome_receipt_path,
        outcome_receipt_sha256=normalized_file_pins["research_outcome_receipt_sha256"],
        raw_publication_manifest_sha256=_digest_argument("research_raw_publication_manifest_sha256"),
        raw_dataset_manifest_sha256=_digest_argument("research_raw_dataset_manifest_sha256"),
        outcome_feature_registry_sha256=_digest_argument("research_outcome_feature_registry_sha256"),
        b_consumption_receipt_path=b_receipt_path,
        b_consumption_receipt_sha256=_digest_argument("research_b_consumption_receipt_sha256"),
        b_candidate_manifest_sha256=_digest_argument("research_b_candidate_manifest_sha256"),
        b_adapted_manifest_sha256=_digest_argument("research_b_adapted_manifest_sha256"),
        b_feature_registry_sha256=_digest_argument("research_b_feature_registry_sha256"),
        model_manifest_path=model_manifest_path,
        model_manifest_sha256=_digest_argument("research_model_manifest_sha256"),
        model_bundle_sha256=_digest_argument("research_model_bundle_sha256"),
        current_symbols=symbols,
        current_event_date=event_date,
        b_current_observation_freeze=b_freeze.isoformat(),
        inference_at=inference_text,
        output_root=output_root,
    )


def _plain_sha256(value: Any, field: str) -> str:
    if isinstance(value, str) and value.startswith("sha256:"):
        value = value[7:]
    if not isinstance(value, str) or len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
        raise CurrentRestatedResearchError(f"{field} must be a lowercase SHA-256")
    return value
