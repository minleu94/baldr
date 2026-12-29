"""PIT taxonomy 原始來源封存的唯讀驗證。"""

from __future__ import annotations
from collections.abc import Mapping
from dataclasses import dataclass
import os
from pathlib import Path
import re
from typing import Any, cast


@dataclass(frozen=True)
class CaptureAttemptReadPorts:
    PITTaxonomySourceError: Any
    PIT_TAXONOMY_CAPTURE_ATTEMPT_SCHEMA_VERSION: Any
    PIT_TAXONOMY_CAPTURE_MAX_COMPONENTS: Any
    PIT_TAXONOMY_CAPTURE_MAX_TOTAL_RAW_BYTES: Any
    PIT_TAXONOMY_MAX_SOURCE_BYTES: Any
    _assert_no_link_path: Any
    _decode_json_object: Any
    _proof_file_bytes: Any
    _sha256_bytes: Any
    _verify_capture_attempt_files: Any


def read_pit_taxonomy_capture_attempt(
    attempt_root: Path,
    *,
    verify_complete: bool = False,
    ports: CaptureAttemptReadPorts,
) -> dict[str, object]:
    """唯讀檢查 attempt 的描述檔、已保存 component 與終態；失敗 body 仍可取回。"""

    PITTaxonomySourceError = ports.PITTaxonomySourceError
    PIT_TAXONOMY_CAPTURE_ATTEMPT_SCHEMA_VERSION = ports.PIT_TAXONOMY_CAPTURE_ATTEMPT_SCHEMA_VERSION
    PIT_TAXONOMY_CAPTURE_MAX_COMPONENTS = ports.PIT_TAXONOMY_CAPTURE_MAX_COMPONENTS
    PIT_TAXONOMY_CAPTURE_MAX_TOTAL_RAW_BYTES = ports.PIT_TAXONOMY_CAPTURE_MAX_TOTAL_RAW_BYTES
    PIT_TAXONOMY_MAX_SOURCE_BYTES = ports.PIT_TAXONOMY_MAX_SOURCE_BYTES
    _assert_no_link_path = ports._assert_no_link_path
    _decode_json_object = ports._decode_json_object
    _proof_file_bytes = ports._proof_file_bytes
    _sha256_bytes = ports._sha256_bytes
    _verify_capture_attempt_files = ports._verify_capture_attempt_files

    raw_root = Path(os.path.abspath(str(attempt_root.expanduser())))
    _assert_no_link_path(raw_root, allow_missing=False)
    root = raw_root.resolve(strict=True)
    descriptor_path = root / "attempt_descriptor.json"
    descriptor_raw = _proof_file_bytes(descriptor_path, "capture attempt descriptor", 1024 * 1024)
    descriptor = _decode_json_object(descriptor_raw, "capture attempt descriptor")
    if descriptor.get("schema_version") != PIT_TAXONOMY_CAPTURE_ATTEMPT_SCHEMA_VERSION:
        raise PITTaxonomySourceError("capture attempt descriptor schema is unsupported")
    attempt_id = descriptor.get("attempt_id")
    if root.name != attempt_id or re.fullmatch(r"[0-9a-f]{32}", str(attempt_id)) is None:
        raise PITTaxonomySourceError("capture attempt id/path mismatch")
    components_root = root / "components"
    _assert_no_link_path(components_root, allow_missing=False, confine_to=root)
    discovered_raw = sorted(components_root.glob("*.raw"))
    verified_components: list[dict[str, object]] = []
    aggregate = 0
    for raw_path in discovered_raw:
        metadata_path = raw_path.with_suffix(".metadata.json")
        raw = _proof_file_bytes(raw_path, "capture attempt raw component", PIT_TAXONOMY_MAX_SOURCE_BYTES)
        metadata_raw = _proof_file_bytes(metadata_path, "capture attempt component metadata", 1024 * 1024)
        metadata = _decode_json_object(metadata_raw, "capture attempt component metadata")
        http_metadata = metadata.get("http_metadata")
        if not isinstance(http_metadata, Mapping):
            raise PITTaxonomySourceError("capture attempt component HTTP metadata is missing")
        if metadata.get("source_name") is None:
            raise PITTaxonomySourceError("capture attempt component source name is missing")
        if (
            metadata.get("raw_sha256") != _sha256_bytes(raw)
            or metadata.get("raw_bytes") != len(raw)
        ):
            raise PITTaxonomySourceError("capture attempt raw bytes differ from pinned component metadata")
        aggregate += len(raw)
        verified_components.append(
            {
                "source_name": metadata["source_name"],
                "fetched": metadata.get("fetched"),
                "raw_path": raw_path.relative_to(root).as_posix(),
                "raw_sha256": _sha256_bytes(raw),
                "raw_bytes": len(raw),
                "metadata_path": metadata_path.relative_to(root).as_posix(),
                "metadata_sha256": _sha256_bytes(metadata_raw),
                "http_metadata": dict(http_metadata),
            }
        )
    if len(verified_components) > PIT_TAXONOMY_CAPTURE_MAX_COMPONENTS:
        raise PITTaxonomySourceError("capture attempt component-count limit exceeded")
    if aggregate > PIT_TAXONOMY_CAPTURE_MAX_TOTAL_RAW_BYTES:
        raise PITTaxonomySourceError("capture attempt aggregate raw-byte limit exceeded")
    result_path = root / "capture_result.json"
    result: dict[str, object] = {
        "status": "partial_untrusted",
        "attempt_id": attempt_id,
        "components": verified_components,
        "component_count": len(verified_components),
        "aggregate_raw_bytes": aggregate,
        "descriptor_sha256": _sha256_bytes(descriptor_raw),
    }
    if result_path.is_file():
        _assert_no_link_path(result_path, allow_missing=False, confine_to=root)
        result_raw = _proof_file_bytes(
            result_path, "capture attempt result", 1024 * 1024
        )
        result_value = _decode_json_object(result_raw, "capture attempt result")
        if (
            result_value.get("schema_version")
            != PIT_TAXONOMY_CAPTURE_ATTEMPT_SCHEMA_VERSION
            or result_value.get("attempt_id") != attempt_id
            or result_value.get("capture_date") != descriptor.get("capture_date")
            or result_value.get("status") not in {"success", "failed"}
        ):
            raise PITTaxonomySourceError("capture attempt result id mismatch")
        if result_value.get("descriptor_sha256") != result["descriptor_sha256"]:
            raise PITTaxonomySourceError("capture attempt terminal descriptor hash mismatch")
        terminal_components = result_value.get("components")
        observed_component_pins = [
            {
                "source_name": item["source_name"],
                "fetched": item.get("fetched"),
                "raw_path": item["raw_path"],
                "raw_sha256": item["raw_sha256"],
                "raw_bytes": item["raw_bytes"],
                "metadata_path": item["metadata_path"],
                "metadata_sha256": item["metadata_sha256"],
            }
            for item in verified_components
        ]
        if terminal_components != observed_component_pins:
            raise PITTaxonomySourceError("capture attempt terminal component hashes mismatch")
        if (
            result_value.get("components_saved_count") != len(verified_components)
            or result_value.get("aggregate_raw_bytes") != aggregate
        ):
            raise PITTaxonomySourceError("capture attempt terminal component counts mismatch")
        rejected_value = result_value.get("rejected_components", [])
        if not isinstance(rejected_value, list) or any(
            not isinstance(item, Mapping)
            or not isinstance(item.get("source_name"), str)
            or not isinstance(item.get("reason"), str)
            or isinstance(item.get("bytes_seen"), bool)
            or not isinstance(item.get("bytes_seen"), int)
            or item.get("bytes_seen", -1) < 0
            or item.get("full_body_saved") is not False
            or not isinstance(item.get("truncated"), bool)
            for item in rejected_value
        ):
            raise PITTaxonomySourceError("capture attempt rejected-component diagnostics are invalid")
        result["rejected_components"] = [dict(item) for item in rejected_value]
        result["terminal_result"] = result_value
        result["status"] = str(result_value.get("status"))
    receipt_path = root / "capture_receipt.json"
    if receipt_path.is_file():
        _assert_no_link_path(receipt_path, allow_missing=False, confine_to=root)
        receipt_raw = _proof_file_bytes(receipt_path, "capture attempt receipt", 4 * 1024 * 1024)
        receipt = _decode_json_object(receipt_raw, "capture attempt receipt")
        if receipt.get("attempt_id") != attempt_id:
            raise PITTaxonomySourceError("capture attempt receipt id mismatch")
        result["receipt"] = receipt
        result["receipt_sha256"] = _sha256_bytes(receipt_raw)
        terminal_value = result.get("terminal_result")
        if isinstance(terminal_value, Mapping) and terminal_value.get("receipt_sha256") != result["receipt_sha256"]:
            raise PITTaxonomySourceError("capture attempt terminal receipt hash mismatch")
        _verify_capture_attempt_files(root, descriptor, receipt)
    if verify_complete or result.get("status") == "success":
        if result.get("status") != "success" or "receipt" not in result:
            raise PITTaxonomySourceError("capture attempt is not a successful complete attempt")
        terminal_value = result.get("terminal_result")
        if (
            not isinstance(terminal_value, Mapping)
            or terminal_value.get("receipt_sha256") != result.get("receipt_sha256")
        ):
            raise PITTaxonomySourceError("capture attempt terminal receipt hash mismatch")
        _verify_capture_attempt_files(root, descriptor, cast(Mapping[str, object], result["receipt"]))
    return result
