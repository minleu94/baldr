"""Gate 2 逐日收據鏈、Action Items 登錄與 Backup/Restore/Disable-First/Rollback 隔離演練。

本模組為隔離治理與稽核工具：
- 全程維持 ``production_scheduler_allowed=False`` 與 ``formal_credit=False``。
- 嚴禁寫入正式資料庫目錄（``FA_Data``）；所有資料庫演練均在指定隔離工作目錄內進行。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
from typing import Any


PRODUCTION_DATA_GUARD_MARKERS = ("fa_data",)
VALID_ACTION_STATUSES = ("open", "in_progress", "resolved")
ALLOWED_ACTION_TRANSITIONS: dict[str, frozenset[str]] = {
    "open": frozenset({"in_progress"}),
    "in_progress": frozenset({"resolved"}),
    "resolved": frozenset(),
}
VALID_VERIFIED_BUSINESS_STATUSES = frozenset({"pass", "passed", "ok", "complete", "succeeded"})


class Gate2RehearsalAuditError(ValueError):
    """Gate 2 治理收據、覆盤登錄或隔離演練違反安全契約。"""


def canonical_json(payload: Mapping[str, Any]) -> str:
    """以鍵排序與固定分隔符產生可重現的 canonical JSON 字串。"""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_payload_sha256(payload: Mapping[str, Any]) -> str:
    """計算 canonical JSON 內容的 ``sha256:<hex>`` 雜湊。"""
    digest = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def compute_file_sha256(path: Path) -> str:
    """計算指定檔案的 ``sha256:<hex>`` 雜湊。"""
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            hasher.update(chunk)
    return f"sha256:{hasher.hexdigest()}"


def _normalize_sha256(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise Gate2RehearsalAuditError(f"{field_name} 必須為字串")
    text = value.strip().lower()
    if text.startswith("sha256:"):
        hex_part = text[7:]
    else:
        hex_part = text
    if len(hex_part) != 64 or any(ch not in "0123456789abcdef" for ch in hex_part):
        raise Gate2RehearsalAuditError(f"{field_name} 不是有效的 SHA-256 雜湊")
    return f"sha256:{hex_part}"


def _parse_iso_date(value: object, field_name: str) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        raise Gate2RehearsalAuditError(f"{field_name} 必須為 YYYY-MM-DD 日期")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise Gate2RehearsalAuditError(f"{field_name} 日期格式無效: {value}") from error
    if parsed.isoformat() != value:
        raise Gate2RehearsalAuditError(f"{field_name} 必須使用標準 YYYY-MM-DD 格式")
    return parsed


def _is_non_empty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_strict_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def verify_daily_receipt_chain(
    receipts: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """核對逐日收據 SHA-256、交易日與週末分流、排程實例綁定狀態。

    無論收據內容為何，皆強制維持 ``production_scheduler_allowed=False``。
    若任一收據出現重複日期、未依日期排序、雜湊不符或宣稱啟用正式排程，
    皆會記錄於 ``blockers`` 並使 ``chain_valid=False``。
    """
    if not isinstance(receipts, Sequence) or isinstance(receipts, (str, bytes)):
        raise Gate2RehearsalAuditError("receipts 必須為序列")

    blockers: list[str] = []
    items: list[dict[str, Any]] = []
    seen_dates: set[date] = set()
    previous_date: date | None = None

    trading_day_dates: list[str] = []
    weekend_dates: list[str] = []
    verified_dates: list[str] = []
    unverified_dates: list[str] = []

    if len(receipts) == 0:
        blockers.append("receipt_chain_empty")

    for idx, receipt in enumerate(receipts):
        if not isinstance(receipt, Mapping):
            raise Gate2RehearsalAuditError(f"第 {idx} 筆收據必須為對映物件")

        raw_date = receipt.get("receipt_date", receipt.get("date"))
        receipt_day = _parse_iso_date(raw_date, f"receipts[{idx}].receipt_date")
        day_str = receipt_day.isoformat()

        if receipt_day in seen_dates:
            blockers.append(f"duplicate_receipt_date:{day_str}")
        seen_dates.add(receipt_day)

        if previous_date is not None and receipt_day < previous_date:
            blockers.append(f"unsorted_receipt_date:{day_str}")
        previous_date = receipt_day

        # 交易日 vs 週末分流（週六=5、週日=6）
        inferred_day_type = "weekend" if receipt_day.weekday() >= 5 else "trading_day"
        declared_day_type = receipt.get("day_type")
        day_type_mismatch = (
            declared_day_type is not None and declared_day_type != inferred_day_type
        )
        if day_type_mismatch:
            blockers.append(
                f"day_type_mismatch:{day_str}:declared={declared_day_type}:actual={inferred_day_type}"
            )

        if inferred_day_type == "weekend":
            weekend_dates.append(day_str)
        else:
            trading_day_dates.append(day_str)

        # 正式排程安全鎖定檢查
        if receipt.get("production_scheduler_allowed") is True:
            blockers.append(f"production_scheduler_flag_violation:{day_str}")

        # SHA-256 核對
        unverified_reasons: list[str] = []
        raw_expected_hash = receipt.get("receipt_sha256", receipt.get("sha256"))
        sha_verified = False
        expected_hash: str | None = None
        actual_hash: str | None = None

        if raw_expected_hash is None:
            unverified_reasons.append("missing_sha256")
            blockers.append(f"missing_sha256:{day_str}")
        else:
            try:
                expected_hash = _normalize_sha256(raw_expected_hash, f"receipts[{idx}].sha256")
            except Gate2RehearsalAuditError:
                unverified_reasons.append("invalid_sha256_format")
                blockers.append(f"invalid_sha256_format:{day_str}")

        if expected_hash is not None:
            payload = receipt.get("payload")
            file_path_raw = receipt.get("file_path")
            if isinstance(payload, Mapping):
                actual_hash = compute_payload_sha256(payload)
                sha_verified = actual_hash == expected_hash
                if not sha_verified:
                    unverified_reasons.append("payload_sha256_mismatch")
                    blockers.append(f"payload_sha256_mismatch:{day_str}")
            elif _is_non_empty_str(file_path_raw):
                target_path = Path(str(file_path_raw))
                if not target_path.is_file():
                    unverified_reasons.append("receipt_file_missing")
                    blockers.append(f"receipt_file_missing:{day_str}")
                else:
                    actual_hash = compute_file_sha256(target_path)
                    sha_verified = actual_hash == expected_hash
                    if not sha_verified:
                        unverified_reasons.append("file_sha256_mismatch")
                        blockers.append(f"file_sha256_mismatch:{day_str}")
            else:
                unverified_reasons.append("missing_verifiable_source")
                blockers.append(f"missing_verifiable_source:{day_str}")

        # 排程實例綁定核對（交易日需驗實例 ID、觸發來源、exit code 與業務終態）
        scheduler_instance_id = receipt.get(
            "scheduler_instance_id", receipt.get("task_instance_id")
        )
        trigger_source = receipt.get("trigger_source")
        action_exit_code = receipt.get("action_exit_code")
        business_status = receipt.get("business_status")

        if inferred_day_type == "trading_day":
            if not _is_non_empty_str(scheduler_instance_id):
                unverified_reasons.append("missing_scheduler_instance_id")
            if not _is_non_empty_str(trigger_source):
                unverified_reasons.append("missing_trigger_source")
            if not _is_strict_int(action_exit_code) or action_exit_code != 0:
                unverified_reasons.append("nonzero_or_missing_action_exit_code")
            if (
                not isinstance(business_status, str)
                or business_status.strip().lower() not in VALID_VERIFIED_BUSINESS_STATUSES
            ):
                unverified_reasons.append("business_status_not_verified")
        else:
            # 週末屬於非交易日，若無排程實例但有完整非交易日收據與雜湊，仍需標明為 weekend 分流
            if receipt.get("weekend_skip_confirmed") is not True:
                unverified_reasons.append("weekend_skip_not_confirmed")

        if day_type_mismatch:
            unverified_reasons.append("day_type_mismatch")

        binding_status = "verified" if (sha_verified and not unverified_reasons) else "unverified"
        if binding_status == "verified":
            verified_dates.append(day_str)
        else:
            unverified_dates.append(day_str)

        items.append(
            {
                "receipt_date": day_str,
                "day_type": inferred_day_type,
                "binding_status": binding_status,
                "sha256_verified": sha_verified,
                "expected_sha256": expected_hash,
                "actual_sha256": actual_hash,
                "scheduler_instance_id": scheduler_instance_id if _is_non_empty_str(scheduler_instance_id) else None,
                "unverified_reasons": tuple(unverified_reasons),
            }
        )

    chain_valid = len(blockers) == 0 and len(unverified_dates) == 0 and len(receipts) > 0
    return {
        "chain_valid": chain_valid,
        "production_scheduler_allowed": False,
        "formal_credit": False,
        "total_receipts": len(receipts),
        "trading_day_count": len(trading_day_dates),
        "weekend_count": len(weekend_dates),
        "trading_day_dates": tuple(trading_day_dates),
        "weekend_dates": tuple(weekend_dates),
        "verified_count": len(verified_dates),
        "unverified_count": len(unverified_dates),
        "verified_dates": tuple(verified_dates),
        "unverified_dates": tuple(unverified_dates),
        "items": tuple(items),
        "blockers": tuple(blockers),
    }


@dataclass(frozen=True)
class ActionItemTransition:
    """單次 Action Item 狀態遷移紀錄。"""

    from_status: str
    to_status: str
    actor: str
    transitioned_at: str
    note: str = ""
    resolution_evidence_ref: str | None = None


@dataclass
class ActionItem:
    """Gate 2 真實覆盤追蹤項目。"""

    item_id: str
    title: str
    owner: str
    source_review_id: str
    severity: str = "medium"
    status: str = "open"
    due_date: str | None = None
    evidence_ref: str | None = None
    resolution_evidence_ref: str | None = None
    history: list[ActionItemTransition] = field(default_factory=list)


class ActionItemRegistry:
    """Gate 2 真實 Action Items 登錄與狀態機。

    規則：
    - 嚴格執行 ``open -> in_progress -> resolved`` 單向狀態遷移。
    - 轉為 ``resolved`` 時必須附帶可追溯的 ``resolution_evidence_ref``。
    - 嚴禁將 0 筆 action items 的 ``coverage_only`` 檢查冒充真實覆盤。
    """

    def __init__(self, *, review_id: str) -> None:
        if not _is_non_empty_str(review_id):
            raise Gate2RehearsalAuditError("review_id 不得為空")
        self._review_id = review_id.strip()
        self._items: dict[str, ActionItem] = {}

    @property
    def review_id(self) -> str:
        return self._review_id

    def add_item(
        self,
        *,
        item_id: str,
        title: str,
        owner: str,
        source_review_id: str | None = None,
        severity: str = "medium",
        due_date: str | None = None,
        evidence_ref: str | None = None,
    ) -> ActionItem:
        """建立一筆初始狀態為 ``open`` 的真實 action item。"""
        if not _is_non_empty_str(item_id):
            raise Gate2RehearsalAuditError("item_id 不得為空")
        if not _is_non_empty_str(title):
            raise Gate2RehearsalAuditError("title 不得為空")
        if not _is_non_empty_str(owner):
            raise Gate2RehearsalAuditError("owner 不得為空")
        effective_review_id = (source_review_id or self._review_id).strip()
        if not effective_review_id:
            raise Gate2RehearsalAuditError("source_review_id 不得為空")
        if severity not in {"low", "medium", "high", "critical"}:
            raise Gate2RehearsalAuditError(f"不支援的 severity: {severity}")
        if due_date is not None:
            _parse_iso_date(due_date, "due_date")

        clean_id = item_id.strip()
        if clean_id in self._items:
            raise Gate2RehearsalAuditError(f"重複的 action item_id: {clean_id}")

        item = ActionItem(
            item_id=clean_id,
            title=title.strip(),
            owner=owner.strip(),
            source_review_id=effective_review_id,
            severity=severity,
            status="open",
            due_date=due_date,
            evidence_ref=evidence_ref.strip() if isinstance(evidence_ref, str) and evidence_ref.strip() else None,
        )
        self._items[clean_id] = item
        return item

    def get_item(self, item_id: str) -> ActionItem:
        if item_id not in self._items:
            raise Gate2RehearsalAuditError(f"找不到 action item: {item_id}")
        return self._items[item_id]

    def list_items(self) -> tuple[ActionItem, ...]:
        return tuple(self._items.values())

    def transition(
        self,
        item_id: str,
        new_status: str,
        *,
        actor: str,
        note: str = "",
        resolution_evidence_ref: str | None = None,
        transitioned_at: datetime | None = None,
    ) -> ActionItem:
        """執行受控狀態遷移（僅允許 ``open -> in_progress -> resolved``）。"""
        item = self.get_item(item_id)
        if not _is_non_empty_str(actor):
            raise Gate2RehearsalAuditError("actor 不得為空")
        if new_status not in VALID_ACTION_STATUSES:
            raise Gate2RehearsalAuditError(f"無效狀態: {new_status}")

        allowed_targets = ALLOWED_ACTION_TRANSITIONS[item.status]
        if new_status not in allowed_targets:
            raise Gate2RehearsalAuditError(
                f"不允許的狀態遷移: {item.status} -> {new_status}"
            )

        clean_evidence: str | None = None
        if new_status == "resolved":
            if not _is_non_empty_str(resolution_evidence_ref):
                raise Gate2RehearsalAuditError(
                    "轉為 resolved 狀態時必須提供 resolution_evidence_ref"
                )
            clean_evidence = str(resolution_evidence_ref).strip()

        ts = transitioned_at or datetime.now(timezone.utc)
        if ts.tzinfo is None or ts.utcoffset() is None:
            raise Gate2RehearsalAuditError("transitioned_at 必須包含時區")

        record = ActionItemTransition(
            from_status=item.status,
            to_status=new_status,
            actor=actor.strip(),
            transitioned_at=ts.isoformat(),
            note=note.strip(),
            resolution_evidence_ref=clean_evidence,
        )
        item.status = new_status
        if clean_evidence is not None:
            item.resolution_evidence_ref = clean_evidence
        item.history.append(record)
        return item

    def evaluate_review_authenticity(
        self,
        *,
        claimed_mode: str = "real_review",
    ) -> dict[str, Any]:
        """判定覆盤是否為真實覆盤，防止 0 action items 的 ``coverage_only`` 冒充。"""
        if claimed_mode not in {"real_review", "coverage_only"}:
            raise Gate2RehearsalAuditError(f"無效的 claimed_mode: {claimed_mode}")

        counts = {"open": 0, "in_progress": 0, "resolved": 0}
        for item in self._items.values():
            counts[item.status] += 1

        total = len(self._items)
        blockers: list[str] = []
        if claimed_mode == "coverage_only":
            blockers.append("coverage_only_cannot_be_counted_as_real_review")
        if total == 0:
            blockers.append("zero_action_items_cannot_claim_real_review")

        is_authentic_real_review = (claimed_mode == "real_review") and (total > 0)
        classification = "real_review" if is_authentic_real_review else "coverage_only"
        return {
            "review_id": self._review_id,
            "claimed_mode": claimed_mode,
            "classification": classification,
            "is_authentic_real_review": is_authentic_real_review,
            "total_action_items": total,
            "status_counts": counts,
            "blockers": tuple(blockers),
            "formal_credit": False,
        }

    def assert_authentic_real_review(self, *, claimed_mode: str = "real_review") -> dict[str, Any]:
        """若 0 action items 或 ``coverage_only`` 試圖冒充真實覆盤，直接 fail-closed 拒絕。"""
        summary = self.evaluate_review_authenticity(claimed_mode=claimed_mode)
        if not summary["is_authentic_real_review"]:
            raise Gate2RehearsalAuditError(
                "禁止將 0 action items 或 coverage_only 檢查冒充為真實覆盤: "
                + ", ".join(summary["blockers"])
            )
        return summary


def _assert_not_production_data_path(path: Path, label: str) -> None:
    resolved_lower = str(path.expanduser().resolve()).lower().replace("\\", "/")
    for marker in PRODUCTION_DATA_GUARD_MARKERS:
        if f"/{marker}/" in resolved_lower or resolved_lower.endswith(f"/{marker}"):
            raise Gate2RehearsalAuditError(
                f"{label} 禁止指向正式資料庫路徑 ({marker}): {path}"
            )


def _sqlite_quick_check(db_path: Path) -> str:
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        row = conn.execute("PRAGMA quick_check").fetchone()
        return str(row[0]) if row else "failed"
    finally:
        conn.close()


def _sqlite_logical_content_hash(db_path: Path) -> str:
    """以唯讀方式計算 SQLite 全部使用者資料表結構與資料列的決定性 SHA-256。"""
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        tables = conn.execute(
            "SELECT name, sql FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        snapshot: list[dict[str, Any]] = []
        for table_name, table_sql in tables:
            quoted = '"' + str(table_name).replace('"', '""') + '"'
            rows = conn.execute(f"SELECT * FROM {quoted}").fetchall()
            normalized_rows = sorted(
                [json.dumps(list(r), ensure_ascii=False) for r in rows]
            )
            snapshot.append(
                {
                    "table": table_name,
                    "sql": table_sql,
                    "rows": normalized_rows,
                }
            )
        return compute_payload_sha256({"tables": snapshot})
    finally:
        conn.close()


def rehearse_backup_restore_disable_first_rollback(
    source_db_path: Path | str,
    working_dir: Path | str,
) -> dict[str, Any]:
    """在隔離工作目錄依序演練 disable-first、backup、受控寫入、restore 與 rollback。

    保證：
    - 嚴禁寫入正式資料庫目錄（``FA_Data``）。
    - ``source_db_path`` 全程唯讀，演練前後逐位元組 SHA-256 必須完全一致。
    - 演練結束後清理隔離演練暫存子目錄，驗證零殘留。
    """
    source_path = Path(source_db_path).expanduser().resolve()
    work_root = Path(working_dir).expanduser().resolve()

    if not source_path.is_file():
        raise Gate2RehearsalAuditError(f"來源 SQLite 檔案不存在: {source_path}")
    _assert_not_production_data_path(work_root, "working_dir")
    if source_path.parent == work_root or work_root in source_path.parents:
        # 允許測試時把暫存來源放在同一 tmp_path，但工作子目錄必須獨立隔離
        pass

    work_root.mkdir(parents=True, exist_ok=True)
    sandbox_dir = work_root / "_gate2_rehearsal_sandbox"
    if sandbox_dir.exists():
        raise Gate2RehearsalAuditError(f"隔離演練目錄已存在，拒絕覆寫: {sandbox_dir}")

    source_sha256_before = compute_file_sha256(source_path)
    source_quick_check = _sqlite_quick_check(source_path)
    if source_quick_check != "ok":
        raise Gate2RehearsalAuditError(f"來源 SQLite quick_check 失敗: {source_quick_check}")

    sandbox_dir.mkdir(parents=True, exist_ok=False)
    steps: list[dict[str, Any]] = []

    try:
        # 建立隔離工作副本（原檔全程不動）
        working_db = sandbox_dir / "working_copy.sqlite"
        shutil.copyfile(source_path, working_db)

        # (a) disable-first 旗標鎖定
        lock_file = sandbox_dir / "disable_first.lock.json"
        lock_payload = {
            "production_scheduler_allowed": False,
            "disabled_before_mutation": True,
            "formal_credit": False,
            "source_db_name": source_path.name,
            "locked_at": datetime.now(timezone.utc).isoformat(),
        }
        lock_file.write_text(canonical_json(lock_payload), encoding="utf-8")
        loaded_lock = json.loads(lock_file.read_text(encoding="utf-8"))
        if (
            loaded_lock.get("production_scheduler_allowed") is not False
            or loaded_lock.get("disabled_before_mutation") is not True
        ):
            raise Gate2RehearsalAuditError("disable-first 鎖定驗證失敗")
        steps.append(
            {
                "step": "disable_first",
                "passed": True,
                "production_scheduler_allowed": False,
                "lock_sha256": compute_file_sha256(lock_file),
            }
        )

        # (b) SQLite backup() + PRAGMA quick_check + SHA-256
        backup_db = sandbox_dir / "backup_copy.sqlite"
        src_conn = sqlite3.connect(str(working_db))
        dst_conn = sqlite3.connect(str(backup_db))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        backup_quick_check = _sqlite_quick_check(backup_db)
        if backup_quick_check != "ok":
            raise Gate2RehearsalAuditError(f"備份檔 quick_check 失敗: {backup_quick_check}")
        backup_sha256 = compute_file_sha256(backup_db)
        backup_content_hash = _sqlite_logical_content_hash(backup_db)
        steps.append(
            {
                "step": "backup",
                "passed": True,
                "quick_check": backup_quick_check,
                "backup_sha256": backup_sha256,
                "backup_content_hash": backup_content_hash,
            }
        )

        # (c) 模擬受控寫入（僅寫入隔離工作副本）
        mut_conn = sqlite3.connect(str(working_db))
        try:
            mut_conn.execute(
                "CREATE TABLE IF NOT EXISTS _gate2_rehearsal_mutation_probe "
                "(probe_id INTEGER PRIMARY KEY, marker TEXT NOT NULL)"
            )
            mut_conn.execute(
                "INSERT INTO _gate2_rehearsal_mutation_probe (marker) VALUES (?)",
                ("controlled_rehearsal_mutation",),
            )
            mut_conn.commit()
        finally:
            mut_conn.close()

        mutated_content_hash = _sqlite_logical_content_hash(working_db)
        if mutated_content_hash == backup_content_hash:
            raise Gate2RehearsalAuditError("模擬受控寫入未改變隔離副本內容雜湊")
        steps.append(
            {
                "step": "controlled_mutation",
                "passed": True,
                "mutated_content_hash": mutated_content_hash,
            }
        )

        # (d) restore 還原並驗證逐位元組與邏輯內容雜湊一致
        shutil.copyfile(backup_db, working_db)
        restored_quick_check = _sqlite_quick_check(working_db)
        restored_sha256 = compute_file_sha256(working_db)
        restored_content_hash = _sqlite_logical_content_hash(working_db)
        if restored_quick_check != "ok":
            raise Gate2RehearsalAuditError(f"還原檔 quick_check 失敗: {restored_quick_check}")
        if restored_sha256 != backup_sha256 or restored_content_hash != backup_content_hash:
            raise Gate2RehearsalAuditError("還原後逐位元組或邏輯內容雜湊與備份不一致")
        steps.append(
            {
                "step": "restore",
                "passed": True,
                "quick_check": restored_quick_check,
                "restored_sha256": restored_sha256,
                "restored_content_hash": restored_content_hash,
                "byte_hash_match": restored_sha256 == backup_sha256,
                "content_hash_match": restored_content_hash == backup_content_hash,
            }
        )

        # (e) rollback 驗證零殘留與原檔未動
        shutil.rmtree(sandbox_dir)
        zero_residual = not sandbox_dir.exists()
        source_sha256_after = compute_file_sha256(source_path)
        source_unchanged = source_sha256_after == source_sha256_before
        if not zero_residual:
            raise Gate2RehearsalAuditError("rollback 後隔離暫存目錄仍有殘留")
        if not source_unchanged:
            raise Gate2RehearsalAuditError("演練後偵測到來源資料庫雜湊變動")
        steps.append(
            {
                "step": "rollback",
                "passed": True,
                "zero_residual": zero_residual,
                "source_unchanged": source_unchanged,
                "source_sha256_before": source_sha256_before,
                "source_sha256_after": source_sha256_after,
            }
        )

        return {
            "passed": True,
            "production_scheduler_allowed": False,
            "formal_credit": False,
            "source_db_path": str(source_path),
            "source_sha256_before": source_sha256_before,
            "source_sha256_after": source_sha256_after,
            "source_unchanged": source_unchanged,
            "backup_sha256": backup_sha256,
            "restored_sha256": restored_sha256,
            "backup_content_hash": backup_content_hash,
            "restored_content_hash": restored_content_hash,
            "zero_residual": zero_residual,
            "steps": tuple(steps),
        }
    except Exception:
        if sandbox_dir.exists():
            shutil.rmtree(sandbox_dir, ignore_errors=True)
        raise
