"""Google Trends signals via pytrends.

Three layers, mirroring data_loader.py:
- fetch_trends: raw pytrends call, no caching
- load_trends:  resolves keyword-set name, reads cache, fetches missing, upserts
- trends_signal: aggregates a keyword set into one Series aligned to OHLCV index
"""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
from pytrends.request import TrendReq

import config
from database import read_trends, upsert_trends


# pytrends caps payloads at 5 keywords per request
_PYTRENDS_BATCH_SIZE = 5


def _timeframe(start: str, end: str) -> str:
    """pytrends accepts 'YYYY-MM-DD YYYY-MM-DD' as a custom timeframe."""
    return f"{start} {end}"


def fetch_trends(
    keywords: list[str],
    start: str,
    end: str,
    geo: str = "",
    rate_limit_sleep_sec: float = 1.0,
) -> pd.DataFrame:
    """Fetch interest-over-time for one or more keywords.

    Returns a DataFrame indexed by Date with one column per keyword (interest 0-100).
    Batches calls to respect pytrends' 5-keyword-per-request limit.
    """
    if not keywords:
        return pd.DataFrame()

    pytrends = TrendReq(hl="en-US", tz=0)
    frames: list[pd.DataFrame] = []

    for i in range(0, len(keywords), _PYTRENDS_BATCH_SIZE):
        batch = keywords[i : i + _PYTRENDS_BATCH_SIZE]
        pytrends.build_payload(batch, timeframe=_timeframe(start, end), geo=geo)
        df = pytrends.interest_over_time()
        if df.empty:
            continue
        if "isPartial" in df.columns:
            df = df.drop(columns=["isPartial"])
        frames.append(df)
        if i + _PYTRENDS_BATCH_SIZE < len(keywords):
            time.sleep(rate_limit_sleep_sec)

    if not frames:
        return pd.DataFrame()

    out = pd.concat(frames, axis=1)
    out.index.name = "Date"
    return out


def load_trends(
    keyword_set: str,
    start: str,
    end: str,
    cache_db: Path,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Load a keyword set's trends with SQLite caching."""
    cfg = config.load()
    sets = cfg["signals"]["keyword_sets"]
    if keyword_set not in sets:
        raise KeyError(f"Unknown keyword set: {keyword_set!r}. Known: {list(sets)}")
    keywords = sets[keyword_set]
    geo = cfg["signals"]["trends"]["geo"]
    sleep = cfg["signals"]["trends"]["rate_limit_sleep_sec"]

    if not force_refresh:
        cached = read_trends(cache_db, keywords, geo, start, end)
        if not cached.empty and set(keywords).issubset(set(cached.columns)):
            return cached[keywords]

    fresh = fetch_trends(keywords, start, end, geo=geo, rate_limit_sleep_sec=sleep)
    if fresh.empty:
        raise RuntimeError(
            f"pytrends returned no data for {keyword_set!r} ({start}..{end}, geo={geo!r})"
        )

    for kw in fresh.columns:
        upsert_trends(cache_db, kw, geo, fresh[kw])

    return fresh[keywords] if set(keywords).issubset(fresh.columns) else fresh


def trends_signal(
    keyword_set: str,
    ohlcv_index: pd.DatetimeIndex,
    cache_db: Path,
    agg: str = "mean",
) -> pd.Series:
    """Composite trend signal aligned to an OHLCV DatetimeIndex.

    `agg` is one of: 'mean', 'sum', 'max'. Reindexes with forward-fill so the
    signal is defined on every OHLCV bar even if Trends returns weekly data.
    """
    start = ohlcv_index.min().strftime("%Y-%m-%d")
    end = (ohlcv_index.max() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    df = load_trends(keyword_set, start, end, cache_db)

    if agg == "mean":
        composite = df.mean(axis=1)
    elif agg == "sum":
        composite = df.sum(axis=1)
    elif agg == "max":
        composite = df.max(axis=1)
    else:
        raise ValueError(f"Unsupported agg: {agg!r}")

    composite.name = f"trends_{keyword_set}_{agg}"
    return composite.reindex(ohlcv_index, method="ffill")
