"""Bounded local forward-capture runtime for candidate research observations.

Enforces candidate-only boundaries:
- candidate_only = True
- historical_pit_eligible = False
- training_eligible = False
- label_eligible = False
- formal_oos_allowed = False
- model_use_claimed = False

Never writes to DATA_ROOT or SQLite databases.
Never executes trading or order endpoints.
Never prints or persists credentials.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import threading
import time
from typing import Any, Callable
import uuid
from decimal import Decimal, InvalidOperation

try:
    from zoneinfo import ZoneInfo
    TAIPEI_TZ: datetime.tzinfo = ZoneInfo("Asia/Taipei")
except Exception:
    TAIPEI_TZ = datetime.timezone(datetime.timedelta(hours=8), name="Asia/Taipei")

# 擷取範圍與資源上限
TAIPEI_TZ_NAME = "Asia/Taipei"
CLOSE_CUTOFF_TIME = datetime.time(17, 0, 0)
CANDLE_UPDATE_TIME = datetime.time(16, 30, 0)
OPEN_MARKET_TIME = datetime.time(9, 0, 0)
OPEN_CUTOFF_TIME = datetime.time(9, 5, 0)
# 240 個日曆日通常涵蓋約 170 個交易日，供至少 120 日的滾動背景使用。
# 歷史列不是歷史 PIT 樣本；只能以本次取得時間作為當前候選觀測依據。
DEFAULT_LOOKBACK_CALENDAR_DAYS = 240
# 至少保留 120 個唯一日線日期作為 rolling context，不代表歷史 PIT 樣本。
MIN_ROLLING_CANDLE_SESSIONS = 120
MAX_SYMBOLS = 100
MAX_RESPONSE_BYTES = 5 * 1024 * 1024  # 5 MB per response
MAX_RAW_RESPONSE_BYTES = MAX_RESPONSE_BYTES - (256 * 1024)
MAX_TOTAL_BYTES = 50 * 1024 * 1024     # 50 MB per run
MAX_WEBSOCKET_EVENTS = 50_000
MAX_INDEX_STREAM_BYTES = MAX_RESPONSE_BYTES - (256 * 1024)
REQUEST_TIMEOUT_SECONDS = 10.0
WEBSOCKET_OPERATION_TIMEOUT_SECONDS = 15.0
WEBSOCKET_SETUP_BUDGET_SECONDS = 3 * WEBSOCKET_OPERATION_TIMEOUT_SECONDS
MAX_RETRIES = 0  # Single attempt; do not retry in a way that replaces earlier receipts

ADJUSTED_PRICE_DISCLAIMER = (
    "Fubon adjusted daily candles do not equal full holder total return; "
    "unverified dividend/split adjustments only; candidate research artifact."
)

DATA_USE_RESTRICTION_DISCLAIMER = (
    "Local candidate prospective capture only. Fubon data transfer to cloud or "
    "external redistribution rights remain unverified; do not upload. Production "
    "trading and formal ingestion are outside this workflow."
)

INDEX_OPEN_CONVENTION_DISCLAIMER = (
    "Fubon 公開文件未定義 IR0001 是 TAIEX 價格指數或總報酬指數，也未說明股利處理方式；"
    "目前僅保存原始事件，不主張其為正式開盤值，不能據此產生 09:05 TRI benchmark 或標籤。"
)

SYMBOL_REGEX = re.compile(r"^[0-9A-Za-z]{4,6}$")
OHLCV_FIELDS: tuple[str, ...] = ("open", "high", "low", "close", "volume")
SENSITIVE_KEY_REGEX = re.compile(
    r"(?:api.?key|(?:access|refresh|session)?.?token|password|secret|authorization|"
    r"personal.?id|cert(?:ificate)?.?(?:pass|path))",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CaptureConfig:
    """Immutable capture run configuration."""

    phase: str  # "close" | "open"
    source_date: datetime.date
    symbols: tuple[str, ...]
    output_root: Path
    max_symbols: int = MAX_SYMBOLS
    max_response_bytes: int = MAX_RESPONSE_BYTES
    max_total_bytes: int = MAX_TOTAL_BYTES
    request_timeout_seconds: float = REQUEST_TIMEOUT_SECONDS
    max_wait_seconds: float = 600.0  # max duration for open phase wait

    def __post_init__(self) -> None:
        if self.phase not in {"close", "open"}:
            raise ValueError("phase must be close or open")
        if not self.symbols or len(self.symbols) > min(self.max_symbols, MAX_SYMBOLS):
            raise ValueError("symbol count is outside the configured bound")
        if any(not SYMBOL_REGEX.fullmatch(symbol) for symbol in self.symbols):
            raise ValueError("symbols must be explicit 4-to-6-character alphanumeric codes")
        if len(set(self.symbols)) != len(self.symbols):
            raise ValueError("symbols must be unique")
        if not 0 < self.max_response_bytes <= MAX_RESPONSE_BYTES:
            raise ValueError("per-artifact byte limit exceeds the configured bound")
        if not 0 < self.max_total_bytes <= MAX_TOTAL_BYTES:
            raise ValueError("total run byte limit exceeds the configured bound")
        if not 0 < self.request_timeout_seconds <= REQUEST_TIMEOUT_SECONDS:
            raise ValueError("REST request timeout must be positive and no greater than 10 seconds")
        if not 0 < self.max_wait_seconds <= 600:
            raise ValueError("open wait bound must be positive and no greater than 600 seconds")


@dataclass
class SymbolCandleCapture:
    """Candidate close-phase candle observation record."""

    source_id: str
    symbol: str
    local_timezone: str
    source_date: str
    timeframe: str
    adjusted: bool
    lookback_calendar_days: int
    requested_window: dict[str, str]
    requested_fields: list[str]
    request_started_at_utc: str | None
    response_received_at_utc: str | None
    failure_observed_at_utc: str | None
    decision_cutoff_taipei: str
    received_before_cutoff: bool
    source_date_bar_present: bool | None
    status: str  # "success" | "degraded_late" | "failed"
    degraded_reasons: list[str]
    error_class: str | None
    canonical_payload_hash: str | None
    canonical_payload_bytes: int | None
    candle_count: int | None
    unique_candle_session_count: int | None
    raw_sdk_response: Any
    adjusted_price_note: str = ADJUSTED_PRICE_DISCLAIMER
    candidate_only: bool = True
    historical_pit_eligible: bool = False
    training_eligible: bool = False
    label_eligible: bool = False
    formal_oos_allowed: bool = False
    model_use_claimed: bool = False


@dataclass
class SymbolQuoteCapture:
    """Candidate open-phase quote observation record."""

    source_id: str
    symbol: str
    local_timezone: str
    source_date: str
    request_started_at_utc: str | None
    response_received_at_utc: str | None
    failure_observed_at_utc: str | None
    maturity_cutoff_taipei: str
    received_before_cutoff: bool
    provider_open_price: Any
    provider_open_time: Any
    provider_last_updated: Any
    provider_source_date_verified: bool | None
    status: str  # "success" | "degraded_late" | "degraded_missing_open" | "failed"
    degraded_reasons: list[str]
    error_class: str | None
    canonical_payload_hash: str | None
    canonical_payload_bytes: int | None
    raw_sdk_response: Any
    candidate_only: bool = True
    historical_pit_eligible: bool = False
    training_eligible: bool = False
    label_eligible: bool = False
    formal_oos_allowed: bool = False
    model_use_claimed: bool = False


@dataclass
class IndexEventRecord:
    """Individual WebSocket event receipt."""

    event_seq: int
    local_received_at_utc: str
    local_timezone: str
    provider_time: Any
    provider_index: Any
    received_before_cutoff: bool
    payload_sha256: str
    event_payload: Any


@dataclass
class IndexStreamCapture:
    """Candidate open-phase WebSocket index stream capture record."""

    source_id: str
    channel: str
    symbol: str
    index_kind: str
    official_taiex_tri: bool
    total_return_eligible: bool
    benchmark_0905_receipt: bool
    local_timezone: str
    source_date: str
    stream_started_at_utc: str
    stream_stopped_at_utc: str
    maturity_cutoff_taipei: str
    cutoff_reached: bool
    websocket_status: str  # "completed" | "degraded" | "unavailable" | "failed"
    error_class: str | None
    total_events_received: int
    total_events_recorded: int
    events_dropped: int
    index_open_convention_note: str
    events: list[IndexEventRecord]
    candidate_only: bool = True
    historical_pit_eligible: bool = False
    training_eligible: bool = False
    label_eligible: bool = False
    formal_oos_allowed: bool = False
    model_use_claimed: bool = False


@dataclass
class RunManifest:
    """Full prospective capture run manifest."""

    run_id: str
    phase: str
    source_date: str
    local_timezone: str
    cutoff_time_taipei: str
    run_started_at_utc: str
    run_completed_at_utc: str
    run_status: str  # "completed" | "completed_with_degraded" | "failed"
    is_complete: bool
    is_degraded: bool
    symbols_requested: list[str]
    symbols_count: int
    sdk_name: str
    sdk_version: str | None
    python_version: str
    platform: str
    auth_status: str
    auth_error_class: str | None
    adjusted_price_note: str
    data_use_restriction: str
    summary: dict[str, Any]
    artifacts: list[dict[str, Any]]
    diagnostics: list[str]
    candidate_only: bool = True
    historical_pit_eligible: bool = False
    training_eligible: bool = False
    label_eligible: bool = False
    formal_oos_allowed: bool = False
    model_use_claimed: bool = False


def validate_capture_window(config: CaptureConfig) -> None:
    now = datetime.datetime.now(datetime.timezone.utc).astimezone(TAIPEI_TZ)
    if config.source_date != now.date():
        raise ValueError("prospective capture source date must be today's Taipei date")

    if config.phase == "close":
        available_at = datetime.datetime.combine(config.source_date, CANDLE_UPDATE_TIME, tzinfo=TAIPEI_TZ)
        if now < available_at:
            raise ValueError("daily candle capture must start no earlier than 16:30 Taipei time")
        return

    cutoff = datetime.datetime.combine(config.source_date, OPEN_CUTOFF_TIME, tzinfo=TAIPEI_TZ)
    market_open_plus_grace = datetime.datetime.combine(
        config.source_date,
        OPEN_MARKET_TIME,
        tzinfo=TAIPEI_TZ,
    ) + datetime.timedelta(seconds=5)
    if now >= cutoff:
        raise ValueError("open-phase capture must start before the 09:05 Taipei cutoff")
    if (cutoff - now).total_seconds() > config.max_wait_seconds:
        raise ValueError("open-phase start is earlier than the configured wait bound")
    quote_start = max(now, market_open_plus_grace)
    quote_budget = (cutoff - quote_start).total_seconds() - WEBSOCKET_SETUP_BUDGET_SECONDS
    if len(config.symbols) * config.request_timeout_seconds > quote_budget:
        raise ValueError("not enough bounded time remains to query every symbol before the 09:05 cutoff")


# --- Reparse point 與路徑安全檢查 ---

def _is_reparse_point_or_link(path: Path) -> bool:
    """Detect links and Windows reparse points without resolving them."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if path.is_symlink():
        return True
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(getattr(info, "st_file_attributes", 0) & reparse_flag)


