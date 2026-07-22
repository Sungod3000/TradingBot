"""Reliability analysis for the AI forecasters.

Lifts `forecast.walk_forward_evaluate` (which evaluates ONE model at ONE
horizon) into a 2-D sweep across models × horizons, with:

- per-fold detail retained for downstream stats
- per-lead-time error and band coverage (does the +5-bar prediction degrade
  faster than the +1-bar one?)
- bootstrap confidence intervals on every aggregate metric (so "Kronos has
  4.2% MAPE" gets an honest error bar)
- skill score vs naive_drift baseline (is the AI model actually adding value?)

We never import torch here. Heavy models are reached via `forecast.predict`,
which already isolates torch in a subprocess.

Efficiency: for each anchor we call `predict(train, model, max_horizon)`
once and slice the result for every shorter horizon. Cuts Kronos / TimesFM
runtime by ~7× on a 7-horizon sweep. Safe because lead-time-1 predictions
are independent of pred_len in both models.
"""

from __future__ import annotations

import hashlib
import math
import pickle
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

import database
import forecast


# Default horizons sweep (trading days): 1d, 1w, 2w, 1mo, 3mo, 6mo, 1y.
# Editable per call; persisted as the UI default in config.json.
DEFAULT_HORIZONS: tuple[int, ...] = (1, 5, 10, 21, 63, 126, 252)

# Bootstrap resample count for metric CIs. 1000 is the standard floor;
# higher = tighter CIs but linear time cost.
DEFAULT_BOOTSTRAP_N = 1000


# ---------------------------------------------------------------------------
# Result dataclasses
# ---------------------------------------------------------------------------


@dataclass
class Fold:
    """One walk-forward fold: trained on bars [0, anchor_idx)."""
    anchor_idx: int                      # end of train slice
    actuals: np.ndarray                  # shape (h,)
    predictions: np.ndarray              # shape (h,)
    lower: np.ndarray | None             # shape (h,) or None
    upper: np.ndarray | None
    last_train_close: float              # for directional accuracy


@dataclass
class HorizonReport:
    """All folds + aggregates for ONE (model, horizon) pair."""
    model_name: str
    horizon: int
    folds: list[Fold]
    metrics: dict[str, float]            # MAE, RMSE, MAPE, dir_acc, coverage_pct
    metrics_ci: dict[str, tuple[float, float, float]]   # metric -> (point, lo, hi)
    lead_time_mae: np.ndarray            # shape (horizon,)
    lead_time_coverage: np.ndarray | None  # shape (horizon,) or None if no bands


@dataclass
class ComparisonReport:
    """Sweep across models × horizons + skill scores vs baseline."""
    horizons: tuple[int, ...]
    models: tuple[str, ...]
    baseline: str
    reports: dict[str, dict[int, HorizonReport]] = field(default_factory=dict)
    skill_scores: dict[str, dict[int, float]] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Core loop
# ---------------------------------------------------------------------------


