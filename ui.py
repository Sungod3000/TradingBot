"""Streamlit layout for the trading workbench.

Top-level pattern: native `st.tabs` at the top for navigation (visually
the professional choice). The sidebar holds the shared **Asset** section
(ticker, dates, interval, provider, Load data) used by every tab that
operates on a single ticker. Each tab's own controls live inside that
tab's body — keeps the sidebar tiny and avoids cluttering the workspace
with controls for tabs the user isn't currently looking at.

State lives in `st.session_state`. Cross-tab data (OHLCV, screener
results) persists across tab switches.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

import backtest
import chart
import config
import data_loader
import forecast
import forecast_backtest
import indicators
import news_loader
import sentiment
import trends_loader
import ui_research


INDICATOR_CHOICES = [
    ("sma_fast", "SMA fast", "Simple moving average — fast period. Trend baseline; lagging by design."),
    ("sma_slow", "SMA slow", "Simple moving average — slow period. Crosses with the fast SMA are a classic trend signal."),
    ("ema", "EMA", "Exponential moving average — recent prices weighted more heavily, reacts faster than SMA."),
    ("rsi", "RSI", "Relative Strength Index. <30 = oversold, >70 = overbought."),
    ("macd", "MACD", "MACD = fast EMA − slow EMA + signal line. Crossovers flag momentum shifts."),
    ("bollinger", "Bollinger Bands", "Mean ± N std devs. Bands widen with volatility; touches often mark mean-reversion candidates."),
    ("momentum", "Momentum", "Raw price change over a fixed lookback."),
    ("stochastic", "Stochastic", "%K + %D — where current close sits inside the recent high/low range."),
    ("atr", "ATR", "Average True Range — typical bar size. Used to size volatility-based stops."),
]

STRATEGY_CHOICES = [
    ("sma_cross", "SMA Cross — buy when fast SMA crosses above slow SMA, sell on opposite cross."),
    ("rsi_reversion", "RSI Reversion — buy when RSI is oversold, sell when overbought."),
    ("macd_cross", "MACD Cross — buy when MACD crosses its signal line up, sell on opposite cross."),
]

TAB_LABELS = ["Chart", "Screener", "Fundamentals", "Macro", "Ranking", "Signals", "Forecast", "Settings"]


# ============================================================ state ====

def _init_state(cfg: dict) -> None:
    ss = st.session_state
    ss.setdefault("ticker", cfg["data"]["default_ticker"])
    # Default window = trailing N days from today, so the date range stays
    # fresh as the calendar advances. Adjust via config: data.default_window_days.
    window_days = int(cfg["data"].get("default_window_days", 90))
    today = pd.Timestamp.today().normalize().date()
    ss.setdefault("start", today - pd.Timedelta(days=window_days).to_pytimedelta())
    ss.setdefault("end", today)
    ss.setdefault("interval", cfg["data"]["default_interval"])
    ss.setdefault("provider", cfg["data"]["provider"])
    ss.setdefault("selected_indicators", {"sma_fast", "sma_slow", "rsi"})
    ss.setdefault("strategy", cfg["strategy"]["default"])
    ss.setdefault("ohlcv", None)
    ss.setdefault("enriched", None)
    ss.setdefault("backtest_result", None)
    ss.setdefault("status", "Ready.")
    ss.setdefault("signal_keyword_set", None)
    ss.setdefault("trends_df", None)
    ss.setdefault("news_df", None)
    ss.setdefault("sentiment_df", None)
    ss.setdefault("forecast_model", cfg["forecast"]["default_model"])
    ss.setdefault("forecast_horizon", cfg["forecast"]["default_horizon"])
    ss.setdefault("forecast_step", cfg["forecast"]["walk_forward"]["step"])
    ss.setdefault("forecast_train_window", cfg["forecast"]["walk_forward"]["train_window"])
    ss.setdefault("forecast_result", None)
    ss.setdefault("forecast_eval_result", None)
    # Reliability backtest state
    fb_cfg = cfg["forecast"].get("reliability", {})
    ss.setdefault("rb_models", fb_cfg.get("default_models", ["naive_drift"]))
    ss.setdefault("rb_horizons", fb_cfg.get(
        "default_horizons", [1, 5, 10, 21, 63, 126, 252],
    ))
    ss.setdefault("rb_step", fb_cfg.get("default_step", 21))
    ss.setdefault("rb_train_window", fb_cfg.get("default_train_window", 252))
    ss.setdefault("rb_bootstrap_n", fb_cfg.get("default_bootstrap_n", 500))
    ss.setdefault("rb_report", None)
    # Monte Carlo path state
    ss.setdefault("mc_method", "historical_sim")
    ss.setdefault("mc_n_paths", 100)
    ss.setdefault("mc_paths_df", None)
    ss.setdefault("mc_paths_source", None)
    ss.setdefault("mc_model", "kronos")
    ui_research.init_state(cfg)


# ============================================================ sidebar ===

def _sidebar(cfg: dict) -> None:
    """Global sidebar — only the shared **Asset** section + status.

    Per-tab controls live inside the respective tab body so they don't
    clutter views the user isn't currently on.
    """
    ss = st.session_state
    with st.sidebar:
        st.markdown("## Trading Workbench")
        st.caption("Local research environment — yfinance, Alpha Vantage, FRED, GDELT, Google Trends, Ollama. Nothing leaves your machine unless explicitly requested.")
        st.markdown("---")

        st.markdown("### Asset")
        st.caption("Shared by Chart, Screener, Fundamentals, Signals, and Forecast.")

        ss.ticker = st.text_input(
            "Ticker", value=ss.ticker,
            help=(
                "Any symbol the selected provider supports. yfinance: AAPL, SPY, "
                "^GSPC, BTC-USD, ADS.DE; Alpha Vantage: US stocks + FX. Case-insensitive."
            ),
        ).strip().upper()

        col_a, col_b = st.columns(2)
        ss.start = col_a.date_input(
            "Start", value=ss.start,
            help="Inclusive start date for OHLCV download and indicator math.",
        )
        ss.end = col_b.date_input(
            "End", value=ss.end,
            help="Exclusive end date — usually 'today' or a backtest cutoff.",
        )

        # Quick-range buttons set Start to (today − N) and End to today, then
        # rerun so the date_input widgets reflect the new values immediately.
        # 3 cols × 2 rows: 6 cols in the sidebar would wrap the labels.
        st.caption("Quick range")
        _QUICK_RANGES = [
            ("1W",  7),
            ("1M",  31),
            ("6M",  183),
            ("1Y",  365),
            ("5Y",  365 * 5),
            ("10Y", 365 * 10),
        ]
        today = pd.Timestamp.today().normalize().date()
        for row_start in (0, 3):
            row_cols = st.columns(3)
            for col, (label, days) in zip(row_cols, _QUICK_RANGES[row_start:row_start + 3]):
                if col.button(label, use_container_width=True,
                              key=f"qr_{label}",
                              help=f"Set Start to today − {days} days and End to today."):
                    ss.start = today - pd.Timedelta(days=days).to_pytimedelta()
                    ss.end = today
                    st.rerun()

        ss.interval = st.selectbox(
            "Interval",
            options=["1d", "1wk", "1mo", "1h"],
            index=(["1d", "1wk", "1mo", "1h"].index(ss.interval) if ss.interval in ["1d", "1wk", "1mo", "1h"] else 0),
            help=(
                "Bar size. yfinance limits intraday (1h) to the last ~60 days; "
                "Alpha Vantage has its own per-endpoint limits."
            ),
        )

        ss.provider = st.selectbox(
            "Data provider",
            options=["yfinance", "alphavantage"],
            index=(0 if ss.provider == "yfinance" else 1),
            help=(
                "yfinance: no API key, broad coverage including DAX (.DE suffix), occasional rate limits. "
                "alphavantage: requires ALPHAVANTAGE_API_KEY env var; stable schema."
            ),
        )

        force_refresh = st.checkbox(
            "Force refresh (skip cache)", value=False,
            help="Re-download even if the window is fully covered by the SQLite cache.",
        )

        if st.button("Load data", use_container_width=True, type="primary",
                     help="Fetch OHLCV from the provider (cached in data/cache.sqlite). Required by Chart, Forecast tabs."):
            _load_data(cfg, force_refresh=force_refresh)

        st.markdown("---")
        st.caption(f"**Status:** {ss.status}")


# ======================================================== load helpers ==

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
            ticker=ss.ticker, start=str(ss.start), end=str(ss.end),
            interval=ss.interval, provider=ss.provider,
            cache_db=Path(cfg["data"]["cache_db_path"]),
            api_key_env=cfg["data"]["alpha_vantage_api_key_env"],
            force_refresh=force_refresh,
        )
        progress.progress(75, text="Computing indicators...")
        ss.ohlcv = df
        ss.enriched = indicators.apply_selected(df, ss.selected_indicators, cfg["indicators"])
        ss.backtest_result = None
        ss.forecast_result = None
        ss.forecast_eval_result = None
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
        progress.progress(40, text=f"Running {ss.strategy}...")
        result = backtest.run(
            df=ss.ohlcv, strategy_name=ss.strategy, strategy_params=params,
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


def _run_with_progress(label: str, fn, target_attr: str) -> None:
    """Shared progress-bar wrapper used by Signals + Forecast buttons."""
    ss = st.session_state
    status = st.empty()
    progress = st.progress(0, text=label)
    try:
        status.info(label)
        progress.progress(30, text=label)
        result = fn()
        progress.progress(100, text="Done.")
        setattr(ss, target_attr, result)
        # Status text varies by result shape — DataFrames have len, but
        # ForecastResult/WalkForwardResult expose their own structure.
        if hasattr(result, "predictions"):                              # ForecastResult
            ss.status = f"{label} done ({len(result.predictions)} predicted bars)."
        elif hasattr(result, "pred_vs_actual"):                         # WalkForwardResult
            ss.status = f"{label} done ({len(result.pred_vs_actual)} evaluation rows)."
        elif hasattr(result, "__len__"):                                # DataFrame / list
            ss.status = f"{label} done ({len(result)} rows)."
        else:
            ss.status = f"{label} done."
        status.success(ss.status)
    except Exception as e:
        ss.status = f"{label} failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()


# ============================================================ Chart ====

def _chart_tab(cfg: dict) -> None:
    ss = st.session_state
    st.markdown("#### Candlestick chart + technical strategy backtest ⓘ")
    st.caption(
        "Visual chart with selectable indicators and rule-based strategy backtests. "
        "OHLCV from your selected provider (cached in SQLite). Backtests run via Backtrader "
        "behind an adapter. All math runs locally."
    )

    with st.expander("Chart settings", expanded=True):
        cols = st.columns(3)
        new_selection = set()
        for i, (key, label, help_text) in enumerate(INDICATOR_CHOICES):
            col = cols[i % 3]
            if col.checkbox(label, value=(key in ss.selected_indicators),
                            help=help_text, key=f"chk_{key}"):
                new_selection.add(key)
        ss.selected_indicators = new_selection

        strat_keys = [k for k, _ in STRATEGY_CHOICES]
        strat_labels = {k: lbl for k, lbl in STRATEGY_CHOICES}
        ss.strategy = st.selectbox(
            "Strategy",
            options=strat_keys,
            index=strat_keys.index(ss.strategy) if ss.strategy in strat_keys else 0,
            format_func=lambda k: strat_labels[k].split(" — ")[0],
            help="\n\n".join(strat_labels[k] for k in strat_keys),
        )
        if st.button("Run backtest", use_container_width=False,
                     help=(
                         "Runs the selected strategy through every bar in the loaded window "
                         "and reports return, Sharpe, drawdown, win rate, and the full trade log."
                     )):
            _run_backtest(cfg)

    if ss.ohlcv is None:
        st.info("Enter a ticker in the sidebar and click **Load data** to get started.")
        return

    ss.enriched = indicators.apply_selected(ss.ohlcv, ss.selected_indicators, cfg["indicators"])

    result = ss.backtest_result
    fig = chart.build(
        df=ss.enriched, selected=ss.selected_indicators,
        trades=result.trades if result else None,
        title=f"{ss.ticker} ({ss.interval})",
    )
    st.plotly_chart(fig, use_container_width=True)

    if result is not None:
        st.markdown("### Backtest metrics")
        cols = st.columns(6)
        cols[0].metric("Return", f"{result.return_pct:+.2f}%",
                       help="Total compounded return over the loaded window.")
        cols[1].metric("Sharpe", f"{result.sharpe:.2f}" if result.sharpe == result.sharpe else "n/a",
                       help="Excess return per unit of volatility. >1 good; >2 very good.")
        cols[2].metric("Max DD", f"{result.max_drawdown_pct:.2f}%",
                       help="Worst peak-to-trough equity decline during the run.")
        cols[3].metric("Trades", f"{result.n_trades}",
                       help="Number of closed round-trip trades.")
        cols[4].metric("Win rate", f"{result.win_rate_pct:.1f}%",
                       help="Fraction of trades closed with positive PnL.")
        cols[5].metric("Avg trade", f"{result.avg_trade_pct:+.2f}%",
                       help="Mean per-trade return (positive + negative combined).")

        if result.equity_curve is not None and not result.equity_curve.empty:
            with st.expander("Equity curve", expanded=False):
                st.line_chart(result.equity_curve)
        if result.trades:
            with st.expander(f"Trade log ({len(result.trades)} trades)", expanded=False):
                st.dataframe(pd.DataFrame(result.trades), use_container_width=True, hide_index=True)


# =========================================================== Signals ===

def _signals_tab(cfg: dict) -> None:
    ss = st.session_state
    st.markdown("#### Alt-data signals — Google Trends / GDELT / LLM sentiment ⓘ")
    st.caption(
        "Three external streams about a topic, all cached in SQLite. "
        "Trends: 0–100 search-interest index via pytrends (no API key). "
        "News: GDELT 2.0 article search (free global news index, no API key). "
        "Sentiment: local Ollama LLM scores each headline in [-1, 1] with reasoning."
    )

    sets = list(cfg["signals"]["keyword_sets"].keys())
    if not sets:
        st.info("Define keyword sets in `config.json` → signals.keyword_sets.")
        return

    ncfg = cfg["signals"]["news"]
    default_lookback = int(ncfg.get("default_lookback_days", 7))
    min_articles = int(ncfg.get("min_articles_per_query", 10))
    allowed_langs = ", ".join(ncfg.get("allowed_languages", ["english", "german"]))

    with st.expander("Signal controls", expanded=True):
        default_idx = 0 if ss.signal_keyword_set not in sets else sets.index(ss.signal_keyword_set)
        ss.signal_keyword_set = st.selectbox(
            "Keyword set", options=sets, index=default_idx,
            help="Pick one of the named groups from config.json. Trends + News use these keywords as queries.",
        )
        st.caption(
            f"News defaults to the **last {default_lookback} days**, auto-expanding up to "
            f"**{int(ncfg.get('max_lookback_days', 90))} days** until at least **{min_articles}** articles "
            f"are found. Sources filtered to: **{allowed_langs}**. "
            f"Trends still uses the global date range in the sidebar."
        )

        cache_db = Path(cfg["data"]["cache_db_path"])
        col1, col2, col3 = st.columns(3)

        if col1.button("Load Trends", use_container_width=True,
                       help=(
                           "Google Trends interest-over-time via `pytrends`. Returns a 0–100 "
                           "search-interest index. No API key, but Google rate-limits — "
                           "repeats are served from SQLite. Uses the global Asset date range."
                       )):
            _run_with_progress(
                label=f"Fetching Google Trends for '{ss.signal_keyword_set}'...",
                fn=lambda: trends_loader.load_trends(
                    ss.signal_keyword_set, str(ss.start), str(ss.end), cache_db,
                ),
                target_attr="trends_df",
            )

        if col2.button("Load News", use_container_width=True,
                       help=(
                           f"GDELT 2.0 article search — recent {default_lookback} days, "
                           f"auto-expanding until at least {min_articles} articles are found. "
                           f"Filtered to {allowed_langs} sources. Each window is SQLite-cached."
                       )):
            _load_recent_news(cache_db)

        if col3.button("Score sentiment", use_container_width=True,
                       help=(
                           "Sends each loaded article's title to local Ollama and scores it "
                           "in [-1, 1] with one-line reasoning. Cached by (url, model). "
                           "**Live updates:** the table below fills in row-by-row as scoring progresses."
                       )):
            _score_sentiment_live(cfg, cache_db)

    if ss.trends_df is not None and not ss.trends_df.empty:
        with st.expander("Trends — search interest 0–100", expanded=True):
            st.line_chart(ss.trends_df)
    if ss.news_df is not None and not ss.news_df.empty:
        with st.expander(f"News articles ({len(ss.news_df)})", expanded=False):
            news_display_cols = ["published_at", "query", "title", "domain", "language", "url"]
            avail_cols = [c for c in news_display_cols if c in ss.news_df.columns]
            st.dataframe(
                ss.news_df[avail_cols],
                use_container_width=True, hide_index=True,
            )
    if ss.sentiment_df is not None and not ss.sentiment_df.empty:
        with st.expander(f"Sentiment ({len(ss.sentiment_df)} scored)", expanded=True):
            st.dataframe(
                ss.sentiment_df[["published_at", "title", "score", "label", "reasoning"]],
                use_container_width=True, hide_index=True,
            )

    if all(df is None or df.empty for df in [ss.trends_df, ss.news_df, ss.sentiment_df]):
        st.info("Pick a keyword set above and click one of the load buttons.")


def _load_recent_news(cache_db: Path) -> None:
    """Call load_recent_articles, report effective window + any fallback usage."""
    ss = st.session_state
    keyword_set = ss.signal_keyword_set
    status = st.empty()
    progress = st.progress(0, text=f"Fetching recent news for '{keyword_set}'...")
    try:
        progress.progress(30, text="Trying GDELT (15-30s per keyword)...")
        df, effective_days, fallback_kw = news_loader.load_recent_articles(keyword_set, cache_db)
        ss.news_df = df
        progress.progress(100, text="Done.")
        if df.empty:
            ss.status = f"No news for '{keyword_set}' even after expanding to {effective_days} days."
            status.warning(ss.status)
        else:
            base = f"Loaded {len(df)} articles for '{keyword_set}' (lookback = {effective_days} days)"
            if fallback_kw:
                ss.status = f"{base}. GDELT unavailable — used Google News RSS for: {', '.join(sorted(fallback_kw))}."
                status.warning(ss.status)
            else:
                ss.status = f"{base}."
                status.success(ss.status)
    except Exception as e:
        ss.status = f"News load failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()


def _score_sentiment_live(cfg: dict, cache_db: Path) -> None:
    """Score sentiment with progressive UI updates after each article."""
    ss = st.session_state
    if ss.news_df is None or ss.news_df.empty:
        st.warning("Load News first.")
        return

    scfg = cfg["signals"]["sentiment"]
    label = f"Scoring sentiment with {scfg['ollama_model']}..."
    status = st.empty()
    progress = st.progress(0, text=label)
    table_slot = st.empty()  # filled with the partial scored DataFrame as we go

    display_cols = ["published_at", "title", "score", "label", "reasoning"]

    def on_progress(partial: pd.DataFrame, count: int, total: int) -> None:
        progress.progress(int(100 * count / max(total, 1)),
                          text=f"{label} [{count}/{total}]")
        cols = [c for c in display_cols if c in partial.columns]
        table_slot.dataframe(partial[cols].tail(50), use_container_width=True, hide_index=True)

    try:
        status.info(label)
        result = sentiment.score_articles(
            ss.news_df,
            model=scfg["ollama_model"],
            ollama_url=scfg["ollama_url"],
            cache_db=cache_db,
            batch_size=scfg["batch_size"],
            progress_callback=on_progress,
        )
        ss.sentiment_df = result
        progress.progress(100, text="Done.")
        ss.status = f"Scored {len(result)} articles."
        status.success(ss.status)
    except Exception as e:
        ss.status = f"Sentiment scoring failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()
        # Leave table_slot filled — it now shows the final scored set.


# ========================================================== Forecast ===

def _forecast_tab(cfg: dict) -> None:
    ss = st.session_state
    st.markdown("#### AI time-series forecast ⓘ")
    st.caption(
        "Pick a model, set a horizon, click **Predict** for a forward forecast or "
        "**Walk-forward backtest** for accuracy on historical windows. "
        "**Kronos** (NeoQuasar/Kronos-small) is K-line aware and uses full OHLCV; "
        "**TimesFM 2.5** (google/timesfm-2.5-200m) is a univariate foundation model on Close. "
        "Both download from HuggingFace on first use (~100 MB / ~800 MB) and cache locally. "
        "**Naive drift** is a fast linear-extrapolation baseline."
    )

    if ss.ohlcv is None:
        st.info("Load data in the sidebar first.")
        return

    models_cfg = cfg["forecast"]["models"]
    model_keys = list(models_cfg.keys())
    model_labels = {k: v["label"] for k, v in models_cfg.items()}

    with st.expander("Forecast controls", expanded=True):
        c1, c2, c3, c4 = st.columns(4)
        default_idx = model_keys.index(ss.forecast_model) if ss.forecast_model in model_keys else 0
        ss.forecast_model = c1.selectbox(
            "Model", options=model_keys, index=default_idx,
            format_func=lambda k: model_labels[k],
            help=(
                "Kronos: K-line foundation model from NeoQuasar, vendored from the upstream "
                "GitHub repo, takes full OHLCV. TimesFM 2.5: Google foundation model on Close "
                "via transformers, returns native quantile bands. Naive drift: linear "
                "extrapolation of recent slope — fast baseline."
            ),
        )
        ss.forecast_horizon = int(c2.number_input(
            "Horizon (bars)", min_value=1, max_value=252,
            value=int(ss.forecast_horizon), step=1,
            help="How many future bars to forecast. 21 ≈ 1 month of trading days.",
        ))
        ss.forecast_step = int(c3.number_input(
            "Walk-forward step", min_value=1, max_value=252,
            value=int(ss.forecast_step), step=1,
            help="Bars between successive train/test windows. Smaller = more (overlapping) evals.",
        ))
        ss.forecast_train_window = int(c4.number_input(
            "Train window (bars)", min_value=20, max_value=1000,
            value=int(ss.forecast_train_window), step=10,
            help="History per training fold. 252 ≈ one trading year.",
        ))

        b1, b2 = st.columns(2)
        if b1.button("Predict", use_container_width=True, type="primary",
                     help="Single forward forecast from the end of the loaded window."):
            _run_with_progress(
                label=f"Running {model_labels[ss.forecast_model]} forecast (horizon={ss.forecast_horizon})...",
                fn=lambda: forecast.predict(ss.ohlcv, ss.forecast_model, ss.forecast_horizon),
                target_attr="forecast_result",
            )
        if b2.button("Walk-forward backtest", use_container_width=True,
                     help=(
                         "Slides a train/test window through history and reports MAE / RMSE / "
                         "MAPE / directional accuracy."
                     )):
            _run_with_progress(
                label=f"Walk-forward {model_labels[ss.forecast_model]} (step={ss.forecast_step})...",
                fn=lambda: forecast.walk_forward_evaluate(
                    ss.ohlcv, ss.forecast_model, ss.forecast_horizon,
                    ss.forecast_step, int(ss.forecast_train_window),
                ),
                target_attr="forecast_eval_result",
            )

    result = ss.forecast_result
    if result is not None:
        st.markdown("##### Forward prediction")
        st.caption("Blue: recent close. Orange dash: forecasted path. Shaded band: model's uncertainty.")
        fig = _build_forecast_plot(ss.ohlcv, result, history_bars=120)
        st.plotly_chart(fig, use_container_width=True)

    eval_result = ss.forecast_eval_result
    if eval_result is not None:
        st.markdown("##### Walk-forward accuracy")
        m = eval_result.metrics
        c = st.columns(4)
        c[0].metric("MAE", f"{m['mae']:.3f}", help="Mean Absolute Error in price units. Lower is better.")
        c[1].metric("RMSE", f"{m['rmse']:.3f}", help="Penalizes large misses more than MAE.")
        c[2].metric("MAPE", f"{m['mape']:.2f}%", help="Scale-free percentage error.")
        c[3].metric("Directional acc.", f"{m['directional_acc']:.1f}%",
                    help="Fraction of bars where predicted direction matched actual.")
        st.line_chart(eval_result.pred_vs_actual)
        with st.expander(f"Raw pred-vs-actual ({len(eval_result.pred_vs_actual)} rows)", expanded=False):
            st.dataframe(eval_result.pred_vs_actual, use_container_width=True)

    # ----- Reliability sweep ---------------------------------------------
    _forecast_reliability_section(cfg)
    # ----- Monte Carlo forward paths -------------------------------------
    _forecast_mc_section(cfg)


def _forecast_reliability_section(cfg: dict) -> None:
    """Reliability sweep — model × horizon table, accuracy decay, lead-time decay,
    band calibration heatmap. Persists to SQLite so repeat runs are instant.
    """
    ss = st.session_state
    model_keys = list(cfg["forecast"]["models"].keys())
    model_labels = {k: v["label"] for k, v in cfg["forecast"]["models"].items()}

    with st.expander("Reliability analysis (multi-horizon backtest) ⓘ", expanded=False):
        st.caption(
            "Sweep walk-forward across **all selected models × all selected horizons**, "
            "with bootstrap 95% CIs on every metric and a skill score vs naive_drift. "
            "Answers: *at which horizons does the model beat the baseline, and how reliable "
            "is its confidence band?* Heavy models (Kronos especially) take a few minutes on "
            "the first run; results cache to SQLite so re-opening the tab is instant."
        )

        c1, c2 = st.columns([2, 1])
        ss.rb_models = c1.multiselect(
            "Models", options=model_keys,
            default=[m for m in ss.rb_models if m in model_keys] or ["naive_drift"],
            format_func=lambda k: model_labels.get(k, k),
            help=(
                "Pick which forecasters to include in the sweep. naive_drift is always "
                "used as the baseline for skill scoring (added automatically if absent)."
            ),
        )
        horizons_str = c2.text_input(
            "Horizons (comma-separated)",
            value=",".join(str(h) for h in ss.rb_horizons),
            help="Forecast lengths in bars. Defaults cover 1d, 1w, 2w, 1mo, 3mo, 6mo, 1y of trading days.",
        )
        try:
            ss.rb_horizons = sorted({int(x) for x in horizons_str.split(",") if x.strip()})
        except ValueError:
            st.warning("Horizons must be comma-separated integers. Keeping previous values.")

        c3, c4, c5 = st.columns(3)
        ss.rb_step = int(c3.number_input(
            "Step", min_value=1, max_value=252, value=int(ss.rb_step), step=1,
            help="Bars between successive train/test anchors. Smaller = more (overlapping) folds.",
        ))
        ss.rb_train_window = int(c4.number_input(
            "Train window (bars)", min_value=20, max_value=2000, value=int(ss.rb_train_window), step=10,
            help="History per fold. 252 ≈ 1 trading year.",
        ))
        ss.rb_bootstrap_n = int(c5.number_input(
            "Bootstrap N", min_value=100, max_value=5000, value=int(ss.rb_bootstrap_n), step=100,
            help="Resamples for the 95% CI on each metric. 500-1000 is the usual sweet spot.",
        ))

        force = st.checkbox(
            "Force re-run (skip cache)", value=False,
            help="Rebuild even if a cached result exists for this exact (ticker, dates, model, params).",
        )

        c_run, c_clear = st.columns([3, 1])
        run_clicked = c_run.button(
            "Run reliability sweep", type="primary", use_container_width=True,
            help=(
                "Run walk-forward at every selected (model × horizon) combination. "
                "Kronos at 7 horizons with default step can take 5-10 minutes the first time."
            ),
        )
        if c_clear.button("Clear cache", use_container_width=True,
                          help="Drop the SQLite-cached backtest table. Next run will be slow again."):
            cache_db = Path(cfg["data"]["cache_db_path"])
            from database import clear_forecast_backtest_cache
            n = clear_forecast_backtest_cache(cache_db)
            st.info(f"Cleared {n} cached backtest row(s).")

        if run_clicked:
            _run_reliability_sweep(cfg, force_refresh=force)

        report = ss.rb_report
        if report is not None:
            _render_reliability_report(report)


def _run_reliability_sweep(cfg: dict, force_refresh: bool) -> None:
    ss = st.session_state
    if ss.ohlcv is None:
        st.error("Load data in the sidebar first.")
        return
    if not ss.rb_models:
        st.warning("Pick at least one model.")
        return
    if not ss.rb_horizons:
        st.warning("Pick at least one horizon.")
        return

    status = st.empty()
    progress = st.progress(0, text="Initializing reliability sweep...")
    try:
        def cb(stage: str, frac: float):
            progress.progress(int(100 * max(0.0, min(1.0, frac))), text=f"Reliability sweep — {stage}")
            ss.status = f"Reliability sweep — {stage}"

        report = forecast_backtest.compare_models_cached(
            df=ss.ohlcv,
            models=ss.rb_models,
            horizons=ss.rb_horizons,
            step=ss.rb_step,
            train_window=ss.rb_train_window,
            bootstrap_n=ss.rb_bootstrap_n,
            ticker=ss.ticker,
            interval=ss.interval,
            cache_db=Path(cfg["data"]["cache_db_path"]),
            force_refresh=force_refresh,
            progress_callback=cb,
        )
        ss.rb_report = report
        progress.progress(100, text="Done.")
        ss.status = f"Reliability sweep done ({len(report.models)} models × {len(report.horizons)} horizons)."
        status.success(ss.status)
    except Exception as e:
        ss.status = f"Reliability sweep failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()


def _render_reliability_report(report) -> None:
    """Headline table + 3 charts: accuracy decay, lead-time decay, calibration heatmap."""
    ss = st.session_state
    cfg = config.load()
    model_labels = {k: v["label"] for k, v in cfg["forecast"]["models"].items()}

    # --- 1. Headline table ----------------------------------------------
    rows = []
    for model in report.models:
        for h in report.horizons:
            r = report.reports[model][h]
            point_mape, lo_mape, hi_mape = r.metrics_ci["mape"]
            point_mae, lo_mae, hi_mae = r.metrics_ci["mae"]
            rows.append({
                "model": model_labels.get(model, model),
                "horizon": h,
                "MAE": f"{point_mae:.2f}",
                "MAE 95% CI": f"[{lo_mae:.2f}, {hi_mae:.2f}]",
                "MAPE %": f"{point_mape:.2f}",
                "MAPE 95% CI": f"[{lo_mape:.2f}, {hi_mape:.2f}]",
                "Dir. acc %": f"{r.metrics['dir_acc']:.1f}",
                "Coverage %": "n/a" if pd.isna(r.metrics["coverage_pct"]) else f"{r.metrics['coverage_pct']:.0f}",
                "Skill vs naive": f"{report.skill_scores[model][h]:+.3f}",
            })
    st.markdown("##### Headline metrics with 95% bootstrap CI")
    st.caption(
        "Skill vs naive: 1 - RMSE_model / RMSE_naive. **Positive = beats baseline**, "
        "0 = ties, negative = worse than baseline. Coverage is the % of test bars "
        "where the actual price fell inside the model's confidence band — should be "
        "near the band's nominal coverage (Kronos / naive_drift target ~68%, "
        "TimesFM uses 20-80 quantiles ≈ 60%)."
    )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    # --- 2. Accuracy-vs-horizon chart (MAPE with CI ribbon) -------------
    st.markdown("##### Accuracy decay — MAPE vs horizon")
    st.caption("Lower is better. Shaded ribbons are 95% bootstrap CI. Use this to spot the horizon at which a model loses to the naive baseline.")
    fig = _plot_accuracy_decay(report, model_labels)
    st.plotly_chart(fig, use_container_width=True)

    # --- 3. Lead-time decay (within one horizon) ------------------------
    st.markdown("##### Lead-time decay — MAE per bar ahead")
    st.caption("How error grows from +1 to +H bars *within* one chosen horizon. Pick the horizon below.")
    horizon_pick = st.selectbox(
        "Horizon for lead-time view",
        options=list(report.horizons),
        index=len(report.horizons) // 2,
        format_func=lambda h: f"horizon = {h}",
        key="rb_lead_horizon_pick",
        help=(
            "Pick one of the horizons from your sweep. The chart below shows how "
            "MAE grows at +1, +2, …, +H bars *within* this single horizon — useful "
            "for spotting where the model stops being useful inside a forecast."
        ),
    )
    fig2 = _plot_lead_time_decay(report, horizon_pick, model_labels)
    st.plotly_chart(fig2, use_container_width=True)

    # --- 4. Calibration heatmap -----------------------------------------
    st.markdown("##### Band calibration heatmap — observed coverage per lead time")
    st.caption(
        "Each row: one model at one horizon. Each cell: % of test bars where the actual "
        "price fell inside the model's confidence band at that lead time. Closer to the "
        "model's nominal band % (60-68%) is better. Far below = model is overconfident."
    )
    fig3 = _plot_calibration_heatmap(report, model_labels)
    if fig3 is not None:
        st.plotly_chart(fig3, use_container_width=True)
    else:
        st.info("No model in this sweep produced confidence bands — calibration view skipped.")


def _plot_accuracy_decay(report, model_labels: dict) -> go.Figure:
    fig = go.Figure()
    colors = {"naive_drift": "#90a4ae", "kronos": "#ffa726", "timesfm": "#42a5f5"}
    for model in report.models:
        xs = list(report.horizons)
        point = [report.reports[model][h].metrics_ci["mape"][0] for h in xs]
        lo = [report.reports[model][h].metrics_ci["mape"][1] for h in xs]
        hi = [report.reports[model][h].metrics_ci["mape"][2] for h in xs]
        color = colors.get(model, None)
        label = model_labels.get(model, model)
        dash = "dot" if model == report.baseline else "solid"

        # CI ribbon
        fig.add_trace(go.Scatter(
            x=xs + xs[::-1], y=hi + lo[::-1],
            fill="toself", fillcolor=_rgba(color, 0.15),
            line=dict(color="rgba(0,0,0,0)"), name=f"{label} CI", showlegend=False, hoverinfo="skip",
        ))
        fig.add_trace(go.Scatter(
            x=xs, y=point, mode="lines+markers", name=label,
            line=dict(color=color, dash=dash, width=2),
            hovertemplate=f"{label}<br>h=%{{x}}<br>MAPE=%{{y:.2f}}%<extra></extra>",
        ))
    fig.update_layout(
        template="plotly_dark", height=380,
        xaxis_title="Horizon (bars)", yaxis_title="MAPE (%)",
        margin=dict(l=40, r=20, t=30, b=30),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def _plot_lead_time_decay(report, horizon: int, model_labels: dict) -> go.Figure:
    fig = go.Figure()
    colors = {"naive_drift": "#90a4ae", "kronos": "#ffa726", "timesfm": "#42a5f5"}
    for model in report.models:
        r = report.reports[model][horizon]
        xs = list(range(1, horizon + 1))
        ys = r.lead_time_mae.tolist()
        label = model_labels.get(model, model)
        fig.add_trace(go.Scatter(
            x=xs, y=ys, mode="lines+markers", name=label,
            line=dict(color=colors.get(model), dash="dot" if model == report.baseline else "solid"),
            hovertemplate=f"{label}<br>lead=+%{{x}}<br>MAE=%{{y:.3f}}<extra></extra>",
        ))
    fig.update_layout(
        template="plotly_dark", height=340,
        xaxis_title="Lead time (bars ahead)", yaxis_title="MAE (price units)",
        margin=dict(l=40, r=20, t=30, b=30),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def _plot_calibration_heatmap(report, model_labels: dict) -> go.Figure | None:
    rows: list[str] = []
    matrix: list[list[float | None]] = []
    max_h = max(report.horizons)
    for model in report.models:
        for h in report.horizons:
            r = report.reports[model][h]
            if r.lead_time_coverage is None:
                continue
            row_label = f"{model_labels.get(model, model)} — h={h}"
            padded = list(r.lead_time_coverage) + [None] * (max_h - h)
            rows.append(row_label)
            matrix.append(padded)
    if not rows:
        return None
    fig = go.Figure(data=go.Heatmap(
        z=matrix, y=rows, x=list(range(1, max_h + 1)),
        zmin=0, zmax=100, colorscale="RdYlGn",
        hovertemplate="%{y}<br>lead +%{x}<br>coverage=%{z:.0f}%<extra></extra>",
        colorbar=dict(title="cov %"),
    ))
    fig.update_layout(
        template="plotly_dark", height=max(220, 30 * len(rows) + 60),
        xaxis_title="Lead time (bars ahead)",
        margin=dict(l=40, r=20, t=20, b=30),
    )
    return fig


def _rgba(hex_or_name: str | None, alpha: float) -> str:
    """Cheap hex → rgba string for fill ribbons."""
    palette = {"naive_drift": (144, 164, 174), "kronos": (255, 167, 38), "timesfm": (66, 165, 245)}
    if hex_or_name and hex_or_name.startswith("#") and len(hex_or_name) == 7:
        r, g, b = int(hex_or_name[1:3], 16), int(hex_or_name[3:5], 16), int(hex_or_name[5:7], 16)
        return f"rgba({r},{g},{b},{alpha})"
    rgb = palette.get(hex_or_name or "", (128, 128, 128))
    return f"rgba({rgb[0]},{rgb[1]},{rgb[2]},{alpha})"


_MC_METHODS = [
    ("historical_sim",        "Historical simulation (model-free, recommended)", True),
    ("model_sampling",        "Model path sampling (Kronos)",                    True),
    ("block_bootstrap",       "Block bootstrap CIs (coming soon)",               False),
    ("var_cvar",              "VaR / CVaR (uses paths from any method above)",   True),
    ("regime_conditional",    "Regime-conditional paths (coming soon)",          False),
    ("antithetic",            "Antithetic variates (coming soon)",               False),
    ("timesfm_synthetic",     "TimesFM synthetic paths (coming soon)",           False),
]


def _forecast_mc_section(cfg: dict) -> None:
    """Monte Carlo expander — historical simulation primary, model sampling secondary, others placeholders."""
    ss = st.session_state
    model_keys = list(cfg["forecast"]["models"].keys())
    model_labels = {k: v["label"] for k, v in cfg["forecast"]["models"].items()}

    with st.expander("Monte Carlo — path distribution & risk metrics ⓘ", expanded=False):
        st.caption(
            "Build a **distribution of possible futures** for the loaded ticker, then derive "
            "risk metrics and probability questions from it. Two methods generate the "
            "distribution today (others are slotted in and will be wired up incrementally):\n\n"
            "• **Historical simulation** — bootstrap N synthetic paths from the past return "
            "distribution. No forecaster needed; the only assumption is *the past is a fair "
            "sample of the future*. Default and recommended.\n\n"
            "• **Model path sampling** — call a sampling-based model (Kronos) N times. Each "
            "call draws a different future. Slow but uses the model's learned patterns."
        )

        if ss.ohlcv is None:
            st.info("Load data in the sidebar first.")
            return

        ss.mc_method = st.selectbox(
            "Method", options=[m[0] for m in _MC_METHODS],
            index=[m[0] for m in _MC_METHODS].index(ss.get("mc_method", "historical_sim")),
            format_func=lambda k: dict((m[0], m[1]) for m in _MC_METHODS)[k],
            help=(
                "Pick the Monte Carlo technique to run. Historical simulation is the "
                "model-free baseline (fast, no Kronos call). Model path sampling drives "
                "the chosen forecaster N times. Coming-soon entries are stubs."
            ),
            key="mc_method_select",
        )
        method = ss.mc_method
        method_info = dict((m[0], (m[1], m[2])) for m in _MC_METHODS)[method]
        if not method_info[1]:
            st.warning(
                f"**{method_info[0]}** is not implemented yet — slot is reserved in the UI "
                "so we can add it incrementally. See `forecast_backtest.py` placeholders."
            )

        # Method-specific controls
        if method == "historical_sim":
            _mc_historical_controls()
        elif method == "model_sampling":
            _mc_model_controls(cfg, model_keys, model_labels)
        elif method == "var_cvar":
            _mc_var_cvar_controls()
        else:
            # placeholder methods: still show the explanation, no Run button
            pass

        # Common path-result rendering (envelope + target probability)
        if ss.mc_paths_df is not None and not ss.mc_paths_df.empty:
            paths = ss.mc_paths_df
            env = forecast_backtest.path_envelope(paths)
            st.markdown("##### Path envelope")
            st.caption(f"Source: **{ss.get('mc_paths_source', '?')}** — {paths.shape[1]} paths × {paths.shape[0]} bars.")
            fig = _plot_mc_envelope(ss.ohlcv, paths, env)
            st.plotly_chart(fig, use_container_width=True)

            st.markdown("##### Probability widget")
            last_close = float(ss.ohlcv["Close"].iloc[-1])
            default_target = round(last_close * 1.02, 2)
            target = st.number_input(
                "Target price", min_value=0.0, value=default_target, step=0.5,
                help="Fraction of generated paths whose close exceeds this price at each lead time.",
                key="mc_target_input",
            )
            probs = forecast_backtest.target_probability(paths, float(target))
            prob_df = pd.DataFrame({"lead": list(range(1, len(probs) + 1)),
                                    f"P(close ≥ {target:.2f}) %": probs.values})
            st.line_chart(prob_df.set_index("lead"))


def _mc_historical_controls() -> None:
    ss = st.session_state
    st.caption(
        "Resamples log returns from the loaded window. **IID** (block_size=1) treats each "
        "return as independent — fastest, slightly underestimates uncertainty in trending "
        "markets. **Block** (block_size>1) samples contiguous blocks of returns to preserve "
        "volatility clustering and short-term autocorrelation. Typical block size on daily "
        "data: 5-20."
    )
    c1, c2, c3 = st.columns(3)
    horizon = int(c1.number_input(
        "Horizon (bars)", min_value=1, max_value=504, value=int(ss.get("mc_hist_horizon", 21)),
        step=1, key="mc_hist_horizon",
        help="Bars per path. Up to 504 (~2y of daily data).",
    ))
    n_paths = int(c2.number_input(
        "Number of paths (N)", min_value=100, max_value=10000,
        value=int(ss.get("mc_hist_n_paths", 1000)), step=100, key="mc_hist_n_paths",
        help="More paths = tighter quantile estimates. Cheap — 1000 IID paths run in milliseconds.",
    ))
    block_size = int(c3.number_input(
        "Block size", min_value=1, max_value=60,
        value=int(ss.get("mc_hist_block_size", 5)), step=1, key="mc_hist_block_size",
        help="1 = IID bootstrap. >1 = moving block bootstrap. 5-20 is typical on daily bars.",
    ))

    if st.button("Run historical simulation", type="primary",
                 help="Generates N synthetic paths from the past returns. Sub-second for typical settings.",
                 key="mc_hist_run_btn"):
        _run_historical_paths(horizon, n_paths, block_size)


def _mc_model_controls(cfg: dict, model_keys: list, model_labels: dict) -> None:
    ss = st.session_state
    st.caption(
        "Calls the chosen forecaster N times. Only **Kronos** (sampling-based) produces "
        "meaningfully different paths per call; naive_drift and TimesFM are deterministic — "
        "their N paths collapse to a single line."
    )
    c1, c2, c3 = st.columns(3)
    ss.mc_model = c1.selectbox(
        "Model", options=model_keys,
        index=model_keys.index(ss.mc_model) if ss.mc_model in model_keys else 0,
        format_func=lambda k: model_labels.get(k, k),
        help="Kronos = real path distribution. naive_drift / TimesFM = repeated identical points.",
        key="mc_model_select_model",
    )
    horizon = int(c2.number_input(
        "Horizon (bars)", min_value=1, max_value=128,
        value=int(ss.get("mc_model_horizon", 10)), step=1, key="mc_model_horizon",
        help="Forecast length per path. Capped at 128 (TimesFM internal limit).",
    ))
    ss.mc_n_paths = int(c3.number_input(
        "Number of paths (N)", min_value=10, max_value=500,
        value=int(ss.mc_n_paths), step=10, key="mc_model_n_paths",
        help="Kronos is slow — start at 50-100. Each path is a separate subprocess call.",
    ))
    if st.button("Generate paths", type="primary",
                 help="Run the model N times to build the path distribution. Cached only in this session.",
                 key="mc_model_run_btn"):
        _run_mc_paths(horizon)


def _mc_var_cvar_controls() -> None:
    ss = st.session_state
    paths = ss.get("mc_paths_df")
    if paths is None or paths.empty:
        st.info("Run **Historical simulation** or **Model path sampling** first to generate the path distribution this view operates on.")
        return
    st.caption(
        "**VaR(α)** at lead t = the α-quantile of the path closes — i.e. 'there's an α chance "
        "the close ends up at or below this price'. **CVaR(α)** = the *mean* outcome in that "
        "bad-tail scenario (always ≤ VaR). α = 5% is the regulator-standard convention."
    )
    alpha = float(st.slider(
        "Tail probability α", min_value=0.01, max_value=0.25,
        value=float(ss.get("mc_var_alpha", 0.05)), step=0.01, key="mc_var_alpha",
        help="Confidence level used for VaR / CVaR. 0.05 = '5% worst case'.",
    ))
    vc = forecast_backtest.var_cvar(paths, alpha=alpha)
    vc_plot = vc.copy()
    vc_plot.index = range(1, len(vc_plot) + 1)
    vc_plot.index.name = "lead"
    st.line_chart(vc_plot)
    last_close = float(ss.ohlcv["Close"].iloc[-1])
    final_var = float(vc["VaR"].iloc[-1])
    final_cvar = float(vc["CVaR"].iloc[-1])
    c1, c2, c3 = st.columns(3)
    c1.metric(f"VaR({alpha:.0%}) at +{len(vc)}", f"{final_var:.2f}",
              delta=f"{final_var - last_close:+.2f} vs last close",
              help=f"{alpha:.0%} chance the close ends at or below this price at the final lead time.")
    c2.metric(f"CVaR({alpha:.0%}) at +{len(vc)}", f"{final_cvar:.2f}",
              delta=f"{final_cvar - last_close:+.2f} vs last close",
              help="Mean close conditional on being in the bad tail.")
    c3.metric("Last close", f"{last_close:.2f}", help="Reference price for context.")


def _run_historical_paths(horizon: int, n_paths: int, block_size: int) -> None:
    ss = st.session_state
    status = st.empty()
    progress = st.progress(0, text="Bootstrapping historical paths...")
    try:
        progress.progress(40, text=f"Sampling {n_paths} paths × {horizon} bars (block={block_size})...")
        paths = forecast_backtest.historical_paths(
            ss.ohlcv, horizon=horizon, n_paths=n_paths, block_size=block_size,
        )
        ss.mc_paths_df = paths
        ss.mc_paths_source = (
            f"historical simulation ({'IID' if block_size == 1 else f'block bootstrap, block={block_size}'})"
        )
        progress.progress(100, text="Done.")
        ss.status = f"Historical simulation done ({paths.shape[1]} paths × {paths.shape[0]} bars)."
        status.success(ss.status)
    except Exception as e:
        ss.status = f"Historical simulation failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()


def _run_mc_paths(horizon: int) -> None:
    ss = st.session_state
    status = st.empty()
    progress = st.progress(0, text="Generating Monte Carlo paths...")
    try:
        def cb(stage: str, frac: float):
            progress.progress(int(100 * max(0.0, min(1.0, frac))), text=f"MC paths — {stage}")

        paths = forecast_backtest.mc_paths(
            ss.ohlcv, ss.mc_model, horizon, n_paths=ss.mc_n_paths,
            progress_callback=cb,
        )
        ss.mc_paths_df = paths
        ss.mc_paths_source = f"model path sampling ({ss.mc_model}, {paths.shape[1]} paths)"
        progress.progress(100, text="Done.")
        ss.status = f"MC paths done ({paths.shape[1]} paths × {paths.shape[0]} bars)."
        status.success(ss.status)
    except Exception as e:
        ss.status = f"MC paths failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()


def _plot_mc_envelope(ohlcv: pd.DataFrame, paths: pd.DataFrame, env: pd.DataFrame,
                     history_bars: int = 120) -> go.Figure:
    history = ohlcv["Close"].tail(history_bars)
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=history.index, y=history.values,
        mode="lines", name="Close", line=dict(color="#42a5f5", width=1.5),
    ))
    # p5-p95 ribbon
    fig.add_trace(go.Scatter(
        x=env.index, y=env["p95"], mode="lines",
        line=dict(color="rgba(255,167,38,0)"), showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        x=env.index, y=env["p05"], mode="lines",
        line=dict(color="rgba(255,167,38,0)"),
        fill="tonexty", fillcolor="rgba(255,167,38,0.12)",
        name="p05-p95",
    ))
    # p25-p75 ribbon
    fig.add_trace(go.Scatter(
        x=env.index, y=env["p75"], mode="lines",
        line=dict(color="rgba(255,167,38,0)"), showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        x=env.index, y=env["p25"], mode="lines",
        line=dict(color="rgba(255,167,38,0)"),
        fill="tonexty", fillcolor="rgba(255,167,38,0.25)",
        name="p25-p75",
    ))
    fig.add_trace(go.Scatter(
        x=env.index, y=env["p50"], mode="lines",
        line=dict(color="#ffa726", dash="dash", width=2),
        name="Median (p50)",
    ))
    fig.add_vline(x=history.index[-1], line=dict(color="#90a4ae", width=1, dash="dot"))
    fig.update_layout(
        template="plotly_dark", height=420,
        margin=dict(l=40, r=20, t=30, b=30),
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        xaxis_title="Date", yaxis_title="Close",
    )
    return fig


def _build_forecast_plot(ohlcv: pd.DataFrame, result, history_bars: int = 120) -> go.Figure:
    history = ohlcv["Close"].tail(history_bars)
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=history.index, y=history.values,
        mode="lines", name="Close", line=dict(color="#42a5f5", width=1.5),
    ))
    fig.add_trace(go.Scatter(
        x=result.predictions.index, y=result.predictions.values,
        mode="lines", name=f"Forecast ({result.model_name})",
        line=dict(color="#ffa726", width=2, dash="dash"),
    ))
    if result.upper is not None and result.lower is not None:
        fig.add_trace(go.Scatter(
            x=result.upper.index, y=result.upper.values,
            mode="lines", line=dict(color="rgba(255,167,38,0.0)"),
            showlegend=False, name="Upper",
        ))
        fig.add_trace(go.Scatter(
            x=result.lower.index, y=result.lower.values,
            mode="lines", name="Confidence band",
            line=dict(color="rgba(255,167,38,0.0)"),
            fill="tonexty", fillcolor="rgba(255,167,38,0.18)",
        ))
    fig.add_vline(x=history.index[-1], line=dict(color="#90a4ae", width=1, dash="dot"))
    fig.update_layout(
        template="plotly_dark", height=420,
        margin=dict(l=40, r=20, t=30, b=30),
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


# =========================================================== Settings ==

def _settings_tab(cfg: dict) -> None:
    """Persistent settings editor — writes back to `config.json`."""
    ss = st.session_state
    st.markdown("#### Settings ⓘ")
    st.caption(
        "All changes here persist to `config.json` and survive restarts. "
        "Use this to point sentiment scoring at a different Ollama model / endpoint, "
        "tune query throttling, or review the active keyword sets."
    )

    # --- Ollama ----------------------------------------------------------
    s_cfg = cfg.get("signals", {}).get("sentiment", {})
    st.markdown("##### Ollama (LLM sentiment scoring)")
    st.caption(
        "Ollama runs LLMs locally — nothing leaves your machine. Install from "
        "https://ollama.com, then `ollama pull <model>` to make it available. "
        "Smaller models (llama3.2:3b, qwen2.5:3b) are fast; 7B+ models give nuanced "
        "but slower scoring."
    )

    current_url = s_cfg.get("ollama_url", "http://localhost:11434")
    current_model = s_cfg.get("ollama_model", "llama3.2:3b")

    # Auto-fetch on first visit so the dropdown is populated immediately.
    # Sentinel: None = never tried; [] = tried, none found / unreachable.
    if ss.get("_ollama_models_cache") is None:
        _refresh_ollama_models(current_url, silent=True)

    col_url, col_refresh = st.columns([2, 1])
    new_url = col_url.text_input(
        "Ollama URL",
        value=current_url,
        help="Default is the local instance on port 11434. Use a remote host if Ollama runs elsewhere.",
    ).strip()

    if col_refresh.button("Refresh model list", use_container_width=True,
                          help=(
                              "Re-fetch the model list from Ollama. Use this after `ollama pull <name>` "
                              "or when you change the URL above."
                          )):
        _refresh_ollama_models(new_url, silent=False)

    available_models = ss.get("_ollama_models_cache") or []

    if available_models:
        # Hide embedding-only models from the chat-model dropdown — they can't be used for sentiment.
        chat_models = [m for m in available_models if not _is_embedding_model(m)]
        options = chat_models if current_model in chat_models else chat_models + [current_model]
        new_model = st.selectbox(
            "Model",
            options=options,
            index=options.index(current_model) if current_model in options else 0,
            help=(
                "Models currently pulled to your Ollama instance. Add more with "
                "`ollama pull <name>` in a terminal, then click **Refresh model list**. "
                "Embedding-only models (e.g. nomic-embed-*) are filtered out — they can't score sentiment."
            ),
        )
        st.caption(f"✓ Connected to {new_url} — {len(chat_models)} chat model(s) available.")
    else:
        # Fallback: free text + a clear hint about how to get the dropdown working.
        new_model = st.text_input(
            "Model",
            value=current_model,
            help=(
                "Model name as known to Ollama (e.g. 'llama3.2:3b'). Ollama appears unreachable; "
                "start it with `ollama serve` then click **Refresh model list**."
            ),
        ).strip()
        st.caption(f"⚠ Ollama not reachable at {new_url} — dropdown disabled. Falling back to free-text entry.")

    new_batch = int(st.number_input(
        "Batch size",
        min_value=1, max_value=64, value=int(s_cfg.get("batch_size", 8)), step=1,
        help=(
            "How many articles to score per UI progress step. Doesn't change throughput "
            "(Ollama scores one at a time), just how often the progress bar updates."
        ),
    ))

    # --- News / Trends throttling ---------------------------------------
    st.markdown("##### News & Trends throttling")
    st.caption(
        "GDELT (news) and Google Trends are free but rate-limit aggressively. "
        "Drop these values if you see HTTP errors or empty results."
    )

    n_cfg = cfg.get("signals", {}).get("news", {})
    n_col_max, n_col_rate, n_col_timeout = st.columns(3)
    new_max_news = int(n_col_max.number_input(
        "Max news articles per query",
        min_value=10, max_value=1000, value=int(n_cfg.get("max_results_per_query", 250)), step=10,
        help="Cap on GDELT results per keyword. 250 is a reasonable balance; lower if scoring takes too long.",
    ))
    new_news_rate = float(n_col_rate.number_input(
        "GDELT throttle (s between requests)",
        min_value=5.0, max_value=60.0,
        value=float(n_cfg.get("rate_limit_sleep_sec", 15.0)), step=1.0,
        help=(
            "Minimum gap between GDELT requests. Docs say 5s; we default to 15s "
            "because GDELT bans aggressively. Raise to 20-30s if you keep hitting 429s."
        ),
    ))
    new_news_timeout = int(n_col_timeout.number_input(
        "GDELT request timeout (s)",
        min_value=15, max_value=300,
        value=int(n_cfg.get("request_timeout_sec", 60)), step=5,
        help=(
            "How long to wait for GDELT to respond per request. Long date windows + many "
            "keywords can take 30-60s; raise this if you see 'Read timed out' errors."
        ),
    ))

    t_cfg = cfg.get("signals", {}).get("trends", {})
    col_geo, col_sleep = st.columns(2)
    new_geo = col_geo.text_input(
        "Google Trends geo",
        value=t_cfg.get("geo", ""),
        help="Empty = worldwide. ISO 2-letter code restricts to one country (e.g. 'US', 'DE').",
    ).strip().upper()
    new_sleep = float(col_sleep.number_input(
        "Trends sleep between requests (s)",
        min_value=0.0, max_value=10.0, value=float(t_cfg.get("rate_limit_sleep_sec", 1.0)), step=0.5,
        help="Wait between keyword requests. 1.0s is usually enough; raise if Google starts blocking.",
    ))

    # --- Keyword sets (read-only display) -------------------------------
    st.markdown("##### Active keyword sets")
    st.caption(
        "Edited in `config.json` → signals.keyword_sets. First entry is the default "
        "selection in the Signals tab. To add a new set, drop a key here and restart."
    )
    keyword_sets = cfg.get("signals", {}).get("keyword_sets", {})
    if keyword_sets:
        ks_df = pd.DataFrame(
            [{"set": k, "keywords": ", ".join(v)} for k, v in keyword_sets.items()]
        )
        st.dataframe(ks_df, use_container_width=True, hide_index=True)

    # --- Save ------------------------------------------------------------
    st.markdown("---")
    if st.button("Save settings to config.json", type="primary", use_container_width=True,
                 help="Writes changes to disk. The page reruns so the rest of the UI picks up new values."):
        new_cfg = dict(cfg)
        signals = dict(new_cfg.get("signals", {}))
        signals["sentiment"] = {
            **s_cfg,
            "ollama_url": new_url,
            "ollama_model": new_model,
            "batch_size": new_batch,
        }
        signals["news"] = {
            **n_cfg,
            "max_results_per_query": new_max_news,
            "rate_limit_sleep_sec": new_news_rate,
            "request_timeout_sec": new_news_timeout,
        }
        signals["trends"] = {**t_cfg, "geo": new_geo, "rate_limit_sleep_sec": new_sleep}
        new_cfg["signals"] = signals
        try:
            config.save(new_cfg)
            ss.status = "Settings saved to config.json."
            st.success(ss.status)
            st.rerun()
        except Exception as e:
            st.error(f"Save failed: {e}")


def _is_embedding_model(name: str) -> bool:
    """Heuristic — embedding model names usually contain 'embed' or 'bge'."""
    n = name.lower()
    return "embed" in n or n.startswith("bge-") or "bge:" in n


def _refresh_ollama_models(url: str, *, silent: bool) -> None:
    """Fetch /api/tags and stash the model list in session_state.

    `silent=True` (used for the auto-fetch on first tab visit) suppresses
    the success / warning banner so the tab doesn't open with a popup.
    Errors are always surfaced — silence on a connection failure would be
    worse than a quiet success.
    """
    ss = st.session_state
    status = st.empty()
    try:
        resp = requests.get(f"{url}/api/tags", timeout=5)
        resp.raise_for_status()
        data = resp.json()
        models = [m["name"] for m in data.get("models", [])]
        ss["_ollama_models_cache"] = models
        if not silent:
            if models:
                status.success(f"Connected — {len(models)} model(s) available: {', '.join(models)}")
            else:
                status.warning("Connected, but no models pulled. Run `ollama pull <name>` first.")
    except requests.exceptions.ConnectionError:
        ss["_ollama_models_cache"] = []
        if not silent:
            status.error(
                f"Could not reach {url}. Is Ollama running? "
                "Start it with `ollama serve` (or check the URL)."
            )
    except Exception as e:
        ss["_ollama_models_cache"] = []
        if not silent:
            status.error(f"Refresh failed: {e!r}")


# ============================================================ render ===

def render() -> None:
    cfg = config.load()
    _init_state(cfg)
    _sidebar(cfg)

    st.title("Trading Research Workbench")
    (tab_chart, tab_screener, tab_fund, tab_macro,
     tab_rank, tab_signals, tab_forecast, tab_settings) = st.tabs(TAB_LABELS)

    with tab_chart:
        _chart_tab(cfg)
    with tab_screener:
        ui_research.screener_tab(cfg)
    with tab_fund:
        ui_research.fundamentals_tab(cfg)
    with tab_macro:
        ui_research.macro_tab(cfg)
    with tab_rank:
        ui_research.ranking_tab(cfg)
    with tab_signals:
        _signals_tab(cfg)
    with tab_forecast:
        _forecast_tab(cfg)
    with tab_settings:
        _settings_tab(cfg)
