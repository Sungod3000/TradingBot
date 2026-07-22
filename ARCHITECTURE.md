# Architecture — Modular Research Bot

This document is the **module map** for the project. It complements
[`PROJECT.md`](PROJECT.md) (which describes the philosophy and MVP goals) with
the concrete layout of the ten subsystems the bot is being grown into.

The goal here is **conceptual clarity**, not implementation. Each module is
described in terms of responsibility, interface, and which parts are buildable
today versus which still need to be defined.

---

## Status legend

Every capability inside a module is tagged with one of:

| Tag                          | Meaning                                                                 |
| ---------------------------- | ----------------------------------------------------------------------- |
| `mvp_ready`                  | Directly implementable with current data sources, no open questions.    |
| `needs_operationalization`   | Concept is clear but lacks a measurable definition or threshold.        |
| `needs_data_source`          | Operationalization is clear, but no free/accessible data source chosen. |
| `scaffolded`                 | File + interface in place, mvp-ready logic written, not yet UI-wired.   |
| `implemented`                | Already in the codebase today, wired into the UI.                       |
| `planned`                    | Slot reserved, not yet built and not yet blocking anything.             |

---

## Cross-cutting rules

These hold across all modules and are not repeated below.

- **No automatic orders.** No module produces a broker order. Signals, scores,
  and rankings are advisory only.
- **One cache, many tables.** All persistence flows through `database.py`
  (SQLite). New modules add tables there, not new database files.
- **One config file.** All defaults live in `config.json`, loaded via
  `config.py`. Modules read config; they do not store their own.
- **Explainability over magic.** Any score must expose its components.
  Blackbox aggregates are not acceptable.
- **Data providers stay swappable.** Anything that needs external data goes
  through an adapter, never imports a vendor SDK at call sites.
- **Small files.** Target ≤ ~500 lines per module file; split before that.

---

## Module 1 — Data Provider Layer

**Purpose:** fetch and normalize price and market data from interchangeable
sources.

**Status today:** `implemented` (yfinance + Alpha Vantage with SQLite cache).

| Item                                   | File (today / planned)              | Tag             |
| -------------------------------------- | ----------------------------------- | --------------- |
| yfinance OHLCV adapter                 | [data_loader.py](data_loader.py)    | `implemented`   |
| Alpha Vantage OHLCV adapter            | [data_loader.py](data_loader.py)    | `implemented`   |
| SQLite OHLCV cache                     | [database.py](database.py)          | `implemented`   |
| Provider switch via config             | [config.json](config.json)          | `implemented`   |
| Fundamentals fetch (yfinance)          | [fundamentals.py](fundamentals.py)  | `scaffolded`    |
| Rate-limit-aware Alpha Vantage client  | `provider_alpha_vantage.py` (split) | `mvp_ready`     |
| Provider registry / factory            | `data_provider.py` (planned)        | `planned`       |

**Unified OHLCV frame** (already enforced today):

```text
index : DatetimeIndex  (name = "Date")
cols  : Open, High, Low, Close, Volume
attrs : provider, ticker, interval
```

**Interface contract for any new provider:**

```python
def fetch_ohlcv(ticker: str, start: str, end: str, interval: str) -> pd.DataFrame
def fetch_fundamentals(ticker: str) -> dict   # see Module 3
```

**Open questions:** none for OHLCV. For fundamentals, see Module 3.

---

## Module 2 — Stock Screener

**Purpose:** filter the universe down to candidate tickers based on
configurable rules.

**Status today:** `scaffolded` — rules + orchestrator in place, not yet wired
into the UI. Rule defaults live in `config.json` → `screener`.

| Criterion                       | Operationalization                              | Tag                          |
| ------------------------------- | ----------------------------------------------- | ---------------------------- |
| Revenue growth                  | Revenue YoY % (`revenue_growth` rule)           | `scaffolded`                 |
| Earnings growth                 | EPS YoY % (`eps_growth` rule)                   | `scaffolded`                 |
| Below 200-day SMA               | `Close < SMA200` (`below_sma200`)               | `scaffolded`                 |
| Distance to 200-day SMA         | `(Close - SMA200) / SMA200` (`distance_to_sma200`) | `scaffolded`              |
| Positive free cashflow          | `FCF > 0` TTM (`positive_fcf`)                  | `scaffolded`                 |
| Debt level                      | Debt/Equity (`debt_below`); Net Debt/EBITDA helper in `financial_ratios.py` | `scaffolded` |
| Min market cap                  | `marketCap >= min` (`min_market_cap`)           | `scaffolded`                 |
| "Solid balance sheet"           | Threshold set unclear                           | `needs_operationalization`   |
| "Scalable business model"       | Qualitative                                     | `needs_operationalization`   |
| "Hidden gem"                    | Composite score not yet defined                 | `needs_operationalization`   |
| Institutional interest          | Free data source not yet identified             | `needs_data_source`          |
| Insider buying                  | Free data source not yet identified             | `needs_data_source`          |

