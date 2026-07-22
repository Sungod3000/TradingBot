"""Smoke test the real Kronos + TimesFM forecasters end-to-end.

Run from project root:
    python scripts/_smoke_forecast_real.py
"""
from __future__ import annotations

import os
# Same preload dance as app.py — see app.py for the full story.
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
try:
    import torch  # noqa: F401
except ImportError:
    pass

import sys
import time
from pathlib import Path

# Allow running from project root or scripts/
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
import data_loader
import forecast


def load_test_data():
    cfg = config.load()
    print("Loading 1 year of SPY daily bars...")
    df = data_loader.load_ohlcv(
        ticker="SPY", start="2025-01-01", end="2025-12-31",
        interval="1d", provider="yfinance",
        cache_db=Path(cfg["data"]["cache_db_path"]),
        api_key_env=cfg["data"]["alpha_vantage_api_key_env"],
        force_refresh=False,
    )
    print(f"  Got {len(df)} bars. Cols: {list(df.columns)}")
    print(f"  Last 3 closes: {df['Close'].tail(3).round(2).tolist()}")
    return df


def smoke(df, model_name: str, horizon: int):
    print(f"\n[{model_name}] horizon={horizon} — first call may download model from HuggingFace.")
    t0 = time.time()
    result = forecast.predict(df, model_name, horizon=horizon)
    dt = time.time() - t0
    print(f"  OK in {dt:.1f}s — model={result.model_name}, n={len(result.predictions)}")
    print(f"  predictions head: {result.predictions.head(3).round(3).tolist()}")
    print(f"  band: lower={result.lower is not None}, upper={result.upper is not None}")
    if result.lower is not None:
        spread = (result.upper - result.lower).abs()
        print(f"  band avg width: {float(spread.mean()):.3f}")
    return result


def main():
    df = load_test_data()
    smoke(df, "naive_drift", horizon=10)
    smoke(df, "kronos", horizon=10)
    smoke(df, "timesfm", horizon=10)
    print("\nAll three forecasters returned non-empty results.")


if __name__ == "__main__":
    main()
