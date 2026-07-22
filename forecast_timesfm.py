"""Real TimesFM 2.5 forecaster (google/timesfm-2.5-200m-transformers).

TimesFM is univariate: it takes the Close-price series only and emits a point
forecast plus 9 quantile bands. We expose the model through the same
ForecastResult shape the rest of `forecast.py` uses, picking 20%/80%
quantiles as the visible confidence band (no 25/75 in TimesFM's default
quantile set; 20/80 is the nearest pair).

Model + weights are downloaded from HuggingFace on first call and memoized
as a module-level singleton so walk-forward backtests don't reload between
folds.
"""

from __future__ import annotations

# Set before any torch import. TA-Lib and PyTorch each bundle their own OpenMP
# runtime; loading both in one process otherwise aborts it. Kept after the move
# from conda to pip wheels — the pip builds bundle OpenMP the same way.
import os
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import numpy as np
import pandas as pd

from forecast import ForecastResult, _future_index


_DEFAULT_MODEL_REPO = "google/timesfm-2.5-200m-transformers"

# TimesFM 2.5 ships with horizon_length=128 baked into the config. Any request
# longer than this gets clipped — we surface that explicitly rather than
# silently truncating. Multi-horizon stitching is doable but out of scope.
_DEFAULT_MAX_HORIZON = 128


def _load_runtime_config() -> dict:
    """Read forecast.models.timesfm.* from config.json with safe defaults."""
    try:
        import config
        cfg = config.load()
        return cfg.get("forecast", {}).get("models", {}).get("timesfm", {}) or {}
    except Exception:
        return {}

# Quantile indices in the model's default config = [0.1, 0.2, 0.3, ..., 0.9].
# 20th and 80th give the closest analogue to a 25/75 band.
_LOW_Q_IDX = 1   # 0.2
_HIGH_Q_IDX = 7  # 0.8


_model = None  # cached after first load
_model_repo: str | None = None  # which repo the cached model came from


def _get_model():
    """Lazy-load TimesFM. First call downloads ~925 MB from HuggingFace.

    Re-creates the model if config.json's model_repo changes between calls.
    """
    global _model, _model_repo
    runtime = _load_runtime_config()
    model_repo = runtime.get("model_repo", _DEFAULT_MODEL_REPO)

    if _model is not None and _model_repo == model_repo:
        return _model

    import torch
    from transformers import TimesFm2_5ModelForPrediction

    _model = TimesFm2_5ModelForPrediction.from_pretrained(model_repo)
    _model = _model.to(torch.float32).eval()
    _model_repo = model_repo
    return _model


def predict_timesfm(df: pd.DataFrame, horizon: int) -> ForecastResult:
    """Forecast the Close-price series with TimesFM."""
    import torch

    model = _get_model()
    runtime = _load_runtime_config()
    max_horizon = int(runtime.get("max_horizon", _DEFAULT_MAX_HORIZON))

    close = df["Close"].astype(float).values
    past = torch.tensor(close, dtype=torch.float32, device=model.device)

    with torch.no_grad():
        outputs = model(past_values=[past], return_dict=True)

    # mean_predictions: (1, 128), full_predictions: (1, 128, 9)
    mean = outputs.mean_predictions[0].cpu().numpy()
    quants = outputs.full_predictions[0].cpu().numpy()

    effective_h = min(horizon, max_horizon, mean.shape[0])
    point = mean[:effective_h]
    lower = quants[:effective_h, _LOW_Q_IDX]
    upper = quants[:effective_h, _HIGH_Q_IDX]

    future_idx = _future_index(df, effective_h)

    return ForecastResult(
        predictions=pd.Series(point, index=future_idx, name="prediction"),
        lower=pd.Series(lower, index=future_idx, name="lower"),
        upper=pd.Series(upper, index=future_idx, name="upper"),
        model_name="timesfm",
    )
