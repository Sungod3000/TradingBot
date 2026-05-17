"""AI time-series forecasters: dispatcher + deterministic stubs.

The real Kronos / Google TimesFM integrations are deferred. This module
ships stable signatures (`predict`, `walk_forward_evaluate`) so the UI and
config can be built out today; the stubs return reproducible synthetic
predictions so the Forecast tab is fully interactive end-to-end.

Internal stubs:
- naive_drift  — linear extrapolation of recent slope (no randomness)
- kronos_stub  — random walk with drift, seeded from the input DataFrame
- timesfm_stub — like kronos_stub plus mild mean-reversion, different seed

All stubs accept an OHLCV DataFrame with a DateTimeIndex and return future
timestamps derived from the index frequency.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd


# Window of recent bars used to estimate drift / volatility in the stubs.
_RECENT_WINDOW = 30


# ---------------------------------------------------------------------------
# Public result types
# ---------------------------------------------------------------------------


@dataclass
class ForecastResult:
    predictions: pd.Series           # indexed by future bar timestamps
    lower: pd.Series | None          # optional confidence band (price units)
    upper: pd.Series | None
    model_name: str


@dataclass
class WalkForwardResult:
    pred_vs_actual: pd.DataFrame     # cols: actual, predicted; index = bar timestamp
    metrics: dict[str, float] = field(default_factory=dict)
    model_name: str = ""
    horizon: int = 0
    step: int = 0


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------


def predict(df: pd.DataFrame, model_name: str, horizon: int) -> ForecastResult:
    """Run the named forecaster against the close-price series of df."""
    if df is None or df.empty:
        raise ValueError("predict: input DataFrame is empty.")
    if "Close" not in df.columns:
        raise ValueError("predict: DataFrame must have a 'Close' column.")
    if horizon < 1:
        raise ValueError("predict: horizon must be >= 1.")

    try:
        fn = _DISPATCH[model_name]
    except KeyError as e:
        raise ValueError(f"Unknown model_name '{model_name}'. Available: {list(_DISPATCH)}") from e
    return fn(df, horizon)


def walk_forward_evaluate(
    df: pd.DataFrame,
    model_name: str,
    horizon: int,
    step: int,
    train_window: int,
) -> WalkForwardResult:
    """Slide a train/test window forward and measure forecast accuracy.

    For each anchor `end_idx` in [train_window, len(df) - horizon) stepping
    by `step`, train on df[:end_idx] (i.e., everything up to end_idx) and
    predict the next `horizon` bars, then compare to the actual prices.
    """
    if step < 1:
        raise ValueError("step must be >= 1.")
    if train_window < 1:
        raise ValueError("train_window must be >= 1.")
    if len(df) <= train_window + horizon:
        raise ValueError(
            f"Not enough bars ({len(df)}) for train_window={train_window} + horizon={horizon}."
        )

    actuals: list[float] = []
    preds: list[float] = []
    timestamps: list[pd.Timestamp] = []

    close = df["Close"]

    for end_idx in range(train_window, len(df) - horizon, step):
        train = df.iloc[:end_idx]
        actual_slice = close.iloc[end_idx : end_idx + horizon]
        result = predict(train, model_name, horizon)
        # Align by position — both have length `horizon`.
        pred_values = result.predictions.values[:horizon]
        for ts, a, p in zip(actual_slice.index, actual_slice.values, pred_values):
            timestamps.append(ts)
            actuals.append(float(a))
            preds.append(float(p))

    pred_vs_actual = pd.DataFrame(
        {"actual": actuals, "predicted": preds},
        index=pd.Index(timestamps, name=df.index.name or "date"),
    )

    return WalkForwardResult(
        pred_vs_actual=pred_vs_actual,
        metrics=_compute_metrics(pred_vs_actual, df, train_window, step, horizon),
        model_name=model_name,
        horizon=horizon,
        step=step,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _future_index(df: pd.DataFrame, horizon: int) -> pd.DatetimeIndex:
    """Build `horizon` future timestamps after df.index.max()."""
    idx = df.index
    if not isinstance(idx, pd.DatetimeIndex):
        idx = pd.to_datetime(idx)

    freq = getattr(idx, "freq", None)
    if freq is None and len(idx) >= 2:
        deltas = pd.Series(idx[1:] - idx[:-1])
        median_delta = deltas.median()
    elif len(idx) >= 2:
        median_delta = idx[1] - idx[0]
    else:
        median_delta = pd.Timedelta(days=1)

    start = idx.max() + median_delta
    return pd.date_range(start=start, periods=horizon, freq=median_delta)


def _recent_returns(close: pd.Series, window: int = _RECENT_WINDOW) -> np.ndarray:
    """Recent log returns, used for drift and volatility estimates."""
    tail = close.tail(window + 1).values
    if len(tail) < 2:
        return np.array([0.0])
    rets = np.diff(np.log(np.clip(tail, 1e-9, None)))
    return rets


def _seed_from_df(df: pd.DataFrame, offset: int = 0) -> int:
    """Deterministic seed derived from the input data so identical inputs
    yield identical stub outputs (essential for reproducible UI / tests)."""
    last_ts = str(df.index.max())
    last_close = round(float(df["Close"].iloc[-1]), 4)
    raw = hash((last_ts, last_close, offset))
    return raw & 0xFFFFFFFF


def _compute_metrics(
    pred_vs_actual: pd.DataFrame,
    full_df: pd.DataFrame,
    train_window: int,
    step: int,
    horizon: int,
) -> dict[str, float]:
    """Compute MAE, RMSE, MAPE, and directional accuracy."""
    actual = pred_vs_actual["actual"].values
    pred = pred_vs_actual["predicted"].values
    if len(actual) == 0:
        return {"mae": 0.0, "rmse": 0.0, "mape": 0.0, "directional_acc": 0.0}

    err = pred - actual
    mae = float(np.mean(np.abs(err)))
    rmse = float(math.sqrt(float(np.mean(err ** 2))))

    safe_actual = np.where(np.abs(actual) < 1e-9, 1e-9, actual)
    mape = float(np.mean(np.abs(err / safe_actual)) * 100.0)

    # Directional accuracy: did we get the sign of the move (vs last train close) right?
    # Reconstruct the last train close for each window by walking the same anchors.
    close = full_df["Close"]
    last_closes: list[float] = []
    for end_idx in range(train_window, len(full_df) - horizon, step):
        last_train_close = float(close.iloc[end_idx - 1])
        last_closes.extend([last_train_close] * horizon)
    last_closes = np.asarray(last_closes[: len(actual)])

    sign_pred = np.sign(pred - last_closes)
    sign_actual = np.sign(actual - last_closes)
    directional = float(np.mean(sign_pred == sign_actual) * 100.0)

    return {"mae": mae, "rmse": rmse, "mape": mape, "directional_acc": directional}


# ---------------------------------------------------------------------------
# Stub forecasters
# ---------------------------------------------------------------------------


def _predict_naive_drift(df: pd.DataFrame, horizon: int) -> ForecastResult:
    """Linear extrapolation of the recent slope, with a √h confidence band."""
    close = df["Close"]
    last = float(close.iloc[-1])
    rets = _recent_returns(close)
    drift_per_bar = float(np.mean(rets)) * last
    vol = float(np.std(rets))

    future_idx = _future_index(df, horizon)
    steps = np.arange(1, horizon + 1)
    point = last + drift_per_bar * steps

    band = vol * last * np.sqrt(steps)
    lower = point - band
    upper = point + band

    return ForecastResult(
        predictions=pd.Series(point, index=future_idx, name="prediction"),
        lower=pd.Series(lower, index=future_idx, name="lower"),
        upper=pd.Series(upper, index=future_idx, name="upper"),
        model_name="naive_drift",
    )


def _predict_kronos_stub(df: pd.DataFrame, horizon: int) -> ForecastResult:
    """Random walk with drift, seeded from input so output is deterministic."""
    close = df["Close"]
    last = float(close.iloc[-1])
    rets = _recent_returns(close)
    drift = float(np.mean(rets))
    vol = float(np.std(rets)) if np.std(rets) > 1e-9 else 0.01

    rng = np.random.default_rng(_seed_from_df(df, offset=1))
    shocks = rng.normal(loc=drift, scale=vol, size=horizon)
    log_path = np.cumsum(shocks)
    point = last * np.exp(log_path)

    future_idx = _future_index(df, horizon)
    steps = np.arange(1, horizon + 1)
    band = vol * last * np.sqrt(steps)

    return ForecastResult(
        predictions=pd.Series(point, index=future_idx, name="prediction"),
        lower=pd.Series(point - band, index=future_idx, name="lower"),
        upper=pd.Series(point + band, index=future_idx, name="upper"),
        model_name="kronos_stub",
    )


def _predict_timesfm_stub(df: pd.DataFrame, horizon: int) -> ForecastResult:
    """Mean-reverting random walk, seeded differently from kronos so the two
    stubs look visibly different on the same input."""
    close = df["Close"]
    last = float(close.iloc[-1])
    rets = _recent_returns(close)
    drift = float(np.mean(rets))
    vol = float(np.std(rets)) if np.std(rets) > 1e-9 else 0.01
    # Long-run anchor: median of the recent window.
    anchor = float(close.tail(_RECENT_WINDOW).median())

    rng = np.random.default_rng(_seed_from_df(df, offset=2))
    point = np.zeros(horizon)
    price = last
    reversion = 0.05  # gentle pull toward anchor each bar
    for i in range(horizon):
        pull = reversion * (anchor - price) / max(anchor, 1e-9)
        shock = rng.normal(loc=drift + pull, scale=vol)
        price = price * math.exp(shock)
        point[i] = price

    future_idx = _future_index(df, horizon)
    steps = np.arange(1, horizon + 1)
    band = vol * last * np.sqrt(steps)

    return ForecastResult(
        predictions=pd.Series(point, index=future_idx, name="prediction"),
        lower=pd.Series(point - band, index=future_idx, name="lower"),
        upper=pd.Series(point + band, index=future_idx, name="upper"),
        model_name="timesfm_stub",
    )


# Dispatch table — keep keys aligned with config.json -> forecast.models.
_DISPATCH: dict[str, Callable[[pd.DataFrame, int], ForecastResult]] = {
    "naive_drift":  _predict_naive_drift,
    "kronos_stub":  _predict_kronos_stub,
    "timesfm_stub": _predict_timesfm_stub,
}
