"""Atomic screening rules.

Each rule is a pure function: it takes the data it needs (a `Fundamentals`
object, an OHLCV frame, or both) plus its thresholds and returns
`(passed: bool, note: str)`.

Rules that are still `needs_operationalization` raise `NotImplementedError`
with a comment naming the open decision — they're listed here so the
orchestrator can discover them but never silently default to "pass".
"""

from __future__ import annotations

import pandas as pd

from fundamentals import Fundamentals

RuleResult = tuple[bool, str]


# ----- fundamental rules --------------------------------------------------

def revenue_growth(fund: Fundamentals, min_pct: float) -> RuleResult:
    """Revenue YoY growth must be >= `min_pct` (e.g. 0.10 = 10%)."""
    if fund.revenue_growth_yoy is None:
        return (False, "revenue_growth_yoy missing")
    passed = fund.revenue_growth_yoy >= min_pct
    return (passed, f"revenue_growth={fund.revenue_growth_yoy:.1%} vs >= {min_pct:.0%}")


def eps_growth(fund: Fundamentals, min_pct: float) -> RuleResult:
    if fund.eps_growth_yoy is None:
        return (False, "eps_growth_yoy missing")
    passed = fund.eps_growth_yoy >= min_pct
    return (passed, f"eps_growth={fund.eps_growth_yoy:.1%} vs >= {min_pct:.0%}")


def positive_free_cashflow(fund: Fundamentals) -> RuleResult:
    if fund.free_cashflow_ttm is None:
        return (False, "free_cashflow missing")
    passed = fund.free_cashflow_ttm > 0
    return (passed, f"FCF={fund.free_cashflow_ttm:,.0f}")


def debt_below(fund: Fundamentals, max_de: float) -> RuleResult:
    """Debt/Equity below threshold (e.g. max_de=1.0)."""
    if fund.debt_to_equity is None:
        return (False, "debt_to_equity missing")
    passed = fund.debt_to_equity <= max_de
    return (passed, f"D/E={fund.debt_to_equity:.2f} vs <= {max_de:.2f}")


def min_market_cap(fund: Fundamentals, min_cap: float) -> RuleResult:
    if fund.market_cap is None:
        return (False, "market_cap missing")
    passed = fund.market_cap >= min_cap
    return (passed, f"mcap={fund.market_cap:,.0f} vs >= {min_cap:,.0f}")


# ----- technical rules ----------------------------------------------------

def below_sma200(ohlcv: pd.DataFrame) -> RuleResult:
    """Latest close below the 200-day simple moving average."""
    if ohlcv is None or len(ohlcv) < 200:
        return (False, "need >= 200 bars")
    sma = ohlcv["Close"].rolling(200).mean().iloc[-1]
    close = ohlcv["Close"].iloc[-1]
    passed = close < sma
    return (passed, f"close={close:.2f} vs SMA200={sma:.2f}")


def distance_to_sma200(ohlcv: pd.DataFrame, min_pct: float, max_pct: float) -> RuleResult:
    """Close-to-SMA200 distance within [min_pct, max_pct].

    `min_pct` and `max_pct` are signed (e.g. -0.20 to -0.05 means
    "5-20% below the line"). Useful for "pullback to long-term mean"
    candidates.
    """
    if ohlcv is None or len(ohlcv) < 200:
        return (False, "need >= 200 bars")
    sma = ohlcv["Close"].rolling(200).mean().iloc[-1]
    close = ohlcv["Close"].iloc[-1]
    dist = (close - sma) / sma
    passed = min_pct <= dist <= max_pct
    return (passed, f"distance={dist:.1%} vs [{min_pct:.0%}, {max_pct:.0%}]")


# ----- rules still pending operationalization ----------------------------

def solid_balance_sheet(fund: Fundamentals) -> RuleResult:
    """Combined-quality balance sheet check.

    Open decision: which composite of (D/E, net debt / EBITDA, interest
    coverage, current ratio) counts as "solid"? No threshold set yet —
    see ARCHITECTURE.md → Module 2 → `needs_operationalization`.
    """
    raise NotImplementedError(
        "solid_balance_sheet needs a defined composite (D/E + interest "
        "coverage + current ratio thresholds). Decide and wire here."
    )


def scalable_business_model(fund: Fundamentals) -> RuleResult:
    """Proxy: gross margin > X AND revenue growth > Y AND opex grows slower than revenue.

    Open decision: pick the proxy and thresholds. Probably gross margin > 50%
    + revenue growth > 15% + opex growth < revenue growth, but that needs
    confirmation against historical data.
    """
    raise NotImplementedError(
        "scalable_business_model needs a chosen proxy (margin + growth + "
        "operating leverage). See ARCHITECTURE.md."
    )


def hidden_gem(fund: Fundamentals, ohlcv: pd.DataFrame) -> RuleResult:
    """Composite 'overlooked but healthy' check.

    Open decision: this is really a *score* (low coverage + healthy
    fundamentals + low institutional ownership) rather than a binary rule.
    Lives more naturally in scoring.py once we have the inputs.
    """
    raise NotImplementedError(
        "hidden_gem is a composite score, not a binary rule. Move to "
        "scoring.py once coverage / ownership data is sourced."
    )