def _paths_overlap(first: Path, second: Path) -> bool:
    first_text = os.path.normcase(os.path.abspath(str(first)))
    second_text = os.path.normcase(os.path.abspath(str(second)))
    try:
        common = os.path.normcase(os.path.commonpath([first_text, second_text]))
    except ValueError:
        return False
    return common in {first_text, second_text}


def _configured_data_root() -> Path:
    configured = os.environ.get("DATA_ROOT", "").strip()
    if configured:
        return Path(configured).expanduser().resolve(strict=False)
    return Path("F:/Min/Python/Project/FA_Data").resolve(strict=False)


def validate_output_root(output_root: Path, project_root: Path | None = None) -> Path:
    raw_str = str(output_root).strip()
    if not raw_str:
        raise ValueError("output_root must not be empty")
    if project_root is None:
        project_root = Path(__file__).resolve().parents[1]
    project_root = project_root.resolve(strict=True)

    supplied = Path(raw_str)
    if ".." in supplied.parts:
        raise ValueError("output_root cannot contain path traversal")
    expected = project_root / "output" / "ml_arena_forward_capture"
    if supplied.is_absolute():
        actual_text = os.path.normcase(os.path.abspath(str(supplied)))
        expected_text = os.path.normcase(os.path.abspath(str(expected)))
        if actual_text != expected_text:
            raise ValueError("output_root must be exactly output/ml_arena_forward_capture under the project")
    elif tuple(part.casefold() for part in supplied.parts) != ("output", "ml_arena_forward_capture"):
        raise ValueError("output_root must be exactly output/ml_arena_forward_capture under the project")

    data_root = _configured_data_root()
    output_dir = project_root / "output"
    if _is_reparse_point_or_link(output_dir):
        resolved_output = output_dir.resolve(strict=True)
        output_text = str(resolved_output).casefold().replace("\\", "/")
        if output_text.startswith("//"):
            raise ValueError("repository output junction cannot target a network share")
        if "google drive" in output_text or "colab" in output_text or "/content" in output_text:
            raise ValueError("repository output junction cannot target cloud storage")
        if resolved_output.drive.casefold() == "g:":
            raise ValueError("repository output junction cannot target a Google Drive mount")
        if _paths_overlap(resolved_output, data_root):
            raise ValueError("repository output junction overlaps DATA_ROOT")

    if _is_reparse_point_or_link(expected):
        raise ValueError("candidate output directory cannot itself be a link or reparse point")
    resolved_target = expected.resolve(strict=False)
    resolved_text = str(resolved_target).casefold().replace("\\", "/")
    if resolved_text.startswith("//") or "google drive" in resolved_text or "colab" in resolved_text or "/content" in resolved_text:
        raise ValueError("candidate output path resolves to prohibited remote or cloud storage")
    if resolved_target.drive.casefold() == "g:":
        raise ValueError("candidate output path cannot resolve to a Google Drive mount")
    if _paths_overlap(resolved_target, data_root):
        raise ValueError("candidate output path overlaps DATA_ROOT")
    if _paths_overlap(resolved_target, (project_root / "data").resolve(strict=False)):
        raise ValueError("candidate output path overlaps the project data directory")
    return expected