def _run_folds(
    df: pd.DataFrame,
    model_name: str,
    horizons: Iterable[int],
    step: int,
    train_window: int,
) -> dict[int, list[Fold]]:
    """Walk forward through df once at MAX horizon, slice per horizon.

    Returns {horizon: [Fold, ...]} so the caller can aggregate per-horizon
    metrics without re-running expensive model calls.
    """
    horizons = sorted(set(int(h) for h in horizons if h >= 1))
    if not horizons:
        raise ValueError("horizons must contain at least one positive integer")
    if step < 1:
        raise ValueError("step must be >= 1")
    if train_window < 1:
        raise ValueError("train_window must be >= 1")

    max_h = horizons[-1]
    needed = train_window + max_h
    if len(df) <= needed:
        shortfall = needed - len(df) + 1
        date_min = df.index.min().date() if len(df) else "?"
        date_max = df.index.max().date() if len(df) else "?"
        raise ValueError(
            f"Not enough bars for reliability sweep.\n"
            f"  • Loaded:        {len(df)} bars  ({date_min} → {date_max})\n"
            f"  • Need at least: {needed + 1} bars  (= train_window {train_window} + max horizon {max_h} + 1 fold)\n"
            f"  • Shortfall:     {shortfall} bars\n"
            f"Fix any one of:\n"
            f"  (a) Load a longer history — use the sidebar's 5Y / 10Y quick-range buttons "
            f"(daily bars: 252/year, so train_window=252 + horizon=252 needs ≥2 y).\n"
            f"  (b) Drop the largest horizon in 'Horizons (comma-separated)' "
            f"(currently max = {max_h}). Try removing 252 / 126 first.\n"
            f"  (c) Reduce 'Train window (bars)' (currently {train_window}). 100-150 is still "
            f"reasonable for a model that uses Kronos's 512-bar tail internally."
        )

    folds_by_h: dict[int, list[Fold]] = {h: [] for h in horizons}
    close = df["Close"]

    for end_idx in range(train_window, len(df) - max_h, step):
        train = df.iloc[:end_idx]
        # Single predict call gives us the full max_h-bar forecast; slicing
        # to a shorter h is correct because lead-time-k predictions don't
        # depend on pred_len for k <= h <= max_h.
        result = forecast.predict(train, model_name, max_h)
        pred_full = np.asarray(result.predictions.values, dtype=float)
        lower_full = (
            np.asarray(result.lower.values, dtype=float) if result.lower is not None else None
        )
        upper_full = (
            np.asarray(result.upper.values, dtype=float) if result.upper is not None else None
        )
        last_train_close = float(close.iloc[end_idx - 1])

        for h in horizons:
            actuals = close.iloc[end_idx : end_idx + h].to_numpy(dtype=float)
            folds_by_h[h].append(
                Fold(
                    anchor_idx=end_idx,
                    actuals=actuals,
                    predictions=pred_full[:h],
                    lower=lower_full[:h] if lower_full is not None else None,
                    upper=upper_full[:h] if upper_full is not None else None,
                    last_train_close=last_train_close,
                )
            )

    return folds_by_h


# ---------------------------------------------------------------------------
# Metrics aggregation
# ---------------------------------------------------------------------------


def _fold_metrics_array(folds: list[Fold]) -> dict[str, np.ndarray]:
    """Stack per-fold per-bar values into 1-D arrays for vectorized stats."""
    actuals = np.concatenate([f.actuals for f in folds])
    predictions = np.concatenate([f.predictions for f in folds])
    last_closes = np.concatenate([np.full(f.actuals.shape, f.last_train_close) for f in folds])

    in_band: np.ndarray | None = None
    if all(f.lower is not None and f.upper is not None for f in folds):
        lo = np.concatenate([f.lower for f in folds])
        up = np.concatenate([f.upper for f in folds])
        in_band = ((actuals >= lo) & (actuals <= up)).astype(float)

    return {
        "actuals": actuals,
        "predictions": predictions,
        "last_closes": last_closes,
        "in_band": in_band,
    }


def _metrics_from_arrays(arrs: dict[str, np.ndarray]) -> dict[str, float]:
    """Compute MAE / RMSE / MAPE / directional accuracy / coverage from flat arrays."""
    actuals = arrs["actuals"]
    pred = arrs["predictions"]
    last_closes = arrs["last_closes"]

    if actuals.size == 0:
        return {"mae": 0.0, "rmse": 0.0, "mape": 0.0, "dir_acc": 0.0, "coverage_pct": float("nan")}

    err = pred - actuals
    safe_actual = np.where(np.abs(actuals) < 1e-9, 1e-9, actuals)
    sign_pred = np.sign(pred - last_closes)
    sign_actual = np.sign(actuals - last_closes)

    out = {
        "mae": float(np.mean(np.abs(err))),
        "rmse": float(math.sqrt(float(np.mean(err ** 2)))),
        "mape": float(np.mean(np.abs(err / safe_actual)) * 100.0),
        "dir_acc": float(np.mean(sign_pred == sign_actual) * 100.0),
    }
    if arrs["in_band"] is not None:
        out["coverage_pct"] = float(np.mean(arrs["in_band"]) * 100.0)
    else:
        out["coverage_pct"] = float("nan")
    return out


