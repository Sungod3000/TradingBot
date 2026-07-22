"""Research tabs: Screener, Fundamentals, Macro, Ranking.

Each tab is a single function rendered inside its `st.tab` by ui.py. The
controls live at the top of the tab body (in `Controls` expanders) and the
results below — keeping the global sidebar clean and tab-specific clutter
contained to its own tab.

Universe picker uses `universe_loader.py` for Wikipedia-sourced indices
(S&P 500, NASDAQ-100, S&P MidCap 400, Dow Jones 30, DAX). Index fetches
are cached in session_state. Fundamentals load via the SQLite cache
backed by `database.py` so a 500-ticker S&P 500 screen is fast on re-runs.
"""

from __future__ import annotations

import json
from functools import partial
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

import data_loader
import database
import fundamentals as fund_mod
import macro_context
import ranking
import scoring
import stock_screener
import traffic_light
import universe_loader
from screening_rules import RULES, rule_meta


# --------------------------------------------------------------- init ----

def init_state(cfg: dict) -> None:
    """Session-state defaults for the four research tabs."""
    ss = st.session_state
    sc = cfg.get("screener", {})
    mc = cfg.get("macro", {})
    rk = cfg.get("scoring", {})

    ss.setdefault("screener_universe", list(sc.get("universe", [])))
    ss.setdefault("screener_universe_source", "Custom")
    ss.setdefault("screener_ruleset", list(sc.get("default_ruleset", [])))
    ss.setdefault("screener_results", None)
    ss.setdefault("screener_use_cache", True)

    ss.setdefault("fundamentals_data", None)
    ss.setdefault("fundamentals_ticker", None)
    ss.setdefault("fundamentals_force_refresh", False)

    ss.setdefault("macro_snapshot", None)
    ss.setdefault("sector_table", None)
    ss.setdefault("macro_lookback_days", int(mc.get("sector_lookback_days", 63)))
    ss.setdefault("macro_benchmark", mc.get("sector_benchmark", "SPY"))

    weights = rk.get("weights", {})
    ss.setdefault("weight_fundamental", float(weights.get("fundamental", 1.0)))
    ss.setdefault("weight_technical",   float(weights.get("technical", 1.0)))
    ss.setdefault("weight_sentiment",   float(weights.get("sentiment", 0.5)))
    ss.setdefault("weight_macro",       float(weights.get("macro", 0.5)))
    ss.setdefault("weight_risk",        float(weights.get("risk", 1.0)))
    tl = rk.get("traffic_light", {})
    ss.setdefault("band_green",  float(tl.get("green", 0.70)))
    ss.setdefault("band_yellow", float(tl.get("yellow", 0.40)))
    ss.setdefault("rank_passed_only", True)
    ss.setdefault("ranking_df", None)
    ss.setdefault("ranking_scores", None)


# ---------------------------------------------------- shared helpers ----

def _make_loader(cfg: dict):
    """OHLCV loader partial bound to the current Asset settings."""
    ss = st.session_state
    return partial(
        data_loader.load_ohlcv,
        provider=ss.provider,
        cache_db=Path(cfg["data"]["cache_db_path"]),
        api_key_env=cfg["data"]["alpha_vantage_api_key_env"],
    )


def _cache_db(cfg: dict) -> Path:
    return Path(cfg["data"]["cache_db_path"])


def _fmt(v, spec: str) -> str:
    return spec.format(v) if v is not None else "—"

def _fmt_pct(v) -> str:
    return f"{v*100:.1f}%" if v is not None else "—"

def _fmt_pct_raw(v) -> str:
    return f"{v:.1f}%" if v is not None else "—"

def _fmt_money(v) -> str:
    if v is None:
        return "—"
    abs_v = abs(v)
    if abs_v >= 1e12: return f"{v/1e12:.2f}T"
    if abs_v >= 1e9:  return f"{v/1e9:.2f}B"
    if abs_v >= 1e6:  return f"{v/1e6:.2f}M"
    return f"{v:,.0f}"


