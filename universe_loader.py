"""Index-constituent loaders for the Screener.

Fetches ticker lists from Wikipedia (S&P 500, NASDAQ-100, S&P MidCap 400,
Dow Jones 30, DAX). Free, no API keys — relies on `pandas.read_html` which
needs `lxml` or `html5lib` installed.

Returned tickers are normalized to yfinance format:
  - US class shares: 'BRK.B' → 'BRK-B'
  - DAX members get the '.DE' XETRA suffix appended.

Caching is the UI's job (session_state). This module just fetches.
"""

from __future__ import annotations

import io

import pandas as pd
import requests

# Wikipedia blocks default urllib/pandas UAs — supply a real-browser UA.
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 TradingBot-Research/0.1"
)

# Each entry: Wikipedia URL, candidate ticker column names, yfinance suffix.
_INDEX_SOURCES: dict[str, dict] = {
    "S&P 500": {
        "url": "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
        "ticker_cols": ["Symbol", "Ticker symbol"],
        "suffix": "",
    },
    "NASDAQ-100": {
        "url": "https://en.wikipedia.org/wiki/Nasdaq-100",
        "ticker_cols": ["Ticker", "Symbol"],
        "suffix": "",
    },
    "S&P MidCap 400": {
        "url": "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies",
        "ticker_cols": ["Symbol", "Ticker symbol"],
        "suffix": "",
    },
    "Dow Jones 30": {
        "url": "https://en.wikipedia.org/wiki/Dow_Jones_Industrial_Average",
        "ticker_cols": ["Symbol"],
        "suffix": "",
    },
    "DAX": {
        "url": "https://en.wikipedia.org/wiki/DAX",
        "ticker_cols": ["Ticker", "Symbol"],
        "suffix": ".DE",
    },
}


def available() -> list[str]:
    """Names of supported indices, with 'Custom' first for the UI selectbox."""
    return ["Custom"] + list(_INDEX_SOURCES.keys())


def fetch(index_name: str) -> list[str]:
    """Return yfinance-formatted tickers for the named index.

    'Custom' returns an empty list — the UI keeps its textarea value in that case.
    Raises KeyError for unknown names, RuntimeError if the Wikipedia page
    layout changed and no ticker column was found.
    """
    if index_name == "Custom":
        return []
    src = _INDEX_SOURCES.get(index_name)
    if not src:
        raise KeyError(f"Unknown index '{index_name}'. Use one of {available()}.")

    resp = requests.get(src["url"], headers={"User-Agent": _USER_AGENT}, timeout=20)
    resp.raise_for_status()
    tables = pd.read_html(io.StringIO(resp.text))
    raw = _extract_tickers(tables, src["ticker_cols"])
    if not raw:
        raise RuntimeError(
            f"No ticker column found on Wikipedia page for '{index_name}'. "
            "The page layout may have changed — check the URL manually."
        )

    cleaned = [_clean_ticker(t, src["suffix"]) for t in raw]
    return sorted({t for t in cleaned if t})


def _extract_tickers(tables: list[pd.DataFrame], candidates: list[str]) -> list[str]:
    """Find the first table containing one of the candidate column names."""
    lower_candidates = [c.lower() for c in candidates]
    for tbl in tables:
        cols_lower = [str(c).strip().lower() for c in tbl.columns]
        for cand in lower_candidates:
            if cand in cols_lower:
                idx = cols_lower.index(cand)
                col = tbl.columns[idx]
                return tbl[col].dropna().astype(str).tolist()
    return []


def _clean_ticker(raw: str, suffix: str) -> str:
    """Strip Wikipedia artifacts and normalize for yfinance."""
    t = raw.split("[")[0].strip().upper()  # remove footnote markers like 'AAPL[1]'
    if not t or t in {"NAN", "NONE"}:
        return ""
    if suffix:
        # For indices with a fixed exchange suffix (e.g. .DE for DAX),
        # strip any existing exchange suffix (.PA, .L, etc.) from the source
        # before appending — yfinance only accepts one exchange suffix.
        if "." in t:
            t = t.split(".")[0]
        if not t.endswith(suffix):
            t = t + suffix
    else:
        # US class shares: Wikipedia uses 'BRK.B', yfinance wants 'BRK-B'.
        t = t.replace(".", "-")
    return t
