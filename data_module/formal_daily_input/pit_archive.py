"""PIT preopen candidate 不可變封存、atomically write 與讀回驗證。"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from typing import Any

from data_module.formal_daily_input.constants_and_types import (
    FormalDailyInputProducerError,
    PIT_CANDIDATE_ARCHIVE_SCHEMA_VERSION,
    TAIPEI,
)
from data_module.formal_daily_input.io_and_hash_helpers import (
    _aware_datetime,
    _canonical_json,
    _file_hash_or_none,
    _is_sha256,
    _payload_hash,
    _prepare_publication_root,
    _require_temp_path,
    _sha256_bytes,
    _write_immutable_json,
)
from data_module.formal_daily_input.record_validators import _mapping_sequence
from data_module.pit_sector_membership_machine import (
    MACHINE_PIT_PRODUCER_VERSION,
    validate_machine_pit_publication,
)


def _archive_pit_candidate(
    *,
    publication_root: Path,
    pit_result: Mapping[str, object],
    archive_cutoff: datetime | None = None,
    now_provider: Any = None,
) -> dict[str, object]:
    """保存已由 machine consumer 驗證的 PIT candidate 完整 byte custody。

    machine operational publisher 仍只接受 TEMP，避免把候選誤當正式來源。
    這裡另外把 publication、receipt、operational 及 publication 參照的兩份
    official raw bytes 以 create-only 方式保存到 durable publication root；
    archive readback 會直接在 archive 內重驗 raw 與 rows，因此不依賴已結束
    的 TEMP process。這個 archive 仍永遠是 candidate-only，不提升 Formal credit。
    """

    clock = now_provider or datetime
    cutoff = (
        _aware_datetime(archive_cutoff, "archive_cutoff")
        if archive_cutoff is not None
        else None
    )
    if cutoff is not None and clock.now(timezone.utc) >= cutoff:
        raise FormalDailyInputProducerError(
            "PIT durable archive must start before Taipei 08:30 cutoff"
        )
    durable_root = _prepare_publication_root(publication_root)
    publication_path = _pit_candidate_source_path(
        pit_result.get("publication_path"),
        "PIT publication",
    )
    receipt_path = _pit_candidate_source_path(
        pit_result.get("receipt_path"),
        "PIT receipt",
    )
    operational_path = _pit_candidate_source_path(
        pit_result.get("operational_path"),
        "PIT operational publication",
    )
    expected_publication_hash = _pit_candidate_hash(
        pit_result.get("publication_file_hash"),
        "publication_file_hash",
    )
    expected_receipt_hash = _pit_candidate_hash(
        pit_result.get("receipt_file_hash"),
        "receipt_file_hash",
    )
    expected_operational_hash = _pit_candidate_hash(
        pit_result.get("operational_file_hash"),
        "operational_file_hash",
    )
    publication_bytes = _pit_candidate_read_bytes(
        publication_path,
        "PIT publication",
        expected_publication_hash,
    )
    receipt_bytes = _pit_candidate_read_bytes(
        receipt_path,
        "PIT receipt",
        expected_receipt_hash,
    )
    operational_bytes = _pit_candidate_read_bytes(
        operational_path,
        "PIT operational publication",
        expected_operational_hash,
    )
    publication_payload = _pit_candidate_json_bytes(
        publication_bytes,
        "PIT publication",
    )
    publication_content_hash = _pit_candidate_hash(
        publication_payload.get("content_sha256"),
        "publication.content_sha256",
    )
    publication_body = dict(publication_payload)
    publication_body.pop("content_sha256", None)
    if _payload_hash(publication_body) != publication_content_hash:
        raise FormalDailyInputProducerError(
            "PIT publication content hash changed before durable archive"
        )
    if publication_content_hash != _pit_candidate_hash(
        pit_result.get("publication_content_hash"),
        "publication_content_hash",
    ):
        raise FormalDailyInputProducerError(
            "PIT publication content hash does not match producer result"
        )

    effective_from = publication_payload.get("effective_from")
    if not isinstance(effective_from, str) or not effective_from:
        raise FormalDailyInputProducerError(
            "PIT publication effective_from is missing for archive"
        )
    captured_at = _aware_datetime(
        publication_payload.get("captured_at"),
        "PIT publication captured_at",
    )
    if effective_from != captured_at.astimezone(TAIPEI).date().isoformat():
        raise FormalDailyInputProducerError(
            "PIT publication effective_from does not match Taipei capture date"
        )

    # Keep the Windows path bounded; the manifest still records and verifies
    # the complete hashes, so a truncated directory key cannot silently merge
    # two different byte sets.
    archive_key = (
        publication_content_hash[7:23]
        + "-"
        + expected_receipt_hash[7:23]
    )
    archive_dir = durable_root / "pit_candidate_archive" / effective_from / archive_key
    file_specs: list[tuple[str, Path, str, str, bytes]] = [
        (
            "publication",
            publication_path,
            "pit-sector-membership-machine.json",
            expected_publication_hash,
            publication_bytes,
        ),
        ("receipt", receipt_path, "receipt.json", expected_receipt_hash, receipt_bytes),
        (
            "operational",
            operational_path,
            "operational.json",
            expected_operational_hash,
            operational_bytes,
        ),
    ]
    raw_inputs = _mapping_sequence(
        publication_payload.get("raw_inputs"),
        "PIT publication raw_inputs",
    )
    seen_relative_paths = {item[2] for item in file_specs}
    for item in raw_inputs:
        relative_value = item.get("path")
        if not isinstance(relative_value, str) or not relative_value.strip():
            raise FormalDailyInputProducerError(
                "PIT publication raw input path is invalid"
            )
        relative = Path(relative_value)
        if relative.is_absolute() or str(relative) in {"", "."}:
            raise FormalDailyInputProducerError(
                "PIT publication raw input path must be relative"
            )
        source = _pit_candidate_child(publication_path.parent, relative)
        expected_hash = _pit_candidate_hash(
            item.get("content_sha256"),
            "PIT raw input content_sha256",
        )
        raw_bytes = _pit_candidate_read_bytes(
            source,
            "PIT raw input",
            expected_hash,
        )
        archive_relative = relative.as_posix()
        if archive_relative in seen_relative_paths:
            raise FormalDailyInputProducerError(
                "PIT archive contains duplicate relative file paths"
            )
        seen_relative_paths.add(archive_relative)
        market = item.get("market")
        role = (
            "raw:" + market
            if isinstance(market, str) and market.strip()
            else "raw"
        )
        file_specs.append((role, source, archive_relative, expected_hash, raw_bytes))

    file_entries: list[dict[str, object]] = []
    for role, source, relative_path, expected_hash, raw_bytes in file_specs:
        target = _pit_candidate_child(archive_dir, Path(relative_path))
        archive_hash = _sha256_bytes(raw_bytes)
        if archive_hash != expected_hash:
            raise FormalDailyInputProducerError(
                f"PIT archive source hash is invalid:{role}"
            )
        _write_immutable_bytes_or_match(target, raw_bytes, role)
        observed_archive_hash = _file_hash_or_none(target)
        if observed_archive_hash != expected_hash:
            raise FormalDailyInputProducerError(
                f"PIT archive file hash is unavailable:{role}"
            )
        file_entries.append(
            {
                "role": role,
                "relative_path": relative_path,
                "source_path": str(source.resolve()),
                "source_file_hash": expected_hash,
                "archive_file_hash": observed_archive_hash,
                "byte_count": len(raw_bytes),
            }
        )

    manifest_path = archive_dir / "archive_manifest.json"
    if manifest_path.is_file():
        readback = _readback_pit_candidate_archive(manifest_path)
        if readback.get("publication_content_hash") != publication_content_hash:
            raise FormalDailyInputProducerError(
                "existing PIT archive manifest content hash does not match candidate"
            )
        if cutoff is not None and _aware_datetime(
            readback.get("archived_at"), "archive.archived_at"
        ) >= cutoff:
            raise FormalDailyInputProducerError(
                "existing PIT durable archive was persisted at or after Taipei 08:30 cutoff"
            )
        return {
            "schema_version": PIT_CANDIDATE_ARCHIVE_SCHEMA_VERSION,
            "archive_manifest_path": str(manifest_path.resolve()),
            "archive_manifest_file_hash": _file_hash_or_none(manifest_path),
            "archive_root": str(archive_dir.resolve()),
            "archive_readback_verified": True,
            "archive_id": readback.get("archive_id"),
            "publication_content_hash": publication_content_hash,
            "row_count": readback.get("row_count"),
            "candidate_only": True,
            "formal_consumer_compatible": False,
        }

    archived_at = clock.now(timezone.utc)
    if cutoff is not None and archived_at >= cutoff:
        raise FormalDailyInputProducerError(
            "PIT durable archive persistence did not complete before Taipei 08:30 cutoff"
        )
    archive_body: dict[str, object] = {
        "schema_version": PIT_CANDIDATE_ARCHIVE_SCHEMA_VERSION,
        "status": "archived_candidate",
        "input": "pit_sector_membership",
        "archive_id": (
            "pit-candidate:"
            + publication_content_hash[7:]
            + ":"
            + expected_receipt_hash[7:]
        ),
        "archived_at": archived_at.isoformat(),
        "captured_at": publication_payload.get("captured_at"),
        "decision_at": pit_result.get("decision_at"),
        "effective_from": effective_from,
        "capture_id": publication_payload.get("capture_id"),
        "publication_content_hash": publication_content_hash,
        "row_count": publication_payload.get("row_count"),
        "source_ids": [],
        "producer": pit_result.get("producer"),
        "producer_version": pit_result.get("producer_version"),
        "producer_code_sha256": pit_result.get("producer_code_sha256"),
        "consumer": pit_result.get("consumer"),
        "consumer_verified_at_capture": pit_result.get("consumer_verified") is True,
        "archive_independent_of_temp": True,
        "candidate_only": True,
        "formal_consumer_compatible": False,
        "historical_backfill_claimed": False,
        "formal_oos_allowed": False,
        "promotion_eligible": False,
        "broker_order_allowed": False,
        "archive_reason": (
            "exact publication, receipt, operational and official raw bytes were "
            "copied after machine consumer readback; archive readback revalidates "
            "official raw custody and rows without TEMP paths"
        ),
        "files": file_entries,
    }
    # Keep the manifest small and stable: source IDs are already represented by
    # each raw input entry, while the full source registry stays in the exact
    # archived publication bytes.
    archive_body["source_ids"] = sorted(
        str(item.get("source_id"))
        for item in raw_inputs
        if isinstance(item.get("source_id"), str)
    )
    manifest = {**archive_body, "manifest_hash": _payload_hash(archive_body)}
    try:
        _write_immutable_json(manifest_path, manifest)
    except FormalDailyInputProducerError:
        if not manifest_path.is_file():
            raise
        readback = _readback_pit_candidate_archive(manifest_path)
        if readback.get("publication_content_hash") != publication_content_hash:
            raise
    readback = _readback_pit_candidate_archive(manifest_path)
    if cutoff is not None and _aware_datetime(
        readback.get("archived_at"), "archive.archived_at"
    ) >= cutoff:
        raise FormalDailyInputProducerError(
            "PIT durable archive persistence crossed Taipei 08:30 cutoff"
        )
    return {
        "schema_version": PIT_CANDIDATE_ARCHIVE_SCHEMA_VERSION,
        "archive_manifest_path": str(manifest_path.resolve()),
        "archive_manifest_file_hash": _file_hash_or_none(manifest_path),
        "archive_root": str(archive_dir.resolve()),
        "archive_readback_verified": readback.get("status")
        == "durable_candidate_readback_verified",
        "archive_id": readback.get("archive_id"),
        "publication_content_hash": publication_content_hash,
        "row_count": readback.get("row_count"),
        "candidate_only": True,
        "formal_consumer_compatible": False,
    }


def _readback_pit_candidate_archive(
    manifest_path: Path,
    *,
    now: datetime | None = None,
) -> dict[str, object]:
    """從 durable archive 重新驗證 official raw、rows 與三份 envelope。"""

    manifest_file = manifest_path.expanduser().resolve()
    manifest = _pit_candidate_json_file(manifest_file, "PIT archive manifest")
    expected_manifest_hash = _pit_candidate_hash(
        manifest.get("manifest_hash"),
        "PIT archive manifest_hash",
    )
    manifest_body = dict(manifest)
    manifest_body.pop("manifest_hash", None)
    if _payload_hash(manifest_body) != expected_manifest_hash:
        raise FormalDailyInputProducerError("PIT archive manifest hash mismatch")
    expected_fields = {
        "schema_version",
        "status",
        "input",
        "archive_id",
        "archived_at",
        "captured_at",
        "decision_at",
        "effective_from",
        "capture_id",
        "publication_content_hash",
        "row_count",
        "source_ids",
        "producer",
        "producer_version",
        "producer_code_sha256",
        "consumer",
        "consumer_verified_at_capture",
        "archive_independent_of_temp",
        "candidate_only",
        "formal_consumer_compatible",
        "historical_backfill_claimed",
        "formal_oos_allowed",
        "promotion_eligible",
        "broker_order_allowed",
        "archive_reason",
        "files",
        "manifest_hash",
    }
    if set(manifest) != expected_fields:
        raise FormalDailyInputProducerError("PIT archive manifest fields are invalid")
    for field_name, expected in (
        ("schema_version", PIT_CANDIDATE_ARCHIVE_SCHEMA_VERSION),
        ("status", "archived_candidate"),
        ("input", "pit_sector_membership"),
        ("candidate_only", True),
        ("formal_consumer_compatible", False),
        ("historical_backfill_claimed", False),
        ("formal_oos_allowed", False),
        ("promotion_eligible", False),
        ("broker_order_allowed", False),
        ("consumer_verified_at_capture", True),
        ("archive_independent_of_temp", True),
    ):
        if manifest.get(field_name) is not expected if isinstance(expected, bool) else manifest.get(field_name) != expected:
            raise FormalDailyInputProducerError(
                f"PIT archive manifest {field_name} is invalid"
            )
    archive_root = manifest_file.parent
    files = _mapping_sequence(manifest.get("files"), "PIT archive files")
    file_by_role: dict[str, tuple[Path, Mapping[str, object]]] = {}
    for item in files:
        role = item.get("role")
        relative_value = item.get("relative_path")
        if not isinstance(role, str) or not role.strip():
            raise FormalDailyInputProducerError("PIT archive file role is invalid")
        if role in file_by_role:
            raise FormalDailyInputProducerError("PIT archive file roles are duplicated")
        if not isinstance(relative_value, str) or not relative_value.strip():
            raise FormalDailyInputProducerError("PIT archive relative path is invalid")
        target = _pit_candidate_child(archive_root, Path(relative_value))
        try:
            raw = target.read_bytes()
        except OSError as error:
            raise FormalDailyInputProducerError(
                f"PIT archive file is unreadable:{role}"
            ) from error
        expected_hash = _pit_candidate_hash(
            item.get("archive_file_hash"),
            f"PIT archive {role} archive_file_hash",
        )
        source_hash = _pit_candidate_hash(
            item.get("source_file_hash"),
            f"PIT archive {role} source_file_hash",
        )
        if expected_hash != source_hash or _sha256_bytes(raw) != expected_hash:
            raise FormalDailyInputProducerError(
                f"PIT archive file hash mismatch:{role}"
            )
        if item.get("byte_count") != len(raw):
            raise FormalDailyInputProducerError(
                f"PIT archive file byte count mismatch:{role}"
            )
        file_by_role[role] = (target, item)
    required_roles = {"publication", "receipt", "operational"}
    if not required_roles.issubset(file_by_role):
        raise FormalDailyInputProducerError("PIT archive envelope files are incomplete")
    raw_roles = [role for role in file_by_role if role.startswith("raw:")]
    if len(raw_roles) != 2:
        raise FormalDailyInputProducerError("PIT archive official raw files are incomplete")

    publication_path = file_by_role["publication"][0]
    observed_now = _aware_datetime(
        now if now is not None else datetime.now(timezone.utc),
        "PIT archive readback now",
    )
    validation = validate_machine_pit_publication(
        publication_path,
        now=observed_now,
    )
    if validation.publication_content_hash != manifest.get("publication_content_hash"):
        raise FormalDailyInputProducerError(
            "PIT archive publication content hash mismatch"
        )
    if validation.capture_id != manifest.get("capture_id"):
        raise FormalDailyInputProducerError("PIT archive capture_id mismatch")
    if validation.effective_from != manifest.get("effective_from"):
        raise FormalDailyInputProducerError("PIT archive effective_from mismatch")
    if validation.row_count != manifest.get("row_count"):
        raise FormalDailyInputProducerError("PIT archive row_count mismatch")
    if list(validation.source_ids) != manifest.get("source_ids"):
        raise FormalDailyInputProducerError("PIT archive source_ids mismatch")

    receipt_path = file_by_role["receipt"][0]
    receipt = _pit_candidate_json_file(receipt_path, "PIT archive receipt")
    receipt_content_hash = _pit_candidate_hash(
        receipt.get("content_sha256"),
        "PIT archive receipt content_sha256",
    )
    receipt_body = dict(receipt)
    receipt_body.pop("content_sha256", None)
    if _payload_hash(receipt_body) != receipt_content_hash:
        raise FormalDailyInputProducerError("PIT archive receipt content hash mismatch")
    for key, expected_value in (
        ("publication_file_hash", validation.publication_file_hash),
        ("publication_content_hash", validation.publication_content_hash),
        ("capture_id", validation.capture_id),
        ("captured_at", validation.captured_at),
        ("effective_from", validation.effective_from),
        ("row_count", validation.row_count),
        ("source_ids", list(validation.source_ids)),
    ):
        if receipt.get(key) != expected_value:
            raise FormalDailyInputProducerError(
                f"PIT archive receipt {key} mismatch"
            )
    evaluated = _aware_datetime(receipt.get("evaluated_at"), "PIT archive evaluated_at")
    captured = _aware_datetime(receipt.get("captured_at"), "PIT archive captured_at")
    if captured > evaluated or evaluated > observed_now:
        raise FormalDailyInputProducerError("PIT archive receipt time ordering is invalid")
    for key, expected in (
        ("source_custody_verified", True),
        ("rows_rebuilt_from_raw", True),
        ("candidate_only", True),
        ("formal_consumer_compatible", False),
    ):
        if receipt.get(key) is not expected:
            raise FormalDailyInputProducerError(
                f"PIT archive receipt {key} is invalid"
            )

    operational_path = file_by_role["operational"][0]
    operational = _pit_candidate_json_file(
        operational_path,
        "PIT archive operational publication",
    )
    operational_content_hash = _pit_candidate_hash(
        operational.get("content_sha256"),
        "PIT archive operational content_sha256",
    )
    operational_body = dict(operational)
    operational_body.pop("content_sha256", None)
    if _payload_hash(operational_body) != operational_content_hash:
        raise FormalDailyInputProducerError(
            "PIT archive operational content hash mismatch"
        )
    receipt_file_hash = _file_hash_or_none(receipt_path)
    if receipt_file_hash is None:
        raise FormalDailyInputProducerError(
            "PIT archive receipt file hash is unavailable"
        )
    for key, expected_value in (
        ("receipt_file_hash", receipt_file_hash),
        ("receipt_content_hash", receipt_content_hash),
        ("publication_file_hash", validation.publication_file_hash),
        ("publication_content_hash", validation.publication_content_hash),
        ("capture_id", validation.capture_id),
        ("effective_from", validation.effective_from),
        ("row_count", validation.row_count),
        ("source_ids", list(validation.source_ids)),
    ):
        if operational.get(key) != expected_value:
            raise FormalDailyInputProducerError(
                f"PIT archive operational {key} mismatch"
            )
    operational_decision = _aware_datetime(
        operational.get("decision_at"),
        "PIT archive operational decision_at",
    )
    if operational_decision < evaluated or operational_decision < captured:
        raise FormalDailyInputProducerError(
            "PIT archive operational decision precedes source custody"
        )
    return {
        "status": "durable_candidate_readback_verified",
        "schema_version": PIT_CANDIDATE_ARCHIVE_SCHEMA_VERSION,
        "archive_id": manifest.get("archive_id"),
        "manifest_path": str(manifest_file),
        "manifest_hash": expected_manifest_hash,
        "archived_at": _aware_datetime(
            manifest.get("archived_at"), "PIT archive archived_at"
        ).astimezone(timezone.utc).isoformat(),
        "publication_path": str(publication_path),
        "publication_file_hash": validation.publication_file_hash,
        "publication_content_hash": validation.publication_content_hash,
        "receipt_path": str(receipt_path),
        "receipt_file_hash": _file_hash_or_none(receipt_path),
        "operational_path": str(operational_path),
        "operational_file_hash": _file_hash_or_none(operational_path),
        "capture_id": validation.capture_id,
        "captured_at": validation.captured_at,
        "effective_from": validation.effective_from,
        "row_count": validation.row_count,
        "source_ids": list(validation.source_ids),
        "consumer_verified": True,
        "candidate_only": True,
        "formal_consumer_compatible": False,
    }


def _pit_candidate_source_path(value: object, field_name: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise FormalDailyInputProducerError(f"{field_name} path is missing")
    path = Path(value).expanduser().resolve()
    _require_temp_path(path, field_name)
    if not path.is_file():
        raise FormalDailyInputProducerError(f"{field_name} source file is missing")
    return path


def _pit_candidate_hash(value: object, field_name: str) -> str:
    if not _is_sha256(value):
        raise FormalDailyInputProducerError(f"{field_name} must be sha256")
    return str(value)


def _pit_candidate_read_bytes(
    path: Path,
    field_name: str,
    expected_hash: str,
) -> bytes:
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise FormalDailyInputProducerError(
            f"{field_name} source cannot be read"
        ) from error
    if _sha256_bytes(raw) != expected_hash:
        raise FormalDailyInputProducerError(f"{field_name} source hash mismatch")
    return raw


def _pit_candidate_json_bytes(raw: bytes, field_name: str) -> dict[str, object]:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise FormalDailyInputProducerError(f"{field_name} JSON is invalid") from error
    if not isinstance(value, dict):
        raise FormalDailyInputProducerError(f"{field_name} JSON must be an object")
    if raw != (_canonical_json(value) + "\n").encode("utf-8"):
        raise FormalDailyInputProducerError(f"{field_name} JSON is not canonical")
    return {str(key): item for key, item in value.items()}


def _pit_candidate_json_file(path: Path, field_name: str) -> dict[str, object]:
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise FormalDailyInputProducerError(f"{field_name} is unreadable") from error
    return _pit_candidate_json_bytes(raw, field_name)


def _pit_candidate_child(root: Path, relative: Path) -> Path:
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError as error:
        raise FormalDailyInputProducerError(
            "PIT archive custody path escapes its root"
        ) from error
    if candidate == root.resolve():
        raise FormalDailyInputProducerError("PIT archive custody path must name a file")
    return candidate


def _write_immutable_bytes_or_match(path: Path, raw: bytes, role: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        try:
            existing = path.read_bytes()
        except OSError as error:
            raise FormalDailyInputProducerError(
                f"PIT archive existing file cannot be read:{role}"
            ) from error
        if existing != raw:
            raise FormalDailyInputProducerError(
                f"PIT archive existing file differs:{role}"
            )
        return
    try:
        with path.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        _write_immutable_bytes_or_match(path, raw, role)
    except OSError as error:
        raise FormalDailyInputProducerError(
            f"PIT archive file is not writable:{role}"
        ) from error


def _write_immutable_bytes_atomic(path: Path, raw: bytes, role: str) -> None:
    """以 fsync 後的 create-only hard-link 發布 immutable bytes。"""

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        try:
            existing = path.read_bytes()
        except OSError as error:
            raise FormalDailyInputProducerError(
                f"immutable bytes cannot be read:{role}"
            ) from error
        if existing == raw:
            return
        raise FormalDailyInputProducerError(
            f"immutable bytes differ:{role}"
        )
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.stem[:24]}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    temporary = Path(temporary_name)
    descriptor_open = True
    try:
        with os.fdopen(descriptor, "wb") as stream:
            descriptor_open = False
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            try:
                existing = path.read_bytes()
            except OSError as error:
                raise FormalDailyInputProducerError(
                    f"immutable bytes cannot be read after race:{role}"
                ) from error
            if existing != raw:
                raise FormalDailyInputProducerError(
                    f"immutable bytes differ after race:{role}"
                )
    except OSError as error:
        raise FormalDailyInputProducerError(
            f"immutable bytes publication failed:{role}"
        ) from error
    finally:
        if descriptor_open:
            try:
                os.close(descriptor)
            except OSError:
                pass
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        except OSError as error:
            raise FormalDailyInputProducerError(
                f"immutable bytes temporary cleanup failed:{role}"
            ) from error