def _rule_kwargs_summary(spec: dict) -> str:
    """One-line `min_pct=10%, max_pct=-2%` for rule cards."""
    args = {k: v for k, v in spec.items() if k != "name"}
    if not args:
        return ""
    def fmt(v):
        if isinstance(v, float) and -1 <= v <= 1:
            return f"{v*100:+.0f}%"
        if isinstance(v, float):
            return f"{v:.2f}"
        return str(v)
    return ", ".join(f"{k}={fmt(v)}" for k, v in args.items())


# ============================================================ Screener ===

def screener_tab(cfg: dict) -> None:
    ss = st.session_state
    st.markdown("#### Stock screener ⓘ")
    st.caption(
        "Filter a universe of tickers by configurable rules. Pick an index "
        "(constituents fetched from Wikipedia) or paste your own list. "
        "Fundamentals are SQLite-cached so re-screens on the same universe are fast. "
        "Passed tickers feed the **Ranking** tab automatically."
    )

    _screener_controls(cfg)
    _screener_results(cfg)


def _screener_controls(cfg: dict) -> None:
    ss = st.session_state
    with st.expander("Controls — universe, rules, run", expanded=True):
        # --- Universe picker -------------------------------------------------
        c_pick, c_count = st.columns([2, 1])
        sources = universe_loader.available()
        source_idx = sources.index(ss.screener_universe_source) if ss.screener_universe_source in sources else 0
        new_source = c_pick.selectbox(
            "Universe source",
            options=sources, index=source_idx,
            help=(
                "Custom: use the textarea below. Indices fetch constituents from Wikipedia "
                "(no API key). Tickers are auto-converted to yfinance format — US class shares "
                "use '-' (BRK-B), DAX members get '.DE' suffix (SAP.DE)."
            ),
        )
        if new_source != ss.screener_universe_source:
            ss.screener_universe_source = new_source
            if new_source != "Custom":
                _fetch_universe(new_source)

        c_count.metric("Tickers", str(len(ss.screener_universe)),
                       help="Current universe size. Large universes (>200) take longer to screen.")

        universe_text = st.text_area(
            "Universe (editable)",
            value=", ".join(ss.screener_universe),
            height=80,
            help=(
                "Comma-separated tickers in yfinance format. Edits persist for this session. "
                "Picking an index above overwrites this with the index members."
            ),
        )
        ss.screener_universe = [t.strip().upper() for t in universe_text.split(",") if t.strip()]

        # --- Active rules with operational definitions -----------------------
        st.markdown("**Active rules**")
        st.caption("Each rule is one pass/fail check. Thresholds in `config.json` → screener.default_ruleset.")
        if not ss.screener_ruleset:
            st.info("No rules active. Edit `config.json` → screener.default_ruleset.")
        else:
            for spec in ss.screener_ruleset:
                _render_rule_card(spec)

        # TBD rules — show under a collapsed expander for transparency.
        tbd = [name for name, meta in RULES.items() if "TBD" in (meta.get("label") or "")]
        if tbd:
            with st.expander(f"Pending operationalization ({len(tbd)} rules — not yet usable)", expanded=False):
                st.caption("From the original architecture spec but missing a measurable threshold.")
                for name in tbd:
                    _render_rule_card({"name": name}, tbd=True)

        # --- Cache + run -----------------------------------------------------
        c_cache, c_clear = st.columns([3, 1])
        ss.screener_use_cache = c_cache.checkbox(
            "Use fundamentals cache", value=bool(ss.screener_use_cache),
            help=(
                "Reuse cached fundamentals from SQLite (data/cache.sqlite). "
                "First screen of a 500-ticker universe takes ~10 min (yfinance fetches); "
                "subsequent screens are sub-second from cache."
            ),
        )
        if c_clear.button("Clear cache", help="Drop all cached fundamentals rows. Next screen re-fetches from yfinance."):
            n = database.clear_fundamentals_cache(_cache_db(cfg))
            ss.status = f"Cleared {n} fundamentals cache rows."
            st.success(ss.status)

        if st.button("Run screen", type="primary", use_container_width=True,
                     help=(
                         f"Iterate {len(ss.screener_universe)} tickers, apply each active rule, "
                         "and surface a pass/fail per ticker. Passed tickers feed Ranking."
                     )):
            _run_screen(cfg)