def _lead_time_metrics(folds: list[Fold]) -> tuple[np.ndarray, np.ndarray | None]:
    """Per-lead-time MAE and (optional) band coverage.

    For each lead time t = 0..h-1 (i.e., t+1 bars ahead), aggregate the
    error across folds. Lets the UI plot how accuracy decays with horizon.
    """
    if not folds:
        return np.array([]), None
    h = folds[0].horizon if hasattr(folds[0], "horizon") else folds[0].actuals.size
    # Stack predictions across folds: shape (n_folds, h)
    preds = np.stack([f.predictions for f in folds])
    acts = np.stack([f.actuals for f in folds])
    lead_mae = np.mean(np.abs(preds - acts), axis=0)

    have_bands = all(f.lower is not None and f.upper is not None for f in folds)
    if have_bands:
        lo = np.stack([f.lower for f in folds])
        up = np.stack([f.upper for f in folds])
        coverage = np.mean(((acts >= lo) & (acts <= up)).astype(float), axis=0) * 100.0
    else:
        coverage = None

    return lead_mae, coverage


def _bootstrap_metric_ci(
    folds: list[Fold],
    n: int = DEFAULT_BOOTSTRAP_N,
    seed: int = 42,
) -> dict[str, tuple[float, float, float]]:
    """Bootstrap 95% CIs on aggregate metrics by resampling *folds* with replacement.

    Resampling at the fold level (not bar level) preserves the per-fold
    error structure — each fold's predictions are correlated, so resampling
    individual bars would understate uncertainty.
    """
    if not folds:
        empty = (float("nan"), float("nan"), float("nan"))
        return {k: empty for k in ("mae", "rmse", "mape", "dir_acc", "coverage_pct")}

    rng = np.random.default_rng(seed)
    n_folds = len(folds)
    indices = np.arange(n_folds)
    samples: dict[str, list[float]] = {"mae": [], "rmse": [], "mape": [], "dir_acc": [], "coverage_pct": []}

    point_metrics = _metrics_from_arrays(_fold_metrics_array(folds))

    for _ in range(n):
        sample_idx = rng.choice(indices, size=n_folds, replace=True)
        sampled_folds = [folds[i] for i in sample_idx]
        m = _metrics_from_arrays(_fold_metrics_array(sampled_folds))
        for k, v in m.items():
            samples[k].append(v)

    out: dict[str, tuple[float, float, float]] = {}
    for k, vals in samples.items():
        arr = np.asarray(vals, dtype=float)
        if np.all(np.isnan(arr)):
            out[k] = (point_metrics[k], float("nan"), float("nan"))
        else:
            lo = float(np.nanpercentile(arr, 2.5))
            hi = float(np.nanpercentile(arr, 97.5))
            out[k] = (point_metrics[k], lo, hi)
    return out


# ---------------------------------------------------------------------------
# Public entrypoints
# ---------------------------------------------------------------------------


def evaluate_horizons(
    df: pd.DataFrame,
    model_name: str,
    horizons: Iterable[int] = DEFAULT_HORIZONS,
    step: int = 5,
    train_window: int = 252,
    bootstrap_n: int = DEFAULT_BOOTSTRAP_N,
    progress_callback=None,
) -> dict[int, HorizonReport]:
    """Run walk-forward at each horizon. Returns {horizon: HorizonReport}.

    `progress_callback(stage: str, fraction: float)` is called periodically
    so the UI can drive a progress bar through the slow Kronos folds.
    """
    if progress_callback:
        progress_callback("running folds", 0.0)

    folds_by_h = _run_folds(df, model_name, horizons, step, train_window)

    reports: dict[int, HorizonReport] = {}
    horizons_sorted = sorted(folds_by_h.keys())
    for i, h in enumerate(horizons_sorted):
        if progress_callback:
            progress_callback(f"aggregating h={h}", 0.5 + 0.5 * (i / max(1, len(horizons_sorted))))

        folds = folds_by_h[h]
        arrs = _fold_metrics_array(folds)
        point = _metrics_from_arrays(arrs)
        ci = _bootstrap_metric_ci(folds, n=bootstrap_n)
        lead_mae, lead_coverage = _lead_time_metrics(folds)

        reports[h] = HorizonReport(
            model_name=model_name,
            horizon=h,
            folds=folds,
            metrics=point,
            metrics_ci=ci,
            lead_time_mae=lead_mae,
            lead_time_coverage=lead_coverage,
        )

    if progress_callback:
        progress_callback("done", 1.0)
    return reports


