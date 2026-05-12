# Minimal Open-Source Equity Research Starter — Design

**Date:** 2026-05-12
**Status:** Approved — proceeding to implementation
**Source:** User-provided system project prompt (verbatim below)

## Approved choices (confirmed 2026-05-12)

- **Location:** files at the root of `TradingBot/`
- **Environment:** conda env `equity-research` on Python 3.11, set up and verified end-to-end
- **Stack:** Backtesting.py + yfinance + TA-Lib + scikit-learn `TimeSeriesSplit`
- **Scope:** single-symbol, long-only, daily bars; default symbol `SPY`, range `2018-01-01` to `2026-01-01`
- **Files produced:** `config.json`, `run_research.py`, `README.md`, `outputs/` (generated at run time)
- **TA-Lib install fallback:** if `pip install TA-Lib` fails, switch to `conda install -c conda-forge ta-lib`

## Why this design

For a fast, teachable starting point, the best stack is **Backtesting.py + yfinance + TA-Lib + scikit-learn `TimeSeriesSplit`**. Backtesting.py is intentionally small, uses a plain OHLCV pandas `DataFrame`, supports extra columns for indicators, exposes built-in optimization utilities, and includes `random_ohlc_data` specifically for robustness and Monte Carlo-style stress testing. Its own docs also say it is best suited to **single-asset** entry/exit research rather than stock-picking or multi-asset portfolio rebalancing.

For free data, yfinance is the lowest-friction way to download historical equity bars, but treat it as a **research feed**, not a production-grade market-data contract. Alpha Vantage is the optional second source (API-key based, 25 requests/day free tier).

Practical recommendation in one line: **use Backtesting.py as the starter repo, use yfinance by default, compute RSI/MACD/moving averages with TA-Lib, validate with `TimeSeriesSplit`, and stress-test with `random_ohlc_data`**.

## Tool selection and trade-offs

| Project | Ease of setup | Data sources | Indicator support | Monte Carlo support | Multi-asset | License | Use-case |
|---|---|---|---|---|---|---|---|
| **Backtesting.py** | Very easy | BYO OHLCV DataFrame | External (TA-Lib etc.) | Built-in via `random_ohlc_data` | No (single asset) | AGPL-3.0 | **First indicator sandbox** |
| vectorbt | Easy–medium | Built-in YFData + custom | Built-in + TA-Lib/Pandas TA | DIY via synthetic workflows | Yes | Apache 2.0 + Commons Clause | Scale and multi-asset sweeps |
| Backtrader | Medium | CSV, Yahoo, pandas, multi feeds | Large built-in + TA-Lib | Custom/external | Yes | GPL-3.0 | Classic event-driven framework |
| Zipline Reloaded | Medium–hard | Bundle-based; CSV bundle | Built-in transforms/risk | Custom/external | Yes | Apache-2.0 | Realism-focused equity simulator |
| QSTrader | Medium | CSV/Yahoo daily bars | Portfolio/risk oriented | Custom/external | Yes | MIT | Portfolio-oriented equities/ETF |

| Data source | Priority | Why | Caveat |
|---|---|---|---|
| **yfinance** | **Primary** | Fastest zero-key path to historical equity data | Research/educational use; not a formal entitlement |
| Alpha Vantage | Secondary | Official API; technical indicator endpoints | Free tier = 25 requests/day |
| pandas-datareader | Optional | Unified reader layer | More glue than primary dep |

## Architecture

```
TradingBot/
  config.json          # all tunables (data, indicators, rules, backtest, validation, stress test)
  run_research.py      # single entrypoint — loads config, runs three analyses
  README.md            # short user-facing intro
  outputs/             # generated CSVs: base_metrics, walk_forward_metrics, stress_test_metrics
  docs/superpowers/specs/2026-05-12-equity-research-starter-design.md  # this doc
```

`run_research.py` does five things, in order:

1. **Load config** from `config.json`.
2. **Download bars** via yfinance (or Alpha Vantage if `data.source == "alphavantage"`).
3. **Compute indicators** with TA-Lib: RSI, MACD, MA fast, MA slow.
4. **Run three analyses**:
   - Baseline backtest on the full series.
   - Walk-forward validation with `TimeSeriesSplit(n_splits=5)`.
   - Monte Carlo stress test using `random_ohlc_data` (50 runs by default).
