from __future__ import annotations

import argparse
import bisect
import csv
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import json
from pathlib import Path
import zipfile


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_YAHOO_DIR = ROOT / "output/research/yahoo_indices_2014_20261108"
DEFAULT_V8_DIR = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8"
DEFAULT_OUTPUT = ROOT / "output/ml_arena_cross_market_yahoo_features_20261109_v1"
EXPECTED_YAHOO_MANIFEST_SHA256 = "b0cca87bece8b178a6df0fc679d8139552fd575407f8cab7951861e797971d93"
EXPECTED_YAHOO_HASH_MANIFEST_SHA256 = "3aa2cc07589284109e4dfddb78dd44244987e5e00aa5fa4f50a31ad49146dc1c"
EXPECTED_V8_ARCHIVE_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_V8_MATRIX_SHA256 = "46e352f797df92efadbbaacd2704dc7bcf05e23038b974642dcc441f06d6c511"
TICKERS = {
    "gspc": "^GSPC",
    "ixic": "^IXIC",
    "sox": "^SOX",
    "dji": "^DJI",
    "rut": "^RUT",
}
MATURITY_STATUS = "research_candidate_scoped_action_total_return_excess"
PRECISION = Decimal("1")
BP = Decimal("10000")


@dataclass(frozen=True)
class IndexHistory:
    ticker: str
    name: str
    dates: tuple[date, ...]
    closes: tuple[Decimal, ...]
    source_rows: tuple[dict[str, str], ...]
    returns: tuple[Decimal | None, ...]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8-sig") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"expected_json_object:{path}")
    return value


def write_json(path: Path, value: dict) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


def decimal_bp(value: Decimal) -> str:
    return format(value.quantize(PRECISION, rounding=ROUND_HALF_EVEN), "f")


def load_index_history(yahoo_dir: Path, short_name: str, ticker: str) -> IndexHistory:
    csv_path = yahoo_dir / f"{short_name.upper()}.csv"
    required = {
        "ticker",
        "index_name",
        "trade_date",
        "source_timestamp",
        "close",
        "source_timezone",
        "source_timezone_basis",
        "source_id",
        "downloaded_at_utc",
        "source_first_visible_at",
        "source_updated_at",
        "pit_eligibility",
        "record_sha256",
    }
    with csv_path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = set(reader.fieldnames or ())
        if not required.issubset(fields):
            raise ValueError(f"yahoo_schema_missing:{ticker}:{sorted(required - fields)}")
        rows = list(reader)

    if not rows:
        raise ValueError(f"yahoo_empty:{ticker}")
    dates: list[date] = []
    closes: list[Decimal] = []
    previous: date | None = None
    index_name = rows[0]["index_name"]
    for row in rows:
        if row["ticker"] != ticker:
            raise ValueError(f"ticker_mismatch:{ticker}:{row['ticker']}")
        if row["pit_eligibility"] != "ineligible":
            raise ValueError(f"unexpected_pit_eligibility:{ticker}:{row['pit_eligibility']}")
        if not row["source_first_visible_at"] == "" or not row["source_updated_at"] == "":
            raise ValueError(f"source_availability_changed:{ticker}:{row['trade_date']}")
        parsed_date = date.fromisoformat(row["trade_date"])
        if previous is not None and parsed_date <= previous:
            raise ValueError(f"yahoo_dates_not_strictly_sorted:{ticker}:{row['trade_date']}")
        try:
            close = Decimal(row["close"])
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"invalid_close:{ticker}:{row['trade_date']}") from exc
        if not close.is_finite() or close <= 0:
            raise ValueError(f"nonpositive_close:{ticker}:{row['trade_date']}")
        if not row["record_sha256"]:
            raise ValueError(f"missing_source_record_hash:{ticker}:{row['trade_date']}")
        dates.append(parsed_date)
        closes.append(close)
        previous = parsed_date

    returns: list[Decimal | None] = [None]
    with localcontext() as context:
        context.prec = 50
        for index in range(1, len(closes)):
            returns.append(closes[index] / closes[index - 1] - Decimal(1))
    return IndexHistory(
        ticker=ticker,
        name=index_name,
        dates=tuple(dates),
        closes=tuple(closes),
        source_rows=tuple(rows),
        returns=tuple(returns),
    )


