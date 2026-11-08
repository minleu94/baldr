"""從既有歷史候選行情建立第一份可供 Colab 載入的競技場資料包。

只讀取指定候選 JSON 與正式資料庫，輸出落在 repo 的 ignored output/ 下；
不改資料庫、不連網、不上傳、不訓練，也不把來源收據當成時間切分前提。
"""

from __future__ import annotations

import argparse
from collections import defaultdict, deque
import csv
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Any, Iterable, Mapping, Sequence
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_ROOT = Path(
    os.environ.get("DATA_ROOT", "F:/Min/Python/Project/FA_Data")
)
DEFAULT_DATABASE = DEFAULT_DATA_ROOT / "sqlite" / "twstock.db"
DEFAULT_OUTPUT = Path("output/ml_arena_first_real_dataset_20261107")
COHORT_SYMBOLS = frozenset(
    {
        "2308", "2313", "2317", "2327", "2330", "2344", "2345",
        "2368", "2383", "2408", "2454", "3017", "3037", "3189",
        "3481", "6770", "8046",
    }
)
FEATURE_IDS = (
    "momentum20_adjusted_close_bp",
    "volatility20_adjusted_close_bp",
    "volume_change20_shares_bp",
    "market_breadth_60ma_bp",
    "monthly_revenue_yoy_bp",
)
LABEL_FORMULA = "round_half_even((stock_return - benchmark_return) * 10000)"
LABEL_BASIS = "fubon_adjusted_stock_open_proxy_and_ir0001_0900_open"
TIMEZONE_OFFSET = "+08:00"


