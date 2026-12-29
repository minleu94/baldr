"""Read-only Direct checkpoint provenance and lock custody inspection."""

from __future__ import annotations

from dataclasses import dataclass
import errno
import json
import os
from pathlib import Path
from typing import Any, Mapping

from data_module import portfolio_ml_out_of_core_store as store_module


@dataclass(frozen=True)
class DirectCustodyPorts:
    DIRECT_CHECKPOINT_PROVENANCE_RECOVERY_SCHEMA_VERSION: Any
    DIRECT_LOCK_CUSTODY_INSPECTION_SCHEMA_VERSION: Any
    _classify_direct_checkpoint_provenance: Any
    _direct_computation_dependency_payload: Any
    _file_sha256: Any
    _inspect_direct_owner_metadata: Any
    _inspect_direct_process_custody: Any
    _is_direct_lock_violation: Any
    _os_error_details: Any
    _probe_direct_lock_file: Any
    _read_json: Any
    _sha256_json: Any
    _stable_direct_computation_identity_payload: Any
    inspect_direct_heavy_chain_custody: Any


def inspect_direct_checkpoint_provenance_impl(
    store_root: Path,
    *,
    current_computation_dependencies: Mapping[str, Any] | None = None,
    maintenance_output_dir: Path | None = None,
    ports: DirectCustodyPorts,
) -> dict[str, Any]:
    """只讀分類 Direct checkpoints 並產生安全復原計畫。

    Legacy checkpoint 的缺件不能由目前 process 重新計算後回填；這個
    inspector 只保存檔案 hash 與分類，讓 owner 決定是否另開新的 run identity。
    """
    DIRECT_CHECKPOINT_PROVENANCE_RECOVERY_SCHEMA_VERSION = ports.DIRECT_CHECKPOINT_PROVENANCE_RECOVERY_SCHEMA_VERSION
    _classify_direct_checkpoint_provenance = ports._classify_direct_checkpoint_provenance
    _direct_computation_dependency_payload = ports._direct_computation_dependency_payload
    _file_sha256 = ports._file_sha256
    _read_json = ports._read_json
    _sha256_json = ports._sha256_json
    _stable_direct_computation_identity_payload = ports._stable_direct_computation_identity_payload
    inspect_direct_heavy_chain_custody = ports.inspect_direct_heavy_chain_custody


    root = Path(store_root).expanduser().resolve()
    dependencies = (
        _direct_computation_dependency_payload()
        if current_computation_dependencies is None
        else dict(current_computation_dependencies)
    )
    current_identity = _stable_direct_computation_identity_payload(
        dependencies
    )
    current_identity_hash = _sha256_json(current_identity)
    lock_custody = inspect_direct_heavy_chain_custody(
        root,
        maintenance_output_dir=maintenance_output_dir,
    )
    runs_root = root / "runs"
    records: list[dict[str, Any]] = []
    if runs_root.is_dir():
        run_directories = sorted(
            (
                path
                for path in runs_root.iterdir()
                if path.is_dir() and not path.is_symlink()
            ),
            key=lambda path: path.name,
        )
    else:
        run_directories = []

    for run_directory in run_directories:
        checkpoint_path = run_directory / "checkpoint.json"
        record: dict[str, Any] = {
            "run_id": run_directory.name,
            "checkpoint_path": str(checkpoint_path),
            "checkpoint_file_hash": None,
            "checkpoint_complete": None,
            "completed_year_count": None,
            "manifest_path": str(run_directory / "manifest.json"),
            "manifest_present": False,
            "manifest_file_hash": None,
            "manifest_status": None,
            "manifest_hash_valid": None,
            "manifest_custody_valid": None,
            "manifest_computation_identity_hash": None,
            "checkpoint_provenance_valid": False,
            "checkpoint_resume_allowed": False,
            "resume_allowed": False,
            "full_resume_classification": "checkpoint_not_verified",
            "provenance_classification": "checkpoint_missing",
            "recovery_disposition": (
                "preserve_run_and_do_not_infer_checkpoint_provenance"
            ),
        }
        if not checkpoint_path.is_file():
            records.append(record)
            continue
        try:
            record["checkpoint_file_hash"] = _file_sha256(checkpoint_path)
            payload = _read_json(checkpoint_path)
        except (
            OSError,
            UnicodeError,
            TypeError,
            ValueError,
            json.JSONDecodeError,
        ) as exc:
            record["provenance_classification"] = "checkpoint_unreadable"
            record["recovery_disposition"] = (
                "preserve_bytes_and_require_owner_review"
            )
            record["diagnostic"] = type(exc).__name__
            records.append(record)
            continue

        record["checkpoint_complete"] = payload.get("complete") is True
        completed_years = payload.get("completed_years")
        if isinstance(completed_years, list):
            record["completed_year_count"] = len(completed_years)
        manifest_path = run_directory / "manifest.json"
        if manifest_path.is_file():
            record["manifest_present"] = True
            try:
                record["manifest_file_hash"] = _file_sha256(manifest_path)
            except (OSError, UnicodeError) as exc:
                record["manifest_hash_valid"] = False
                record["manifest_custody_valid"] = False
                record["manifest_diagnostic"] = type(exc).__name__
            else:
                try:
                    manifest = _read_json(manifest_path)
                except (
                    OSError,
                    UnicodeError,
                    TypeError,
                    ValueError,
                    json.JSONDecodeError,
                ) as exc:
                    record["manifest_hash_valid"] = False
                    record["manifest_custody_valid"] = False
                    record["manifest_diagnostic"] = type(exc).__name__
                else:
                    manifest_hash = manifest.get("manifest_hash")
                    manifest_hash_valid = False
                    if isinstance(manifest_hash, str):
                        manifest_body = dict(manifest)
                        manifest_body.pop("manifest_hash", None)
                        manifest_hash_valid = (
                            _sha256_json(manifest_body) == manifest_hash
                        )
                    record["manifest_hash_valid"] = manifest_hash_valid
                    record["manifest_status"] = manifest.get("status")
                    store_identity = manifest.get("store_identity")
                    if isinstance(store_identity, Mapping):
                        manifest_identity = store_identity.get(
                            "computation_identity_hash"
                        )
                        if isinstance(manifest_identity, str):
                            record["manifest_computation_identity_hash"] = (
                                manifest_identity
                            )
                    checkpoint_identity = payload.get(
                        "computation_identity_hash"
                    )
                    manifest_custody_valid = bool(
                        manifest_hash_valid
                        and manifest.get("schema_version")
                        == store_module.STORE_SCHEMA_VERSION
                        and manifest.get("status") == "complete"
                        and manifest.get("run_id") == run_directory.name
                        and isinstance(store_identity, Mapping)
                        and store_identity.get("computation_identity_hash")
                        == checkpoint_identity
                    )
                    if payload.get("complete") is True:
                        manifest_custody_valid = bool(
                            manifest_custody_valid
                            and manifest_hash == payload.get("manifest_hash")
                            and record["manifest_file_hash"]
                            == payload.get("manifest_file_hash")
                        )
                    record["manifest_custody_valid"] = (
                        manifest_custody_valid
                    )

        classification, resume_allowed, disposition = (
            _classify_direct_checkpoint_provenance(
                payload,
                run_id=run_directory.name,
                current_identity_hash=current_identity_hash,
                current_computation_dependencies=dependencies,
            )
        )
        record["checkpoint_provenance_classification"] = classification
        record["checkpoint_provenance_valid"] = resume_allowed
        record["checkpoint_resume_allowed"] = resume_allowed
        full_resume_allowed = bool(resume_allowed)
        full_resume_classification = "eligible_for_owner_reviewed_resume"
        if full_resume_allowed:
            if record["manifest_present"]:
                full_resume_allowed = (
                    record["manifest_custody_valid"] is True
                )
                if not full_resume_allowed:
                    full_resume_classification = "manifest_custody_invalid"
            elif payload.get("complete") is True:
                full_resume_allowed = False
                full_resume_classification = "completed_manifest_missing"
        else:
            full_resume_classification = "checkpoint_provenance_invalid"
        record["resume_allowed"] = full_resume_allowed
        record["full_resume_classification"] = full_resume_classification
        if not full_resume_allowed and resume_allowed:
            record["provenance_classification"] = (
                "manifest_custody_invalid"
            )
            record["recovery_disposition"] = (
                "preserve_checkpoint_and_manifest_bytes_and_require_owner_review"
            )
        else:
            record["provenance_classification"] = classification
            record["recovery_disposition"] = disposition
        records.append(record)

    counts: dict[str, int] = {}
    for record in records:
        classification = str(record["provenance_classification"])
        counts[classification] = counts.get(classification, 0) + 1
    if not records:
        status = "no_checkpoint_found"
    elif counts.get("legacy_missing_computation_provenance", 0):
        status = "blocked_legacy_provenance"
    elif counts.get("computation_identity_drift", 0):
        status = "blocked_computation_identity_drift"
    elif any(not bool(record["resume_allowed"]) for record in records):
        status = "blocked_checkpoint_provenance"
    else:
        status = "ready_for_root_review"

    body: dict[str, Any] = {
        "schema_version": (
            DIRECT_CHECKPOINT_PROVENANCE_RECOVERY_SCHEMA_VERSION
        ),
        "status": status,
        "read_only": True,
        "automatic_recovery_allowed": False,
        "store_root": str(root),
        "current_computation_identity_hash": current_identity_hash,
        "current_computation_identity": current_identity,
        "lock_custody": lock_custody,
        "run_count": len(records),
        "classification_counts": dict(sorted(counts.items())),
        "runs": records,
        "recovery_policy": {
            "legacy_missing_computation_provenance": (
                "retain exact checkpoint and any complete manifest as audit-only; "
                "never attach the current hash"
            ),
            "computation_identity_drift": (
                "stop and review the source change; never resume or replace the "
                "stored identity with the current one"
            ),
            "resumable_current_identity": (
                "only a checkpoint with self-consistent stable identity and "
                "dependency custody may be considered after owner review"
            ),
            "new_run": (
                "for legacy or drifted artifacts, run a fresh bounded Direct "
                "build with the current stable identity after capacity and "
                "process-custody review"
            ),
        },
        "owner_review_requirements": [
            "verify this plan and every checkpoint/manifest file hash",
            "confirm no matching Direct/OOC/release process and no active heavy-chain owner",
            "run a fresh current-contract Direct build in a new run identity",
            "validate the new manifest and checkpoint stable identity before downstream OOC",
            "keep formal_oos_allowed=false, production_alpha_bp=0, and broker_order_allowed=false",
        ],
    }
    return {**body, "plan_hash": _sha256_json(body)}


