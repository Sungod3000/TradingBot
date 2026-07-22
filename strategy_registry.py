"""Strategy name → class lookup for UI dropdowns and backtest dispatch.

Adding a new strategy class in `strategy.py` and registering it here is the
only step needed to surface it in the UI.
"""

from __future__ import annotations

from typing import Type

import backtrader as bt

from strategy import SmaCross, RsiReversion, MacdCross


REGISTRY: dict[str, dict] = {
    "sma_cross": {
        "label": "SMA crossover",
        "cls": SmaCross,
        "description": "Buy when fast SMA crosses above slow SMA.",
    },
    "rsi_reversion": {
        "label": "RSI mean-reversion",
        "cls": RsiReversion,
        "description": "Buy oversold (RSI < buy_below), sell overbought.",
    },
    "macd_cross": {
        "label": "MACD crossover",
        "cls": MacdCross,
        "description": "Buy on MACD bullish crossover, exit on bearish.",
    },
}


def get(name: str) -> Type[bt.Strategy]:
    """Return the Backtrader Strategy class for a registry name."""
    entry = REGISTRY.get(name)
    if entry is None:
        raise KeyError(f"unknown strategy '{name}'. Available: {list(REGISTRY)}")
    return entry["cls"]


def labels() -> dict[str, str]:
    """`{name: label}` map — convenient for Streamlit selectboxes."""
    return {name: entry["label"] for name, entry in REGISTRY.items()}
