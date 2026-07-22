# Trading Research Workbench

> 🇩🇪 Die Hauptdokumentation ist auf Deutsch: [README.md](README.md)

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

**Forecast tab**
- Pick an AI time-series model — **Kronos** (NeoQuasar/Kronos-small, K-line foundation model, vendored from upstream GitHub) or **TimesFM 2.5** (google/timesfm-2.5-200m, via `transformers`), plus a **naive-drift** baseline for sanity-checking.
- Weights are downloaded from HuggingFace on first use (~100 MB Kronos, ~800 MB TimesFM) and cached under `~/.cache/huggingface/hub`. Subsequent runs are instant.
- **Predict** renders a forward forecast with a confidence band on top of the recent close history.
- **Walk-forward backtest** slides a train/test window through history and reports MAE / RMSE / MAPE / directional accuracy plus a predicted-vs-actual chart. (Walk-forward with real models = N inferences end-to-end — expect tens of seconds on CPU.)

## Quick start (Windows)

The only thing you need to install yourself is Python. No conda, no compiler,
no extra system libraries.

1. Install **Python 3.10 or newer** from [python.org/downloads](https://www.python.org/downloads/).
   On the first installer screen, tick **"Add python.exe to PATH"**.
2. Download this repository as a ZIP from GitHub (*Code → Download ZIP*) and extract it.
3. Double-click **`install.bat`** and wait for it to finish.
4. Double-click **`start.bat`** — the app opens in your browser at http://localhost:8520.

That's it. `install.bat` creates a self-contained environment in `.venv\` and
installs everything from prebuilt wheels, so nothing is added to your system
Python. Re-run it any time to repair or update the install. If you skip step 3,
`start.bat` runs the setup for you on first launch.

### Optional: AI forecast models

`install.bat` asks whether to install the neural forecast models (Kronos and
TimesFM). They add roughly 2.5 GB of downloads, so the default is **no** — and
the app works fine without them, keeping the naive-drift baseline in the
Forecast tab. Add them later at any time with:

```
install.bat ai
```

### Optional: news sentiment

Sentiment scoring in the Signals tab needs [Ollama](https://ollama.com) running
locally with a small model pulled:

```
ollama pull llama3.2:3b
```

The rest of the app works without it.

### Other platforms / manual setup

macOS and Linux use the same pip-only dependency set:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt        # add -r requirements-ai.txt for the AI models
streamlit run app.py
```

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
| `install.bat` | One-click setup — builds `.venv\` and installs dependencies |
| `start.bat` | Launcher — starts the app, runs setup first if needed |
| `requirements.txt` | Core dependencies (pip-only, prebuilt wheels) |
| `requirements-ai.txt` | Optional AI forecast model dependencies |
| `scripts/verify_install.py` | Post-install self-check run by `install.bat` |

Backtrader sits behind `backtest.run()` returning a plain `BacktestResult`, so the engine can be swapped without touching anything else.

## Configuration

Edit `config.json`. Indicator periods, strategy thresholds, default ticker/date range, backtest cash and commission all live there.

For Alpha Vantage, set the environment variable named in `data.alpha_vantage_api_key_env` (default `ALPHAVANTAGE_API_KEY`).

## Project direction

See [`PROJECT.md`](PROJECT.md) for the full project philosophy, MVP milestones, and explicit non-goals.
See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the ten-module map (data provider, screener, fundamentals, technical, strategy, backtest, sentiment, macro, scoring, UI) and per-capability `mvp_ready` / `needs_operationalization` tags.

The TL;DR:

- **Goal**: simplified, visual, hackable TradingView clone for local research.
- **Not a goal**: live trading, broker integration, microservices, anything you'd build for an HFT shop.

## Status

- **Chart tab** — first MVP milestone (visual candles + SMA / RSI / MACD overlays + three rule-based strategies with entry/exit markers and metrics) is fully working.
- **Signals tab** — Google Trends + GDELT news + Ollama sentiment scoring all wired into the UI, cached in SQLite.
- **Forecast tab** — UI scaffolding shipped with deterministic stubs (Kronos / TimesFM placeholders + naive-drift baseline). Real model integration is the next planned step; the dispatcher signatures are stable so it drops in without UI churn.

Roadmap from `PROJECT.md`: parameter search, multi-symbol batches, vectorbt for sweeps, real Kronos / TimesFM model integration, eventual ML extensions.