5. **Save CSVs** to `outputs/` and print summaries.

## Strategy rules (long-only, single asset)

- **Enter long** when:
  - `Close > MA_FAST > MA_SLOW`, and
  - `RSI >= entry_rsi` (default 55), and
  - `MACD > MACD_SIGNAL`.
- **Exit long** when:
  - `Close < MA_FAST`, or
  - `RSI <= exit_rsi` (default 45), or
  - `MACD < MACD_SIGNAL`.

Defaults: RSI period 14, MACD 12/26/9, MA fast 20, MA slow 50.

## Metrics collected

- `return_pct` — Return [%]
- `sharpe` — Sharpe Ratio
- `max_drawdown_pct` — Max. Drawdown [%]
- `trade_count` — # Trades
- `win_rate_pct` — Win Rate [%]

## Test plan

| Test | Input | Records | Why |
|---|---|---|---|
| Smoke test | One symbol, default config | Script finishes, files written | Verifies env + data path |
| Baseline backtest | SPY, daily, default rules | Five metrics | Reference point |
| Cost sensitivity | Repeat baseline at 0.1%, 0.2%, 0.5% commission | Same metrics | Detects over-trading / fragile edge |
| Walk-forward | `TimeSeriesSplit(n_splits=5)` | Per-fold metrics + summary | Temporal stability / regime dependence |
| Monte Carlo stress | 50 randomized OHLC runs | Distribution of metrics | Detects path-dependence |
| Cross-source check | Same symbol from yfinance and Alpha Vantage | Baseline metrics, signal diffs | Detects source-specific artifacts |

**Acceptance for v1:** pipeline runs reliably, metrics are internally consistent, walk-forward / stress-test distributions are not wildly unstable relative to baseline. Not "make money."

## Upgrade paths

| Limit hit | Move to | Why |
|---|---|---|
| Faster sweeps across many symbols/params | vectorbt | Vectorized, pandas/NumPy-first, portfolio analytics |
| Richer engine mechanics, event scheduling | Backtrader or Zipline Reloaded | Better if engine structure matters more than startup speed |
| Portfolio construction for equities/ETFs | QSTrader | Built for long/short equities and ETFs |
| Live trading / broker-connected execution | LEAN | Event-driven engine, Docker workflows, broker ecosystem |

Caveats: vectorbt is **Apache 2.0 + Commons Clause** (fair-code, not pure OSS). LEAN CLI currently requires a paid-tier organization membership for `lean backtest` / `lean optimize`.

## Out of scope for v1

- Live trading and broker connectors
- Multi-asset portfolios
- Parameter optimization (Backtesting.py has it built in — add later)
- Notebooks
- ML feature engineering

## Project prompt (for handoff to coding assistants)

```text
Create a minimal, reproducible Python project for rule-based equity trading research.

Requirements:
- Use Backtesting.py as the backtest engine.
- Use yfinance as the default historical data source.
- Add an optional Alpha Vantage loader using TIME_SERIES_DAILY_ADJUSTED and an API key from an environment variable.
- Compute RSI, MACD, and moving averages with TA-Lib.
- Use a simple long-only rule set:
  - Enter when Close > fast MA > slow MA, RSI >= entry_rsi, and MACD > MACD_SIGNAL.
  - Exit when Close < fast MA or RSI <= exit_rsi or MACD < MACD_SIGNAL.
- Read settings from config.json.
- Save outputs to outputs/base_metrics.csv, outputs/walk_forward_metrics.csv, and outputs/stress_test_metrics.csv.
- Perform:
  1) one baseline backtest,
  2) a Monte Carlo-style stress test using backtesting.lib.random_ohlc_data,
  3) walk-forward validation using sklearn.model_selection.TimeSeriesSplit.
- Collect these metrics for each run:
  return_pct, sharpe, max_drawdown_pct, trade_count, win_rate_pct.
- Keep the project to:
  - config.json
  - run_research.py
  - README.md
- Make the code clean, typed where practical, and easy to extend later toward vectorbt and LEAN.
- Do not add live trading, brokers, or notebooks yet.
- Keep the project single-symbol and daily-bars first.
```
