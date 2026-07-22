"""Pure ratio math + yfinance statement extractors.

Functions here either:
- take a yfinance Ticker and return a single float / None, or
- take raw numbers and compute a derived ratio.

No caching, no UI, no scoring. Just math.
"""

from __future__ import annotations

import pandas as pd
import yfinance as yf


def _latest_value(df: pd.DataFrame | None, candidate_rows: list[str]) -> float | None:
    """Return the most recent column's value for the first matching row label.

    yfinance returns financial statements as DataFrames with metric labels as
    index and period-end dates as columns. The row label set is not stable
    across versions, so we try multiple candidates.
    """
    if df is None or df.empty:
        return None
    for row in candidate_rows:
        if row in df.index:
            series = df.loc[row].dropna()
            if not series.empty:
                try:
                    return float(series.iloc[0])
                except (TypeError, ValueError):
                    return None
    return None


def free_cashflow_ttm(t: yf.Ticker) -> float | None:
    """Most recent reported free cash flow.

    Caveat: yfinance's `cashflow` frame is annual; for true TTM we'd need
    `quarterly_cashflow` and a rolling 4-quarter sum. Left as a follow-up;
    the annual figure is "close enough" for screening today.
    """
    cf = getattr(t, "cashflow", None)
    return _latest_value(cf, ["Free Cash Flow", "FreeCashFlow"])


def debt_to_equity(t: yf.Ticker) -> float | None:
    """Total Debt / Total Stockholder Equity from the latest balance sheet."""
    bs = getattr(t, "balance_sheet", None)
    debt = _latest_value(bs, ["Total Debt", "Long Term Debt"])
    equity = _latest_value(bs, ["Stockholders Equity", "Total Stockholder Equity"])
    if debt is None or equity is None or equity == 0:
        return None
    return debt / equity


def net_debt_to_ebitda(t: yf.Ticker) -> float | None:
    """Net Debt / EBITDA. Returns None if EBITDA missing or non-positive."""
    bs = getattr(t, "balance_sheet", None)
    fin = getattr(t, "financials", None)
    debt = _latest_value(bs, ["Total Debt", "Long Term Debt"])
    cash = _latest_value(bs, ["Cash And Cash Equivalents", "Cash"])
    ebitda = _latest_value(fin, ["EBITDA", "Ebitda"])
    if debt is None or ebitda is None or ebitda <= 0:
        return None
    net_debt = debt - (cash or 0.0)
    return net_debt / ebitda


def operating_margin(revenue: float | None, operating_income: float | None) -> float | None:
    if revenue is None or operating_income is None or revenue == 0:
        return None
    return operating_income / revenue


def return_on_equity(net_income: float | None, equity: float | None) -> float | None:
    if net_income is None or equity is None or equity == 0:
        return None
    return net_income / equity


def revenue_cagr(revenues: list[float], years: int) -> float | None:
    """Compound annual growth rate over `years` periods.

    `revenues` should be ordered oldest → newest. Returns None if any value
    is missing, non-positive, or the period is too short.
    """
    if not revenues or len(revenues) <= years or years <= 0:
        return None
    start, end = revenues[-years - 1], revenues[-1]
    if start is None or end is None or start <= 0 or end <= 0:
        return None
    return (end / start) ** (1.0 / years) - 1.0