**Files:**

- [stock_screener.py](stock_screener.py) — universe → ruleset → ScreenResult list.
- [screening_rules.py](screening_rules.py) — atomic rule functions + RULES registry.
- Rule sets live in `config.json` under `screener.default_ruleset` (no separate `screening_config.py`).

**Interface contract:**

```python
def screen(universe: list[str], ruleset: str) -> pd.DataFrame
# columns: ticker, passed, [per-rule bool columns], score_inputs (dict)
```

The screener emits candidate lists and **never** emits buy recommendations —
those are the Scoring module's job.

---

## Module 3 — Fundamental Analysis

**Purpose:** collect and compute fundamental ratios for the candidate set.

**Status today:** `scaffolded`. Network calls work; SQLite caching for
fundamentals is a follow-up.

| Metric                | Source / Formula                          | Tag                        |
| --------------------- | ----------------------------------------- | -------------------------- |
| P/E                   | yfinance `.info.trailingPE`               | `scaffolded`               |
| Revenue growth        | yfinance `.info.revenueGrowth`            | `scaffolded`               |
| Earnings growth       | yfinance `.info.earningsGrowth`           | `scaffolded`               |
| Free cashflow         | yfinance cashflow statement (annual)      | `scaffolded`               |
| Operating margin      | yfinance `.info.operatingMargins`         | `scaffolded`               |
| Debt/Equity           | balance sheet ratio + `.info` fallback    | `scaffolded`               |
| Return on equity      | yfinance `.info.returnOnEquity`           | `scaffolded`               |
| Net Debt / EBITDA     | balance sheet + financials                | `scaffolded`               |
| PEG ratio             | yfinance `.info.pegRatio`                 | `scaffolded`               |
| Peer / sector compare | Needs peer-group definitions              | `needs_operationalization` |
| FCF TTM (quarterly)   | Need rolling-4Q sum from quarterly_cashflow | `mvp_ready`              |

**Files:**

- [fundamentals.py](fundamentals.py) — orchestrator + dataclass.
- [financial_ratios.py](financial_ratios.py) — pure ratio math + statement extractors.
- [valuation_metrics.py](valuation_metrics.py) — P/E, PEG band, EV/EBITDA.

**Interface contract:**

```python
@dataclass
class Fundamentals:
    ticker: str
    pe: float | None
    revenue_growth_yoy: float | None
    eps_growth_yoy: float | None
    free_cashflow_ttm: float | None
    debt_to_equity: float | None
    return_on_equity: float | None
    operating_margin: float | None
    missing: list[str]            # explicit "we tried but couldn't"

def load_fundamentals(ticker: str) -> Fundamentals
```

**Rule:** missing values are surfaced via the `missing` list — never silently
defaulted to zero. Downstream scoring must respect that.

---

## Module 4 — Technical Analysis

**Purpose:** compute indicators and patterns for charting and strategy input.

**Status today:** `implemented` for the indicator set; pattern detection is
`planned`.

| Indicator / pattern   | File (today / planned)                          | Tag                        |
| --------------------- | ----------------------------------------------- | -------------------------- |
| SMA, EMA, RSI, MACD   | [indicators.py](indicators.py)                  | `implemented`              |
| Bollinger, ATR        | [indicators.py](indicators.py)                  | `implemented`              |
| Momentum, Stochastic  | [indicators.py](indicators.py)                  | `implemented`              |
| OBV                   | [technical_patterns.py](technical_patterns.py)  | `scaffolded`               |
| Volume spike          | [technical_patterns.py](technical_patterns.py)  | `scaffolded`               |
| Oversold              | [technical_patterns.py](technical_patterns.py)  | `scaffolded`               |
| Support / resistance  | [technical_patterns.py](technical_patterns.py) (stub) | `needs_operationalization` |
| "Bottoming"           | [technical_patterns.py](technical_patterns.py) (stub) | `needs_operationalization` |
| Accumulation          | [technical_patterns.py](technical_patterns.py) (stub) | `needs_operationalization` |

**Files:**

- [technical_patterns.py](technical_patterns.py) — OBV, volume spike, oversold (working); support/resistance, bottoming, accumulation (stubs).
- Indicator parameters already live in `config.json` → `indicators`; no separate `indicator_config.py`.