def create_run_directory(output_root: Path, phase: str, source_date: datetime.date) -> Path:
    """Create a collision-safe, create-only run directory under output_root."""
    safe_root = validate_output_root(output_root)
    safe_root.mkdir(parents=True, exist_ok=True)
    if _is_reparse_point_or_link(safe_root):
        raise ValueError("candidate output directory cannot be a link or reparse point")
    run_uuid = uuid.uuid4().hex[:8]
    timestamp_compact = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    dir_name = f"capture_{phase}_{source_date.strftime('%Y%m%d')}_{timestamp_compact}_{run_uuid}"
    run_dir = safe_root / dir_name
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


# --- 標準化序列化與雜湊 ---

def normalize_payload(
    obj: Any,
    max_bytes: int | None = None,
    _budget: list[int] | None = None,
) -> Any:
    """Normalize one value at a time and stop building a copy at the byte budget."""
    if _budget is None:
        _budget = [1 if max_bytes is not None else 0]  # Reserve the canonical trailing newline.

    def account(value: Any) -> None:
        if max_bytes is None:
            return
        encoded_size = len(
            json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        )
        _budget[0] += encoded_size
        if _budget[0] > max_bytes:
            raise ValueError("normalized provider payload exceeds configured byte limit")

    if isinstance(obj, Decimal):
        if not obj.is_finite():
            raise ValueError("non-finite decimal in provider payload")
        normalized_decimal = format(obj, "f")
        account(normalized_decimal)
        return normalized_decimal
    if obj is None or isinstance(obj, (bool, int, float, str)):
        account(obj)
        return obj
    if isinstance(obj, (datetime.datetime, datetime.date)):
        return normalize_payload(obj.isoformat(), max_bytes, _budget)
    if isinstance(obj, (list, tuple)):
        account([])
        normalized_list: list[Any] = []
        for index, item in enumerate(obj):
            if index:
                _budget[0] += 1
            normalized_list.append(normalize_payload(item, max_bytes, _budget))
        return normalized_list
    if isinstance(obj, set):
        normalized_items = [normalize_payload(item, max_bytes, _budget) for item in obj]
        return sorted(normalized_items, key=lambda item: json.dumps(item, sort_keys=True, ensure_ascii=False))
    if isinstance(obj, dict):
        account({})
        normalized_dict: dict[str, Any] = {}
        for index, (key, value) in enumerate(obj.items()):
            if index:
                _budget[0] += 1
            key_text = str(key)
            account(key_text)
            _budget[0] += 1  # Colon between the serialized key and value.
            normalized_dict[key_text] = (
                normalize_payload("[REDACTED]", max_bytes, _budget)
                if SENSITIVE_KEY_REGEX.search(key_text)
                else normalize_payload(value, max_bytes, _budget)
            )
        return normalized_dict
    for method_name in ("to_dict", "dict", "model_dump"):
        converter = getattr(obj, method_name, None)
        if callable(converter):
            try:
                return normalize_payload(converter(), max_bytes, _budget)
            except Exception:
                continue
    return normalize_payload({"_unserializable_type": type(obj).__name__}, max_bytes, _budget)