def compare_models(
    df: pd.DataFrame,
    models: Iterable[str],
    horizons: Iterable[int] = DEFAULT_HORIZONS,
    step: int = 5,
    train_window: int = 252,
    bootstrap_n: int = DEFAULT_BOOTSTRAP_N,
    baseline: str = "naive_drift",
    progress_callback=None,
) -> ComparisonReport:
    """Run evaluate_horizons for every model and compute skill scores vs baseline.

    Skill score per horizon: `1 - RMSE_model / RMSE_baseline`. Positive ⇒
    model beats baseline; 0 ⇒ tied; negative ⇒ worse than baseline.
    """
    models = tuple(models)
    horizons_t = tuple(sorted(set(int(h) for h in horizons)))
    if baseline not in models:
        models = (baseline, *models)  # ensure baseline is evaluated for skill scoring

    report = ComparisonReport(horizons=horizons_t, models=models, baseline=baseline)

    total_steps = len(models)
    for i, model_name in enumerate(models):
        def cb(stage, frac, _i=i, _name=model_name):
            if progress_callback:
                progress_callback(f"{_name} — {stage}", (_i + frac) / total_steps)
        report.reports[model_name] = evaluate_horizons(
            df, model_name, horizons_t, step, train_window, bootstrap_n, progress_callback=cb,
        )

    baseline_reports = report.reports[baseline]
    for model_name in models:
        report.skill_scores[model_name] = {}
        for h in horizons_t:
            rmse_m = report.reports[model_name][h].metrics["rmse"]
            rmse_b = baseline_reports[h].metrics["rmse"]
            if rmse_b <= 1e-9:
                report.skill_scores[model_name][h] = float("nan")
            else:
                report.skill_scores[model_name][h] = 1.0 - (rmse_m / rmse_b)
    return report


def skill_score(model_rmse: float, baseline_rmse: float) -> float:
    """1 - model_rmse / baseline_rmse. Positive = model beats baseline."""
    if baseline_rmse <= 1e-9:
        return float("nan")
    return 1.0 - (model_rmse / baseline_rmse)


# ---------------------------------------------------------------------------
# Monte Carlo forward paths (Kronos)
# ---------------------------------------------------------------------------


def mc_paths(
    df: pd.DataFrame,
    model_name: str,
    horizon: int,
    n_paths: int = 100,
    progress_callback=None,
) -> pd.DataFrame:
    """Generate `n_paths` independent forward forecasts.

    Only meaningful for sampling-based models (Kronos): each call samples a
    fresh path from the model's distribution. For deterministic models
    (naive_drift, TimesFM mean) every path is identical — the caller should
    decide that's not useful for them.

    Returns: DataFrame indexed by future timestamps, one column per path
    ("path_0001", "path_0002", ...). Use `path_envelope` to summarize.
    """
    if n_paths < 1:
        raise ValueError("n_paths must be >= 1")

    paths: list[pd.Series] = []
    for i in range(n_paths):
        result = forecast.predict(df, model_name, horizon)
        s = result.predictions.copy()
        s.name = f"path_{i + 1:04d}"
        paths.append(s)
        if progress_callback:
            progress_callback(f"path {i + 1}/{n_paths}", (i + 1) / n_paths)

    out = pd.concat(paths, axis=1)
    return out