def _fetch_universe(source: str) -> None:
    ss = st.session_state
    status = st.empty()
    progress = st.progress(0, text=f"Fetching {source} constituents from Wikipedia...")
    try:
        progress.progress(50, text=f"Parsing {source} page...")
        tickers = universe_loader.fetch(source)
        progress.progress(100, text="Done.")
        ss.screener_universe = tickers
        ss.status = f"Loaded {len(tickers)} tickers from {source}."
        status.success(ss.status)
    except Exception as e:
        ss.status = f"Universe fetch failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()


def _render_rule_card(spec: dict, *, tbd: bool = False) -> None:
    """Compact rule card: label + threshold + definition + source + why."""
    meta = rule_meta(spec["name"])
    label = meta.get("label", spec["name"])
    args_summary = _rule_kwargs_summary(spec)
    title = f"**{label}**" + (f" — `{args_summary}`" if args_summary else "")
    if tbd:
        title = "⚠️ " + title + "  *(not yet usable)*"
    st.markdown(title)
    if meta.get("definition"):
        st.caption(f"Definition: `{meta['definition']}`")
    if meta.get("source"):
        st.caption(f"Source: {meta['source']}")
    if meta.get("why"):
        st.caption(f"Why: {meta['why']}")


def _screener_results(cfg: dict) -> None:
    ss = st.session_state
    results = ss.screener_results
    if not results:
        st.info("Configure universe and rules above, then click **Run screen**.")
        return

    passed = [r for r in results if r.passed]
    st.markdown(f"##### Results — {len(passed)} of {len(results)} passed all rules")

    df = stock_screener.to_dataframe(results)
    summary = df[["passed", "pass_count"]].copy()
    summary.insert(0, "status", summary["passed"].map(lambda b: "🟢" if b else "🔴"))
    st.dataframe(summary, use_container_width=True)

    ok_cols = [c for c in df.columns if c.endswith("__ok")]
    note_cols = [c for c in df.columns if c.endswith("__note")]
    with st.expander("Rule-by-rule details", expanded=False):
        st.caption("`*__ok` = pass flag; `*__note` = human-readable why-or-why-not for that ticker.")
        st.dataframe(df[["passed"] + ok_cols + note_cols], use_container_width=True)


def _run_screen(cfg: dict) -> None:
    ss = st.session_state
    universe = ss.screener_universe
    if not universe:
        st.error("Universe is empty.")
        return

    cache_db = _cache_db(cfg) if ss.screener_use_cache else None
    loader = _make_loader(cfg)
    status = st.empty()
    progress = st.progress(0, text="Running screen...")
    try:
        n = len(universe)
        results = []
        for i, ticker in enumerate(universe):
            progress.progress(int(100 * i / max(n, 1)), text=f"Screening {ticker} ({i+1}/{n})")
            r = stock_screener.screen_one(
                ticker, ss.screener_ruleset,
                load_fn=loader, cache_db=cache_db,
                start=str(ss.start), end=str(ss.end), interval=ss.interval,
            )
            results.append(r)
        progress.progress(100, text="Done.")
        ss.screener_results = results
        passed = sum(1 for r in results if r.passed)
        ss.status = f"Screen done: {passed} of {n} tickers passed."
        status.success(ss.status)
    except Exception as e:
        ss.status = f"Screen failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()


# ======================================================== Fundamentals ===

