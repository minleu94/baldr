"""Annual Direct numeric writer and its bounded causal volume helpers."""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_EVEN
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from typing import Any, Mapping, Sequence

import numpy as np

from data_module import portfolio_ml_dataset_assembler as legacy
from data_module import portfolio_ml_out_of_core_store as store_module
from ml_module.allocation_training_service import AllocationTrainingSample


_SHA256_PREFIX = "sha256:"


_PRICE_OPEN_FEATURE_ID = "daily_prices.開盤價"


_PRICE_CLOSE_FEATURE_ID = "daily_prices.收盤價"


_PRICE_VOLUME_FEATURE_ID = "daily_prices.成交股數"


_RULE_MA20_FEATURE_ID = "technical_indicators.MA20"


_OFFICIAL_TRADE_RESTRICTION_HALT = "trading_halt"


_OFFICIAL_TRADE_RESTRICTION_RESUME = "trading_resume"


_TRADE_RESTRICTION_STATUS_UNKNOWN = (
    "unknown_no_official_restriction_timeline"
)


_VOLUME_WINDOW_SIZE = 20


def _official_trade_restriction_status(
    events: Sequence[Any],
    *,
    decision_at: datetime,
    timeline_present: bool,
) -> str:
    """Return an as-of execution status without using future visibility.

    A halt/resume event whose effective time has passed but whose official
    availability is still in the future makes the state unknowable at the
    decision timestamp.  That case is deliberately not treated as tradable.
    """

    if not timeline_present:
        return _TRADE_RESTRICTION_STATUS_UNKNOWN
    visible: list[Any] = []
    for event in events:
        if event.revision_availability_ambiguous:
            if event.effective_at <= decision_at:
                return "unknown_official_restriction_revision"
            continue
        if event.effective_at > decision_at:
            continue
        if event.available_at > decision_at:
            return "unknown_official_restriction_availability"
        visible.append(event)
    if not visible:
        return "officially_tradable"
    latest = max(
        visible,
        key=lambda event: (
            event.effective_at,
            event.available_at,
            event.event_id,
        ),
    )
    if latest.event_type == _OFFICIAL_TRADE_RESTRICTION_HALT:
        return "officially_blocked"
    if latest.event_type == _OFFICIAL_TRADE_RESTRICTION_RESUME:
        return "officially_tradable"
    return "unknown_official_restriction_event"


@dataclass(frozen=True)
class _VolumeHistoryCarryValue:
    """跨年度 replay volume carry 的單一 bounded event。"""

    price_event_at: str
    volume_shares: int


