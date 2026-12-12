"""檢查既有成本情境、候選封存根及互斥條件。"""

from __future__ import annotations

from pathlib import Path
from pathlib import Path as _Type_Path
from types import ModuleType
from typing import Any
from typing import Callable
from typing import Mapping
import os

from ml_module.model_artifact_manifest import ModelArtifactManifest
from ml_module.recommendation_cost_scenario import RecommendationCostScenario
from ml_module.recommendation_cost_scenario import RecommendationCostScenarioError


def _stored_cost_scenario(
    payload: Mapping[str, Any],
    *,
    source_path: Path,
    allow_legacy_marker_missing_freeze: bool = False,
    candidate_relocation_root: Path | None = None,
    RecommendationCostScenarioError: type[RecommendationCostScenarioError],
    _is_unverifiable_legacy_decision_receipt: Callable[..., bool],
    _metadata_int_or_none: Callable[..., int | None],
    _stored_cost_scenario_from_candidate_root: Callable[..., tuple[RecommendationCostScenario | None, str | None]],
    cost_scenario_from_metadata: Callable[..., RecommendationCostScenario],
) -> tuple[RecommendationCostScenario | None, str | None]:
    """Resolve one shared-root marker without ever inventing a new lane.

    Early challenger pointers predate the cost-scenario fields.  They can be
    read only when their candidate identity points to a candidate document
    whose immutable hashes and cost contract agree; an unanchored marker is
    unverifiable and remains fail-closed.  The narrowly scoped compatibility
    flag permits only a missing marker-level freeze field; the root guard
    still requires a same-cohort full-freeze peer before accepting it.
    """

    marker_has_cost_metadata = any(
        (
            isinstance(payload.get(key), Mapping)
            and bool(payload.get(key))
            if key == "cost_scenario"
            else payload.get(key) not in (None, "")
        )
        for key in (
            "cost_scenario",
            "cost_scenario_id",
            "cost_scenario_version",
            "cost_scenario_hash",
            "cost_basis",
            "fixed_round_trip_cost_bp",
            "cost_policy_id",
            "cost_policy_version",
            "policy_estimate_date",
            "research_order_amount_twd",
            "research_order_quantity_shares",
            "lot_type",
            "instrument_type",
        )
    )
    if not marker_has_cost_metadata:
        if _is_unverifiable_legacy_decision_receipt(payload):
            return (
                None,
                f"{source_path}:unverifiable_cost_scenario:legacy_decision_requires_verified_anchor",
            )
        return _stored_cost_scenario_from_candidate_root(
            payload,
            source_path=source_path,
            allow_missing_candidate_freeze_hash=allow_legacy_marker_missing_freeze,
            candidate_relocation_root=candidate_relocation_root,
        )

    try:
        fixed_value = _metadata_int_or_none(payload.get("fixed_round_trip_cost_bp"))
        scenario = cost_scenario_from_metadata(
            payload,
            fixed_round_trip_cost_bp=fixed_value,
        )
    except (TypeError, ValueError, RecommendationCostScenarioError) as exc:
        return None, f"{source_path}:invalid_cost_scenario:{type(exc).__name__}:{exc}"
    dataset_marker_key = (
        "candidate_dataset_hash"
        if payload.get("candidate_dataset_hash") not in (None, "")
        else "dataset_hash"
    )
    anchored_identity_keys = (
        "candidate_root",
        "candidate_id",
        "candidate_freeze_hash",
        "candidate_manifest_hash",
        "candidate_artifact_hash",
        dataset_marker_key,
    )
    anchored_keys_missing = [
        key for key in anchored_identity_keys if payload.get(key) in (None, "")
    ]
    if not anchored_keys_missing or (
        allow_legacy_marker_missing_freeze
        and anchored_keys_missing == ["candidate_freeze_hash"]
    ):
        candidate_scenario, error = _stored_cost_scenario_from_candidate_root(
            payload,
            source_path=source_path,
            allow_missing_candidate_freeze_hash=allow_legacy_marker_missing_freeze,
            candidate_relocation_root=candidate_relocation_root,
        )
        if error is not None or candidate_scenario is None:
            return None, error or f"{source_path}:unverifiable_cost_scenario:candidate_missing"
        if candidate_scenario.scenario_hash != scenario.scenario_hash:
            return (
                None,
                f"{source_path}:unverifiable_cost_scenario:candidate_cost_scenario_mismatch",
            )
    return scenario, None


