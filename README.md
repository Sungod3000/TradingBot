# Trading Research Workbench

A lightweight local trading research environment — think simplified open-source TradingView.

Streamlit UI, Plotly candlestick charts, Backtrader behind an adapter, SQLite cache for OHLCV.
Designed to be **understandable, hackable, and AI-coding friendly**.

![Trading Research Workbench](docs/screenshot.png)

## What it does

The main area is organized into three tabs that share a single sidebar of inputs.

**Chart tab**
- Pick a ticker (any symbol yfinance / Alpha Vantage supports — stocks, ETFs, indices, crypto).
- Download historical OHLCV bars, cached locally in SQLite.
- Toggle technical indicators (SMA, EMA, RSI, MACD, Bollinger, Momentum, Stochastic, ATR) — overlays on the price pane, oscillators in their own sub-panels.
- Run rule-based strategies (SMA Cross, RSI Reversion, MACD Cross) via Backtrader.
- See entry / exit triangles directly on the candles, plus return / Sharpe / drawdown / win-rate metrics and a full trade log.

**Signals tab**
- Pull alternative-data signals for named keyword sets defined in `config.json`: Google Trends interest-over-time (via `pytrends`) and news articles (GDELT 2.0).
- Score news sentiment locally with an Ollama LLM (default `llama3.2:3b`) — results are cached in SQLite so re-runs are cheap.

**Forecast tab** *(scaffolding — stubs today, real models later)*
- Pick an AI time-series model (Kronos stub, TimesFM stub, naive-drift baseline), set a horizon and walk-forward step.
- **Predict** renders a forward forecast with a confidence band on top of the recent close history.
- **Walk-forward backtest** slides a train/test window through history and reports MAE / RMSE / MAPE / directional accuracy plus a predicted-vs-actual chart.
- Stubs are deterministic (seeded from the input data) so the UI is fully interactive today; real Kronos and Google TimesFM integrations slot into the dispatcher without UI changes.

## Quick start

```bash
conda create -n equity-research python=3.11 -y
conda activate equity-research
conda install -c conda-forge ta-lib -y
pip install streamlit plotly backtrader yfinance scikit-learn pandas numpy requests pytrends
```

Sentiment scoring requires Ollama running locally with a small model pulled, e.g.:
```bash
ollama pull llama3.2:3b
```

Then either:

- Double-click `start.bat` (Windows) — handles env activation and launches the app on http://localhost:8520
- Or manually: `streamlit run app.py`

## Architecture

Small files, single-purpose, no deep abstractions.

| File | Role |
|---|---|
| `app.py` | Streamlit entrypoint |
| `ui.py` | Sidebar + tabbed main panel (Chart / Signals / Forecast) |
| `chart.py` | Plotly candlestick figure builder |
| `data_loader.py` | Provider adapters (yfinance, Alpha Vantage) with caching |
| `indicators.py` | TA-Lib-backed indicator math |
| `strategy.py` | Backtrader strategy classes (rule-based) |
| `backtest.py` | Backtrader adapter — only file that imports backtrader |
| `trends_loader.py` | Google Trends interest-over-time via `pytrends`, with SQLite cache |
| `news_loader.py` | GDELT 2.0 news article fetcher, with SQLite cache |
| `sentiment.py` | LLM news sentiment scoring (Ollama), with SQLite cache |
| `forecast.py` | AI time-series dispatcher + deterministic stubs + walk-forward evaluator |
| `database.py` | SQLite caches (OHLCV, trends, news, sentiment) |
| `config.py` | Config load/save |
| `config.json` | All defaults (tickers, periods, cash, commission, signals, forecast, …) |
| `smoke_test.py` | Backend smoke check (no UI) |

Backtrader sits behind `backtest.run()` returning a plain `BacktestResult`, so the engine can be swapped without touching anything else.

## Configuration

Edit `config.json`. Indicator periods, strategy thresholds, default ticker/date range, backtest cash and commission all live there.

For Alpha Vantage, set the environment variable named in `data.alpha_vantage_api_key_env` (default `ALPHAVANTAGE_API_KEY`).

## Project direction

See [`PROJECT.md`](PROJECT.md) for the full project philosophy, MVP milestones, and explicit non-goals.

The TL;DR:

- **Goal**: simplified, visual, hackable TradingView clone for local research.
- **Not a goal**: live trading, broker integration, microservices, anything you'd build for an HFT shop.

## Status

- **Chart tab** — first MVP milestone (visual candles + SMA / RSI / MACD overlays + three rule-based strategies with entry/exit markers and metrics) is fully working.
- **Signals tab** — Google Trends + GDELT news + Ollama sentiment scoring all wired into the UI, cached in SQLite.
- **Forecast tab** — UI scaffolding shipped with deterministic stubs (Kronos / TimesFM placeholders + naive-drift baseline). Real model integration is the next planned step; the dispatcher signatures are stable so it drops in without UI churn.

Roadmap from `PROJECT.md`: parameter search, multi-symbol batches, vectorbt for sweeps, real Kronos / TimesFM model integration, eventual ML extensions.