def path_envelope(paths: pd.DataFrame) -> pd.DataFrame:
    """Per-bar quantiles (p5/p25/p50/p75/p95) across paths."""
    if paths.empty:
        return pd.DataFrame()
    arr = paths.to_numpy(dtype=float)
    q = np.percentile(arr, [5, 25, 50, 75, 95], axis=1)
    return pd.DataFrame(
        {"p05": q[0], "p25": q[1], "p50": q[2], "p75": q[3], "p95": q[4]},
        index=paths.index,
    )


def target_probability(paths: pd.DataFrame, target_price: float) -> pd.Series:
    """P(close >= target_price) at each lead time, across paths."""
    if paths.empty:
        return pd.Series(dtype=float)
    hits = (paths.to_numpy(dtype=float) >= float(target_price)).mean(axis=1) * 100.0
    return pd.Series(hits, index=paths.index, name=f"P(close >= {target_price})")


# ---------------------------------------------------------------------------
# Historical-simulation Monte Carlo (model-free)
# ---------------------------------------------------------------------------


def historical_paths(
    df: pd.DataFrame,
    horizon: int,
    n_paths: int = 1000,
    block_size: int = 1,
    seed: int | None = None,
) -> pd.DataFrame:
    """Bootstrap N synthetic future paths from past log returns. No model used.

    This is the classical "historical simulation" used in risk management:
    treat each past return as a draw from the empirical distribution and
    resample with replacement to produce hypothetical futures. Differs from
    `mc_paths` in that no forecaster is invoked — the only assumption is
    that the past return distribution is representative of the future.

    Args:
        df:       OHLCV frame with a Close column and DatetimeIndex.
        horizon:  bars per path.
        n_paths:  number of synthetic paths.
        block_size:
                  1 → IID bootstrap (returns assumed independent).
                  >1 → **moving block bootstrap**: sample contiguous blocks of
                  this many returns. Preserves short-run autocorrelation
                  (e.g. volatility clustering) at the cost of slightly
                  biasing the marginal distribution. Common block size on
                  daily bars: 5-20.
        seed:     optional RNG seed for reproducibility.

    Returns: DataFrame indexed by future timestamps, one column per path —
    same shape as `mc_paths`, so the existing `path_envelope`, `var_cvar`,
    and `target_probability` helpers work on either output.
    """
    if horizon < 1:
        raise ValueError("horizon must be >= 1")
    if n_paths < 1:
        raise ValueError("n_paths must be >= 1")
    if block_size < 1:
        raise ValueError("block_size must be >= 1")

    close = df["Close"].astype(float).to_numpy()
    if close.size < 2:
        raise ValueError("historical_paths needs at least 2 closes to compute returns")
    log_rets = np.diff(np.log(np.clip(close, 1e-9, None)))
    n_rets = log_rets.size
    if n_rets < block_size:
        raise ValueError(
            f"Need {block_size} returns for block bootstrap, only have {n_rets}. "
            f"Drop block_size or load more history."
        )

    last_close = float(close[-1])
    rng = np.random.default_rng(seed)
    future_idx = forecast._future_index(df, horizon)

    # Build (horizon × n_paths) of sampled log returns.
    if block_size == 1:
        # IID bootstrap: cheap, simple.
        sampled = rng.choice(log_rets, size=(horizon, n_paths), replace=True)
    else:
        # Moving block bootstrap: sample block START positions, then unfurl.
        # Number of full blocks needed per path, plus a partial trailing one.
        n_blocks = (horizon + block_size - 1) // block_size
        max_start = n_rets - block_size + 1
        starts = rng.integers(0, max_start, size=(n_blocks, n_paths))
        # For each block, gather block_size consecutive returns.
        # Resulting shape: (n_blocks * block_size, n_paths), then crop to horizon.
        offsets = np.arange(block_size).reshape(-1, 1, 1)            # (block_size, 1, 1)
        idx = starts[None, :, :] + offsets                            # (block_size, n_blocks, n_paths)
        idx = idx.reshape(block_size * n_blocks, n_paths)             # (block_size*n_blocks, n_paths)
        sampled = log_rets[idx][:horizon]

    # Cumulative product on log returns -> price paths
    cum_log = np.cumsum(sampled, axis=0)
    paths = last_close * np.exp(cum_log)
    columns = [f"path_{i + 1:04d}" for i in range(n_paths)]
    return pd.DataFrame(paths, index=future_idx, columns=columns)