def _stored_cost_scenario_from_candidate_root(
    payload: Mapping[str, Any],
    *,
    source_path: Path,
    allow_missing_candidate_freeze_hash: bool = False,
    candidate_relocation_root: Path | None = None,
    BANKTAIWAN_CURRENT_CANDIDATE_ROOT: Path,
    BANKTAIWAN_LEGACY_CANDIDATE_ROOT: Path,
    ModelArtifactManifest: type[ModelArtifactManifest],
    Path: type[Path],
    RecommendationCostScenarioError: type[RecommendationCostScenarioError],
    SHADOW_CURRENT_CANDIDATE_ROOT: Path,
    SHADOW_LEGACY_CANDIDATE_ROOT: Path,
    _is_sha256_digest: Callable[..., bool],
    _metadata_int_or_none: Callable[..., int | None],
    _relocated_metadata_identity: Callable[..., tuple[int, int, int, int, int] | None],
    _relocated_target_has_plain_containment: Callable[..., Path | None],
    _sha256_file: Callable[..., str],
    candidate_freeze_hash: Callable[..., str],
    cost_scenario_from_metadata: Callable[..., RecommendationCostScenario],
    json: ModuleType,
    recommendation_cost_contract_hash: Callable[..., str],
    recommendation_label_registry_hash: Callable[..., str],
) -> tuple[RecommendationCostScenario | None, str | None]:
    """Recover a legacy pointer's lane from verified candidate artifacts.

    A pointer without scenario fields is only a historical metadata shape; it
    is not itself authority.  The candidate root must therefore provide a
    complete identity anchor and pass the same canonical manifest, artifact,
    freeze, and cost-contract checks used by the consumer contract.  A
    compatibility caller may omit only the marker-level freeze field; the
    candidate document's own freeze remains mandatory and is recomputed.
    """

    candidate_root_value = payload.get("candidate_root")
    if not isinstance(candidate_root_value, (str, Path)) or not str(candidate_root_value).strip():
        return None, f"{source_path}:unverifiable_cost_scenario:no_candidate_root"
    dataset_marker_key = (
        "candidate_dataset_hash"
        if payload.get("candidate_dataset_hash") not in (None, "")
        else "dataset_hash"
    )
    identity_pairs = (
        ("candidate_id", "candidate_id"),
        ("candidate_freeze_hash", "candidate_freeze_hash"),
        ("candidate_manifest_hash", "manifest_hash"),
        ("candidate_artifact_hash", "artifact_hash"),
        (dataset_marker_key, "dataset_hash"),
    )
    missing_identity = [
        marker_key
        for marker_key, _ in identity_pairs
        if payload.get(marker_key) in (None, "")
    ]
    if missing_identity and not (
        allow_missing_candidate_freeze_hash
        and missing_identity == ["candidate_freeze_hash"]
    ):
        return (
            None,
            f"{source_path}:unverifiable_cost_scenario:incomplete_candidate_identity:"
            f"{','.join(missing_identity)}",
        )
    hash_marker_keys = (
        "candidate_freeze_hash",
        "candidate_manifest_hash",
        "candidate_artifact_hash",
        dataset_marker_key,
    )
    for marker_key in hash_marker_keys:
        if (
            marker_key == "candidate_freeze_hash"
            and allow_missing_candidate_freeze_hash
            and payload.get(marker_key) in (None, "")
        ):
            continue
        if not _is_sha256_digest(payload.get(marker_key)):
            return (
                None,
                f"{source_path}:unverifiable_cost_scenario:invalid_candidate_identity:"
                f"{marker_key}",
            )
    try:
        original_candidate_path = Path(str(candidate_root_value)).expanduser()
        original_candidate_root = original_candidate_path.resolve()
        candidate_root = original_candidate_root
        relocated = False
        relocated_candidate_identity: tuple[int, int, int, int, int] | None = None
        relocated_manifest_identity: tuple[int, int, int, int, int] | None = None
        if candidate_relocation_root is not None:
            configured_root_path = Path(candidate_relocation_root).expanduser()
            configured_root = configured_root_path.resolve()
            marker_anchor = Path(source_path).expanduser().resolve()
            legacy_root_for_configured: _Type_Path | None = None
            try:
                marker_anchor.relative_to(configured_root)
            except ValueError:
                configured_anchor = False
            else:
                for legacy_root, current_root in (
                    (BANKTAIWAN_LEGACY_CANDIDATE_ROOT, BANKTAIWAN_CURRENT_CANDIDATE_ROOT),
                    (SHADOW_LEGACY_CANDIDATE_ROOT, SHADOW_CURRENT_CANDIDATE_ROOT),
                ):
                    if configured_root == current_root.resolve():
                        legacy_root_for_configured = legacy_root
                        break
                configured_anchor = legacy_root_for_configured is not None
            try:
                original_candidate_root.stat()
            except FileNotFoundError:
                original_root_missing = True
            except OSError:
                # 權限錯誤等不可讀狀態不得觸發跨根 fallback。
                original_root_missing = False
            else:
                original_root_missing = False
            if (
                configured_anchor
                and legacy_root_for_configured is not None
                and original_root_missing
                and ".." not in original_candidate_path.parts
            ):
                try:
                    relative_candidate = original_candidate_root.relative_to(
                        legacy_root_for_configured.resolve()
                    )
                except ValueError:
                    relative_candidate = None
                if relative_candidate is not None and relative_candidate.parts and ".." not in relative_candidate.parts:
                    relocated_root = _relocated_target_has_plain_containment(
                        configured_root_path,
                        relative_candidate,
                    )
                    if relocated_root is not None:
                        relocated_candidate_path = relocated_root / "candidate.json"
                        relocated_manifest_path = relocated_root / "manifest.json"
                        relocated_candidate_identity = _relocated_metadata_identity(
                            relocated_candidate_path
                        )
                        relocated_manifest_identity = _relocated_metadata_identity(
                            relocated_manifest_path
                        )
                        if (
                            relocated_candidate_identity is not None
                            and relocated_manifest_identity is not None
                        ):
                            candidate_root = relocated_root
                            relocated = True
        candidate_path = candidate_root / "candidate.json"
        manifest_path = candidate_root / "manifest.json"
        if relocated:
            with candidate_path.open("rb") as stream:
                candidate_bytes = stream.read(2 * 1024 * 1024 + 1)
            with manifest_path.open("rb") as stream:
                manifest_bytes = stream.read(2 * 1024 * 1024 + 1)
            if max(len(candidate_bytes), len(manifest_bytes)) > 2 * 1024 * 1024:
                return None, f"{source_path}:unverifiable_cost_scenario:relocated_metadata_size_limit"
        else:
            candidate_bytes = candidate_path.read_bytes()
            manifest_bytes = manifest_path.read_bytes()
        candidate_metadata = json.loads(candidate_bytes.decode("utf-8"))
        manifest_payload = json.loads(manifest_bytes.decode("utf-8"))
    except (OSError, RuntimeError, UnicodeError, json.JSONDecodeError) as exc:
        return (
            None,
            f"{source_path}:unverifiable_cost_scenario:candidate_metadata_unreadable:"
            f"{type(exc).__name__}",
        )
    if not isinstance(candidate_metadata, Mapping):
        return None, f"{source_path}:unverifiable_cost_scenario:candidate_metadata_invalid"
    if not isinstance(manifest_payload, Mapping):
        return None, f"{source_path}:unverifiable_cost_scenario:candidate_manifest_invalid"
    for marker_key, candidate_key in identity_pairs:
        expected = payload.get(marker_key)
        actual = candidate_metadata.get(candidate_key)
        if (
            marker_key == "candidate_freeze_hash"
            and allow_missing_candidate_freeze_hash
            and expected in (None, "")
        ):
            continue
        if actual in (None, "") or str(actual) != str(expected):
            return (
                None,
                f"{source_path}:unverifiable_cost_scenario:"
                f"candidate_identity_mismatch:{marker_key}",
            )

    try:
        manifest = ModelArtifactManifest.from_dict(manifest_payload)
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        return (
            None,
            f"{source_path}:unverifiable_cost_scenario:candidate_manifest_invalid:"
            f"{type(exc).__name__}:{exc}",
        )
    if not _is_sha256_digest(candidate_metadata.get("candidate_freeze_hash")):
        return (
            None,
            f"{source_path}:unverifiable_cost_scenario:invalid_candidate_metadata:"
            "candidate_freeze_hash",
        )
    if not _is_sha256_digest(candidate_metadata.get("manifest_hash")):
        return (
            None,
            f"{source_path}:unverifiable_cost_scenario:invalid_candidate_metadata:"
            "manifest_hash",
        )
    if not _is_sha256_digest(candidate_metadata.get("artifact_hash")):
        return (
            None,
            f"{source_path}:unverifiable_cost_scenario:invalid_candidate_metadata:"
            "artifact_hash",
        )
    if not _is_sha256_digest(candidate_metadata.get("dataset_hash")):
        return (
            None,
            f"{source_path}:unverifiable_cost_scenario:invalid_candidate_metadata:"
            "dataset_hash",
        )
    if str(candidate_metadata.get("model_id") or "") != str(candidate_metadata.get("candidate_id") or ""):
        return None, f"{source_path}:unverifiable_cost_scenario:candidate_model_identity_mismatch"
    if str(manifest.model_id) != str(candidate_metadata.get("candidate_id") or ""):
        return None, f"{source_path}:unverifiable_cost_scenario:manifest_candidate_id_mismatch"
    if str(candidate_metadata.get("dataset_id") or "") != str(manifest.dataset_id):
        return None, f"{source_path}:unverifiable_cost_scenario:manifest_dataset_id_mismatch"
    if str(candidate_metadata.get("manifest_hash") or "") != manifest.manifest_hash:
        return None, f"{source_path}:unverifiable_cost_scenario:manifest_hash_mismatch"
    if str(candidate_metadata.get("artifact_hash") or "") != manifest.artifact_hash:
        return None, f"{source_path}:unverifiable_cost_scenario:artifact_hash_manifest_mismatch"

    artifact_path = (candidate_root / manifest.artifact_filename).resolve()
    if artifact_path.parent != candidate_root or not artifact_path.is_file():
        return None, f"{source_path}:unverifiable_cost_scenario:artifact_missing_or_uncontrolled"
    try:
        actual_artifact_hash = _sha256_file(artifact_path)
    except OSError as exc:
        return (
            None,
            f"{source_path}:unverifiable_cost_scenario:artifact_unreadable:"
            f"{type(exc).__name__}",
        )
    if actual_artifact_hash != manifest.artifact_hash:
        return None, f"{source_path}:unverifiable_cost_scenario:artifact_hash_mismatch"

    evaluation = candidate_metadata.get("evaluation")
    if not isinstance(evaluation, Mapping):
        return None, f"{source_path}:unverifiable_cost_scenario:candidate_evaluation_missing"
    expected_freeze_hash = candidate_freeze_hash(
        candidate_id=str(candidate_metadata.get("candidate_id") or ""),
        dataset_hash=str(candidate_metadata.get("dataset_hash") or ""),
        manifest_hash=str(candidate_metadata.get("manifest_hash") or ""),
        artifact_hash=str(candidate_metadata.get("artifact_hash") or ""),
        evaluation=evaluation,
    )
    if expected_freeze_hash != candidate_metadata.get("candidate_freeze_hash"):
        return None, f"{source_path}:unverifiable_cost_scenario:candidate_freeze_hash_mismatch"

    try:
        fixed_value = _metadata_int_or_none(candidate_metadata.get("fixed_round_trip_cost_bp"))
        scenario = cost_scenario_from_metadata(
            candidate_metadata,
            fixed_round_trip_cost_bp=fixed_value,
        )
    except (TypeError, ValueError, RecommendationCostScenarioError) as exc:
        return (
            None,
            f"{source_path}:unverifiable_cost_scenario:"
            f"candidate_cost_scenario_invalid:{type(exc).__name__}:{exc}",
        )
    expected_flat_metadata = {
        "cost_scenario_id": scenario.scenario_id,
        "cost_scenario_version": scenario.scenario_version,
        "cost_scenario_hash": scenario.scenario_hash,
        "cost_basis": scenario.cost_basis,
        "fixed_round_trip_cost_bp": scenario.fixed_round_trip_cost_bp,
        "cost_policy_id": scenario.policy_id,
        "cost_policy_version": scenario.policy_version,
        "policy_estimate_date": scenario.policy_estimate_date,
        "research_order_amount_twd": (
            str(scenario.research_order_amount_twd)
            if scenario.research_order_amount_twd is not None
            else None
        ),
        "research_order_quantity_shares": scenario.research_order_quantity_shares,
        "lot_type": scenario.lot_type,
        "instrument_type": scenario.instrument_type,
    }
    if scenario.is_estimated:
        required_cost_keys = ("cost_scenario", *expected_flat_metadata)
        missing_cost_keys = [
            key for key in required_cost_keys if key not in candidate_metadata
        ]
        if missing_cost_keys:
            return (
                None,
                f"{source_path}:unverifiable_cost_scenario:incomplete_candidate_cost_metadata:"
                f"{','.join(missing_cost_keys)}",
            )
        expected_nested = scenario.metadata()
        if candidate_metadata.get("cost_scenario") != expected_nested:
            return None, f"{source_path}:unverifiable_cost_scenario:nested_cost_scenario_mismatch"
    elif "fixed_round_trip_cost_bp" not in candidate_metadata:
        return None, f"{source_path}:unverifiable_cost_scenario:legacy_fixed_cost_missing"
    for key, expected in expected_flat_metadata.items():
        if key in candidate_metadata and candidate_metadata.get(key) != expected:
            return (
                None,
                f"{source_path}:unverifiable_cost_scenario:flat_cost_metadata_mismatch:{key}",
            )
    expected_cost_contract_hash = recommendation_cost_contract_hash(
        scenario.fixed_round_trip_cost_bp,
        cost_scenario=scenario if scenario.is_estimated else None,
    )
    if candidate_metadata.get("cost_contract_hash") != expected_cost_contract_hash:
        return None, f"{source_path}:unverifiable_cost_scenario:cost_contract_hash_mismatch"
    expected_label_registry_hash = recommendation_label_registry_hash(
        cost_scenario=scenario if scenario.is_estimated else None
    )
    if candidate_metadata.get("label_registry_hash") != expected_label_registry_hash:
        return None, f"{source_path}:unverifiable_cost_scenario:label_registry_hash_mismatch"
    if relocated:
        try:
            with candidate_path.open("rb") as stream:
                candidate_readback = stream.read(2 * 1024 * 1024 + 1)
            with manifest_path.open("rb") as stream:
                manifest_readback = stream.read(2 * 1024 * 1024 + 1)
            if (
                candidate_root.resolve() != candidate_root
                or candidate_path.resolve().parent != candidate_root
                or manifest_path.resolve().parent != candidate_root
                or _relocated_metadata_identity(candidate_path) != relocated_candidate_identity
                or _relocated_metadata_identity(manifest_path) != relocated_manifest_identity
                or candidate_readback != candidate_bytes
                or manifest_readback != manifest_bytes
            ):
                return None, f"{source_path}:unverifiable_cost_scenario:relocated_candidate_metadata_changed_during_read"
        except OSError as exc:
            return (
                None,
                f"{source_path}:unverifiable_cost_scenario:relocated_candidate_metadata_unreadable_after_validation:{type(exc).__name__}",
            )
    return scenario, None


