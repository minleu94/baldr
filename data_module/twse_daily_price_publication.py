"""前瞻 TWSE 日價列的下載投影與 SQLite 發布證據。

此模組只認證本次可追溯的 response → CSV → SQLite 列，不宣稱舊列、缺席列或
交易所發布時間。所有證據都是 opt-in；既有 CSV/SQLite 消費者不依賴本模組。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from io import BytesIO
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import sqlite3
import stat
from typing import Any, Mapping, Sequence, cast
from uuid import uuid4
from data_module.ml_research_output_boundary import (
    _read_bounded_regular_file_no_follow,
    _reject_json_constant,
    _unique_json_object,
)
from data_module.price_change_direction import (
    CHANGE_SIGN_COLUMNS,
    TWSE_DIRECTION_PARSER_ID,
    TWSE_PRICE_PARSER_IDS,
    normalize_twse_change_sign,
)


PROJECTION_SCHEMA_V1 = "twse-daily-price-download-projection.v1"
PUBLICATION_SCHEMA_V1 = "twse-daily-price-sqlite-publication.v1"
_DAILY_PRICE_SOURCE_ID = "twse.mi_index.daily_price"
_HASH_PREFIX = "sha256:"
_MAX_JSON_BYTES = 32 * 1024 * 1024
_MAX_BINDING_EVIDENCE_BYTES = 64 * 1024 * 1024
_MAX_BINDING_PROJECTION_MANIFESTS = 128
_CSV_DTYPES = {
    "日期": str,
    "證券代號": str,
    "股票代號": str,
    "stock_code": str,
    "stock_id": str,
    "date": str,
}


class DailyPriceEvidenceError(ValueError):
    """新列證據不能安全綁定時使用；不代表 CSV/SQLite 更新失敗。"""


@dataclass(frozen=True, slots=True)
class DailyPriceRowEvidenceV1:
    """列級投影證據；SQLite hash 僅涵蓋 projection_columns 指定欄位。"""

    source_date: str
    stock_code: str
    source_id: str
    parser_id: str
    first_observed_at: str
    written_at: str
    source_published_at: None
    raw_response_sha256: str
    custody_receipt_sha256: str
    observation_receipt_sha256: str
    csv_sha256: str
    projection_row_sha256: str
    sqlite_projection_row_sha256: str
    projection_columns: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DailyPriceEvidenceReadResult:
    status: str
    reason_code: str
    row: DailyPriceRowEvidenceV1 | None = None


@dataclass(frozen=True, slots=True)
class _DailyPriceEvidenceReadResultWithScalar:
    status: str
    reason_code: str
    row: DailyPriceRowEvidenceV1 | None = None
    scalar_value: object | None = None


@dataclass(frozen=True, slots=True)
class DailyPriceScalarEvidenceReadResult:
    """單一行情值與其列級證據；值及列 hash 來自同次 SQLite snapshot。"""

    status: str
    reason_code: str
    scalar_column: str | None = None
    scalar_value: object | None = None
    row: DailyPriceRowEvidenceV1 | None = None


def _canonical_json(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256(data: bytes) -> str:
    return _HASH_PREFIX + hashlib.sha256(data).hexdigest()


def _payload_bytes(body: Mapping[str, object]) -> bytes:
    payload = dict(body)
    payload["content_sha256"] = _sha256(_canonical_json(body))
    return _canonical_json(payload) + b"\n"


def _parse_payload(data: bytes, *, schema_version: str) -> dict[str, Any]:
    if not isinstance(data, bytes) or not data or len(data) > _MAX_JSON_BYTES:
        raise DailyPriceEvidenceError("evidence payload size is invalid")
    try:
        payload = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeError, ValueError, json.JSONDecodeError) as exc:
        raise DailyPriceEvidenceError("evidence JSON is invalid") from exc
    if not isinstance(payload, dict):
        raise DailyPriceEvidenceError("evidence JSON must be an object")
    if payload.get("schema_version") != schema_version:
        raise DailyPriceEvidenceError("evidence schema is unsupported")
    declared = payload.get("content_sha256")
    body = {key: value for key, value in payload.items() if key != "content_sha256"}
    if not isinstance(declared, str) or declared != _sha256(_canonical_json(body)):
        raise DailyPriceEvidenceError("evidence content hash mismatch")
    return payload


def _read_evidence_relative(
    root: Path,
    relative: object,
    *,
    maximum_bytes: int = _MAX_JSON_BYTES,
    read_budget: list[int] | None = None,
) -> bytes:
    if not isinstance(relative, str) or not relative or "\\" in relative or ":" in relative:
        raise DailyPriceEvidenceError("evidence relative path is invalid")
    pure = PurePosixPath(relative)
    if pure.is_absolute() or any(part in {"", ".", ".."} for part in pure.parts):
        raise DailyPriceEvidenceError("evidence relative path is not canonical")
    resolved_root = root.expanduser().resolve(strict=True)
    candidate = resolved_root.joinpath(*pure.parts)
    chain: list[tuple[Path, tuple[int, int, int, int]]] = []
    for parent in (candidate, *candidate.parents):
        try:
            info = parent.lstat()
        except OSError as exc:
            raise DailyPriceEvidenceError("evidence path component is unavailable") from exc
        if parent.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
            raise DailyPriceEvidenceError("evidence path contains a link or reparse point")
        chain.append((parent, (info.st_dev, info.st_ino, info.st_mode, getattr(info, "st_file_attributes", 0))))
        if parent == resolved_root:
            break
    if not chain or chain[-1][0] != resolved_root:
        raise DailyPriceEvidenceError("evidence path is not anchored at the configured root")
    try:
        raw = _read_bounded_regular_file_no_follow(
            candidate, maximum_bytes=maximum_bytes
        )
    except (OSError, ValueError) as exc:
        raise DailyPriceEvidenceError("evidence file is not a bounded regular file") from exc
    for path, before in chain:
        try:
            info = path.lstat()
        except OSError as exc:
            raise DailyPriceEvidenceError("evidence path changed during read") from exc
        after = (info.st_dev, info.st_ino, info.st_mode, getattr(info, "st_file_attributes", 0))
        if path.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400 or after != before:
            raise DailyPriceEvidenceError("evidence path changed during read")
    if read_budget is not None:
        read_budget[0] += len(raw)
        if read_budget[0] > _MAX_BINDING_EVIDENCE_BYTES:
            raise DailyPriceEvidenceError("binding evidence byte budget exceeded")
    return raw


def _strict_json_bytes(raw: bytes, *, encoding: str = "utf-8") -> Any:
    try:
        return json.loads(
            raw.decode(encoding),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeError, ValueError, json.JSONDecodeError) as exc:
        raise DailyPriceEvidenceError("evidence JSON is invalid") from exc


def _binding_cache_key(
    *, output: Path, data: Path, database: Path, descriptor: Mapping[str, object]
) -> tuple[object, ...]:
    try:
        output_info = output.stat()
        data_info = data.stat()
        database_info = database.lstat()
    except OSError as exc:
        raise DailyPriceEvidenceError("binding cache roots or database are unavailable") from exc
    if (
        not output.is_dir()
        or not data.is_dir()
        or not stat.S_ISREG(database_info.st_mode)
        or database.is_symlink()
        or getattr(database_info, "st_file_attributes", 0) & 0x400
    ):
        raise DailyPriceEvidenceError("binding cache roots or database are not regular")
    return (
        "twse-daily-price-binding-v1",
        str(output), output_info.st_dev, output_info.st_ino,
        str(data), data_info.st_dev, data_info.st_ino,
        str(database), database_info.st_dev, database_info.st_ino,
        database_info.st_size, database_info.st_mtime_ns,
        descriptor.get("status"), descriptor.get("schema_version"),
        descriptor.get("relative_path"), descriptor.get("sha256"),
    )


_VERIFIED_SOURCE_CACHE_MARKER = object()


def _date_key(value: object) -> str:
    text = str(value or "").strip().replace("-", "").replace("/", "")
    if len(text) != 8 or not text.isdigit():
        raise DailyPriceEvidenceError("source_date must be YYYYMMDD or YYYY-MM-DD")
    try:
        return datetime.strptime(text, "%Y%m%d").strftime("%Y%m%d")
    except ValueError as exc:
        raise DailyPriceEvidenceError("source_date is invalid") from exc


def _aware_timestamp(value: object, *, field: str) -> str:
    if not isinstance(value, str):
        raise DailyPriceEvidenceError(f"{field} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise DailyPriceEvidenceError(f"{field} is invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise DailyPriceEvidenceError(f"{field} must have a timezone")
    return parsed.astimezone(timezone.utc).isoformat()


def _relative_path(root: Path, path: Path) -> str:
    resolved_root = root.expanduser().resolve(strict=True)
    resolved_path = path.expanduser().resolve(strict=True)
    try:
        relative = resolved_path.relative_to(resolved_root)
    except ValueError as exc:
        raise DailyPriceEvidenceError("evidence path escapes its configured root") from exc
    if path.is_symlink() or not resolved_path.is_file():
        raise DailyPriceEvidenceError("evidence file cannot be a symlink or directory")
    return relative.as_posix()


def _resolve_relative_file(root: Path, relative: object) -> Path:
    if not isinstance(relative, str) or not relative or "\\" in relative or ":" in relative:
        raise DailyPriceEvidenceError("relative evidence path is invalid")
    pure = PurePosixPath(relative)
    if pure.is_absolute() or any(part in ("", ".", "..") for part in pure.parts):
        raise DailyPriceEvidenceError("relative evidence path is not canonical")
    resolved_root = root.expanduser().resolve(strict=True)
    candidate = resolved_root.joinpath(*pure.parts)
    if candidate.is_symlink():
        raise DailyPriceEvidenceError("evidence file cannot be a symlink")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(resolved_root)
    except (OSError, ValueError) as exc:
        raise DailyPriceEvidenceError("evidence path is missing or escapes its root") from exc
    if not resolved.is_file():
        raise DailyPriceEvidenceError("evidence path is not a file")
    return resolved


def _create_only(path: Path, data: bytes, *, root: Path) -> None:
    """同 volume hard-link 發布；不支援原子 create-only 時 fail closed。"""

    resolved_root = root.expanduser().resolve(strict=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.parent.resolve(strict=True).relative_to(resolved_root)
    except (OSError, ValueError) as exc:
        raise DailyPriceEvidenceError("evidence publication directory escapes root") from exc
    if path.is_symlink():
        raise DailyPriceEvidenceError("evidence publication target cannot be a symlink")
    if path.exists():
        if path.read_bytes() != data:
            raise DailyPriceEvidenceError("immutable evidence conflict")
        return

    # Keep the scratch basename independent of the target name so long evidence
    # paths remain publishable on Windows installations without long-path support.
    temporary = path.with_name(f".{os.getpid()}.{uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            if path.is_symlink() or path.read_bytes() != data:
                raise DailyPriceEvidenceError("immutable evidence race conflict")
        if path.is_symlink() or path.read_bytes() != data:
            raise DailyPriceEvidenceError("evidence publication readback mismatch")
    except DailyPriceEvidenceError:
        raise
    except OSError as exc:
        raise DailyPriceEvidenceError("atomic create-only evidence publication failed") from exc
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise DailyPriceEvidenceError("evidence temporary cleanup failed") from exc


def _scalar(value: object) -> object:
    """轉成無損、帶型別的 JSON 值；不執行金融運算。"""

    item = getattr(value, "item", None)
    if callable(item):
        try:
            value = item()
        except (TypeError, ValueError):
            pass
    if value is None:
        return ["null"]
    if isinstance(value, bool):
        return ["bool", value]
    if isinstance(value, int):
        return ["integer", str(value)]
    if isinstance(value, float):
        if math.isnan(value):
            return ["null"]
        if math.isinf(value):
            return ["real", "+inf" if value > 0 else "-inf"]
        return ["real", value.hex()]
    if isinstance(value, str):
        return ["text", value]
    try:
        import pandas as pd  # type: ignore[import-untyped]

        missing = pd.isna(value)
        if isinstance(missing, bool) and missing:
            return ["null"]
    except (ImportError, TypeError, ValueError):
        pass
    raise DailyPriceEvidenceError(f"unsupported row value type: {type(value).__name__}")


def _row_hash(record: Mapping[str, object], columns: Sequence[str]) -> str:
    try:
        values = [[column, _scalar(record[column])] for column in columns]
    except KeyError as exc:
        raise DailyPriceEvidenceError(f"row projection misses column: {exc.args[0]}") from exc
    return _sha256(_canonical_json({"columns": list(columns), "values": values}))


def _parse_csv_projection(
    csv_bytes: bytes, source_date: str
) -> tuple[tuple[str, ...], list[dict[str, object]]]:
    import pandas as pd  # type: ignore[import-untyped]

    if not csv_bytes:
        raise DailyPriceEvidenceError("downloaded CSV is empty")
    try:
        frame = pd.read_csv(
            BytesIO(csv_bytes),
            encoding="utf-8-sig",
            dtype=_CSV_DTYPES,
            low_memory=False,
        )
    except Exception as exc:
        raise DailyPriceEvidenceError("downloaded CSV cannot be parsed") from exc
    if frame.empty or "證券代號" not in frame.columns:
        raise DailyPriceEvidenceError("downloaded CSV has no observed stock rows")
    if "日期" in frame.columns:
        dates = {str(value).strip() for value in frame["日期"].dropna()}
        if dates != {source_date}:
            raise DailyPriceEvidenceError("downloaded CSV date differs from response date")
        frame["日期"] = source_date
    else:
        frame.insert(0, "日期", source_date)
    columns = tuple(str(column) for column in frame.columns)
    rows: list[dict[str, object]] = []
    for record in frame.to_dict(orient="records"):
        rows.append({str(key): value for key, value in record.items()})
    return columns, rows


def _read_csv_projection(
    csv_path: Path, source_date: str
) -> tuple[bytes, tuple[str, ...], list[dict[str, object]]]:
    csv_bytes = csv_path.read_bytes()
    columns, rows = _parse_csv_projection(csv_bytes, source_date)
    return csv_bytes, columns, rows


def _serialize_frame_projection(
    frame: Any, source_date: str
) -> tuple[tuple[str, ...], list[dict[str, object]]]:
    """用 DataLoader 寫檔相同的 CSV serializer 建立 parser-frame oracle。"""

    buffer = BytesIO()
    try:
        frame.to_csv(buffer, index=False, encoding="utf-8-sig")
    except Exception as exc:
        raise DailyPriceEvidenceError("in-memory TWSE parser frame cannot be serialized") from exc
    return _parse_csv_projection(buffer.getvalue(), source_date)


def _verify_custody_payload(payload: Mapping[str, object]) -> None:
    body = {key: value for key, value in payload.items() if key != "content_sha256"}
    if payload.get("schema_version") != "official-daily-price-response-capture.v1":
        raise DailyPriceEvidenceError("custody receipt schema is unsupported")
    if payload.get("content_sha256") != _sha256(_canonical_json(body)):
        raise DailyPriceEvidenceError("custody receipt content hash mismatch")


def _validated_custody(
    *,
    output_root: Path,
    source_custody: Mapping[str, object],
    source_payload: Mapping[str, object],
) -> dict[str, object]:
    required = (
        "status",
        "source_id",
        "source_date",
        "raw_response_path",
        "raw_response_sha256",
        "receipt_path",
        "receipt_sha256",
        "observation_receipt_path",
        "observation_receipt_sha256",
        "first_captured_at",
        "captured_at",
    )
    if any(key not in source_custody for key in required):
        raise DailyPriceEvidenceError("TWSE custody diagnostic is incomplete")
    if source_custody.get("status") != "captured":
        raise DailyPriceEvidenceError("TWSE custody diagnostic is not captured")

    raw_path = Path(str(source_custody["raw_response_path"]))
    receipt_path = Path(str(source_custody["receipt_path"]))
    observation_path = Path(str(source_custody["observation_receipt_path"]))
    raw_relative = _relative_path(output_root, raw_path)
    receipt_relative = _relative_path(output_root, receipt_path)
    observation_relative = _relative_path(output_root, observation_path)
    raw_bytes = _resolve_relative_file(output_root, raw_relative).read_bytes()
    receipt_bytes = _resolve_relative_file(output_root, receipt_relative).read_bytes()
    observation_bytes = _resolve_relative_file(output_root, observation_relative).read_bytes()
    raw_hash = _sha256(raw_bytes)
    receipt_hash = _sha256(receipt_bytes)
    observation_hash = _sha256(observation_bytes)
    if raw_hash != source_custody.get("raw_response_sha256"):
        raise DailyPriceEvidenceError("custody raw response hash mismatch")
    if receipt_hash != source_custody.get("receipt_sha256"):
        raise DailyPriceEvidenceError("custody receipt hash mismatch")
    if observation_hash != source_custody.get("observation_receipt_sha256"):
        raise DailyPriceEvidenceError("custody observation hash mismatch")
    try:
        raw_payload = json.loads(raw_bytes.decode("utf-8-sig"))
        first_payload = json.loads(receipt_bytes.decode("utf-8"))
        observation_payload = json.loads(observation_bytes.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise DailyPriceEvidenceError("custody source or receipt JSON is invalid") from exc
    if not isinstance(raw_payload, Mapping):
        raise DailyPriceEvidenceError("custody raw response JSON must be an object")
    try:
        same_source_payload = _canonical_json(raw_payload) == _canonical_json(source_payload)
    except (TypeError, ValueError) as exc:
        raise DailyPriceEvidenceError("parsed TWSE response payload is not canonical JSON") from exc
    if not same_source_payload:
        raise DailyPriceEvidenceError("raw response differs from parsed TWSE response")
    if not isinstance(first_payload, Mapping) or not isinstance(observation_payload, Mapping):
        raise DailyPriceEvidenceError("custody receipt must be an object")
    _verify_custody_payload(first_payload)
    _verify_custody_payload(observation_payload)
    expected_date = datetime.strptime(_date_key(source_custody["source_date"]), "%Y%m%d").date().isoformat()
    for payload in (first_payload, observation_payload):
        if (
            payload.get("source_id") != _DAILY_PRICE_SOURCE_ID
            or payload.get("source_date") != expected_date
            or payload.get("parser_id") not in TWSE_PRICE_PARSER_IDS
            or payload.get("raw_response_sha256") != raw_hash
            or payload.get("formal_source_contract_eligible") is not False
        ):
            raise DailyPriceEvidenceError("custody identity differs from TWSE projection")
    first_observed_at = _aware_timestamp(first_payload.get("captured_at"), field="first_observed_at")
    observed_at = _aware_timestamp(observation_payload.get("captured_at"), field="captured_at")
    if first_observed_at != _aware_timestamp(source_custody.get("first_captured_at"), field="first_captured_at"):
        raise DailyPriceEvidenceError("custody first observation differs from diagnostic")
    if observed_at != _aware_timestamp(source_custody.get("captured_at"), field="captured_at"):
        raise DailyPriceEvidenceError("custody observation differs from diagnostic")
    return {
        "raw_response_relative_path": raw_relative,
        "receipt_relative_path": receipt_relative,
        "observation_receipt_relative_path": observation_relative,
        "raw_response_sha256": raw_hash,
        "receipt_sha256": receipt_hash,
        "observation_receipt_sha256": observation_hash,
        "first_observed_at": first_observed_at,
        "observed_at": observed_at,
        "source_id": _DAILY_PRICE_SOURCE_ID,
        # 首次原件可能由舊 parser 保存；本次投影綁本次 observation 的版本。
        "parser_id": str(observation_payload["parser_id"]),
        "source_date": _date_key(source_custody["source_date"]),
    }


def _verify_direction_projection(
    source_payload: Mapping[str, object],
    rows: Sequence[Mapping[str, object]],
    parser_id: object,
) -> None:
    """v2 方向逐列回綁原回應；v1 依原身分讀取，不重新解釋舊值。"""

    if parser_id not in TWSE_PRICE_PARSER_IDS:
        raise DailyPriceEvidenceError("projection parser is unsupported")
    if parser_id != TWSE_DIRECTION_PARSER_ID:
        return
    tables = source_payload.get("tables")
    if not isinstance(tables, list):
        raise DailyPriceEvidenceError("direction source tables are missing")
    table = next((item for item in tables if isinstance(item, Mapping)
                  and isinstance(item.get("fields"), list)
                  and {"證券代號", "收盤價"}.issubset(item["fields"])), None)
    if table is None:
        raise DailyPriceEvidenceError("direction source price table is missing")
    fields, raw_rows = table["fields"], table.get("data")
    if len(set(fields)) != len(fields) or not isinstance(raw_rows, list):
        raise DailyPriceEvidenceError("direction source table is ambiguous")
    sign_columns = tuple(name for name in CHANGE_SIGN_COLUMNS if name in fields)
    expected: list[tuple[object, tuple[str, ...]]] = []
    for raw_row in raw_rows:
        if not isinstance(raw_row, list) or len(raw_row) != len(fields):
            raise DailyPriceEvidenceError("direction source row shape differs")
        source_row = dict(zip(fields, raw_row))
        code = source_row["證券代號"]
        if isinstance(code, str) and len(code) == 4:
            expected.append((code, tuple(normalize_twse_change_sign(source_row[name])
                                         for name in sign_columns)))
    actual = [(row.get("證券代號"), tuple(
        "" if _is_missing_scalar(row.get(name)) else str(row.get(name))
        for name in sign_columns
    )) for row in rows]
    if actual != expected:
        raise DailyPriceEvidenceError("direction projection differs from raw response")


def create_download_projection_manifest(
    *,
    output_root: str | Path,
    data_root: str | Path,
    csv_path: str | Path,
    source_date: str,
    source_custody: Mapping[str, object],
    source_payload: Mapping[str, object],
    parsed_frame: Any,
) -> dict[str, object]:
    """CSV 寫檔後建立不可變 projection manifest；錯誤由呼叫者降級為 UNKNOWN。"""

    output = Path(output_root).expanduser().resolve(strict=True)
    data = Path(data_root).expanduser().resolve(strict=True)
    csv_file = Path(csv_path)
    csv_relative = _relative_path(data, csv_file)
    normalized_date = _date_key(source_date)
    custody = _validated_custody(
        output_root=output,
        source_custody=source_custody,
        source_payload=source_payload,
    )
    if custody["source_date"] != normalized_date:
        raise DailyPriceEvidenceError("custody date differs from CSV date")
    csv_bytes, columns, rows = _read_csv_projection(csv_file, normalized_date)
    parsed_columns, parsed_rows = _serialize_frame_projection(parsed_frame, normalized_date)
    expected_parser_rows = [
        (
            str(row.get("證券代號")),
            _row_hash(row, parsed_columns),
        )
        for row in parsed_rows
    ]
    actual_csv_rows = [
        (
            str(row.get("證券代號")),
            _row_hash(row, columns),
        )
        for row in rows
    ]
    if parsed_columns != columns or expected_parser_rows != actual_csv_rows:
        raise DailyPriceEvidenceError(
            "written CSV differs from the current TWSE parser frame"
        )
    _verify_direction_projection(source_payload, rows, custody["parser_id"])

    observed_rows: list[dict[str, object]] = []
    for row in rows:
        raw_code = row.get("證券代號")
        if not isinstance(raw_code, str) or not raw_code.strip():
            raise DailyPriceEvidenceError("downloaded CSV contains an invalid stock identity")
        stock_code = raw_code.strip()
        if stock_code != raw_code:
            # 既有 SQLite writer 會正規化代碼；遇到原始代碼與鍵不同時回 UNKNOWN，
            # 不自行創造別名。
            raise DailyPriceEvidenceError("downloaded CSV stock code is not canonical")
        observed_rows.append(
            {
                "source_date": normalized_date,
                "stock_code": stock_code,
                "projection_row_sha256": _row_hash(row, columns),
            }
        )

    body: dict[str, object] = {
        "schema_version": PROJECTION_SCHEMA_V1,
        "source_id": _DAILY_PRICE_SOURCE_ID,
        "parser_id": custody["parser_id"],
        "venue": "twse",
        "source_date": normalized_date,
        "source_published_at": None,
        "first_observed_at": custody["first_observed_at"],
        "observed_at": custody["observed_at"],
        "raw_response_relative_path": custody["raw_response_relative_path"],
        "raw_response_sha256": custody["raw_response_sha256"],
        "custody_receipt_relative_path": custody["receipt_relative_path"],
        "custody_receipt_sha256": custody["receipt_sha256"],
        "observation_receipt_relative_path": custody["observation_receipt_relative_path"],
        "observation_receipt_sha256": custody["observation_receipt_sha256"],
        "csv_relative_path": csv_relative,
        "csv_sha256": _sha256(csv_bytes),
        "projection_columns": list(columns),
        "observed_response_rows": observed_rows,
        "coverage_basis": "keys_observed_in_this_twse_response_only",
    }
    payload = _payload_bytes(body)
    manifest_sha = _sha256(payload)
    manifest_relative = PurePosixPath(
        "scheduled",
        "twse_daily_price_projection",
        normalized_date,
        f"{manifest_sha.removeprefix(_HASH_PREFIX)}.json",
    ).as_posix()
    manifest_path = output.joinpath(*PurePosixPath(manifest_relative).parts)
    _create_only(manifest_path, payload, root=output)
    if _sha256(_resolve_relative_file(output, manifest_relative).read_bytes()) != manifest_sha:
        raise DailyPriceEvidenceError("projection manifest readback hash mismatch")
    return {
        "status": "captured",
        "schema_version": PROJECTION_SCHEMA_V1,
        "source_date": normalized_date,
        "relative_path": manifest_relative,
        "sha256": manifest_sha,
        "capture_id": manifest_sha.removeprefix(_HASH_PREFIX)[:24],
    }


def _load_projection_manifest(
    *,
    output_root: Path,
    data_root: Path,
    descriptor: Mapping[str, object],
    read_budget: list[int] | None = None,
) -> dict[str, Any]:
    if descriptor.get("status") != "captured" or descriptor.get("schema_version") != PROJECTION_SCHEMA_V1:
        raise DailyPriceEvidenceError("projection descriptor is unavailable")
    relative = descriptor.get("relative_path")
    raw = _read_evidence_relative(output_root, relative, read_budget=read_budget)
    if _sha256(raw) != descriptor.get("sha256"):
        raise DailyPriceEvidenceError("projection descriptor hash mismatch")
    payload = _parse_payload(raw, schema_version=PROJECTION_SCHEMA_V1)
    if payload.get("source_id") != _DAILY_PRICE_SOURCE_ID or payload.get("parser_id") not in TWSE_PRICE_PARSER_IDS:
        raise DailyPriceEvidenceError("projection source/parser identity differs")
    if payload.get("source_published_at") is not None:
        raise DailyPriceEvidenceError("source publication time must remain unknown")
    source_date = _date_key(payload.get("source_date"))
    csv_bytes = _read_evidence_relative(
        data_root, payload.get("csv_relative_path"), read_budget=read_budget
    )
    columns, parsed_rows = _parse_csv_projection(csv_bytes, source_date)
    if _sha256(csv_bytes) != payload.get("csv_sha256"):
        raise DailyPriceEvidenceError("downloaded CSV changed after projection")
    if list(columns) != payload.get("projection_columns"):
        raise DailyPriceEvidenceError("projection CSV columns differ")
    expected_rows = payload.get("observed_response_rows")
    actual_rows: list[dict[str, object]] = []
    for row in parsed_rows:
        code = row.get("證券代號")
        if not isinstance(code, str) or not code.strip() or code != code.strip():
            raise DailyPriceEvidenceError("projection CSV contains invalid identity")
        actual_rows.append(
            {
                "source_date": source_date,
                "stock_code": code,
                "projection_row_sha256": _row_hash(row, columns),
            }
        )
    if actual_rows != expected_rows:
        raise DailyPriceEvidenceError("projection parsed row hashes differ")
    custody_files = (
        ("raw_response_relative_path", "raw_response_sha256"),
        ("custody_receipt_relative_path", "custody_receipt_sha256"),
        ("observation_receipt_relative_path", "observation_receipt_sha256"),
    )
    for path_field, hash_field in custody_files:
        custody_bytes = _read_evidence_relative(
            output_root, payload.get(path_field), read_budget=read_budget
        )
        if _sha256(custody_bytes) != payload.get(hash_field):
            raise DailyPriceEvidenceError(f"custody file changed: {path_field}")
    receipt_captured_at: dict[str, str] = {}
    for path_field in ("custody_receipt_relative_path", "observation_receipt_relative_path"):
        try:
            receipt_raw = _read_evidence_relative(
                output_root, payload.get(path_field), read_budget=read_budget
            )
            receipt_value = _strict_json_bytes(receipt_raw)
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
            raise DailyPriceEvidenceError("custody receipt cannot be parsed") from exc
        if not isinstance(receipt_value, Mapping):
            raise DailyPriceEvidenceError("custody receipt is not an object")
        _verify_custody_payload(receipt_value)
        if (
            receipt_value.get("source_id") != _DAILY_PRICE_SOURCE_ID
            or receipt_value.get("source_date") != datetime.strptime(source_date, "%Y%m%d").date().isoformat()
            or receipt_value.get("raw_response_sha256") != payload.get("raw_response_sha256")
            or receipt_value.get("parser_id") not in TWSE_PRICE_PARSER_IDS
            or (path_field == "observation_receipt_relative_path"
                and receipt_value.get("parser_id") != payload.get("parser_id"))
        ):
            raise DailyPriceEvidenceError("custody receipt identity differs")
        receipt_captured_at[path_field] = _aware_timestamp(
            receipt_value.get("captured_at"), field="captured_at"
        )
    try:
        raw_source = _strict_json_bytes(
            _read_evidence_relative(
                output_root, payload.get("raw_response_relative_path"),
                read_budget=read_budget,
            ),
            encoding="utf-8-sig",
        )
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        raise DailyPriceEvidenceError("direction raw response cannot be parsed") from exc
    if not isinstance(raw_source, Mapping):
        raise DailyPriceEvidenceError("direction raw response is not an object")
    _verify_direction_projection(raw_source, parsed_rows, payload.get("parser_id"))
    first_observed_at = _aware_timestamp(
        payload.get("first_observed_at"), field="first_observed_at"
    )
    observed_at = _aware_timestamp(payload.get("observed_at"), field="observed_at")
    if first_observed_at != receipt_captured_at["custody_receipt_relative_path"]:
        raise DailyPriceEvidenceError("manifest first observation differs from custody receipt")
    if observed_at != receipt_captured_at["observation_receipt_relative_path"]:
        raise DailyPriceEvidenceError("manifest observation differs from observation receipt")
    if datetime.fromisoformat(observed_at) < datetime.fromisoformat(first_observed_at):
        raise DailyPriceEvidenceError("manifest observation precedes first observation")
    payload["first_observed_at"] = first_observed_at
    payload["observed_at"] = observed_at
    return payload


def _frame_key_counts(frame: Any, *, source_date: str) -> tuple[Counter[tuple[str, str]], dict[tuple[str, str], dict[str, object]]]:
    counts: Counter[tuple[str, str]] = Counter()
    rows: dict[tuple[str, str], dict[str, object]] = {}
    if frame is None or getattr(frame, "empty", True):
        return counts, rows
    for record in frame.to_dict(orient="records"):
        raw_date = record.get("日期")
        raw_code = record.get("證券代號")
        if raw_date is None or raw_code is None:
            continue
        date_value = _date_key(raw_date)
        if date_value != source_date:
            continue
        code = str(raw_code)
        key = (date_value, code)
        counts[key] += 1
        rows[key] = {str(name): value for name, value in record.items()}
    return counts, rows


def _values_equal_for_sqlite(expected: object, actual: object) -> bool:
    if _is_missing_scalar(expected):
        return actual is None
    item = getattr(expected, "item", None)
    if callable(item):
        try:
            expected = item()
        except (TypeError, ValueError):
            pass
    if isinstance(expected, bool) or isinstance(actual, bool):
        return isinstance(expected, bool) and isinstance(actual, bool) and expected is actual
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if isinstance(expected, float) and math.isnan(expected):
            return actual is None
        if isinstance(actual, float) and math.isnan(actual):
            return False
        try:
            return Decimal(str(expected)) == Decimal(str(actual))
        except (InvalidOperation, ValueError):
            return False
    return expected == actual


def _values_equal_in_merged_frame(expected: object, actual: object) -> bool:
    """只允許缺值一致或精確等值的數字型別轉換，不改變來源 hash。"""

    if _is_missing_scalar(expected) or _is_missing_scalar(actual):
        return _is_missing_scalar(expected) and _is_missing_scalar(actual)
    return _values_equal_for_sqlite(expected, actual)


def _is_missing_scalar(value: object) -> bool:
    if value is None:
        return True
    try:
        import pandas as pd  # type: ignore[import-untyped]

        missing = pd.isna(value)
        if not hasattr(missing, "__len__"):
            return bool(missing)
    except (ImportError, TypeError, ValueError):
        pass
    return False


def _sqlite_snapshot(
    connection: sqlite3.Connection,
    *,
    table: str,
    source_date: str,
    stock_code: str,
    columns: Sequence[str],
) -> tuple[dict[str, object], str] | None:
    if any(not column or '"' in column for column in columns):
        raise DailyPriceEvidenceError("projection column is invalid")
    quoted = ", ".join(f'"{column}"' for column in columns)
    types = ", ".join(f'typeof("{column}")' for column in columns)
    query = (
        f'SELECT {quoted}, {types} FROM "{table}" '
        'WHERE "日期"=? AND "證券代號"=?'
    )
    rows = connection.execute(query, (source_date, stock_code)).fetchall()
    if len(rows) != 1:
        return None
    values: dict[str, object] = {}
    typed_values: list[list[object]] = []
    value_count = len(columns)
    for index, column in enumerate(columns):
        actual_type = str(rows[0][value_count + index])
        actual_value = rows[0][index]
        values[column] = actual_value
        typed_values.append([column, actual_type, _scalar(actual_value)])
    digest = _sha256(_canonical_json({"columns": list(columns), "values": typed_values}))
    return values, digest


def _atomic_row_readback(
    *, database_path: Path, source_date: str, stock_code: str, columns: Sequence[str]
) -> tuple[dict[str, object], str] | None:
    supplied_path = database_path.expanduser()
    if supplied_path.is_symlink():
        raise DailyPriceEvidenceError("SQLite database cannot be a symlink")
    path = supplied_path.resolve(strict=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("BEGIN")
        record = _sqlite_snapshot(
            connection,
            table="daily_prices",
            source_date=source_date,
            stock_code=stock_code,
            columns=columns,
        )
        connection.commit()
        return record
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _atomic_row_readback_readonly(
    *, database_path: Path, source_date: str, stock_code: str, columns: Sequence[str]
) -> tuple[dict[str, object], str] | None:
    """以唯讀 SQLite URI 在單一交易中讀取列值及 projection hash。"""

    supplied_path = database_path.expanduser()
    if supplied_path.is_symlink():
        raise DailyPriceEvidenceError("SQLite database cannot be a symlink")
    path = supplied_path.resolve(strict=True)
    connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA query_only = ON")
        connection.execute("BEGIN")
        return _sqlite_snapshot(
            connection,
            table="daily_prices",
            source_date=source_date,
            stock_code=stock_code,
            columns=columns,
        )
    finally:
        if connection.in_transaction:
            connection.rollback()
        connection.close()


def publish_sqlite_row_evidence(
    *,
    output_root: str | Path,
    data_root: str | Path,
    database_path: str | Path,
    source_diagnostics: Sequence[Mapping[str, object]],
    merged_frame: Any,
    written_at: datetime | None = None,
) -> dict[str, object]:
    """在既有 SQLite commit 後 readback；只為無歧義且值相符的列發布。"""

    has_projection_candidate = any(
        isinstance(diagnostic, Mapping)
        and bool(diagnostic.get("date") or diagnostic.get("source_date"))
        and isinstance(diagnostic.get("row_projection_manifest"), Mapping)
        for diagnostic in source_diagnostics
    )
    if not has_projection_candidate:
        return {"status": "unknown", "reason_code": "producer_manifest_missing"}

    output = Path(output_root).expanduser().resolve(strict=True)
    data = Path(data_root).expanduser().resolve(strict=True)
    supplied_database = Path(database_path).expanduser()
    if supplied_database.is_symlink():
        return {"status": "unknown", "reason_code": "database_path_unavailable"}
    database = supplied_database.resolve(strict=True)
    completed_at = written_at or datetime.now(timezone.utc)
    written_timestamp = _aware_timestamp(completed_at.isoformat(), field="written_at")

    # 不使用本地檔案掃描補證據；只有本次 producer stdout 明確傳來的 descriptor 可用。
    descriptors: list[tuple[dict[str, object], dict[str, Any]]] = []
    for diagnostic in source_diagnostics:
        date_value = diagnostic.get("date") or diagnostic.get("source_date")
        projection = diagnostic.get("row_projection_manifest")
        if not isinstance(projection, Mapping) or not date_value:
            continue
        projection_mapping = cast(Mapping[str, object], projection)
        try:
            manifest = _load_projection_manifest(
                output_root=output,
                data_root=data,
                descriptor=projection_mapping,
            )
        except (DailyPriceEvidenceError, OSError):
            continue
        if datetime.fromisoformat(written_timestamp) < datetime.fromisoformat(
            str(manifest["observed_at"])
        ):
            return {
                "status": "unknown",
                "reason_code": "publication_written_before_source_available",
            }
        normalized = _date_key(date_value)
        if normalized != _date_key(manifest.get("source_date")):
            continue
        descriptors.append((dict(projection_mapping), manifest))

    if not descriptors:
        return {"status": "unknown", "reason_code": "producer_manifest_missing"}

    candidate_rows: list[dict[str, object]] = []
    manifest_paths: dict[str, dict[str, object]] = {}
    for descriptor, manifest in descriptors:
        source_date = _date_key(manifest.get("source_date"))
        counts, frame_rows = _frame_key_counts(merged_frame, source_date=source_date)
        projection_columns = manifest.get("projection_columns")
        observed_rows = manifest.get("observed_response_rows")
        if (
            not isinstance(projection_columns, list)
            or not all(isinstance(column, str) for column in projection_columns)
            or not isinstance(observed_rows, list)
        ):
            continue
        try:
            csv_bytes = _read_evidence_relative(data, manifest.get("csv_relative_path"))
            if _sha256(csv_bytes) != manifest.get("csv_sha256"):
                continue
            source_columns, source_rows = _parse_csv_projection(csv_bytes, source_date)
            if list(source_columns) != projection_columns:
                continue
            source_counts = Counter(str(row.get("證券代號") or "") for row in source_rows)
            source_by_code = {str(row.get("證券代號") or ""): row for row in source_rows}
        except (DailyPriceEvidenceError, OSError, ValueError):
            continue
        manifest_paths[str(descriptor["relative_path"])] = dict(descriptor)
        for observed in observed_rows:
            if not isinstance(observed, Mapping):
                continue
            source_date_value = _date_key(observed.get("source_date"))
            stock_code = observed.get("stock_code")
            projection_hash = observed.get("projection_row_sha256")
            if not isinstance(stock_code, str) or not stock_code:
                continue
            key = (source_date_value, stock_code)
            # TWSE/TPEX 或同來源出現重複鍵時，不推定該列屬於任何單一來源。
            if counts.get(key, 0) != 1:
                continue
            frame_row = frame_rows.get(key)
            source_row = source_by_code.get(stock_code)
            if frame_row is None or source_row is None or source_counts[stock_code] != 1:
                continue
            if any(column not in frame_row or column not in source_row for column in projection_columns):
                continue
            try:
                if _row_hash(source_row, projection_columns) != projection_hash:
                    continue
                if any(
                    not _values_equal_in_merged_frame(source_row.get(column), frame_row.get(column))
                    for column in projection_columns
                ):
                    continue
                db_row = _atomic_row_readback(
                    database_path=database,
                    source_date=source_date_value,
                    stock_code=stock_code,
                    columns=projection_columns,
                )
            except (DailyPriceEvidenceError, OSError, sqlite3.Error):
                continue
            if db_row is None:
                continue
            actual_values, sqlite_hash = db_row
            if any(
                not _values_equal_for_sqlite(frame_row.get(column), actual_values.get(column))
                for column in projection_columns
            ):
                continue
            candidate_rows.append(
                {
                    "source_date": source_date_value,
                    "stock_code": stock_code,
                    "source_id": str(manifest["source_id"]),
                    "parser_id": str(manifest["parser_id"]),
                    "first_observed_at": str(manifest["first_observed_at"]),
                    "written_at": written_timestamp,
                    "source_published_at": None,
                    "raw_response_sha256": str(manifest["raw_response_sha256"]),
                    "custody_receipt_sha256": str(manifest["custody_receipt_sha256"]),
                    "observation_receipt_sha256": str(manifest["observation_receipt_sha256"]),
                    "csv_sha256": str(manifest["csv_sha256"]),
                    "projection_row_sha256": str(projection_hash),
                    "sqlite_projection_row_sha256": sqlite_hash,
                    "projection_columns": projection_columns,
                    "projection_manifest_relative_path": descriptor["relative_path"],
                    "projection_manifest_sha256": descriptor["sha256"],
                }
            )

    candidate_rows.sort(key=lambda row: (str(row["source_date"]), str(row["stock_code"])))
    keys = [(row["source_date"], row["stock_code"]) for row in candidate_rows]
    if not candidate_rows:
        return {"status": "unknown", "reason_code": "no_unambiguous_readback_rows"}
    if len(keys) != len(set(keys)):
        return {"status": "unknown", "reason_code": "duplicate_projection_identity"}

    body: dict[str, object] = {
        "schema_version": PUBLICATION_SCHEMA_V1,
        "source_id": _DAILY_PRICE_SOURCE_ID,
        "source_published_at": None,
        "written_at": written_timestamp,
        "database_relative_path": _relative_path(data, database),
        "projection_manifests": [manifest_paths[key] for key in sorted(manifest_paths)],
        "coverage_basis": "keys_observed_in_this_twse_response_only",
        "rows": candidate_rows,
    }
    payload = _payload_bytes(body)
    publication_sha = _sha256(payload)
    relative = PurePosixPath(
        "scheduled",
        "twse_daily_price_sqlite_publication",
        publication_sha.removeprefix(_HASH_PREFIX)[:2],
        f"{publication_sha.removeprefix(_HASH_PREFIX)}.json",
    ).as_posix()
    path = output.joinpath(*PurePosixPath(relative).parts)
    try:
        _create_only(path, payload, root=output)
    except (DailyPriceEvidenceError, OSError):
        return {"status": "unknown", "reason_code": "publication_failed"}
    if _sha256(_resolve_relative_file(output, relative).read_bytes()) != publication_sha:
        return {"status": "unknown", "reason_code": "publication_readback_mismatch"}
    return {
        "status": "captured",
        "schema_version": PUBLICATION_SCHEMA_V1,
        "relative_path": relative,
        "sha256": publication_sha,
        "row_count": len(candidate_rows),
    }


def _read_sqlite_daily_price_evidence(
    *,
    output_root: str | Path,
    data_root: str | Path,
    database_path: str | Path,
    descriptor: Mapping[str, object] | None,
    source_date: str,
    stock_code: str,
    scalar_column: str | None,
) -> _DailyPriceEvidenceReadResultWithScalar:
    """內部共用嚴格讀取流程；scalar 與列 hash 使用同一唯讀 SQLite 交易。"""

    if not isinstance(descriptor, Mapping):
        return _DailyPriceEvidenceReadResultWithScalar("unknown", "publication_descriptor_missing")
    if descriptor.get("status") != "captured" or descriptor.get("schema_version") != PUBLICATION_SCHEMA_V1:
        return _DailyPriceEvidenceReadResultWithScalar("unknown", "publication_descriptor_unavailable")
    try:
        output = Path(output_root).expanduser().resolve(strict=True)
        data = Path(data_root).expanduser().resolve(strict=True)
        supplied_database = Path(database_path).expanduser()
        if supplied_database.is_symlink():
            raise DailyPriceEvidenceError("SQLite database cannot be a symlink")
        database = supplied_database.resolve(strict=True)
        publication_path = _resolve_relative_file(output, descriptor.get("relative_path"))
        raw = publication_path.read_bytes()
        if _sha256(raw) != descriptor.get("sha256"):
            raise DailyPriceEvidenceError("publication descriptor hash mismatch")
        payload = _parse_payload(raw, schema_version=PUBLICATION_SCHEMA_V1)
        if payload.get("source_published_at") is not None:
            raise DailyPriceEvidenceError("source publication time must remain unknown")
        if _resolve_relative_file(data, payload.get("database_relative_path")) != database:
            raise DailyPriceEvidenceError("publication database identity differs")
        written_at = _aware_timestamp(payload.get("written_at"), field="written_at")
        projection_descriptors = payload.get("projection_manifests")
        if not isinstance(projection_descriptors, list):
            raise DailyPriceEvidenceError("projection manifest references are invalid")
        projection_cache: dict[str, dict[str, Any]] = {}
        for projection in projection_descriptors:
            if not isinstance(projection, Mapping):
                raise DailyPriceEvidenceError("projection manifest reference is invalid")
            manifest = _load_projection_manifest(
                output_root=output,
                data_root=data,
                descriptor=projection,
            )
            projection_cache[str(projection.get("relative_path"))] = manifest
        rows = payload.get("rows")
        if not isinstance(rows, list):
            raise DailyPriceEvidenceError("published rows are invalid")
        wanted_date = _date_key(source_date)
        wanted_code = str(stock_code)
        selected = [
            row for row in rows
            if isinstance(row, Mapping)
            and row.get("source_date") == wanted_date
            and row.get("stock_code") == wanted_code
        ]
        if not selected:
            return _DailyPriceEvidenceReadResultWithScalar("unknown", "key_not_observed")
        if len(selected) != 1:
            raise DailyPriceEvidenceError("published row identity is duplicated")
        row = selected[0]
        relative_manifest = row.get("projection_manifest_relative_path")
        projected_manifest = projection_cache.get(str(relative_manifest))
        if projected_manifest is None:
            raise DailyPriceEvidenceError("row projection manifest is not referenced")
        if row.get("projection_manifest_sha256") != next(
            (
                item.get("sha256")
                for item in projection_descriptors
                if isinstance(item, Mapping) and item.get("relative_path") == relative_manifest
            ),
            None,
        ):
            raise DailyPriceEvidenceError("row projection manifest hash differs")
        expected_projection = next(
            (
                item for item in projected_manifest.get("observed_response_rows", [])
                if isinstance(item, Mapping)
                and item.get("source_date") == wanted_date
                and item.get("stock_code") == wanted_code
            ),
            None,
        )
        if not isinstance(expected_projection, Mapping):
            raise DailyPriceEvidenceError("published row was not observed in CSV")
        if row.get("projection_row_sha256") != expected_projection.get("projection_row_sha256"):
            raise DailyPriceEvidenceError("published projection row hash differs")
        columns = row.get("projection_columns")
        if not isinstance(columns, list) or not all(isinstance(item, str) for item in columns):
            raise DailyPriceEvidenceError("published projection columns are invalid")
        if columns != projected_manifest.get("projection_columns"):
            raise DailyPriceEvidenceError("published projection columns differ from CSV")
        if scalar_column is not None and (
            not isinstance(scalar_column, str)
            or not scalar_column
            or scalar_column not in columns
        ):
            raise DailyPriceEvidenceError("requested scalar column is not attested")
        actual = _atomic_row_readback_readonly(
            database_path=database,
            source_date=wanted_date,
            stock_code=wanted_code,
            columns=columns,
        )
        if actual is None:
            raise DailyPriceEvidenceError("SQLite row is missing")
        actual_values, actual_hash = actual
        if actual_hash != row.get("sqlite_projection_row_sha256"):
            raise DailyPriceEvidenceError("SQLite row drift")
        row_first_observed_at = _aware_timestamp(
            row.get("first_observed_at"), field="first_observed_at"
        )
        selected_first_observed_at = _aware_timestamp(
            projected_manifest.get("first_observed_at"), field="first_observed_at"
        )
        if row_first_observed_at != selected_first_observed_at:
            raise DailyPriceEvidenceError("published first observed time differs")
        if datetime.fromisoformat(written_at) < datetime.fromisoformat(
            _aware_timestamp(projected_manifest.get("observed_at"), field="observed_at")
        ):
            raise DailyPriceEvidenceError("publication written before source available")
        if (
            row.get("source_id") != _DAILY_PRICE_SOURCE_ID
            or row.get("parser_id") != projected_manifest.get("parser_id")
            or row.get("raw_response_sha256") != projected_manifest.get("raw_response_sha256")
            or row.get("custody_receipt_sha256") != projected_manifest.get("custody_receipt_sha256")
            or row.get("observation_receipt_sha256") != projected_manifest.get("observation_receipt_sha256")
            or row.get("csv_sha256") != projected_manifest.get("csv_sha256")
            or row.get("source_published_at") is not None
            or row.get("written_at") != written_at
        ):
            raise DailyPriceEvidenceError("published row provenance differs")
        result = DailyPriceRowEvidenceV1(
            source_date=wanted_date,
            stock_code=wanted_code,
            source_id=_DAILY_PRICE_SOURCE_ID,
            parser_id=str(projected_manifest["parser_id"]),
            first_observed_at=row_first_observed_at,
            written_at=written_at,
            source_published_at=None,
            raw_response_sha256=str(row["raw_response_sha256"]),
            custody_receipt_sha256=str(row["custody_receipt_sha256"]),
            observation_receipt_sha256=str(row["observation_receipt_sha256"]),
            csv_sha256=str(row["csv_sha256"]),
            projection_row_sha256=str(row["projection_row_sha256"]),
            sqlite_projection_row_sha256=actual_hash,
            projection_columns=tuple(columns),
        )
        return _DailyPriceEvidenceReadResultWithScalar(
            "attested",
            "ok",
            result,
            actual_values.get(scalar_column) if scalar_column is not None else None,
        )
    except (DailyPriceEvidenceError, OSError, sqlite3.Error, ValueError, TypeError, KeyError) as exc:
        message = str(exc).casefold()
        if "sqlite row drift" in message:
            reason_code = "sqlite_row_drift"
        elif "downloaded csv changed" in message:
            reason_code = "csv_changed"
        elif (
            "manifest first observation differs" in message
            or "manifest observation differs" in message
            or "manifest observation precedes" in message
        ):
            reason_code = "manifest_clock_mismatch"
        elif "custody file changed" in message or "custody receipt" in message:
            reason_code = "custody_evidence_changed"
        elif "published first observed time differs" in message:
            reason_code = "first_observed_at_mismatch"
        elif "publication written before source available" in message:
            reason_code = "publication_written_before_source_available"
        elif "requested scalar column" in message:
            reason_code = "scalar_not_attested"
        else:
            reason_code = "evidence_validation_failed"
        return _DailyPriceEvidenceReadResultWithScalar("unknown", reason_code)


def read_sqlite_daily_price_evidence(
    *,
    output_root: str | Path,
    data_root: str | Path,
    database_path: str | Path,
    descriptor: Mapping[str, object] | None,
    source_date: str,
    stock_code: str,
) -> DailyPriceEvidenceReadResult:
    """Opt-in 嚴格 reader；保留舊呼叫介面與三欄回傳契約。"""

    result = _read_sqlite_daily_price_evidence(
        output_root=output_root,
        data_root=data_root,
        database_path=database_path,
        descriptor=descriptor,
        source_date=source_date,
        stock_code=stock_code,
        scalar_column=None,
    )
    return DailyPriceEvidenceReadResult(result.status, result.reason_code, result.row)


def read_sqlite_daily_price_scalar_evidence(
    *,
    output_root: str | Path,
    data_root: str | Path,
    database_path: str | Path,
    descriptor: Mapping[str, object] | None,
    source_date: str,
    stock_code: str,
    scalar_column: str,
) -> DailyPriceScalarEvidenceReadResult:
    """同次驗證發布證據與 SQLite row snapshot，回傳一個已簽證 scalar。

    此 API 不以 source date 推導可取得時間；`scalar_value` 僅表示它與
    `row.sqlite_projection_row_sha256` 同次讀回，呼叫端仍須執行自己的 PIT gate。
    """

    if not isinstance(scalar_column, str) or not scalar_column:
        return DailyPriceScalarEvidenceReadResult(
            status="unknown",
            reason_code="scalar_not_attested",
            scalar_column=None,
            scalar_value=None,
            row=None,
        )

    result = _read_sqlite_daily_price_evidence(
        output_root=output_root,
        data_root=data_root,
        database_path=database_path,
        descriptor=descriptor,
        source_date=source_date,
        stock_code=stock_code,
        scalar_column=scalar_column,
    )
    return DailyPriceScalarEvidenceReadResult(
        status=result.status,
        reason_code=result.reason_code,
        scalar_column=scalar_column,
        scalar_value=result.scalar_value,
        row=result.row,
    )


def _fetched_alias_value(
    row: Mapping[str, object], column: str
) -> object:
    aliases = {
        "日期": ("date",),
        "證券代號": ("股票代號", "stock_code", "stock_id"),
        "證券名稱": ("股票名稱",),
        "漲跌(+/-)": ("漲跌", "涨跌"),
        "漲跌": ("漲跌(+/-)", "涨跌"),
        "涨跌": ("漲跌(+/-)", "漲跌"),
    }
    candidates = (column, *aliases.get(column, ()))
    present = [(name, row[name]) for name in candidates if name in row]
    if not present:
        raise DailyPriceEvidenceError(f"fetched row misses projection column: {column}")
    selected = next((value for name, value in present if name == column), present[0][1])
    if any(
        not _is_missing_scalar(selected)
        and not _is_missing_scalar(value)
        and not _values_equal_for_sqlite(selected, value)
        for _, value in present
    ):
        raise DailyPriceEvidenceError(f"fetched row projection aliases conflict: {column}")
    return selected


def _fetched_sqlite_projection_hash(
    row: Mapping[str, object], columns: Sequence[str]
) -> str:
    typed_values: list[list[object]] = []
    for column in columns:
        value = _fetched_alias_value(row, column)
        item = getattr(value, "item", None)
        if callable(item):
            try:
                value = item()
            except (TypeError, ValueError):
                pass
        if _is_missing_scalar(value):
            value = None
        if value is None:
            sqlite_type = "null"
        elif isinstance(value, bool):
            raise DailyPriceEvidenceError("fetched SQLite bool scalar is invalid")
        elif isinstance(value, int):
            sqlite_type = "integer"
        elif isinstance(value, float):
            sqlite_type = "real"
        elif isinstance(value, str):
            sqlite_type = "text"
        elif isinstance(value, bytes):
            sqlite_type = "blob"
        else:
            raise DailyPriceEvidenceError("fetched SQLite scalar type is unsupported")
        typed_values.append([column, sqlite_type, _scalar(value)])
    return _sha256(
        _canonical_json({"columns": list(columns), "values": typed_values})
    )


def _rebuild_twse_raw_projection(
    *, raw_source: Mapping[str, object], source_date: str, parser_id: object,
    expected_columns: Sequence[str], expected_rows: Sequence[Mapping[str, object]],
) -> tuple[tuple[int, ...], tuple[str, ...]]:
    import numpy as np
    import pandas as pd

    tables = raw_source.get("tables")
    if not isinstance(tables, list):
        raise DailyPriceEvidenceError("raw TWSE tables are missing")
    table = next(
        (
            item for item in tables
            if isinstance(item, Mapping)
            and isinstance(item.get("fields"), list)
            and {"證券代號", "收盤價"}.issubset(item["fields"])
        ),
        None,
    )
    if not isinstance(table, Mapping):
        raise DailyPriceEvidenceError("raw TWSE stock table is missing")
    fields = table.get("fields")
    raw_rows = table.get("data")
    if (
        not isinstance(fields, list)
        or not all(isinstance(field, str) for field in fields)
        or len(set(fields)) != len(fields)
        or not isinstance(raw_rows, list)
    ):
        raise DailyPriceEvidenceError("raw TWSE row layout is invalid")
    frame = pd.DataFrame(raw_rows, columns=fields)
    if "證券代號" not in frame.columns or "收盤價" not in frame.columns:
        raise DailyPriceEvidenceError("raw TWSE projection identity columns are missing")
    frame = frame[frame["證券代號"].str.len() == 4]
    original_ordinals = tuple(int(index) for index in frame.index)
    numeric_columns = (
        "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價",
        "收盤價", "漲跌價差", "最後揭示買價", "最後揭示買量",
        "最後揭示賣價", "最後揭示賣量", "本益比",
    )
    for column in numeric_columns:
        if column in frame.columns:
            frame[column] = frame[column].replace({"--": np.nan, "": np.nan})
            frame[column] = frame[column].apply(
                lambda value: str(value).replace(",", "") if pd.notnull(value) else value
            )
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if parser_id == TWSE_DIRECTION_PARSER_ID:
        for column in CHANGE_SIGN_COLUMNS:
            if column in frame.columns:
                frame[column] = frame[column].apply(normalize_twse_change_sign)
    elif parser_id not in TWSE_PRICE_PARSER_IDS:
        raise DailyPriceEvidenceError("TWSE parser version is unsupported")
    columns, rebuilt_rows = _serialize_frame_projection(frame, source_date)
    if tuple(columns) != tuple(expected_columns) or len(rebuilt_rows) != len(expected_rows):
        raise DailyPriceEvidenceError("TWSE raw-to-projection shape differs")
    for rebuilt, expected in zip(rebuilt_rows, expected_rows):
        if (
            str(rebuilt.get("日期", "")) != str(expected.get("source_date", ""))
            or str(rebuilt.get("證券代號", "")) != str(expected.get("stock_code", ""))
            or _row_hash(rebuilt, columns) != expected.get("projection_row_sha256")
        ):
            raise DailyPriceEvidenceError("TWSE raw-to-projection row differs")
    raw_hashes = tuple(
        _sha256(_canonical_json(raw_rows[index])) for index in original_ordinals
    )
    return original_ordinals, raw_hashes


def verify_fetched_daily_price_rows(
    *,
    output_root: str | Path,
    data_root: str | Path,
    database_path: str | Path,
    descriptor: Mapping[str, object] | None,
    fetched_rows: Sequence[Mapping[str, object]],
    verified_source_cache: dict[tuple[object, ...], object] | None = None,
) -> tuple[Mapping[str, object], ...]:
    """只以呼叫端同次取出的完整列核對固定 TWSE publication。"""
    results: list[dict[str, object]] = [
        {
            "status": "unknown",
            "reason_code": "publication_descriptor_missing",
            "source_id": _DAILY_PRICE_SOURCE_ID,
            "source_use_accepted": False,
            "available_at": None,
            "source_published_at": None,
            "pit_eligible": False,
            "training_eligible": False,
        }
        for _ in fetched_rows
    ]
    if not isinstance(descriptor, Mapping):
        return tuple(results)
    try:
        output = Path(output_root).expanduser().resolve(strict=True)
        data = Path(data_root).expanduser().resolve(strict=True)
        supplied_database = Path(database_path).expanduser()
        if supplied_database.is_symlink():
            raise DailyPriceEvidenceError("SQLite database cannot be a symlink")
        database = supplied_database.resolve(strict=True)
        database_relative = _relative_path(data, database)
        cache_key = _binding_cache_key(
            output=output, data=data, database=database, descriptor=descriptor
        )
        cached = verified_source_cache.get(cache_key) if verified_source_cache is not None else None
        projection_cache: dict[str, dict[str, Any]] = {}
        ordinal_cache: dict[str, tuple[tuple[int, ...], tuple[str, ...]]] = {}
        if (
            isinstance(cached, Mapping)
            and cached.get("_marker") is _VERIFIED_SOURCE_CACHE_MARKER
        ):
            publication = cached["publication"]
            projection_descriptors = cached["projection_descriptors"]
            published_rows = cached["published_rows"]
            projection_cache = cached["projection_cache"]
            ordinal_cache = cached["ordinal_cache"]
        else:
            read_budget = [0]
            publication_raw = _read_evidence_relative(
                output, descriptor.get("relative_path"), read_budget=read_budget
            )
            if _sha256(publication_raw) != descriptor.get("sha256"):
                raise DailyPriceEvidenceError("publication descriptor hash mismatch")
            publication = _parse_payload(
                publication_raw, schema_version=PUBLICATION_SCHEMA_V1
            )
            if (
                descriptor.get("status") != "captured"
                or descriptor.get("schema_version") != PUBLICATION_SCHEMA_V1
                or publication.get("source_id") != _DAILY_PRICE_SOURCE_ID
                or publication.get("source_published_at") is not None
                or _resolve_relative_file(data, publication.get("database_relative_path")) != database
                or publication.get("database_relative_path") != database_relative
            ):
                raise DailyPriceEvidenceError("publication identity or qualification differs")
            for flag in ("available_at", "source_use_accepted", "pit_eligible", "training_eligible"):
                if flag in publication and publication.get(flag) is not False and publication.get(flag) is not None:
                    raise DailyPriceEvidenceError("publication contains a positive qualification claim")
            projection_descriptors = publication.get("projection_manifests")
            published_rows = publication.get("rows")
            if not isinstance(projection_descriptors, list) or not isinstance(published_rows, list):
                raise DailyPriceEvidenceError("publication row references are invalid")
            if len(projection_descriptors) > _MAX_BINDING_PROJECTION_MANIFESTS:
                raise DailyPriceEvidenceError("binding projection manifest count limit")
            for reference in projection_descriptors:
                if not isinstance(reference, Mapping):
                    raise DailyPriceEvidenceError("projection manifest reference is invalid")
                manifest = _load_projection_manifest(
                    output_root=output, data_root=data, descriptor=reference,
                    read_budget=read_budget,
                )
                relative = str(reference.get("relative_path"))
                projection_cache[relative] = manifest
                raw_source = _strict_json_bytes(
                    _read_evidence_relative(
                        output, manifest.get("raw_response_relative_path"),
                        read_budget=read_budget,
                    ),
                    encoding="utf-8-sig",
                )
                if not isinstance(raw_source, Mapping):
                    raise DailyPriceEvidenceError("TWSE raw source is not an object")
                manifest_rows = manifest.get("observed_response_rows")
                columns = manifest.get("projection_columns")
                if (
                    not isinstance(manifest_rows, list)
                    or not all(isinstance(item, Mapping) for item in manifest_rows)
                    or not isinstance(columns, list)
                    or not all(isinstance(item, str) for item in columns)
                ):
                    raise DailyPriceEvidenceError("TWSE projection row layout is invalid")
                ordinal_cache[relative] = _rebuild_twse_raw_projection(
                    raw_source=raw_source,
                    source_date=str(manifest.get("source_date", "")),
                    parser_id=manifest.get("parser_id"),
                    expected_columns=columns,
                    expected_rows=manifest_rows,
                )
            if verified_source_cache is not None and len(verified_source_cache) < 4:
                verified_source_cache[cache_key] = {
                    "_marker": _VERIFIED_SOURCE_CACHE_MARKER,
                    "publication": publication,
                    "projection_descriptors": projection_descriptors,
                    "published_rows": published_rows,
                    "projection_cache": projection_cache,
                    "ordinal_cache": ordinal_cache,
                }
        key_counts: dict[tuple[str, str], int] = {}
        fetched_keys: list[tuple[str, str] | None] = []
        for index, fetched in enumerate(fetched_rows):
            try:
                key = (
                    _date_key(_fetched_alias_value(fetched, "日期")),
                    str(_fetched_alias_value(fetched, "證券代號")),
                )
                fetched_keys.append(key)
                key_counts[key] = key_counts.get(key, 0) + 1
            except (DailyPriceEvidenceError, KeyError, TypeError, ValueError) as exc:
                fetched_keys.append(None)
                results[index] = {**results[index], "reason_code": str(exc) or type(exc).__name__}
        for index, fetched in enumerate(fetched_rows):
            try:
                fetched_key = fetched_keys[index]
                if fetched_key is None:
                    continue
                source_date, stock_code = fetched_key
                key = fetched_key
                if key_counts[key] != 1:
                    raise DailyPriceEvidenceError("fetched natural key is ambiguous")
                selected = [
                    (row, reference)
                    for row in published_rows
                    if isinstance(row, Mapping)
                    and row.get("source_date") == source_date
                    and row.get("stock_code") == stock_code
                    for reference in projection_descriptors
                    if isinstance(reference, Mapping)
                    and row.get("projection_manifest_relative_path") == reference.get("relative_path")
                    and row.get("projection_manifest_sha256") == reference.get("sha256")
                ]
                if len(selected) != 1:
                    raise DailyPriceEvidenceError("published natural key is missing or ambiguous")
                published, reference = selected[0]
                relative = str(reference["relative_path"])
                manifest = projection_cache[relative]
                projection_rows = manifest.get("observed_response_rows")
                columns = manifest.get("projection_columns")
                if not isinstance(projection_rows, list) or not isinstance(columns, list):
                    raise DailyPriceEvidenceError("TWSE projection rows are invalid")
                projected = [
                    row for row in projection_rows
                    if isinstance(row, Mapping)
                    and row.get("source_date") == source_date
                    and row.get("stock_code") == stock_code
                ]
                if len(projected) != 1:
                    raise DailyPriceEvidenceError("TWSE projection key is missing or ambiguous")
                projected_row = projected[0]
                if (
                    published.get("source_id") != _DAILY_PRICE_SOURCE_ID
                    or published.get("parser_id") != manifest.get("parser_id")
                    or published.get("projection_manifest_sha256") != reference.get("sha256")
                    or published.get("projection_row_sha256") != projected_row.get("projection_row_sha256")
                    or published.get("raw_response_sha256") != manifest.get("raw_response_sha256")
                    or published.get("custody_receipt_sha256") != manifest.get("custody_receipt_sha256")
                    or published.get("observation_receipt_sha256") != manifest.get("observation_receipt_sha256")
                    or published.get("csv_sha256") != manifest.get("csv_sha256")
                    or published.get("source_published_at") is not None
                ):
                    raise DailyPriceEvidenceError("TWSE publication row references differ")
                index_in_manifest = next(
                    i for i, row in enumerate(projection_rows)
                    if isinstance(row, Mapping) and row is projected_row
                )
                ordinals, raw_hashes = ordinal_cache[relative]
                source_row_ordinal = ordinals[index_in_manifest]
                source_row_sha256 = raw_hashes[index_in_manifest]
                if _fetched_sqlite_projection_hash(fetched, columns) != published.get("sqlite_projection_row_sha256"):
                    raise DailyPriceEvidenceError("fetched SQLite projection differs")
                result = {
                    "status": "source_identity_bound",
                    "reason_code": "ok",
                    "source_id": _DAILY_PRICE_SOURCE_ID,
                    "parser_id": manifest["parser_id"],
                    "source_date": source_date,
                    "stock_code": stock_code,
                    "publication_relative_path": descriptor["relative_path"],
                    "publication_sha256": descriptor["sha256"],
                    "projection_manifest_relative_path": relative,
                    "projection_manifest_sha256": reference["sha256"],
                    "raw_response_sha256": manifest["raw_response_sha256"],
                    "custody_receipt_sha256": manifest["custody_receipt_sha256"],
                    "observation_receipt_sha256": manifest["observation_receipt_sha256"],
                    "source_row_ordinal": source_row_ordinal,
                    "source_row_ordinal_basis": "derived_verified_raw_ordinal",
                    "source_row_sha256": source_row_sha256,
                    "projection_row_sha256": published["projection_row_sha256"],
                    "sqlite_projection_row_sha256": published["sqlite_projection_row_sha256"],
                    "available_at": None,
                    "source_published_at": None,
                    "source_use_accepted": False,
                    "pit_eligible": False,
                    "training_eligible": False,
                }
                results[index] = result
            except (DailyPriceEvidenceError, KeyError, TypeError, ValueError, OSError, IndexError) as exc:
                results[index] = {
                    **results[index],
                    "reason_code": str(exc) or type(exc).__name__,
                }
    except (DailyPriceEvidenceError, KeyError, TypeError, ValueError, OSError, json.JSONDecodeError) as exc:
        reason = str(exc) or type(exc).__name__
        return tuple({**item, "reason_code": reason} for item in results)
    return tuple(results)


__all__ = [
    "DailyPriceEvidenceError",
    "DailyPriceEvidenceReadResult",
    "DailyPriceRowEvidenceV1",
    "DailyPriceScalarEvidenceReadResult",
    "PROJECTION_SCHEMA_V1",
    "PUBLICATION_SCHEMA_V1",
    "create_download_projection_manifest",
    "publish_sqlite_row_evidence",
    "read_sqlite_daily_price_evidence",
    "read_sqlite_daily_price_scalar_evidence",
    "verify_fetched_daily_price_rows",
]
