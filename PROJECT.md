# Project: Minimal Open-Source Trading Research Workbench

> **Looking for the module map?** See [`ARCHITECTURE.md`](ARCHITECTURE.md) —
> it lists all ten subsystems (Data Provider, Screener, Fundamentals,
> Technical, Strategy, Backtest, Sentiment, Macro, Scoring, UI), maps each to
> existing or planned files, and tags every capability as `mvp_ready`,
> `needs_operationalization`, `needs_data_source`, `implemented`, or
> `planned`. This file (`PROJECT.md`) stays focused on philosophy and MVP
> goals.

## Goal

Build a lightweight local trading research environment that behaves like a simplified open-source TradingView.

The focus is:

- simplicity
- visual usability
- modular architecture
- fast experimentation
- technical analysis first
- ML extensibility later

This is NOT intended to become a full high-frequency trading infrastructure or enterprise quant stack.

The system should prioritize:

1. Easy setup
2. Clean UI
3. Visual candlestick analysis
4. Modular data providers
5. Strategy experimentation
6. Visual backtesting
7. Future ML integration

---

# Core Philosophy

The project must remain:

- understandable
- hackable
- visually clean
- beginner-to-intermediate friendly
- locally executable on Windows 11
- small-file architecture
- AI-coding friendly

Avoid:

- overengineered frameworks
- microservices
- Docker-heavy infrastructure
- Kafka/event buses
- massive abstractions
- unnecessary async complexity

---

# Primary Use Cases

## Phase 1

User can:

- select stock/ETF ticker
- download historical OHLCV data
- display candlestick chart
- apply technical indicators
- zoom and inspect chart
- visually see indicators on chart
- configure strategy parameters
- run simple backtests
- visualize entry/exit points directly on candles

---

# Required Data Sources

The architecture must support interchangeable data providers.

## Primary Provider

### Yahoo Finance (`yfinance`)

Reasons:

- no API key
- easiest onboarding
- broad coverage
- ideal for prototyping
- large community support

Must support:

- stocks
- ETFs
- indices
- crypto (where available)

---

## Secondary Provider

### Alpha Vantage

Reasons:

- official API
- stable structure
- indicator endpoints
- fallback provider

The system should allow switching providers via configuration.

Example:

```python
DATA_PROVIDER = "yfinance"
```

Future providers should be easy to add.

# Recommended Tech Stack

| Layer        | Technology               |
| ------------ | ------------------------ |
| UI           | Streamlit                |
| Charting     | Plotly                   |
| Data         | Pandas                   |
| Indicators   | TA-Lib OR pandas-ta      |
| Backtesting  | Backtrader               |
| Storage      | SQLite                   |
| Config       | YAML or JSON             |
| ML Later     | scikit-learn / PyTorch   |

# UI Requirements

The UI is extremely important.

The project should feel like:

- lightweight TradingView
- interactive
- visually clean
- responsive
- easy to understand

## Main UI Features

### Asset Selection

User can:

- type ticker
- choose timeframe
- select interval

Examples:

- AAPL
- SPY
- MSCI World ETFs
- BTC-USD

### Candlestick Chart

Must include:

- OHLC candles
- volume
- zoom
- pan
- hover values

Plotly preferred.

### Technical Indicators

User can toggle:

- SMA
- EMA
- RSI
- MACD
- Bollinger Bands
- Momentum
- Stochastic
- ATR

Indicators should overlay directly on chart where appropriate.

# Strategy System

The strategy system should initially remain simple and rule-based.

Example strategies:

## SMA Cross

Buy:

- SMA20 crosses above SMA50

Sell:

- SMA20 crosses below SMA50

## RSI Reversion

Buy:

- RSI < 30

Sell:

- RSI > 70

## MACD Strategy

Buy:

- MACD crossover

Sell:

- opposite crossover

# Backtesting Requirements

This is a critical feature.

The backtesting output must be VISUAL.

## Visual Backtesting

The system must display:

- entry points
- exit points
- profit/loss markers
- trades directly on candlestick chart

Example:

- green arrow = entry
- red arrow = exit

The user should visually understand:

- why trades occurred
- where signals happened
- how strategy behaved over time

## Performance Metrics

Backtesting should calculate:

- total return
- win rate
- max drawdown
- Sharpe ratio
- number of trades
- average trade return

## Backtesting Engine

### Preferred

Backtrader

Reasons:

- mature
- well documented
- strategy-oriented
- good beginner balance
- easy rule-based experimentation

Backtrader should remain isolated behind an adapter layer.

This allows replacing it later if desired.

# Suggested Architecture

Keep file count low.

Initial structure:

- app.py
- ui.py
- data_loader.py
- indicators.py
- strategy.py
- backtest.py
- chart.py
- config.py
- database.py

No file should exceed ~500 lines.

# Data Layer Requirements

The data layer must:

- cache downloaded data
- avoid repeated API calls
- normalize provider formats
- expose unified dataframe structure

Target dataframe format:

- Datetime
- Open
- High
- Low
- Close
- Volume

# Future Expansion Possibilities

The architecture should later support:

- vectorbt
- ML prediction models
- LSTM/time-series forecasting
- reinforcement learning
- live broker APIs
- websocket live feeds
- portfolio optimization
- Monte Carlo simulations
- multi-strategy testing
- Alternative-data signals: Google Trends (pytrends), news articles (GDELT 2.0),
  LLM-based news sentiment (local Ollama). See
  `docs/superpowers/specs/2026-05-16-altdata-trends-news-sentiment-design.md`.

But these are NOT phase 1 goals.

# Explicit Non-Goals

Do NOT implement initially:

- live trading
- order execution
- broker integration
- leverage
- options trading
- crypto bots
- multi-agent systems
- distributed infrastructure

Keep the MVP small and visually useful.

# UX Priority

The project should prioritize:

- visual clarity
- interactive exploration
- low complexity
- fast iteration
- understandable architecture

This is a research and learning environment first.

# First MVP Milestone

The first usable version should achieve:

- ticker input
- historical data loading
- candlestick visualization
- RSI + SMA overlays
- simple SMA crossover strategy
- backtest execution
- entry/exit markers on chart
- basic performance metrics

If this works cleanly and visually well, the MVP is successful.

# Coding Style Requirements

- small modular files
- avoid deep abstractions
- avoid unnecessary classes
- keep logic explicit
- prefer readability over cleverness
- Windows 11 compatible
- Python 3.12 compatible

# Final Goal

Create a visually clean, extensible, local trading research environment that allows rapid experimentation with:

- technical indicators
- strategy logic
- visual backtesting
- future quantitative models

while remaining understandable and lightweight.
