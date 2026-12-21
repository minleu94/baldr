"""Paper 選項 A（逐筆結算）隔離 SQLite 工作副本候選整合引擎。

本模組為 Gate 7 選項 A 正式整合前之獨立候選引擎，不修改既有
`data_module/paper_daily_execution_producer.py`，也不寫入任何正式資料庫。

核心契約：
1. 重用正式撮合、費稅（0.1425% 手續費、0.3% 賣出證交稅、Decimal 量化）、
   最低現金保留比例（`minimum_cash_bp=2000`）、整股單位（1000 股）與
   `reference_date` 流動性參與率上限（`max_participation_bp=500`，嚴禁使用成交當日量）。
2. 重用 `data_module.paper_per_order_settlement.OpenPriceObservation` 之嚴格官方
   無整股開盤價證據契約；任一標的來源異常或無法區分整股／零股時整包 fail-closed。
3. 持久化 SQLite 冪等：以 `idempotency_key` 寫入
   `option_a_batch_receipts`、`option_a_order_results`、`option_a_positions`、
   `option_a_cash_ledger`；重跑同批直接讀回持久化結果，輸入雜湊衝突則拒絕寫入。
4. 單一交易原子性：全程於 `BEGIN IMMEDIATE` 單一交易提交，任何中途失敗完整 rollback，
   確保現金、持倉與帳本零殘留。
5. 舊收據唯讀相容：可唯讀辨識既有 `missed_session_no_fill` 與
   `rejected_nonretryable_policy` 收據，絕不改寫原檔。
6. 獨立帳務對平：`verify_option_a_sqlite_reconciliation(db_path)` 以唯讀連線重算所有
   批次現金流、持倉、費稅與筆數。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import sqlite3

from data_module.paper_per_order_settlement import (
    MONEY_QUANTUM,
    OpenPriceObservation,
    PaperOrderRequest,
    ZERO,
    compute_batch_idempotency_key,
)
from financial_module.units import calculate_fee


BPS_DENOMINATOR = Decimal("10000")
DEFAULT_COMMISSION_RATE = Decimal("0.001425")
DEFAULT_SELL_TAX_RATE = Decimal("0.003")
DEFAULT_MINIMUM_COMMISSION = Decimal("20.00")
DEFAULT_BOARD_LOT_SHARES = 1000
DEFAULT_MAX_PARTICIPATION_BP = 500
DEFAULT_MINIMUM_CASH_BP = 2000


class OptionAIntegrationError(ValueError):
    """選項 A 候選整合引擎之基底例外（整包 fail-closed）。"""


class OptionAIdempotencyConflictError(OptionAIntegrationError):
    """相同冪等鍵但輸入／證據雜湊不一致時拋出。"""


@dataclass(frozen=True)
class OptionAExecutionPolicy:
    """選項 A 撮合與風控參數契約（全程 Decimal 與整數）。"""

    commission_rate: Decimal = DEFAULT_COMMISSION_RATE
    sell_tax_rate: Decimal = DEFAULT_SELL_TAX_RATE
    minimum_commission: Decimal = DEFAULT_MINIMUM_COMMISSION
    board_lot_shares: int = DEFAULT_BOARD_LOT_SHARES
    max_participation_bp: int = DEFAULT_MAX_PARTICIPATION_BP
    minimum_cash_bp: int = DEFAULT_MINIMUM_CASH_BP

    def __post_init__(self) -> None:
        for name in ("commission_rate", "sell_tax_rate", "minimum_commission"):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, Decimal)
                or not value.is_finite()
                or value < ZERO
            ):
                raise OptionAIntegrationError(f"{name} 必須為非負有限 Decimal")
        if (
            isinstance(self.board_lot_shares, bool)
            or not isinstance(self.board_lot_shares, int)
            or self.board_lot_shares <= 0
        ):
            raise OptionAIntegrationError("board_lot_shares 必須為正整數")
        for name in ("max_participation_bp", "minimum_cash_bp"):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not 0 <= value <= 10000
            ):
                raise OptionAIntegrationError(f"{name} 必須為 0..10000 整數 bp")


@dataclass(frozen=True)
class OptionAOrderExecutionRecord:
    """單筆選項 A 訂單之持久化結算紀錄。"""

    order_seq: int
    symbol: str
    side: str
    requested_shares: int
    liquidity_cap_shares: int
    filled_shares: int
    price: str | None
    gross_amount: str
    commission: str
    tax: str
    net_cash_delta: str
    status: str  # "filled" | "partial_fill" | "no_fill" | "rejected_insufficient_cash" | "rejected_liquidity_cap"
    reason_code: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class OptionABatchExecutionResult:
    """選項 A 候選批次整合執行結果。"""

    batch_id: str
    idempotency_key: str
    payload_sha256: str
    portfolio_id: str
    decision_date: str
    reference_date: str
    execution_date: str
    source_file_hash: str
    starting_cash: str
    ending_cash: str
    minimum_cash_reserve: str
    starting_positions: dict[str, int]
    ending_positions: dict[str, int]
    orders: tuple[OptionAOrderExecutionRecord, ...]
    filled_count: int
    no_fill_count: int
    rejected_count: int
    total_commission: str
    total_tax: str
    reconciled: bool
    idempotent_replay: bool
    research_only: bool = True
    broker_order_allowed: bool = False
    auto_rebalance_allowed: bool = False

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["orders"] = [order.to_dict() for order in self.orders]
        return payload


@dataclass(frozen=True)
class LegacyReceiptInspection:
    """既有 Paper 營運收據之唯讀相容檢視結果。"""

    path: str
    receipt_kind: str  # "missed_session_no_fill" | "rejected_nonretryable_policy" | "other"
    recognized: bool
    portfolio_id: str | None
    decision_date: str | None
    execution_date: str | None
    status: str | None
    queue_state: str | None
    file_sha256: str
    read_only_preserved: bool = True
    detail: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class OptionAReconciliationReport:
    """SQLite 工作副本獨立帳務對平報告。"""

    db_path: str
    reconciled: bool
    portfolio_count: int
    batch_count: int
    order_count: int
    discrepancies: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def _parse_money(value: object, *, label: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise OptionAIntegrationError(f"{label} 非合法 Decimal: {value!r}") from exc
    if not parsed.is_finite():
        raise OptionAIntegrationError(f"{label} 非有限 Decimal: {value!r}")
    return _money(parsed)


def _parse_iso_date(value: str, *, label: str) -> date:
    if not isinstance(value, str) or len(value.strip()) != 10:
        raise OptionAIntegrationError(f"{label} 非合法 ISO 日期: {value!r}")
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise OptionAIntegrationError(f"{label} 非合法 ISO 日期: {value!r}") from exc


def _commission_for_gross(
    gross: Decimal,
    *,
    rate: Decimal,
    minimum_commission: Decimal,
) -> Decimal:
    if gross <= ZERO:
        return ZERO.quantize(MONEY_QUANTUM)
    return calculate_fee(gross, rate * BPS_DENOMINATOR, minimum_fee=_money(minimum_commission))


def _tax_for_sell(gross: Decimal, *, sell_tax_rate: Decimal) -> Decimal:
    if gross <= ZERO or sell_tax_rate <= ZERO:
        return ZERO.quantize(MONEY_QUANTUM)
    return _money(gross * sell_tax_rate)


def _canonical_json(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _compute_input_payload_sha256(
    *,
    portfolio_id: str,
    decision_date: str,
    reference_date: str,
    execution_date: str,
    source_file_hash: str,
    orders: Sequence[PaperOrderRequest],
    observations: Mapping[str, OpenPriceObservation],
    reference_volumes: Mapping[str, int],
    reference_prices: Mapping[str, Decimal] | None,
    policy: OptionAExecutionPolicy,
) -> str:
    """計算整批輸入與官方證據之標準化雜湊，用於偵測同冪等鍵之內容竄改。"""
    canonical_orders = [
        {
            "order_seq": o.order_seq,
            "symbol": o.symbol,
            "side": o.side,
            "requested_shares": o.requested_shares,
        }
        for o in sorted(orders, key=lambda item: (item.order_seq, item.side, item.symbol))
    ]
    symbols = sorted({o.symbol for o in orders})
    canonical_obs: dict[str, dict[str, object] | None] = {}
    for sym in symbols:
        obs = observations.get(sym)
        if obs is None:
            canonical_obs[sym] = None
        else:
            canonical_obs[sym] = {
                "row_present": obs.row_present,
                "open_price": None if obs.open_price is None else format(_money(obs.open_price), "f"),
                "board_lot_open_price": (
                    None
                    if obs.board_lot_open_price is None
                    else format(_money(obs.board_lot_open_price), "f")
                ),
                "volume_shares": obs.volume_shares,
                "trade_count": obs.trade_count,
                "board_lot_volume_shares": obs.board_lot_volume_shares,
                "odd_lot_volume_shares": obs.odd_lot_volume_shares,
                "official_zero_board_lot_proven": obs.official_zero_board_lot_proven,
                "reference_close_ok": obs.reference_close_ok,
                "official_halt_proven": obs.official_halt_proven,
                "source_error": obs.source_error,
            }
    payload = {
        "portfolio_id": portfolio_id,
        "decision_date": decision_date,
        "reference_date": reference_date,
        "execution_date": execution_date,
        "source_file_hash": source_file_hash,
        "orders": canonical_orders,
        "observations": canonical_obs,
        "reference_volumes": {sym: int(reference_volumes.get(sym, 0)) for sym in symbols},
        "reference_prices": {
            sym: format(_parse_money(value, label=f"reference_price:{sym}"), "f")
            for sym, value in sorted((reference_prices or {}).items())
        },
        "policy": {
            "commission_rate": format(policy.commission_rate, "f"),
            "sell_tax_rate": format(policy.sell_tax_rate, "f"),
            "minimum_commission": format(policy.minimum_commission, "f"),
            "board_lot_shares": policy.board_lot_shares,
            "max_participation_bp": policy.max_participation_bp,
            "minimum_cash_bp": policy.minimum_cash_bp,
        },
    }
    return _sha256_text(_canonical_json(payload))


def _liquidity_cap_shares(
    reference_volume: int,
    *,
    max_participation_bp: int,
    board_lot_shares: int,
) -> int:
    """依 reference_date 成交股數計算整股流動性上限（無 look-ahead）。"""
    if (
        isinstance(reference_volume, bool)
        or not isinstance(reference_volume, int)
        or reference_volume < 0
    ):
        raise OptionAIntegrationError(f"reference_volume 無效: {reference_volume!r}")
    raw_cap = (reference_volume * max_participation_bp) // int(BPS_DENOMINATOR)
    return (raw_cap // board_lot_shares) * board_lot_shares


def inspect_legacy_paper_receipt(receipt_path: Path) -> LegacyReceiptInspection:
    """唯讀檢視既有 Paper 營運收據，辨識 `missed_session_no_fill` 與 `rejected_nonretryable_policy`。

    此函式全程唯讀，絕不修改原檔案。
    """
    resolved = receipt_path.expanduser().resolve()
    if not resolved.is_file():
        raise OptionAIntegrationError(f"找不到舊收據檔案: {resolved}")
    raw_bytes = resolved.read_bytes()
    file_sha256 = "sha256:" + hashlib.sha256(raw_bytes).hexdigest()
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        return LegacyReceiptInspection(
            path=str(resolved),
            receipt_kind="other",
            recognized=False,
            portfolio_id=None,
            decision_date=None,
            execution_date=None,
            status=None,
            queue_state=None,
            file_sha256=file_sha256,
            read_only_preserved=True,
            detail=f"invalid_json:{type(exc).__name__}",
        )
    if not isinstance(parsed, Mapping):
        return LegacyReceiptInspection(
            path=str(resolved),
            receipt_kind="other",
            recognized=False,
            portfolio_id=None,
            decision_date=None,
            execution_date=None,
            status=None,
            queue_state=None,
            file_sha256=file_sha256,
            read_only_preserved=True,
            detail="not_json_object",
        )

    status = str(parsed.get("status")) if parsed.get("status") is not None else None
    queue_state = (
        str(parsed.get("queue_state")) if parsed.get("queue_state") is not None else None
    )
    result_obj = parsed.get("result")
    result_reason = (
        str(result_obj.get("reason"))
        if isinstance(result_obj, Mapping) and result_obj.get("reason") is not None
        else None
    )
    result_status = (
        str(result_obj.get("status"))
        if isinstance(result_obj, Mapping) and result_obj.get("status") is not None
        else None
    )

    portfolio_id = (
        str(parsed.get("portfolio_id")) if parsed.get("portfolio_id") is not None else None
    )
    decision_date = (
        str(parsed.get("decision_date")) if parsed.get("decision_date") is not None else None
    )
    execution_date = (
        str(parsed.get("execution_date")) if parsed.get("execution_date") is not None else None
    )

    if (
        status == "missed_session_no_fill"
        or result_status == "missed_session_no_fill"
        or result_reason == "missed_session_no_fill"
    ):
        return LegacyReceiptInspection(
            path=str(resolved),
            receipt_kind="missed_session_no_fill",
            recognized=True,
            portfolio_id=portfolio_id,
            decision_date=decision_date,
            execution_date=execution_date,
            status=status,
            queue_state=queue_state,
            file_sha256=file_sha256,
            read_only_preserved=True,
            detail="legacy_option_b_missed_session_no_fill",
        )

    if (
        status == "rejected_nonretryable_policy"
        or result_status == "rejected_nonretryable_policy"
        or result_reason == "rejected_nonretryable_policy"
        or (queue_state == "rejected" and result_reason is not None and "policy" in result_reason)
    ):
        return LegacyReceiptInspection(
            path=str(resolved),
            receipt_kind="rejected_nonretryable_policy",
            recognized=True,
            portfolio_id=portfolio_id,
            decision_date=decision_date,
            execution_date=execution_date,
            status=status,
            queue_state=queue_state,
            file_sha256=file_sha256,
            read_only_preserved=True,
            detail="legacy_rejected_nonretryable_policy",
        )

    return LegacyReceiptInspection(
        path=str(resolved),
        receipt_kind="other",
        recognized=False,
        portfolio_id=portfolio_id,
        decision_date=decision_date,
        execution_date=execution_date,
        status=status,
        queue_state=queue_state,
        file_sha256=file_sha256,
        read_only_preserved=True,
        detail="unclassified_receipt",
    )


class OptionAPaperExecutionStore:
    """選項 A 候選整合用隔離 SQLite 工作副本儲存層。"""

    def __init__(self, db_path: Path) -> None:
        from data_module.p0_corporate_restriction_shadow_ingest import _validate_candidate_db_path

        self._db_path = _validate_candidate_db_path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect_rw(self) -> sqlite3.Connection:
        # isolation_level=None 啟用手動交易控制，明確使用 BEGIN IMMEDIATE / COMMIT / ROLLBACK。
        conn = sqlite3.connect(str(self._db_path), isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _ensure_schema(self) -> None:
        ddl_statements = (
            """
            CREATE TABLE IF NOT EXISTS option_a_portfolio_state (
                portfolio_id TEXT PRIMARY KEY,
                initial_cash TEXT NOT NULL,
                current_cash TEXT NOT NULL,
                initial_positions_json TEXT NOT NULL,
                last_execution_date TEXT,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS option_a_batch_receipts (
                idempotency_key TEXT PRIMARY KEY,
                batch_id TEXT NOT NULL UNIQUE,
                portfolio_id TEXT NOT NULL,
                decision_date TEXT NOT NULL,
                reference_date TEXT NOT NULL,
                execution_date TEXT NOT NULL,
                source_file_hash TEXT NOT NULL,
                payload_sha256 TEXT NOT NULL,
                starting_cash TEXT NOT NULL,
                ending_cash TEXT NOT NULL,
                minimum_cash_reserve TEXT NOT NULL,
                total_commission TEXT NOT NULL,
                total_tax TEXT NOT NULL,
                filled_count INTEGER NOT NULL,
                no_fill_count INTEGER NOT NULL,
                rejected_count INTEGER NOT NULL,
                reconciled INTEGER NOT NULL,
                research_only INTEGER NOT NULL DEFAULT 1,
                broker_order_allowed INTEGER NOT NULL DEFAULT 0,
                auto_rebalance_allowed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                result_json TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS option_a_order_results (
                idempotency_key TEXT NOT NULL,
                order_seq INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL,
                requested_shares INTEGER NOT NULL,
                liquidity_cap_shares INTEGER NOT NULL,
                filled_shares INTEGER NOT NULL,
                price TEXT,
                gross_amount TEXT NOT NULL,
                commission TEXT NOT NULL,
                tax TEXT NOT NULL,
                net_cash_delta TEXT NOT NULL,
                status TEXT NOT NULL,
                reason_code TEXT NOT NULL,
                PRIMARY KEY (idempotency_key, order_seq, symbol, side),
                FOREIGN KEY (idempotency_key) REFERENCES option_a_batch_receipts(idempotency_key)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS option_a_positions (
                portfolio_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                last_execution_date TEXT NOT NULL,
                last_idempotency_key TEXT NOT NULL,
                PRIMARY KEY (portfolio_id, symbol)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS option_a_cash_ledger (
                entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
                idempotency_key TEXT NOT NULL UNIQUE,
                portfolio_id TEXT NOT NULL,
                execution_date TEXT NOT NULL,
                cash_before TEXT NOT NULL,
                net_cash_delta TEXT NOT NULL,
                cash_after TEXT NOT NULL,
                total_commission TEXT NOT NULL,
                total_tax TEXT NOT NULL,
                FOREIGN KEY (idempotency_key) REFERENCES option_a_batch_receipts(idempotency_key)
            )
            """,
        )
        conn = self._connect_rw()
        try:
            conn.execute("BEGIN IMMEDIATE")
            for ddl in ddl_statements:
                conn.execute(ddl)
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def initialize_portfolio(
        self,
        *,
        portfolio_id: str,
        initial_cash: Decimal,
        initial_positions: Mapping[str, int] | None = None,
        as_of_date: str | None = None,
    ) -> None:
        """初始化隔離工作副本的投資組合期初現金與持倉（若已存在且內容相符則冪等略過）。"""
        if not portfolio_id or not portfolio_id.strip():
            raise OptionAIntegrationError("portfolio_id 不可為空")
        cash = _parse_money(initial_cash, label="initial_cash")
        if cash < ZERO:
            raise OptionAIntegrationError("initial_cash 不可為負數")
        cleaned_positions: dict[str, int] = {}
        for sym, qty in sorted((initial_positions or {}).items()):
            if isinstance(qty, bool) or not isinstance(qty, int) or qty < 0:
                raise OptionAIntegrationError(f"initial_positions 股數無效: {sym}={qty!r}")
            if qty > 0:
                cleaned_positions[str(sym)] = qty
        positions_json = _canonical_json(cleaned_positions)
        now_iso = datetime.now(timezone.utc).isoformat()

        conn = self._connect_rw()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT initial_cash, initial_positions_json FROM option_a_portfolio_state "
                "WHERE portfolio_id = ?",
                (portfolio_id,),
            ).fetchone()
            if existing is not None:
                if (
                    str(existing["initial_cash"]) != format(cash, "f")
                    or str(existing["initial_positions_json"]) != positions_json
                ):
                    raise OptionAIdempotencyConflictError(
                        f"portfolio_id={portfolio_id} 已初始化且期初狀態不一致"
                    )
                conn.execute("COMMIT")
                return

            conn.execute(
                "INSERT INTO option_a_portfolio_state "
                "(portfolio_id, initial_cash, current_cash, initial_positions_json, "
                "last_execution_date, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    portfolio_id,
                    format(cash, "f"),
                    format(cash, "f"),
                    positions_json,
                    as_of_date,
                    now_iso,
                ),
            )
            for sym, qty in cleaned_positions.items():
                conn.execute(
                    "INSERT INTO option_a_positions "
                    "(portfolio_id, symbol, quantity, last_execution_date, last_idempotency_key) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (portfolio_id, sym, qty, as_of_date or "INIT", "INIT"),
                )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def get_portfolio_state(self, portfolio_id: str) -> tuple[Decimal, dict[str, int]]:
        """唯讀查詢目前工作副本的現金與持倉。"""
        conn = self._connect_rw()
        try:
            row = conn.execute(
                "SELECT current_cash FROM option_a_portfolio_state WHERE portfolio_id = ?",
                (portfolio_id,),
            ).fetchone()
            if row is None:
                raise OptionAIntegrationError(f"找不到投資組合狀態: {portfolio_id}")
            pos_rows = conn.execute(
                "SELECT symbol, quantity FROM option_a_positions "
                "WHERE portfolio_id = ? AND quantity > 0 ORDER BY symbol",
                (portfolio_id,),
            ).fetchall()
            return (
                _parse_money(row["current_cash"], label="current_cash"),
                {str(item["symbol"]): int(item["quantity"]) for item in pos_rows},
            )
        finally:
            conn.close()

    def scan_legacy_receipts(self, receipt_dir: Path) -> tuple[LegacyReceiptInspection, ...]:
        """唯讀掃描既有收據目錄，辨識 `missed_session_no_fill` 與 `rejected_nonretryable_policy`。"""
        resolved = receipt_dir.expanduser().resolve()
        if not resolved.is_dir():
            raise OptionAIntegrationError(f"找不到舊收據目錄: {resolved}")
        inspections = [
            inspect_legacy_paper_receipt(path)
            for path in sorted(resolved.glob("*.json"))
            if path.is_file()
        ]
        return tuple(inspections)

    def execute_batch(
        self,
        *,
        portfolio_id: str,
        decision_date: str,
        reference_date: str,
        execution_date: str,
        source_file_hash: str,
        orders: Sequence[PaperOrderRequest],
        observations: Mapping[str, OpenPriceObservation],
        reference_volumes: Mapping[str, int],
        reference_prices: Mapping[str, Decimal] | None = None,
        policy: OptionAExecutionPolicy | None = None,
        market_session_verified_open: bool = True,
        starting_cash_if_uninitialized: Decimal | None = None,
        starting_positions_if_uninitialized: Mapping[str, int] | None = None,
        _fault_injection_hook: Callable[[str], None] | None = None,
    ) -> OptionABatchExecutionResult:
        """於單一 `BEGIN IMMEDIATE` 交易內執行選項 A 候選批次並持久化。

        若相同 `idempotency_key` 已存在：
        - `payload_sha256` 一致：直接回傳持久化結果（`idempotent_replay=True`），零寫入。
        - `payload_sha256` 不一致：拋出 `OptionAIdempotencyConflictError`，零寫入。
        """
        if not market_session_verified_open:
            raise OptionAIntegrationError("market_session_not_verified_open")
        if not portfolio_id or not portfolio_id.strip():
            raise OptionAIntegrationError("portfolio_id 不可為空")
        if not source_file_hash or not source_file_hash.strip():
            raise OptionAIntegrationError("source_file_hash 不可為空")
        if not orders:
            raise OptionAIntegrationError("orders 不可為空")

        dec_day = _parse_iso_date(decision_date, label="decision_date")
        ref_day = _parse_iso_date(reference_date, label="reference_date")
        exec_day = _parse_iso_date(execution_date, label="execution_date")
        if ref_day >= exec_day:
            raise OptionAIntegrationError(
                f"禁止 look-ahead：reference_date({ref_day.isoformat()}) 必須早於 "
                f"execution_date({exec_day.isoformat()})"
            )
        if dec_day > exec_day:
            raise OptionAIntegrationError(
                f"decision_date({dec_day.isoformat()}) 不可晚於 execution_date({exec_day.isoformat()})"
            )

        active_policy = policy or OptionAExecutionPolicy()

        # 先驗證所有訂單、來源觀測與 reference_date 流動性資料；任一異常整包 fail-closed。
        classified: dict[str, tuple[str, Decimal | None, str]] = {}
        liq_caps: dict[str, int] = {}
        for order in orders:
            if order.side not in {"BUY", "SELL"}:
                raise OptionAIntegrationError(f"unsupported_order_side:{order.side}")
            if (
                isinstance(order.requested_shares, bool)
                or not isinstance(order.requested_shares, int)
                or order.requested_shares <= 0
            ):
                raise OptionAIntegrationError(f"invalid_requested_shares:{order.symbol}")
            if order.requested_shares % active_policy.board_lot_shares != 0:
                raise OptionAIntegrationError(
                    f"requested_shares_not_board_lot_aligned:{order.symbol}:{order.requested_shares}"
                )
            obs = observations.get(order.symbol)
            if obs is None:
                raise OptionAIntegrationError(f"observation_missing:{order.symbol}")
            state, price, reason = obs.classify()
            if state == "blocked":
                raise OptionAIntegrationError(f"source_blocked:{order.symbol}:{reason}")
            classified[order.symbol] = (state, price, reason)
            if order.symbol not in reference_volumes:
                raise OptionAIntegrationError(
                    f"reference_volume_missing:{order.symbol}"
                )
            liq_caps[order.symbol] = _liquidity_cap_shares(
                reference_volumes[order.symbol],
                max_participation_bp=active_policy.max_participation_bp,
                board_lot_shares=active_policy.board_lot_shares,
            )

        idempotency_key = compute_batch_idempotency_key(
            portfolio_id=portfolio_id,
            decision_date=decision_date,
            execution_date=execution_date,
            source_file_hash=source_file_hash,
            orders=orders,
        )
        payload_sha256 = _compute_input_payload_sha256(
            portfolio_id=portfolio_id,
            decision_date=decision_date,
            reference_date=reference_date,
            execution_date=execution_date,
            source_file_hash=source_file_hash,
            orders=orders,
            observations=observations,
            reference_volumes=reference_volumes,
            reference_prices=reference_prices,
            policy=active_policy,
        )

        conn = self._connect_rw()
        try:
            conn.execute("BEGIN IMMEDIATE")

            # 1. 持久化冪等檢查
            existing_receipt = conn.execute(
                "SELECT payload_sha256, result_json FROM option_a_batch_receipts "
                "WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if existing_receipt is not None:
                stored_hash = str(existing_receipt["payload_sha256"])
                if stored_hash != payload_sha256:
                    raise OptionAIdempotencyConflictError(
                        f"idempotency_key 雜湊衝突：{idempotency_key} "
                        f"(stored={stored_hash}, incoming={payload_sha256})"
                    )
                stored_payload = json.loads(str(existing_receipt["result_json"]))
                conn.execute("COMMIT")
                return _batch_result_from_dict(stored_payload, idempotent_replay=True)

            # 2. 讀取或初始化投資組合狀態
            state_row = conn.execute(
                "SELECT current_cash, last_execution_date FROM option_a_portfolio_state "
                "WHERE portfolio_id = ?",
                (portfolio_id,),
            ).fetchone()
            if state_row is not None and state_row["last_execution_date"] is not None:
                last_day = _parse_iso_date(state_row["last_execution_date"], label="last_execution_date")
                if exec_day < last_day:
                    raise OptionAIntegrationError("execution_date_before_last_settled_session")
            if state_row is None:
                if starting_cash_if_uninitialized is None:
                    raise OptionAIntegrationError(
                        f"portfolio_id={portfolio_id} 尚未初始化且未提供 starting_cash_if_uninitialized"
                    )
                init_cash = _parse_money(
                    starting_cash_if_uninitialized, label="starting_cash_if_uninitialized"
                )
                if init_cash < ZERO:
                    raise OptionAIntegrationError("starting_cash_if_uninitialized 不可為負數")
                init_positions: dict[str, int] = {}
                for sym, qty in sorted((starting_positions_if_uninitialized or {}).items()):
                    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 0:
                        raise OptionAIntegrationError(
                            f"starting_positions_if_uninitialized 無效: {sym}={qty!r}"
                        )
                    if qty > 0:
                        init_positions[str(sym)] = qty
                now_iso = datetime.now(timezone.utc).isoformat()
                conn.execute(
                    "INSERT INTO option_a_portfolio_state "
                    "(portfolio_id, initial_cash, current_cash, initial_positions_json, "
                    "last_execution_date, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        portfolio_id,
                        format(init_cash, "f"),
                        format(init_cash, "f"),
                        _canonical_json(init_positions),
                        None,
                        now_iso,
                    ),
                )
                for sym, qty in init_positions.items():
                    conn.execute(
                        "INSERT INTO option_a_positions "
                        "(portfolio_id, symbol, quantity, last_execution_date, last_idempotency_key) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (portfolio_id, sym, qty, "INIT", "INIT"),
                    )
                starting_cash = init_cash
                starting_positions = dict(init_positions)
            else:
                starting_cash = _parse_money(state_row["current_cash"], label="current_cash")
                pos_rows = conn.execute(
                    "SELECT symbol, quantity FROM option_a_positions "
                    "WHERE portfolio_id = ? AND quantity > 0 ORDER BY symbol",
                    (portfolio_id,),
                ).fetchall()
                starting_positions = {
                    str(item["symbol"]): int(item["quantity"]) for item in pos_rows
                }

            # 計算期初總資產與最低現金保留額度
            position_market_value = ZERO
            for sym, qty in starting_positions.items():
                mark_price: Decimal | None = None
                if reference_prices is not None and sym in reference_prices:
                    mark_price = _parse_money(reference_prices[sym], label=f"reference_price:{sym}")
                elif sym in classified and classified[sym][1] is not None:
                    mark_price = classified[sym][1]
                if mark_price is not None and mark_price > ZERO:
                    position_market_value = _money(
                        position_market_value + mark_price * Decimal(qty)
                    )
            starting_total_value = _money(starting_cash + position_market_value)
            minimum_cash_reserve = _money(
                starting_total_value * Decimal(active_policy.minimum_cash_bp) / BPS_DENOMINATOR
            )

            # 3. 執行逐筆撮合（賣單先行；賣單 no_fill 零釋放現金；買單受可用現金、最低現金保留與整股流動性上限約束）
            cash = starting_cash
            positions = dict(starting_positions)
            order_records: list[OptionAOrderExecutionRecord] = []

            ordered_sells = sorted(
                (o for o in orders if o.side == "SELL"),
                key=lambda item: (item.order_seq, item.symbol),
            )
            ordered_buys = sorted(
                (o for o in orders if o.side == "BUY"),
                key=lambda item: (item.order_seq, item.symbol),
            )

            lot = active_policy.board_lot_shares

            for order in ordered_sells:
                state, price, reason = classified[order.symbol]
                cap = liq_caps[order.symbol]
                held = positions.get(order.symbol, 0)
                if state == "no_fill" or price is None:
                    order_records.append(
                        OptionAOrderExecutionRecord(
                            order_seq=order.order_seq,
                            symbol=order.symbol,
                            side="SELL",
                            requested_shares=order.requested_shares,
                            liquidity_cap_shares=cap,
                            filled_shares=0,
                            price=None,
                            gross_amount=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            commission=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            tax=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            net_cash_delta=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            status="no_fill",
                            reason_code=reason,
                        )
                    )
                    continue

                max_by_holding = (max(held, 0) // lot) * lot
                sell_shares = min(order.requested_shares, max_by_holding, cap)
                if sell_shares <= 0:
                    rej_status = "rejected_liquidity_cap" if cap == 0 and max_by_holding > 0 else "no_fill"
                    rej_reason = "liquidity_cap_zero" if cap == 0 and max_by_holding > 0 else "no_shares_held"
                    order_records.append(
                        OptionAOrderExecutionRecord(
                            order_seq=order.order_seq,
                            symbol=order.symbol,
                            side="SELL",
                            requested_shares=order.requested_shares,
                            liquidity_cap_shares=cap,
                            filled_shares=0,
                            price=format(price, "f"),
                            gross_amount=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            commission=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            tax=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            net_cash_delta=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            status=rej_status,
                            reason_code=rej_reason,
                        )
                    )
                    continue

                gross = _money(price * Decimal(sell_shares))
                comm = _commission_for_gross(
                    gross,
                    rate=active_policy.commission_rate,
                    minimum_commission=active_policy.minimum_commission,
                )
                tax = _tax_for_sell(gross, sell_tax_rate=active_policy.sell_tax_rate)
                net = _money(gross - comm - tax)
                cash = _money(cash + net)
                positions[order.symbol] = held - sell_shares
                fill_status = "filled" if sell_shares == order.requested_shares else "partial_fill"
                fill_reason = (
                    "ok"
                    if fill_status == "filled"
                    else ("liquidity_cap_partial" if cap < order.requested_shares else "holding_constrained_partial")
                )
                order_records.append(
                    OptionAOrderExecutionRecord(
                        order_seq=order.order_seq,
                        symbol=order.symbol,
                        side="SELL",
                        requested_shares=order.requested_shares,
                        liquidity_cap_shares=cap,
                        filled_shares=sell_shares,
                        price=format(price, "f"),
                        gross_amount=format(gross, "f"),
                        commission=format(comm, "f"),
                        tax=format(tax, "f"),
                        net_cash_delta=format(net, "f"),
                        status=fill_status,
                        reason_code=fill_reason,
                    )
                )

            for order in ordered_buys:
                state, price, reason = classified[order.symbol]
                cap = liq_caps[order.symbol]
                if state == "no_fill" or price is None:
                    order_records.append(
                        OptionAOrderExecutionRecord(
                            order_seq=order.order_seq,
                            symbol=order.symbol,
                            side="BUY",
                            requested_shares=order.requested_shares,
                            liquidity_cap_shares=cap,
                            filled_shares=0,
                            price=None,
                            gross_amount=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            commission=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            tax=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            net_cash_delta=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            status="no_fill",
                            reason_code=reason,
                        )
                    )
                    continue

                if cap <= 0:
                    order_records.append(
                        OptionAOrderExecutionRecord(
                            order_seq=order.order_seq,
                            symbol=order.symbol,
                            side="BUY",
                            requested_shares=order.requested_shares,
                            liquidity_cap_shares=0,
                            filled_shares=0,
                            price=format(price, "f"),
                            gross_amount=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            commission=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            tax=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            net_cash_delta=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            status="rejected_liquidity_cap",
                            reason_code="liquidity_cap_zero",
                        )
                    )
                    continue

                spendable_cash = _money(cash - minimum_cash_reserve)
                max_by_cap = min(order.requested_shares, cap)
                if spendable_cash <= ZERO:
                    fill_shares = 0
                else:
                    unit_cost_per_lot = price * Decimal(lot) * (Decimal("1") + active_policy.commission_rate)
                    max_lots = int((spendable_cash / unit_cost_per_lot).to_integral_value(rounding=ROUND_DOWN))
                    fill_shares = min(max_by_cap, max(max_lots, 0) * lot)
                    while fill_shares > 0:
                        gross_try = _money(price * Decimal(fill_shares))
                        comm_try = _commission_for_gross(
                            gross_try,
                            rate=active_policy.commission_rate,
                            minimum_commission=active_policy.minimum_commission,
                        )
                        if _money(gross_try + comm_try) <= spendable_cash:
                            break
                        fill_shares -= lot

                if fill_shares <= 0:
                    order_records.append(
                        OptionAOrderExecutionRecord(
                            order_seq=order.order_seq,
                            symbol=order.symbol,
                            side="BUY",
                            requested_shares=order.requested_shares,
                            liquidity_cap_shares=cap,
                            filled_shares=0,
                            price=format(price, "f"),
                            gross_amount=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            commission=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            tax=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            net_cash_delta=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                            status="rejected_insufficient_cash",
                            reason_code="insufficient_cash_respecting_reserve",
                        )
                    )
                    continue

                gross = _money(price * Decimal(fill_shares))
                comm = _commission_for_gross(
                    gross,
                    rate=active_policy.commission_rate,
                    minimum_commission=active_policy.minimum_commission,
                )
                total_cost = _money(gross + comm)
                cash = _money(cash - total_cost)
                positions[order.symbol] = positions.get(order.symbol, 0) + fill_shares
                fill_status = "filled" if fill_shares == order.requested_shares else "partial_fill"
                if fill_status == "filled":
                    fill_reason = "ok"
                elif fill_shares == cap and cap < order.requested_shares:
                    fill_reason = "liquidity_cap_partial"
                else:
                    fill_reason = "cash_reserve_constrained_partial_fill"
                order_records.append(
                    OptionAOrderExecutionRecord(
                        order_seq=order.order_seq,
                        symbol=order.symbol,
                        side="BUY",
                        requested_shares=order.requested_shares,
                        liquidity_cap_shares=cap,
                        filled_shares=fill_shares,
                        price=format(price, "f"),
                        gross_amount=format(gross, "f"),
                        commission=format(comm, "f"),
                        tax=format(ZERO.quantize(MONEY_QUANTUM), "f"),
                        net_cash_delta=format(-total_cost, "f"),
                        status=fill_status,
                        reason_code=fill_reason,
                    )
                )

            # 4. 交易提交前獨立對平斷言
            total_commission = _money(sum((Decimal(r.commission) for r in order_records), ZERO))
            total_tax = _money(sum((Decimal(r.tax) for r in order_records), ZERO))
            net_batch_cash_delta = _money(sum((Decimal(r.net_cash_delta) for r in order_records), ZERO))
            expected_ending_cash = _money(starting_cash + net_batch_cash_delta)
            if cash != expected_ending_cash or cash < ZERO:
                raise OptionAIntegrationError("cash_reconciliation_failed")
            for sym in set(starting_positions) | {r.symbol for r in order_records}:
                buy_qty = sum(r.filled_shares for r in order_records if r.symbol == sym and r.side == "BUY")
                sell_qty = sum(r.filled_shares for r in order_records if r.symbol == sym and r.side == "SELL")
                expected_qty = starting_positions.get(sym, 0) + buy_qty - sell_qty
                if positions.get(sym, 0) != expected_qty or expected_qty < 0:
                    raise OptionAIntegrationError(f"position_reconciliation_failed:{sym}")

            filled_count = sum(1 for r in order_records if r.status in {"filled", "partial_fill"})
            no_fill_count = sum(1 for r in order_records if r.status == "no_fill")
            rejected_count = sum(
                1 for r in order_records if r.status in {"rejected_insufficient_cash", "rejected_liquidity_cap"}
            )
            if filled_count + no_fill_count + rejected_count != len(orders):
                raise OptionAIntegrationError("order_count_reconciliation_failed")

            ending_positions = {str(k): int(v) for k, v in sorted(positions.items()) if v != 0}
            batch_id = f"option-a-batch-{idempotency_key[7:19]}"
            batch_result = OptionABatchExecutionResult(
                batch_id=batch_id,
                idempotency_key=idempotency_key,
                payload_sha256=payload_sha256,
                portfolio_id=portfolio_id,
                decision_date=decision_date,
                reference_date=reference_date,
                execution_date=execution_date,
                source_file_hash=source_file_hash,
                starting_cash=format(starting_cash, "f"),
                ending_cash=format(cash, "f"),
                minimum_cash_reserve=format(minimum_cash_reserve, "f"),
                starting_positions={str(k): int(v) for k, v in sorted(starting_positions.items())},
                ending_positions=ending_positions,
                orders=tuple(order_records),
                filled_count=filled_count,
                no_fill_count=no_fill_count,
                rejected_count=rejected_count,
                total_commission=format(total_commission, "f"),
                total_tax=format(total_tax, "f"),
                reconciled=True,
                idempotent_replay=False,
            )

            now_iso = datetime.now(timezone.utc).isoformat()
            result_json = _canonical_json(batch_result.to_dict())

            # 5. 寫入四張核心持久化表與投資組合狀態表
            conn.execute(
                "INSERT INTO option_a_batch_receipts ("
                "idempotency_key, batch_id, portfolio_id, decision_date, reference_date, "
                "execution_date, source_file_hash, payload_sha256, starting_cash, ending_cash, "
                "minimum_cash_reserve, total_commission, total_tax, filled_count, no_fill_count, "
                "rejected_count, reconciled, research_only, broker_order_allowed, "
                "auto_rebalance_allowed, created_at, result_json"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, 0, ?, ?)",
                (
                    idempotency_key,
                    batch_id,
                    portfolio_id,
                    decision_date,
                    reference_date,
                    execution_date,
                    source_file_hash,
                    payload_sha256,
                    batch_result.starting_cash,
                    batch_result.ending_cash,
                    batch_result.minimum_cash_reserve,
                    batch_result.total_commission,
                    batch_result.total_tax,
                    filled_count,
                    no_fill_count,
                    rejected_count,
                    1,
                    now_iso,
                    result_json,
                ),
            )
            if _fault_injection_hook is not None:
                _fault_injection_hook("after_receipt_insert")

            for rec in order_records:
                conn.execute(
                    "INSERT INTO option_a_order_results ("
                    "idempotency_key, order_seq, symbol, side, requested_shares, "
                    "liquidity_cap_shares, filled_shares, price, gross_amount, commission, "
                    "tax, net_cash_delta, status, reason_code"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        idempotency_key,
                        rec.order_seq,
                        rec.symbol,
                        rec.side,
                        rec.requested_shares,
                        rec.liquidity_cap_shares,
                        rec.filled_shares,
                        rec.price,
                        rec.gross_amount,
                        rec.commission,
                        rec.tax,
                        rec.net_cash_delta,
                        rec.status,
                        rec.reason_code,
                    ),
                )
            if _fault_injection_hook is not None:
                _fault_injection_hook("after_order_results_insert")

            conn.execute(
                "DELETE FROM option_a_positions WHERE portfolio_id = ?",
                (portfolio_id,),
            )
            for sym, qty in ending_positions.items():
                conn.execute(
                    "INSERT INTO option_a_positions "
                    "(portfolio_id, symbol, quantity, last_execution_date, last_idempotency_key) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (portfolio_id, sym, qty, execution_date, idempotency_key),
                )
            if _fault_injection_hook is not None:
                _fault_injection_hook("after_positions_update")

            conn.execute(
                "INSERT INTO option_a_cash_ledger ("
                "idempotency_key, portfolio_id, execution_date, cash_before, "
                "net_cash_delta, cash_after, total_commission, total_tax"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    idempotency_key,
                    portfolio_id,
                    execution_date,
                    batch_result.starting_cash,
                    format(net_batch_cash_delta, "f"),
                    batch_result.ending_cash,
                    batch_result.total_commission,
                    batch_result.total_tax,
                ),
            )
            conn.execute(
                "UPDATE option_a_portfolio_state "
                "SET current_cash = ?, last_execution_date = ?, updated_at = ? "
                "WHERE portfolio_id = ?",
                (batch_result.ending_cash, execution_date, now_iso, portfolio_id),
            )
            if _fault_injection_hook is not None:
                _fault_injection_hook("before_commit")

            conn.execute("COMMIT")
            return batch_result
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def _batch_result_from_dict(
    payload: Mapping[str, object], *, idempotent_replay: bool
) -> OptionABatchExecutionResult:
    raw_orders = payload.get("orders")
    if not isinstance(raw_orders, list):
        raise OptionAIntegrationError("persisted result_json orders invalid")
    orders = tuple(
        OptionAOrderExecutionRecord(
            order_seq=int(item["order_seq"]),
            symbol=str(item["symbol"]),
            side=str(item["side"]),
            requested_shares=int(item["requested_shares"]),
            liquidity_cap_shares=int(item["liquidity_cap_shares"]),
            filled_shares=int(item["filled_shares"]),
            price=None if item.get("price") is None else str(item["price"]),
            gross_amount=str(item["gross_amount"]),
            commission=str(item["commission"]),
            tax=str(item["tax"]),
            net_cash_delta=str(item["net_cash_delta"]),
            status=str(item["status"]),
            reason_code=str(item["reason_code"]),
        )
        for item in raw_orders
    )
    starting_pos = payload.get("starting_positions")
    ending_pos = payload.get("ending_positions")
    if not isinstance(starting_pos, Mapping) or not isinstance(ending_pos, Mapping):
        raise OptionAIntegrationError("persisted result_json positions invalid")
    return OptionABatchExecutionResult(
        batch_id=str(payload["batch_id"]),
        idempotency_key=str(payload["idempotency_key"]),
        payload_sha256=str(payload["payload_sha256"]),
        portfolio_id=str(payload["portfolio_id"]),
        decision_date=str(payload["decision_date"]),
        reference_date=str(payload["reference_date"]),
        execution_date=str(payload["execution_date"]),
        source_file_hash=str(payload["source_file_hash"]),
        starting_cash=str(payload["starting_cash"]),
        ending_cash=str(payload["ending_cash"]),
        minimum_cash_reserve=str(payload["minimum_cash_reserve"]),
        starting_positions={str(k): int(v) for k, v in starting_pos.items()},
        ending_positions={str(k): int(v) for k, v in ending_pos.items()},
        orders=orders,
        filled_count=int(str(payload["filled_count"])),
        no_fill_count=int(str(payload["no_fill_count"])),
        rejected_count=int(str(payload["rejected_count"])),
        total_commission=str(payload["total_commission"]),
        total_tax=str(payload["total_tax"]),
        reconciled=bool(payload["reconciled"]),
        idempotent_replay=idempotent_replay,
        research_only=bool(payload.get("research_only", True)),
        broker_order_allowed=bool(payload.get("broker_order_allowed", False)),
        auto_rebalance_allowed=bool(payload.get("auto_rebalance_allowed", False)),
    )


def execute_option_a_candidate_batch(
    *,
    db_path: Path,
    portfolio_id: str,
    decision_date: str,
    reference_date: str,
    execution_date: str,
    source_file_hash: str,
    orders: Sequence[PaperOrderRequest],
    observations: Mapping[str, OpenPriceObservation],
    reference_volumes: Mapping[str, int],
    reference_prices: Mapping[str, Decimal] | None = None,
    policy: OptionAExecutionPolicy | None = None,
    market_session_verified_open: bool = True,
    starting_cash_if_uninitialized: Decimal | None = None,
    starting_positions_if_uninitialized: Mapping[str, int] | None = None,
    _fault_injection_hook: Callable[[str], None] | None = None,
) -> OptionABatchExecutionResult:
    """高階入口：在指定隔離 SQLite 副本上執行單批選項 A 候選結算。"""
    store = OptionAPaperExecutionStore(db_path)
    return store.execute_batch(
        portfolio_id=portfolio_id,
        decision_date=decision_date,
        reference_date=reference_date,
        execution_date=execution_date,
        source_file_hash=source_file_hash,
        orders=orders,
        observations=observations,
        reference_volumes=reference_volumes,
        reference_prices=reference_prices,
        policy=policy,
        market_session_verified_open=market_session_verified_open,
        starting_cash_if_uninitialized=starting_cash_if_uninitialized,
        starting_positions_if_uninitialized=starting_positions_if_uninitialized,
        _fault_injection_hook=_fault_injection_hook,
    )


def verify_option_a_sqlite_reconciliation(db_path: Path) -> OptionAReconciliationReport:
    """獨立唯讀帳務對平函式：從期初狀態逐筆重播 SQLite 內所有批次並核對現金、持倉、費稅與安全邊界。"""
    resolved = db_path.expanduser().resolve()
    if not resolved.is_file():
        return OptionAReconciliationReport(
            db_path=str(resolved),
            reconciled=False,
            portfolio_count=0,
            batch_count=0,
            order_count=0,
            discrepancies=(f"db_missing:{resolved}",),
        )

    uri = f"file:{resolved.as_posix()}?mode=ro"
    conn: sqlite3.Connection | None = None
    discrepancies: list[str] = []
    portfolio_count = 0
    batch_count = 0
    order_count = 0

    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")

        portfolios = conn.execute(
            "SELECT portfolio_id, initial_cash, current_cash, initial_positions_json "
            "FROM option_a_portfolio_state ORDER BY portfolio_id"
        ).fetchall()
        portfolio_count = len(portfolios)

        for p_row in portfolios:
            pid = str(p_row["portfolio_id"])
            replay_cash = _parse_money(p_row["initial_cash"], label=f"{pid}.initial_cash")
            recorded_current_cash = _parse_money(
                p_row["current_cash"], label=f"{pid}.current_cash"
            )
            raw_init_pos = json.loads(str(p_row["initial_positions_json"]))
            replay_positions: dict[str, int] = {
                str(k): int(v) for k, v in raw_init_pos.items() if int(v) != 0
            }

            ledger_rows = conn.execute(
                "SELECT entry_id, idempotency_key, execution_date, cash_before, "
                "net_cash_delta, cash_after, total_commission, total_tax "
                "FROM option_a_cash_ledger WHERE portfolio_id = ? ORDER BY entry_id",
                (pid,),
            ).fetchall()

            receipt_rows = conn.execute(
                "SELECT * FROM option_a_batch_receipts WHERE portfolio_id = ?",
                (pid,),
            ).fetchall()
            receipts_by_key = {str(r["idempotency_key"]): r for r in receipt_rows}

            if len(ledger_rows) != len(receipt_rows):
                discrepancies.append(
                    f"{pid}:ledger_receipt_count_mismatch:{len(ledger_rows)}!={len(receipt_rows)}"
                )

            for l_row in ledger_rows:
                batch_count += 1
                key = str(l_row["idempotency_key"])
                r_row = receipts_by_key.get(key)
                if r_row is None:
                    discrepancies.append(f"{pid}:{key}:missing_batch_receipt")
                    continue

                if (
                    int(r_row["research_only"]) != 1
                    or int(r_row["broker_order_allowed"]) != 0
                    or int(r_row["auto_rebalance_allowed"]) != 0
                ):
                    discrepancies.append(f"{pid}:{key}:safety_flags_violated")

                cash_before = _parse_money(l_row["cash_before"], label=f"{key}.cash_before")
                cash_after = _parse_money(l_row["cash_after"], label=f"{key}.cash_after")
                ledger_delta = _parse_money(l_row["net_cash_delta"], label=f"{key}.net_cash_delta")
                receipt_start = _parse_money(r_row["starting_cash"], label=f"{key}.starting_cash")
                receipt_end = _parse_money(r_row["ending_cash"], label=f"{key}.ending_cash")

                if cash_before != replay_cash:
                    discrepancies.append(
                        f"{pid}:{key}:cash_chain_broken:{cash_before}!={replay_cash}"
                    )
                if cash_before != receipt_start or cash_after != receipt_end:
                    discrepancies.append(f"{pid}:{key}:ledger_receipt_cash_mismatch")

                orders = conn.execute(
                    "SELECT * FROM option_a_order_results WHERE idempotency_key = ? "
                    "ORDER BY order_seq, side, symbol",
                    (key,),
                ).fetchall()
                order_count += len(orders)

                sum_delta = ZERO
                sum_comm = ZERO
                sum_tax = ZERO
                filled_n = 0
                no_fill_n = 0
                rejected_n = 0

                for o_row in orders:
                    status = str(o_row["status"])
                    side = str(o_row["side"])
                    sym = str(o_row["symbol"])
                    filled_qty = int(o_row["filled_shares"])
                    gross = _parse_money(o_row["gross_amount"], label=f"{key}.{sym}.gross")
                    comm = _parse_money(o_row["commission"], label=f"{key}.{sym}.commission")
                    tax = _parse_money(o_row["tax"], label=f"{key}.{sym}.tax")
                    delta = _parse_money(o_row["net_cash_delta"], label=f"{key}.{sym}.delta")

                    if status in {"filled", "partial_fill"}:
                        filled_n += 1
                    elif status == "no_fill":
                        no_fill_n += 1
                        if filled_qty != 0 or gross != ZERO or comm != ZERO or tax != ZERO or delta != ZERO:
                            discrepancies.append(f"{pid}:{key}:{sym}:no_fill_nonzero_fields")
                    elif status in {"rejected_insufficient_cash", "rejected_liquidity_cap"}:
                        rejected_n += 1
                        if filled_qty != 0 or gross != ZERO or comm != ZERO or tax != ZERO or delta != ZERO:
                            discrepancies.append(f"{pid}:{key}:{sym}:rejected_nonzero_fields")
                    else:
                        discrepancies.append(f"{pid}:{key}:{sym}:unknown_status:{status}")

                    sum_delta = _money(sum_delta + delta)
                    sum_comm = _money(sum_comm + comm)
                    sum_tax = _money(sum_tax + tax)

                    if side == "BUY":
                        replay_positions[sym] = replay_positions.get(sym, 0) + filled_qty
                    elif side == "SELL":
                        replay_positions[sym] = replay_positions.get(sym, 0) - filled_qty
                    else:
                        discrepancies.append(f"{pid}:{key}:{sym}:invalid_side:{side}")

                if (
                    filled_n != int(r_row["filled_count"])
                    or no_fill_n != int(r_row["no_fill_count"])
                    or rejected_n != int(r_row["rejected_count"])
                ):
                    discrepancies.append(f"{pid}:{key}:order_status_count_mismatch")

                if sum_delta != ledger_delta:
                    discrepancies.append(f"{pid}:{key}:order_cash_delta_mismatch")
                if sum_comm != _parse_money(r_row["total_commission"], label=f"{key}.comm"):
                    discrepancies.append(f"{pid}:{key}:commission_mismatch")
                if sum_tax != _parse_money(r_row["total_tax"], label=f"{key}.tax"):
                    discrepancies.append(f"{pid}:{key}:tax_mismatch")
                if sum_comm != _parse_money(l_row["total_commission"], label=f"{key}.lcomm"):
                    discrepancies.append(f"{pid}:{key}:ledger_commission_mismatch")
                if sum_tax != _parse_money(l_row["total_tax"], label=f"{key}.ltax"):
                    discrepancies.append(f"{pid}:{key}:ledger_tax_mismatch")

                replay_cash = _money(replay_cash + sum_delta)
                if replay_cash != cash_after or replay_cash < ZERO:
                    discrepancies.append(
                        f"{pid}:{key}:ending_cash_mismatch:{replay_cash}!={cash_after}"
                    )

            if replay_cash != recorded_current_cash:
                discrepancies.append(
                    f"{pid}:final_cash_mismatch:{replay_cash}!={recorded_current_cash}"
                )

            expected_positions = {k: v for k, v in sorted(replay_positions.items()) if v != 0}
            if any(v < 0 for v in expected_positions.values()):
                discrepancies.append(f"{pid}:negative_position_detected")

            db_pos_rows = conn.execute(
                "SELECT symbol, quantity FROM option_a_positions "
                "WHERE portfolio_id = ? ORDER BY symbol",
                (pid,),
            ).fetchall()
            db_positions = {str(r["symbol"]): int(r["quantity"]) for r in db_pos_rows if int(r["quantity"]) != 0}
            if db_positions != expected_positions:
                discrepancies.append(
                    f"{pid}:final_positions_mismatch:{db_positions}!={expected_positions}"
                )
    except (sqlite3.Error, OptionAIntegrationError, json.JSONDecodeError, ValueError) as exc:
        discrepancies.append(f"reconciliation_exception:{type(exc).__name__}:{exc}")
    finally:
        if conn is not None:
            conn.close()

    return OptionAReconciliationReport(
        db_path=str(resolved),
        reconciled=len(discrepancies) == 0,
        portfolio_count=portfolio_count,
        batch_count=batch_count,
        order_count=order_count,
        discrepancies=tuple(discrepancies),
    )
