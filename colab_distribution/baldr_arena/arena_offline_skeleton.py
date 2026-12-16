"""離線機器學習競技場最小工程骨架與合成資料驗證模組（含檢查點與加速樹模型）。

【安全與邊界宣告】
1. 本模組僅供離線架構驗證、流程契約測試與合成資料（Synthetic Data）模擬展示。
2. 嚴禁在此連接正式資料庫、正式行情、真實檔案路徑或正式排程。
3. 所有輸入必須封裝於 `SyntheticArenaDatasetBundle`，通過合成命名空間（如 `SYN001`、
   `SYNTHETIC_TWSE`、`SYNTHETIC_TAIEX`）與 canonical SHA-256 manifest 雜湊驗證；
   單純宣告 `is_synthetic=True` 但夾帶真實股票代號（如 2330）或非合成命名空間者一律拒絕。
4. 【封緘防偽邊界重要說明】`synthetic_manifest_hash` 是由生成器在建立資料集時針對合成內容
   計算之 SHA-256 完整性雜湊（Integrity Seal）。此雜湊僅能證明本資料包自生成後「內部內容未遭
   篡改或局部修改」，絕不代表外部傳入之任何未知檔案被密碼學證明為「本質上是合成資料」。
   合成邊界由四重防線共同維護：(1) 封緘完整性校驗；(2) 強制合成命名空間（SYN000..SYN999）；
   (3) 拒絕真實標的格式；(4) 程式內資料與排程邊界隔離。
5. 示範工作流（`DemoLinearRegressionWorkflow`、`DemoThresholdCascadingWorkflow`、
   `DemoAcceleratedTreeWorkflow`）明確標記 `is_simplified_demo=True` 與
   `claims_c0_or_c1_equivalence=False`，僅展示時間序列 Purged OOF、逐日截面評估與
   硬體裝置診斷介面，不得冒稱正式 C0、C1 或 W1～W6。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge

try:
    from ml_module.purged_walk_forward import (
        MLTimeWindowRow,
        PurgedWalkForwardFold,
        PurgedWalkForwardSplitter,
    )
except ImportError:
    from .purged_walk_forward import (  # type: ignore[no-redef]
        MLTimeWindowRow,
        PurgedWalkForwardFold,
        PurgedWalkForwardSplitter,
    )


HORIZON_SESSIONS = 20
ENTRY_OFFSET_SESSIONS = 1
EXIT_OFFSET_SESSIONS = ENTRY_OFFSET_SESSIONS + HORIZON_SESSIONS  # T+1 至 T+21 共 20 個持有交易日
PRICE_BASIS = "official_corporate_action_reference_adjusted_open"
SYNTHETIC_MARKET = "SYNTHETIC_TWSE"
SYNTHETIC_BENCHMARK_ID = "SYNTHETIC_TAIEX"
SYNTHETIC_SOURCE_ID = "baldr.synthetic_arena_generator"
SYNTHETIC_SOURCE_VERSION = "synthetic-v1"
SCHEMA_VERSION = "baldr.arena_offline_skeleton.v2"

TAIPEI_TZ = timezone(timedelta(hours=8))
_SYNTHETIC_SYMBOL_RE = re.compile(r"\ASYN[0-9]{3}\Z")
_SYNTHETIC_SAMPLE_ID_RE = re.compile(r"\Asyn-SYN[0-9]{3}-\d{4}-\d{2}-\d{2}\Z")
_REAL_SYMBOL_PATTERN_RE = re.compile(r"\A[0-9]{4,6}\Z")
_SHA256_RE = re.compile(r"\Asha256:[0-9a-f]{64}\Z")


def parse_aware_timestamp(value: str, *, field_name: str = "timestamp") -> datetime:
    """解析並強制要求具備明確時區偏移（timezone-aware）之 ISO-8601 時間戳。"""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} invalid ISO-8601 timestamp: {value}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field_name} must include explicit timezone offset: {value}")
    return parsed


def _strict_iso_date(value: str, *, field_name: str = "date") -> date:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError(f"{field_name} must be YYYY-MM-DD: {value}")
    return parsed


@dataclass(frozen=True, slots=True)
class ArenaDecisionRecord:
    """決策日與決策時點輸入契約。"""

    sample_id: str
    symbol: str
    market: str
    decision_date: str
    decision_at: str
    source_id: str
    source_version: str
    is_synthetic: bool = True

    def __post_init__(self) -> None:
        if self.is_synthetic is not True:
            raise ValueError("Offline skeleton strictly accepts synthetic records only")
        if _REAL_SYMBOL_PATTERN_RE.fullmatch(self.symbol):
            raise ValueError(
                f"Real Taiwanese stock symbol format rejected in synthetic contract: {self.symbol}"
            )
        if not _SYNTHETIC_SYMBOL_RE.fullmatch(self.symbol):
            raise ValueError(
                f"symbol must use synthetic namespace SYN000..SYN999, got: {self.symbol}"
            )
        if self.market != SYNTHETIC_MARKET:
            raise ValueError(f"market must be {SYNTHETIC_MARKET}, got: {self.market}")
        if self.source_id != SYNTHETIC_SOURCE_ID or self.source_version != SYNTHETIC_SOURCE_VERSION:
            raise ValueError("source_id/source_version must match synthetic generator provenance")
        dec_date = _strict_iso_date(self.decision_date, field_name="decision_date")
        if not _SYNTHETIC_SAMPLE_ID_RE.fullmatch(self.sample_id):
            raise ValueError(f"sample_id must match syn-SYNxxx-YYYY-MM-DD, got: {self.sample_id}")
        expected_sample_id = f"syn-{self.symbol}-{self.decision_date}"
        if self.sample_id != expected_sample_id:
            raise ValueError(
                f"sample_id ({self.sample_id}) does not match symbol/date ({expected_sample_id})"
            )
        dec_dt = parse_aware_timestamp(self.decision_at, field_name="decision_at")
        if dec_dt.astimezone(TAIPEI_TZ).date() != dec_date:
            raise ValueError(
                f"decision_at ({self.decision_at}) Taipei date does not match decision_date ({self.decision_date})"
            )


@dataclass(frozen=True, slots=True)
class ArenaFeatureRecord:
    """特徵輸入契約（嚴格區分真零 0 bp 與 missing / degraded 空值）。"""

    sample_id: str
    feature_name: str
    feature_value_bp: Optional[int]
    available_at: str
    quality_status: str  # "observed" | "degraded" | "missing"
    source_id: str
    source_version: str
    is_synthetic: bool = True

    def __post_init__(self) -> None:
        if self.is_synthetic is not True:
            raise ValueError("Offline skeleton strictly accepts synthetic records only")
        if not _SYNTHETIC_SAMPLE_ID_RE.fullmatch(self.sample_id):
            raise ValueError(f"Invalid synthetic sample_id: {self.sample_id}")
        if not isinstance(self.feature_name, str) or not self.feature_name.strip():
            raise ValueError("feature_name is required")
        if self.quality_status not in {"observed", "degraded", "missing"}:
            raise ValueError(f"Invalid quality_status: {self.quality_status}")
        if self.source_id != SYNTHETIC_SOURCE_ID or self.source_version != SYNTHETIC_SOURCE_VERSION:
            raise ValueError("Feature source_id/source_version must match synthetic provenance")
        parse_aware_timestamp(self.available_at, field_name="available_at")

        if self.quality_status == "observed":
            if type(self.feature_value_bp) is not int:
                raise ValueError(
                    f"observed feature must provide exact int feature_value_bp, got: {self.feature_value_bp!r}"
                )
        else:
            if self.feature_value_bp is not None:
                raise ValueError(
                    f"{self.quality_status} feature must have feature_value_bp=None "
                    f"(do not conflate missing/degraded with numeric 0), got: {self.feature_value_bp!r}"
                )


@dataclass(frozen=True, slots=True)
class ArenaOutcomeLabel:
    """統一驗收標籤契約（T+1 開盤至 T+21 開盤之 20 交易日超額報酬）。"""

    sample_id: str
    horizon_sessions: int
    entry_date: str
    label_end_date: str
    label_available_at: str
    forward_excess_return_bp: int
    price_basis: str
    benchmark_id: str
    is_synthetic: bool = True

    def __post_init__(self) -> None:
        if self.is_synthetic is not True:
            raise ValueError("Offline skeleton strictly accepts synthetic records only")
        if not _SYNTHETIC_SAMPLE_ID_RE.fullmatch(self.sample_id):
            raise ValueError(f"Invalid synthetic sample_id: {self.sample_id}")
        if type(self.horizon_sessions) is not int or self.horizon_sessions != HORIZON_SESSIONS:
            raise ValueError(f"horizon_sessions must be {HORIZON_SESSIONS}")
        if type(self.forward_excess_return_bp) is not int:
            raise ValueError("forward_excess_return_bp must be an int")
        entry_d = _strict_iso_date(self.entry_date, field_name="entry_date")
        end_d = _strict_iso_date(self.label_end_date, field_name="label_end_date")
        if end_d <= entry_d:
            raise ValueError("label_end_date must be strictly after entry_date")
        avail_dt = parse_aware_timestamp(self.label_available_at, field_name="label_available_at")
        if avail_dt.astimezone(TAIPEI_TZ).date() < end_d:
            raise ValueError(
                f"label_available_at ({self.label_available_at}) cannot precede label_end_date ({self.label_end_date})"
            )
        if self.price_basis != PRICE_BASIS:
            raise ValueError(f"price_basis must be {PRICE_BASIS}")
        if self.benchmark_id != SYNTHETIC_BENCHMARK_ID:
            raise ValueError(f"benchmark_id must be {SYNTHETIC_BENCHMARK_ID}")


def _compute_synthetic_manifest_hash(
    *,
    generator_seed: int,
    session_calendar: Sequence[str],
    decisions: Sequence[ArenaDecisionRecord],
    features: Sequence[ArenaFeatureRecord],
    labels: Sequence[ArenaOutcomeLabel],
    time_rows: Sequence[MLTimeWindowRow],
) -> str:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "generator_seed": generator_seed,
        "session_calendar": list(session_calendar),
        "decisions": [asdict(d) for d in decisions],
        "features": [asdict(f) for f in features],
        "labels": [asdict(l) for l in labels],
        "time_rows": [asdict(t) for t in time_rows],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True, slots=True)
class SyntheticArenaDatasetBundle:
    """不可變合成資料集封裝與完整性邊界。"""

    generator_seed: int
    session_calendar: Tuple[str, ...]
    decisions: Tuple[ArenaDecisionRecord, ...]
    features: Tuple[ArenaFeatureRecord, ...]
    labels: Tuple[ArenaOutcomeLabel, ...]
    time_rows: Tuple[MLTimeWindowRow, ...]
    synthetic_manifest_hash: str
    schema_version: str = SCHEMA_VERSION
    is_synthetic: bool = True
    research_only: bool = True

    def __post_init__(self) -> None:
        if self.is_synthetic is not True or self.research_only is not True:
            raise ValueError("SyntheticArenaDatasetBundle must remain synthetic and research_only")
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(f"Unsupported schema_version: {self.schema_version}")
        if type(self.generator_seed) is not int:
            raise ValueError("generator_seed must be an int")
        if not _SHA256_RE.fullmatch(self.synthetic_manifest_hash):
            raise ValueError("synthetic_manifest_hash must be sha256:<64 hex chars>")


def validate_causal_contract(
    decisions: Sequence[ArenaDecisionRecord],
    features: Sequence[ArenaFeatureRecord],
) -> None:
    """以完整時間與時區檢查決策時點，並驗證同日所有標的具備一致之市場決策截止時間。"""
    if not decisions:
        raise ValueError("decisions cannot be empty")
    if not features:
        raise ValueError("features cannot be empty")

    decision_map: Dict[str, Tuple[ArenaDecisionRecord, datetime]] = {}
    by_date: Dict[str, List[ArenaDecisionRecord]] = {}
    for dec in decisions:
        if dec.sample_id in decision_map:
            raise ValueError(f"Duplicate sample_id in decisions: {dec.sample_id}")
        dec_dt = parse_aware_timestamp(dec.decision_at, field_name="decision_at")
        decision_map[dec.sample_id] = (dec, dec_dt)
        by_date.setdefault(dec.decision_date, []).append(dec)

    # 檢驗同日決策時點一致性（防範同日不同標的決策時點不一致引發跨截面洩漏）
    market_cutoffs: Dict[str, datetime] = {}
    for d_date, date_decs in by_date.items():
        distinct_times = {d.decision_at for d in date_decs}
        if len(distinct_times) > 1:
            raise ValueError(
                f"Cross-sectional decision_at divergence on {d_date}: all symbols on the same date "
                f"must share identical market_decision_cutoff_at to prevent cross-sectional leakage. "
                f"Found distinct times: {sorted(distinct_times)}"
            )
        market_cutoffs[d_date] = parse_aware_timestamp(date_decs[0].decision_at, field_name="decision_at")

    seen_pairs: set[Tuple[str, str]] = set()
    for feat in features:
        pair = (feat.sample_id, feat.feature_name)
        if pair in seen_pairs:
            raise ValueError(f"Duplicate feature record for {pair}")
        seen_pairs.add(pair)

        dec_entry = decision_map.get(feat.sample_id)
        if dec_entry is None:
            raise ValueError(f"Feature references unknown sample_id: {feat.sample_id}")
        dec, dec_dt = dec_entry
        feat_dt = parse_aware_timestamp(feat.available_at, field_name="available_at")
        market_cutoff = market_cutoffs[dec.decision_date]

        # 檢驗特徵既不可晚於該標的之 decision_at，亦不可晚於當日統一市場截止時點
        if feat_dt > dec_dt or feat_dt > market_cutoff:
            raise ValueError(
                f"Look-ahead violation detected: feature '{feat.feature_name}' "
                f"available_at ({feat.available_at}) > market_decision_cutoff ({dec.decision_at}) "
                f"for sample {feat.sample_id}"
            )


def validate_synthetic_bundle(bundle: SyntheticArenaDatasetBundle) -> None:
    """驗證合成資料包之雜湊完整性、時序因果、以及 T+1 至 T+21 標籤與切分器日期一致性。"""
    if not isinstance(bundle, SyntheticArenaDatasetBundle):
        raise ValueError("Input must be a SyntheticArenaDatasetBundle")

    expected_hash = _compute_synthetic_manifest_hash(
        generator_seed=bundle.generator_seed,
        session_calendar=bundle.session_calendar,
        decisions=bundle.decisions,
        features=bundle.features,
        labels=bundle.labels,
        time_rows=bundle.time_rows,
    )
    if bundle.synthetic_manifest_hash != expected_hash:
        raise ValueError(
            "synthetic_manifest_hash mismatch: bundle contents were modified outside generator"
        )

    calendar_dates = [_strict_iso_date(d, field_name="session_calendar") for d in bundle.session_calendar]
    if any(calendar_dates[i] >= calendar_dates[i + 1] for i in range(len(calendar_dates) - 1)):
        raise ValueError("session_calendar must be strictly increasing")
    calendar_index = {d: idx for idx, d in enumerate(bundle.session_calendar)}

    validate_causal_contract(bundle.decisions, bundle.features)

    if not (len(bundle.decisions) == len(bundle.labels) == len(bundle.time_rows)):
        raise ValueError("decisions, labels, and time_rows must have identical length")

    decision_by_id = {d.sample_id: d for d in bundle.decisions}
    label_by_id = {l.sample_id: l for l in bundle.labels}
    time_by_id = {t.row_id: t for t in bundle.time_rows}

    if set(decision_by_id) != set(label_by_id) or set(decision_by_id) != set(time_by_id):
        raise ValueError("sample_id / row_id sets across decisions, labels, and time_rows must match")

    for sample_id, dec in decision_by_id.items():
        lbl = label_by_id[sample_id]
        t_row = time_by_id[sample_id]

        if dec.decision_date not in calendar_index:
            raise ValueError(f"decision_date {dec.decision_date} not in session_calendar")
        t_idx = calendar_index[dec.decision_date]

        expected_entry_idx = t_idx + ENTRY_OFFSET_SESSIONS
        expected_exit_idx = t_idx + EXIT_OFFSET_SESSIONS
        if expected_exit_idx >= len(bundle.session_calendar):
            raise ValueError(
                f"Decision {sample_id} on {dec.decision_date} does not have T+21 session in session_calendar"
            )

        expected_entry_date = bundle.session_calendar[expected_entry_idx]
        expected_end_date = bundle.session_calendar[expected_exit_idx]

        if lbl.entry_date != expected_entry_date:
            raise ValueError(
                f"Label entry_date mismatch for {sample_id}: expected T+1 ({expected_entry_date}), got {lbl.entry_date}"
            )
        if lbl.label_end_date != expected_end_date:
            raise ValueError(
                f"Label maturity date mismatch for {sample_id}: expected T+21 ({expected_end_date}), got {lbl.label_end_date}"
            )
        if t_row.decision_date != dec.decision_date:
            raise ValueError(
                f"MLTimeWindowRow decision_date ({t_row.decision_date}) != decision.decision_date ({dec.decision_date})"
            )
        if t_row.label_end_date != lbl.label_end_date:
            raise ValueError(
                f"MLTimeWindowRow label_end_date ({t_row.label_end_date}) != label.label_end_date ({lbl.label_end_date})"
            )

        dec_dt = parse_aware_timestamp(dec.decision_at, field_name="decision_at")
        lbl_avail_dt = parse_aware_timestamp(lbl.label_available_at, field_name="label_available_at")
        if lbl_avail_dt <= dec_dt:
            raise ValueError("label_available_at must be strictly after decision_at")


def serialize_bundle_to_json(bundle: SyntheticArenaDatasetBundle) -> str:
    """將合成資料集序列化為標準 JSON 字串。"""
    payload = {
        "schema_version": bundle.schema_version,
        "is_synthetic": bundle.is_synthetic,
        "research_only": bundle.research_only,
        "generator_seed": bundle.generator_seed,
        "session_calendar": list(bundle.session_calendar),
        "decisions": [asdict(d) for d in bundle.decisions],
        "features": [asdict(f) for f in bundle.features],
        "labels": [asdict(l) for l in bundle.labels],
        "time_rows": [asdict(t) for t in bundle.time_rows],
        "synthetic_manifest_hash": bundle.synthetic_manifest_hash,
    }
    return json.dumps(payload, indent=2)


def deserialize_bundle_from_json(json_str: str) -> SyntheticArenaDatasetBundle:
    """從 JSON 字串反序列化並立即執行完整性與因果合規驗證。"""
    data = json.loads(json_str)
    decisions = tuple(ArenaDecisionRecord(**d) for d in data["decisions"])
    features = tuple(ArenaFeatureRecord(**f) for f in data["features"])
    labels = tuple(ArenaOutcomeLabel(**l) for l in data["labels"])
    time_rows = tuple(MLTimeWindowRow(**t) for t in data["time_rows"])
    bundle = SyntheticArenaDatasetBundle(
        generator_seed=data["generator_seed"],
        session_calendar=tuple(data["session_calendar"]),
        decisions=decisions,
        features=features,
        labels=labels,
        time_rows=time_rows,
        synthetic_manifest_hash=data["synthetic_manifest_hash"],
        schema_version=data.get("schema_version", SCHEMA_VERSION),
        is_synthetic=data.get("is_synthetic", True),
        research_only=data.get("research_only", True),
    )
    validate_synthetic_bundle(bundle)
    return bundle


def generate_synthetic_arena_dataset(
    *,
    symbols: Sequence[str] = ("SYN001", "SYN002", "SYN003", "SYN004", "SYN005"),
    start_date: str = "2024-01-02",
    trading_day_count: int = 120,
    seed: int = 42,
    include_missing_and_zeros: bool = True,
) -> SyntheticArenaDatasetBundle:
    """生成完全由亂數構造且具備雜湊封緘之合成資料集。"""
    if len(symbols) < 2:
        raise ValueError("At least 2 synthetic symbols are required for cross-sectional evaluation")
    for sym in symbols:
        if not _SYNTHETIC_SYMBOL_RE.fullmatch(sym):
            raise ValueError(f"All symbols must match SYN000..SYN999, got: {sym}")

    rng = np.random.default_rng(seed)

    current = _strict_iso_date(start_date, field_name="start_date")
    trading_dates: List[str] = []
    while len(trading_dates) < trading_day_count:
        if current.weekday() < 5:
            trading_dates.append(current.isoformat())
        current += timedelta(days=1)

    if len(trading_dates) <= EXIT_OFFSET_SESSIONS:
        raise ValueError(
            f"trading_day_count ({trading_day_count}) must exceed EXIT_OFFSET_SESSIONS ({EXIT_OFFSET_SESSIONS})"
        )

    decisions: List[ArenaDecisionRecord] = []
    features: List[ArenaFeatureRecord] = []
    labels: List[ArenaOutcomeLabel] = []
    time_rows: List[MLTimeWindowRow] = []

    feature_names = ("momentum_20d_bp", "volatility_20d_bp", "ma60_bias_bp")
    valid_decision_days = len(trading_dates) - EXIT_OFFSET_SESSIONS

    for t_idx in range(valid_decision_days):
        d_date = trading_dates[t_idx]
        entry_date = trading_dates[t_idx + ENTRY_OFFSET_SESSIONS]  # T+1
        end_date = trading_dates[t_idx + EXIT_OFFSET_SESSIONS]      # T+21
        d_at = f"{d_date}T15:00:00+08:00"
        feat_avail = f"{d_date}T14:30:00+08:00"
        lbl_avail = f"{end_date}T09:05:00+08:00"

        for s_idx, sym in enumerate(symbols):
            sample_id = f"syn-{sym}-{d_date}"

            decisions.append(
                ArenaDecisionRecord(
                    sample_id=sample_id,
                    symbol=sym,
                    market=SYNTHETIC_MARKET,
                    decision_date=d_date,
                    decision_at=d_at,
                    source_id=SYNTHETIC_SOURCE_ID,
                    source_version=SYNTHETIC_SOURCE_VERSION,
                    is_synthetic=True,
                )
            )

            observed_momentum_bp = 0
            missing_penalty_bp = 0
            for f_idx, feat_name in enumerate(feature_names):
                if include_missing_and_zeros and (t_idx + s_idx + f_idx) % 19 == 0:
                    q_status = "missing"
                    val_bp: Optional[int] = None
                    missing_penalty_bp -= 80
                elif include_missing_and_zeros and (t_idx + s_idx + f_idx) % 23 == 0:
                    q_status = "degraded"
                    val_bp = None
                    missing_penalty_bp -= 50
                elif include_missing_and_zeros and (t_idx + s_idx + f_idx) % 13 == 0:
                    q_status = "observed"
                    val_bp = 0  # 真零 0 bp
                else:
                    q_status = "observed"
                    val_bp = int(rng.normal(loc=50.0, scale=300.0))
                    if val_bp == 0:
                        val_bp = 15

                if feat_name == "momentum_20d_bp" and val_bp is not None:
                    observed_momentum_bp = val_bp

                features.append(
                    ArenaFeatureRecord(
                        sample_id=sample_id,
                        feature_name=feat_name,
                        feature_value_bp=val_bp,
                        available_at=feat_avail,
                        quality_status=q_status,
                        source_id=SYNTHETIC_SOURCE_ID,
                        source_version=SYNTHETIC_SOURCE_VERSION,
                        is_synthetic=True,
                    )
                )

            true_excess_bp = int(
                0.20 * observed_momentum_bp + missing_penalty_bp + rng.normal(loc=0.0, scale=250.0)
            )

            labels.append(
                ArenaOutcomeLabel(
                    sample_id=sample_id,
                    horizon_sessions=HORIZON_SESSIONS,
                    entry_date=entry_date,
                    label_end_date=end_date,
                    label_available_at=lbl_avail,
                    forward_excess_return_bp=true_excess_bp,
                    price_basis=PRICE_BASIS,
                    benchmark_id=SYNTHETIC_BENCHMARK_ID,
                    is_synthetic=True,
                )
            )

            time_rows.append(
                MLTimeWindowRow(
                    row_id=sample_id,
                    decision_date=d_date,
                    label_end_date=end_date,
                )
            )

    calendar_tuple = tuple(trading_dates)
    dec_tuple = tuple(decisions)
    feat_tuple = tuple(features)
    lbl_tuple = tuple(labels)
    time_tuple = tuple(time_rows)

    manifest_hash = _compute_synthetic_manifest_hash(
        generator_seed=seed,
        session_calendar=calendar_tuple,
        decisions=dec_tuple,
        features=feat_tuple,
        labels=lbl_tuple,
        time_rows=time_tuple,
    )

    return SyntheticArenaDatasetBundle(
        generator_seed=seed,
        session_calendar=calendar_tuple,
        decisions=dec_tuple,
        features=feat_tuple,
        labels=lbl_tuple,
        time_rows=time_tuple,
        synthetic_manifest_hash=manifest_hash,
    )


def build_feature_matrix_with_masks(
    *,
    features: Sequence[ArenaFeatureRecord],
    train_sample_ids: Sequence[str],
    eval_sample_ids: Sequence[str],
    feature_names: Sequence[str],
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, float]]:
    """將特徵轉換為設計矩陣，嚴格分離真零（0 bp）與缺值／降級遮罩。"""
    target_ids = set(train_sample_ids) | set(eval_sample_ids)
    record_map: Dict[Tuple[str, str], ArenaFeatureRecord] = {}
    for rec in features:
        if rec.sample_id in target_ids:
            record_map[(rec.sample_id, rec.feature_name)] = rec

    train_means: Dict[str, float] = {}
    for fname in feature_names:
        observed_vals: List[float] = []
        for sid in train_sample_ids:
            found_rec = record_map.get((sid, fname))
            if (
                found_rec is not None
                and found_rec.quality_status == "observed"
                and found_rec.feature_value_bp is not None
            ):
                observed_vals.append(float(found_rec.feature_value_bp))
        if not observed_vals:
            raise ValueError(f"Feature '{fname}' has zero observed values in training fold")
        train_means[fname] = float(np.mean(observed_vals))

    def _encode_rows(sample_ids: Sequence[str]) -> pd.DataFrame:
        rows: List[Dict[str, float]] = []
        for sid in sample_ids:
            row_dict: Dict[str, float] = {}
            for fname in feature_names:
                found_rec = record_map.get((sid, fname))
                if found_rec is None or found_rec.quality_status == "missing":
                    row_dict[f"{fname}__observed_or_imputed"] = train_means[fname]
                    row_dict[f"{fname}__is_missing"] = 1.0
                    row_dict[f"{fname}__is_degraded"] = 0.0
                elif found_rec.quality_status == "degraded":
                    row_dict[f"{fname}__observed_or_imputed"] = train_means[fname]
                    row_dict[f"{fname}__is_missing"] = 0.0
                    row_dict[f"{fname}__is_degraded"] = 1.0
                else:
                    assert found_rec.feature_value_bp is not None
                    row_dict[f"{fname}__observed_or_imputed"] = float(found_rec.feature_value_bp)
                    row_dict[f"{fname}__is_missing"] = 0.0
                    row_dict[f"{fname}__is_degraded"] = 0.0
            rows.append(row_dict)
        return pd.DataFrame(rows, index=list(sample_ids))

    return _encode_rows(train_sample_ids), _encode_rows(eval_sample_ids), train_means


class DemoLinearRegressionWorkflow:
    """簡化示範工作流 1：單階段線性 Ridge（非正式 C0/C1 基線）。"""

    is_simplified_demo: bool = True
    claims_c0_or_c1_equivalence: bool = False

    def __init__(self, alpha: float = 1.0) -> None:
        self.workflow_id = "Demo_W1_Linear_Ridge"
        self.alpha = alpha

    def fit_and_predict_fold(
        self,
        *,
        features: Sequence[ArenaFeatureRecord],
        feature_names: Sequence[str],
        labels_by_id: Mapping[str, ArenaOutcomeLabel],
        decisions_by_id: Mapping[str, ArenaDecisionRecord],
        train_rows: Sequence[MLTimeWindowRow],
        test_rows: Sequence[MLTimeWindowRow],
    ) -> Tuple[pd.Series, Dict[str, Any]]:
        from .legacy_fit_guard import reject_unregistered_legacy_fit
        reject_unregistered_legacy_fit()
        train_ids = [r.row_id for r in train_rows]
        test_ids = [r.row_id for r in test_rows]

        X_train, X_test, _ = build_feature_matrix_with_masks(
            features=features,
            train_sample_ids=train_ids,
            eval_sample_ids=test_ids,
            feature_names=feature_names,
        )
        y_train = pd.Series(
            [labels_by_id[sid].forward_excess_return_bp for sid in train_ids],
            index=train_ids,
            dtype=float,
        )

        model = Ridge(alpha=self.alpha)
        t_start = time.perf_counter()
        model.fit(X_train, y_train)
        fit_seconds = time.perf_counter() - t_start

        preds_map: Dict[str, int] = {}
        test_by_date: Dict[str, List[str]] = {}
        for sid in test_ids:
            d_date = decisions_by_id[sid].decision_date
            test_by_date.setdefault(d_date, []).append(sid)

        for d_date in sorted(test_by_date):
            day_ids = test_by_date[d_date]
            raw_preds = model.predict(X_test.loc[day_ids])
            for sid, val in zip(day_ids, raw_preds):
                preds_map[sid] = int(round(float(val)))

        diagnostics = {
            "is_simplified_demo": True,
            "claims_c0_or_c1_equivalence": False,
            "backend": "sklearn_ridge",
            "device_used": "cpu",
            "fit_seconds": round(fit_seconds, 4),
            "oof_mode": "single_stage_not_applicable",
        }
        return pd.Series([preds_map[sid] for sid in test_ids], index=test_ids, dtype=int), diagnostics


class DemoThresholdCascadingWorkflow:
    """簡化示範工作流 2：二階段截面閾值分流（使用時間順序 Purged OOF）。"""

    is_simplified_demo: bool = True
    claims_c0_or_c1_equivalence: bool = False

    def __init__(
        self,
        *,
        stage1_alpha: float = 10.0,
        stage2_alpha: float = 0.5,
        inner_minimum_train_dates: int = EXIT_OFFSET_SESSIONS + 5,
        inner_val_date_count: int = 4,
        inner_purge_trading_days: int = EXIT_OFFSET_SESSIONS,
        inner_embargo_trading_days: int = 1,
    ) -> None:
        self.workflow_id = "Demo_W2_Threshold_Cascading"
        self.stage1_alpha = stage1_alpha
        self.stage2_alpha = stage2_alpha
        self.inner_minimum_train_dates = inner_minimum_train_dates
        self.inner_val_date_count = inner_val_date_count
        self.inner_purge_trading_days = inner_purge_trading_days
        self.inner_embargo_trading_days = inner_embargo_trading_days

    def fit_and_predict_fold(
        self,
        *,
        features: Sequence[ArenaFeatureRecord],
        feature_names: Sequence[str],
        labels_by_id: Mapping[str, ArenaOutcomeLabel],
        decisions_by_id: Mapping[str, ArenaDecisionRecord],
        train_rows: Sequence[MLTimeWindowRow],
        test_rows: Sequence[MLTimeWindowRow],
    ) -> Tuple[pd.Series, Dict[str, Any]]:
        from .legacy_fit_guard import reject_unregistered_legacy_fit
        reject_unregistered_legacy_fit()
        inner_splitter = PurgedWalkForwardSplitter(
            minimum_train_dates=self.inner_minimum_train_dates,
            test_date_count=self.inner_val_date_count,
            purge_trading_days=self.inner_purge_trading_days,
            embargo_trading_days=self.inner_embargo_trading_days,
        )
        inner_folds = inner_splitter.split(train_rows)
        if not inner_folds:
            raise ValueError(
                "Insufficient training dates to generate time-ordered purged inner OOF folds "
                "for multi-stage workflow; refusing in-sample fallback"
            )

        oof_high_sample_ids: List[str] = []
        oof_stage1_scores: Dict[str, float] = {}

        t_start = time.perf_counter()
        for in_fold in inner_folds:
            in_train_ids = [r.row_id for r in in_fold.train_rows]
            in_val_ids = [r.row_id for r in in_fold.test_rows]

            # 確保內部折訓練標籤在內部驗證決策時點已實際可得
            min_inner_val_dt = min(
                parse_aware_timestamp(decisions_by_id[r.row_id].decision_at)
                for r in in_fold.test_rows
                if decisions_by_id[r.row_id].decision_date == in_fold.test_start
            )

            for r in in_fold.train_rows:
                lbl = labels_by_id[r.row_id]
                if r.label_end_date >= in_fold.test_start:
                    raise ValueError("Inner OOF fold leaked future label into stage 1 training")
                if parse_aware_timestamp(lbl.label_available_at) > min_inner_val_dt:
                    raise ValueError(
                        f"Inner OOF fold leaked label_available_at ({lbl.label_available_at}) > "
                        f"inner validation decision_at ({min_inner_val_dt.isoformat()})"
                    )

            X_in_tr, X_in_val, _ = build_feature_matrix_with_masks(
                features=features,
                train_sample_ids=in_train_ids,
                eval_sample_ids=in_val_ids,
                feature_names=feature_names,
            )
            y_in_tr = pd.Series(
                [labels_by_id[sid].forward_excess_return_bp for sid in in_train_ids],
                index=in_train_ids,
                dtype=float,
            )

            s1_inner = Ridge(alpha=self.stage1_alpha)
            s1_inner.fit(X_in_tr, y_in_tr)

            val_by_date: Dict[str, List[str]] = {}
            for sid in in_val_ids:
                val_by_date.setdefault(decisions_by_id[sid].decision_date, []).append(sid)

            for d_date in sorted(val_by_date):
                day_ids = val_by_date[d_date]
                day_scores = s1_inner.predict(X_in_val.loc[day_ids])
                day_median = float(np.median(day_scores))
                for sid, sc in zip(day_ids, day_scores):
                    oof_stage1_scores[sid] = float(sc)
                    if float(sc) >= day_median:
                        oof_high_sample_ids.append(sid)

        if len(oof_high_sample_ids) < 2:
            raise ValueError("Insufficient inner OOF high-group samples to fit Stage 2")

        outer_train_ids = [r.row_id for r in train_rows]
        outer_test_ids = [r.row_id for r in test_rows]
        X_outer_train, X_outer_test, _ = build_feature_matrix_with_masks(
            features=features,
            train_sample_ids=outer_train_ids,
            eval_sample_ids=outer_test_ids,
            feature_names=feature_names,
        )
        y_outer_train = pd.Series(
            [labels_by_id[sid].forward_excess_return_bp for sid in outer_train_ids],
            index=outer_train_ids,
            dtype=float,
        )

        stage1_outer = Ridge(alpha=self.stage1_alpha)
        stage1_outer.fit(X_outer_train, y_outer_train)

        X_s2_train = X_outer_train.loc[oof_high_sample_ids].copy()
        X_s2_train["stage1_oof_score_bp"] = [oof_stage1_scores[sid] for sid in oof_high_sample_ids]
        y_s2_train = y_outer_train.loc[oof_high_sample_ids]

        stage2_model = Ridge(alpha=self.stage2_alpha)
        stage2_model.fit(X_s2_train, y_s2_train)
        fit_seconds = time.perf_counter() - t_start

        preds_map: Dict[str, int] = {}
        test_by_date: Dict[str, List[str]] = {}
        for sid in outer_test_ids:
            test_by_date.setdefault(decisions_by_id[sid].decision_date, []).append(sid)

        for d_date in sorted(test_by_date):
            day_ids = test_by_date[d_date]
            X_day = X_outer_test.loc[day_ids]
            s1_day_scores = stage1_outer.predict(X_day)
            day_threshold = float(np.median(s1_day_scores))

            for sid, s1_val in zip(day_ids, s1_day_scores):
                if float(s1_val) >= day_threshold:
                    X_single = X_day.loc[[sid]].copy()
                    X_single["stage1_oof_score_bp"] = float(s1_val)
                    pred_val = stage2_model.predict(X_single)[0]
                    preds_map[sid] = int(round(float(pred_val)))
                else:
                    preds_map[sid] = 0

        diagnostics = {
            "is_simplified_demo": True,
            "claims_c0_or_c1_equivalence": False,
            "backend": "sklearn_ridge_cascade",
            "device_used": "cpu",
            "fit_seconds": round(fit_seconds, 4),
            "oof_mode": "purged_expanding_time_series_oof",
            "inner_oof_fold_count": len(inner_folds),
            "inner_oof_high_sample_count": len(oof_high_sample_ids),
        }
        return (
            pd.Series([preds_map[sid] for sid in outer_test_ids], index=outer_test_ids, dtype=int),
            diagnostics,
        )


class DemoAcceleratedTreeWorkflow:
    """示範支援 GPU / CPU 之加速樹模型工作流（XGBoost / HistGBDT）。

    - 在具備 CUDA 之環境（如 Colab Pro GPU），使用 `tree_method="hist", device="cuda"`。
    - 在純 CPU 環境，使用 `tree_method="hist", device="cpu"`。
    - 若環境未安裝 `xgboost`，安全回退至 scikit-learn `HistGradientBoostingRegressor`。
    - 嚴格記錄使用的裝置（`device_used`）、耗時與模型規格。
    """

    is_simplified_demo: bool = True
    claims_c0_or_c1_equivalence: bool = False

    def __init__(self, *, requested_device: str = "auto", n_estimators: int = 50, max_depth: int = 4) -> None:
        self.workflow_id = "Demo_W3_Accelerated_Tree"
        self.requested_device = requested_device
        self.n_estimators = n_estimators
        self.max_depth = max_depth

    def fit_and_predict_fold(
        self,
        *,
        features: Sequence[ArenaFeatureRecord],
        feature_names: Sequence[str],
        labels_by_id: Mapping[str, ArenaOutcomeLabel],
        decisions_by_id: Mapping[str, ArenaDecisionRecord],
        train_rows: Sequence[MLTimeWindowRow],
        test_rows: Sequence[MLTimeWindowRow],
    ) -> Tuple[pd.Series, Dict[str, Any]]:
        from .legacy_fit_guard import reject_unregistered_legacy_fit
        reject_unregistered_legacy_fit()
        train_ids = [r.row_id for r in train_rows]
        test_ids = [r.row_id for r in test_rows]

        X_train, X_test, _ = build_feature_matrix_with_masks(
            features=features,
            train_sample_ids=train_ids,
            eval_sample_ids=test_ids,
            feature_names=feature_names,
        )
        y_train = pd.Series(
            [labels_by_id[sid].forward_excess_return_bp for sid in train_ids],
            index=train_ids,
            dtype=float,
        )

        has_xgb = False
        xgb_module: Any = None
        try:
            import xgboost as xgb_candidate  # type: ignore[import-not-found]
            has_xgb = True
            xgb_module = xgb_candidate
        except ImportError:
            has_xgb = False

        device_used = "cpu"
        backend = "sklearn_hist_gradient_boosting"
        model: Any = None

        t_start = time.perf_counter()
        if has_xgb and xgb_module is not None:
            # 判斷是否具備可用之 CUDA 裝置
            want_cuda = self.requested_device in {"auto", "cuda"}
            if want_cuda:
                try:
                    # 嘗試以極小 Dummy 矩陣測試 CUDA 支援
                    dummy_clf = xgb_module.XGBRegressor(
                        n_estimators=1, max_depth=1, tree_method="hist", device="cuda"
                    )
                    dummy_clf.fit(np.array([[1.0, 2.0], [3.0, 4.0]]), np.array([1.0, 2.0]))
                    device_used = "cuda"
                except Exception:
                    device_used = "cpu"
            else:
                device_used = "cpu"

            backend = "xgboost"
            model = xgb_module.XGBRegressor(
                n_estimators=self.n_estimators,
                max_depth=self.max_depth,
                learning_rate=0.05,
                tree_method="hist",
                device=device_used,
                random_state=42,
            )
            model.fit(X_train, y_train)
        else:
            backend = "sklearn_hist_gradient_boosting_fallback"
            device_used = "cpu"
            model = HistGradientBoostingRegressor(
                max_iter=self.n_estimators,
                max_depth=self.max_depth,
                learning_rate=0.05,
                random_state=42,
            )
            model.fit(X_train, y_train)

        fit_seconds = time.perf_counter() - t_start

        preds_map: Dict[str, int] = {}
        test_by_date: Dict[str, List[str]] = {}
        for sid in test_ids:
            d_date = decisions_by_id[sid].decision_date
            test_by_date.setdefault(d_date, []).append(sid)

        for d_date in sorted(test_by_date):
            day_ids = test_by_date[d_date]
            raw_preds = model.predict(X_test.loc[day_ids])
            for sid, val in zip(day_ids, raw_preds):
                preds_map[sid] = int(round(float(val)))

        diagnostics = {
            "is_simplified_demo": True,
            "claims_c0_or_c1_equivalence": False,
            "backend": backend,
            "device_requested": self.requested_device,
            "device_used": device_used,
            "fit_seconds": round(fit_seconds, 4),
            "n_estimators": self.n_estimators,
            "max_depth": self.max_depth,
        }
        return pd.Series([preds_map[sid] for sid in test_ids], index=test_ids, dtype=int), diagnostics


@dataclass(frozen=True, slots=True)
class DailyCrossSectionScore:
    """單一決策日截面評估結果。"""

    decision_date: str
    sample_count: int
    rank_ic: Optional[float]
    ic_status: str  # "calculated" | "undefined_constant_prediction" | "undefined_constant_label" | "undefined_nan"
    top_k_count: int
    top_k_mean_excess_bp: int
    top_k_defense_included_count: int
    top_k_policy: str = "unconstrained_rank"


@dataclass(frozen=True, slots=True)
class WorkflowFoldScore:
    """單一 Walk-Forward 折之彙總分數（由逐日截面指標平均而得）。"""

    fold_id: str
    workflow_id: str
    test_start: str
    test_end: str
    decision_date_count: int
    sample_count: int
    valid_ic_date_count: int
    undefined_ic_date_count: int
    mean_daily_rank_ic: Optional[float]
    mean_daily_top_k_excess_bp: int
    total_top_k_defense_included_count: int
    daily_scores: Tuple[DailyCrossSectionScore, ...]
    diagnostics: Mapping[str, Any]
    is_synthetic: bool = True
    is_simplified_demo: bool = True


def compute_daily_cross_section_scores(
    *,
    predictions: pd.Series,
    labels_by_id: Mapping[str, ArenaOutcomeLabel],
    decisions_by_id: Mapping[str, ArenaDecisionRecord],
    top_k_policy: str = "unconstrained_rank",
) -> Tuple[DailyCrossSectionScore, ...]:
    """依各決策日當日截面計算 Rank IC 與 Top-K，並精確區分未定義相關度與防禦分數計入數。"""
    by_date: Dict[str, List[str]] = {}
    for sid in predictions.index:
        d_date = decisions_by_id[sid].decision_date
        by_date.setdefault(d_date, []).append(sid)

    daily_results: List[DailyCrossSectionScore] = []
    for d_date in sorted(by_date):
        day_ids = sorted(by_date[d_date])
        if len(day_ids) < 2:
            raise ValueError(
                f"Decision date {d_date} has fewer than 2 cross-sectional samples ({len(day_ids)})"
            )
        day_preds = pd.Series([int(predictions.loc[sid]) for sid in day_ids], index=day_ids)
        day_actual = pd.Series(
            [labels_by_id[sid].forward_excess_return_bp for sid in day_ids], index=day_ids
        )

        # 區分無法計算的 Rank IC 與真實零相關
        ic_val_opt: Optional[float] = None
        ic_status: str
        if len(np.unique(day_preds)) <= 1:
            ic_status = "undefined_constant_prediction"
        elif len(np.unique(day_actual)) <= 1:
            ic_status = "undefined_constant_label"
        else:
            calc_val, _ = spearmanr(day_preds, day_actual)
            if math.isnan(float(calc_val)):
                ic_status = "undefined_nan"
            else:
                ic_val_opt = round(float(calc_val), 4)
                ic_status = "calculated"

        top_k_count = max(1, len(day_ids) // 5)
        # 決定性排序：預測分數降序，同分時以 sample_id 升序
        ordered_ids = sorted(day_ids, key=lambda sid: (-int(day_preds.loc[sid]), sid))
        top_ids = ordered_ids[:top_k_count]
        top_k_excess_bp = int(round(float(day_actual.loc[top_ids].mean())))

        # 審計防禦組分數（<= 0 bp）計入 Top-K 之數量
        defense_in_top_k = sum(1 for sid in top_ids if int(day_preds.loc[sid]) <= 0)

        daily_results.append(
            DailyCrossSectionScore(
                decision_date=d_date,
                sample_count=len(day_ids),
                rank_ic=ic_val_opt,
                ic_status=ic_status,
                top_k_count=top_k_count,
                top_k_mean_excess_bp=top_k_excess_bp,
                top_k_defense_included_count=defense_in_top_k,
                top_k_policy=top_k_policy,
            )
        )

    return tuple(daily_results)


class ArenaCheckpointManager:
    """管理長任務逐折（Fold-by-Fold）檢查點儲存與續跑恢復。"""

    def __init__(self, checkpoint_dir: str | Path) -> None:
        self.checkpoint_dir = Path(checkpoint_dir)
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)

    def _fold_path(self, workflow_id: str, fold_id: str) -> Path:
        safe_wf = re.sub(r"[^A-Za-z0-9_.-]", "_", workflow_id)
        safe_fold = re.sub(r"[^A-Za-z0-9_.-]", "_", fold_id)
        return self.checkpoint_dir / f"{safe_wf}__{safe_fold}.json"

    def has_fold(self, workflow_id: str, fold_id: str) -> bool:
        return self._fold_path(workflow_id, fold_id).is_file()

    def save_fold(self, fold_score: WorkflowFoldScore) -> Path:
        target = self._fold_path(fold_score.workflow_id, fold_score.fold_id)
        payload = asdict(fold_score)
        encoded = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
        # 原子寫入（以同目錄臨時檔案替換）
        temp_path = target.with_suffix(f".tmp_{os.getpid()}_{time.time_ns()}")
        temp_path.write_bytes(encoded)
        temp_path.replace(target)
        return target

    def load_fold(self, workflow_id: str, fold_id: str) -> Optional[WorkflowFoldScore]:
        path = self._fold_path(workflow_id, fold_id)
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        daily_list = [
            DailyCrossSectionScore(
                decision_date=d["decision_date"],
                sample_count=d["sample_count"],
                rank_ic=d["rank_ic"],
                ic_status=d["ic_status"],
                top_k_count=d["top_k_count"],
                top_k_mean_excess_bp=d["top_k_mean_excess_bp"],
                top_k_defense_included_count=d.get("top_k_defense_included_count", 0),
                top_k_policy=d.get("top_k_policy", "unconstrained_rank"),
            )
            for d in data["daily_scores"]
        ]
        return WorkflowFoldScore(
            fold_id=data["fold_id"],
            workflow_id=data["workflow_id"],
            test_start=data["test_start"],
            test_end=data["test_end"],
            decision_date_count=data["decision_date_count"],
            sample_count=data["sample_count"],
            valid_ic_date_count=data.get("valid_ic_date_count", len(daily_list)),
            undefined_ic_date_count=data.get("undefined_ic_date_count", 0),
            mean_daily_rank_ic=data["mean_daily_rank_ic"],
            mean_daily_top_k_excess_bp=data["mean_daily_top_k_excess_bp"],
            total_top_k_defense_included_count=data.get("total_top_k_defense_included_count", 0),
            daily_scores=tuple(daily_list),
            diagnostics=data.get("diagnostics", {}),
            is_synthetic=data.get("is_synthetic", True),
            is_simplified_demo=data.get("is_simplified_demo", True),
        )

    def save_scorecard(self, summary: Dict[str, Any]) -> Path:
        path = self.checkpoint_dir / "arena_scorecard.json"
        temp = path.with_suffix(f".tmp_{os.getpid()}_{time.time_ns()}")
        temp.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
        temp.replace(path)
        return path


def evaluate_offline_arena(
    bundle: SyntheticArenaDatasetBundle,
    splitter: PurgedWalkForwardSplitter,
    *,
    checkpoint_manager: Optional[ArenaCheckpointManager] = None,
    workflows: Optional[Sequence[Any]] = None,
) -> Dict[str, Any]:
    """執行離線合成競技場評估並產出統一記分板（支援中斷檢查點與接續）。"""
    validate_synthetic_bundle(bundle)

    if splitter.purge_trading_days < EXIT_OFFSET_SESSIONS:
        raise ValueError(
            f"splitter.purge_trading_days ({splitter.purge_trading_days}) must be >= "
            f"EXIT_OFFSET_SESSIONS ({EXIT_OFFSET_SESSIONS}) to match T+1..T+21 label maturity"
        )

    folds = splitter.split(bundle.time_rows)
    if not folds:
        raise ValueError("No valid folds generated by PurgedWalkForwardSplitter")

    decisions_by_id = {d.sample_id: d for d in bundle.decisions}
    labels_by_id = {l.sample_id: l for l in bundle.labels}
    feature_names = tuple(sorted({f.feature_name for f in bundle.features}))

    if workflows is None:
        eval_workflows = (
            DemoLinearRegressionWorkflow(),
            DemoThresholdCascadingWorkflow(),
            DemoAcceleratedTreeWorkflow(requested_device="auto"),
        )
    else:
        eval_workflows = tuple(workflows)

    results_by_wf: Dict[str, List[WorkflowFoldScore]] = {wf.workflow_id: [] for wf in eval_workflows}
    recovered_fold_counts: Dict[str, int] = {wf.workflow_id: 0 for wf in eval_workflows}

    for fold in folds:
        test_start_decisions = [
            parse_aware_timestamp(decisions_by_id[r.row_id].decision_at)
            for r in fold.test_rows
            if decisions_by_id[r.row_id].decision_date == fold.test_start
        ]
        min_test_dt = min(test_start_decisions)

        for tr_row in fold.train_rows:
            lbl = labels_by_id[tr_row.row_id]
            if tr_row.label_end_date >= fold.test_start:
                raise ValueError(
                    f"Fold {fold.fold_id} leaked unmatured label ({tr_row.label_end_date} >= {fold.test_start})"
                )
            if parse_aware_timestamp(lbl.label_available_at) > min_test_dt:
                raise ValueError(
                    f"Fold {fold.fold_id} leaked label_available_at ({lbl.label_available_at}) > test decision_at"
                )

        for wf in eval_workflows:
            # 檢查點接續機制：若已儲存該折結果，直接載入跳過重複運算
            cached_fold: Optional[WorkflowFoldScore] = None
            if checkpoint_manager is not None:
                cached_fold = checkpoint_manager.load_fold(wf.workflow_id, fold.fold_id)

            if cached_fold is not None:
                results_by_wf[wf.workflow_id].append(cached_fold)
                recovered_fold_counts[wf.workflow_id] += 1
                continue

            preds, diag = wf.fit_and_predict_fold(
                features=bundle.features,
                feature_names=feature_names,
                labels_by_id=labels_by_id,
                decisions_by_id=decisions_by_id,
                train_rows=fold.train_rows,
                test_rows=fold.test_rows,
            )

            daily_scores = compute_daily_cross_section_scores(
                predictions=preds,
                labels_by_id=labels_by_id,
                decisions_by_id=decisions_by_id,
            )

            valid_ics = [d.rank_ic for d in daily_scores if d.rank_ic is not None]
            valid_ic_count = len(valid_ics)
            undefined_ic_count = len(daily_scores) - valid_ic_count
            mean_ic = round(float(np.mean(valid_ics)), 4) if valid_ics else None
            mean_top_k_bp = int(round(float(np.mean([d.top_k_mean_excess_bp for d in daily_scores]))))
            total_defense_in_top_k = sum(d.top_k_defense_included_count for d in daily_scores)

            fold_result = WorkflowFoldScore(
                fold_id=fold.fold_id,
                workflow_id=wf.workflow_id,
                test_start=fold.test_start,
                test_end=fold.test_end,
                decision_date_count=len(daily_scores),
                sample_count=len(fold.test_rows),
                valid_ic_date_count=valid_ic_count,
                undefined_ic_date_count=undefined_ic_count,
                mean_daily_rank_ic=mean_ic,
                mean_daily_top_k_excess_bp=mean_top_k_bp,
                total_top_k_defense_included_count=total_defense_in_top_k,
                daily_scores=daily_scores,
                diagnostics=diag,
                is_synthetic=True,
                is_simplified_demo=True,
            )

            if checkpoint_manager is not None:
                checkpoint_manager.save_fold(fold_result)

            results_by_wf[wf.workflow_id].append(fold_result)

    summary: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "is_synthetic": True,
        "research_only": True,
        "is_simplified_demo": True,
        "claims_c0_or_c1_equivalence": False,
        "synthetic_manifest_hash": bundle.synthetic_manifest_hash,
        "synthetic_warning": (
            "SYNTHETIC DATA & SIMPLIFIED DEMO ONLY - DO NOT USE FOR REAL PERFORMANCE INFERENCE "
            "OR CLAIM C0/C1/W1-W6 EQUIVALENCE"
        ),
        "fold_count": len(folds),
        "recovered_from_checkpoints": recovered_fold_counts,
        "workflows": {},
    }

    for wf_id, scores in results_by_wf.items():
        all_mean_ics = [s.mean_daily_rank_ic for s in scores if s.mean_daily_rank_ic is not None]
        avg_ic = round(float(np.mean(all_mean_ics)), 4) if all_mean_ics else None
        avg_top_k_excess = int(round(float(np.mean([s.mean_daily_top_k_excess_bp for s in scores]))))
        total_defense = sum(s.total_top_k_defense_included_count for s in scores)
        summary["workflows"][wf_id] = {
            "is_simplified_demo": True,
            "claims_c0_or_c1_equivalence": False,
            "average_rank_ic": avg_ic,
            "average_top_k_excess_bp": avg_top_k_excess,
            "total_top_k_defense_included_count": total_defense,
            "folds": [asdict(s) for s in scores],
        }

    if checkpoint_manager is not None:
        checkpoint_manager.save_scorecard(summary)

    return summary