class _DirectYearWriter:
    def __init__(
        self,
        *,
        staging: Path,
        year: int,
        year_ordinal: int,
        feature_ids: tuple[str, ...],
        feature_scales: tuple[int, ...],
        horizons: tuple[int, ...],
        trade_restriction_events_by_symbol: Mapping[
            str, Sequence[Any]
        ],
        trade_restriction_timeline_present: bool,
        batch_size: int,
        initial_volume_history: Mapping[
            str, Sequence[tuple[str, int]]
        ] | None = None,
        seed_cutoff: datetime | None = None,
    ) -> None:
        self.year = year
        self.year_ordinal = year_ordinal
        self.feature_ids = feature_ids
        self.feature_scales = feature_scales
        self.feature_position = {
            feature_id: index
            for index, feature_id in enumerate(feature_ids)
        }
        self.horizons = horizons
        self.trade_restriction_events_by_symbol = (
            trade_restriction_events_by_symbol
        )
        self.trade_restriction_timeline_present = (
            trade_restriction_timeline_present
        )
        self.horizon_position = {
            horizon: index for index, horizon in enumerate(horizons)
        }
        self.batch_size = batch_size
        self.values_path = staging / "features.values.i64"
        self.masks_path = staging / "features.masks.u8"
        self.targets_path = staging / "targets.i32"
        self.labels_path = staging / "labels.i32"
        self.label_masks_path = staging / "labels.masks.u8"
        self.rows_path = staging / "rows.sqlite"
        self.replay_source_path = staging / "replay_source.sqlite"
        self._values = self.values_path.open("wb")
        self._masks = self.masks_path.open("wb")
        self._targets = self.targets_path.open("wb")
        self._labels = self.labels_path.open("wb")
        self._label_masks = self.label_masks_path.open("wb")
        self._rows = sqlite3.connect(self.rows_path)
        self._rows.executescript(
            """
            CREATE TABLE rows (
                local_row_index INTEGER PRIMARY KEY,
                row_id TEXT NOT NULL UNIQUE,
                decision_at TEXT NOT NULL,
                decision_date TEXT NOT NULL,
                symbol TEXT NOT NULL,
                portfolio_state_hash TEXT NOT NULL,
                target_available_at TEXT NOT NULL,
                max_label_available_at TEXT NOT NULL,
                max_horizon_end_date TEXT NOT NULL,
                sample_hash TEXT NOT NULL
            );
            CREATE INDEX idx_rows_decision
                ON rows(decision_date, local_row_index);
            """
        )
        self._replay_source = sqlite3.connect(self.replay_source_path)
        self._replay_source.executescript(
            """
            CREATE TABLE replay_source (
                local_row_index INTEGER PRIMARY KEY,
                decision_at TEXT NOT NULL,
                decision_date TEXT NOT NULL,
                symbol TEXT NOT NULL,
                sector_id TEXT,
                price_event_at TEXT,
                price_available_at TEXT,
                open_int INTEGER,
                open_scale INTEGER,
                close_int INTEGER,
                close_scale INTEGER,
                volume_shares INTEGER,
                median_volume_20d_shares INTEGER,
                rule_score_bp INTEGER,
                trade_restriction_status TEXT NOT NULL,
                source_values_hash TEXT NOT NULL
            );
            CREATE INDEX idx_replay_source_decision
                ON replay_source(decision_date, local_row_index);
            CREATE INDEX idx_replay_source_price_event
                ON replay_source(price_event_at, symbol);
            """
        )
        self._row_batch: list[tuple[object, ...]] = []
        self._replay_source_batch: list[tuple[object, ...]] = []
        self._volume_history: dict[str, deque[tuple[str, int]]] = {}
        self._volume_event_keys: dict[str, set[str]] = {}
        self._seed_cutoff = seed_cutoff
        self.volume_history_seed_event_count = 0
        self.volume_history_duplicate_event_count = 0
        self.volume_history_future_event_count = 0
        self.volume_history_invalid_event_count = 0
        self.volume_history_invalid_volume_count = 0
        if initial_volume_history:
            self._load_initial_volume_history(initial_volume_history)
        self._decision_at_cache: dict[str, datetime] = {}
        self.row_count = 0
        self.unknown_trade_restriction_count = 0
        self.observed_counts: np.ndarray[Any, Any] = np.zeros(
            len(feature_ids),
            dtype=np.int64,
        )
        self._closed = False

    def _load_initial_volume_history(
        self,
        initial_volume_history: Mapping[str, Sequence[tuple[str, int]]],
    ) -> None:
        """載入上一年度最多 20 個事件，並拒絕未來 seed。"""

        for raw_symbol, raw_events in initial_volume_history.items():
            symbol = str(raw_symbol)
            if not symbol:
                raise ValueError("volume carry symbol must be non-empty")
            if len(raw_events) > _VOLUME_WINDOW_SIZE:
                raise ValueError("volume carry exceeds bounded 20-event window")
            history: deque[tuple[str, int]] = deque(
                maxlen=_VOLUME_WINDOW_SIZE
            )
            event_keys: set[str] = set()
            for raw_event_at, raw_volume in raw_events:
                event_at = _canonical_volume_event_at(raw_event_at)
                if event_at in event_keys:
                    raise ValueError(
                        "volume carry contains duplicate price event"
                    )
                volume = _require_nonnegative_volume(raw_volume)
                if (
                    self._seed_cutoff is not None
                    and _volume_event_datetime(event_at) >= self._seed_cutoff
                ):
                    raise ValueError(
                        "volume carry contains event at or after year seed cutoff"
                    )
                history.append((event_at, volume))
                event_keys.add(event_at)
            self._volume_history[symbol] = history
            self._volume_event_keys[symbol] = event_keys
            self.volume_history_seed_event_count += len(history)

    def volume_history_carry(
        self,
    ) -> dict[str, dict[str, _VolumeHistoryCarryValue]]:
        """匯出 bounded carry；順序與內容可重現且不含當年未來事件。"""

        return {
            symbol: {
                event_at: _VolumeHistoryCarryValue(
                    price_event_at=event_at,
                    volume_shares=volume,
                )
                for event_at, volume in history
            }
            for symbol, history in sorted(self._volume_history.items())
            if history
        }

    @property
    def volume_history_event_count(self) -> int:
        return sum(len(history) for history in self._volume_history.values())

    @property
    def volume_history_max_event_count_per_symbol(self) -> int:
        """回傳單一 symbol 的最大 bounded window 長度。"""

        return max(
            (len(history) for history in self._volume_history.values()),
            default=0,
        )

    def write_sample(self, sample: AllocationTrainingSample) -> None:
        self.write_sample_with_context(
            sample,
            sector_id=None,
            stock_current={},
        )

    def write_sample_with_context(
        self,
        sample: AllocationTrainingSample,
        *,
        sector_id: str | None,
        stock_current: Mapping[str, Any],
    ) -> None:
        row = sample.row
        if int(row.decision_at[:4]) != self.year:
            raise ValueError("direct writer sample year mismatch")
        features = {
            feature.feature_id: feature for feature in row.features
        }
        if set(features) != set(self.feature_ids):
            raise ValueError("direct sample feature registry mismatch")
        values: np.ndarray[Any, Any] = np.zeros(
            len(self.feature_ids), dtype="<i8"
        )
        masks: np.ndarray[Any, Any] = np.ones(
            len(self.feature_ids), dtype="u1"
        )
        for feature_id, position in self.feature_position.items():
            feature = features[feature_id]
            if feature.scale != self.feature_scales[position]:
                raise ValueError("direct sample feature scale drift")
            if feature.observed:
                assert feature.value_int is not None
                store_module._require_int_range(
                    feature.value_int,
                    dtype=store_module.VALUE_DTYPE,
                    field_name=feature_id,
                )
                values[position] = feature.value_int
                masks[position] = 0
                self.observed_counts[position] += 1
        targets = row.targets
        if targets is None:
            raise ValueError("direct formal sample requires targets")
        symbol = row.symbol
        target_values = np.asarray(
            (
                dict(targets.target_weights.positions_bp).get(symbol, 0),
                dict(targets.delta_weights_bp).get(symbol, 0),
                dict(targets.risk_contributions_bp).get(symbol, 0),
                targets.risky_budget_bp,
                targets.cash_bp,
                int(targets.rebalance_worthwhile),
            ),
            dtype="<i4",
        )
        labels: np.ndarray[Any, Any] = np.zeros(
            len(self.horizons) * len(store_module.LABEL_FIELDS),
            dtype="<i4",
        )
        label_masks: np.ndarray[Any, Any] = np.ones(
            len(labels), dtype="u1"
        )
        labels_by_horizon = {
            label.horizon_trading_days: label
            for label in sample.horizon_labels
        }
        if set(labels_by_horizon) != set(self.horizons):
            raise ValueError("direct sample horizon labels mismatch")
        max_available_at = ""
        max_horizon_end = ""
        for horizon, horizon_position in self.horizon_position.items():
            label = labels_by_horizon[horizon]
            max_available_at = max(max_available_at, label.available_at)
            max_horizon_end = max(
                max_horizon_end,
                label.horizon_end_date,
            )
            start = horizon_position * len(store_module.LABEL_FIELDS)
            sector_value = (
                0
                if label.sector_excess_return_bp is None
                else label.sector_excess_return_bp
            )
            labels[start : start + len(store_module.LABEL_FIELDS)] = (
                label.benchmark_excess_return_bp,
                sector_value,
                int(label.downside_observed),
                label.mae_bp,
                label.mfe_bp,
                label.realized_volatility_bp,
                label.max_drawdown_bp,
                label.tail_loss_bp,
                int(label.fill_feasible_observed),
            )
            label_masks[
                start : start + len(store_module.LABEL_FIELDS)
            ] = 0
            if label.sector_excess_return_bp is None:
                label_masks[start + 1] = 1
        self._values.write(values.tobytes(order="C"))
        self._masks.write(masks.tobytes(order="C"))
        self._targets.write(target_values.tobytes(order="C"))
        self._labels.write(labels.tobytes(order="C"))
        self._label_masks.write(label_masks.tobytes(order="C"))
        self._row_batch.append(
            (
                self.row_count,
                row.row_id,
                row.decision_at,
                row.decision_at[:10],
                row.symbol,
                row.portfolio_state.state_hash,
                targets.available_at,
                max_available_at,
                max_horizon_end,
                _sha256_json(asdict(sample)),
            )
        )
        replay_values = self._replay_values(
            symbol=symbol,
            decision_at=row.decision_at,
            stock_current=stock_current,
        )
        self._replay_source_batch.append(
            (
                self.row_count,
                row.decision_at,
                row.decision_at[:10],
                symbol,
                sector_id,
                replay_values["price_event_at"],
                replay_values["price_available_at"],
                replay_values["open_int"],
                replay_values["open_scale"],
                replay_values["close_int"],
                replay_values["close_scale"],
                replay_values["volume_shares"],
                replay_values["median_volume_20d_shares"],
                replay_values["rule_score_bp"],
                replay_values["trade_restriction_status"],
                replay_values["source_values_hash"],
            )
        )
        self.row_count += 1
        if len(self._row_batch) >= self.batch_size:
            self._flush_rows()

    def _replay_values(
        self,
        *,
        symbol: str,
        decision_at: str,
        stock_current: Mapping[str, Any],
    ) -> dict[str, object]:
        open_value = stock_current.get(_PRICE_OPEN_FEATURE_ID)
        close_value = stock_current.get(_PRICE_CLOSE_FEATURE_ID)
        volume_value = stock_current.get(_PRICE_VOLUME_FEATURE_ID)
        ma20_value = stock_current.get(_RULE_MA20_FEATURE_ID)
        price_values = tuple(
            value
            for value in (open_value, close_value, volume_value)
            if value is not None
        )
        price_event_at = (
            max(str(value.event_at) for value in price_values)
            if price_values
            else None
        )
        price_available_at = (
            max(str(value.available_at) for value in price_values)
            if price_values
            else None
        )
        volume_shares = _eligible_current_int(volume_value)
        decision_datetime = self._decision_at_cache.get(decision_at)
        if decision_datetime is None:
            decision_datetime = legacy._available_datetime(
                decision_at,
                field_name="direct replay decision_at",
            )
            self._decision_at_cache[decision_at] = decision_datetime
        history = self._volume_history.setdefault(symbol, deque(maxlen=20))
        event_keys = self._volume_event_keys.setdefault(symbol, set())
        if price_event_at is not None and volume_shares is not None:
            if volume_shares < 0:
                self.volume_history_invalid_volume_count += 1
            else:
                try:
                    event_key = _canonical_volume_event_at(price_event_at)
                    event_datetime = _volume_event_datetime(event_key)
                    available_datetime = (
                        _volume_event_datetime(
                            _canonical_volume_event_at(price_available_at)
                        )
                        if price_available_at is not None
                        else event_datetime
                    )
                except ValueError:
                    self.volume_history_invalid_event_count += 1
                else:
                    if (
                        event_datetime >= decision_datetime
                        or available_datetime >= decision_datetime
                    ):
                        self.volume_history_future_event_count += 1
                    elif event_key in event_keys:
                        self.volume_history_duplicate_event_count += 1
                    else:
                        if len(history) >= _VOLUME_WINDOW_SIZE:
                            evicted_event_at, _ = history.popleft()
                            event_keys.discard(evicted_event_at)
                        history.append((event_key, volume_shares))
                        event_keys.add(event_key)
        median_volume = None
        if len(history) >= _VOLUME_WINDOW_SIZE:
            ordered = sorted(item[1] for item in history)
            median_volume = (
                ordered[9] + ordered[10]
            ) // 2
        open_int = _eligible_current_int(open_value)
        close_int = _eligible_current_int(close_value)
        open_scale = _eligible_current_scale(open_value)
        close_scale = _eligible_current_scale(close_value)
        rule_score_bp = _relative_score_bp(close_value, ma20_value)
        trade_restriction_status = _official_trade_restriction_status(
            self.trade_restriction_events_by_symbol.get(symbol, ()),
            decision_at=decision_datetime,
            timeline_present=self.trade_restriction_timeline_present,
        )
        if trade_restriction_status.startswith("unknown_"):
            self.unknown_trade_restriction_count += 1
        hashes = sorted(
            str(value.source_value_hash)
            for value in (
                open_value,
                close_value,
                volume_value,
                ma20_value,
            )
            if value is not None
        )
        return {
            "price_event_at": price_event_at,
            "price_available_at": price_available_at,
            "open_int": open_int,
            "open_scale": open_scale,
            "close_int": close_int,
            "close_scale": close_scale,
            "volume_shares": volume_shares,
            "median_volume_20d_shares": median_volume,
            "rule_score_bp": rule_score_bp,
            "trade_restriction_status": trade_restriction_status,
            "source_values_hash": _sha256_json(hashes),
        }

    def _flush_rows(self) -> None:
        self._rows.executemany(
            """
            INSERT INTO rows(
                local_row_index, row_id, decision_at, decision_date, symbol,
                portfolio_state_hash, target_available_at,
                max_label_available_at, max_horizon_end_date, sample_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            self._row_batch,
        )
        self._rows.commit()
        self._row_batch.clear()
        self._replay_source.executemany(
            """
            INSERT INTO replay_source(
                local_row_index, decision_at, decision_date, symbol,
                sector_id, price_event_at, price_available_at,
                open_int, open_scale, close_int, close_scale,
                volume_shares, median_volume_20d_shares, rule_score_bp,
                trade_restriction_status, source_values_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            self._replay_source_batch,
        )
        self._replay_source.commit()
        self._replay_source_batch.clear()

    def close(self) -> None:
        if self._closed:
            return
        if self._row_batch:
            self._flush_rows()
        self._rows.close()
        self._replay_source.close()
        for stream in (
            self._values,
            self._masks,
            self._targets,
            self._labels,
            self._label_masks,
        ):
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
        self._closed = True


def _canonical_volume_event_at(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("volume price_event_at must be a timestamp")
    return legacy._available_datetime(
        value.strip(),
        field_name="direct replay volume price_event_at",
    ).isoformat()


def _volume_event_datetime(value: object) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("volume price_event_at must be a timestamp")
    return legacy._available_datetime(
        value.strip(),
        field_name="direct replay volume price_event_at",
    )


def _require_nonnegative_volume(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("volume_shares must be a non-negative integer")
    if value < 0:
        raise ValueError("volume_shares must be a non-negative integer")
    return value


def _eligible_current_int(value: object) -> int | None:
    if value is None:
        return None
    if (
        not bool(getattr(value, "formal_training_eligible", False))
        or bool(getattr(value, "missing_mask", True))
        or bool(getattr(value, "quality_blocked_mask", True))
    ):
        return None
    raw = getattr(value, "value_int", None)
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise TypeError("replay source value_int must be integer or null")
    return raw


def _eligible_current_scale(value: object) -> int | None:
    if _eligible_current_int(value) is None:
        return None
    raw = getattr(value, "scale", None)
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        raise TypeError("replay source scale must be positive integer")
    return raw


def _relative_score_bp(
    numerator_value: object,
    denominator_value: object,
) -> int | None:
    numerator_int = _eligible_current_int(numerator_value)
    denominator_int = _eligible_current_int(denominator_value)
    numerator_scale = _eligible_current_scale(numerator_value)
    denominator_scale = _eligible_current_scale(denominator_value)
    if (
        numerator_int is None
        or denominator_int is None
        or numerator_scale is None
        or denominator_scale is None
        or denominator_int <= 0
    ):
        return None
    numerator = Decimal(numerator_int) / Decimal(numerator_scale)
    denominator = Decimal(denominator_int) / Decimal(denominator_scale)
    return int(
        (
            (numerator / denominator - Decimal(1))
            * Decimal(10_000)
        ).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
    )


def _canonical_json(payload: object) -> str:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _sha256_json(payload: object) -> str:
    return _SHA256_PREFIX + hashlib.sha256(
        _canonical_json(payload).encode("utf-8")
    ).hexdigest()