**Interface contract** (already used by the Chart tab):

```python
def apply_selected(df: pd.DataFrame, selection: dict) -> pd.DataFrame
# returns df augmented with named indicator columns
```

---

## Module 5 — Strategy Logic

**Purpose:** define rule-based strategies as composable filter / entry /
risk / exit blocks.

**Status today:** `implemented` for SMA Cross, RSI Reversion, MACD Cross.

| Block            | Example                          | Tag           |
| ---------------- | -------------------------------- | ------------- |
| Market filter    | `Close > SMA200`                 | `mvp_ready`   |
| Entry signal    | RSI pullback, MACD crossover     | `implemented` |
| Momentum confirm | MACD crossover after pullback    | `mvp_ready`   |
| Exit rule        | `Close < SMA50`                  | `mvp_ready`   |
| Stop rule        | ATR-based trailing stop          | `mvp_ready`   |

**Files:**

- [strategy.py](strategy.py) — Backtrader strategy classes (`implemented`).
- [strategy_registry.py](strategy_registry.py) — name → class lookup, labels for UI (`scaffolded`).
- `strategy_rules.py` — reusable predicate library (`planned`).

**Rule:** strategies expose class-level params so the UI / backtest adapter
can tune them externally. No strategy talks to a broker.

---

## Module 6 — Visual Backtesting

**Purpose:** run strategies historically and return trade tables and metrics
suitable for chart overlays.

**Status today:** `implemented` via [backtest.py](backtest.py) (Backtrader
behind an adapter).

| Capability                      | Tag           |
| ------------------------------- | ------------- |
| Entry / exit points             | `implemented` |
| Trade list                      | `implemented` |
| Total return, Sharpe, drawdown  | `implemented` |
| Win rate, trade count           | `implemented` |
| Commission + simple slippage    | `implemented` |
| Profit factor                   | `mvp_ready`   |
| Equity curve (raw series)       | `mvp_ready`   |
| Drawdown chart series           | `mvp_ready`   |

**Planned files:**

- `trade_simulator.py` — only if/when we move off Backtrader.
- `performance_metrics.py` — extract metric calc from `backtest.py` if it
  outgrows ~500 lines.

**Output contract** (already in place):

```python
@dataclass
class BacktestResult:
    trades: pd.DataFrame
    metrics: dict
    equity_curve: pd.Series
```

---

## Module 7 — Sentiment

**Purpose:** measure external attention and tone — strictly informational,
never a trade trigger.

**Status today:** `implemented` for Google Trends + GDELT news + Ollama
sentiment scoring (Signals tab).

| Source                | File (today / planned)               | Tag                 |
| --------------------- | ------------------------------------ | ------------------- |
| Google Trends         | [trends_loader.py](trends_loader.py) | `implemented`       |
| GDELT 2.0 news        | [news_loader.py](news_loader.py)     | `implemented`       |
| LLM news sentiment    | [sentiment.py](sentiment.py)         | `implemented`       |
| Analyst sentiment     | `analyst_sentiment.py` (planned)     | `needs_data_source` |
| Earnings call tone    | (planned)                            | `needs_data_source` |
| Social media          | (planned)                            | `needs_data_source` |

**Rule:** sentiment outputs scores with their **source rows** attached so the
UI can show *why* the score moved.

---

## Module 8 — Macro Context

**Purpose:** add macroeconomic context (regimes, rates, inflation, sector
rotation) as decision support — not as a hard filter.

**Status today:** `scaffolded`. FRED fetcher and sector rotation both
return real numbers today; regime classification uses a simple count of
risk-off flags.

| Factor              | Source                          | Tag                        |
| ------------------- | ------------------------------- | -------------------------- |
| Fed funds rate      | FRED `FEDFUNDS`                 | `scaffolded`               |
| Inflation (CPI YoY) | FRED `CPIAUCSL` + YoY transform | `scaffolded`               |
| Unemployment        | FRED `UNRATE`                   | `scaffolded`               |
| Yield curve (10Y-2Y)| FRED `T10Y2Y`                   | `scaffolded`               |
| VIX                 | FRED `VIXCLS`                   | `scaffolded`               |
| Sector rotation     | Relative sector-ETF performance | `scaffolded`               |
| Geopolitical risk   | —                               | `needs_operationalization` |
| AI / theme trends   | —                               | `needs_operationalization` |
| Market psychology   | Proxy (VIX) wired; fear/greed not | `needs_operationalization` |
| Global capital flow | Often paywalled                 | `needs_data_source`        |