def feature_values(history: IndexHistory, index: int) -> tuple[str, str, str, str, str, str]:
    row = history.source_rows[index]
    status = "complete_date_aligned_not_pit"
    if index < 20:
        status = "missing_insufficient_history"
        return row["close"], "", "", "", status, ""
    with localcontext() as context:
        context.prec = 50
        return_1 = history.returns[index]
        if return_1 is None:
            raise ValueError(f"return_1_missing:{history.ticker}:{history.dates[index]}")
        return_5 = history.closes[index] / history.closes[index - 5] - Decimal(1)
        return_20 = history.closes[index] / history.closes[index - 20] - Decimal(1)
        trailing_returns = history.returns[index - 19 : index + 1]
        if len(trailing_returns) != 20 or any(value is None for value in trailing_returns):
            raise ValueError(f"volatility_window_incomplete:{history.ticker}:{history.dates[index]}")
        concrete_returns = [value for value in trailing_returns if value is not None]
        mean = sum(concrete_returns, Decimal(0)) / Decimal(20)
        population_variance = sum(
            ((value - mean) ** 2 for value in concrete_returns), Decimal(0)
        ) / Decimal(20)
        volatility_20 = population_variance.sqrt() * BP
        return (
            row["close"],
            decimal_bp(return_1 * BP),
            decimal_bp(return_5 * BP),
            decimal_bp(return_20 * BP),
            status,
            decimal_bp(volatility_20),
        )


def sidecar_columns() -> list[str]:
    columns = ["decision_date", "asof_method"]
    for prefix in TICKERS:
        columns.extend(
            [
                f"{prefix}_source_trade_date",
                f"{prefix}_source_timestamp",
                f"{prefix}_source_timezone",
                f"{prefix}_source_timezone_basis",
                f"{prefix}_source_id",
                f"{prefix}_source_downloaded_at_utc",
                f"{prefix}_source_record_sha256",
                f"{prefix}_source_pit_eligibility",
                f"{prefix}_source_available_at",
                f"{prefix}_session_close_at",
                f"{prefix}_age_calendar_days",
                f"{prefix}_source_close",
                f"{prefix}_feature_status",
                f"{prefix}_return_1_session_bp",
                f"{prefix}_return_5_session_bp",
                f"{prefix}_return_20_session_bp",
                f"{prefix}_volatility_20_session_bp",
            ]
        )
    return columns


def collect_decision_dates(matrix_path: Path) -> list[date]:
    dates: set[date] = set()
    with gzip.open(matrix_path, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"decision_date", "decision_at"}.issubset(set(reader.fieldnames or ())):
            raise ValueError("v8_matrix_missing_decision_fields")
        for row in reader:
            dates.add(date.fromisoformat(row["decision_date"]))
    if not dates:
        raise ValueError("v8_matrix_has_no_decision_dates")
    return sorted(dates)


def build_sidecar(
    sidecar_path: Path,
    decision_dates: list[date],
    histories: dict[str, IndexHistory],
) -> dict:
    age_counts: dict[str, Counter[str]] = {prefix: Counter() for prefix in TICKERS}
    coverage: dict[str, dict[str, int]] = {
        prefix: {"dates": len(decision_dates), "strict_prior_session": 0, "complete_features": 0}
        for prefix in TICKERS
    }
    with sidecar_path.open("xb") as binary_stream:
        with gzip.GzipFile(filename="", mode="wb", fileobj=binary_stream, mtime=0) as gzip_stream:
            import io

            with io.TextIOWrapper(gzip_stream, encoding="utf-8", newline="") as text_stream:
                writer = csv.DictWriter(
                    text_stream,
                    fieldnames=sidecar_columns(),
                    extrasaction="raise",
                    lineterminator="\n",
                )
                writer.writeheader()
                for decision_date in decision_dates:
                    output: dict[str, str] = {
                        "decision_date": decision_date.isoformat(),
                        "asof_method": "latest_source_trade_date_strictly_before_taiwan_decision_date",
                    }
                    for prefix, history in histories.items():
                        index = bisect.bisect_left(history.dates, decision_date) - 1
                        if index < 0:
                            output.update(
                                {
                                    f"{prefix}_feature_status": "missing_no_prior_session",
                                    f"{prefix}_source_available_at": "",
                                    f"{prefix}_session_close_at": "",
                                }
                            )
                            continue
                        source = history.source_rows[index]
                        source_date = history.dates[index]
                        age_days = (decision_date - source_date).days
                        if age_days <= 0:
                            raise ValueError(f"nonprior_source_date:{prefix}:{decision_date}:{source_date}")
                        source_close, return_1, return_5, return_20, status, volatility_20 = feature_values(
                            history, index
                        )
                        coverage[prefix]["strict_prior_session"] += 1
                        if status == "complete_date_aligned_not_pit":
                            coverage[prefix]["complete_features"] += 1
                        age_counts[prefix][str(age_days)] += 1
                        output.update(
                            {
                                f"{prefix}_source_trade_date": source["trade_date"],
                                f"{prefix}_source_timestamp": source["source_timestamp"],
                                f"{prefix}_source_timezone": source["source_timezone"],
                                f"{prefix}_source_timezone_basis": source["source_timezone_basis"],
                                f"{prefix}_source_id": source["source_id"],
                                f"{prefix}_source_downloaded_at_utc": source["downloaded_at_utc"],
                                f"{prefix}_source_record_sha256": source["record_sha256"],
                                f"{prefix}_source_pit_eligibility": source["pit_eligibility"],
                                f"{prefix}_source_available_at": source["source_first_visible_at"],
                                f"{prefix}_session_close_at": "",
                                f"{prefix}_age_calendar_days": str(age_days),
                                f"{prefix}_source_close": source_close,
                                f"{prefix}_feature_status": status,
                                f"{prefix}_return_1_session_bp": return_1,
                                f"{prefix}_return_5_session_bp": return_5,
                                f"{prefix}_return_20_session_bp": return_20,
                                f"{prefix}_volatility_20_session_bp": volatility_20,
                            }
                        )
                    writer.writerow(output)
    return {
        "date_coverage": coverage,
        "calendar_age_days_by_ticker": {key: dict(value) for key, value in age_counts.items()},
    }


