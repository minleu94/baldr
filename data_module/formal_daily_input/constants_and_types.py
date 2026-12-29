"""Formal daily input producer 常數、例外與核心資料結構。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path
from zoneinfo import ZoneInfo


TAIPEI = ZoneInfo("Asia/Taipei")
RULE_SESSION_OPEN = time(9, 0)
RULE_SESSION_CLOSE = time(13, 30)
PIT_PREOPEN_CUTOFF = time(8, 30)
PIT_SOURCE_MAX_BYTES = 8 * 1024 * 1024
PIT_SOURCE_TIMEOUT_SECONDS = 30.0
PIT_CANDIDATE_ARCHIVE_SCHEMA_VERSION = "formal-input-pit-candidate-archive.v1"
DAILY_FORMAL_INPUT_PRODUCER_SCHEMA_VERSION = (
    "formal-input-daily-producer-receipt.v1"
)
DAILY_FORMAL_INPUT_PRODUCER_VERSION = "bounded-source-handoff.v2"
DAILY_FORMAL_INPUT_SOURCE_RECEIPT_SCHEMA_VERSION = (
    "formal-input-daily-source-receipt.v1"
)
DAILY_FORMAL_INPUT_PUBLICATION_CONTEXT_SCHEMA_VERSION = (
    "formal-input-daily-publication-context.v1"
)
FORMAL_PAPER_SOURCE_CUSTODY_SCHEMA_VERSION = (
    "formal-paper-source-custody.v1"
)
PAPER_EXECUTION_EVENT_CAPTURE_SCHEMA_VERSION = (
    "paper-execution-event-capture.v2"
)
PAPER_EXECUTION_EVENT_CAPTURE_PARSER_VERSION = "twse-mis-stock-info.v1"
TWSE_MIS_STOCK_INFO_ENDPOINT = (
    "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
)
PAPER_EXECUTION_SOURCE_TIME_SEMANTICS = (
    "official_open_price_captured_at_session_open;"
    "raw_tlong_is_quote_observation_time"
)
PAPER_EXECUTION_CAPTURE_WINDOW_MAX_SECONDS = 300
PAPER_EVENT_CAPTURE_CUSTODY_SCHEMA_VERSION = "paper-event-capture-custody.v1"
PAPER_RECEIPT_FORMAL_ELIGIBILITY_SCHEMA_VERSION = (
    "paper-receipt-formal-eligibility.v2"
)
PAPER_EXECUTION_EVENT_CAPTURE_MAX_BYTES = 4 * 1024 * 1024
RULE_HMAC_KEY_ENV = "RULE_CHAMPION_CONTROLLED_STORE_HMAC_KEY"
RULE_STORE_ID_ENV = "RULE_CHAMPION_CONTROLLED_STORE_ID"
FORMAL_LEDGER_ENV = "BALDR_ML_FORMAL_PORTFOLIO_LEDGER_PATH"
FORMAL_RULE_ENV = "BALDR_ML_FORMAL_RULE_CHAMPION_HISTORY_PATH"
FORMAL_SECTOR_ENV = "BALDR_ML_PIT_SECTOR_MEMBERSHIP_PATH"
PAPER_SNAPSHOT_ENV = "BALDR_ML_PAPER_PORTFOLIO_SNAPSHOT_DB_PATH"
PAPER_FILL_ENV = "BALDR_ML_PAPER_TRADE_LEDGER_DB_PATH"


class FormalDailyInputProducerError(ValueError):
    """日常三項 input handoff 的 fail-closed 錯誤。"""


@dataclass(frozen=True)
class DailyFormalInputPaths:
    """由呼叫端明確指定的來源與輸出路徑。"""

    output_root: Path
    development_output_root: Path
    market_db: Path
    clock_manifest: Path | None = None
    # Daily Rule source clock and cumulative Paper portfolio clock are
    # intentionally separate.  The former versions the current decision
    # universe; the latter keeps the already accumulated state interval alive
    # across natural days and must not reset at every Rule capture.
    portfolio_clock_manifest: Path | None = None
    universe_symbols: Path | None = None
    owner_acceptance: Path | None = None
    formal_ledger_path: Path | None = None
    formal_rule_history_path: Path | None = None
    formal_sector_path: Path | None = None
    paper_snapshot_db_path: Path | None = None
    paper_trade_ledger_db_path: Path | None = None
    # A same-run Paper ledger candidate is only a Formal-ready input after the
    # actual Paper execution receipt has been read back.  The caller supplies
    # the exact immutable receipt root; this module never falls back to D or
    # chooses a latest receipt by timestamp.
    paper_execution_receipt_root: Path | None = None
    publication_root: Path | None = None
    # PIT 的獨立 denominator 不沿用 Rule universe；缺少時 handoff 只能
    # 保存 custody candidate，不能把 current source union 當正式歷史範圍。
    pit_expected_universe_path: Path | None = None
    # 歷史 coverage 起點必須由呼叫端明確給出；不可從目前 archive 的
    # 最早日期倒推，否則缺日會被遮蔽成看似完整的 Formal history。
    pit_history_coverage_start: date | None = None
    # 日常 Formal wrapper 可要求 PIT 只重驗 08:30 前已保存的 archive；
    # 設定後不會在盤後重新抓取同一自然日的官方 source。
    pit_preopen_archive_root: Path | None = None
    # 排程可把已驗證的官方日曆／臨時休市 cache 傳入同一個 consumer；
    # cache 只讀，缺失或過期仍由 OfficialTradingCalendar 回報 unknown。
    official_calendar_cache_path: Path | None = None
    official_temporary_closure_path: Path | None = None
    # The common identity is written only after all three exact formal
    # consumers have passed.  Receipt paths are supplied by the producer
    # boundary; this module never searches a publication directory for a
    # convenient ``receipt.json``.
    common_identity_manifest_path: Path | None = None
    formal_source_receipt_paths: Mapping[str, Path] | None = None
    daily_rule_lineage: Mapping[str, object] | None = None


@dataclass(frozen=True)
class OfficialSourceResponse:
    """一個 bounded 官方 response 的 bytes 與 completion metadata。"""

    body: bytes
    metadata: Mapping[str, object]
