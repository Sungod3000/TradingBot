"""Minimal rule-based equity research pipeline.

Loads OHLCV bars, computes RSI/MACD/MA indicators, and runs three analyses:
  1. Baseline backtest
  2. Walk-forward validation via sklearn TimeSeriesSplit
  3. Monte Carlo stress test via backtesting.lib.random_ohlc_data

Outputs are written as CSVs under ./outputs/.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests
import talib
import yfinance as yf
from backtesting import Backtest, Strategy
from backtesting.lib import random_ohlc_data
from sklearn.model_selection import TimeSeriesSplit


def load_config(path: str = "config.json") -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def download_yfinance(symbol: str, start: str, end: str, interval: str) -> pd.DataFrame:
    df = yf.download(
        symbol,
        start=start,
        end=end,
        interval=interval,
        auto_adjust=False,
        progress=False,
    )
    if df.empty:
        raise ValueError(f"No yfinance data returned for {symbol}.")
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    cols = ["Open", "High", "Low", "Close", "Volume"]
    df = df[cols].dropna().copy()
    df.index = pd.to_datetime(df.index)
    return df


def download_alpha_vantage_daily(symbol: str, api_key: str) -> pd.DataFrame:
    url = "https://www.alphavantage.co/query"
    params = {
        "function": "TIME_SERIES_DAILY_ADJUSTED",
        "symbol": symbol,
        "outputsize": "full",
        "apikey": api_key,
    }
    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()
    payload = response.json()

    if "Note" in payload:
        raise RuntimeError(payload["Note"])
    if "Error Message" in payload:
        raise RuntimeError(payload["Error Message"])

    series_key = next((k for k in payload.keys() if "Time Series" in k), None)
    if not series_key:
        raise RuntimeError(f"Unexpected Alpha Vantage response keys: {list(payload.keys())}")

    rows = []
    for date_str, values in payload[series_key].items():
        rows.append(
            {
                "Date": pd.to_datetime(date_str),
                "Open": float(values["1. open"]),
                "High": float(values["2. high"]),
                "Low": float(values["3. low"]),
                "Close": float(values["4. close"]),
                "Volume": float(values["6. volume"]),
            }
        )

    df = pd.DataFrame(rows).sort_values("Date").set_index("Date")
    return df[["Open", "High", "Low", "Close", "Volume"]].dropna().copy()


def load_data(cfg: dict[str, Any]) -> pd.DataFrame:
    source = cfg["data"]["source"].lower()
    symbol = cfg["data"]["symbol"]

    if source == "yfinance":
        return download_yfinance(
            symbol=symbol,
            start=cfg["data"]["start"],
            end=cfg["data"]["end"],
            interval=cfg["data"]["interval"],
        )

    if source == "alphavantage":
        env_key_name = cfg["data"]["alpha_vantage_api_key_env"]
        api_key = os.getenv(env_key_name)
        if not api_key:
            raise RuntimeError(f"Environment variable {env_key_name} is not set.")
        return download_alpha_vantage_daily(symbol=symbol, api_key=api_key)

    raise ValueError(f"Unsupported source: {source}")


def add_indicators(df: pd.DataFrame, ind_cfg: dict[str, Any]) -> pd.DataFrame:
    out = df.copy()

    close = out["Close"].astype(float)
    out["RSI"] = talib.RSI(close, timeperiod=ind_cfg["rsi_period"])

    macd, macd_signal, macd_hist = talib.MACD(
        close,
        fastperiod=ind_cfg["macd_fast"],
        slowperiod=ind_cfg["macd_slow"],
        signalperiod=ind_cfg["macd_signal"],
    )
    out["MACD"] = macd
    out["MACD_SIGNAL"] = macd_signal
    out["MACD_HIST"] = macd_hist

    out["MA_FAST"] = talib.SMA(close, timeperiod=ind_cfg["ma_fast"])
    out["MA_SLOW"] = talib.SMA(close, timeperiod=ind_cfg["ma_slow"])

    return out.dropna().copy()


class RuleBasedStrategy(Strategy):
    entry_rsi = 55
    exit_rsi = 45
    long_only = True

    def init(self) -> None:
        # Indicators are precomputed and attached as DataFrame columns,
        # so nothing to register here. Required by Backtesting.py's API.
        return

    def next(self) -> None:
        vals = [
            self.data.RSI[-1],
            self.data.MACD[-1],
            self.data.MACD_SIGNAL[-1],
            self.data.MA_FAST[-1],
            self.data.MA_SLOW[-1],
            self.data.Close[-1],
        ]
        if any(pd.isna(v) for v in vals):
            return

        long_entry = (
            self.data.Close[-1] > self.data.MA_FAST[-1] > self.data.MA_SLOW[-1]
            and self.data.RSI[-1] >= self.entry_rsi
            and self.data.MACD[-1] > self.data.MACD_SIGNAL[-1]
        )

        long_exit = (
            self.data.Close[-1] < self.data.MA_FAST[-1]
            or self.data.RSI[-1] <= self.exit_rsi
            or self.data.MACD[-1] < self.data.MACD_SIGNAL[-1]
        )

        if not self.position:
            if long_entry:
                self.buy()
        else:
            if long_exit:
                self.position.close()


def configure_strategy(cfg: dict[str, Any]) -> None:
    RuleBasedStrategy.entry_rsi = cfg["rules"]["entry_rsi"]
    RuleBasedStrategy.exit_rsi = cfg["rules"]["exit_rsi"]
    RuleBasedStrategy.long_only = cfg["rules"]["long_only"]


def run_backtest(df: pd.DataFrame, cfg: dict[str, Any]) -> pd.Series:
    configure_strategy(cfg)

    bt = Backtest(
        df,
        RuleBasedStrategy,
        cash=cfg["backtest"]["cash"],
        commission=cfg["backtest"]["commission"],
        trade_on_close=cfg["backtest"]["trade_on_close"],
        exclusive_orders=cfg["backtest"]["exclusive_orders"],
        finalize_trades=True,
    )
    return bt.run()


def extract_metrics(stats: pd.Series, label: str) -> dict[str, Any]:
    def _safe(value: Any) -> float:
        try:
            f = float(value)
        except (TypeError, ValueError):
            return float("nan")
        return f if np.isfinite(f) else float("nan")

    return {
        "label": label,
        "return_pct": _safe(stats.get("Return [%]")),
        "sharpe": _safe(stats.get("Sharpe Ratio")),
        "max_drawdown_pct": _safe(stats.get("Max. Drawdown [%]")),
        "trade_count": int(stats.get("# Trades", 0) or 0),
        "win_rate_pct": _safe(stats.get("Win Rate [%]")),
    }


def run_walk_forward(df_with_indicators: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
    splitter = TimeSeriesSplit(n_splits=cfg["validation"]["n_splits"])
    rows = []

    for fold_no, (_, test_idx) in enumerate(splitter.split(df_with_indicators), start=1):
        fold_df = df_with_indicators.iloc[test_idx].copy()
        stats = run_backtest(fold_df, cfg)
        rows.append(extract_metrics(stats, f"fold_{fold_no}"))

    return pd.DataFrame(rows)


def run_stress_test(raw_df: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
    st_cfg = cfg["stress_test"]
    rows = []

    # random_ohlc_data uses pandas .sample(random_state=...) internally; if we
    # pass a fixed integer seed it returns the SAME shuffle on every next() call.
    # Seed numpy's global RNG instead so each iteration draws a fresh sample
    # while the whole run remains reproducible.
    np.random.seed(st_cfg["random_state"])

    generator = random_ohlc_data(
        raw_df[["Open", "High", "Low", "Close", "Volume"]],
        frac=1.0,
        random_state=None,
    )

    for i in range(st_cfg["n_runs"]):
        simulated = next(generator)
        simulated = add_indicators(simulated, cfg["indicators"])
        if simulated.empty:
            continue
        stats = run_backtest(simulated, cfg)
        rows.append(extract_metrics(stats, f"mc_{i + 1}"))

    return pd.DataFrame(rows)


def main() -> None:
    config_path = sys.argv[1] if len(sys.argv) > 1 else "config.json"
    cfg = load_config(config_path)

    print(f"[1/5] Loading data for {cfg['data']['symbol']} from {cfg['data']['source']}...")
    raw_df = load_data(cfg)
    print(f"      {len(raw_df)} rows from {raw_df.index.min().date()} to {raw_df.index.max().date()}")

    print("[2/5] Computing indicators (RSI, MACD, MA fast/slow)...")
    model_df = add_indicators(raw_df, cfg["indicators"])
    print(f"      {len(model_df)} rows usable after warm-up")

    outputs = Path("outputs")
    outputs.mkdir(exist_ok=True)

    print("[3/5] Running baseline backtest...")
    base_stats = run_backtest(model_df, cfg)
    base_metrics = pd.DataFrame([extract_metrics(base_stats, "base")])

    print(f"[4/5] Running walk-forward validation ({cfg['validation']['n_splits']} folds)...")
    wf_metrics = run_walk_forward(model_df, cfg)

    print(f"[5/5] Running Monte Carlo stress test ({cfg['stress_test']['n_runs']} runs)...")
    mc_metrics = run_stress_test(raw_df, cfg)

    base_metrics.to_csv(outputs / "base_metrics.csv", index=False)
    wf_metrics.to_csv(outputs / "walk_forward_metrics.csv", index=False)
    mc_metrics.to_csv(outputs / "stress_test_metrics.csv", index=False)

    print("\nBASE METRICS")
    print(base_metrics.to_string(index=False))

    print("\nWALK-FORWARD SUMMARY")
    print(wf_metrics.describe().round(3).to_string())

    print("\nSTRESS-TEST SUMMARY")
    print(mc_metrics.describe().round(3).to_string())

    print("\nSaved:")
    print(f"  {outputs / 'base_metrics.csv'}")
    print(f"  {outputs / 'walk_forward_metrics.csv'}")
    print(f"  {outputs / 'stress_test_metrics.csv'}")


if __name__ == "__main__":
    main()
