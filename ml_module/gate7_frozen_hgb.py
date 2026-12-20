"""隔離 H20 排名。只反序列化已釘選的 V27 attempt_08 原件。"""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

import joblib
import numpy as np
from scipy.stats import rankdata

ROOT = Path(__file__).resolve().parents[1] / "output/tasks/ml-arena-stage2-20261123/results/V27/attempt_08"
MODEL = "d85798a09834c8b74c79c7d9b1c4a93dd20efd46b94147773cd0715d647eeef6"
CUTOFF = "2024-12-31"
FEATURES = """return_5 return_20 return_60 return_120 vol_20 vol_60 range_20 amihud_20
distance_high_240 dollar_volume_ratio_5_20 foreign_net_turnover_ratio_5 foreign_net_turnover_ratio_20
trust_net_turnover_ratio_5 trust_net_turnover_ratio_20 foreign_positive_buy_streak trust_positive_buy_streak
margin_balance_20d_reduction_rate institutional_buy_margin_reduction_sedimentation_20
gross_margin_yoy_change operating_margin_yoy_change operating_income_yoy_growth net_income_yoy_growth
market_return_20 market_realized_vol_20_ann market_close_to_sma60 market_drawdown_60""".split()
PROFILE = {"features": FEATURES, "universe_size": 300, "raw_market_columns": FEATURES[-4:],
           "transform": "average-rank-minus-one-to-one", "use": "H20-ranking-control"}


def _pinned(path: Path, digest: str) -> BytesIO:
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"V27 identity mismatch: {path.name}")
    return BytesIO(raw)


def cold_load(root: Path = ROOT):
    folder = root / "artifacts/V27_hgb"
    receipt = json.load(_pinned(root / "V27_receipt.json",
                                "b0cf10c5dc45756c3d537f4a34f0102c494c3d30421a739903a0dfa020ed249f"))
    if receipt["models_fit_cutoff"] != CUTOFF:
        raise ValueError("training cutoff mismatch")
    artifact = joblib.load(_pinned(folder / "model.joblib", MODEL))
    if list(artifact["feature_names"]) != FEATURES:
        raise ValueError("V27 feature order mismatch")
    model = artifact["model"]
    for _, step in model.steps:
        if hasattr(step, "_fit_dtype") and not hasattr(step, "_fill_dtype"):
            step._fill_dtype = step._fit_dtype
    with np.load(_pinned(folder / "parity_input.npz",
                         "927881ee6c07da811fff3dec780fc32d6b6ef4ecedbb978b21bdadf752d78d09")) as data:
        x = data["X"]
    ref = np.load(_pinned(folder / "remote_predictions.npy",
                          "a7cd6524649a0f4f63a72b6dbb4b0ed39360a60cdc53561077817bbdcb023053")).reshape(-1)
    pred = model.predict(x)
    if (x.shape != (512, 26) or pred.shape != (512,) or not np.isfinite(pred).all()
            or not np.array_equal(pred, ref)):
        raise ValueError("V27 frozen parity mismatch")
    return model


def infer(frame: dict) -> dict:
    symbols = frame["symbols"]
    if (frame["features"] != FEATURES or len(symbols) != 300 or len(set(symbols)) != 300
            or not all(isinstance(s, str) and s.strip() == s and s for s in symbols)):
        raise ValueError("V27 universe or column order mismatch")
    x = np.array(frame["rows"], dtype=np.float64)
    if (x.shape != (300, 26) or np.isinf(x).any() or not np.isnan(x[:, 10:18]).all()
            or not np.isfinite(x[:, :10]).any(axis=1).all()
            or not np.isfinite(x[:, -4:]).all() or not (x[:, -4:] == x[0, -4:]).all()):
        raise ValueError("invalid V27 control matrix")
    for col in x[:, :-4].T:
        valid = np.isfinite(col)
        count = valid.sum()
        if count:
            col[valid] = 0 if count == 1 else 2 * (rankdata(col[valid]) - 1) / (count - 1) - 1
    predictions = cold_load().predict(x)
    if predictions.shape != (300,) or not np.isfinite(predictions).all():
        raise ValueError("invalid V27 predictions")
    return {"model_sha256": MODEL, "training_cutoff": CUTOFF, "profile": PROFILE,
            "parity_rows": 512, "max_abs_error": 0, "formal_credit": False,
            "promotion_eligible": False, "calibration": "unverified",
            "scores": dict(zip(symbols, map(str, predictions), strict=True))}