# ---------------------------------------------------------------------------
# Risk metrics from a path distribution (VaR / CVaR)
# ---------------------------------------------------------------------------


def var_cvar(paths: pd.DataFrame, alpha: float = 0.05) -> pd.DataFrame:
    """Per-lead-time Value-at-Risk and Conditional VaR (Expected Shortfall).

    VaR(α) at lead t = α-quantile of the path closes at t. Closes below this
    happen with probability α — e.g. VaR(0.05) = "there's a 5% chance the
    close ends up below this price".
    CVaR(α) at lead t = mean of paths below VaR — the *average* outcome in
    the bad-tail scenario. CVaR ≤ VaR always (deeper in the tail).

    Returns DataFrame indexed like `paths`, columns ["VaR", "CVaR"].
    """
    if paths.empty:
        return pd.DataFrame(columns=["VaR", "CVaR"])
    if not (0.0 < alpha < 1.0):
        raise ValueError(f"alpha must be in (0, 1), got {alpha}")
    arr = paths.to_numpy(dtype=float)
    var = np.percentile(arr, alpha * 100.0, axis=1)
    # CVaR: mean of values at or below the VaR threshold per row.
    cvar = np.empty_like(var)
    for t in range(arr.shape[0]):
        row = arr[t]
        tail = row[row <= var[t]]
        cvar[t] = float(tail.mean()) if tail.size else float(var[t])
    return pd.DataFrame({"VaR": var, "CVaR": cvar}, index=paths.index)


# ---------------------------------------------------------------------------
# Placeholders — wired into the UI as disabled buttons until we implement them
# ---------------------------------------------------------------------------


class NotYetImplemented(NotImplementedError):
    """Marker exception for techniques we've slotted into the UI but not built yet."""


def block_bootstrap_metric_ci(folds, block_size: int, n: int = DEFAULT_BOOTSTRAP_N):
    """Block-bootstrap CIs on metrics — preserves autocorrelation between adjacent folds.

    Differs from `_bootstrap_metric_ci` (IID): instead of resampling individual
    folds independently, we resample contiguous *blocks* of folds with replacement.
    Honest CIs in trending markets where adjacent folds are correlated.

    NOT IMPLEMENTED YET — UI shows this as a coming-soon option.
    """
    raise NotYetImplemented("Block-bootstrap metric CIs are planned but not implemented yet.")


def regime_conditional_paths(df, model_name: str, horizon: int, regime: str, n_paths: int):
    """Sample paths conditional on the current macro regime (bull/bear/sideways).

    Uses macro_context.RegimeSnapshot to label each historical window, then
    only resamples returns / runs the model from windows matching the current
    regime. Tightens the path distribution when the present is unusual.

    NOT IMPLEMENTED YET.
    """
    raise NotYetImplemented("Regime-conditional MC paths are planned but not implemented yet.")


def antithetic_paths(df, model_name: str, horizon: int, n_paths: int):
    """Variance reduction via antithetic variates — pair each sampled path with
    its mirror (negated log returns). Cuts the variance of mean estimators
    roughly in half for the same n_paths.

    NOT IMPLEMENTED YET.
    """
    raise NotYetImplemented("Antithetic-variate path sampling is planned but not implemented yet.")


def timesfm_synthetic_paths(df, horizon: int, n_paths: int):
    """Turn TimesFM's deterministic point forecast into N paths by injecting
    noise drawn from the empirical residual distribution of the past errors.
    Makes TimesFM usable in the path-MC view alongside Kronos.

    NOT IMPLEMENTED YET.
    """
    raise NotYetImplemented("TimesFM synthetic-path sampling is planned but not implemented yet.")


