"""Real Kronos forecaster (NeoQuasar/Kronos-small + tokenizer-base).

Kronos is a K-line aware foundation model: it consumes OHLCV bars + temporal
stamps and emits sampled future OHLCV bars. We use the Close column of the
sampled forecast as our point prediction; the spread across samples gives the
confidence band.

The model + tokenizer are downloaded from HuggingFace on first use (cached in
~/.cache/huggingface/hub) and then memoized as a module-level singleton so the
walk-forward loop doesn't re-load weights on every fold.
"""

from __future__ import annotations

# Set before any torch import. TA-Lib and PyTorch each bundle their own OpenMP
# runtime; loading both in one process otherwise aborts it. Kept after the move
# from conda to pip wheels — the pip builds bundle OpenMP the same way.
import os
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

from typing import Optional

import numpy as np
import pandas as pd

from forecast import ForecastResult, _future_index


# Defaults; overridden by config.json (forecast.models.kronos.*) if present.
# Variants on HuggingFace:
#   NeoQuasar/Kronos-mini   (4.1M params, lowest VRAM)
#   NeoQuasar/Kronos-small  (24.7M params)
#   NeoQuasar/Kronos-base   (~93M params, what we ship as default)
_DEFAULT_MODEL_REPO = "NeoQuasar/Kronos-base"
_DEFAULT_TOKENIZER_REPO = "NeoQuasar/Kronos-Tokenizer-base"
_DEFAULT_MAX_CONTEXT = 512
_DEFAULT_SAMPLE_COUNT = 10
_DEFAULT_TEMPERATURE = 1.0
_DEFAULT_TOP_P = 0.9


def _load_runtime_config() -> dict:
    """Read forecast.models.kronos.* from config.json with safe defaults.

    config.load() does not import torch, so it's cheap to call here even in
    the subprocess that owns torch.
    """
    try:
        import config
        cfg = config.load()
        return cfg.get("forecast", {}).get("models", {}).get("kronos", {}) or {}
    except Exception:
        return {}


_predictor = None  # set once on first call; reused across walk-forward folds
_predictor_key: tuple | None = None  # which (model, tokenizer, max_context) is loaded


def _get_predictor():
    """Lazy-load the Kronos predictor. Side effect: downloads model weights
    from HuggingFace on first call (Kronos-base is ~370 MB), then caches both
    in-process and on disk under ~/.cache/huggingface/hub.

    Re-creates the predictor if the configured model repo / tokenizer /
    max_context changes (e.g. user edits config.json and reruns).
    """
    global _predictor, _predictor_key
    runtime = _load_runtime_config()
    model_repo = runtime.get("model_repo", _DEFAULT_MODEL_REPO)
    tokenizer_repo = runtime.get("tokenizer_repo", _DEFAULT_TOKENIZER_REPO)
    max_context = int(runtime.get("max_context", _DEFAULT_MAX_CONTEXT))
    key = (model_repo, tokenizer_repo, max_context)

    if _predictor is not None and _predictor_key == key:
        return _predictor

    import torch
    from vendor.kronos import Kronos, KronosTokenizer, KronosPredictor

    device = "cuda" if torch.cuda.is_available() else "cpu"
    tokenizer = KronosTokenizer.from_pretrained(tokenizer_repo)
    model = Kronos.from_pretrained(model_repo)
    _predictor = KronosPredictor(model, tokenizer, device=device, max_context=max_context)
    _predictor_key = key
    return _predictor


def predict_kronos(df: pd.DataFrame, horizon: int) -> ForecastResult:
    """Run Kronos against the loaded OHLCV window and return a Close forecast.

    `df` is the project's standard frame: DatetimeIndex + Open/High/Low/Close/Volume.
    Kronos expects lower-cased columns and explicit timestamp series, so we adapt
    here. We also tail-truncate to max_context bars so any long backtest window
    works without the model silently dropping bars.
    """
    predictor = _get_predictor()
    runtime = _load_runtime_config()
    max_context = int(runtime.get("max_context", _DEFAULT_MAX_CONTEXT))
    sample_count = int(runtime.get("sample_count", _DEFAULT_SAMPLE_COUNT))
    temperature = float(runtime.get("temperature", _DEFAULT_TEMPERATURE))
    top_p = float(runtime.get("top_p", _DEFAULT_TOP_P))

    history = df.tail(max_context).copy()
    if not isinstance(history.index, pd.DatetimeIndex):
        history.index = pd.to_datetime(history.index)

    kronos_df = pd.DataFrame({
        "open":   history["Open"].astype(float).values,
        "high":   history["High"].astype(float).values,
        "low":    history["Low"].astype(float).values,
        "close":  history["Close"].astype(float).values,
        "volume": history["Volume"].astype(float).values if "Volume" in history.columns else 0.0,
    })
    # 'amount' = volume * average price; Kronos derives it if missing, but
    # being explicit avoids a divide-by-zero edge case on zero-volume bars.
    kronos_df["amount"] = kronos_df["volume"] * kronos_df[["open", "high", "low", "close"]].mean(axis=1)

    x_timestamp = pd.Series(history.index)
    future_idx = _future_index(history, horizon)
    y_timestamp = pd.Series(future_idx)

    # sample_count > 1 -> Kronos averages internally to a single point forecast.
    # To get an uncertainty band we'd ideally pull the spread; the upstream API
    # only returns the mean, so we run the predictor twice — once for the mean
    # (point), once with sample_count=1 paths repeated to estimate dispersion.
    # The simpler approach we use here: one call with sample_count = _SAMPLE_COUNT
    # for the point forecast, then derive the band from recent close volatility
    # scaled by sqrt(h) — same convention naive_drift / the stubs use, so the
    # plot's band semantics stay consistent across models.
    pred_df = predictor.predict(
        df=kronos_df,
        x_timestamp=x_timestamp,
        y_timestamp=y_timestamp,
        pred_len=horizon,
        T=temperature,
        top_p=top_p,
        sample_count=sample_count,
        verbose=False,
    )

    point = pred_df["close"].astype(float).values
    last_close = float(history["Close"].iloc[-1])
    log_rets = np.diff(np.log(np.clip(history["Close"].tail(30).values, 1e-9, None)))
    vol = float(np.std(log_rets)) if log_rets.size else 0.01
    steps = np.arange(1, horizon + 1)
    band = vol * last_close * np.sqrt(steps)

    return ForecastResult(
        predictions=pd.Series(point, index=future_idx, name="prediction"),
        lower=pd.Series(point - band, index=future_idx, name="lower"),
        upper=pd.Series(point + band, index=future_idx, name="upper"),
        model_name="kronos",
    )