def fundamentals_tab(cfg: dict) -> None:
    ss = st.session_state
    st.markdown(f"#### Fundamentals — {ss.ticker} ⓘ")
    st.caption(
        "Per-ticker snapshot of valuation, growth, profitability, leverage, cash. "
        "Source: yfinance `.info` + `.financials` + `.balance_sheet` + `.cashflow`. "
        "Cached in SQLite. Missing fields are listed explicitly — never silently zeroed."
    )

    with st.expander("Controls", expanded=True):
        c_load, c_refresh = st.columns([3, 1])
        if c_load.button(f"Load fundamentals for {ss.ticker}", type="primary", use_container_width=True,
                         help="Hits the cache first; fetches from yfinance only on miss or refresh."):
            _load_fundamentals(cfg, ss.ticker, force_refresh=False)
        if c_refresh.button("Force refresh", help="Bypass the cache and re-fetch from yfinance."):
            _load_fundamentals(cfg, ss.ticker, force_refresh=True)

    if ss.fundamentals_data is None or ss.fundamentals_ticker != ss.ticker:
        st.info(f"Set ticker in sidebar Asset section, then click **Load fundamentals** above. Current ticker: **{ss.ticker}**.")
        return

    f = ss.fundamentals_data
    st.markdown("##### Valuation & growth")
    c = st.columns(4)
    c[0].metric("P/E", _fmt(f.pe, "{:.1f}"),
                help="Trailing 12-month price/earnings. Lower = cheaper relative to current profits.")
    c[1].metric("PEG", _fmt(f.peg, "{:.2f}"),
                help="P/E divided by expected earnings growth. <1 traditionally 'cheap for growth'; ≥2 'expensive'.")
    c[2].metric("Revenue growth (YoY)", _fmt_pct(f.revenue_growth_yoy),
                help="Source: yfinance .info.revenueGrowth (trailing 12 months).")
    c[3].metric("EPS growth (YoY)", _fmt_pct(f.eps_growth_yoy),
                help="Source: yfinance .info.earningsGrowth (trailing 12 months).")

    st.markdown("##### Profitability & balance sheet")
    c = st.columns(4)
    c[0].metric("Operating margin", _fmt_pct(f.operating_margin),
                help="Operating income / revenue. Pricing power before interest and taxes.")
    c[1].metric("Return on equity", _fmt_pct(f.return_on_equity),
                help="Net income / equity. How efficiently shareholder capital is deployed.")
    c[2].metric("Debt / Equity", _fmt(f.debt_to_equity, "{:.2f}"),
                help="Total debt / stockholders equity. >1 = more debt than equity.")
    c[3].metric("Free cashflow (TTM)", _fmt_money(f.free_cashflow_ttm),
                help="Operating cashflow minus capex. Positive FCF = the business funds itself.")

    st.markdown("##### Size & valuation band")
    c = st.columns(2)
    c[0].metric("Market cap", _fmt_money(f.market_cap),
                help="Shares outstanding × last close.")
    c[1].metric("PEG band", fund_mod.peg_band(f.peg),
                help="cheap (PEG<1) / fair (1–2) / expensive (≥2) / unknown.")

    if f.missing:
        st.warning(
            "Missing fields (not zeroed): " + ", ".join(f.missing) +
            ". yfinance coverage is patchy outside US large-caps."
        )


def _load_fundamentals(cfg: dict, ticker: str, *, force_refresh: bool) -> None:
    ss = st.session_state
    status = st.empty()
    progress = st.progress(0, text=f"Loading fundamentals for {ticker}...")
    try:
        progress.progress(40, text="Calling yfinance..." if force_refresh else "Checking cache...")
        f = fund_mod.load_fundamentals(
            ticker,
            cache_db=_cache_db(cfg),
            force_refresh=force_refresh,
        )
        progress.progress(100, text="Done.")
        ss.fundamentals_data = f
        ss.fundamentals_ticker = ticker
        src = "from yfinance (forced)" if force_refresh else "from cache or yfinance"
        ss.status = f"Loaded fundamentals for {ticker} {src} ({len(f.missing)} field(s) missing)."
        status.success(ss.status)
    except Exception as e:
        ss.status = f"Fundamentals load failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()


# =============================================================== Macro ===

