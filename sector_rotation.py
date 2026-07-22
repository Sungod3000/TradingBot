"""Sector-ETF relative-strength snapshot.

Compares the trailing performance of each US sector ETF to the broad
market (default: SPY). Output is a small DataFrame ranked by relative
performance — feeds the macro context module and, eventually, the
sector-tilt component of the score.
"""

from __future__ import annotations

from typing import Callable

import pandas as pd

OhlcvLoader = Callable[..., pd.DataFrame]

# State Street sector SPDRs — broad coverage, liquid, free OHLCV from yfinance.
SECTOR_ETFS: dict[str, str] = {
    "XLK":  "Technology",
    "XLF":  "Financials",
    "XLE":  "Energy",
    "XLV":  "Health Care",
    "XLY":  "Consumer Discretionary",
    "XLP":  "Consumer Staples",
    "XLI":  "Industrials",
    "XLB":  "Materials",
    "XLU":  "Utilities",
    "XLRE": "Real Estate",
    "XLC":  "Communication Services",
}


def _trailing_return(close: pd.Series, days: int) -> float | None:
    s = close.dropna()
    if len(s) < days + 1:
        return None
    return float(s.iloc[-1] / s.iloc[-days - 1] - 1.0)


def relative_strength(
    *,
    load_fn: OhlcvLoader,
    benchmark: str = "SPY",
    lookback_days: int = 63,
    start: str,
    end: str,
) -> pd.DataFrame:
    """Trailing return of each sector ETF minus the benchmark.

    `lookback_days=63` ≈ 3 trading months. Sorted descending so the
    strongest sectors are at the top. `load_fn` is the same OHLCV-fetching
    callable the screener uses — provider/cache plumbing stays in the UI.
    """
    bench = load_fn(ticker=benchmark, start=start, end=end, interval="1d")
    bench_ret = _trailing_return(bench["Close"], lookback_days)

    rows = []
    for etf, name in SECTOR_ETFS.items():
        try:
            df = load_fn(ticker=etf, start=start, end=end, interval="1d")
        except Exception:  # noqa: BLE001
            rows.append({"etf": etf, "sector": name, "ret": None, "rel": None})
            continue
        ret = _trailing_return(df["Close"], lookback_days)
        rel = None if (ret is None or bench_ret is None) else ret - bench_ret
        rows.append({"etf": etf, "sector": name, "ret": ret, "rel": rel})

    return (
        pd.DataFrame(rows)
        .set_index("etf")
        .sort_values("rel", ascending=False, na_position="last")
    )
