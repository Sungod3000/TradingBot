"""Streamlit layout for the trading workbench.

Sidebar = controls. Main area = chart + metrics + trade log. Keeps view
state in st.session_state so toggling indicators doesn't re-download data.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

import backtest
import chart
import config
import data_loader
import indicators


INDICATOR_CHOICES = [
    ("sma_fast", "SMA fast", "Simple moving average over the fast period set in config (default 20)."),
    ("sma_slow", "SMA slow", "Simple moving average over the slow period set in config (default 50)."),
    ("ema", "EMA", "Exponential moving average — recent prices weighted more heavily."),
    ("rsi", "RSI", "Relative Strength Index. Below 30 = oversold, above 70 = overbought."),
    ("macd", "MACD", "Moving Average Convergence Divergence — momentum + trend."),
    ("bollinger", "Bollinger Bands", "Mean +/- N standard deviations. Bands widen with volatility."),
    ("momentum", "Momentum", "Raw price change over a fixed lookback window."),
    ("stochastic", "Stochastic", "Where current close sits within recent range (%K / %D)."),
    ("atr", "ATR", "Average True Range — typical bar size, used for volatility/stops."),
]

STRATEGY_CHOICES = [
    ("sma_cross", "SMA Cross — buy when fast SMA crosses above slow SMA, sell on opposite cross."),
    ("rsi_reversion", "RSI Reversion — buy when RSI is oversold, sell when overbought."),
    ("macd_cross", "MACD Cross — buy when MACD crosses its signal line up, sell on opposite cross."),
]


def _init_state(cfg: dict) -> None:
    ss = st.session_state
    ss.setdefault("ticker", cfg["data"]["default_ticker"])
    ss.setdefault("start", pd.to_datetime(cfg["data"]["default_start"]).date())
    ss.setdefault("end", pd.to_datetime(cfg["data"]["default_end"]).date())
    ss.setdefault("interval", cfg["data"]["default_interval"])
    ss.setdefault("provider", cfg["data"]["provider"])
    ss.setdefault("selected_indicators", {"sma_fast", "sma_slow", "rsi"})
    ss.setdefault("strategy", cfg["strategy"]["default"])
    ss.setdefault("ohlcv", None)
    ss.setdefault("enriched", None)
    ss.setdefault("backtest_result", None)
    ss.setdefault("status", "Ready.")


def _sidebar(cfg: dict) -> None:
    with st.sidebar:
        st.markdown("### Asset")
        st.session_state.ticker = st.text_input(
            "Ticker", value=st.session_state.ticker,
            help="Any symbol the chosen provider supports. Examples: AAPL, SPY, BTC-USD, ^GSPC.",
        ).strip().upper()

        col_a, col_b = st.columns(2)
        st.session_state.start = col_a.date_input("Start", value=st.session_state.start)
        st.session_state.end = col_b.date_input("End", value=st.session_state.end)

        st.session_state.interval = st.selectbox(
            "Interval",
            options=["1d", "1wk", "1mo", "1h"],
            index=["1d", "1wk", "1mo", "1h"].index(st.session_state.interval) if st.session_state.interval in ["1d", "1wk", "1mo", "1h"] else 0,
            help="Bar size. yfinance only allows intraday for the last ~60 days.",
        )

        st.session_state.provider = st.selectbox(
            "Data provider",
            options=["yfinance", "alphavantage"],
            index=0 if st.session_state.provider == "yfinance" else 1,
            help="yfinance: no API key. alphavantage: requires ALPHAVANTAGE_API_KEY env var.",
        )

        force_refresh = st.checkbox(
            "Force refresh (skip cache)", value=False,
            help="Re-download even if the window is already cached in SQLite.",
        )

        if st.button("Load data", use_container_width=True, type="primary"):
            _load_data(cfg, force_refresh=force_refresh)

        st.markdown("---")
        st.markdown("### Indicators")
        current = st.session_state.selected_indicators
        new_selection = set()
        for key, label, help_text in INDICATOR_CHOICES:
            if st.checkbox(label, value=(key in current), help=help_text, key=f"chk_{key}"):
                new_selection.add(key)
        st.session_state.selected_indicators = new_selection

        st.markdown("---")
        st.markdown("### Strategy")
        strat_keys = [k for k, _ in STRATEGY_CHOICES]
        strat_labels = {k: lbl for k, lbl in STRATEGY_CHOICES}
        st.session_state.strategy = st.selectbox(
            "Strategy",
            options=strat_keys,
            index=strat_keys.index(st.session_state.strategy) if st.session_state.strategy in strat_keys else 0,
            format_func=lambda k: strat_labels[k].split(" — ")[0],
            help="\n".join(strat_labels[k] for k in strat_keys),
        )

        if st.button("Run backtest", use_container_width=True):
            _run_backtest(cfg)


def _load_data(cfg: dict, force_refresh: bool) -> None:
    ss = st.session_state
    if ss.end <= ss.start:
        st.error("End date must be after start date.")
        return

    status = st.empty()
    progress = st.progress(0, text="Loading data...")
    try:
        status.info(f"Downloading {ss.ticker} {ss.interval} from {ss.provider}...")
        progress.progress(25, text="Contacting provider...")
        df = data_loader.load_ohlcv(
            ticker=ss.ticker,
            start=str(ss.start),
            end=str(ss.end),
            interval=ss.interval,
            provider=ss.provider,
            cache_db=Path(cfg["data"]["cache_db_path"]),
            api_key_env=cfg["data"]["alpha_vantage_api_key_env"],
            force_refresh=force_refresh,
        )
        progress.progress(75, text="Computing indicators...")
        ss.ohlcv = df
        ss.enriched = indicators.apply_selected(df, ss.selected_indicators, cfg["indicators"])
        ss.backtest_result = None
        progress.progress(100, text="Done.")
        ss.status = f"Loaded {len(df)} bars for {ss.ticker} ({df.index.min().date()} → {df.index.max().date()})."
        status.success(ss.status)
    except Exception as e:
        ss.status = f"Load failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()


def _run_backtest(cfg: dict) -> None:
    ss = st.session_state
    if ss.ohlcv is None:
        st.error("Load data first.")
        return

    status = st.empty()
    progress = st.progress(0, text="Running backtest...")
    try:
        params = _strategy_params(ss.strategy, cfg)
        status.info(f"Running {ss.strategy} on {ss.ticker}...")
        progress.progress(40, text=f"Running {ss.strategy}...")
        result = backtest.run(
            df=ss.ohlcv,
            strategy_name=ss.strategy,
            strategy_params=params,
            starting_cash=cfg["backtest"]["starting_cash"],
            commission=cfg["backtest"]["commission"],
        )
        ss.backtest_result = result
        progress.progress(100, text="Done.")
        ss.status = f"Backtest done: {result.n_trades} trades, return {result.return_pct:+.2f}%."
        status.success(ss.status)
    except Exception as e:
        ss.status = f"Backtest failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()


def _strategy_params(strategy: str, cfg: dict) -> dict:
    ind = cfg["indicators"]
    strat_cfg = cfg["strategy"]
    if strategy == "sma_cross":
        return {"fast": ind["sma_fast"], "slow": ind["sma_slow"]}
    if strategy == "rsi_reversion":
        return {
            "period": ind["rsi_period"],
            "buy_below": strat_cfg["rsi_buy_below"],
            "sell_above": strat_cfg["rsi_sell_above"],
        }
    if strategy == "macd_cross":
        return {"fast": ind["macd_fast"], "slow": ind["macd_slow"], "signal": ind["macd_signal"]}
    return {}


def _main_panel(cfg: dict) -> None:
    ss = st.session_state
    st.title("Trading Research Workbench")
    st.caption(ss.status)

    if ss.ohlcv is None:
        st.info("Enter a ticker in the sidebar and click **Load data** to get started.")
        return

    # Recompute indicators every render so toggles are reflected without re-downloading.
    ss.enriched = indicators.apply_selected(ss.ohlcv, ss.selected_indicators, cfg["indicators"])

    result = ss.backtest_result
    fig = chart.build(
        df=ss.enriched,
        selected=ss.selected_indicators,
        trades=result.trades if result else None,
        title=f"{ss.ticker} ({ss.interval})",
    )
    st.plotly_chart(fig, use_container_width=True)

    if result is not None:
        st.markdown("### Backtest metrics")
        cols = st.columns(6)
        cols[0].metric("Return", f"{result.return_pct:+.2f}%")
        cols[1].metric("Sharpe", f"{result.sharpe:.2f}" if result.sharpe == result.sharpe else "n/a")
        cols[2].metric("Max DD", f"{result.max_drawdown_pct:.2f}%")
        cols[3].metric("Trades", f"{result.n_trades}")
        cols[4].metric("Win rate", f"{result.win_rate_pct:.1f}%")
        cols[5].metric("Avg trade", f"{result.avg_trade_pct:+.2f}%")

        if result.equity_curve is not None and not result.equity_curve.empty:
            with st.expander("Equity curve", expanded=False):
                st.line_chart(result.equity_curve)

        if result.trades:
            with st.expander(f"Trade log ({len(result.trades)} trades)", expanded=False):
                trade_df = pd.DataFrame(result.trades)
                st.dataframe(trade_df, use_container_width=True, hide_index=True)


def render() -> None:
    cfg = config.load()
    _init_state(cfg)
    _sidebar(cfg)
    _main_panel(cfg)