def macro_tab(cfg: dict) -> None:
    ss = st.session_state
    st.markdown("#### Macro context ⓘ")
    st.caption(
        "Headline US macro series from FRED (free CSV, no API key) + sector ETF "
        "relative strength. Regime label = count of risk-off flags. "
        "Informational only — never a hard buy/sell trigger."
    )

    with st.expander("Controls", expanded=True):
        c1, c2 = st.columns(2)
        ss.macro_lookback_days = int(c1.slider(
            "Sector lookback (days)",
            min_value=21, max_value=252, value=int(ss.macro_lookback_days), step=5,
            help="Trailing window for sector relative-strength. 21 ≈ 1 month, 63 ≈ 3 months, 252 ≈ 1 year.",
        ))
        ss.macro_benchmark = c2.text_input(
            "Benchmark", value=ss.macro_benchmark,
            help="Reference index/ETF for relative-strength. Default SPY = S&P 500 ETF.",
        ).strip().upper()

        b1, b2 = st.columns(2)
        if b1.button("Load regime snapshot", type="primary", use_container_width=True,
                     help=(
                         "Pulls 5 FRED series (Fed Funds, CPI→YoY, Unemployment, 10y-2y curve, VIX) "
                         "and aggregates risk-off flags into a 🟢/🟡/🔴 regime label."
                     )):
            _load_macro_snapshot()
        if b2.button("Load sector rotation", use_container_width=True,
                     help=(
                         "Trailing return of each US sector SPDR vs the benchmark over the lookback window. "
                         "Positive bar = outperforming; negative = underperforming."
                     )):
            _load_sector_rotation(cfg)

    snap = ss.macro_snapshot
    if snap is not None:
        badge = {"risk-on": "🟢", "mixed": "🟡", "risk-off": "🔴"}.get(snap.label, "⚪")
        st.markdown(f"##### Regime: {badge} **{snap.label}**")
        c = st.columns(5)
        c[0].metric("Inflation YoY",     _fmt_pct_raw(snap.inflation_yoy),
                    help="CPI year-over-year, computed from FRED CPIAUCSL series.")
        c[1].metric("Fed funds",         _fmt(snap.fed_funds, "{:.2f}%"),
                    help="FRED FEDFUNDS — effective federal funds rate, monthly.")
        c[2].metric("Unemployment",      _fmt(snap.unemployment, "{:.1f}%"),
                    help="FRED UNRATE — US civilian unemployment rate.")
        c[3].metric("Yield curve 10y-2y", _fmt(snap.yield_curve, "{:+.2f}"),
                    help="FRED T10Y2Y — 10y minus 2y Treasury spread. Negative = inverted (historical recession proxy).")
        c[4].metric("VIX",               _fmt(snap.vix, "{:.1f}"),
                    help="FRED VIXCLS — CBOE Volatility Index. >25 typically marks elevated equity stress.")

        st.markdown("##### Risk-off flags")
        st.caption("Coarse binary checks. ≥3 active → 🔴 risk-off; 0 active → 🟢 risk-on; otherwise 🟡 mixed.")
        flags_df = pd.DataFrame(
            [{"flag": k, "active": "🔴 yes" if v else "🟢 no"} for k, v in snap.flags.items()]
        )
        st.dataframe(flags_df, use_container_width=True, hide_index=True)
        if snap.notes:
            with st.expander("Fetch notes (any failed series)", expanded=False):
                for n in snap.notes:
                    st.text(n)
    else:
        st.info("Click **Load regime snapshot** above to pull from FRED.")

    sectors = ss.sector_table
    if sectors is not None and not sectors.empty:
        st.markdown(f"##### Sector rotation — trailing {ss.macro_lookback_days}d vs {ss.macro_benchmark}")
        st.caption("Bars = sector ETF trailing return minus the benchmark's. Positive = leading, negative = lagging.")
        plot_df = sectors.copy().reset_index()
        plot_df["rel_pct"] = plot_df["rel"] * 100
        fig = px.bar(
            plot_df.dropna(subset=["rel_pct"]).sort_values("rel_pct"),
            x="rel_pct", y="sector", orientation="h",
            color="rel_pct", color_continuous_scale="RdYlGn",
            labels={"rel_pct": "vs benchmark (%)", "sector": ""},
        )
        fig.update_layout(
            template="plotly_dark", height=420,
            margin=dict(l=10, r=10, t=20, b=20),
            coloraxis_showscale=False,
        )
        st.plotly_chart(fig, use_container_width=True)


