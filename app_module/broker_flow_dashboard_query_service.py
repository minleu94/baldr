"""Broker Flow dashboard 的單次聚合與 batch query application service。"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Mapping, Protocol

from app_module.broker_flow_dashboard_dtos import (
    BrokerFlowBranchTrackerSnapshot,
    BrokerFlowDashboardQuery,
    BrokerFlowDashboardSnapshot,
    BrokerFlowStockDetailSnapshot,
)
from app_module.broker_flow_sqlite_read_repository import BrokerFlowReadSnapshot
from app_module.dtos.smart_money_semantic_dtos import SmartMoneySemanticSummary
from decision_module.flow_contracts import (
    BranchFlowAggregation,
    BrokerFlowEvent,
    FlowSignalDTO,
    SmartMoneySummaryDTO,
    StockFlowAggregation,
)
from decision_module.flow_signal_engine import FlowSignalEngine


class BrokerFlowDashboardRepository(Protocol):
    def load_dashboard_source(
        self, query: BrokerFlowDashboardQuery
    ) -> BrokerFlowReadSnapshot: ...

    def load_stock_source(
        self, stock_code: str, query: BrokerFlowDashboardQuery
    ) -> BrokerFlowReadSnapshot: ...

    def load_branch_source(
        self, branch_system_key: str, query: BrokerFlowDashboardQuery, *, limit: int
    ) -> BrokerFlowReadSnapshot: ...


class BrokerFlowBatchSemanticPort(Protocol):
    def build_batch_semantics(
        self,
        stock_codes: tuple[str, ...],
        decision_date: date,
    ) -> Mapping[str, SmartMoneySemanticSummary]: ...


class BrokerFlowDashboardQueryService:
    def __init__(
        self,
        repository: BrokerFlowDashboardRepository,
        *,
        semantic_port: BrokerFlowBatchSemanticPort | None = None,
        signal_engine: FlowSignalEngine | None = None,
    ) -> None:
        self.repository = repository
        self.semantic_port = semantic_port
        self.signal_engine = signal_engine or FlowSignalEngine()
        self._dashboard_cache: dict[tuple[object, ...], BrokerFlowDashboardSnapshot] = {}
        self._dashboard_source_cache_key: object | None = None
        self._dashboard_source_cache: BrokerFlowReadSnapshot | None = None

    def load_dashboard_snapshot(
        self, query: BrokerFlowDashboardQuery
    ) -> BrokerFlowDashboardSnapshot:
        version_getter = getattr(self.repository, "source_cache_key", None)
        source_version = version_getter() if callable(version_getter) else None
        if source_version is not None:
            self._discard_dashboard_cache_for_other_versions(source_version)
        cache_key = (
            source_version,
            query.requested_as_of_date,
            query.period,
            query.scope,
            query.limit_per_side,
        )
        if source_version is not None and cache_key in self._dashboard_cache:
            return self._dashboard_cache[cache_key]

        source_cache_key_getter = getattr(
            self.repository, "dashboard_source_cache_key", None
        )
        source_cache_key = (
            source_cache_key_getter(query)
            if callable(source_cache_key_getter)
            else None
        )
        if (
            source_cache_key is not None
            and source_cache_key == self._dashboard_source_cache_key
            and self._dashboard_source_cache is not None
        ):
            source = self._dashboard_source_cache
            source_is_cached = True
        else:
            source_is_cached = False
            source = self.repository.load_dashboard_source(query)
            if source_cache_key is not None and callable(source_cache_key_getter):
                source_cache_key_after = source_cache_key_getter(query)
                source_version_after = (
                    version_getter() if callable(version_getter) else None
                )
                if (
                    source_cache_key_after == source_cache_key
                    and source_version_after == source_version
                ):
                    self._dashboard_source_cache_key = source_cache_key
                    self._dashboard_source_cache = source
                    source_is_cached = True
                else:
                    self._dashboard_source_cache_key = None
                    self._dashboard_source_cache = None
                    source_version = None
                    cache_key = (
                        source_version,
                        query.requested_as_of_date,
                        query.period,
                        query.scope,
                        query.limit_per_side,
                    )
            elif source_cache_key is None:
                self._dashboard_source_cache_key = None
                self._dashboard_source_cache = None

        if not source.events or not source.selected_trading_dates:
            snapshot = BrokerFlowDashboardSnapshot(
                as_of_date=query.requested_as_of_date,
                period=query.period,
                top_signals=(),
                bottom_signals=(),
                summary=SmartMoneySummaryDTO(),
                semantics_by_code={},
                tracked_branches=source.tracked_branches,
                quality=source.quality,
                warnings=source.warnings,
                source_fingerprint=source.source_fingerprint,
                selected_trading_dates=source.selected_trading_dates,
                query_counts={"repository": source.query_count, "semantic_batch": 0},
                source_event_row_count=source.materialized_row_count,
            )
            self._store_dashboard_cache(cache_key, source_version, snapshot)
            return snapshot

        aggregations = self._aggregate_market(source.events)
        all_signals = self.signal_engine.generate_signals(list(aggregations.values()))
        top_signals, bottom_signals = self._select_signals(all_signals, query)
        if source_is_cached:
            top_signals = self._detach_signal_events(top_signals)
            bottom_signals = self._detach_signal_events(bottom_signals)
        selected_codes = tuple(
            dict.fromkeys(
                signal.stock_code for signal in (*top_signals, *bottom_signals)
            )
        )
        actual_as_of = source.selected_trading_dates[-1]
        if self.semantic_port is None or not selected_codes:
            semantics: Mapping[str, SmartMoneySemanticSummary] = {}
            semantic_query_count = 0
        else:
            reuse_builder = getattr(
                self.semantic_port, "build_batch_semantics_from_dashboard", None
            )
            if (
                source_is_cached
                and source_version is not None
                and callable(reuse_builder)
            ):
                semantics = reuse_builder(
                    selected_codes,
                    actual_as_of,
                    dashboard_source=source,
                    expected_source_version=source_version,
                )
            else:
                semantics = self.semantic_port.build_batch_semantics(
                    selected_codes,
                    actual_as_of,
                )
            semantic_query_count = 1
        semantic_warnings = tuple(
            warning
            for summary in semantics.values()
            for warning in summary.warnings
        )
        warnings = tuple(dict.fromkeys((*source.warnings, *semantic_warnings)))
        quality = "degraded" if warnings else source.quality
        snapshot = BrokerFlowDashboardSnapshot(
            as_of_date=actual_as_of,
            period=query.period,
            top_signals=top_signals,
            bottom_signals=bottom_signals,
            summary=self._build_market_summary(all_signals),
            semantics_by_code=semantics,
            tracked_branches=source.tracked_branches,
            quality=quality,
            warnings=warnings,
            source_fingerprint=source.source_fingerprint,
            selected_trading_dates=source.selected_trading_dates,
            query_counts={
                "repository": source.query_count,
                "semantic_batch": semantic_query_count,
            },
            source_event_row_count=source.materialized_row_count,
            source_stock_count=len({event.stock_code for event in source.events}),
            source_branch_count=len(
                {event.branch_system_key for event in source.events}
            ),
        )
        self._store_dashboard_cache(cache_key, source_version, snapshot)
        return snapshot

    def _discard_dashboard_cache_for_other_versions(
        self, source_version: object
    ) -> None:
        stale_keys = [
            key
            for key in self._dashboard_cache
            if not key or key[0] != source_version
        ]
        for key in stale_keys:
            self._dashboard_cache.pop(key, None)

    @staticmethod
    def _detach_signal_events(
        signals: tuple[FlowSignalDTO, ...],
    ) -> tuple[FlowSignalDTO, ...]:
        """Keep mutable dashboard DTOs from changing a reused source snapshot."""
        return tuple(
            replace(
                signal,
                aggregation=replace(
                    signal.aggregation,
                    events=[replace(event) for event in signal.aggregation.events],
                ),
            )
            for signal in signals
        )

    def _store_dashboard_cache(
        self,
        cache_key: tuple[object, ...],
        source_version: object,
        snapshot: BrokerFlowDashboardSnapshot,
    ) -> None:
        if source_version is None:
            return
        self._dashboard_cache[cache_key] = snapshot
        while len(self._dashboard_cache) > 8:
            self._dashboard_cache.pop(next(iter(self._dashboard_cache)))

    def load_stock_branch_detail(
        self, stock_code: str, query: BrokerFlowDashboardQuery
    ) -> BrokerFlowStockDetailSnapshot:
        source = self.repository.load_stock_source(str(stock_code), query)
        rows = self._aggregate_branches(source.events, group_by_branch=True)
        return BrokerFlowStockDetailSnapshot(
            as_of_date=source.selected_trading_dates[-1] if source.selected_trading_dates else query.requested_as_of_date,
            period=query.period,
            stock_code=str(stock_code),
            rows=rows,
            quality=source.quality,
            warnings=source.warnings,
            source_fingerprint=source.source_fingerprint,
            query_count=source.query_count,
        )

    def load_stock_branch_detail_from_dashboard_snapshot(
        self,
        stock_code: str,
        query: BrokerFlowDashboardQuery,
        dashboard_snapshot: BrokerFlowDashboardSnapshot,
    ) -> BrokerFlowStockDetailSnapshot | None:
        """只從目前可見且完整的同股 snapshot 重用事件，否則交回唯讀查詢。"""

        if dashboard_snapshot is None:
            return None
        code = str(stock_code)
        period = getattr(dashboard_snapshot, "period", None)
        as_of_date = getattr(dashboard_snapshot, "as_of_date", None)
        quality = getattr(dashboard_snapshot, "quality", None)
        warnings = getattr(dashboard_snapshot, "warnings", None)
        source_fingerprint = getattr(dashboard_snapshot, "source_fingerprint", None)
        selected_trading_dates = getattr(
            dashboard_snapshot, "selected_trading_dates", None
        )
        top_signals = getattr(dashboard_snapshot, "top_signals", None)
        bottom_signals = getattr(dashboard_snapshot, "bottom_signals", None)
        if (
            period != query.period
            or as_of_date != query.requested_as_of_date
            or quality != "observed"
            or warnings is None
            or bool(warnings)
            or not source_fingerprint
            or not selected_trading_dates
            or top_signals is None
            or bottom_signals is None
        ):
            return None

        matching_signals = [
            signal
            for signal in (
                *top_signals,
                *bottom_signals,
            )
            if getattr(signal, "stock_code", None) == code
        ]
        if len(matching_signals) != 1:
            return None

        aggregation = getattr(matching_signals[0], "aggregation", None)
        raw_events = (
            getattr(aggregation, "events", None) if aggregation is not None else None
        )
        if not raw_events:
            return None
        events = tuple(raw_events)
        selected_dates = {
            trading_day.isoformat()
            if isinstance(trading_day, date)
            else str(trading_day)
            for trading_day in selected_trading_dates
        }
        if any(
            event.stock_code != code or event.date not in selected_dates
            for event in events
        ):
            return None

        rows = self._aggregate_branches(events, group_by_branch=True)
        return BrokerFlowStockDetailSnapshot(
            as_of_date=as_of_date,
            period=query.period,
            stock_code=code,
            rows=rows,
            quality=quality,
            warnings=tuple(warnings),
            source_fingerprint=source_fingerprint,
            query_count=0,
        )

    def load_branch_tracker(
        self, branch_system_key: str, query: BrokerFlowDashboardQuery, *, limit: int = 5000
    ) -> BrokerFlowBranchTrackerSnapshot:
        source = self.repository.load_branch_source(str(branch_system_key), query, limit=limit)
        rows = self._aggregate_branches(source.events, group_by_branch=False)
        return BrokerFlowBranchTrackerSnapshot(
            as_of_date=source.selected_trading_dates[-1] if source.selected_trading_dates else query.requested_as_of_date,
            period=query.period,
            branch_system_key=str(branch_system_key),
            rows=rows,
            quality=source.quality,
            warnings=source.warnings,
            source_fingerprint=source.source_fingerprint,
            query_count=source.query_count,
        )

    @staticmethod
    def _aggregate_branches(
        events: tuple[BrokerFlowEvent, ...], *, group_by_branch: bool
    ) -> tuple[BranchFlowAggregation, ...]:
        aggregations: dict[str, BranchFlowAggregation] = {}
        daily_net: dict[str, dict[str, int]] = {}
        for event in events:
            key = event.branch_system_key if group_by_branch else event.stock_code
            aggregation = aggregations.setdefault(
                key,
                BranchFlowAggregation(
                    branch_system_key=event.branch_system_key,
                    branch_display_name=event.branch_display_name,
                    stock_code=event.stock_code,
                    stock_name=event.stock_name,
                ),
            )
            aggregation.events.append(event)
            if event.lots_quality in {"observed", "degraded"}:
                aggregation.observed_event_count += 1
                aggregation.usable_event_count += 1
            elif event.lots_quality == "estimated":
                aggregation.estimated_event_count += 1
                aggregation.usable_event_count += 1
            else:
                aggregation.unavailable_event_count += 1
            if event.buy_qty is not None:
                aggregation.total_buy_qty += event.buy_qty
            if event.sell_qty is not None:
                aggregation.total_sell_qty += event.sell_qty
            if event.net_qty is not None:
                aggregation.total_net_qty += event.net_qty
                daily = daily_net.setdefault(key, {})
                daily[event.date] = daily.get(event.date, 0) + event.net_qty

        for key, aggregation in aggregations.items():
            total = len(aggregation.events)
            aggregation.lots_coverage_ratio = (
                Decimal(aggregation.usable_event_count) / Decimal(total)
                if total else Decimal("1")
            )
            aggregation.lots_available = aggregation.usable_event_count > 0
            aggregation.has_estimated_lots = aggregation.estimated_event_count > 0
            dates = sorted(daily_net.get(key, {}))[-5:]
            aggregation.sparkline_data = [daily_net[key][item] for item in dates]
            aggregation.sparkline_details = [(item, daily_net[key][item]) for item in dates]
        return tuple(sorted(aggregations.values(), key=lambda item: item.total_net_qty, reverse=True))

    @staticmethod
    def _aggregate_market(
        events: tuple[BrokerFlowEvent, ...]
    ) -> dict[str, StockFlowAggregation]:
        aggregations: dict[str, StockFlowAggregation] = {}
        buying_branches_seen: dict[str, set[str]] = {}
        selling_branches_seen: dict[str, set[str]] = {}
        for event in events:
            aggregation = aggregations.get(event.stock_code)
            if aggregation is None:
                aggregation = StockFlowAggregation(
                    stock_code=event.stock_code,
                    stock_name=event.stock_name,
                )
                aggregations[event.stock_code] = aggregation
            aggregation.events.append(event)
            if event.lots_quality in {"observed", "degraded"}:
                aggregation.observed_event_count += 1
                aggregation.usable_event_count += 1
            elif event.lots_quality == "estimated":
                aggregation.estimated_event_count += 1
                aggregation.usable_event_count += 1
            else:
                aggregation.unavailable_event_count += 1
            if event.buy_qty is not None:
                aggregation.total_buy_qty += event.buy_qty
            if event.sell_qty is not None:
                aggregation.total_sell_qty += event.sell_qty
            if event.net_qty is not None:
                aggregation.total_net_qty += event.net_qty
                if event.net_qty > 0:
                    seen = buying_branches_seen.setdefault(event.stock_code, set())
                    if event.branch_display_name not in seen:
                        seen.add(event.branch_display_name)
                        aggregation.buying_branches.append(event.branch_display_name)
                elif event.net_qty < 0:
                    seen = selling_branches_seen.setdefault(event.stock_code, set())
                    if event.branch_display_name not in seen:
                        seen.add(event.branch_display_name)
                        aggregation.selling_branches.append(event.branch_display_name)

        for aggregation in aggregations.values():
            total = len(aggregation.events)
            aggregation.lots_coverage_ratio = (
                Decimal(aggregation.usable_event_count) / Decimal(total)
                if total
                else Decimal("1")
            )
            aggregation.lots_available = aggregation.usable_event_count > 0
            aggregation.has_estimated_lots = aggregation.estimated_event_count > 0
        return aggregations

    @staticmethod
    def _select_signals(
        signals: list[FlowSignalDTO],
        query: BrokerFlowDashboardQuery,
    ) -> tuple[tuple[FlowSignalDTO, ...], tuple[FlowSignalDTO, ...]]:
        if query.scope == "top50":
            top = sorted(
                (
                    signal
                    for signal in signals
                    if signal.aggregation.total_net_qty > 0
                ),
                key=lambda item: item.smart_money_score,
                reverse=True,
            )
            return tuple(top[: query.limit_per_side]), ()
        if query.scope == "bottom50":
            bottom = sorted(
                (
                    signal
                    for signal in signals
                    if signal.aggregation.total_net_qty < 0
                ),
                key=lambda item: item.aggregation.total_net_qty,
            )
            return (), tuple(bottom[: query.limit_per_side])

        positive = [signal for signal in signals if signal.aggregation.total_net_qty > 0]
        negative = [signal for signal in signals if signal.aggregation.total_net_qty < 0]
        top = sorted(positive, key=lambda item: item.smart_money_score, reverse=True)
        bottom = sorted(negative, key=lambda item: item.aggregation.total_net_qty)
        if query.scope not in {"all"}:
            top = top[: query.limit_per_side]
            bottom = bottom[: query.limit_per_side]
        return tuple(top), tuple(bottom)

    @staticmethod
    def _build_market_summary(signals: list[FlowSignalDTO]) -> SmartMoneySummaryDTO:
        summary = SmartMoneySummaryDTO()
        for signal in signals:
            net_qty = signal.aggregation.total_net_qty
            if net_qty > 0:
                summary.bullish_stock_count += 1
                if signal.smart_money_score >= 80 and net_qty >= 500:
                    summary.abnormal_signal_count += 1
            elif net_qty < 0:
                summary.bearish_stock_count += 1
                if net_qty <= -500:
                    summary.abnormal_signal_count += 1

        total = summary.bullish_stock_count + summary.bearish_stock_count
        if total <= 0:
            summary.market_regime = "Unknown"
            return summary

        heat = Decimal(summary.bullish_stock_count) * Decimal(100) / Decimal(total)
        summary.market_heat_score = float(heat)  # numeric-boundary: DTO/UI display
        if summary.market_heat_score > 60:
            summary.market_regime = "Bullish Flow"
        elif summary.market_heat_score < 40:
            summary.market_regime = "Bearish Flow"
        else:
            summary.market_regime = "Neutral"
        return summary


__all__ = [
    "BrokerFlowBatchSemanticPort",
    "BrokerFlowDashboardQueryService",
    "BrokerFlowDashboardRepository",
]