**Files:**

- [macro_indicators.py](macro_indicators.py) — FRED CSV fetcher + named series map.
- [sector_rotation.py](sector_rotation.py) — XLK/XLF/XLE/… relative strength.
- [macro_context.py](macro_context.py) — `RegimeSnapshot` + risk-off flag aggregation.

---

## Module 9 — Scoring & Ranking

**Purpose:** combine signals from modules 3, 4, 7, 8 into a per-ticker
ranking with **per-component breakdown**.

**Status today:** `scaffolded`. Per-component breakdown via `ScoreComponent`
+ `TickerScore.explain()` already returns a UI-ready DataFrame.

Sub-scores envisioned:

```text
fundamental_score   (Module 3)
technical_score     (Module 4)
sentiment_score     (Module 7)
macro_score         (Module 8)
risk_score          (cross-module: volatility, debt, drawdown)
---
final_score = weighted sum of the above (weights from config)
```

| Capability                                       | Tag                        |
| ------------------------------------------------ | -------------------------- |
| Per-sub-score computation                        | `scaffolded`               |
| Configurable weights (via `config.json`)         | `scaffolded`               |
| Missing-data flagging (carries from Module 3)    | `scaffolded`               |
| Traffic-light bands (green / yellow / red)       | `scaffolded`               |
| Per-ticker explanation table                     | `scaffolded`               |
| Cross-sectional z-score normalization            | `needs_operationalization` |

**Files:**

- [scoring.py](scoring.py) — sub-score functions + `TickerScore` aggregator.
- [traffic_light.py](traffic_light.py) — `Bands` + `classify` + UI hex codes.
- [ranking.py](ranking.py) — cross-sectional sort, drill-in explainer.

**Rule:** every final score must come with a list of `(component, value,
weight, contribution)` rows. No blackbox totals.

---

## Module 10 — Reporting & UI

**Purpose:** present results interactively in Streamlit.

**Status today:** `implemented` for Chart, Signals, Forecast tabs. Screener,
ranking, traffic-light, and export views are `planned`.

| Surface                          | File (today / planned)        | Tag                        |
| -------------------------------- | ----------------------------- | -------------------------- |
| Streamlit entry                  | [app.py](app.py)              | `implemented`              |
| Sidebar + tabs                   | [ui.py](ui.py)                | `implemented`              |
| Candlestick + indicator chart    | [chart.py](chart.py)          | `implemented`              |
| Signals tab (Trends/News/Sent)   | [ui.py](ui.py)                | `implemented`              |
| Forecast tab (stubs)             | [forecast.py](forecast.py)    | `implemented`              |
| Watchlist                        | `ui_watchlist.py` (planned)   | `mvp_ready`                |
| Screener results table           | `ui_screener.py` (planned)    | `mvp_ready` once Module 2  |
| Ranking + traffic-light view     | `ui_ranking.py` (planned)     | `mvp_ready` once Module 9  |
| Export (CSV / Excel)             | `report_export.py` (planned)  | `mvp_ready`                |

**Tooltip + status-line standards** (from the global CLAUDE.md guidance)
apply to every new UI surface: `ⓘ` icon next to non-obvious tab/feature
names, progress bar for any > 1 s action, single-line status ticker at the
bottom.

---

## Phased rollout

The build order keeps each phase usable on its own.

| Phase                    | Modules in scope         | Status today                |
| ------------------------ | ------------------------ | --------------------------- |
| **Phase 1 — Basis**      | 1, 4, 5, 6, 10 (chart)   | ✅ done                     |
| **Phase 2 — Screening**  | 2, 3, 9 (initial)        | ⏳ next focus               |
| **Phase 3 — Sentiment**  | 7 (extension)            | ✅ Trends + News + LLM done |
| **Phase 4 — Macro**      | 8                        | ⏳ planned                  |
| **Phase 5 — Extension**  | ML forecast, MC, broker  | partially started (forecast stubs in `forecast.py`) |

---

## Where this document lives in the workflow

- **Adding a new module** → add a section here first; only then create the
  file stub. Conceptual clarity before code.
- **Renaming or splitting a file** → update the file references in the
  module's table.
- **Resolving a `needs_operationalization` item** → move the row up to
  `mvp_ready` with the chosen rule, and link the rule's location.
- **Killing a module** → mark its section as deprecated rather than
  deleting — keeps the architectural history readable.

For implementation discipline and skill usage rules, see the project-wide
`CLAUDE.md`. For the project's philosophy and explicit non-goals, see
[`PROJECT.md`](PROJECT.md).
