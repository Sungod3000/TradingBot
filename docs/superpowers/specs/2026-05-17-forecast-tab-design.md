# Forecast Tab: AI Time-Series Model Placeholder

**Status:** Design / placeholder scaffolding
**Date:** 2026-05-17
**Scope:** Add a third top-level UI tab dedicated to AI time-series forecasters (Kronos, Google TimesFM, naive baselines). Real model integration is deferred; this spec wires up the UI, the dispatcher module, and the walk-forward evaluator with deterministic stubs so the surface is fully functional end-to-end.

---

## 1. Goals & non-goals

### Goals

- Reorganize the main view into three tabs: **Chart**, **Signals**, **Forecast**. Sidebar inputs are shared across tabs.
- Add a `forecast.py` module that exposes a stable dispatcher (`predict`, `walk_forward_evaluate`) so real Kronos / TimesFM implementations can be dropped in later with no UI churn.
- Provide deterministic stub forecasters so the new tab is interactive and testable today.
- Display two outputs in the Forecast tab: a forward prediction plot (with confidence band) and a walk-forward accuracy evaluation (metrics + predicted-vs-actual chart).
- Match existing project conventions: flat top-level modules, < 500 LOC per file, configuration in `config.json`, status line + progress bar for any operation > 1 s.

### Non-goals

- Real Kronos / Google TimesFM integration. The dispatcher and stubs ship now; real model code lands in a follow-up spec.
- Trading-strategy backtest of the forecast (i.e., feeding the prediction into the existing `backtest.run` engine for P&L). Walk-forward forecast *accuracy* only.
- Overlaying the forecast onto the main Chart tab. Forecast lives in its own Plotly chart inside the Forecast tab. Overlay is a future enhancement.
- Persisting forecasts or evaluation results to SQLite.
- Multivariate forecasting (using volume, indicators, or alt-data as exogenous features). Single-series close-price forecasting only.

---

## 2. Architecture overview

One new module, one edited module, one config addition. No new subfolders.

```
TradingBot/
  forecast.py        NEW   stub dispatcher + walk-forward evaluator
  ui.py              EDIT  introduce st.tabs(), new _forecast_tab()
  config.py          —     unchanged (config.load() already returns dict)
  config.json        EDIT  new "forecast" section
  smoke_test.py      EDIT  add one path through forecast.predict + walk_forward_evaluate
```

### UI flow

The sidebar is unchanged. `_main_panel(cfg)` is split. `render()` becomes:

```python
def render() -> None:
    cfg = config.load()
    _init_state(cfg)
    _sidebar(cfg)
    st.title("Trading Research Workbench")
    st.caption(st.session_state.status)
    tab_chart, tab_signals, tab_forecast = st.tabs(["Chart", "Signals", "Forecast ⓘ"])
    with tab_chart:    _chart_tab(cfg)
    with tab_signals:  _signals_tab(cfg)
    with tab_forecast: _forecast_tab(cfg)
```

- `_chart_tab` = current `_main_panel` body (chart + metrics + trade log), minus the title/caption which move up to `render()`.
- `_signals_tab` = current `_signals_panel` body, minus the leading `---` divider (tabs already separate visually).
- `_forecast_tab` = new function described in §3.

All three tabs read from `st.session_state.ohlcv`. If `ohlcv is None`, each tab shows its own "Load data first." prompt.

### Module shape — `forecast.py`

Two dataclasses, two public functions, three private stubs. One file, target < 300 LOC.

```python
@dataclass
class ForecastResult:
    predictions: pd.Series        # indexed by future bar timestamps
    lower: pd.Series | None       # optional confidence band
    upper: pd.Series | None
    model_name: str

@dataclass
class WalkForwardResult:
    pred_vs_actual: pd.DataFrame  # cols: actual, predicted; index = bar timestamp
    metrics: dict[str, float]     # mae, rmse, mape, directional_acc
    model_name: str
    horizon: int
    step: int

def predict(df: pd.DataFrame, model_name: str, horizon: int) -> ForecastResult: ...

def walk_forward_evaluate(
    df: pd.DataFrame,
    model_name: str,
    horizon: int,
    step: int,
    train_window: int,
) -> WalkForwardResult: ...
```

Internal dispatch table maps `model_name -> callable`. Stubs:

- `_predict_naive_drift` — linear extrapolation of the last N-bar slope. No randomness; band is the predicted price ± (stdev of recent returns × √step × last close), so bands are in price units and widen with step distance.
- `_predict_kronos_stub` — random walk with drift, seeded deterministically from the input DataFrame itself (e.g., `hash((str(df.index.max()), round(float(df["Close"].iloc[-1]), 4)))`) so the same input gives the same output. Drift = mean recent return; volatility = stdev of recent returns. Band widens with √h, computed in price units.
- `_predict_timesfm_stub` — same shape as Kronos stub but with a slightly different seed offset and a mild mean-reversion pull, so the two stubs look visibly different.

All stubs accept the OHLCV DataFrame and return future timestamps inferred from `df.index.freq` or the median delta of `df.index`.

