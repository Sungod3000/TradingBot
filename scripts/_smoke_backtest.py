"""Headless smoke for forecast_backtest.py.

Uses naive_drift (no torch) so this runs in <2s. Verifies:
- evaluate_horizons returns one HorizonReport per requested horizon
- per-horizon metrics + bootstrap CIs are well-formed
- skill score vs self is ~0
- mc_paths produces n_paths columns
- envelope / target_probability shapes line up
- cached round-trip via SQLite returns identical metrics
"""
from __future__ import annotations

import os

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd

import config
import data_loader
import forecast_backtest as fb


def build_test_data() -> pd.DataFrame:
    cfg = config.load()
    print("Loading 5y SPY daily bars from cache...")
    today = pd.Timestamp.today().normalize().date()
    start = today - pd.Timedelta(days=365 * 5).to_pytimedelta()
    df = data_loader.load_ohlcv(
        ticker="SPY", start=str(start), end=str(today),
        interval="1d", provider="yfinance",
        cache_db=Path(cfg["data"]["cache_db_path"]),
        api_key_env=cfg["data"]["alpha_vantage_api_key_env"],
        force_refresh=False,
    )
    print(f"  {len(df)} bars, range {df.index.min().date()} -> {df.index.max().date()}")
    return df


def test_evaluate_horizons(df: pd.DataFrame) -> None:
    horizons = (1, 5, 21)
    reports = fb.evaluate_horizons(
        df, "naive_drift", horizons=horizons,
        step=20, train_window=252, bootstrap_n=200,
    )
    assert set(reports.keys()) == set(horizons), f"got {set(reports.keys())}"
    for h in horizons:
        r = reports[h]
        assert r.horizon == h
        assert len(r.folds) > 0, f"no folds for h={h}"
        for k in ("mae", "rmse", "mape", "dir_acc"):
            assert k in r.metrics
            point, lo, hi = r.metrics_ci[k]
            assert math_safe(point) and math_safe(lo) and math_safe(hi), f"bad CI for {k}: {r.metrics_ci[k]}"
            assert lo <= point <= hi or (lo == hi == point), f"{k}: point {point} outside CI [{lo}, {hi}]"
        assert r.lead_time_mae.shape == (h,)
        # naive_drift has bands -> coverage should be present
        assert r.lead_time_coverage is not None
        assert r.lead_time_coverage.shape == (h,)
    print(f"  [OK]evaluate_horizons: {len(horizons)} horizons, metrics & CIs sane")


def test_compare_models(df: pd.DataFrame) -> None:
    cmp = fb.compare_models(
        df, models=["naive_drift"], horizons=(1, 5),
        step=20, train_window=252, bootstrap_n=100,
    )
    assert cmp.baseline == "naive_drift"
    # naive_drift vs itself -> skill score ~ 0
    for h in (1, 5):
        s = cmp.skill_scores["naive_drift"][h]
        assert abs(s) < 1e-6, f"naive_drift vs itself should be 0, got {s}"
    print("  [OK]compare_models: skill vs self is 0")


def test_mc_paths(df: pd.DataFrame) -> None:
    paths = fb.mc_paths(df, "naive_drift", horizon=5, n_paths=10)
    assert paths.shape == (5, 10), f"expected (5, 10), got {paths.shape}"
    env = fb.path_envelope(paths)
    assert list(env.columns) == ["p05", "p25", "p50", "p75", "p95"]
    assert (env["p05"] <= env["p50"]).all() and (env["p50"] <= env["p95"]).all()
    target = float(df["Close"].iloc[-1])  # at-the-money
    probs = fb.target_probability(paths, target)
    assert probs.shape == (5,)
    assert (probs >= 0).all() and (probs <= 100).all()
    print("  [OK]mc_paths + envelope + target_probability")


def test_historical_paths(df: pd.DataFrame) -> None:
    # IID
    paths_iid = fb.historical_paths(df, horizon=21, n_paths=500, block_size=1, seed=7)
    assert paths_iid.shape == (21, 500), paths_iid.shape
    # Block bootstrap
    paths_block = fb.historical_paths(df, horizon=21, n_paths=500, block_size=10, seed=7)
    assert paths_block.shape == (21, 500), paths_block.shape
    # Both should start near (but not equal to) last close after 1 step
    last_close = float(df["Close"].iloc[-1])
    median_step1_iid = float(paths_iid.iloc[0].median())
    assert 0.7 * last_close < median_step1_iid < 1.3 * last_close, \
        f"IID first-bar median {median_step1_iid} unreasonable vs last_close {last_close}"
    # block bootstrap variance should be in the same ballpark, not orders of magnitude off
    iid_std = float(paths_iid.iloc[-1].std())
    blk_std = float(paths_block.iloc[-1].std())
    assert 0.3 * iid_std < blk_std < 3.0 * iid_std, \
        f"block_std {blk_std} wildly different from iid_std {iid_std}"
    print("  [OK]historical_paths (IID + block bootstrap)")


def test_var_cvar(df: pd.DataFrame) -> None:
    paths = fb.historical_paths(df, horizon=10, n_paths=1000, block_size=1, seed=11)
    vc = fb.var_cvar(paths, alpha=0.05)
    assert list(vc.columns) == ["VaR", "CVaR"]
    assert vc.shape == (10, 2)
    # CVaR is the mean of the bad tail -> must be <= VaR at every lead
    assert (vc["CVaR"] <= vc["VaR"] + 1e-9).all(), "CVaR not <= VaR"
    print("  [OK]var_cvar (CVaR <= VaR at every lead)")


def test_placeholders_raise() -> None:
    empty = pd.DataFrame()
    raised = 0
    for fn, args in [
        (fb.block_bootstrap_metric_ci, ([], 5)),
        (fb.regime_conditional_paths, (empty, "kronos", 5, "bull", 100)),
        (fb.antithetic_paths,           (empty, "kronos", 5, 100)),
        (fb.timesfm_synthetic_paths,    (empty, 5, 100)),
    ]:
        try:
            fn(*args)
        except fb.NotYetImplemented:
            raised += 1
    assert raised == 4, f"expected 4 NotYetImplemented, got {raised}"
    print("  [OK]All 4 placeholder MC techniques raise NotYetImplemented")


def test_sqlite_cache(df: pd.DataFrame) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        cache_db = Path(tmpdir) / "test_cache.sqlite"
        r1 = fb.evaluate_horizons_cached(
            df, "naive_drift", horizons=(1, 5),
            step=20, train_window=252, bootstrap_n=100,
            ticker="SPY", interval="1d", cache_db=cache_db,
        )
        # second call should hit cache and return identical metrics
        r2 = fb.evaluate_horizons_cached(
            df, "naive_drift", horizons=(1, 5),
            step=20, train_window=252, bootstrap_n=100,
            ticker="SPY", interval="1d", cache_db=cache_db,
        )
        for h in (1, 5):
            for k in ("mae", "rmse", "mape", "dir_acc"):
                assert r1[h].metrics[k] == r2[h].metrics[k], f"cache miss for h={h}, k={k}"
    print("  [OK]SQLite cache round-trips identically")


def math_safe(x) -> bool:
    return isinstance(x, (int, float)) and not (np.isnan(x) or np.isinf(x))


def main() -> int:
    df = build_test_data()
    test_evaluate_horizons(df)
    test_compare_models(df)
    test_mc_paths(df)
    test_historical_paths(df)
    test_var_cvar(df)
    test_placeholders_raise()
    test_sqlite_cache(df)
    print("\nAll backtest engine checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