def _is_sha256_digest(value: object) -> bool:
    if not isinstance(value, str) or not value.startswith("sha256:"):
        return False
    digest = value[len("sha256:") :]
    return len(digest) == 64 and all(char in "0123456789abcdef" for char in digest)


def _path_has_reparse_attribute(
    path: Path, metadata: os.stat_result,
    *,
    stat: ModuleType,
) -> bool:
    """同時拒絕 Windows reparse point 與一般符號連結。"""

    reparse_attribute = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return path.is_symlink() or bool(getattr(metadata, "st_file_attributes", 0) & reparse_attribute)


def _relocated_metadata_identity(
    path: Path,
    *,
    _path_has_reparse_attribute: Callable[..., bool],
    stat: ModuleType,
) -> tuple[int, int, int, int, int] | None:
    """核對有界的一般檔案身份，拒絕連結與超大 JSON。"""

    try:
        metadata = path.lstat()
    except OSError:
        return None
    if (
        not stat.S_ISREG(metadata.st_mode)
        or _path_has_reparse_attribute(path, metadata)
        or metadata.st_size < 0
        or metadata.st_size > 2 * 1024 * 1024
    ):
        return None
    return (
        int(metadata.st_dev),
        int(metadata.st_ino),
        int(metadata.st_size),
        int(getattr(metadata, "st_mtime_ns", int(metadata.st_mtime * 1_000_000_000))),
        int(getattr(metadata, "st_ctime_ns", int(metadata.st_ctime * 1_000_000_000))),
    )


