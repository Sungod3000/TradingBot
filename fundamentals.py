"""Fundamental data loader.

Pulls per-ticker fundamentals from yfinance and normalizes them into a
single dataclass. Missing values are surfaced explicitly via the `missing`
list rather than silently defaulted, so downstream scoring can reason about
data quality.

This module is the only place that knows the yfinance API for fundamentals.
Ratio math lives in `financial_ratios.py`; valuation multiples in
`valuation_metrics.py`.

Caching: when called with `cache_db=Path(...)`, results round-trip through
the `fundamentals_cache` SQLite table (see `database.py`). Important for
large screens — re-fetching 500 tickers from yfinance on every screen run
would take ~10 minutes; cached re-runs are sub-second.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

import pandas as pd
import yfinance as yf

import database
import financial_ratios as fr
import valuation_metrics as vm


@dataclass
class Fundamentals:
    """Per-ticker fundamental snapshot.

    All numeric fields are `float | None`. `None` means we tried to fetch
    the value but the source didn't provide it; the field name is also
    appended to `missing` so callers can distinguish "no data" from "zero".
    """

    ticker: str
    pe: float | None = None
    peg: float | None = None
    revenue_growth_yoy: float | None = None
    eps_growth_yoy: float | None = None
    free_cashflow_ttm: float | None = None
    debt_to_equity: float | None = None
    return_on_equity: float | None = None
    operating_margin: float | None = None
    market_cap: float | None = None
    missing: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _safe_get(info: dict, key: str) -> float | None:
    """Pull a numeric field from yfinance `.info`, returning None on miss."""
    val = info.get(key)
    if val is None:
        return None
    try:
        out = float(val)
    except (TypeError, ValueError):
        return None
    if pd.isna(out):
        return None
    return out


def load_fundamentals(
    ticker: str,
    *,
    cache_db: Path | None = None,
    force_refresh: bool = False,
    max_age_hours: int | None = None,
) -> Fundamentals:
    """Fetch and normalize fundamentals for a single ticker.

    When `cache_db` is provided, a previously-fetched snapshot is returned
    if present (and within `max_age_hours` if set). On a cache miss, hits
    yfinance and writes the result back. `force_refresh=True` bypasses the
    cache read but still writes the fresh value.
    """
    if cache_db is not None and not force_refresh:
        cached = database.read_fundamentals(cache_db, ticker, max_age_hours)
        if cached is not None:
            try:
                return Fundamentals(**cached)
            except TypeError:
                # Schema mismatch (e.g. older cached row with extra/missing fields).
                # Fall through to fresh fetch.
                pass

    yf_ticker = yf.Ticker(ticker)
    info = yf_ticker.info or {}

    f = Fundamentals(ticker=ticker)
    f.pe = _safe_get(info, "trailingPE")
    f.peg = _safe_get(info, "pegRatio")
    f.revenue_growth_yoy = _safe_get(info, "revenueGrowth")
    f.eps_growth_yoy = _safe_get(info, "earningsGrowth")
    f.return_on_equity = _safe_get(info, "returnOnEquity")
    f.operating_margin = _safe_get(info, "operatingMargins")
    f.market_cap = _safe_get(info, "marketCap")

    # Some fields are best computed from the statements rather than .info,
    # because .info is missing for many tickers (especially non-US).
    f.free_cashflow_ttm = fr.free_cashflow_ttm(yf_ticker)
    if f.free_cashflow_ttm is None:
        # .info exposes 'freeCashflow' as a fallback for large caps.
        f.free_cashflow_ttm = _safe_get(info, "freeCashflow")

    f.debt_to_equity = fr.debt_to_equity(yf_ticker)
    if f.debt_to_equity is None:
        # .info reports debtToEquity as a percentage (e.g. 120 = 1.2). Normalize.
        raw = _safe_get(info, "debtToEquity")
        f.debt_to_equity = raw / 100.0 if raw is not None else None

    # Re-scan after fills so `missing` reflects the final state.
    for name in (
        "pe", "peg", "revenue_growth_yoy", "eps_growth_yoy",
        "free_cashflow_ttm", "debt_to_equity", "return_on_equity",
        "operating_margin", "market_cap",
    ):
        if getattr(f, name) is None:
            f.missing.append(name)

    if cache_db is not None:
        try:
            database.upsert_fundamentals(cache_db, ticker, f.to_dict())
        except Exception:  # noqa: BLE001 — caching is best-effort
            pass

    return f


def load_many(
    tickers: list[str],
    *,
    cache_db: Path | None = None,
    force_refresh: bool = False,
) -> dict[str, Fundamentals]:
    """Batch helper. No parallelism yet — yfinance throttles aggressively."""
    return {
        t: load_fundamentals(t, cache_db=cache_db, force_refresh=force_refresh)
        for t in tickers
    }


def to_frame(funds: dict[str, Fundamentals]) -> pd.DataFrame:
    """Pivot a dict of Fundamentals into a flat DataFrame for tables / export."""
    rows = []
    for t, f in funds.items():
        d = f.to_dict()
        d["missing_count"] = len(d.pop("missing"))
        rows.append(d)
    return pd.DataFrame(rows).set_index("ticker")


# Re-export valuation helpers so callers can do `fundamentals.fair_value_pe(...)`
# without an extra import. Keeps the public surface compact.
fair_value_pe = vm.fair_value_pe
peg_band = vm.peg_band