def summarize_common_sample(
    matrix_path: Path,
    v8_manifest: dict,
    sidecar_path: Path,
    expected_sidecar_rows: int,
) -> dict:
    feature_sets = v8_manifest["feature_id_sets"]
    e0_features = list(feature_sets["core_price_volume_market_context"])
    ticker_features = {
        "gspc": [
            "gspc_return_1_session_bp",
            "gspc_return_5_session_bp",
            "gspc_return_20_session_bp",
            "gspc_volatility_20_session_bp",
        ],
        "ixic": [
            "ixic_return_1_session_bp",
            "ixic_return_5_session_bp",
            "ixic_return_20_session_bp",
            "ixic_volatility_20_session_bp",
        ],
        "sox": [
            "sox_return_1_session_bp",
            "sox_return_5_session_bp",
            "sox_return_20_session_bp",
            "sox_volatility_20_session_bp",
        ],
        "dji": [
            "dji_return_1_session_bp",
            "dji_return_5_session_bp",
            "dji_return_20_session_bp",
            "dji_volatility_20_session_bp",
        ],
        "rut": [
            "rut_return_1_session_bp",
            "rut_return_5_session_bp",
            "rut_return_20_session_bp",
            "rut_volatility_20_session_bp",
        ],
    }
    groups = {
        "E0": [],
        "E1": [*ticker_features["gspc"], *ticker_features["ixic"]],
        "E2": [*ticker_features["gspc"], *ticker_features["ixic"], *ticker_features["sox"]],
        "E3": [
            *ticker_features["gspc"],
            *ticker_features["ixic"],
            *ticker_features["sox"],
            *ticker_features["dji"],
            *ticker_features["rut"],
        ],
    }
    with gzip.open(sidecar_path, "rt", encoding="utf-8", newline="") as stream:
        sidecar_reader = csv.DictReader(stream)
        sidecar_by_date = {row["decision_date"]: row for row in sidecar_reader}
    if len(sidecar_by_date) != expected_sidecar_rows:
        raise ValueError("sidecar_duplicate_or_missing_decision_date")

    target = v8_manifest["primary_target"]["field"]
    summary = {
        name: {
            "rows": 0,
            "decision_dates": set(),
            "symbols": set(),
            "development_only_2025_rows": 0,
            "0050_rows": 0,
            "sample_id_sha256": hashlib.sha256(),
        }
        for name in groups
    }
    paired_summary = {
        name: {
            "rows": 0,
            "decision_dates": set(),
            "symbols": set(),
            "development_only_2025_rows": 0,
            "0050_rows": 0,
            "sample_id_sha256": hashlib.sha256(),
        }
        for name in groups
    }
    label_status_counts: Counter[str] = Counter()
    total_rows = 0
    mature_rows = 0
    missing_target_mature_rows = 0
    missing_label_available_at_mature_rows = 0
    label_availability_after_exit_0905_rows = 0
    seen_sample_ids: set[str] = set()
    expected_e0 = set(e0_features)

    with gzip.open(matrix_path, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {
            "sample_id",
            "decision_date",
            "decision_at",
            "symbol",
            "exit_date",
            "label_available_at",
            "label_status",
            target,
            *expected_e0,
        }
        if not required.issubset(set(reader.fieldnames or ())):
            raise ValueError(f"v8_matrix_missing_required_fields:{sorted(required - set(reader.fieldnames or ())) }")
        for row in reader:
            total_rows += 1
            if row["sample_id"] in seen_sample_ids:
                raise ValueError(f"duplicate_v8_sample_id:{row['sample_id']}")
            seen_sample_ids.add(row["sample_id"])
            decision_at = datetime.fromisoformat(row["decision_at"])
            if (
                decision_at.tzinfo is None
                or decision_at.utcoffset() != timedelta(hours=8)
                or decision_at.date().isoformat() != row["decision_date"]
                or (decision_at.hour, decision_at.minute, decision_at.second) != (15, 0, 0)
            ):
                raise ValueError(f"decision_clock_not_taipei_1500:{row['sample_id']}")
            label_status_counts[row["label_status"]] += 1
            if row["label_status"] != MATURITY_STATUS:
                continue
            mature_rows += 1
            if not row[target]:
                missing_target_mature_rows += 1
                continue
            if not row["label_available_at"]:
                missing_label_available_at_mature_rows += 1
                raise ValueError(f"mature_label_missing_availability:{row['sample_id']}")
            sidecar = sidecar_by_date.get(row["decision_date"])
            if sidecar is None:
                raise ValueError(f"decision_date_absent_from_sidecar:{row['decision_date']}")
            if any(not row[name] for name in e0_features):
                continue
            feature_complete_by_group = {
                "E0": True,
                "E1": all(sidecar.get(name, "") for name in groups["E1"]),
                "E2": all(sidecar.get(name, "") for name in groups["E2"]),
                "E3": all(sidecar.get(name, "") for name in groups["E3"]),
            }
            for name, complete in feature_complete_by_group.items():
                if not complete:
                    continue
                item = summary[name]
                item["rows"] += 1
                item["decision_dates"].add(row["decision_date"])
                item["symbols"].add(row["symbol"])
                item["sample_id_sha256"].update((row["sample_id"] + "\n").encode("utf-8"))
                if row["decision_date"].startswith("2025-"):
                    item["development_only_2025_rows"] += 1
                if row["symbol"] == "0050":
                    item["0050_rows"] += 1
            if feature_complete_by_group["E3"]:
                for name in groups:
                    item = paired_summary[name]
                    item["rows"] += 1
                    item["decision_dates"].add(row["decision_date"])
                    item["symbols"].add(row["symbol"])
                    item["sample_id_sha256"].update((row["sample_id"] + "\n").encode("utf-8"))
                    if row["decision_date"].startswith("2025-"):
                        item["development_only_2025_rows"] += 1
                    if row["symbol"] == "0050":
                        item["0050_rows"] += 1
            try:
                availability = datetime.fromisoformat(row["label_available_at"])
                exit_day = date.fromisoformat(row["exit_date"])
            except ValueError as exc:
                raise ValueError(f"invalid_label_maturity_timestamp:{row['sample_id']}") from exc
            if availability.tzinfo is None or availability.utcoffset() != timedelta(hours=8):
                raise ValueError(f"label_maturity_timezone_not_taipei:{row['sample_id']}")
            exit_cutoff = datetime.fromisoformat(f"{exit_day.isoformat()}T09:05:00+08:00")
            if availability > exit_cutoff:
                label_availability_after_exit_0905_rows += 1

    reported_mature = int(v8_manifest["primary_target"]["matured_rows_after_open_endpoint_recovery"])
    if total_rows != int(v8_manifest["artifacts"]["arena_liquid150_full_candidate_matrix.csv.gz"]["row_count"]):
        raise ValueError(f"matrix_row_count_mismatch:{total_rows}")
    if mature_rows != reported_mature:
        raise ValueError(f"mature_label_count_mismatch:{mature_rows}:{reported_mature}")
    finalized = {}
    paired_finalized = {}
    for name, item in summary.items():
        finalized[name] = {
            "mature_rows": item["rows"],
            "unique_decision_dates": len(item["decision_dates"]),
            "unique_symbols": len(item["symbols"]),
            "development_only_2025_rows": item["development_only_2025_rows"],
            "0050_rows": item["0050_rows"],
            "sample_id_sha256_in_matrix_order": item["sample_id_sha256"].hexdigest(),
        }
    for name, item in paired_summary.items():
        paired_finalized[name] = {
            "mature_rows": item["rows"],
            "unique_decision_dates": len(item["decision_dates"]),
            "unique_symbols": len(item["symbols"]),
            "development_only_2025_rows": item["development_only_2025_rows"],
            "0050_rows": item["0050_rows"],
            "sample_id_sha256_in_matrix_order": item["sample_id_sha256"].hexdigest(),
        }
    return {
        "v8_matrix_rows": total_rows,
        "v8_mature_label_rows": mature_rows,
        "target_field": target,
        "mature_label_status": MATURITY_STATUS,
        "mature_rows_with_missing_target": missing_target_mature_rows,
        "mature_rows_with_missing_label_available_at": missing_label_available_at_mature_rows,
        "mature_rows_with_label_available_after_exit_plus_0905_taipei": label_availability_after_exit_0905_rows,
        "label_status_counts": dict(label_status_counts),
        "group_specific_coverage": finalized,
        "paired_comparison_sample": paired_finalized,
        "common_sample": paired_finalized["E3"],
        "group_specific_rows_lost_to_e0_e3_intersection": {
            name: finalized[name]["mature_rows"] - paired_finalized[name]["mature_rows"]
            for name in groups
        },
        "sample_rule": "mature v8 primary target, all v8 E0 core features, and complete feature values required by the experiment group; E0-E3 paired comparison uses E3 intersection and its same sample_id set for every group",
    }


def write_readme(path: Path, manifest: dict, report: dict) -> None:
    text = f"""# Baldr 跨市場 Yahoo 指數特徵旁表 v1

這是由本機 Yahoo 指數快照衍生的回溯探索候選旁表，日期範圍為 {manifest['decision_date_range']['start']} 至 {manifest['decision_date_range']['end']}，共 {manifest['row_count']} 個台股決策日。E0-E3 的同樣本核對結果在 `common_sample_report.json`。

## 對齊與特徵

- 旁表以 `decision_date` 為鍵。每個台股決策日只選 `trade_date < decision_date` 的最近 Yahoo 列，不使用日期相同的美股列；`age_calendar_days` 保留曆日間隔，沒有在本資料整備階段套用最大 age 排除門檻。
- 報酬以該選取 session 的 Yahoo `close` 與此前 1、5、20 個美股列的 `close` 計算，公式為 `(close_t / close_t-k - 1) × 10,000`，以 `Decimal` 50 位精度計算，最後四捨六入五成雙至整數 bp。
- 20-session volatility 是選取 session 結尾最近 20 個 close-to-close 單日簡單報酬的母體標準差，乘 10,000 後同樣取整數 bp；需 21 個 close。此輸入用的是來源 `close`；`adj_close` 空白，調整狀態未核實。
- E0 是 v8 manifest 的十個 `core_price_volume_market_context` 欄位。E1 加 `^GSPC`／`^IXIC`，E2 再加 `^SOX`，E3 再加 `^DJI`／`^RUT`；每個指數使用 1、5、20 session 報酬及 20-session volatility。

## 時間與資格限制

- Yahoo `source_timestamp` 是交易日當地午夜標記，不是收盤或歷史可得時間；`source_first_visible_at` 與 `source_updated_at` 缺失，旁表的 `*_source_available_at`、`*_session_close_at` 因此留空。來源時區欄是既有映射，不是供應商回傳的歷史時鐘證據。
- 每列保留來源交易日、曆日 age、下載時間、來源列 hash，並標 `date_aligned_not_pit`。這不代表已證明歷史可得時間、官方交易日曆、修訂時點、來源雲端用途或授權，也不把旁表升為 PIT/as-of。
- 標籤沿用 v8 的 `{report['target_field']}`。後續切分必須保留每列原始 `label_available_at`；其中有 {report['mature_rows_with_label_available_after_exit_plus_0905_taipei']} 筆成熟標籤時間晚於 exit+09:05，不可將它正規化成較早時間。2025 固定為 development-only；未確認可用 holdout。
- 本旁表與 v8 母包分開保存，沒有訓練、雲端上傳或正式資料庫寫入。沒有新增／覆寫 v8 任何檔案。

## 檔案

- `yahoo_index_features_by_decision_date.csv.gz`：一列一個 `decision_date`，含五個指數的特徵與來源追溯欄。
- `common_sample_report.json`：各 E 組成熟列、共同鍵、年度限制及 v8 標籤狀態統計。
- `manifest.json`：輸入與輸出 hash、欄位、公式與資格狀態。
"""
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text)