def _relocated_target_has_plain_containment(
    configured_root: Path,
    relative_candidate: Path,
    *,
    Path: type[Path],
    _path_has_reparse_attribute: Callable[..., bool],
    stat: ModuleType,
) -> Path | None:
    """逐層檢查配置根與相對候選路徑，不穿越 reparse point。"""

    lexical_root = configured_root
    lexical_anchor = Path(lexical_root.anchor)
    try:
        anchor_metadata = lexical_anchor.lstat()
    except OSError:
        return None
    if not stat.S_ISDIR(anchor_metadata.st_mode) or _path_has_reparse_attribute(lexical_anchor, anchor_metadata):
        return None
    lexical_target = lexical_anchor
    components = (*lexical_root.parts[1:], *relative_candidate.parts)
    for component in components:
        if component in ("", ".", ".."):
            return None
        lexical_target = lexical_target / component
        try:
            component_metadata = lexical_target.lstat()
        except OSError:
            return None
        if (
            not stat.S_ISDIR(component_metadata.st_mode)
            or _path_has_reparse_attribute(lexical_target, component_metadata)
        ):
            return None
    try:
        resolved_root = lexical_root.resolve()
        resolved_target = lexical_target.resolve()
        resolved_target.relative_to(resolved_root)
    except (OSError, RuntimeError, ValueError):
        return None
    return resolved_target


