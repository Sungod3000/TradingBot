"""Rule-based strategies as Backtrader classes.

Each strategy exposes class-level parameters that the backtest adapter can
override before instantiation, so UI controls can tune them without
touching strategy code.
"""

from __future__ import annotations

import backtrader as bt


class SmaCross(bt.Strategy):
    """Buy when fast SMA crosses above slow SMA, sell on the opposite cross."""

    params = dict(fast=20, slow=50)

    def __init__(self) -> None:
        self.fast_sma = bt.indicators.SMA(self.data.close, period=self.p.fast)
        self.slow_sma = bt.indicators.SMA(self.data.close, period=self.p.slow)
        self.cross = bt.indicators.CrossOver(self.fast_sma, self.slow_sma)

    def next(self) -> None:
        if not self.position and self.cross > 0:
            self.buy()
        elif self.position and self.cross < 0:
            self.close()


class RsiReversion(bt.Strategy):
    """Mean-reversion on RSI: buy oversold, sell overbought."""

    params = dict(period=14, buy_below=30, sell_above=70)

    def __init__(self) -> None:
        self.rsi = bt.indicators.RSI(self.data.close, period=self.p.period)

    def next(self) -> None:
        if not self.position and self.rsi[0] < self.p.buy_below:
            self.buy()
        elif self.position and self.rsi[0] > self.p.sell_above:
            self.close()


class MacdCross(bt.Strategy):
    """Buy on MACD crossing above its signal, sell on the opposite cross."""

    params = dict(fast=12, slow=26, signal=9)

    def __init__(self) -> None:
        self.macd = bt.indicators.MACD(
            self.data.close,
            period_me1=self.p.fast,
            period_me2=self.p.slow,
            period_signal=self.p.signal,
        )
        self.cross = bt.indicators.CrossOver(self.macd.macd, self.macd.signal)

    def next(self) -> None:
        if not self.position and self.cross > 0:
            self.buy()
        elif self.position and self.cross < 0:
            self.close()


REGISTRY = {
    "sma_cross": SmaCross,
    "rsi_reversion": RsiReversion,
    "macd_cross": MacdCross,
}


def get(name: str) -> type[bt.Strategy]:
    if name not in REGISTRY:
        raise ValueError(f"Unknown strategy: {name}. Available: {list(REGISTRY)}")
    return REGISTRY[name]
