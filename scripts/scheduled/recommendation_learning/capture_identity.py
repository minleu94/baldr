"""每日推薦學習的 Capture 身分、請求指紋與跨 Capture 核驗。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

from ml_module.current_observed_feature_snapshot_composer import ScheduledSnapshotSourceBindingVerifier
from ml_module.recommendation_calibration_evidence import RecommendationPredictionCaptureInput


_RowIdentity = Callable[[Mapping[str, Any]], dict[str, Any]]
_InputIdentity = Callable[[RecommendationPredictionCaptureInput], dict[str, Any]]
_SourceIdentity = Callable[[Mapping[str, Any] | None], dict[str, Any] | None]


class _VerifyCapture(Protocol):
    def __call__(
        self, payload: Mapping[str, Any], /, *,
        source_binding_verifier: ScheduledSnapshotSourceBindingVerifier | None = None,
    ) -> None: ...


class _ReadCapture(Protocol):
    def __call__(
        self, path: Path, /, *,
        in_scope: Callable[[Mapping[str, Any]], bool] | None = None,
    ) -> tuple[dict[str, Any] | None, str | None]: ...


def _capture_scope_token(scope: str | None, symbols: tuple[str, ...]) -> str:
    """Return a stable, filesystem-safe scope for immutable daily captures."""

    raw = str(scope or "").strip()
    if not raw:
        raw = "explicit-" + hashlib.sha256(
            json.dumps(sorted(set(symbols)), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ).hexdigest()[:24]
    safe = "".join(
        character if character.isalnum() or character in "._-" else "_"
        for character in raw
    )
    return safe[:120] or "unspecified"


def _capture_row_identity(row: Mapping[str, Any]) -> dict[str, Any]:
    """Identity of a point-in-time feature row, excluding model outputs."""

    return {
        "symbol": str(row.get("symbol") or "").strip(),
        "decision_date": str(row.get("decision_date") or "")[:10],
        "feature_as_of_date": str(row.get("feature_as_of_date") or "")[:10],
        "feature_available_date": str(row.get("feature_available_date") or "")[:10],
        "feature_values": list(row.get("feature_values") or []),
    }


def _capture_input_identity(
    item: RecommendationPredictionCaptureInput,
    *,
    _capture_row_identity: _RowIdentity,
) -> dict[str,
    Any]:
    return _capture_row_identity(
        {
            "symbol": item.symbol,
            "decision_date": item.decision_date,
            "feature_as_of_date": item.feature_as_of_date,
            "feature_available_date": item.feature_available_date,
            "feature_values": list(item.feature_values),
        }
    )


def _capture_source_identity(binding: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(binding, Mapping):
        return None
    return {
        "decision_date": str(binding.get("decision_date") or "")[:10],
        "symbols": sorted(
            str(item).strip()
            for item in binding.get("symbols", [])
            if str(item).strip()
        ),
        "contract_path": str(binding.get("contract_path") or ""),
        "contract_file_sha256": str(binding.get("contract_file_sha256") or ""),
        "contract_content_sha256": str(binding.get("contract_content_sha256") or ""),
        "feature_snapshot_content_sha256": str(
            binding.get("feature_snapshot_content_sha256") or ""
        ),
        "price_up_prospective_status": str(
            binding.get("price_up_prospective_status") or ""
        ),
    }


def _capture_request_fingerprint(
    *,
    candidate_metadata: Mapping[str, Any],
    decision_date: str,
    inputs: tuple[RecommendationPredictionCaptureInput, ...],
    source_contract_binding: Mapping[str, Any] | None,
    _capture_input_identity: _InputIdentity,
    _capture_source_identity: _SourceIdentity,
) -> str:
    body = {
        "candidate_id": str(candidate_metadata.get("candidate_id") or ""),
        "candidate_freeze_hash": str(candidate_metadata.get("candidate_freeze_hash") or ""),
        "candidate_manifest_hash": str(candidate_metadata.get("manifest_hash") or ""),
        "candidate_artifact_hash": str(candidate_metadata.get("artifact_hash") or ""),
        "dataset_hash": str(candidate_metadata.get("dataset_hash") or ""),
        "capture_as_of_date": str(decision_date)[:10],
        "rows": sorted(
            (_capture_input_identity(item) for item in inputs),
            key=lambda row: row["symbol"],
        ),
        "source_contract": _capture_source_identity(source_contract_binding),
    }
    candidate_cost_basis = str(candidate_metadata.get("cost_basis") or "")
    declared_cost_scenario_hash = str(candidate_metadata.get("cost_scenario_hash") or "")
    if candidate_cost_basis == "estimated_research_only" and declared_cost_scenario_hash:
        # 新流程的請求身分依成本情境區分。舊 Capture 延用原指紋內容。
        body["cost_scenario_hash"] = declared_cost_scenario_hash
    return "sha256:" + hashlib.sha256(
        json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()


def _read_verified_candidate_capture(
    path: Path,
    *,
    in_scope: Callable[[Mapping[str, Any]], bool] | None = None,
    _verify_capture_payload: _VerifyCapture,
    verify_saved_scheduled_snapshot_source_binding: ScheduledSnapshotSourceBindingVerifier,
) -> tuple[dict[str, Any] | None, str | None]:
    """用本地內容排除無關檔案，保留項目須通過完整核驗才回傳。"""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("capture is not an object")
        if in_scope is not None and not in_scope(payload):
            return None, None
        _verify_capture_payload(payload, source_binding_verifier=verify_saved_scheduled_snapshot_source_binding)
        return payload, None
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        return None, f"{type(exc).__name__}:{exc}"


def _capture_matches_request(
    payload: Mapping[str, Any],
    *,
    candidate_metadata: Mapping[str, Any],
    candidate_root: Path,
    decision_date: str,
    inputs: tuple[RecommendationPredictionCaptureInput, ...],
    source_contract_binding: Mapping[str, Any] | None,
    _capture_input_identity: _InputIdentity,
    _capture_row_identity: _RowIdentity,
    _capture_source_identity: _SourceIdentity,
) -> bool:
    expected_by_symbol = {
        str(item.symbol).strip(): _capture_input_identity(item)
        for item in inputs
    }
    actual_rows = [row for row in payload.get("rows", []) if isinstance(row, Mapping)]
    actual_by_symbol = {
        str(row.get("symbol") or "").strip(): row for row in actual_rows
    }
    if str(payload.get("candidate_id") or "") != str(candidate_metadata.get("candidate_id") or ""):
        return False
    if str(payload.get("candidate_freeze_hash") or "") != str(
        candidate_metadata.get("candidate_freeze_hash") or ""
    ):
        return False
    if Path(str(payload.get("candidate_root") or "")).resolve() != candidate_root.resolve():
        return False
    candidate_cost_basis = str(candidate_metadata.get("cost_basis") or "")
    candidate_cost_scenario_hash = str(candidate_metadata.get("cost_scenario_hash") or "")
    payload_cost_scenario_hash = str(payload.get("cost_scenario_hash") or "")
    if candidate_cost_basis == "estimated_research_only" or payload_cost_scenario_hash:
        if not candidate_cost_scenario_hash or payload_cost_scenario_hash != candidate_cost_scenario_hash:
            return False
    if str(payload.get("capture_as_of_date") or "")[:10] != str(decision_date)[:10]:
        return False
    if set(actual_by_symbol) != set(expected_by_symbol):
        return False
    if any(
        _capture_row_identity(row) != expected_by_symbol[symbol]
        for symbol, row in actual_by_symbol.items()
    ):
        return False
    return _capture_source_identity(payload.get("source_contract_binding")) == _capture_source_identity(
        source_contract_binding
    )


def _scan_cross_capture_identity(
    *,
    capture_root: Path,
    destination: Path,
    candidate_id: str,
    decision_date: str,
    inputs: tuple[RecommendationPredictionCaptureInput, ...],
    source_contract_binding: Mapping[str, Any] | None,
    cost_scenario_hash: str | None = None,
    _capture_input_identity: _InputIdentity,
    _read_verified_candidate_capture: _ReadCapture,
    _capture_row_identity: _RowIdentity,
    _capture_source_identity: _SourceIdentity,
) -> dict[str, Any]:
    """Audit same-day rows before writing a new immutable scope capture."""

    expected_by_symbol = {
        str(item.symbol).strip(): _capture_input_identity(item)
        for item in inputs
    }
    requested_day = str(decision_date)[:10]

    def in_scope(payload: Mapping[str, Any]) -> bool:
        if str(payload.get("candidate_id") or "") != candidate_id:
            return False
        if str(payload.get("capture_as_of_date") or "")[:10] != requested_day:
            return False
        if cost_scenario_hash and str(
            payload.get("cost_scenario_hash") or payload.get("scenario_hash") or ""
        ) != cost_scenario_hash:
            return False
        rows = payload.get("rows")
        return isinstance(rows, list) and any(
            isinstance(row, Mapping)
            and str(row.get("symbol") or "").strip() in expected_by_symbol
            for row in rows
        )

    exact_symbols: set[str] = set()
    source_conflicts: set[str] = set()
    feature_conflicts: set[str] = set()
    source_paths: set[str] = set()
    requested_source_identity: dict[str, Any] | None = None
    requested_source_checked = False
    paths = sorted(capture_root.rglob("*.json")) if capture_root.is_dir() else ()
    for path in paths:
        if path.resolve() == destination.resolve():
            continue
        payload, _ = _read_verified_candidate_capture(path, in_scope=in_scope)
        if payload is None:
            continue
        matching_features: set[str] = set()
        for row in payload.get("rows", []):
            if not isinstance(row, Mapping):
                continue
            symbol = str(row.get("symbol") or "").strip()
            if symbol not in expected_by_symbol:
                continue
            source_paths.add(str(path.resolve()))
            if _capture_row_identity(row) != expected_by_symbol[symbol]:
                feature_conflicts.add(symbol)
            else:
                matching_features.add(symbol)
        if not matching_features:
            continue
        if not requested_source_checked:
            requested_source_identity = _capture_source_identity(source_contract_binding)
            requested_source_checked = True
        if _capture_source_identity(payload.get("source_contract_binding")) == requested_source_identity:
            exact_symbols.update(matching_features)
        else:
            source_conflicts.update(matching_features)
    return {
        "exact_symbols": sorted(exact_symbols),
        "source_conflict_symbols": sorted(source_conflicts),
        "feature_conflict_symbols": sorted(feature_conflicts),
        "source_capture_paths": sorted(source_paths),
    }
