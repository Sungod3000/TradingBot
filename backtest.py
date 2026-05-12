"""Backtest adapter.

Wraps Backtrader behind a single `run()` function so the rest of the app
never imports backtrader directly. Returns a plain dict of metrics plus a
trade log (list of dicts) the chart can use to draw entry/exit markers.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any

import backtrader as bt
import numpy as np
import pandas as pd

import strategy as strategies


@dataclass
class BacktestResult:
    starting_cash: float
    ending_value: float
    return_pct: float
    sharpe: float
    max_drawdown_pct: float
    n_trades: int
    win_rate_pct: float
    avg_trade_pct: float
    trades: list[dict] = field(default_factory=list)
    equity_curve: pd.Series | None = None

    def as_metrics_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("trades", None)
        d.pop("equity_curve", None)
        return d


class _TradeRecorder(bt.Analyzer):
    """Records (entry, exit, pnl) for each completed round-trip trade.

    Backtrader's `trade.price` is the entry cost basis even after close, so
    the exit price must be sampled from the data feed at close time.
    """

    def __init__(self) -> None:
        self.trades: list[dict] = []
        self._open_entry: dict | None = None

    def notify_trade(self, trade: bt.Trade) -> None:
        if trade.justopened:
            self._open_entry = {
                "entry_dt": pd.Timestamp(bt.num2date(trade.dtopen)),
                "entry_price": float(trade.price),
                "size": float(trade.size),
            }
            return
        if trade.isclosed and self._open_entry is not None:
            entry = self._open_entry
            exit_price = float(self.strategy.data.close[0])
            exit_dt = pd.Timestamp(bt.num2date(self.strategy.data.datetime[0]))
            pnl = float(trade.pnlcomm)
            ret_pct = (pnl / (entry["entry_price"] * abs(entry["size"]))) * 100.0 if entry["entry_price"] else 0.0
            self.trades.append(
                {
                    "entry_dt": entry["entry_dt"],
                    "entry_price": entry["entry_price"],
                    "exit_dt": exit_dt,
                    "exit_price": exit_price,
                    "size": entry["size"],
                    "pnl": pnl,
                    "return_pct": ret_pct,
                }
            )
            self._open_entry = None


class _EquityRecorder(bt.Analyzer):
    """Sample broker portfolio value on each bar."""

    def __init__(self) -> None:
        self.dates: list[pd.Timestamp] = []
        self.values: list[float] = []

    def next(self) -> None:
        self.dates.append(pd.Timestamp(bt.num2date(self.strategy.data.datetime[0])))
        self.values.append(float(self.strategy.broker.getvalue()))


def _to_feed(df: pd.DataFrame) -> bt.feeds.PandasData:
    feed_df = df[["Open", "High", "Low", "Close", "Volume"]].copy()
    feed_df.index = pd.to_datetime(feed_df.index)
    feed_df.index.name = "datetime"
    return bt.feeds.PandasData(dataname=feed_df)


def _safe_float(v: Any) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return float("nan")
    return f if math.isfinite(f) else float("nan")


def run(
    df: pd.DataFrame,
    strategy_name: str,
    strategy_params: dict[str, Any],
    starting_cash: float,
    commission: float,
) -> BacktestResult:
    """Run a backtest. `df` must have a DatetimeIndex and OHLCV columns.

    Returns a BacktestResult with summary metrics, full trade log, and an
    equity curve indexed by date.
    """
    strategy_cls = strategies.get(strategy_name)

    cerebro = bt.Cerebro(stdstats=False)
    cerebro.broker.setcash(starting_cash)
    cerebro.broker.setcommission(commission=commission)
    cerebro.addstrategy(strategy_cls, **strategy_params)
    cerebro.adddata(_to_feed(df))

    cerebro.addanalyzer(bt.analyzers.TradeAnalyzer, _name="ta")
    cerebro.addanalyzer(bt.analyzers.DrawDown, _name="dd")
    cerebro.addanalyzer(bt.analyzers.SharpeRatio, _name="sharpe", riskfreerate=0.0, annualize=True)
    cerebro.addanalyzer(_TradeRecorder, _name="trades")
    cerebro.addanalyzer(_EquityRecorder, _name="equity")

    runs = cerebro.run()
    strat = runs[0]

    ta = strat.analyzers.ta.get_analysis()
    dd = strat.analyzers.dd.get_analysis()
    sharpe = strat.analyzers.sharpe.get_analysis()
    trades = strat.analyzers.trades.trades
    eq = strat.analyzers.equity

    ending_value = float(cerebro.broker.getvalue())
    n_trades = int(ta.get("total", {}).get("closed", 0) or 0)
    n_wins = int(ta.get("won", {}).get("total", 0) or 0)
    win_rate = (n_wins / n_trades * 100.0) if n_trades else 0.0
    returns = [t["return_pct"] for t in trades]
    avg_trade = float(np.mean(returns)) if returns else 0.0

    equity_curve = (
        pd.Series(eq.values, index=pd.DatetimeIndex(eq.dates), name="equity")
        if eq.values
        else None
    )

    return BacktestResult(
        starting_cash=starting_cash,
        ending_value=ending_value,
        return_pct=(ending_value / starting_cash - 1.0) * 100.0,
        sharpe=_safe_float(sharpe.get("sharperatio")),
        max_drawdown_pct=_safe_float(dd.get("max", {}).get("drawdown")),
        n_trades=n_trades,
        win_rate_pct=win_rate,
        avg_trade_pct=avg_trade,
        trades=trades,
        equity_curve=equity_curve,
    )