def zip_package(directory: Path, member_names: list[str], archive_path: Path) -> None:
    with zipfile.ZipFile(archive_path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for member_name in member_names:
            payload = (directory / member_name).read_bytes()
            info = zipfile.ZipInfo(member_name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    with zipfile.ZipFile(archive_path, "r") as archive:
        damaged = archive.testzip()
        if damaged:
            raise ValueError(f"zip_crc_failure:{damaged}")
        for member_name in member_names:
            if sha256_bytes(archive.read(member_name)) != sha256_file(directory / member_name):
                raise ValueError(f"zip_member_readback_mismatch:{member_name}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the local exploratory E0-E3 Yahoo feature sidecar.")
    parser.add_argument("--yahoo-dir", type=Path, default=DEFAULT_YAHOO_DIR)
    parser.add_argument("--v8-dir", type=Path, default=DEFAULT_V8_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    yahoo_dir = args.yahoo_dir.resolve()
    v8_dir = args.v8_dir.resolve()
    output_dir = args.output_dir.resolve()
    staging_dir = output_dir.with_name(output_dir.name + ".staging")
    if output_dir.exists() or staging_dir.exists():
        raise FileExistsError(f"output_exists_refusing_overwrite:{output_dir if output_dir.exists() else staging_dir}")

    yahoo_manifest_path = yahoo_dir / "manifest.json"
    yahoo_hashes_path = yahoo_dir / "sha256.json"
    v8_manifest_path = v8_dir / "manifest.json"
    v8_receipt_path = v8_dir / "build_receipt.json"
    matrix_path = v8_dir / "arena_liquid150_full_candidate_matrix.csv.gz"
    v8_archive_path = v8_dir / "arena_liquid150_full_candidate_matrix_v8.zip"
    for path in (
        yahoo_manifest_path,
        yahoo_hashes_path,
        v8_manifest_path,
        v8_receipt_path,
        matrix_path,
        v8_archive_path,
    ):
        if not path.is_file():
            raise FileNotFoundError(path)

    yahoo_manifest = read_json(yahoo_manifest_path)
    yahoo_hash_manifest = read_json(yahoo_hashes_path)
    if sha256_file(yahoo_manifest_path) != EXPECTED_YAHOO_MANIFEST_SHA256:
        raise ValueError("yahoo_snapshot_manifest_hash_mismatch")
    if sha256_file(yahoo_hashes_path) != EXPECTED_YAHOO_HASH_MANIFEST_SHA256:
        raise ValueError("yahoo_snapshot_hash_manifest_mismatch")
    v8_manifest = read_json(v8_manifest_path)
    v8_receipt = read_json(v8_receipt_path)
    expected_matrix_hash = v8_manifest["artifacts"]["arena_liquid150_full_candidate_matrix.csv.gz"]["sha256"]
    actual_matrix_hash = sha256_file(matrix_path)
    if actual_matrix_hash != expected_matrix_hash or actual_matrix_hash != EXPECTED_V8_MATRIX_SHA256:
        raise ValueError("v8_matrix_hash_mismatch")
    if v8_manifest.get("schema_version") != "baldr.arena.liquid150_open_recovered_candidate.v8":
        raise ValueError("unexpected_v8_schema")
    if v8_receipt.get("status") != "passed_v8_candidate_package_validation":
        raise ValueError("v8_build_receipt_not_passed")
    if (
        sha256_file(v8_archive_path) != v8_receipt.get("package_sha256")
        or sha256_file(v8_archive_path) != EXPECTED_V8_ARCHIVE_SHA256
    ):
        raise ValueError("v8_archive_hash_mismatch")

    source_file_hashes: dict[str, dict[str, str | int]] = {}
    histories: dict[str, IndexHistory] = {}
    reference_dates: tuple[date, ...] | None = None
    for prefix, ticker in TICKERS.items():
        short_name = prefix.upper()
        csv_path = yahoo_dir / f"{short_name}.csv"
        expected = yahoo_hash_manifest.get(csv_path.name)
        if not isinstance(expected, dict) or sha256_file(csv_path) != expected.get("sha256"):
            raise ValueError(f"yahoo_csv_hash_mismatch:{csv_path.name}")
        if csv_path.stat().st_size != expected.get("bytes"):
            raise ValueError(f"yahoo_csv_size_mismatch:{csv_path.name}")
        source_file_hashes[csv_path.name] = {
            "sha256": expected["sha256"],
            "bytes": int(expected["bytes"]),
        }
        history = load_index_history(yahoo_dir, short_name, ticker)
        if reference_dates is None:
            reference_dates = history.dates
        elif history.dates != reference_dates:
            raise ValueError(f"yahoo_index_date_sets_differ:{ticker}")
        histories[prefix] = history

    decision_dates = collect_decision_dates(matrix_path)
    staging_dir.mkdir(parents=True, exist_ok=False)
    sidecar_path = staging_dir / "yahoo_index_features_by_decision_date.csv.gz"
    sidecar_metadata = build_sidecar(sidecar_path, decision_dates, histories)
    report = summarize_common_sample(matrix_path, v8_manifest, sidecar_path, len(decision_dates))
    report["decision_date_range"] = {
        "start": decision_dates[0].isoformat(),
        "end": decision_dates[-1].isoformat(),
    }
    report["yahoo_sidecar_date_rows"] = len(decision_dates)
    report["yahoo_age_calendar_days_by_ticker"] = sidecar_metadata["calendar_age_days_by_ticker"]
    report["yahoo_date_coverage_by_ticker"] = sidecar_metadata["date_coverage"]
    report["2025_policy"] = "development_only_permanently_not_holdout"
    report["holdout_status"] = "unavailable_not_confirmed_unused_and_custodied"
    report["0050_policy"] = "included_in_base_candidate; report exclusion sensitivity before training"
    report_path = staging_dir / "common_sample_report.json"
    write_json(report_path, report)

    package_members = [
        "yahoo_index_features_by_decision_date.csv.gz",
        "common_sample_report.json",
        "README.md",
        "manifest.json",
    ]
    source_hashes = {
        "yahoo_snapshot_manifest_sha256": sha256_file(yahoo_manifest_path),
        "yahoo_snapshot_hash_manifest_sha256": sha256_file(yahoo_hashes_path),
        "v8_manifest_sha256": sha256_file(v8_manifest_path),
        "v8_build_receipt_sha256": sha256_file(v8_receipt_path),
        "v8_full_matrix_sha256": actual_matrix_hash,
        "v8_archive_sha256": sha256_file(v8_archive_path),
        "v8_alignment_audit_sha256": sha256_file(
            ROOT / ".pytest-owned-temp/baldr-arena-data-completion-20261108-01/cross_market_v8_alignment_audit.json"
        ),
        "yahoo_csv_files": source_file_hashes,
    }
    sidecar_hash = sha256_file(sidecar_path)
    report_hash = sha256_file(report_path)
    manifest = {
        "schema_version": "baldr.arena.cross_market_yahoo_feature_sidecar.v1",
        "status": "complete_local_exploratory_candidate_not_pit",
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "row_count": len(decision_dates),
        "decision_date_range": report["decision_date_range"],
        "key": ["decision_date"],
        "source_data_hashes": source_hashes,
        "parent_taiwan_dataset": {
            "schema_version": v8_manifest["schema_version"],
            "archive": v8_archive_path.name,
            "archive_sha256": v8_receipt["package_sha256"],
            "full_matrix_member": "arena_liquid150_full_candidate_matrix.csv.gz",
            "full_matrix_sha256": actual_matrix_hash,
            "row_count": report["v8_matrix_rows"],
            "mature_target_rows": report["v8_mature_label_rows"],
            "target_field": report["target_field"],
            "mature_label_status": MATURITY_STATUS,
            "decision_field": "decision_at",
            "decision_clock": "15:00 Asia/Taipei; verified as exact local cutoff in the parent v8 audit",
            "label_maturity_field": "label_available_at; preserve original per-row value",
        },
        "asof_join": {
            "method": "latest Yahoo trade_date strictly earlier than Taiwan decision_date",
            "decision_date_is_taiwan_local_date": True,
            "same_calendar_date_us_row_used": False,
            "date_only_exploratory_assumption": True,
            "max_age_calendar_days_policy": "not applied to this data-preparation artifact; inspect age distribution and pre-register before experiment",
            "session_close_at": "unknown",
            "historical_available_at": "unknown",
            "source_timestamp_interpretation": "midnight marker for trade_date; not close or publication time",
            "source_timezone_basis": "source CSV contains a mapped timezone basis, not a vendor verified historical session clock",
            "pit_eligibility": "ineligible",
        },
        "feature_formulas": {
            "price_input": "Yahoo source close; adj_close is missing in the pinned snapshot and adjustment status is unverified",
            "return_1_session_bp": "round_half_even((close_t / close_t-1 - 1) * 10000)",
            "return_5_session_bp": "round_half_even((close_t / close_t-5 - 1) * 10000)",
            "return_20_session_bp": "round_half_even((close_t / close_t-20 - 1) * 10000)",
            "volatility_20_session_bp": "round_half_even(population_std(last_20 close-to-close simple returns) * 10000); requires 21 closes",
            "decimal_precision": 50,
            "rounding": "ROUND_HALF_EVEN to integer bp",
        },
        "feature_groups": {
            "E0": {
                "features": v8_manifest["feature_id_sets"]["core_price_volume_market_context"],
                "source": "v8 Taiwan matrix",
            },
            "E1": {"adds_tickers": ["^GSPC", "^IXIC"], "features_per_ticker": 4},
            "E2": {"adds_tickers": ["^SOX"], "features_per_ticker": 4},
            "E3": {"adds_tickers": ["^DJI", "^RUT"], "features_per_ticker": 4},
        },
        "artifact_hashes": {
            "yahoo_index_features_by_decision_date.csv.gz": sidecar_hash,
            "common_sample_report.json": report_hash,
        },
        "e0_e3_sample_report": {
            "file": "common_sample_report.json",
            "common_sample_rows": report["common_sample"]["mature_rows"],
            "e0_full_mature_rows": report["group_specific_coverage"]["E0"]["mature_rows"],
            "e0_e3_full_sample_ids_equal": all(
                report["group_specific_coverage"][name]["sample_id_sha256_in_matrix_order"]
                == report["group_specific_coverage"]["E0"]["sample_id_sha256_in_matrix_order"]
                for name in ("E0", "E1", "E2", "E3")
            ),
            "paired_comparison_ids_equal": all(
                report["paired_comparison_sample"][name]["sample_id_sha256_in_matrix_order"]
                == report["common_sample"]["sample_id_sha256_in_matrix_order"]
                for name in ("E0", "E1", "E2", "E3")
            ),
        },
        "qualification": {
            "purpose": "local historical research candidate only",
            "pit_qualified": False,
            "source_usage_rights_evidenced_in_repo": False,
            "cloud_usage_rights_evidenced_in_repo": False,
            "model_training_performed": False,
            "cloud_upload_performed": False,
            "formal_database_written": False,
            "source_revisions_reconstructed": False,
            "official_us_session_calendar_used": False,
            "max_age_policy_pre_registered": False,
            "2025_development_only": True,
            "holdout_status": "unavailable_not_confirmed_unused_and_custodied",
            "0050_exclusion_sensitivity_required": True,
        },
        "package_members": package_members,
    }
    manifest_path = staging_dir / "manifest.json"
    write_json(manifest_path, manifest)
    write_readme(staging_dir / "README.md", manifest, report)
    package_path = staging_dir / "arena_cross_market_yahoo_features_v1.zip"
    zip_package(staging_dir, package_members, package_path)

    receipt = {
        "status": "passed_cross_market_yahoo_sidecar_v1_build_and_readback",
        "output_directory": str(output_dir),
        "package": package_path.name,
        "package_sha256": sha256_file(package_path),
        "package_size_bytes": package_path.stat().st_size,
        "sidecar_sha256": sidecar_hash,
        "common_sample_report_sha256": report_hash,
        "manifest_sha256": sha256_file(manifest_path),
        "decision_date_rows": len(decision_dates),
        "mature_label_rows": report["v8_mature_label_rows"],
        "e0_e3_common_sample_rows": report["common_sample"]["mature_rows"],
        "e0_e3_full_sample_ids_equal": manifest["e0_e3_sample_report"]["e0_e3_full_sample_ids_equal"],
        "paired_comparison_ids_equal": manifest["e0_e3_sample_report"]["paired_comparison_ids_equal"],
        "output_file_hashes": {
            path.name: sha256_file(path)
            for path in (sidecar_path, report_path, manifest_path, staging_dir / "README.md", package_path)
        },
        "training_performed": False,
        "cloud_upload_performed": False,
        "formal_database_written": False,
        "v8_parent_modified": False,
    }
    write_json(staging_dir / "build_receipt.json", receipt)
    staging_dir.rename(output_dir)
    receipt["output_directory"] = str(output_dir)
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