### Walk-forward evaluator

```
for end_idx in range(train_window, len(df) - horizon, step):
    train = df.iloc[:end_idx]
    actual = df["Close"].iloc[end_idx : end_idx + horizon]
    pred = predict(train, model_name, horizon).predictions
    accumulate (actual, pred) pairs
```

Metrics computed over the flattened actual/predicted arrays:

- **MAE**: mean absolute error in price units.
- **RMSE**: root mean squared error.
- **MAPE**: mean absolute percent error.
- **Directional accuracy**: % of forecast steps where `sign(pred - last_train_close) == sign(actual - last_train_close)`.

---

## 3. Configuration

New top-level section in `config.json`:

```json
"forecast": {
  "default_model": "kronos_stub",
  "default_horizon": 30,
  "walk_forward": {
    "step": 5,
    "train_window": 252
  },
  "models": {
    "kronos_stub":  { "label": "Kronos (stub)" },
    "timesfm_stub": { "label": "TimesFM (stub)" },
    "naive_drift":  { "label": "Naive drift" }
  }
}
```

`ui.py` reads `cfg["forecast"]["models"]` to build the model dropdown and uses the `label` field for display. The internal `model_name` (key) is what gets passed to `forecast.predict`.

Defaults chosen to be sensible for daily bars: 30-bar horizon (~6 weeks), 252-bar train window (~1 trading year), step of 5 (one evaluation per week).

---

## 4. Forecast tab UI in detail

Layout, top to bottom inside `_forecast_tab`:

1. **Header + caption** — "AI time-series forecasters. Stubs return deterministic synthetic data; real Kronos / Google TimesFM models will plug in here."
2. **Guard** — if `ss.ohlcv is None`: show "Load data in the sidebar first." and return.
3. **Controls row** (3 columns):
   - Model dropdown (uses `cfg["forecast"]["models"]` labels, stores key in `ss.forecast_model`).
   - Horizon number input (`ss.forecast_horizon`, default from config, min 1, max 252).
   - Walk-forward step input (`ss.forecast_step`, default from config, min 1).
4. **Action buttons** (2 columns):
   - **Predict** → calls `forecast.predict`, stores in `ss.forecast_result`.
   - **Walk-forward backtest** → calls `forecast.walk_forward_evaluate`, stores in `ss.forecast_eval_result`.
   Both buttons reuse the existing `_run_with_progress` helper.
5. **Forecast plot** — if `ss.forecast_result` exists: Plotly chart with the last ~120 bars of actual close, then the predicted line as a dashed extension, plus a shaded `lower`/`upper` band when present. Vertical line marks the prediction start.
6. **Walk-forward results** — if `ss.forecast_eval_result` exists:
   - Metrics row: 4 `st.metric` cards (MAE, RMSE, MAPE, Directional Accuracy).
   - Line chart of `pred_vs_actual` (two lines).
   - Expandable raw table.

Tooltip (`ⓘ`) on the tab label and on the model dropdown explains the placeholder nature.

---

## 5. Session-state additions

Added to `_init_state`:

```python
ss.setdefault("forecast_model",       cfg["forecast"]["default_model"])
ss.setdefault("forecast_horizon",     cfg["forecast"]["default_horizon"])
ss.setdefault("forecast_step",        cfg["forecast"]["walk_forward"]["step"])
ss.setdefault("forecast_result",      None)
ss.setdefault("forecast_eval_result", None)
```

Forecast results are invalidated (set to `None`) inside `_load_data` whenever new OHLCV is loaded, so stale predictions don't linger across tickers.

---

## 6. Plotting

A small private helper in `_forecast_tab` builds the forecast plot directly with Plotly (matching `chart.py` conventions but local — the forecast chart isn't generic enough to belong in `chart.py` yet). If the forecast plotting grows past ~60 LOC, extract to `chart.py` as `build_forecast(...)`.

---

## 7. Smoke test

Append one block to `smoke_test.py`:

1. Load AAPL daily data (already done by the existing smoke path).
2. Call `forecast.predict(df, "kronos_stub", horizon=30)` → assert non-empty `predictions`, indexed past `df.index.max()`.
3. Call `forecast.walk_forward_evaluate(df, "naive_drift", horizon=10, step=20, train_window=200)` → assert `metrics` has all four keys and `pred_vs_actual` is non-empty.

---

## 8. Future expansion

These are explicitly out of scope but the design leaves room:

- Replace `_predict_kronos_stub` / `_predict_timesfm_stub` internals with real model calls. UI, config schema, and dispatcher signatures are unchanged.
- Add a **"Trade the forecast"** button that feeds predictions into `backtest.run` via a new `strategy.py` entry (e.g., `forecast_threshold`).
- Overlay forecast on the main Chart tab (add a "Show forecast on chart" checkbox in the Chart tab).
- Persist forecasts and walk-forward results to SQLite for later comparison across models.
- Multivariate inputs: pass alt-data signals (trends/news/sentiment) as exogenous features once real models support them.
