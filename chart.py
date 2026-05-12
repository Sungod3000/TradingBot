"""Plotly chart builder.

Returns a single figure with a price pane (candles + overlay indicators +
trade markers + volume on a secondary axis) plus optional sub-panes for
oscillators (RSI, MACD, Stochastic). The caller decides which panes to
include so the UI controls map 1:1 to the chart.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# Indicator keys that overlay the price pane (shown alongside candles).
OVERLAY_KEYS = {"sma_fast", "sma_slow", "ema", "bollinger"}
# Indicator keys that render in their own sub-panel below the price.
OSCILLATOR_KEYS = {"rsi", "macd", "stochastic", "momentum", "atr"}


def _panes_for(selected: set[str]) -> list[str]:
    """Return ordered list of pane keys: always price, then volume, then oscillators."""
    panes = ["price", "volume"]
    for k in ("rsi", "macd", "stochastic", "momentum", "atr"):
        if k in selected:
            panes.append(k)
    return panes


def build(df: pd.DataFrame, selected: set[str], trades: list[dict] | None = None, title: str = "") -> go.Figure:
    """Compose the full chart.

    df: OHLCV with optional indicator columns (output of indicators.apply_selected).
    selected: set of indicator keys the user toggled on.
    trades: list of dicts with entry_dt/entry_price/exit_dt/exit_price/pnl.
    """
    selected = set(selected)
    panes = _panes_for(selected)

    # Pane height weights: price big, volume small, oscillators medium.
    weights = {"price": 0.55, "volume": 0.12}
    osc_panes = [p for p in panes if p not in {"price", "volume"}]
    remaining = 1.0 - weights["price"] - weights["volume"]
    osc_height = (remaining / len(osc_panes)) if osc_panes else 0.0
    for p in osc_panes:
        weights[p] = osc_height

    row_heights = [weights[p] for p in panes]
    subplot_titles = [
        {"price": title or "Price", "volume": "Volume", "rsi": "RSI",
         "macd": "MACD", "stochastic": "Stochastic", "momentum": "Momentum", "atr": "ATR"}[p]
        for p in panes
    ]

    fig = make_subplots(
        rows=len(panes),
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.025,
        row_heights=row_heights,
        subplot_titles=subplot_titles,
    )

    pane_index = {name: i + 1 for i, name in enumerate(panes)}

    # ---- Price pane: candles + overlays + trade markers --------------------
    fig.add_trace(
        go.Candlestick(
            x=df.index,
            open=df["Open"], high=df["High"], low=df["Low"], close=df["Close"],
            name="Price",
            increasing_line_color="#26a69a",
            decreasing_line_color="#ef5350",
            showlegend=False,
        ),
        row=pane_index["price"], col=1,
    )

    if "sma_fast" in selected and "SMA_FAST" in df.columns:
        fig.add_trace(go.Scatter(x=df.index, y=df["SMA_FAST"], name="SMA fast", line=dict(color="#42a5f5", width=1.5)),
                      row=pane_index["price"], col=1)
    if "sma_slow" in selected and "SMA_SLOW" in df.columns:
        fig.add_trace(go.Scatter(x=df.index, y=df["SMA_SLOW"], name="SMA slow", line=dict(color="#ab47bc", width=1.5)),
                      row=pane_index["price"], col=1)
    if "ema" in selected and "EMA" in df.columns:
        fig.add_trace(go.Scatter(x=df.index, y=df["EMA"], name="EMA", line=dict(color="#ffa726", width=1.5)),
                      row=pane_index["price"], col=1)
    if "bollinger" in selected and {"BB_UPPER", "BB_LOWER"}.issubset(df.columns):
        fig.add_trace(go.Scatter(x=df.index, y=df["BB_UPPER"], name="BB upper",
                                 line=dict(color="#90a4ae", width=1, dash="dot")),
                      row=pane_index["price"], col=1)
        fig.add_trace(go.Scatter(x=df.index, y=df["BB_LOWER"], name="BB lower",
                                 line=dict(color="#90a4ae", width=1, dash="dot"),
                                 fill="tonexty", fillcolor="rgba(144,164,174,0.08)"),
                      row=pane_index["price"], col=1)

    if trades:
        entries_x = [t["entry_dt"] for t in trades]
        entries_y = [t["entry_price"] for t in trades]
        exits_x = [t["exit_dt"] for t in trades]
        exits_y = [t["exit_price"] for t in trades]
        exit_colors = ["#26a69a" if t["pnl"] >= 0 else "#ef5350" for t in trades]

        fig.add_trace(
            go.Scatter(
                x=entries_x, y=entries_y, name="Entry", mode="markers",
                marker=dict(symbol="triangle-up", size=12, color="#2e7d32", line=dict(color="white", width=1)),
                hovertext=[f"Entry {t['entry_dt'].date()} @ {t['entry_price']:.2f}" for t in trades],
                hoverinfo="text",
            ),
            row=pane_index["price"], col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=exits_x, y=exits_y, name="Exit", mode="markers",
                marker=dict(symbol="triangle-down", size=12, color=exit_colors, line=dict(color="white", width=1)),
                hovertext=[f"Exit {t['exit_dt'].date()} @ {t['exit_price']:.2f}  PnL {t['pnl']:+.2f}" for t in trades],
                hoverinfo="text",
            ),
            row=pane_index["price"], col=1,
        )

    # ---- Volume pane ------------------------------------------------------
    vol_colors = ["#26a69a" if c >= o else "#ef5350" for o, c in zip(df["Open"], df["Close"])]
    fig.add_trace(
        go.Bar(x=df.index, y=df["Volume"], name="Volume", marker_color=vol_colors, showlegend=False),
        row=pane_index["volume"], col=1,
    )

    # ---- Oscillator panes -------------------------------------------------
    if "rsi" in panes and "RSI" in df.columns:
        fig.add_trace(go.Scatter(x=df.index, y=df["RSI"], name="RSI", line=dict(color="#7e57c2"), showlegend=False),
                      row=pane_index["rsi"], col=1)
        fig.add_hline(y=70, line=dict(color="#ef5350", width=1, dash="dot"), row=pane_index["rsi"], col=1)
        fig.add_hline(y=30, line=dict(color="#26a69a", width=1, dash="dot"), row=pane_index["rsi"], col=1)

    if "macd" in panes and {"MACD", "MACD_SIGNAL", "MACD_HIST"}.issubset(df.columns):
        hist_colors = ["#26a69a" if v >= 0 else "#ef5350" for v in df["MACD_HIST"].fillna(0)]
        fig.add_trace(go.Bar(x=df.index, y=df["MACD_HIST"], name="MACD hist",
                             marker_color=hist_colors, showlegend=False),
                      row=pane_index["macd"], col=1)
        fig.add_trace(go.Scatter(x=df.index, y=df["MACD"], name="MACD", line=dict(color="#42a5f5")),
                      row=pane_index["macd"], col=1)
        fig.add_trace(go.Scatter(x=df.index, y=df["MACD_SIGNAL"], name="MACD signal", line=dict(color="#ffa726")),
                      row=pane_index["macd"], col=1)

    if "stochastic" in panes and {"STOCH_K", "STOCH_D"}.issubset(df.columns):
        fig.add_trace(go.Scatter(x=df.index, y=df["STOCH_K"], name="%K", line=dict(color="#42a5f5")),
                      row=pane_index["stochastic"], col=1)
        fig.add_trace(go.Scatter(x=df.index, y=df["STOCH_D"], name="%D", line=dict(color="#ffa726")),
                      row=pane_index["stochastic"], col=1)
        fig.add_hline(y=80, line=dict(color="#ef5350", width=1, dash="dot"), row=pane_index["stochastic"], col=1)
        fig.add_hline(y=20, line=dict(color="#26a69a", width=1, dash="dot"), row=pane_index["stochastic"], col=1)

    if "momentum" in panes and "MOMENTUM" in df.columns:
        fig.add_trace(go.Scatter(x=df.index, y=df["MOMENTUM"], name="Momentum",
                                 line=dict(color="#7e57c2"), showlegend=False),
                      row=pane_index["momentum"], col=1)

    if "atr" in panes and "ATR" in df.columns:
        fig.add_trace(go.Scatter(x=df.index, y=df["ATR"], name="ATR",
                                 line=dict(color="#7e57c2"), showlegend=False),
                      row=pane_index["atr"], col=1)

    # ---- Layout polish ----------------------------------------------------
    fig.update_layout(
        height=max(520, 320 + 180 * len(osc_panes)),
        margin=dict(l=40, r=20, t=40, b=30),
        xaxis_rangeslider_visible=False,
        hovermode="x unified",
        template="plotly_dark",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    fig.update_xaxes(showspikes=True, spikemode="across", spikesnap="cursor", spikethickness=1)

    return fig