def canonical_json_bytes(
    obj: Any,
    max_bytes: int | None = None,
    already_normalized: bool = False,
) -> bytes:
    """Serialize canonical UTF-8 JSON while stopping once an optional byte cap is reached."""
    normalized = obj if already_normalized else normalize_payload(obj, max_bytes=max_bytes)
    encoder = json.JSONEncoder(
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    output = bytearray()
    for text_chunk in encoder.iterencode(normalized):
        encoded_chunk = text_chunk.encode("utf-8")
        if max_bytes is not None and len(output) + len(encoded_chunk) + 1 > max_bytes:
            raise ValueError("canonical payload exceeds configured byte limit")
        output.extend(encoded_chunk)
    if max_bytes is not None and len(output) + 1 > max_bytes:
        raise ValueError("canonical payload exceeds configured byte limit")
    output.append(0x0A)
    return bytes(output)


def sha256_digest(data: bytes) -> str:
    """Compute hex SHA-256 digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def _source_date_bar_present(payload: Any, source_date: datetime.date) -> bool | None:
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return None
    target_iso = source_date.isoformat()
    target_compact = source_date.strftime("%Y%m%d")
    observed_dates: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        value = row.get("date", row.get("datetime", row.get("time")))
        if value is not None:
            observed_dates.append(str(value))
    if not observed_dates:
        return None
    return any(value.startswith(target_iso) or value.startswith(target_compact) for value in observed_dates)


def _contains_unserializable_marker(value: Any) -> bool:
    if isinstance(value, dict):
        if "_unserializable_type" in value:
            return True
        return any(_contains_unserializable_marker(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_unserializable_marker(item) for item in value)
    return False


def _validate_candle_payload(
    payload: Any,
    source_date: datetime.date,
) -> tuple[bool, bool | None, int | None, int | None, str | None]:
    if not isinstance(payload, dict) or _contains_unserializable_marker(payload):
        return False, None, None, None, "SDK response contains unsupported payload values"
    rows = payload.get("data")
    if not isinstance(rows, list) or not rows:
        return False, None, 0, 0, "SDK response has no candle data rows"

    has_source_date = False
    session_dates: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            return False, None, len(rows), len(session_dates), "candle row is not an object"
        date_value = row.get("date", row.get("datetime", row.get("time")))
        if date_value is None:
            return False, None, len(rows), len(session_dates), "candle row is missing its session date"
        date_text = str(date_value)
        if re.match(r"^\d{4}-\d{2}-\d{2}", date_text):
            session_date = date_text[:10]
            try:
                datetime.date.fromisoformat(session_date)
            except ValueError:
                return False, None, len(rows), len(session_dates), "candle row has an invalid session date"
        elif re.match(r"^\d{8}", date_text):
            session_date = date_text[:8]
            try:
                datetime.datetime.strptime(session_date, "%Y%m%d")
            except ValueError:
                return False, None, len(rows), len(session_dates), "candle row has an invalid session date"
        else:
            return False, None, len(rows), len(session_dates), "candle row has an unrecognized session date"
        session_dates.add(session_date)
        if session_date in {source_date.isoformat(), source_date.strftime("%Y%m%d")}:
            has_source_date = True
        for field_name in ("open", "high", "low", "close", "volume"):
            field_value = row.get(field_name)
            if field_value is None or field_value == "":
                return False, has_source_date, len(rows), len(session_dates), f"candle row is missing {field_name}"
            try:
                numeric_value = Decimal(str(field_value).replace(",", ""))
            except (InvalidOperation, ValueError):
                return False, has_source_date, len(rows), len(session_dates), f"candle {field_name} is not numeric"
            if not numeric_value.is_finite() or (field_name == "volume" and numeric_value < 0):
                return False, has_source_date, len(rows), len(session_dates), f"candle {field_name} is invalid"
            if field_name != "volume" and numeric_value <= 0:
                return False, has_source_date, len(rows), len(session_dates), f"candle {field_name} is non-positive"
    if len(session_dates) < MIN_ROLLING_CANDLE_SESSIONS:
        return (
            False,
            has_source_date,
            len(rows),
            len(session_dates),
            f"candle response has fewer than {MIN_ROLLING_CANDLE_SESSIONS} unique dated rows",
        )
    return True, has_source_date, len(rows), len(session_dates), None


def _is_positive_price(value: Any) -> bool:
    if value is None or value == "":
        return False
    try:
        parsed = Decimal(str(value).replace(",", ""))
    except (InvalidOperation, ValueError):
        return False
    return parsed.is_finite() and parsed > 0


def _provider_timestamp_matches_date(value: Any, source_date: datetime.date) -> bool | None:
    if value is None or value == "":
        return None
    text = str(value)
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        return text[:10] == source_date.isoformat()
    if re.match(r"^\d{8}", text):
        return text[:8] == source_date.strftime("%Y%m%d")
    return None


def sanitize_error_class(exc: BaseException | str | None) -> str:
    """Return sanitized error class name without leaking sensitive strings."""
    if exc is None:
        return "UnknownError"
    if isinstance(exc, BaseException):
        return type(exc).__name__
    return "Error"


# --- 安全原件寫入器 ---

class SafeArtifactWriter:
    """Create-only, bounded artifact writer within a run directory."""

    def __init__(
        self,
        run_dir: Path,
        max_total_bytes: int = MAX_TOTAL_BYTES,
        max_file_bytes: int = MAX_RESPONSE_BYTES,
    ) -> None:
        self.run_dir = Path(os.path.abspath(str(run_dir)))
        if _is_reparse_point_or_link(self.run_dir):
            raise ValueError("run directory cannot be a link or reparse point")
        if not self.run_dir.is_dir():
            raise ValueError("run directory must already exist")
        allowed_root = validate_output_root(Path("output/ml_arena_forward_capture"))
        resolved_root = allowed_root.resolve(strict=True)
        resolved_run_dir = self.run_dir.resolve(strict=True)
        root_text = os.path.normcase(os.path.abspath(str(resolved_root)))
        run_text = os.path.normcase(os.path.abspath(str(resolved_run_dir)))
        try:
            common_text = os.path.normcase(os.path.commonpath([root_text, run_text]))
        except ValueError:
            common_text = ""
        if common_text != root_text or run_text == root_text:
            raise ValueError("run directory must be a child of the candidate output root")
        current = self.run_dir
        while current != Path(os.path.abspath(str(allowed_root))) and current != current.parent:
            if _is_reparse_point_or_link(current):
                raise ValueError("run directory path contains a link or reparse point")
            current = current.parent
        self.max_total_bytes = max_total_bytes
        self.max_file_bytes = max_file_bytes
        self.total_bytes_written = 0
        self.artifacts_manifest: list[dict[str, Any]] = []

    def write_json(self, relative_path: str, data: Any) -> tuple[Path, str, int]:
        """Write canonical JSON bytes to relative_path under run_dir.

        Enforces create-only (no overwrite), symlink rejection, and byte bounds.
        """
        payload_bytes = canonical_json_bytes(data, max_bytes=self.max_file_bytes)
        byte_len = len(payload_bytes)

        if byte_len > self.max_file_bytes:
            raise ValueError(
                f"Artifact {relative_path} exceeds maximum file size limit "
                f"({byte_len} > {self.max_file_bytes} bytes)"
            )

        if self.total_bytes_written + byte_len > self.max_total_bytes:
            raise ValueError(
                f"Writing {relative_path} would exceed total run size limit "
                f"({self.total_bytes_written + byte_len} > {self.max_total_bytes} bytes)"
            )

        relative = Path(relative_path)
        if relative.is_absolute() or not relative.parts or ".." in relative.parts:
            raise ValueError(f"Artifact path must be a safe relative path: {relative_path}")
        dest_path = self.run_dir / relative
        dest_text = os.path.normcase(os.path.abspath(str(dest_path)))
        run_text = os.path.normcase(os.path.abspath(str(self.run_dir)))
        try:
            is_contained = os.path.commonpath([dest_text, run_text]) == run_text
        except ValueError:
            is_contained = False
        if not is_contained:
            raise ValueError(f"Artifact path escape detected: {relative_path}")

        parent = self.run_dir
        for part in relative.parts[:-1]:
            parent = parent / part
            if not parent.exists():
                parent.mkdir()
            if _is_reparse_point_or_link(parent):
                raise ValueError("artifact parent contains a link or reparse point")
            if not parent.is_dir():
                raise ValueError("artifact parent is not a directory")
        if _is_reparse_point_or_link(dest_path):
            raise ValueError("artifact target is a link or reparse point")
        if dest_path.exists():
            raise FileExistsError("create-only artifact already exists")

        # 排他建立避免檢查與寫入之間的競態覆寫既有檔案。
        try:
            with dest_path.open("xb") as artifact_file:
                artifact_file.write(payload_bytes)
        except Exception:
            if dest_path.exists():
                self.total_bytes_written += dest_path.stat().st_size
            raise

        digest = sha256_digest(payload_bytes)
        self.total_bytes_written += byte_len
        self.artifacts_manifest.append({
            "relative_path": relative_path.replace("\\", "/"),
            "sha256": digest,
            "bytes": byte_len,
        })
        return dest_path, digest, byte_len


# --- 有界請求執行 ---

def execute_bounded_request(
    fn: Callable[[], Any],
    timeout_seconds: float,
) -> Any:
    """Bound caller wait; a timed-out SDK call may remain in a daemon thread."""
    if timeout_seconds <= 0:
        raise ValueError("request timeout must be positive")

    finished = threading.Event()
    result: list[Any] = []
    error: list[BaseException] = []

    def invoke() -> None:
        try:
            result.append(fn())
        except BaseException as exc:
            error.append(exc)
        finally:
            finished.set()

    worker = threading.Thread(target=invoke, name="fubon-candidate-request", daemon=True)
    worker.start()
    if not finished.wait(timeout_seconds):
        raise TimeoutError("provider request exceeded caller wait bound")
    if error:
        raise error[0]
    return result[0]


def _write_run_manifest(
    writer: SafeArtifactWriter,
    manifest: RunManifest,
    diagnostics: list[str],
) -> None:
    manifest.summary["manifest_written"] = True
    try:
        writer.write_json("run_manifest.json", asdict(manifest))
    except Exception as exc:
        manifest.summary["manifest_written"] = False
        manifest.run_status = "failed"
        manifest.is_complete = False
        manifest.is_degraded = True
        diagnostic = f"Failed writing run manifest: {sanitize_error_class(exc)}"
        diagnostics.append(diagnostic)
        manifest.diagnostics = list(diagnostics)


def call_fubon_candles(
    historical_api: Any,
    symbol: str,
    from_date_str: str,
    to_date_str: str,
    timeframe: str = "D",
    adjusted: str = "true",
    fields: tuple[str, ...] = OHLCV_FIELDS,
) -> Any:
    """Invoke Fubon historical.candles with dynamic keyword adaptation."""
    if historical_api is None or not hasattr(historical_api, "candles"):
        raise AttributeError("historical API does not expose candles method")

    kwargs: dict[str, Any] = {
        "symbol": symbol,
        "from": from_date_str,
        "to": to_date_str,
        "timeframe": timeframe,
        "adjusted": adjusted,
        "fields": list(fields),
    }
    return historical_api.candles(**kwargs)


# --- 收盤階段擷取 ---

def capture_close_phase(
    sdk: Any,
    config: CaptureConfig,
    run_dir: Path,
) -> tuple[RunManifest, list[SymbolCandleCapture]]:
    """Execute phase close candidate capture for specified symbols."""
    validate_capture_window(config)
    run_started_at = datetime.datetime.now(datetime.timezone.utc)
    writer = SafeArtifactWriter(run_dir, config.max_total_bytes, config.max_response_bytes)
    diagnostics: list[str] = []

    cutoff_dt = datetime.datetime.combine(config.source_date, CLOSE_CUTOFF_TIME, tzinfo=TAIPEI_TZ)

    stock_api = getattr(getattr(getattr(sdk, "marketdata", None), "rest_client", None), "stock", None)
    historical_api = getattr(stock_api, "historical", None) if stock_api else None

    if historical_api is None:
        diagnostics.append("SDK marketdata.rest_client.stock.historical endpoint is unavailable")

    symbol_captures: list[SymbolCandleCapture] = []
    from_date = config.source_date - datetime.timedelta(days=DEFAULT_LOOKBACK_CALENDAR_DAYS)
    from_str = from_date.strftime("%Y-%m-%d")
    to_str = config.source_date.strftime("%Y-%m-%d")

    succeeded_count = 0
    degraded_count = 0
    failed_count = 0
    timeout_aborted = False

    for symbol in config.symbols:
        req_start_str: str | None = None
        resp_received_str: str | None = None
        failure_observed_str: str | None = None
        received_before_cutoff = False
        raw_response: Any = None
        raw_payload_hash: str | None = None
        raw_payload_bytes: int | None = None
        candle_count: int | None = None
        unique_candle_session_count: int | None = None
        source_date_bar_present: bool | None = None
        status = "failed"
        degraded_reasons: list[str] = []
        error_class: str | None = None

        if timeout_aborted:
            # 逾時後不得再為後續標的發出請求。
            failure_observed_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
            status = "failed"
            error_class = "AbortedAfterPriorTimeout"
            degraded_reasons.append("Aborted sequential capture because a prior symbol request timed out")
            failed_count += 1
        elif historical_api is None:
            failure_observed_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
            status = "failed"
            error_class = "HistoricalEndpointUnavailable"
            degraded_reasons.append("Historical candles endpoint unavailable in SDK")
            failed_count += 1
        else:
            try:
                req_start_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
                raw_response = execute_bounded_request(
                    lambda: call_fubon_candles(
                        historical_api,
                        symbol=symbol,
                        from_date_str=from_str,
                        to_date_str=to_str,
                        timeframe="D",
                        adjusted="true",
                        fields=OHLCV_FIELDS,
                    ),
                    timeout_seconds=config.request_timeout_seconds,
                )
                resp_received = datetime.datetime.now(datetime.timezone.utc)
                resp_received_str = resp_received.isoformat()

                norm_raw = normalize_payload(raw_response)
                raw_bytes = canonical_json_bytes(
                    norm_raw,
                    max_bytes=MAX_RAW_RESPONSE_BYTES,
                    already_normalized=True,
                )
                raw_response = norm_raw
                raw_payload_hash = sha256_digest(raw_bytes)
                raw_payload_bytes = len(raw_bytes)
                (
                    response_valid,
                    source_date_bar_present,
                    candle_count,
                    unique_candle_session_count,
                    validation_error,
                ) = _validate_candle_payload(norm_raw, config.source_date)

                # 以台北時區判斷決策截止時間。
                received_taipei = resp_received.astimezone(TAIPEI_TZ)
                received_before_cutoff = received_taipei <= cutoff_dt

                if not response_valid:
                    failure_observed_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
                    status = "failed"
                    error_class = "MalformedCandlePayload"
                    degraded_reasons.append(validation_error or "Candle payload failed validation")
                    failed_count += 1
                elif not received_before_cutoff:
                    status = "degraded_late"
                    degraded_reasons.append(
                        f"Response completed at {received_taipei.isoformat()}, "
                        f"later than 17:00:00 Taipei decision cutoff ({cutoff_dt.isoformat()})"
                    )
                    degraded_count += 1
                elif source_date_bar_present is not True:
                    status = "degraded_source_date_unverified"
                    degraded_reasons.append(
                        "Provider payload did not expose a verifiable candle dated on the requested source date"
                    )
                    degraded_count += 1
                else:
                    status = "success"
                    succeeded_count += 1

            except TimeoutError:
                failure_observed_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
                timeout_aborted = True
                status = "failed"
                error_class = "RequestTimeout"
                degraded_reasons.append(f"Request exceeded timeout bound of {config.request_timeout_seconds}s")
                diagnostics.append(f"Symbol {symbol} timed out after {config.request_timeout_seconds}s; aborting subsequent requests")
                failed_count += 1

            except Exception as exc:
                failure_observed_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
                raw_response = None
                status = "failed"
                error_class = sanitize_error_class(exc)
                degraded_reasons.append(f"Candles request failed with error: {error_class}")
                failed_count += 1

        capture_record = SymbolCandleCapture(
            source_id="fubon_historical_candles",
            symbol=symbol,
            local_timezone=TAIPEI_TZ_NAME,
            source_date=to_str,
            timeframe="D",
            adjusted=True,
            lookback_calendar_days=DEFAULT_LOOKBACK_CALENDAR_DAYS,
            requested_window={"from": from_str, "to": to_str},
            requested_fields=list(OHLCV_FIELDS),
            request_started_at_utc=req_start_str,
            response_received_at_utc=resp_received_str,
            failure_observed_at_utc=failure_observed_str,
            decision_cutoff_taipei=cutoff_dt.isoformat(),
            received_before_cutoff=received_before_cutoff,
            source_date_bar_present=source_date_bar_present,
            status=status,
            degraded_reasons=degraded_reasons,
            error_class=error_class,
            canonical_payload_hash=raw_payload_hash,
            canonical_payload_bytes=raw_payload_bytes,
            candle_count=candle_count,
            unique_candle_session_count=unique_candle_session_count,
            raw_sdk_response=raw_response,
        )

        # 寫入標的原件，並將寫入失敗計入失敗數。
        rel_path = f"candles/{symbol}_candles_{DEFAULT_LOOKBACK_CALENDAR_DAYS}d.json"
        try:
            writer.write_json(rel_path, asdict(capture_record))
        except Exception as write_err:
            err_cls = sanitize_error_class(write_err)
            diagnostics.append(f"Failed writing artifact for {symbol}: {err_cls}")
            if status == "success":
                succeeded_count -= 1
                failed_count += 1
            elif status.startswith("degraded"):
                degraded_count -= 1
                failed_count += 1
            capture_record.status = "failed"
            capture_record.error_class = err_cls
            capture_record.failure_observed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            capture_record.degraded_reasons.append(f"Artifact write failed: {err_cls}")

        symbol_captures.append(capture_record)

    run_completed_at = datetime.datetime.now(datetime.timezone.utc)

    # 彙總整體執行狀態。
    is_complete = (failed_count == 0 and degraded_count == 0 and len(symbol_captures) == len(config.symbols))
    is_degraded = (degraded_count > 0 or failed_count > 0)
    run_status = "completed" if is_complete else ("completed_with_degraded" if failed_count == 0 else "failed")

    manifest = RunManifest(
        run_id=run_dir.name.split("_")[-1],
        phase="close",
        source_date=to_str,
        local_timezone=TAIPEI_TZ_NAME,
        cutoff_time_taipei=cutoff_dt.isoformat(),
        run_started_at_utc=run_started_at.isoformat(),
        run_completed_at_utc=run_completed_at.isoformat(),
        run_status=run_status,
        is_complete=is_complete,
        is_degraded=is_degraded,
        symbols_requested=list(config.symbols),
        symbols_count=len(config.symbols),
        sdk_name="fubon_neo",
        sdk_version=getattr(sys.modules.get("fubon_neo"), "__version__", None),
        python_version=sys.version,
        platform=sys.platform,
        auth_status="authenticated",
        auth_error_class=None,
        adjusted_price_note=ADJUSTED_PRICE_DISCLAIMER,
        data_use_restriction=DATA_USE_RESTRICTION_DISCLAIMER,
        summary={
            "total_symbols": len(config.symbols),
            "succeeded": succeeded_count,
            "degraded": degraded_count,
            "failed": failed_count,
            "data_artifact_bytes": writer.total_bytes_written,
        },
        artifacts=writer.artifacts_manifest,
        diagnostics=diagnostics,
    )

    _write_run_manifest(writer, manifest, diagnostics)

    return manifest, symbol_captures


# --- 開盤階段擷取 ---

def capture_open_phase(
    sdk: Any,
    config: CaptureConfig,
    run_dir: Path,
) -> tuple[RunManifest, list[SymbolQuoteCapture], IndexStreamCapture]:
    """Execute phase open candidate capture for quotes and IR0001 WebSocket index."""
    validate_capture_window(config)
    run_started_at = datetime.datetime.now(datetime.timezone.utc)
    wait_started_monotonic = time.monotonic()
    writer = SafeArtifactWriter(run_dir, config.max_total_bytes, config.max_response_bytes)
    diagnostics: list[str] = []

    market_open_dt = datetime.datetime.combine(config.source_date, OPEN_MARKET_TIME, tzinfo=TAIPEI_TZ)
    cutoff_dt = datetime.datetime.combine(config.source_date, OPEN_CUTOFF_TIME, tzinfo=TAIPEI_TZ)
    source_date_str = config.source_date.strftime("%Y-%m-%d")

    # 1. 啟動 IR0001 指數事件的 WebSocket 接收流程。
    ws_client = getattr(getattr(sdk, "marketdata", None), "websocket_client", None)
    ws_stock = getattr(ws_client, "stock", None) if ws_client else None

    events_list: list[IndexEventRecord] = []
    events_lock = threading.Lock()
    event_overflow_detected = False
    event_after_cutoff_detected = False
    cutoff_wait_completed = False
    event_artifact_bytes = 2048
    event_count_received = 0
    event_count_dropped = 0
    ws_status = "unavailable"
    ws_error_class: str | None = None
    ws_operation_timed_out = False
    stream_started_at_str = datetime.datetime.now(datetime.timezone.utc).isoformat()

    has_ws_methods = (
        ws_stock is not None
        and hasattr(ws_stock, "on")
        and hasattr(ws_stock, "connect")
        and hasattr(ws_stock, "subscribe")
    )

    if not has_ws_methods:
        ws_status = "unavailable"
        ws_error_class = "WebSocketInterfaceMissing"
        diagnostics.append("SDK marketdata.websocket_client.stock interface is unavailable or incomplete")
    else:
        def on_index_message(message: Any) -> None:
            nonlocal event_overflow_detected, event_after_cutoff_detected, event_artifact_bytes
            nonlocal event_count_received, event_count_dropped
            receipt_utc = datetime.datetime.now(datetime.timezone.utc)
            receipt_utc_str = receipt_utc.isoformat()
            receipt_taipei = receipt_utc.astimezone(TAIPEI_TZ)
            before_cutoff = receipt_taipei <= cutoff_dt

            try:
                norm_msg = normalize_payload(message)
                msg_bytes = canonical_json_bytes(
                    norm_msg,
                    max_bytes=MAX_INDEX_STREAM_BYTES,
                    already_normalized=True,
                )
                digest = sha256_digest(msg_bytes)
            except Exception:
                with events_lock:
                    event_overflow_detected = True
                    event_count_received += 1
                    event_count_dropped += 1
                    if not before_cutoff:
                        event_after_cutoff_detected = True
                return

            data_obj = norm_msg.get("data") if isinstance(norm_msg, dict) else None
            p_time = None
            p_index = None
            if isinstance(data_obj, dict):
                p_time = data_obj.get("time")
                p_index = data_obj.get("index")
            elif isinstance(norm_msg, dict):
                p_time = norm_msg.get("time")
                p_index = norm_msg.get("index")

            with events_lock:
                event_count_received += 1
                if not before_cutoff:
                    event_after_cutoff_detected = True
                if len(events_list) < MAX_WEBSOCKET_EVENTS:
                    record = IndexEventRecord(
                        event_seq=len(events_list) + 1,
                        local_received_at_utc=receipt_utc_str,
                        local_timezone=TAIPEI_TZ_NAME,
                        provider_time=p_time,
                        provider_index=p_index,
                        received_before_cutoff=before_cutoff,
                        payload_sha256=digest,
                        event_payload=norm_msg,
                    )
                    try:
                        record_bytes = len(
                            canonical_json_bytes(
                                asdict(record),
                                max_bytes=MAX_INDEX_STREAM_BYTES,
                            )
                        )
                    except Exception:
                        event_overflow_detected = True
                        event_count_dropped += 1
                    else:
                        if event_artifact_bytes + record_bytes <= MAX_INDEX_STREAM_BYTES:
                            events_list.append(record)
                            event_artifact_bytes += record_bytes
                        else:
                            event_overflow_detected = True
                            event_count_dropped += 1
                else:
                    event_overflow_detected = True
                    event_count_dropped += 1

        active_ws: Any = ws_stock
        try:
            execute_bounded_request(
                lambda: active_ws.on("message", on_index_message),
                timeout_seconds=WEBSOCKET_OPERATION_TIMEOUT_SECONDS,
            )
            execute_bounded_request(
                active_ws.connect,
                timeout_seconds=WEBSOCKET_OPERATION_TIMEOUT_SECONDS,
            )
            stream_started_at_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
            execute_bounded_request(
                lambda: active_ws.subscribe({"channel": "indices", "symbol": "IR0001"}),
                timeout_seconds=WEBSOCKET_OPERATION_TIMEOUT_SECONDS,
            )
            ws_status = "streaming"
        except Exception as ws_err:
            ws_status = "failed"
            ws_operation_timed_out = isinstance(ws_err, TimeoutError)
            ws_error_class = "WebSocketOperationTimeout" if ws_operation_timed_out else sanitize_error_class(ws_err)
            diagnostics.append(f"WebSocket connect/subscribe failed: {ws_error_class}")

    # 2. 等到台北時間 09:00:05 後再查詢個股開盤報價。
    now_taipei = datetime.datetime.now(datetime.timezone.utc).astimezone(TAIPEI_TZ)
    preopen_ready = now_taipei >= market_open_dt + datetime.timedelta(seconds=5)
    if now_taipei < market_open_dt + datetime.timedelta(seconds=5):
        wait_seconds = (market_open_dt + datetime.timedelta(seconds=5) - now_taipei).total_seconds()
        remaining_budget = max(0.0, config.max_wait_seconds - (time.monotonic() - wait_started_monotonic))
        bounded_preopen_wait = min(max(0.0, wait_seconds), remaining_budget)
        time.sleep(bounded_preopen_wait)
        preopen_ready = datetime.datetime.now(datetime.timezone.utc).astimezone(TAIPEI_TZ) >= (
            market_open_dt + datetime.timedelta(seconds=5)
        )

    # 3. 依序查詢明確指定的標的，請求逾時後停止後續查詢。
    stock_api = getattr(getattr(getattr(sdk, "marketdata", None), "rest_client", None), "stock", None)
    intraday_api = getattr(stock_api, "intraday", None) if stock_api else None

    quote_captures: list[SymbolQuoteCapture] = []
    quote_succeeded = 0
    quote_degraded = 0
    quote_failed = 0
    timeout_aborted = ws_operation_timed_out

    for symbol in config.symbols:
        req_start_str: str | None = None
        resp_received_str: str | None = None
        failure_observed_str: str | None = None
        received_before_cutoff = False
        raw_response: Any = None
        raw_payload_hash: str | None = None
        raw_payload_bytes: int | None = None
        open_price: Any = None
        open_time: Any = None
        last_updated: Any = None
        provider_source_date_verified: bool | None = None
        status = "failed"
        degraded_reasons: list[str] = []
        error_class: str | None = None

        now_for_quote = datetime.datetime.now(datetime.timezone.utc).astimezone(TAIPEI_TZ)
        if not preopen_ready:
            failure_observed_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
            error_class = "OpenStartWaitBoundExceeded"
            degraded_reasons.append("Wait bound expired before the 09:00:05 quote start")
            quote_failed += 1
        elif now_for_quote >= cutoff_dt:
            failure_observed_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
            error_class = "QuoteWindowElapsed"
            degraded_reasons.append("Quote request skipped because the 09:05 maturity cutoff had passed")
            quote_failed += 1
        elif timeout_aborted:
            failure_observed_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
            status = "failed"
            error_class = "AbortedAfterPriorTimeout"
            degraded_reasons.append("Aborted sequential capture because a prior symbol request timed out")
            quote_failed += 1
        elif intraday_api is None or not hasattr(intraday_api, "quote"):
            failure_observed_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
            status = "failed"
            error_class = "IntradayQuoteUnavailable"
            degraded_reasons.append("stock.intraday.quote endpoint unavailable in SDK")
            quote_failed += 1
        else:
            try:
                req_start_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
                raw_response = execute_bounded_request(
                    lambda: intraday_api.quote(symbol=symbol),
                    timeout_seconds=config.request_timeout_seconds,
                )
                resp_received = datetime.datetime.now(datetime.timezone.utc)
                resp_received_str = resp_received.isoformat()

                norm_quote = normalize_payload(raw_response)
                raw_bytes = canonical_json_bytes(
                    norm_quote,
                    max_bytes=MAX_RAW_RESPONSE_BYTES,
                    already_normalized=True,
                )
                raw_response = norm_quote
                raw_payload_hash = sha256_digest(raw_bytes)
                raw_payload_bytes = len(raw_bytes)

                received_taipei = resp_received.astimezone(TAIPEI_TZ)
                received_before_cutoff = received_taipei <= cutoff_dt

                if isinstance(norm_quote, dict):
                    open_price = norm_quote.get("openPrice")
                    open_time = norm_quote.get("openTime")
                    last_updated = norm_quote.get("lastUpdated")
                    date_checks = [
                        _provider_timestamp_matches_date(open_time, config.source_date),
                        _provider_timestamp_matches_date(last_updated, config.source_date),
                    ]
                    known_checks = [value for value in date_checks if value is not None]
                    if known_checks:
                        provider_source_date_verified = any(known_checks) and all(
                            value is True for value in known_checks
                        )

                if not received_before_cutoff:
                    status = "degraded_late"
                    degraded_reasons.append(
                        f"Quote response received at {received_taipei.isoformat()}, "
                        f"later than 09:05:00 Taipei label-maturity cutoff ({cutoff_dt.isoformat()})"
                    )
                    quote_degraded += 1
                elif _contains_unserializable_marker(norm_quote):
                    status = "failed"
                    error_class = "MalformedQuotePayload"
                    degraded_reasons.append("SDK quote response contains unsupported payload values")
                    quote_failed += 1
                elif not _is_positive_price(open_price):
                    status = "degraded_missing_open"
                    degraded_reasons.append("openPrice is missing, non-numeric, non-finite, or non-positive")
                    quote_degraded += 1
                elif provider_source_date_verified is not True:
                    status = "degraded_source_date_unverified"
                    degraded_reasons.append("provider open timestamps do not verify the requested Taipei session date")
                    quote_degraded += 1
                else:
                    status = "success"
                    quote_succeeded += 1

            except TimeoutError:
                failure_observed_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
                timeout_aborted = True
                status = "failed"
                error_class = "RequestTimeout"
                degraded_reasons.append(f"Request exceeded timeout bound of {config.request_timeout_seconds}s")
                diagnostics.append(f"Symbol {symbol} quote request timed out; aborting subsequent requests")
                quote_failed += 1

            except Exception as exc:
                failure_observed_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
                raw_response = None
                status = "failed"
                error_class = sanitize_error_class(exc)
                degraded_reasons.append(f"Quote request failed with error: {error_class}")
                quote_failed += 1

        capture_record = SymbolQuoteCapture(
            source_id="fubon_intraday_quote",
            symbol=symbol,
            local_timezone=TAIPEI_TZ_NAME,
            source_date=source_date_str,
            request_started_at_utc=req_start_str,
            response_received_at_utc=resp_received_str,
            failure_observed_at_utc=failure_observed_str,
            maturity_cutoff_taipei=cutoff_dt.isoformat(),
            received_before_cutoff=received_before_cutoff,
            provider_open_price=open_price,
            provider_open_time=open_time,
            provider_last_updated=last_updated,
            provider_source_date_verified=provider_source_date_verified,
            status=status,
            degraded_reasons=degraded_reasons,
            error_class=error_class,
            canonical_payload_hash=raw_payload_hash,
            canonical_payload_bytes=raw_payload_bytes,
            raw_sdk_response=raw_response,
        )

        rel_path = f"quotes/{symbol}_open_quote.json"
        try:
            writer.write_json(rel_path, asdict(capture_record))
        except Exception as write_err:
            err_cls = sanitize_error_class(write_err)
            diagnostics.append(f"Failed writing quote artifact for {symbol}: {err_cls}")
            if status == "success":
                quote_succeeded -= 1
                quote_failed += 1
            elif status.startswith("degraded"):
                quote_degraded -= 1
                quote_failed += 1
            capture_record.status = "failed"
            capture_record.error_class = err_cls
            capture_record.failure_observed_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            capture_record.degraded_reasons.append(f"Artifact write failed: {err_cls}")

        quote_captures.append(capture_record)

    # 4. 在執行總等待預算內等候至截止時間。
    now_taipei = datetime.datetime.now(datetime.timezone.utc).astimezone(TAIPEI_TZ)
    if ws_status == "streaming" and now_taipei < cutoff_dt:
        wait_seconds = (cutoff_dt - now_taipei).total_seconds()
        remaining_budget = max(0.0, config.max_wait_seconds - (time.monotonic() - wait_started_monotonic))
        bounded_wait = min(max(0.0, wait_seconds), remaining_budget)
        time.sleep(bounded_wait)
        now_taipei = datetime.datetime.now(datetime.timezone.utc).astimezone(TAIPEI_TZ)
    cutoff_wait_completed = now_taipei >= cutoff_dt

    # 5. 在截止時間停止 WebSocket。
    if ws_status == "streaming" and ws_stock is not None:
        try:
            if hasattr(ws_stock, "disconnect") and callable(ws_stock.disconnect):
                close_method = ws_stock.disconnect
            elif hasattr(ws_stock, "close") and callable(ws_stock.close):
                close_method = ws_stock.close
            else:
                raise AttributeError("WebSocket client has no close method")
            execute_bounded_request(
                close_method,
                timeout_seconds=WEBSOCKET_OPERATION_TIMEOUT_SECONDS,
            )
            ws_status = "completed"
        except Exception as close_err:
            close_error_class = (
                "WebSocketCloseTimeout" if isinstance(close_err, TimeoutError) else sanitize_error_class(close_err)
            )
            diagnostics.append(f"WebSocket disconnect error: {close_error_class}")
            ws_status = "degraded"
            ws_error_class = close_error_class

    if not cutoff_wait_completed and ws_status in {"completed", "streaming"}:
        ws_status = "degraded"
        ws_error_class = "WebSocketCutoffNotReached"
        diagnostics.append("WebSocket wait bound expired before the 09:05 maturity cutoff")

    stream_stopped_at_str = datetime.datetime.now(datetime.timezone.utc).isoformat()

    # 核對停止時間是否落在截止時間範圍內。
    stopped_taipei = datetime.datetime.now(datetime.timezone.utc).astimezone(TAIPEI_TZ)
    if stopped_taipei > cutoff_dt + datetime.timedelta(seconds=15):
        if ws_status == "completed":
            ws_status = "degraded"
            diagnostics.append("WebSocket streaming terminated significantly past 09:05:00 cutoff")

    if event_after_cutoff_detected:
        ws_status = "degraded"
        ws_error_class = "WebSocketEventsAfterCutoff"
        diagnostics.append("IR0001 events were received after the 09:05 maturity cutoff")

    # 事件串流溢位時將結果降級。
    if event_overflow_detected:
        ws_status = "degraded"
        ws_error_class = "WebSocketEventCapOverflow"
        diagnostics.append("IR0001 WebSocket stream exceeded its event-count or artifact-byte cap")

    # 沒有收到事件時將結果降級。
    with events_lock:
        events_copy = list(events_list)

    if ws_status == "completed" and len(events_copy) == 0:
        ws_status = "degraded"
        ws_error_class = "ZeroEventsRecorded"
        diagnostics.append("IR0001 index stream closed with 0 events recorded")

    index_capture = IndexStreamCapture(
        source_id="fubon_websocket_indices",
        channel="indices",
        symbol="IR0001",
        index_kind="unknown",
        official_taiex_tri=False,
        total_return_eligible=False,
        benchmark_0905_receipt=False,
        local_timezone=TAIPEI_TZ_NAME,
        source_date=source_date_str,
        stream_started_at_utc=stream_started_at_str,
        stream_stopped_at_utc=stream_stopped_at_str,
        maturity_cutoff_taipei=cutoff_dt.isoformat(),
        cutoff_reached=cutoff_wait_completed,
        websocket_status=ws_status,
        error_class=ws_error_class,
        total_events_received=event_count_received,
        total_events_recorded=len(events_copy),
        events_dropped=event_count_dropped,
        index_open_convention_note=INDEX_OPEN_CONVENTION_DISCLAIMER,
        events=events_copy,
    )

    try:
        writer.write_json("indices/IR0001_websocket_events.json", asdict(index_capture))
    except Exception as idx_err:
        ws_status = "failed"
        ws_error_class = sanitize_error_class(idx_err)
        index_capture.websocket_status = "failed"
        index_capture.error_class = ws_error_class
        diagnostics.append(f"Failed writing index stream artifact: {ws_error_class}")

    run_completed_at = datetime.datetime.now(datetime.timezone.utc)

    # 彙總整體執行狀態。
    is_ws_healthy = (
        ws_status == "completed"
        and len(events_copy) > 0
        and not event_overflow_detected
        and ws_error_class is None
    )
    is_complete = (
        quote_failed == 0
        and quote_degraded == 0
        and len(quote_captures) == len(config.symbols)
        and is_ws_healthy
    )
    is_degraded = (quote_degraded > 0 or quote_failed > 0 or not is_ws_healthy)
    run_status = "completed" if is_complete else ("completed_with_degraded" if quote_failed == 0 else "failed")

    manifest = RunManifest(
        run_id=run_dir.name.split("_")[-1],
        phase="open",
        source_date=source_date_str,
        local_timezone=TAIPEI_TZ_NAME,
        cutoff_time_taipei=cutoff_dt.isoformat(),
        run_started_at_utc=run_started_at.isoformat(),
        run_completed_at_utc=run_completed_at.isoformat(),
        run_status=run_status,
        is_complete=is_complete,
        is_degraded=is_degraded,
        symbols_requested=list(config.symbols),
        symbols_count=len(config.symbols),
        sdk_name="fubon_neo",
        sdk_version=getattr(sys.modules.get("fubon_neo"), "__version__", None),
        python_version=sys.version,
        platform=sys.platform,
        auth_status="authenticated",
        auth_error_class=None,
        adjusted_price_note=ADJUSTED_PRICE_DISCLAIMER,
        data_use_restriction=DATA_USE_RESTRICTION_DISCLAIMER,
        summary={
            "total_symbols": len(config.symbols),
            "quotes_succeeded": quote_succeeded,
            "quotes_degraded": quote_degraded,
            "quotes_failed": quote_failed,
            "websocket_events_recorded": len(events_copy),
            "websocket_events_received": event_count_received,
            "websocket_events_dropped": event_count_dropped,
            "websocket_status": ws_status,
            "data_artifact_bytes": writer.total_bytes_written,
        },
        artifacts=writer.artifacts_manifest,
        diagnostics=diagnostics,
    )

    _write_run_manifest(writer, manifest, diagnostics)

    return manifest, quote_captures, index_capture