def inspect_direct_heavy_chain_custody_impl(
    store_root: Path,
    *,
    maintenance_output_dir: Path | None = None,
    ports: DirectCustodyPorts,
) -> dict[str, Any]:
    """唯讀檢查 heavy-chain lock，保留 probe stage 與 OS error 詳情。

    ``_probe_locked_file`` 適合 execution-time fail-closed 判斷，但單一 bool
    無法保留「真的取得 advisory lock 失敗」與「檔案讀取被拒」的證據。
    Recovery plan 因此使用不建立或寫入檔案的 rb → advisory-lock probe，並將
    ``errno``／``winerror`` 原樣保留；read-open denied 只分類為
    ``inspection_permission_unknown``，不推論有 holder。
    """
    DIRECT_LOCK_CUSTODY_INSPECTION_SCHEMA_VERSION = ports.DIRECT_LOCK_CUSTODY_INSPECTION_SCHEMA_VERSION
    _inspect_direct_owner_metadata = ports._inspect_direct_owner_metadata
    _inspect_direct_process_custody = ports._inspect_direct_process_custody
    _os_error_details = ports._os_error_details
    _probe_direct_lock_file = ports._probe_direct_lock_file


    root = Path(store_root).expanduser().resolve()
    release_root = next(
        (
            candidate
            for candidate in (root, *root.parents)
            if candidate.name.casefold() == "release_v4"
        ),
        None,
    )
    if release_root is None:
        return {
            "schema_version": DIRECT_LOCK_CUSTODY_INSPECTION_SCHEMA_VERSION,
            "read_only": True,
            "status": "inspection_permission_unknown",
            "reason": "release_v4_root_unresolved",
            "probe_mode": "rb_then_advisory_lock",
            "canonical_lock": None,
            "owner_metadata": None,
            "maintenance_lock": None,
            "handoff_gates": [],
            "process_scan": _inspect_direct_process_custody(),
        }

    canonical_lock = release_root / ".ml_heavy_chain.lock"
    if maintenance_output_dir is None:
        maintenance_root = (
            release_root / "portfolio_ml_direct_ooc_training_production_v4_v5"
        )
    else:
        maintenance_root = Path(maintenance_output_dir).expanduser().resolve()
    maintenance_lock = maintenance_root / ".ml_direct_chain_maintenance.lock"
    gate_discovery_error: dict[str, Any] | None = None
    try:
        gate_paths = tuple(
            sorted(
                canonical_lock.parent.glob(
                    f"{canonical_lock.name}.handoff.*.lock"
                )
            )
        )
    except OSError as exc:
        gate_paths = ()
        gate_discovery_error = _os_error_details(exc)
    owner_metadata_path = Path(f"{canonical_lock}.owner.json")
    owner_metadata = _inspect_direct_owner_metadata(
        owner_metadata_path,
        lock_path=canonical_lock,
    )
    process_scan = _inspect_direct_process_custody()
    canonical_probe = _probe_direct_lock_file(canonical_lock)
    maintenance_probe = _probe_direct_lock_file(maintenance_lock)
    handoff_probes = [
        _probe_direct_lock_file(path) for path in gate_paths
    ]
    all_probes = [canonical_probe, maintenance_probe, *handoff_probes]
    statuses = {str(probe.get("status")) for probe in all_probes}
    if "probe_file_changed" in statuses:
        status = "probe_file_changed"
    elif gate_discovery_error is not None:
        status = "handoff_gate_enumeration_incomplete"
    elif "lock_violation_observed" in statuses:
        status = "active_lock_observed"
    elif (
        process_scan.get("status") == "matching_process_observed"
        and owner_metadata.get("status") == "owner_process_verified"
    ):
        status = "owner_process_verified"
    elif (
        "inspection_permission_unknown" in statuses
        or process_scan.get("status") == "inspection_permission_unknown"
        or owner_metadata.get("status") == "inspection_permission_unknown"
    ):
        status = "inspection_permission_unknown"
    elif canonical_probe.get("status") == "not_present":
        status = "canonical_lock_not_present"
    else:
        status = "no_active_lock_observed"
    return {
        "schema_version": DIRECT_LOCK_CUSTODY_INSPECTION_SCHEMA_VERSION,
        "read_only": True,
        "status": status,
        "probe_mode": "rb_then_advisory_lock",
        "canonical_lock": canonical_probe,
        "owner_metadata": owner_metadata,
        "maintenance_lock": maintenance_probe,
        "handoff_gate_count": len(handoff_probes),
        "handoff_gates": handoff_probes,
        "handoff_gate_discovery": {
            "status": (
                "incomplete"
                if gate_discovery_error is not None
                else "complete"
            ),
            "pattern": f"{canonical_lock.name}.handoff.*.lock",
            "error": gate_discovery_error,
        },
        "process_scan": process_scan,
    }