def _cost_scenario_root_conflict(
    output_root: Path,
    requested_scenario: RecommendationCostScenario,
    *,
    Path: type[Path],
    _candidate_marker_anchor: Callable[..., tuple[tuple[str, str, str, str, str, str] | None, str | None]],
    _is_unverifiable_legacy_decision_receipt: Callable[..., bool],
    _is_unverifiable_rule_only_pointer: Callable[..., bool],
    _load_latest_status_receipt_anchor: Callable[..., tuple[Path | None, Mapping[str, Any] | None, RecommendationCostScenario | None, str | None]],
    _stored_cost_scenario: Callable[..., tuple[RecommendationCostScenario | None, str | None]],
    json: ModuleType,
) -> str | None:
    """Reject a second cost lane from reusing shared authority state.

    Run/dataset scopes already include the scenario identity, but the active
    pointer, challenger pointer, decision receipts, and latest status are
    intentionally shared legacy paths.  A mismatched lane must therefore use
    another explicit output root; silently replacing those files would make a
    fixed-cost champion appear to belong to an estimated-cost experiment (or
    the reverse).  A legacy marker missing only its marker-level freeze hash
    is accepted only after a same-cohort full-freeze anchor and the immutable
    latest-status receipt agree on candidate identity and path.
    """

    root = Path(output_root).resolve() / "recommendation_learning"
    marker_paths: list[_Type_Path] = [
        root / "recommendation-calibration-active-pointer.json",
        root / "challenger" / "current.json",
        root / "latest_status.json",
    ]
    decisions_root = root / "decisions"
    if decisions_root.is_dir():
        marker_paths.extend(sorted(decisions_root.glob("recommendation-calibration-*.json"))[:256])
    seen: set[str] = set()
    unverified_legacy_markers: list[_Type_Path] = []
    verified_markers: list[
        tuple[
            _Type_Path,
            RecommendationCostScenario,
            tuple[str, str, str, str, str, str] | None,
            bool,
        ]
    ] = []
    for marker_path in marker_paths:
        if not marker_path.is_file():
            continue
        try:
            raw = json.loads(marker_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            return (
                "cost_scenario_root_conflict:existing_marker_unreadable:"
                f"{marker_path}:{type(exc).__name__}"
            )
        if not isinstance(raw, Mapping):
            return f"cost_scenario_root_conflict:existing_marker_invalid:{marker_path}"
        payload = dict(raw)
        if _is_unverifiable_legacy_decision_receipt(payload) or (
            marker_path == root / "recommendation-calibration-active-pointer.json"
            and _is_unverifiable_rule_only_pointer(payload)
        ):
            unverified_legacy_markers.append(marker_path)
            continue
        receipt_anchor_payload: Mapping[str, Any] | None = None
        receipt_anchor_path: _Type_Path | None = None
        receipt_anchor_scenario: RecommendationCostScenario | None = None
        scenario, error = _stored_cost_scenario(
            payload,
            source_path=marker_path,
            allow_legacy_marker_missing_freeze=True,
            candidate_relocation_root=root,
        )
        if error is not None or scenario is None:
            return f"cost_scenario_root_conflict:{error or marker_path}"
        if marker_path == root / "latest_status.json":
            (
                receipt_anchor_path,
                receipt_anchor_payload,
                receipt_anchor_scenario,
                receipt_error,
            ) = _load_latest_status_receipt_anchor(
                payload,
                scenario=scenario,
                source_path=marker_path,
                candidate_relocation_root=root,
            )
            if receipt_error is not None:
                return f"cost_scenario_root_conflict:{receipt_error}"
        marker_missing_freeze = (
            payload.get("candidate_freeze_hash") in (None, "")
            and payload.get("candidate_root") not in (None, "")
        )
        marker_anchor, anchor_error = _candidate_marker_anchor(
            payload,
            source_path=marker_path,
            require_cohort=marker_missing_freeze,
        )
        if anchor_error is not None:
            return f"cost_scenario_root_conflict:{anchor_error}"
        verified_markers.append(
            (marker_path, scenario, marker_anchor, marker_missing_freeze)
        )
        if (
            receipt_anchor_path is not None
            and receipt_anchor_payload is not None
            and receipt_anchor_scenario is not None
        ):
            receipt_missing_freeze = (
                receipt_anchor_payload.get("candidate_freeze_hash") in (None, "")
                and receipt_anchor_payload.get("candidate_root") not in (None, "")
            )
            receipt_anchor, receipt_anchor_error = _candidate_marker_anchor(
                receipt_anchor_payload,
                source_path=receipt_anchor_path,
                require_cohort=receipt_missing_freeze,
            )
            if receipt_anchor_error is not None:
                return f"cost_scenario_root_conflict:{receipt_anchor_error}"
            if marker_anchor != receipt_anchor:
                return (
                    "cost_scenario_root_conflict:latest_status_receipt_anchor_"
                    f"mismatch:{marker_path}:{receipt_anchor_path}"
                )
            marker_freeze = payload.get("candidate_freeze_hash")
            receipt_freeze = receipt_anchor_payload.get("candidate_freeze_hash")
            if (
                marker_freeze not in (None, "")
                and receipt_freeze not in (None, "")
                and str(marker_freeze) != str(receipt_freeze)
            ):
                return (
                    "cost_scenario_root_conflict:latest_status_receipt_candidate_"
                    f"freeze_hash_mismatch:{marker_path}:{receipt_anchor_path}"
                )
            verified_markers.append(
                (
                    receipt_anchor_path,
                    receipt_anchor_scenario,
                    receipt_anchor,
                    receipt_missing_freeze,
                )
            )
        marker_identity = scenario.scenario_hash
        if marker_identity in seen:
            continue
        seen.add(marker_identity)
        if marker_identity != requested_scenario.scenario_hash:
            return (
                "cost_scenario_root_conflict:shared_authority_state_belongs_to_"
                f"{scenario.scenario_id}:{scenario.scenario_hash}; requested="
                f"{requested_scenario.scenario_id}:{requested_scenario.scenario_hash}; "
                "use a different --output-root for an isolated cost lane"
            )
    for marker_path, scenario, marker_anchor, needs_cross_anchor in verified_markers:
        if not needs_cross_anchor:
            continue
        if marker_anchor is None or not any(
            peer_path != marker_path
            and not peer_needs_cross_anchor
            and peer_anchor is not None
            and peer_anchor == marker_anchor
            and peer_scenario.scenario_hash == scenario.scenario_hash
            for peer_path, peer_scenario, peer_anchor, peer_needs_cross_anchor in verified_markers
        ):
            return (
                "cost_scenario_root_conflict:legacy_marker_missing_candidate_"
                "freeze_hash_requires_verified_same_cohort_anchor:"
                f"{marker_path}"
            )
    if unverified_legacy_markers:
        if requested_scenario.is_estimated:
            return (
                "cost_scenario_root_conflict:legacy_decision_receipt_is_unverifiable_"
                "and_may_belong_to_legacy_fixed_lane:"
                f"{unverified_legacy_markers[0]}"
            )
        if not verified_markers:
            return (
                "cost_scenario_root_conflict:legacy_decision_receipt_requires_"
                "verified_same_lane_anchor:"
                f"{unverified_legacy_markers[0]}"
            )
        if not any(
            scenario.scenario_hash == requested_scenario.scenario_hash
            for _, scenario, _, _ in verified_markers
        ):
            return (
                "cost_scenario_root_conflict:legacy_decision_receipt_has_no_"
                "verified_same_lane_anchor:"
                f"{unverified_legacy_markers[0]}"
            )
    return None


def _candidate_marker_anchor(
    payload: Mapping[str, Any],
    *,
    source_path: Path,
    require_cohort: bool,
    Path: type[Path],
    _is_sha256_digest: Callable[..., bool],
) -> tuple[tuple[str, str, str, str, str, str] | None, str | None]:
    """Return the identity/cohort anchor used for legacy compatibility.

    A missing-freeze marker may only be accepted when the remaining candidate
    identity and its run scope can be compared with a separate full-freeze
    marker.  Full historical pointers may omit ``run_scope`` and therefore
    return no cross-anchor value; their existing candidate-root validation
    remains unchanged.
    """

    candidate_id = payload.get("candidate_id")
    candidate_root_value = payload.get("candidate_root")
    candidate_manifest_hash = payload.get("candidate_manifest_hash")
    candidate_artifact_hash = payload.get("candidate_artifact_hash")
    dataset_marker_key = (
        "candidate_dataset_hash"
        if payload.get("candidate_dataset_hash") not in (None, "")
        else "dataset_hash"
    )
    candidate_dataset_hash = payload.get(dataset_marker_key)
    missing = [
        key
        for key, value in (
            ("candidate_id", candidate_id),
            ("candidate_root", candidate_root_value),
            ("candidate_manifest_hash", candidate_manifest_hash),
            ("candidate_artifact_hash", candidate_artifact_hash),
            (dataset_marker_key, candidate_dataset_hash),
        )
        if value in (None, "")
    ]
    run_scope = payload.get("run_scope")
    if require_cohort and run_scope in (None, ""):
        missing.append("run_scope")
    if missing:
        if require_cohort:
            return (
                None,
                f"{source_path}:unverifiable_cost_scenario:incomplete_candidate_anchor:"
                f"{','.join(missing)}",
            )
        return None, None
    if run_scope in (None, ""):
        return None, None
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        return None, f"{source_path}:unverifiable_cost_scenario:invalid_candidate_anchor:candidate_id"
    if not isinstance(candidate_root_value, (str, Path)) or not str(candidate_root_value).strip():
        return None, f"{source_path}:unverifiable_cost_scenario:invalid_candidate_anchor:candidate_root"
    if not _is_sha256_digest(candidate_manifest_hash):
        return None, (
            f"{source_path}:unverifiable_cost_scenario:invalid_candidate_anchor:"
            "candidate_manifest_hash"
        )
    if not _is_sha256_digest(candidate_artifact_hash):
        return None, (
            f"{source_path}:unverifiable_cost_scenario:invalid_candidate_anchor:"
            "candidate_artifact_hash"
        )
    if not _is_sha256_digest(candidate_dataset_hash):
        return None, (
            f"{source_path}:unverifiable_cost_scenario:invalid_candidate_anchor:"
            f"{dataset_marker_key}"
        )
    if not isinstance(run_scope, str) or not run_scope.strip():
        return None, f"{source_path}:unverifiable_cost_scenario:invalid_candidate_anchor:run_scope"
    try:
        canonical_candidate_root = str(Path(str(candidate_root_value)).expanduser().resolve())
    except (OSError, RuntimeError, ValueError) as exc:
        return (
            None,
            f"{source_path}:unverifiable_cost_scenario:invalid_candidate_anchor:"
            f"candidate_root:{type(exc).__name__}",
        )
    return (
        (
            candidate_id,
            canonical_candidate_root,
            str(candidate_manifest_hash),
            str(candidate_artifact_hash),
            str(candidate_dataset_hash),
            run_scope,
        ),
        None,
    )


def _is_unverifiable_legacy_decision_receipt(payload: Mapping[str, Any]) -> bool:
    """Identify the pre-cost decision shape without treating it as authority."""

    if payload.get("schema_version") != "recommendation-calibration-decision-receipt.v2":
        return False
    if payload.get("candidate_root"):
        return False
    return not any(
        payload.get(key) not in (None, "")
        for key in (
            "cost_scenario",
            "cost_scenario_id",
            "cost_scenario_version",
            "cost_scenario_hash",
            "cost_basis",
            "fixed_round_trip_cost_bp",
            "cost_policy_id",
            "cost_policy_version",
            "policy_estimate_date",
            "research_order_amount_twd",
            "research_order_quantity_shares",
            "lot_type",
            "instrument_type",
        )
    )


def _is_unverifiable_rule_only_pointer(payload: Mapping[str, Any]) -> bool:
    """Identify an old rule-only pointer that carries no lane identity."""

    if payload.get("schema_version") != "recommendation-calibration-active-pointer.v2":
        return False
    if payload.get("status") != "rule_only" or payload.get("candidate_root"):
        return False
    return not any(
        payload.get(key) not in (None, "")
        for key in (
            "cost_scenario",
            "cost_scenario_id",
            "cost_scenario_version",
            "cost_scenario_hash",
            "cost_basis",
            "fixed_round_trip_cost_bp",
            "cost_policy_id",
            "cost_policy_version",
            "policy_estimate_date",
            "research_order_amount_twd",
            "research_order_quantity_shares",
            "lot_type",
            "instrument_type",
        )
    )


def _load_latest_status_receipt_anchor(
    payload: Mapping[str, Any],
    *,
    scenario: RecommendationCostScenario,
    source_path: Path,
    candidate_relocation_root: Path | None = None,
    Path: type[Path],
    _read_banktaiwan_latest_status_receipt_projection: Callable[..., tuple[Path, Mapping[str, Any]] | None],
    _stored_cost_scenario: Callable[..., tuple[RecommendationCostScenario | None, str | None]],
    json: ModuleType,
) -> tuple[
    Path | None,
    Mapping[str, Any] | None,
    RecommendationCostScenario | None,
    str | None,
]:
    """Load and validate the immutable receipt referenced by latest status."""

    if payload.get("schema_version") != "daily-recommendation-learning-receipt.v1":
        return None, None, None, None
    receipt_value = payload.get("receipt_path")
    if not isinstance(receipt_value, str) or not receipt_value.strip():
        return (
            None,
            None,
            None,
            f"{source_path}:unverifiable_cost_scenario:latest_status_receipt_missing",
        )
    logical_receipt_path = Path(receipt_value).expanduser().resolve()
    receipt_path = logical_receipt_path
    try:
        receipt_payload = json.loads(receipt_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        projection = _read_banktaiwan_latest_status_receipt_projection(
            payload,
            logical_receipt_path=logical_receipt_path,
            source_path=source_path,
            candidate_relocation_root=candidate_relocation_root,
        )
        if projection is None:
            return (
                None,
                None,
                None,
                f"{source_path}:unverifiable_cost_scenario:latest_status_receipt_unreadable:"
                f"{type(exc).__name__}",
            )
        receipt_path, receipt_payload = projection
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return (
            None,
            None,
            None,
            f"{source_path}:unverifiable_cost_scenario:latest_status_receipt_unreadable:"
            f"{type(exc).__name__}",
        )
    if not isinstance(receipt_payload, Mapping):
        return (
            None,
            None,
            None,
            f"{source_path}:unverifiable_cost_scenario:latest_status_receipt_invalid",
        )
    if str(receipt_payload.get("receipt_path") or "") != str(logical_receipt_path):
        return (
            None,
            None,
            None,
            f"{source_path}:unverifiable_cost_scenario:latest_status_receipt_identity_mismatch",
        )
    receipt_scenario, error = _stored_cost_scenario(
        receipt_payload,
        source_path=receipt_path,
        allow_legacy_marker_missing_freeze=True,
        candidate_relocation_root=candidate_relocation_root,
    )
    if error is not None or receipt_scenario is None:
        return (
            receipt_path,
            receipt_payload,
            None,
            error or f"{source_path}:unverifiable_cost_scenario:latest_status_receipt_lane_missing",
        )
    if receipt_scenario.scenario_hash != scenario.scenario_hash:
        return (
            receipt_path,
            receipt_payload,
            receipt_scenario,
            f"{source_path}:unverifiable_cost_scenario:latest_status_receipt_lane_mismatch",
        )
    if receipt_payload.get("formal_order_allowed") is not False:
        return (
            receipt_path,
            receipt_payload,
            receipt_scenario,
            f"{source_path}:unverifiable_cost_scenario:latest_status_receipt_formal_flag_invalid",
        )
    if receipt_payload.get("shadow_only") is not True:
        return (
            receipt_path,
            receipt_payload,
            receipt_scenario,
            f"{source_path}:unverifiable_cost_scenario:latest_status_receipt_shadow_flag_invalid",
        )
    return receipt_path, receipt_payload, receipt_scenario, None


def _banktaiwan_projection_path_identity(
    path: Path, max_bytes: int,
    *,
    Path: type[Path],
    stat: ModuleType,
) -> tuple[int, ...] | None:
    """只接受無 reparse、無硬連結且大小受限的普通檔案。"""

    if not path.is_absolute() or ".." in path.parts:
        return None
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    current = Path(path.anchor)
    try:
        anchor_info = current.lstat()
    except OSError:
        return None
    if (
        not stat.S_ISDIR(anchor_info.st_mode)
        or stat.S_ISLNK(anchor_info.st_mode)
        or getattr(anchor_info, "st_file_attributes", 0) & reparse_flag
    ):
        return None
    for component in path.parts[1:-1]:
        if component in ("", ".", ".."):
            return None
        current = current / component
        try:
            info = current.lstat()
        except OSError:
            return None
        if (
            not stat.S_ISDIR(info.st_mode)
            or stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & reparse_flag
        ):
            return None
    try:
        info = path.lstat()
    except OSError:
        return None
    if (
        not stat.S_ISREG(info.st_mode)
        or stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & reparse_flag
        or getattr(info, "st_nlink", 1) != 1
        or info.st_size < 0
        or info.st_size > max_bytes
    ):
        return None
    return (
        int(info.st_dev),
        int(info.st_ino),
        int(info.st_mode),
        int(info.st_size),
        int(getattr(info, "st_mtime_ns", int(info.st_mtime * 1_000_000_000))),
        int(getattr(info, "st_ctime_ns", int(info.st_ctime * 1_000_000_000))),
        int(getattr(info, "st_nlink", 1)),
        int(getattr(info, "st_file_attributes", 0)),
    )


def _read_banktaiwan_projection_file(
    path: Path, max_bytes: int,
    *,
    _banktaiwan_projection_path_identity: Callable[..., tuple[int, ...] | None],
    hashlib: ModuleType,
    os: ModuleType,
    stat: ModuleType,
) -> tuple[bytes, str] | None:
    """以 no-follow 開啟方式讀取穩定的普通檔案並回傳其 SHA-256。"""

    before = _banktaiwan_projection_path_identity(path, max_bytes)
    if before is None:
        return None
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError:
        return None
    try:
        opened_before = os.fstat(descriptor)
        opened_identity = (
            int(opened_before.st_dev),
            int(opened_before.st_ino),
            int(opened_before.st_mode),
            int(opened_before.st_size),
            int(getattr(opened_before, "st_mtime_ns", int(opened_before.st_mtime * 1_000_000_000))),
            int(getattr(opened_before, "st_ctime_ns", int(opened_before.st_ctime * 1_000_000_000))),
            int(getattr(opened_before, "st_nlink", 1)),
            int(getattr(opened_before, "st_file_attributes", 0)),
        )
        if not stat.S_ISREG(opened_before.st_mode) or opened_identity != before:
            return None
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            content = handle.read(max_bytes + 1)
        opened_after = os.fstat(descriptor)
        opened_after_identity = (
            int(opened_after.st_dev),
            int(opened_after.st_ino),
            int(opened_after.st_mode),
            int(opened_after.st_size),
            int(getattr(opened_after, "st_mtime_ns", int(opened_after.st_mtime * 1_000_000_000))),
            int(getattr(opened_after, "st_ctime_ns", int(opened_after.st_ctime * 1_000_000_000))),
            int(getattr(opened_after, "st_nlink", 1)),
            int(getattr(opened_after, "st_file_attributes", 0)),
        )
        after = _banktaiwan_projection_path_identity(path, max_bytes)
        if len(content) > max_bytes or opened_after_identity != opened_identity or after != before:
            return None
        return content, hashlib.sha256(content).hexdigest()
    except OSError:
        return None
    finally:
        os.close(descriptor)


def _strict_json_object_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """解析釘選 JSON 時拒絕重複欄位。"""

    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON object contains duplicate keys")
        result[key] = value
    return result


def _strict_json_constant(value: str) -> object:
    """拒絕 JSON 規格外的 NaN 與 Infinity。"""

    raise ValueError(f"JSON contains invalid constant: {value}")


def _json_projection_value_equal(
    left: object, right: object,
    *,
    _json_projection_value_equal: Callable[..., bool],
) -> bool:
    """以 JSON 型別與完整巢狀值比較兩個投影欄位。"""

    if type(left) is not type(right):
        return False
    if isinstance(left, dict) and isinstance(right, dict):
        if left.keys() != right.keys():
            return False
        return all(_json_projection_value_equal(left[key], right[key]) for key in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _json_projection_value_equal(left[index], right[index])
            for index in range(len(left))
        )
    return left == right


def _read_banktaiwan_latest_status_receipt_projection(
    payload: Mapping[str, Any],
    *,
    logical_receipt_path: Path,
    source_path: Path,
    candidate_relocation_root: Path | None,
    BANKTAIWAN_CURRENT_CANDIDATE_ROOT: Path,
    BANKTAIWAN_CURRENT_LATEST_STATUS_PATH: Path,
    BANKTAIWAN_CURRENT_LATEST_STATUS_RECEIPT_PATH: Path,
    BANKTAIWAN_LATEST_STATUS_MIGRATION_PROOF_PATH: Path,
    BANKTAIWAN_LATEST_STATUS_MIGRATION_PROOF_SHA256: str,
    BANKTAIWAN_LEGACY_LATEST_STATUS_RECEIPT_PATH: Path,
    BANKTAIWAN_PINNED_LATEST_STATUS_BYTES: int,
    BANKTAIWAN_PINNED_LATEST_STATUS_SHA256: str,
    BANKTAIWAN_PINNED_RECEIPT_BYTES: int,
    BANKTAIWAN_PINNED_RECEIPT_SHA256: str,
    BANKTAIWAN_RECEIPT_PROJECTION_KEYS: tuple[str, ...],
    BANKTAIWAN_RECEIPT_PROJECTION_KEY_COUNT: int,
    SHADOW_CURRENT_CANDIDATE_ROOT: Path,
    SHADOW_CURRENT_LATEST_STATUS_PATH: Path,
    SHADOW_CURRENT_LATEST_STATUS_RECEIPT_PATH: Path,
    SHADOW_LEGACY_LATEST_STATUS_RECEIPT_PATH: Path,
    SHADOW_PINNED_LATEST_STATUS_BYTES: int,
    SHADOW_PINNED_LATEST_STATUS_SHA256: str,
    SHADOW_PINNED_RECEIPT_BYTES: int,
    SHADOW_PINNED_RECEIPT_SHA256: str,
    _json_projection_value_equal: Callable[..., bool],
    _read_banktaiwan_projection_file: Callable[..., tuple[bytes, str] | None],
    _strict_json_constant: Callable[..., object],
    _strict_json_object_pairs: Callable[..., dict[str, object]],
    json: ModuleType,
) -> tuple[Path, Mapping[str, Any]] | None:
    """只讀取唯一已核准的 D 收據，並要求完整投影到釘選 latest status。"""

    spec: tuple[str, Path, Path, Path, Path, str, int, str, int] | None = None
    for candidate_spec in (
        (
            "FA_Data_Shadow_BankTaiwan",
            BANKTAIWAN_CURRENT_CANDIDATE_ROOT,
            BANKTAIWAN_LEGACY_LATEST_STATUS_RECEIPT_PATH,
            BANKTAIWAN_CURRENT_LATEST_STATUS_RECEIPT_PATH,
            BANKTAIWAN_CURRENT_LATEST_STATUS_PATH,
            BANKTAIWAN_PINNED_LATEST_STATUS_SHA256,
            BANKTAIWAN_PINNED_LATEST_STATUS_BYTES,
            BANKTAIWAN_PINNED_RECEIPT_SHA256,
            BANKTAIWAN_PINNED_RECEIPT_BYTES,
        ),
        (
            "FA_Data_Shadow",
            SHADOW_CURRENT_CANDIDATE_ROOT,
            SHADOW_LEGACY_LATEST_STATUS_RECEIPT_PATH,
            SHADOW_CURRENT_LATEST_STATUS_RECEIPT_PATH,
            SHADOW_CURRENT_LATEST_STATUS_PATH,
            SHADOW_PINNED_LATEST_STATUS_SHA256,
            SHADOW_PINNED_LATEST_STATUS_BYTES,
            SHADOW_PINNED_RECEIPT_SHA256,
            SHADOW_PINNED_RECEIPT_BYTES,
        ),
    ):
        if (
            str(logical_receipt_path) == str(candidate_spec[2])
            and str(source_path) == str(candidate_spec[4])
            and candidate_relocation_root is not None
            and str(candidate_relocation_root) == str(candidate_spec[1])
        ):
            spec = candidate_spec
            break
    if spec is None:
        return None
    (
        proof_root_name,
        _current_root,
        legacy_receipt_path,
        current_receipt_path,
        current_latest_path,
        pinned_latest_sha,
        pinned_latest_bytes,
        pinned_receipt_sha,
        pinned_receipt_bytes,
    ) = spec
    try:
        logical_receipt_path.lstat()
    except FileNotFoundError:
        pass
    except OSError:
        return None
    else:
        return None

    proof = _read_banktaiwan_projection_file(
        BANKTAIWAN_LATEST_STATUS_MIGRATION_PROOF_PATH,
        1024 * 1024,
    )
    latest = _read_banktaiwan_projection_file(
        current_latest_path,
        64 * 1024 * 1024,
    )
    receipt = _read_banktaiwan_projection_file(
        current_receipt_path,
        2 * 1024 * 1024,
    )
    if (
        proof is None
        or proof[1] != BANKTAIWAN_LATEST_STATUS_MIGRATION_PROOF_SHA256
        or latest is None
        or latest[1] != pinned_latest_sha
        or len(latest[0]) != pinned_latest_bytes
        or receipt is None
        or receipt[1] != pinned_receipt_sha
        or len(receipt[0]) != pinned_receipt_bytes
    ):
        return None
    try:
        proof_rows = [
            json.loads(
                line,
                object_pairs_hook=_strict_json_object_pairs,
                parse_constant=_strict_json_constant,
            )
            for line in proof[0].decode("utf-8").splitlines()
            if line.strip()
        ]
        pinned_latest_payload = json.loads(
            latest[0].decode("utf-8"),
            object_pairs_hook=_strict_json_object_pairs,
            parse_constant=_strict_json_constant,
        )
        receipt_payload = json.loads(
            receipt[0].decode("utf-8"),
            object_pairs_hook=_strict_json_object_pairs,
            parse_constant=_strict_json_constant,
        )
    except (UnicodeError, ValueError, TypeError, json.JSONDecodeError):
        return None
    if not isinstance(pinned_latest_payload, Mapping) or not isinstance(receipt_payload, Mapping):
        return None
    migration_matches = [
        row
        for row in proof_rows
        if isinstance(row, Mapping)
        and row.get("Root") == proof_root_name
        and row.get("Relative") == "recommendation_learning\\latest_status.json"
    ]
    if (
        len(migration_matches) != 1
        or migration_matches[0].get("DBytes") != pinned_latest_bytes
        or migration_matches[0].get("FBytes") != pinned_latest_bytes
        or str(migration_matches[0].get("D_SHA256", "")).lower() != pinned_latest_sha
        or str(migration_matches[0].get("F_SHA256", "")).lower() != pinned_latest_sha
        or migration_matches[0].get("Status") != "PASS"
        or not _json_projection_value_equal(dict(payload), pinned_latest_payload)
        or tuple(sorted(receipt_payload)) != tuple(sorted(BANKTAIWAN_RECEIPT_PROJECTION_KEYS))
        or len(BANKTAIWAN_RECEIPT_PROJECTION_KEYS) != BANKTAIWAN_RECEIPT_PROJECTION_KEY_COUNT
        or str(receipt_payload.get("receipt_path") or "") != str(legacy_receipt_path)
    ):
        return None
    for key in BANKTAIWAN_RECEIPT_PROJECTION_KEYS:
        if key not in payload or not _json_projection_value_equal(receipt_payload[key], payload[key]):
            return None
    return current_receipt_path, receipt_payload