class DatasetBuildError(ValueError):
    """輸入資料不符合本次研究資料契約。"""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _json_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _half_even_integer(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _bp_return(entry: Decimal, exit_value: Decimal) -> int:
    if entry <= 0 or exit_value <= 0:
        raise DatasetBuildError("label_open_must_be_positive")
    return _half_even_integer((exit_value / entry - Decimal("1")) * Decimal("10000"))


def _decimal(value: object, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise DatasetBuildError(f"invalid_decimal:{field}") from exc
    if not result.is_finite():
        raise DatasetBuildError(f"non_finite_decimal:{field}")
    return result


def _valid_int(value: object, field: str) -> int:
    if type(value) is not int:
        raise DatasetBuildError(f"integer_required:{field}")
    return value


def _parse_iso_date(value: object, field: str) -> date:
    if not isinstance(value, str):
        raise DatasetBuildError(f"date_string_required:{field}")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise DatasetBuildError(f"invalid_iso_date:{field}") from exc
    if parsed.isoformat() != value:
        raise DatasetBuildError(f"noncanonical_iso_date:{field}")
    return parsed


def _repo_output_path(value: str) -> Path:
    supplied = Path(value)
    if supplied.is_absolute():
        resolved = supplied.resolve(strict=False)
    else:
        resolved = (ROOT / supplied).resolve(strict=False)
    output_root = (ROOT / "output").resolve(strict=False)
    if resolved == output_root or not resolved.is_relative_to(output_root):
        raise DatasetBuildError("output_must_be_a_new_directory_under_repo_output")
    return resolved


def _connect_read_only(database: Path) -> sqlite3.Connection:
    resolved = database.resolve(strict=True)
    connection = sqlite3.connect(resolved.as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def _load_bundle(path: Path) -> Mapping[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DatasetBuildError("candidate_bundle_read_failed") from exc
    if not isinstance(payload, Mapping) or payload.get("is_synthetic") is not False:
        raise DatasetBuildError("real_candidate_bundle_required")
    samples = payload.get("samples")
    if not isinstance(samples, list) or not samples:
        raise DatasetBuildError("candidate_samples_required")
    if payload.get("candidate_sample_count") != len(samples):
        raise DatasetBuildError("candidate_sample_count_mismatch")
    seen: set[str] = set()
    for sample in samples:
        if not isinstance(sample, Mapping):
            raise DatasetBuildError("candidate_sample_must_be_object")
        sample_id = sample.get("sample_id")
        if not isinstance(sample_id, str) or sample_id in seen:
            raise DatasetBuildError("candidate_sample_id_invalid_or_duplicate")
        seen.add(sample_id)
    return payload


def _load_market_sessions(
    connection: sqlite3.Connection,
    start_date: date,
    end_date: date,
) -> list[str]:
    rows = connection.execute(
        """
        SELECT DISTINCT 日期 AS session_date
        FROM market_indices
        WHERE 指數名稱 = 'TAIEX'
          AND 日期 BETWEEN ? AND ?
        ORDER BY 日期
        """,
        (start_date.strftime("%Y%m%d"), end_date.strftime("%Y%m%d")),
    ).fetchall()
    sessions = [str(row["session_date"]) for row in rows]
    if not sessions:
        raise DatasetBuildError("tai_ex_session_calendar_empty")
    return sessions


def _build_market_breadth(
    connection: sqlite3.Connection,
    *,
    decision_dates: set[str],
    first_decision: str,
    calendar: Sequence[str],
) -> dict[str, dict[str, int]]:
    date_index = {session: index for index, session in enumerate(calendar)}
    if first_decision not in date_index:
        raise DatasetBuildError("first_decision_missing_from_taiex_calendar")
    warm_start_index = max(0, date_index[first_decision] - 90)
    warm_start = calendar[warm_start_index]
    windows: dict[str, deque[Decimal]] = defaultdict(lambda: deque(maxlen=60))
    counts: dict[str, list[int]] = {key: [0, 0] for key in decision_dates}
    query = connection.execute(
        """
        SELECT 日期 AS session_date, 證券代號 AS symbol, 收盤價 AS close
        FROM daily_prices
        WHERE 日期 BETWEEN ? AND ?
          AND 收盤價 IS NOT NULL
          AND 收盤價 > 0
        ORDER BY 證券代號, 日期
        """,
        (warm_start, max(decision_dates)),
    )
    with localcontext() as context:
        context.prec = 34
        for row in query:
            session = str(row["session_date"])
            symbol = str(row["symbol"])
            close = _decimal(row["close"], "daily_prices.close")
            values = windows[symbol]
            values.append(close)
            if session not in decision_dates or len(values) != 60:
                continue
            average = sum(values, Decimal("0")) / Decimal("60")
            counts[session][1] += 1
            if close > average:
                counts[session][0] += 1

    result: dict[str, dict[str, int]] = {}
    for session, (above, eligible) in counts.items():
        if eligible < 1000:
            raise DatasetBuildError(f"market_breadth_coverage_below_1000:{session}")
        breadth_bp = _half_even_integer(
            Decimal(above) * Decimal("10000") / Decimal(eligible)
        )
        result[session] = {
            "above_60ma_count": above,
            "eligible_count": eligible,
            "breadth_bp": breadth_bp,
        }
    return result


def _load_revenue_rows(
    connection: sqlite3.Connection,
    symbols: Sequence[str],
) -> dict[str, dict[str, dict[str, Any]]]:
    placeholders = ",".join("?" for _ in symbols)
    rows = connection.execute(
        f"""
        SELECT stock_code, period, announced_date, revenue, quality, source_version
        FROM fundamental_monthly_revenues
        WHERE stock_code IN ({placeholders})
        ORDER BY stock_code, period, announced_date, source_version
        """,
        tuple(symbols),
    ).fetchall()
    result: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in rows:
        symbol = str(row["stock_code"])
        period = str(row["period"])
        announced = row["announced_date"]
        if not isinstance(announced, str) or not announced:
            continue
        try:
            _parse_iso_date(announced, "monthly_revenue.announced_date")
            revenue = _decimal(row["revenue"], "monthly_revenue.revenue")
        except DatasetBuildError:
            continue
        if revenue <= 0:
            continue
        record = {
            "period": period,
            "announced_date": announced,
            "revenue": revenue,
            "quality": str(row["quality"] or "missing"),
            "source_version": str(row["source_version"] or ""),
        }
        current = result[symbol].get(period)
        if current is None or (announced, record["source_version"]) > (
            current["announced_date"], current["source_version"]
        ):
            result[symbol][period] = record
    return result


def _revenue_yoy(
    rows_by_period: Mapping[str, Mapping[str, Any]],
    decision_day: date,
) -> tuple[int | None, str | None, str | None]:
    decision_iso = decision_day.isoformat()
    visible = [
        row
        for row in rows_by_period.values()
        if row["announced_date"] < decision_iso and row["quality"] == "observed"
    ]
    if not visible:
        return None, None, None
    latest = max(visible, key=lambda row: (row["period"], row["announced_date"]))
    try:
        year_text, month_text = latest["period"].split("-", 1)
        prior_period = f"{int(year_text) - 1:04d}-{int(month_text):02d}"
    except (ValueError, AttributeError) as exc:
        raise DatasetBuildError("monthly_revenue_period_invalid") from exc
    prior = rows_by_period.get(prior_period)
    if (
        prior is None
        or prior["quality"] != "observed"
        or prior["announced_date"] >= decision_iso
        or prior["revenue"] <= 0
    ):
        return None, latest["period"], latest["announced_date"]
    with localcontext() as context:
        context.prec = 34
        growth = (latest["revenue"] / prior["revenue"] - Decimal("1")) * Decimal("10000")
        return _half_even_integer(growth), latest["period"], latest["announced_date"]


def _required_feature_values(sample: Mapping[str, Any]) -> dict[str, int]:
    features = sample.get("features")
    if not isinstance(features, list):
        raise DatasetBuildError("sample_features_must_be_list")
    values: dict[str, int] = {}
    for feature in features:
        if not isinstance(feature, Mapping):
            raise DatasetBuildError("feature_must_be_object")
        feature_id = feature.get("feature_id")
        if feature_id not in FEATURE_IDS[:3]:
            continue
        value = feature.get("candidate_value_bp")
        if value is None:
            raise DatasetBuildError(f"candidate_feature_value_missing:{feature_id}")
        values[str(feature_id)] = _valid_int(value, str(feature_id))
    if set(values) != set(FEATURE_IDS[:3]):
        raise DatasetBuildError("required_price_volume_features_incomplete")
    return values


def _session_offset(
    sessions: Sequence[str],
    session_index: Mapping[str, int],
    decision: str,
    actual: str,
    offset: int,
    field: str,
) -> None:
    if decision not in session_index or actual not in session_index:
        raise DatasetBuildError(f"session_calendar_date_missing:{field}")
    expected_index = session_index[decision] + offset
    if expected_index >= len(sessions) or sessions[expected_index] != actual:
        raise DatasetBuildError(f"session_offset_mismatch:{field}")


def _prepare_rows(
    bundle: Mapping[str, Any],
    *,
    calendar: Sequence[str],
    breadth: Mapping[str, Mapping[str, int]],
    revenues: Mapping[str, Mapping[str, Mapping[str, Any]]],
) -> tuple[list[dict[str, Any]], list[dict[str, str]], dict[str, Any]]:
    samples = bundle["samples"]
    session_index = {session: index for index, session in enumerate(calendar)}
    selected = [
        row for row in samples
        if str(row.get("symbol")) in COHORT_SYMBOLS
    ]
    all_dates = sorted({str(row["decision_date"]).replace("-", "") for row in selected})
    if len(all_dates) < 60:
        raise DatasetBuildError("fewer_than_60_decision_dates")
    eligible: list[dict[str, Any]] = []
    excluded: list[dict[str, str]] = []
    candidate_rounding_disagreements = 0
    candidate_rounding_max_abs_bp = 0
    label_date_min: str | None = None
    label_date_max: str | None = None
    input_symbols = sorted({str(row["symbol"]) for row in samples})

    for sample in selected:
        sample_id = str(sample["sample_id"])
        symbol = str(sample["symbol"])
        decision_text = str(sample["decision_date"])
        decision_day = _parse_iso_date(decision_text, "decision_date")
        decision_key = decision_day.strftime("%Y%m%d")
        label = sample.get("label")
        if not isinstance(label, Mapping):
            raise DatasetBuildError("sample_label_must_be_object")

        if label.get("rights_event_crossed") is True:
            excluded.append(
                {"sample_id": sample_id, "symbol": symbol, "decision_date": decision_text,
                 "reason": "unresolved_rights_consideration_unknown_in_holding_window"}
            )
            continue

        entry_date = str(label.get("entry_date") or "")
        exit_date = str(label.get("label_end_date") or "")
        _session_offset(calendar, session_index, decision_key, entry_date.replace("-", ""), 1, "entry_date")
        _session_offset(calendar, session_index, decision_key, exit_date.replace("-", ""), 21, "label_end_date")
        if label.get("horizon_sessions") != 20:
            raise DatasetBuildError("holding_horizon_must_be_20_sessions")

        try:
            stock_entry = _decimal(label["candidate_stock_adjusted_open_entry"], "stock_entry_open")
            stock_exit = _decimal(label["candidate_stock_adjusted_open_exit"], "stock_exit_open")
            benchmark_entry = _decimal(label["candidate_ir0001_0900_open_entry"], "benchmark_entry_open")
            benchmark_exit = _decimal(label["candidate_ir0001_0900_open_exit"], "benchmark_exit_open")
        except KeyError as exc:
            raise DatasetBuildError(f"label_endpoint_missing:{exc.args[0]}") from exc

        with localcontext() as context:
            context.prec = 34
            stock_return_bp = _bp_return(stock_entry, stock_exit)
            benchmark_return_bp = _bp_return(benchmark_entry, benchmark_exit)
            excess_bp = _half_even_integer(
                ((stock_exit / stock_entry) - (benchmark_exit / benchmark_entry))
                * Decimal("10000")
            )

        candidate_label = label.get("candidate_forward_excess_return_bp")
        if candidate_label is not None:
            candidate_label_bp = _valid_int(candidate_label, "candidate_label")
            disagreement = abs(candidate_label_bp - excess_bp)
            if disagreement > 1:
                raise DatasetBuildError(
                    f"candidate_label_disagreement_exceeds_rounding:{sample_id}:{disagreement}bp"
                )
            if disagreement:
                candidate_rounding_disagreements += 1
                candidate_rounding_max_abs_bp = max(candidate_rounding_max_abs_bp, disagreement)

        feature_values = _required_feature_values(sample)
        breadth_row = breadth.get(decision_key)
        if breadth_row is None:
            excluded.append(
                {"sample_id": sample_id, "symbol": symbol, "decision_date": decision_text,
                 "reason": "market_breadth_60ma_unavailable"}
            )
            continue
        revenue_bp, revenue_period, revenue_announced = _revenue_yoy(
            revenues.get(symbol, {}), decision_day
        )
        if revenue_bp is None:
            excluded.append(
                {"sample_id": sample_id, "symbol": symbol, "decision_date": decision_text,
                 "reason": "observed_monthly_revenue_yoy_unavailable"}
            )
            continue

        exit_day = _parse_iso_date(exit_date, "label_end_date")
        maturity = datetime.combine(exit_day, time(9, 5)).isoformat(timespec="seconds") + TIMEZONE_OFFSET
        decision_at = datetime.combine(decision_day, time(17, 0)).isoformat(timespec="seconds") + TIMEZONE_OFFSET
        feature_clocks = {
            FEATURE_IDS[0]: decision_text,
            FEATURE_IDS[1]: decision_text,
            FEATURE_IDS[2]: decision_text,
            FEATURE_IDS[3]: decision_text,
            FEATURE_IDS[4]: revenue_announced,
        }
        if any(clock is None or clock > decision_text for clock in feature_clocks.values()):
            raise DatasetBuildError("feature_timestamp_after_decision")

        row = {
            "sample_id": sample_id,
            "decision_date": decision_text,
            "decision_at": decision_at,
            "symbol": symbol,
            "market": str(sample.get("market") or "TWSE"),
            "universe_id": "tw50_midcap100_2026_17_symbol_research_subset",
            "features": {
                **feature_values,
                FEATURE_IDS[3]: int(breadth_row["breadth_bp"]),
                FEATURE_IDS[4]: int(revenue_bp),
            },
            "feature_available_dates": feature_clocks,
            "feature_status": {
                FEATURE_IDS[0]: "research_candidate_from_adjusted_daily_history",
                FEATURE_IDS[1]: "research_candidate_from_adjusted_daily_history",
                FEATURE_IDS[2]: "research_candidate_from_daily_volume_history",
                FEATURE_IDS[3]: "derived_research_proxy_from_tracked_symbols",
                FEATURE_IDS[4]: "research_candidate_asof_announcement_date",
            },
            "market_breadth_coverage": {
                "above_60ma_count": int(breadth_row["above_60ma_count"]),
                "eligible_count": int(breadth_row["eligible_count"]),
                "universe_scope": "currently_tracked_symbols_with_60_valid_daily_closes",
            },
            "monthly_revenue_source_period": revenue_period,
            "label": {
                "entry_date": entry_date,
                "exit_date": exit_date,
                "horizon_sessions": 20,
                "label_available_at": maturity,
                "stock_total_return_bp": stock_return_bp,
                "benchmark_total_return_bp": benchmark_return_bp,
                "forward_excess_return_bp": excess_bp,
                "benchmark_id": "IR0001",
                "price_basis": LABEL_BASIS,
                "formula": LABEL_FORMULA,
                "costs_included": False,
                "corporate_action_dates_in_holding_window": list(
                    label.get("corporate_action_dates_in_holding_window") or []
                ),
                "stock_return_basis_quality": "provider_adjusted_proxy",
                "label_status": "recomputed_research_candidate",
            },
            "data_status": "research_candidate_not_formally_qualified",
        }
        eligible.append(row)
        label_date_min = min(label_date_min, exit_date) if label_date_min else exit_date
        label_date_max = max(label_date_max, exit_date) if label_date_max else exit_date

    if not eligible:
        raise DatasetBuildError("no_eligible_samples_after_field_checks")
    eligible_dates = sorted({row["decision_date"] for row in eligible})
    if len(eligible_dates) < 60:
        raise DatasetBuildError("fewer_than_60_eligible_decision_dates")
    summary = {
        "candidate_sample_count": len(samples),
        "candidate_cohort_sample_count": len(selected),
        "candidate_out_of_cohort_sample_count": len(samples) - len(selected),
        "cohort_symbols": sorted(COHORT_SYMBOLS),
        "symbols_in_source": input_symbols,
        "eligible_sample_count": len(eligible),
        "research_candidate_sample_count": len(eligible),
        "eligible_decision_date_count": len(eligible_dates),
        "first_decision_date": eligible_dates[0],
        "last_decision_date": eligible_dates[-1],
        "first_label_end_date": label_date_min,
        "last_label_end_date": label_date_max,
        "excluded_sample_count": len(excluded),
        "candidate_rounding_disagreement_count": candidate_rounding_disagreements,
        "candidate_rounding_max_abs_bp": candidate_rounding_max_abs_bp,
    }
    return eligible, excluded, summary


def _write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _write_dataset(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(_json_text(row) + "\n")


def _quality_report(summary: Mapping[str, Any], artifact_hashes: Mapping[str, str]) -> str:
    excluded_reasons: dict[str, int] = {}
    for item in summary.get("exclusions", []):
        reason = str(item["reason"])
        excluded_reasons[reason] = excluded_reasons.get(reason, 0) + 1
    reason_rows = "\n".join(
        f"- `{reason}`：{count} 筆" for reason, count in sorted(excluded_reasons.items())
    ) or "- 無"
    hashes = "\n".join(
        f"- `{name}`：`{digest}`" for name, digest in sorted(artifact_hashes.items())
    )
    return f"""# 第一場真實資料競技場品質報告

## 結果

- 候選資料：{summary['candidate_sample_count']:,} 筆；本次 17 檔研究子群：{summary['candidate_cohort_sample_count']:,} 筆。
- 子群外 {summary['candidate_out_of_cohort_sample_count']:,} 筆（代碼 {', '.join(summary.get('cohort_excluded_symbols', []))}）未混入輸出；子群內排除原因另列如下。
- 結構完整的研究候選列：**{summary['research_candidate_sample_count']:,} 筆**，涵蓋 {summary['eligible_decision_date_count']} 個決策日；範圍 {summary['first_decision_date']} 至 {summary['last_decision_date']}。
- 標籤端點：{summary['first_label_end_date']} 至 {summary['last_label_end_date']}；每筆 T+1 開盤進場、T+21 開盤出場；`label_available_at` 是 Purged Walk-Forward 使用的契約成熟時刻（T+21 09:05 Asia/Taipei），不是供應商收件時間。
- 每列含 {len(FEATURE_IDS)} 個整數 bp 特徵；沒有把 missing 填成 0。

## 特徵與時間欄位

- 價量：20 日調整收盤動能、20 日調整收盤報酬母體波動（ddof=0）、當日成交量相對前 20 日均量變化。狀態明確標成 research candidate。
- 市場：以 `daily_prices` 逐股票最近 60 個有效收盤價重算目前本機追蹤股票中高於 60MA 的比例；每列附分子與分母。這不是歷史全市場成分母體。
- 月營收：按資料內公告日期選用嚴格早於決策日的最近月份，與去年同月計算年增率；同日公告不納入。時間欄記錄公告日，不冒稱實際收件時刻。
- 決策時間固定為當日 17:00 Asia/Taipei，讓當日收盤特徵位於決策截止前；來源日期與公告日期可供時間排序。價格資料的確切收件時刻未被編造成可用時間戳。

## 標籤與資料界線

- canonical 超額公式固定為「個股毛報酬 bp 減 IR0001 毛報酬 bp」，由未取整的開盤價比率相減後一次 ROUND_HALF_EVEN 到整數 bp。候選包舊標籤有 {summary['candidate_rounding_disagreement_count']} 列因先行取整而差異，最大差距 {summary['candidate_rounding_max_abs_bp']} bp；輸出採本次公式重算。兩個個別報酬欄位各自取整，不可相減重建超額標籤。
- 個股開盤價採 Fubon `adjusted=true` 歷史序列作為**調整價代理值**；IR0001 採 09:00 一分鐘 K 開盤。標籤可供第一輪探索實驗，不代表已完成正式或完整股東總報酬資格確認。
- 2313 的 20 列因來源標記 `rights_event_crossed` 而排除；原件沒有提供權利現金對價，不能據此斷定為有償認股。其他 provider-adjusted 價格窗口保留事件日期供切片。
- 股票群為 2026 年 Taiwan 50／Mid-Cap 100 候選子群中的 17 檔；這不是歷史全市場母體，也不能外推全市場策略表現。
- 這是可供 Colab 載入的研究候選資料包，不含費用、滑價、漲跌停成交約束；本次只建資料，未執行模型訓練或上傳。

## 排除列

{reason_rows}

## 輸入雜湊

{hashes}
"""


def build_dataset(candidate_path: Path, database_path: Path, output_path: Path) -> dict[str, Any]:
    candidate = candidate_path.resolve(strict=True)
    database = database_path.resolve(strict=True)
    destination = _repo_output_path(str(output_path))
    if destination.exists():
        raise DatasetBuildError("output_exists_create_only")
    destination.parent.mkdir(parents=True, exist_ok=True)

    bundle = _load_bundle(candidate)
    samples = bundle["samples"]
    selected = [row for row in samples if str(row.get("symbol")) in COHORT_SYMBOLS]
    decision_dates = {str(row["decision_date"]).replace("-", "") for row in selected}
    if not decision_dates:
        raise DatasetBuildError("selected_cohort_has_no_candidate_dates")
    min_day = _parse_iso_date(
        min(str(row["decision_date"]) for row in selected), "decision_date"
    )

    connection = _connect_read_only(database)
    try:
        # 60 個有效收盤需至少約 90 個市場交易日的暖機區間。
        start_calendar = min_day - timedelta(days=180)
        max_label_day = max(
            _parse_iso_date(str(row["label"]["label_end_date"]), "label_end_date")
            for row in selected
        )
        calendar = _load_market_sessions(connection, start_calendar, max_label_day)
        session_index = {session: index for index, session in enumerate(calendar)}
        for day in decision_dates:
            if day not in session_index:
                raise DatasetBuildError(f"decision_date_missing_from_taiex_calendar:{day}")
        breadth = _build_market_breadth(
            connection,
            decision_dates=decision_dates,
            first_decision=min(decision_dates),
            calendar=calendar,
        )
        symbols = sorted(COHORT_SYMBOLS)
        revenues = _load_revenue_rows(connection, symbols)
        daily_price_count = int(
            connection.execute("SELECT COUNT(*) FROM daily_prices").fetchone()[0]
        )
        market_index_count = int(
            connection.execute(
                "SELECT COUNT(*) FROM market_indices WHERE 指數名稱='TAIEX'"
            ).fetchone()[0]
        )
        revenue_count = int(
            connection.execute(
                "SELECT COUNT(*) FROM fundamental_monthly_revenues WHERE stock_code IN ("
                + ",".join("?" for _ in symbols) + ")",
                tuple(symbols),
            ).fetchone()[0]
        )
    finally:
        connection.close()

    rows, excluded, summary = _prepare_rows(
        bundle,
        calendar=calendar,
        breadth=breadth,
        revenues=revenues,
    )
    summary["exclusions"] = excluded
    summary["cohort_excluded_symbols"] = sorted(
        set(str(row.get("symbol")) for row in samples) - COHORT_SYMBOLS
    )

    flat_rows = []
    for row in rows:
        flat_rows.append(
            {
                "sample_id": row["sample_id"],
                "decision_date": row["decision_date"],
                "decision_at": row["decision_at"],
                "symbol": row["symbol"],
                "market": row["market"],
                **row["features"],
                "entry_date": row["label"]["entry_date"],
                "exit_date": row["label"]["exit_date"],
                "label_available_at": row["label"]["label_available_at"],
                "stock_total_return_bp": row["label"]["stock_total_return_bp"],
                "benchmark_total_return_bp": row["label"]["benchmark_total_return_bp"],
                "forward_excess_return_bp": row["label"]["forward_excess_return_bp"],
            }
        )

    candidate_hash = _sha256_file(candidate)
    with tempfile.TemporaryDirectory(
        prefix=f".{destination.name}.build-",
        dir=str(destination.parent),
    ) as temporary_name:
        staging = Path(temporary_name)
        _write_dataset(staging / "arena_dataset.jsonl", rows)
        _write_csv(
            staging / "arena_dataset.csv",
            flat_rows,
            (
                "sample_id", "decision_date", "decision_at", "symbol", "market",
                *FEATURE_IDS, "entry_date", "exit_date", "label_available_at",
                "stock_total_return_bp", "benchmark_total_return_bp",
                "forward_excess_return_bp",
            ),
        )
        _write_csv(
            staging / "research_candidate_sample_list.csv",
            [
                {
                    "sample_id": row["sample_id"],
                    "decision_date": row["decision_date"],
                    "symbol": row["symbol"],
                    "label_available_at": row["label"]["label_available_at"],
                    "forward_excess_return_bp": row["label"]["forward_excess_return_bp"],
                }
                for row in rows
            ],
            ("sample_id", "decision_date", "symbol", "label_available_at", "forward_excess_return_bp"),
        )
        _write_csv(
            staging / "excluded_sample_list.csv",
            excluded,
            ("sample_id", "symbol", "decision_date", "reason"),
        )

        artifacts = {
            name: _sha256_file(staging / name)
            for name in ("arena_dataset.jsonl", "arena_dataset.csv", "research_candidate_sample_list.csv", "excluded_sample_list.csv")
        }
        summary["data_sources"] = {
            "candidate_bundle_sha256": candidate_hash,
            "candidate_bundle_name": candidate.name,
            "sqlite_database_name": database.name,
            "daily_prices_row_count": daily_price_count,
            "tai_ex_market_index_row_count": market_index_count,
            "selected_symbols_monthly_revenue_row_count": revenue_count,
            "taiex_calendar_session_count": len(calendar),
        }
        summary["feature_ids"] = list(FEATURE_IDS)
        summary["label_contract"] = {
            "entry": "T+1 open endpoint in local TAIEX-date sequence",
            "exit": "T+21 open endpoint in local TAIEX-date sequence",
            "label_maturity": "T+21 09:05:00 Asia/Taipei",
            "formula": LABEL_FORMULA,
            "rounding": "ROUND_HALF_EVEN once after arithmetic subtraction",
            "stock_return_basis": LABEL_BASIS,
            "research_only": True,
            "source_receipt_time_verified": False,
        }
        summary["decision_contract"] = {
            "decision_at": "17:00:00 Asia/Taipei",
            "price_features_use_decision_date_close": True,
            "feature_availability_rule": "feature_available_date <= decision_date",
            "feature_dates_are_source_session_or_announcement_dates_not_receipt_timestamps": True,
        }
        summary["artifact_sha256"] = artifacts
        manifest_bytes = (_json_text(summary) + "\n").encode("utf-8")
        (staging / "manifest.json").write_bytes(manifest_bytes)
        report = _quality_report(summary, {"candidate_bundle": candidate_hash, **artifacts})
        (staging / "quality_report.md").write_text(report, encoding="utf-8", newline="\n")
        (staging / "README_COLAB_DATA.md").write_text(
            """# Baldr Arena 歷史研究候選資料包

解壓後可在 Colab 使用 pandas 載入 `arena_dataset.jsonl` 或扁平欄位版 `arena_dataset.csv`。JSONL 保留逐列品質狀態與可用日期；CSV 僅含特徵值、標籤與切分時間欄位。

```python
import json
import pandas as pd

with open("manifest.json", encoding="utf-8") as stream:
    manifest = json.load(stream)
rows = pd.read_json("arena_dataset.jsonl", lines=True)
feature_ids = manifest["feature_ids"]
feature_matrix = pd.DataFrame(
    rows["features"].map(lambda values: [values[key] for key in feature_ids]).tolist(),
    columns=feature_ids,
)
target = rows["label"].map(lambda value: value["forward_excess_return_bp"])
```

若改讀 CSV，直接選取 `manifest.json` 中列出的五個 `feature_ids` 欄位，標籤欄為 `forward_excess_return_bp`。

依 `decision_at` 排序資料；Purged Walk-Forward 的訓練列須滿足其 `label_available_at`
早於測試折起點。`manifest.json` 與 `quality_report.md` 說明欄位、標籤和排除項。
JSONL 列內 `feature_status`／`label_status` 會保留候選性質；扁平 CSV 沒有狀態欄。`label_available_at` 是標籤成熟契約時間，不能解讀成供應商實際收件紀錄。本包可用於第一輪離線探索；本次只建資料，沒有執行模型或自動上傳 Drive/Colab。
""",
            encoding="utf-8",
            newline="\n",
        )
        with ZipFile(staging / "arena_dataset_colab_research_v2.zip", "w", ZIP_DEFLATED) as archive:
            for name in (
                "arena_dataset.jsonl", "arena_dataset.csv", "research_candidate_sample_list.csv",
                "excluded_sample_list.csv", "manifest.json", "quality_report.md",
                "README_COLAB_DATA.md",
            ):
                archive.write(staging / name, arcname=name)
        (staging / "arena_dataset_colab_research_v2.zip.sha256").write_text(
            _sha256_file(staging / "arena_dataset_colab_research_v2.zip")
            + "  arena_dataset_colab_research_v2.zip\n",
            encoding="ascii",
            newline="\n",
        )
        try:
            staging.rename(destination)
        except FileExistsError as exc:
            raise DatasetBuildError("output_exists_create_only") from exc

    return summary


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="建立第一份歷史價量競技場真實資料包（離線、唯讀、create-only）。"
    )
    parser.add_argument("--candidate-bundle", required=True, type=Path)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--output", type=str, default=str(DEFAULT_OUTPUT))
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    try:
        result = build_dataset(args.candidate_bundle, args.database, Path(args.output))
    except (DatasetBuildError, OSError, sqlite3.Error) as exc:
        print(_json_text({"status": "rejected", "reason": str(exc)}))
        return 2
    print(
        _json_text(
            {
                "status": "built",
                "output": str(_repo_output_path(args.output)),
                "research_candidate_sample_count": result["research_candidate_sample_count"],
                "eligible_decision_date_count": result["eligible_decision_date_count"],
                "excluded_sample_count": result["excluded_sample_count"],
                "first_decision_date": result["first_decision_date"],
                "last_decision_date": result["last_decision_date"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