def _load_macro_snapshot() -> None:
    ss = st.session_state
    status = st.empty()
    progress = st.progress(0, text="Fetching FRED macro series...")
    try:
        progress.progress(40, text="Calling FRED CSV endpoints...")
        ss.macro_snapshot = macro_context.snapshot()
        progress.progress(100, text="Done.")
        ss.status = f"Regime snapshot: {ss.macro_snapshot.label}"
        status.success(ss.status)
    except Exception as e:
        ss.status = f"Macro snapshot failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()


def _load_sector_rotation(cfg: dict) -> None:
    ss = st.session_state
    status = st.empty()
    progress = st.progress(0, text="Loading sector ETFs...")
    try:
        loader = _make_loader(cfg)
        progress.progress(50, text="Computing relative strength...")
        import sector_rotation as sr
        sectors = sr.relative_strength(
            load_fn=loader,
            benchmark=ss.macro_benchmark or "SPY",
            start=str(ss.start), end=str(ss.end),
            lookback_days=int(ss.macro_lookback_days),
        )
        ss.sector_table = sectors
        progress.progress(100, text="Done.")
        ss.status = f"Loaded {len(sectors)} sectors vs {ss.macro_benchmark}."
        status.success(ss.status)
    except Exception as e:
        ss.status = f"Sector rotation failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()


# ============================================================ Ranking ===

def ranking_tab(cfg: dict) -> None:
    ss = st.session_state
    st.markdown("#### Scoring & ranking ⓘ")
    st.caption(
        "Final score = weighted average of fundamental + technical + sentiment + macro + risk "
        "sub-scores. Each sub-score is in [0, 1]. Per-ticker breakdown shows the raw inputs and "
        "each component's contribution. No blackbox totals."
    )

    if not ss.screener_results:
        st.info("Run the **Screener** first. Ranking operates on its results.")
        return

    with st.expander("Weights, bands, run", expanded=True):
        st.caption("Higher weight → larger share of the final score. Sub-scores remain in [0,1].")
        wc = st.columns(5)
        ss.weight_fundamental = float(wc[0].number_input(
            "Fundamental", min_value=0.0, max_value=5.0,
            value=float(ss.weight_fundamental), step=0.1,
            help="Composite of revenue/EPS growth, margins, ROE, D/E, FCF positivity.",
        ))
        ss.weight_technical = float(wc[1].number_input(
            "Technical", min_value=0.0, max_value=5.0,
            value=float(ss.weight_technical), step=0.1,
            help="Close vs SMA200, SMA50 vs SMA200, 1-month momentum.",
        ))
        ss.weight_sentiment = float(wc[2].number_input(
            "Sentiment", min_value=0.0, max_value=5.0,
            value=float(ss.weight_sentiment), step=0.1,
            help="External attention/tone. Per-ticker sentiment not wired yet — defaults to 'no data'.",
        ))
        ss.weight_macro = float(wc[3].number_input(
            "Macro", min_value=0.0, max_value=5.0,
            value=float(ss.weight_macro), step=0.1,
            help="Maps Macro tab's regime label (risk-on=1.0, mixed=0.5, risk-off=0.0).",
        ))
        ss.weight_risk = float(wc[4].number_input(
            "Risk", min_value=0.0, max_value=5.0,
            value=float(ss.weight_risk), step=0.1,
            help="Inverse of (annualized volatility + debt). Higher = lower-risk profile.",
        ))

        bc = st.columns(2)
        ss.band_green = float(bc[0].slider(
            "Green band ≥", min_value=0.0, max_value=1.0,
            value=float(ss.band_green), step=0.05,
            help="Lower bound for the 🟢 band. Stricter = fewer green tickers.",
        ))
        ss.band_yellow = float(bc[1].slider(
            "Yellow band ≥", min_value=0.0, max_value=float(ss.band_green),
            value=min(float(ss.band_yellow), float(ss.band_green)), step=0.05,
            help="Lower bound for the 🟡 band. Anything below this is 🔴.",
        ))

        ss.rank_passed_only = st.checkbox(
            "Score only screener-pass tickers", value=bool(ss.rank_passed_only),
            help="Uncheck to score every ticker in the universe (including failures).",
        )

        if st.button("Compute ranking", type="primary", use_container_width=True,
                     help=(
                         "Loads OHLCV per candidate, reuses fundamentals from the screen, "
                         "applies the weights above, and produces the ranked breakdown."
                     )):
            _run_ranking(cfg)

    df = ss.ranking_df
    if df is None or df.empty:
        st.info("Set weights + bands above, then click **Compute ranking**.")
        return

    display = df.copy()
    display.insert(
        0, "lamp",
        display["band"].map({"green": "🟢", "yellow": "🟡", "red": "🔴"}),
    )
    display["final"] = display["final"].map(lambda v: f"{v:.3f}")
    for c in [c for c in display.columns if c.endswith("_score")]:
        display[c] = display[c].map(lambda v: f"{v:.2f}" if pd.notna(v) else "—")
    st.dataframe(display, use_container_width=True)

    if ss.ranking_scores:
        choices = [s.ticker for s in ss.ranking_scores]
        ticker_choice = st.selectbox(
            "Drill-in: ticker", options=choices,
            help="Per-component breakdown: raw input, weight, normalized score, contribution to final.",
        )
        chosen = next(s for s in ss.ranking_scores if s.ticker == ticker_choice)
        st.markdown(f"##### Component breakdown — {ticker_choice}")
        st.caption(
            "`raw` = input value (None if data missing). `score` = normalized [0,1]. "
            "`contribution` = weight × score."
        )
        st.dataframe(chosen.explain(), use_container_width=True, hide_index=True)
        if chosen.missing:
            st.warning("Missing inputs: " + ", ".join(chosen.missing))