def _os_error_details(exc: OSError) -> dict[str, Any]:
    return {
        "type": type(exc).__name__,
        "errno": exc.errno,
        "winerror": getattr(exc, "winerror", None),
        "strerror": exc.strerror,
    }


def _probe_direct_lock_file_impl(path: Path, *, ports: DirectCustodyPorts) -> dict[str, Any]:
    """Probe an existing lock file without creating or mutating it."""
    _file_sha256 = ports._file_sha256
    _is_direct_lock_violation = ports._is_direct_lock_violation
    _os_error_details = ports._os_error_details


    result: dict[str, Any] = {
        "path": str(path),
        "exists": path.is_file(),
        "probe_stage": "existence",
        "status": "not_present",
        "file_hash_before": None,
        "file_hash_after": None,
        "bytes_unchanged": None,
        "read_open": None,
        "lock_acquired": None,
        "errno": None,
        "winerror": None,
    }
    if not result["exists"]:
        return result
    try:
        result["file_hash_before"] = _file_sha256(path)
    except OSError as exc:
        details = _os_error_details(exc)
        result.update(
            {
                "probe_stage": "hash_before",
                "status": "inspection_permission_unknown",
                "hash_before_error": details,
                "errno": details["errno"],
                "winerror": details["winerror"],
            }
        )
        return result
    try:
        # Keep the descriptor read-only.  Windows msvcrt.locking accepts this
        # for the one-byte advisory probe and it avoids turning a read-only
        # diagnostics command into a write-permission test.
        handle = path.open("rb")
    except OSError as exc:
        details = _os_error_details(exc)
        result.update(
            {
                "probe_stage": "read_open",
                "status": "inspection_permission_unknown",
                "read_open": False,
                "read_error": details,
                "errno": details["errno"],
                "winerror": details["winerror"],
            }
        )
        return result
    result["read_open"] = True
    acquired = False
    try:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            flock = getattr(fcntl, "flock", None)
            lock_ex = getattr(fcntl, "LOCK_EX", None)
            lock_nb = getattr(fcntl, "LOCK_NB", None)
            if (
                not callable(flock)
                or not isinstance(lock_ex, int)
                or not isinstance(lock_nb, int)
            ):
                raise OSError("fcntl advisory locking is unavailable")
            flock(handle.fileno(), lock_ex | lock_nb)
        acquired = True
        result.update(
            {
                "probe_stage": "advisory_lock",
                "status": "free_observed",
                "lock_acquired": True,
            }
        )
    except OSError as exc:
        details = _os_error_details(exc)
        result.update(
            {
                "probe_stage": "advisory_lock",
                "status": (
                    "lock_violation_observed"
                    if _is_direct_lock_violation(exc)
                    else "inspection_permission_unknown"
                ),
                "lock_acquired": False,
                "lock_error": details,
                "errno": details["errno"],
                "winerror": details["winerror"],
            }
        )
    finally:
        if acquired:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    flock = getattr(fcntl, "flock", None)
                    lock_un = getattr(fcntl, "LOCK_UN", None)
                    if callable(flock) and isinstance(lock_un, int):
                        flock(handle.fileno(), lock_un)
                    else:
                        raise OSError(
                            "fcntl advisory unlocking is unavailable"
                        )
            except OSError as exc:
                details = _os_error_details(exc)
                result["unlock_error"] = details
                result["errno"] = details["errno"]
                result["winerror"] = details["winerror"]
                result["status"] = "inspection_permission_unknown"
            try:
                handle.close()
            except OSError as exc:
                details = _os_error_details(exc)
                result["close_error"] = details
                result["errno"] = details["errno"]
                result["winerror"] = details["winerror"]
                result["status"] = "inspection_permission_unknown"
        else:
            try:
                handle.close()
            except OSError as exc:
                details = _os_error_details(exc)
                result["close_error"] = details
                result["errno"] = details["errno"]
                result["winerror"] = details["winerror"]
                result["status"] = "inspection_permission_unknown"
    try:
        result["file_hash_after"] = _file_sha256(path)
        result["bytes_unchanged"] = (
            result["file_hash_before"] == result["file_hash_after"]
        )
        if result["bytes_unchanged"] is not True:
            result["status"] = "probe_file_changed"
    except OSError as exc:
        details = _os_error_details(exc)
        result["status"] = "inspection_permission_unknown"
        result["hash_after_error"] = details
        result["errno"] = details["errno"]
        result["winerror"] = details["winerror"]
    return result


def _is_direct_lock_violation(exc: OSError) -> bool:
    winerror = getattr(exc, "winerror", None)
    if winerror in {32, 33}:
        return True
    if isinstance(exc, BlockingIOError):
        return True
    return os.name != "nt" and exc.errno in {
        errno.EACCES,
        errno.EAGAIN,
        errno.EWOULDBLOCK,
    }