# ---------------------------------------------------------------------------
# Persistent cache wrapper
# ---------------------------------------------------------------------------


def _run_key(
    ticker: str, interval: str, data_start: str, data_end: str,
    model: str, horizons: tuple[int, ...], step: int, train_window: int,
    bootstrap_n: int,
) -> str:
    """Stable hash identifying one backtest configuration."""
    spec = f"{ticker}|{interval}|{data_start}|{data_end}|{model}|{','.join(str(h) for h in horizons)}|{step}|{train_window}|{bootstrap_n}"
    return hashlib.sha1(spec.encode("utf-8")).hexdigest()


def evaluate_horizons_cached(
    df: pd.DataFrame,
    model_name: str,
    horizons: Iterable[int] = DEFAULT_HORIZONS,
    step: int = 5,
    train_window: int = 252,
    bootstrap_n: int = DEFAULT_BOOTSTRAP_N,
    *,
    ticker: str,
    interval: str,
    cache_db: Path | None = None,
    force_refresh: bool = False,
    progress_callback=None,
) -> dict[int, HorizonReport]:
    """Persist-cached `evaluate_horizons`.

    Backtests are expensive (Kronos × many folds = minutes). The cache key
    is the full configuration; touch ticker/dates/model/params and we
    refetch. `force_refresh=True` rebuilds even if a hit exists.
    """
    horizons_t = tuple(sorted(set(int(h) for h in horizons)))
    data_start = df.index.min().isoformat()
    data_end = df.index.max().isoformat()
    key = _run_key(ticker, interval, data_start, data_end, model_name,
                   horizons_t, step, train_window, bootstrap_n)

    if cache_db is not None and not force_refresh:
        cached = database.read_forecast_backtest(cache_db, key)
        if cached is not None:
            try:
                return pickle.loads(cached)
            except Exception:
                pass  # corrupt entry — fall through and re-compute

    reports = evaluate_horizons(
        df, model_name, horizons_t, step, train_window, bootstrap_n,
        progress_callback=progress_callback,
    )

    if cache_db is not None:
        payload = pickle.dumps(reports, protocol=5)
        database.upsert_forecast_backtest(
            cache_db, key, ticker, interval, data_start, data_end,
            model_name, list(horizons_t), step, train_window, bootstrap_n,
            payload,
        )

    return reports


def compare_models_cached(
    df: pd.DataFrame,
    models: Iterable[str],
    horizons: Iterable[int] = DEFAULT_HORIZONS,
    step: int = 5,
    train_window: int = 252,
    bootstrap_n: int = DEFAULT_BOOTSTRAP_N,
    baseline: str = "naive_drift",
    *,
    ticker: str,
    interval: str,
    cache_db: Path | None = None,
    force_refresh: bool = False,
    progress_callback=None,
) -> ComparisonReport:
    """Like `compare_models` but routes every per-model call through the SQLite cache."""
    models_t = tuple(models)
    horizons_t = tuple(sorted(set(int(h) for h in horizons)))
    if baseline not in models_t:
        models_t = (baseline, *models_t)

    report = ComparisonReport(horizons=horizons_t, models=models_t, baseline=baseline)
    total = len(models_t)
    for i, model_name in enumerate(models_t):
        def cb(stage, frac, _i=i, _name=model_name):
            if progress_callback:
                progress_callback(f"{_name} — {stage}", (_i + frac) / total)
        report.reports[model_name] = evaluate_horizons_cached(
            df, model_name, horizons_t, step, train_window, bootstrap_n,
            ticker=ticker, interval=interval,
            cache_db=cache_db, force_refresh=force_refresh,
            progress_callback=cb,
        )

    baseline_reports = report.reports[baseline]
    for model_name in models_t:
        report.skill_scores[model_name] = {}
        for h in horizons_t:
            rmse_m = report.reports[model_name][h].metrics["rmse"]
            rmse_b = baseline_reports[h].metrics["rmse"]
            report.skill_scores[model_name][h] = skill_score(rmse_m, rmse_b)
    return report