# ----- rule registry -----------------------------------------------------

# Maps rule names (used in config.json) to a metadata bundle:
#   fn          : callable that evaluates the rule
#   needs       : which data inputs the callable expects ('fund', 'ohlcv')
#   kwargs      : tunable thresholds the user can set in config.json
#   label       : short human title for the sidebar
#   definition  : the operational formula in one line — what we actually check
#   source      : where the underlying data comes from
#   why         : one-line "why this matters" for the tooltip
RULES: dict[str, dict] = {
    "revenue_growth": {
        "fn": revenue_growth, "needs": ("fund",), "kwargs": ("min_pct",),
        "label": "Revenue growth (YoY)",
        "definition": "yfinance .info.revenueGrowth ≥ min_pct",
        "source": "yfinance .info (trailing 12 months)",
        "why": "Top-line growth — companies expanding sales typically reinvest into more growth.",
    },
    "eps_growth": {
        "fn": eps_growth, "needs": ("fund",), "kwargs": ("min_pct",),
        "label": "EPS growth (YoY)",
        "definition": "yfinance .info.earningsGrowth ≥ min_pct",
        "source": "yfinance .info (trailing 12 months)",
        "why": "Bottom-line growth — confirms revenue growth is translating into profit.",
    },
    "positive_fcf": {
        "fn": positive_free_cashflow, "needs": ("fund",), "kwargs": (),
        "label": "Positive free cash flow",
        "definition": "Free cash flow (latest annual) > 0",
        "source": "yfinance .cashflow → 'Free Cash Flow' row, with .info.freeCashflow fallback",
        "why": "FCF > 0 means the business funds itself without dilution or new debt.",
    },
    "debt_below": {
        "fn": debt_below, "needs": ("fund",), "kwargs": ("max_de",),
        "label": "Debt / Equity below threshold",
        "definition": "Total Debt / Stockholders Equity ≤ max_de",
        "source": "yfinance .balance_sheet (with .info.debtToEquity/100 fallback)",
        "why": "Leverage filter — high D/E means earnings get amplified by debt service in both directions.",
    },
    "min_market_cap": {
        "fn": min_market_cap, "needs": ("fund",), "kwargs": ("min_cap",),
        "label": "Minimum market cap",
        "definition": "marketCap ≥ min_cap",
        "source": "yfinance .info.marketCap",
        "why": "Liquidity floor — excludes micro-caps where bid/ask spreads dominate returns.",
    },
    "below_sma200": {
        "fn": below_sma200, "needs": ("ohlcv",), "kwargs": (),
        "label": "Below 200-day SMA",
        "definition": "Close < rolling-200 mean(Close)",
        "source": "OHLCV bars from selected provider (yfinance / Alpha Vantage), SQLite-cached",
        "why": "Long-term-trend follower would not be long here — useful for finding 'pullback' setups.",
    },
    "distance_to_sma200": {
        "fn": distance_to_sma200, "needs": ("ohlcv",), "kwargs": ("min_pct", "max_pct"),
        "label": "Distance to 200-day SMA in band",
        "definition": "min_pct ≤ (Close − SMA200) / SMA200 ≤ max_pct",
        "source": "OHLCV bars (signed % distance — negative = below the line)",
        "why": "Narrows 'below SMA200' to a specific pullback depth — too close = not a discount, too far = falling knife.",
    },
    # Pending operationalization — not exposed in defaults yet.
    "solid_balance_sheet": {
        "fn": solid_balance_sheet, "needs": ("fund",), "kwargs": (),
        "label": "Solid balance sheet (TBD)",
        "definition": "Composite of D/E + interest coverage + current ratio — thresholds not yet set",
        "source": "yfinance .balance_sheet + .financials",
        "why": "Filters companies whose obligations could become a problem in a credit-tight environment.",
    },
    "scalable_business_model": {
        "fn": scalable_business_model, "needs": ("fund",), "kwargs": (),
        "label": "Scalable business model (TBD)",
        "definition": "Proxy not chosen yet — likely gross margin > X AND revenue growth > Y AND opex grows slower",
        "source": "yfinance .financials (income statement)",
        "why": "Distinguishes companies whose unit economics improve at scale from those whose costs scale linearly.",
    },
    "hidden_gem": {
        "fn": hidden_gem, "needs": ("fund", "ohlcv"), "kwargs": (),
        "label": "Hidden gem (TBD)",
        "definition": "Composite score (low analyst coverage + healthy fundamentals + low institutional ownership) — not yet defined",
        "source": "yfinance + later: institutional-ownership feed (not sourced yet)",
        "why": "Aims to surface under-the-radar names rather than crowded large-caps.",
    },
}


def rule_meta(name: str) -> dict:
    """Lookup helper for UIs — returns an empty dict if the name is unknown."""
    return RULES.get(name, {})
