"""Phase 5 formal_daily_input_producer Golden Characterization Tests.

在拆分 ``data_module/formal_daily_input_producer.py`` 之前鎖定 Decimal／整數
嚴格型別、時區與日期防線、TEMP 寫入邊界、不可變收據冪等性與雜湊決定性契約。
所有測試僅使用記憶體與隔離暫存目錄，不接觸正式資料或排程。
"""

from __future__ import annotations

import json
import tempfile
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from data_module import formal_daily_input_producer as fdp


def test_numeric_and_bool_validators_reject_float_and_bool_coercion() -> None:
    assert fdp._finite_decimal("123.4500", "price") == Decimal("123.4500")
    assert fdp._finite_decimal(Decimal("0"), "price") == Decimal("0")
    for bad in (1.5, True, False, Decimal("NaN"), Decimal("Infinity"), "abc"):
        with pytest.raises(fdp.FormalDailyInputProducerError):
            fdp._finite_decimal(bad, "price")

    assert fdp._required_nonnegative_int(0, "qty") == 0
    assert fdp._required_nonnegative_int("1000", "qty") == 1000
    for bad_int in (True, False, -1, 1.0, "1.5"):
        with pytest.raises(fdp.FormalDailyInputProducerError):
            fdp._required_nonnegative_int(bad_int, "qty")

    assert fdp._strict_sqlite_bool(0, "flag") is False
    assert fdp._strict_sqlite_bool(1, "flag") is True
    with pytest.raises(fdp.FormalDailyInputProducerError):
        fdp._strict_sqlite_bool(2, "flag")


def test_canonical_date_and_timezone_aware_datetime_guards() -> None:
    assert fdp._canonical_date_text("2026-12-28", "d") == "2026-12-28"
    assert fdp._required_date_object("2026-12-28", "d") == date(2026, 12, 28)
    for bad_date in ("2026-12-28T00:00:00", "2026/12/28", "2026-2-8", ""):
        with pytest.raises(fdp.FormalDailyInputProducerError):
            fdp._canonical_date_text(bad_date, "d")

    parsed = fdp._aware_datetime("2026-12-28T08:25:00Z", "ts")
    assert parsed.tzinfo is not None
    assert parsed.astimezone(timezone.utc).hour == 8
    with pytest.raises(fdp.FormalDailyInputProducerError):
        fdp._aware_datetime("2026-12-28T08:25:00", "ts")
    with pytest.raises(fdp.FormalDailyInputProducerError):
        fdp._aware_datetime(datetime(2026, 12, 28, 8, 25), "ts")


def test_canonical_json_and_payload_hash_are_deterministic() -> None:
    a = {"b": 2, "a": "台積電"}
    b = {"a": "台積電", "b": 2}
    assert fdp._canonical_json(a) == fdp._canonical_json(b) == '{"a":"台積電","b":2}'
    digest_a = fdp._payload_hash(a)
    digest_b = fdp._payload_hash(b)
    assert digest_a == digest_b
    assert fdp._is_sha256(digest_a)
    assert not fdp._is_sha256(digest_a[7:])  # 缺少 sha256: 前綴


def test_immutable_json_and_temp_path_boundaries(tmp_path: Path) -> None:
    # 寫入不可變 JSON：首次成功，第二次覆寫必須 fail-closed
    target = tmp_path / "receipt.json"
    fdp._write_immutable_json(target, {"schema": "v1", "ok": True})
    assert json.loads(target.read_text(encoding="utf-8")) == {"schema": "v1", "ok": True}
    with pytest.raises(fdp.FormalDailyInputProducerError, match="already exists"):
        fdp._write_immutable_json(target, {"schema": "v1", "ok": False})

    # immutable bytes or match：相同內容冪等，不同內容拒寫
    blob_path = tmp_path / "blob.bin"
    fdp._write_immutable_bytes_or_match(blob_path, b"exact-bytes", "blob")
    fdp._write_immutable_bytes_or_match(blob_path, b"exact-bytes", "blob")
    with pytest.raises(fdp.FormalDailyInputProducerError):
        fdp._write_immutable_bytes_or_match(blob_path, b"tampered-bytes", "blob")

    # TEMP boundary：非 OS TEMP 路徑必須拒絶
    temp_child = Path(tempfile.gettempdir()).resolve() / "baldr_temp_guard_check"
    fdp._require_temp_path(temp_child, "candidate_root")
    non_temp = Path("C:/Baldr_Not_Under_Temp/candidate")
    with pytest.raises(fdp.FormalDailyInputProducerError, match="TEMP"):
        fdp._require_temp_path(non_temp, "candidate_root")


def test_read_symbols_requires_sorted_unique_nonempty_list(tmp_path: Path) -> None:
    valid = tmp_path / "symbols_ok.json"
    valid.write_text(json.dumps(["0050", "2330", "2454"]), encoding="utf-8")
    assert fdp._read_symbols(valid) == ("0050", "2330", "2454")

    unsorted = tmp_path / "symbols_unsorted.json"
    unsorted.write_text(json.dumps(["2330", "0050"]), encoding="utf-8")
    with pytest.raises(fdp.FormalDailyInputProducerError, match="sorted and unique"):
        fdp._read_symbols(unsorted)

    dup = tmp_path / "symbols_dup.json"
    dup.write_text(json.dumps(["2330", "2330"]), encoding="utf-8")
    with pytest.raises(fdp.FormalDailyInputProducerError, match="sorted and unique"):
        fdp._read_symbols(dup)


def test_paper_rows_content_hash_changes_on_any_row_mutation() -> None:
    snap_a = [{"snapshot_id": "s1", "decision_date": "2026-12-28", "content_hash": fdp._payload_hash({"v": 1})}]
    snap_b = [{"snapshot_id": "s1", "decision_date": "2026-12-28", "content_hash": fdp._payload_hash({"v": 2})}]
    h_a1 = fdp._paper_rows_content_hash(snap_a, schema_version="v1")
    h_a2 = fdp._paper_rows_content_hash(snap_a, schema_version="v1")
    h_b = fdp._paper_rows_content_hash(snap_b, schema_version="v1")
    assert h_a1 == h_a2
    assert h_a1 != h_b
