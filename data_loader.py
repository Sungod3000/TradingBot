"""Data provider adapters with SQLite caching.

Providers are interchangeable. Each must return a DataFrame indexed by
DatetimeIndex with columns [Open, High, Low, Close, Volume]. The public
entrypoint is `load_ohlcv()` which transparently caches via database.py.
"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf

from database import read_bars, upsert_bars


def _normalize(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    cols = ["Open", "High", "Low", "Close", "Volume"]
    out = df[cols].dropna().copy()
    out.index = pd.to_datetime(out.index)
    out.index.name = "Date"
    return out


def fetch_yfinance(ticker: str, start: str, end: str, interval: str) -> pd.DataFrame:
    raw = yf.download(
        ticker,
        start=start,
        end=end,
        interval=interval,
        auto_adjust=False,
        progress=False,
    )
    if raw.empty:
        raise ValueError(f"yfinance returned no data for {ticker} ({start}..{end}, {interval})")
    return _normalize(raw)


def fetch_alpha_vantage(ticker: str, api_key: str) -> pd.DataFrame:
    """Alpha Vantage daily-adjusted. Always returns the full history available."""
    url = "https://www.alphavantage.co/query"
    params = {
        "function": "TIME_SERIES_DAILY_ADJUSTED",
        "symbol": ticker,
        "outputsize": "full",
        "apikey": api_key,
    }
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    payload = resp.json()

    if "Note" in payload:
        raise RuntimeError(payload["Note"])
    if "Error Message" in payload:
        raise RuntimeError(payload["Error Message"])

    series_key = next((k for k in payload if "Time Series" in k), None)
    if not series_key:
        raise RuntimeError(f"Unexpected Alpha Vantage response keys: {list(payload)}")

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
    return _normalize(df)


def load_ohlcv(
    ticker: str,
    start: str,
    end: str,
    interval: str,
    provider: str,
    cache_db: Path,
    api_key_env: str = "ALPHAVANTAGE_API_KEY",
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Load OHLCV bars, caching across calls.

    Cache strategy is intentionally simple: if the requested window is fully
    covered by what we already have on disk and force_refresh is False, serve
    from cache. Otherwise re-download the window and upsert.
    """
    provider = provider.lower()

    if not force_refresh:
        cached = read_bars(cache_db, provider, ticker, interval, start, end)
        if not cached.empty:
            return cached

    if provider == "yfinance":
        fresh = fetch_yfinance(ticker, start, end, interval)
    elif provider == "alphavantage":
        api_key = os.getenv(api_key_env)
        if not api_key:
            raise RuntimeError(f"Environment variable {api_key_env} is not set.")
        fresh = fetch_alpha_vantage(ticker, api_key)
        fresh = fresh.loc[(fresh.index >= start) & (fresh.index < end)]
    else:
        raise ValueError(f"Unsupported provider: {provider}")

    upsert_bars(cache_db, provider, ticker, interval, fresh)
    return fresh