def _run_ranking(cfg: dict) -> None:
    ss = st.session_state
    results = ss.screener_results
    passed_only = bool(ss.rank_passed_only)
    candidates = [r.ticker for r in results if (r.passed or not passed_only)]
    if not candidates:
        st.error("No candidates to rank. Loosen the screener or uncheck 'passed only'.")
        return

    weights = {
        "fundamental": float(ss.weight_fundamental),
        "technical":   float(ss.weight_technical),
        "sentiment":   float(ss.weight_sentiment),
        "macro":       float(ss.weight_macro),
        "risk":        float(ss.weight_risk),
    }
    regime_label = ss.macro_snapshot.label if ss.macro_snapshot else "unknown"
    fund_map = {r.ticker: r.fundamentals for r in results}
    loader = _make_loader(cfg)

    status = st.empty()
    progress = st.progress(0, text="Scoring tickers...")
    try:
        n = len(candidates)
        scores: list = []
        for i, ticker in enumerate(candidates):
            progress.progress(int(100 * i / max(n, 1)), text=f"Scoring {ticker} ({i+1}/{n})")
            try:
                ohlcv = loader(
                    ticker=ticker, start=str(ss.start),
                    end=str(ss.end), interval=ss.interval,
                )
            except Exception:  # noqa: BLE001
                ohlcv = None
            s = scoring.score_ticker(
                ticker,
                fund=fund_map.get(ticker),
                ohlcv=ohlcv,
                sentiment=None,
                regime_label=regime_label,
                weights=weights,
            )
            scores.append(s)

        bands = traffic_light.Bands(
            green=float(ss.band_green),
            yellow=float(ss.band_yellow),
        )
        ss.ranking_scores = scores
        ss.ranking_df = ranking.rank(scores, bands)
        progress.progress(100, text="Done.")
        ss.status = f"Ranked {len(scores)} tickers (regime={regime_label})."
        status.success(ss.status)
    except Exception as e:
        ss.status = f"Ranking failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()
