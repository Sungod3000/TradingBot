"""FRED (Federal Reserve Economic Data) series fetchers.

FRED exposes free CSV downloads at
    https://fred.stlouisfed.org/graph/fredgraph.csv?id=<series_id>
so no API key is needed for the common macro series we care about.

Each fetcher returns a `pd.Series` indexed by date. Caching is left to the
caller for now; a SQLite table in `database.py` is the natural home if /
when call volume grows.
"""

from __future__ import annotations

import io
from datetime import datetime

import pandas as pd
import requests

_FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"

# Common series. Keep this small and useful — add as needed.
SERIES = {
    "fed_funds":      "FEDFUNDS",   # Effective Fed Funds Rate, monthly %
    "cpi":            "CPIAUCSL",   # CPI for all urban consumers, monthly index
    "core_cpi":       "CPILFESL",   # CPI excluding food + energy
    "unemployment":   "UNRATE",     # Unemployment rate %
    "gdp":            "GDP",        # Nominal GDP, quarterly
    "10y_yield":      "DGS10",      # 10-year Treasury constant maturity %
    "2y_yield":       "DGS2",       # 2-year Treasury %
    "yield_curve":    "T10Y2Y",     # 10Y minus 2Y spread (recession proxy)
    "vix":            "VIXCLS",     # VIX (CBOE volatility index)
}


def fetch_series(series_id: str, *, timeout: float = 15.0) -> pd.Series:
    """Download one FRED series as a pandas Series.

    Raises `requests.HTTPError` on non-200 — the caller decides whether to
    retry or surface the error. Empty series come back as an empty pd.Series
    rather than raising.
    """
    url = _FRED_CSV.format(series_id=series_id)
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()

    df = pd.read_csv(io.StringIO(resp.text))
    if df.empty or df.shape[1] < 2:
        return pd.Series(dtype=float, name=series_id)

    date_col, value_col = df.columns[0], df.columns[1]
    df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
    df[value_col] = pd.to_numeric(df[value_col], errors="coerce")
    df = df.dropna(subset=[date_col, value_col]).set_index(date_col)
    return df[value_col].rename(series_id)


def fetch_named(name: str) -> pd.Series:
    """Fetch by the friendly key in `SERIES` (e.g. 'cpi', 'fed_funds')."""
    series_id = SERIES.get(name)
    if series_id is None:
        raise KeyError(f"unknown macro series '{name}'. Known: {list(SERIES)}")
    return fetch_series(series_id)


def inflation_yoy(cpi: pd.Series) -> pd.Series:
    """Year-over-year % change of the CPI series (monthly → YoY)."""
    return (cpi.pct_change(periods=12) * 100.0).rename("inflation_yoy")


def latest(series: pd.Series) -> tuple[pd.Timestamp, float] | None:
    """Return the (date, value) of the most recent non-NaN observation."""
    s = series.dropna()
    if s.empty:
        return None
    return (s.index[-1], float(s.iloc[-1]))
