"""Per-ticker sub-score calculators + final weighted aggregation.

Every final score is built from `ScoreComponent` rows so the UI can show
*why* a ticker scored what it scored. There is no blackbox total here —
that is a hard project rule (see ARCHITECTURE.md cross-cutting rules).

Sub-scores map 1:1 to source modules:
- fundamental_score   → Module 3 (Fundamentals)
- technical_score     → Module 4 (Technical)
- sentiment_score     → Module 7 (Sentiment)
- macro_score         → Module 8 (Macro)
- risk_score          → cross-module (volatility, drawdown, debt)

Each sub-score returns a value in [0, 1] where higher is "better".
Components inside the sub-score carry the raw inputs so the UI can show
the math, not just the result.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import numpy as np
import pandas as pd

from fundamentals import Fundamentals


@dataclass
class ScoreComponent:
    name: str
    raw: float | None
    weight: float
    score: float           # normalized to [0, 1]
    note: str = ""

    @property
    def contribution(self) -> float:
        return self.weight * self.score


@dataclass
class TickerScore:
    ticker: str
    components: list[ScoreComponent] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    @property
    def final(self) -> float:
        """Weighted average of components, ignoring zero-weight rows."""
        weighted = sum(c.contribution for c in self.components)
        total_w = sum(c.weight for c in self.components if c.raw is not None)
        return weighted / total_w if total_w > 0 else 0.0

    def explain(self) -> pd.DataFrame:
        """Tidy DataFrame for UI: one row per component, with contribution."""
        return pd.DataFrame(
            [
                {
                    "component": c.name,
                    "raw": c.raw,
                    "weight": c.weight,
                    "score": c.score,
                    "contribution": c.contribution,
                    "note": c.note,
                }
                for c in self.components
            ]
        )


# ----- helpers -----------------------------------------------------------

def _clip01(x: float) -> float:
    return float(max(0.0, min(1.0, x)))


def _linear(value: float | None, low: float, high: float) -> float:
    """Linearly map `value` from [low, high] → [0, 1]. Clipped at the ends."""
    if value is None:
        return 0.0
    if high == low:
        return 0.5
    return _clip01((value - low) / (high - low))


def _reverse_linear(value: float | None, low: float, high: float) -> float:
    """Same as `_linear` but lower raw = higher score (e.g. for D/E)."""
    return 1.0 - _linear(value, low, high)


# ----- sub-scores --------------------------------------------------------

def fundamental_score(fund: Fundamentals, weights: dict | None = None) -> ScoreComponent:
    """Composite of growth + cashflow + leverage + profitability.

    `weights` defaults are sensible starting points but every threshold is
    deliberately exposed so the user can argue with them.
    """
    w = weights or {}
    parts: list[tuple[str, float | None, float, float]] = [
        # (name, raw, weight, normalized score in [0,1])
        ("revenue_growth_yoy", fund.revenue_growth_yoy, w.get("revenue_growth", 1.0),
            _linear(fund.revenue_growth_yoy, 0.0, 0.30)),
        ("eps_growth_yoy", fund.eps_growth_yoy, w.get("eps_growth", 1.0),
            _linear(fund.eps_growth_yoy, 0.0, 0.30)),
        ("operating_margin", fund.operating_margin, w.get("margin", 1.0),
            _linear(fund.operating_margin, 0.0, 0.30)),
        ("return_on_equity", fund.return_on_equity, w.get("roe", 1.0),
            _linear(fund.return_on_equity, 0.0, 0.25)),
        ("debt_to_equity", fund.debt_to_equity, w.get("debt", 1.0),
            _reverse_linear(fund.debt_to_equity, 0.0, 2.0)),
        ("free_cashflow_ttm", fund.free_cashflow_ttm, w.get("fcf", 1.0),
            1.0 if (fund.free_cashflow_ttm or 0) > 0 else 0.0),
    ]
    sub_components = [
        ScoreComponent(name=n, raw=raw, weight=wt, score=s)
        for (n, raw, wt, s) in parts
    ]
    total_w = sum(c.weight for c in sub_components if c.raw is not None)
    total_c = sum(c.contribution for c in sub_components)
    final = total_c / total_w if total_w > 0 else 0.0

    return ScoreComponent(
        name="fundamental",
        raw=final,
        weight=1.0,
        score=final,
        note=f"{len(fund.missing)} field(s) missing" if fund.missing else "all fields present",
    )


def technical_score(ohlcv: pd.DataFrame) -> ScoreComponent:
    """Trend + momentum composite.

    MVP version: uses position vs. SMA200, SMA50 vs. SMA200, and RSI in a
    neutral band as proxies. Deliberately simple — refine when there's
    backtested justification.
    """
    if ohlcv is None or len(ohlcv) < 200:
        return ScoreComponent("technical", raw=None, weight=1.0, score=0.0,
                              note="insufficient bars (need >= 200)")

    close = ohlcv["Close"].astype(float)
    sma50 = close.rolling(50).mean().iloc[-1]
    sma200 = close.rolling(200).mean().iloc[-1]
    last = float(close.iloc[-1])

    above_200 = 1.0 if last > sma200 else 0.0
    trend = 1.0 if sma50 > sma200 else 0.0
    # Rough momentum: 1-month return clipped to [-20%, +20%] and rescaled.
    one_month_ret = float(close.iloc[-1] / close.iloc[-21] - 1.0) if len(close) > 21 else 0.0
    momentum = _linear(one_month_ret, -0.20, 0.20)

    score = (above_200 + trend + momentum) / 3.0
    return ScoreComponent(
        name="technical",
        raw=score,
        weight=1.0,
        score=score,
        note=f"close>SMA200={bool(above_200)}, SMA50>SMA200={bool(trend)}, mom={one_month_ret:.1%}",
    )


def sentiment_score(score_0_1: float | None, note: str = "") -> ScoreComponent:
    """Wrap a pre-computed sentiment value (e.g. from `sentiment.py`)."""
    if score_0_1 is None:
        return ScoreComponent("sentiment", raw=None, weight=1.0, score=0.0,
                              note="no sentiment data")
    return ScoreComponent("sentiment", raw=score_0_1, weight=1.0,
                          score=_clip01(score_0_1), note=note)


def macro_score(regime_label: str) -> ScoreComponent:
    """Coarse macro tilt from `macro_context.snapshot().label`."""
    mapping = {"risk-on": 1.0, "mixed": 0.5, "risk-off": 0.0, "unknown": 0.5}
    s = mapping.get(regime_label, 0.5)
    return ScoreComponent("macro", raw=s, weight=1.0, score=s, note=f"regime={regime_label}")


def risk_score(ohlcv: pd.DataFrame, fund: Fundamentals | None = None) -> ScoreComponent:
    """Volatility + leverage. Higher score = lower risk.

    Open decision: should risk also incorporate position-sizing context
    (current drawdown, beta vs. benchmark)? Left out for the MVP version.
    """
    if ohlcv is None or len(ohlcv) < 60:
        return ScoreComponent("risk", raw=None, weight=1.0, score=0.5,
                              note="insufficient bars")

    returns = ohlcv["Close"].pct_change().dropna()
    annualized_vol = float(returns.std() * np.sqrt(252))
    # Vol in [10%, 60%] mapped to score in [1, 0].
    vol_score = _reverse_linear(annualized_vol, 0.10, 0.60)
    de = fund.debt_to_equity if fund else None
    debt_score = _reverse_linear(de, 0.0, 2.0) if de is not None else 0.5

    final = (vol_score + debt_score) / 2.0
    return ScoreComponent(
        name="risk", raw=final, weight=1.0, score=final,
        note=f"ann_vol={annualized_vol:.1%}, D/E={de}",
    )


# ----- aggregator --------------------------------------------------------

def score_ticker(
    ticker: str,
    *,
    fund: Fundamentals | None,
    ohlcv: pd.DataFrame | None,
    sentiment: float | None,
    regime_label: str,
    weights: dict | None = None,
) -> TickerScore:
    """Build a TickerScore from the per-module inputs.

    `weights` keys: 'fundamental', 'technical', 'sentiment', 'macro', 'risk'.
    Missing weights default to 1.0; missing inputs are recorded.
    """
    weights = weights or {}
    components: list[ScoreComponent] = []
    missing: list[str] = []

    if fund is not None:
        c = fundamental_score(fund, weights.get("fundamental_weights"))
        c.weight = weights.get("fundamental", 1.0)
        components.append(c)
    else:
        missing.append("fundamentals")

    if ohlcv is not None and not ohlcv.empty:
        c = technical_score(ohlcv)
        c.weight = weights.get("technical", 1.0)
        components.append(c)
        rc = risk_score(ohlcv, fund)
        rc.weight = weights.get("risk", 1.0)
        components.append(rc)
    else:
        missing.extend(["technical", "risk"])

    sc = sentiment_score(sentiment)
    sc.weight = weights.get("sentiment", 0.5)
    components.append(sc)
    if sentiment is None:
        missing.append("sentiment")

    mc = macro_score(regime_label)
    mc.weight = weights.get("macro", 0.5)
    components.append(mc)

    return TickerScore(ticker=ticker, components=components, missing=missing)


def score_many(rows: Iterable[dict], weights: dict | None = None) -> list[TickerScore]:
    """Convenience: `rows` is an iterable of dicts with the inputs to `score_ticker`."""
    return [score_ticker(**r, weights=weights) for r in rows]
