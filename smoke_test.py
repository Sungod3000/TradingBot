"""Backend smoke test: load -> indicators -> backtest.

Not a pytest suite — just a runnable script that exercises the pipeline
end-to-end without the Streamlit UI, to catch wiring issues fast.
"""

from __future__ import annotations

from pathlib import Path

import config
import data_loader
import indicators
import backtest
import forecast


def main() -> int:
    cfg = config.load()

    print("[1] Loading SPY 2022..2024 daily via yfinance...")
    df = data_loader.load_ohlcv(
        ticker="SPY",
        start="2022-01-01",
        end="2024-01-01",
        interval="1d",
        provider=cfg["data"]["provider"],
        cache_db=Path(cfg["data"]["cache_db_path"]),
    )
    print(f"    {len(df)} rows from {df.index.min().date()} to {df.index.max().date()}")

    print("[2] Applying SMA fast/slow + RSI + MACD + Bollinger...")
    enriched = indicators.apply_selected(
        df,
        ["sma_fast", "sma_slow", "rsi", "macd", "bollinger"],
        cfg["indicators"],
    )
    indicator_cols = [c for c in enriched.columns if c not in {"Open", "High", "Low", "Close", "Volume"}]
    print(f"    columns: {indicator_cols}")

    print("[3] Running SMA-cross backtest...")
    result = backtest.run(
        df=df,
        strategy_name="sma_cross",
        strategy_params={"fast": cfg["indicators"]["sma_fast"], "slow": cfg["indicators"]["sma_slow"]},
        starting_cash=cfg["backtest"]["starting_cash"],
        commission=cfg["backtest"]["commission"],
    )
    print(f"    return={result.return_pct:.2f}%  trades={result.n_trades}  win_rate={result.win_rate_pct:.1f}%  "
          f"max_dd={result.max_drawdown_pct:.2f}%  sharpe={result.sharpe:.2f}")
    if result.trades:
        first, last = result.trades[0], result.trades[-1]
        print(f"    first trade: entry={first['entry_dt'].date()} @ {first['entry_price']:.2f} -> "
              f"exit={first['exit_dt'].date()} @ {first['exit_price']:.2f}  pnl={first['pnl']:.2f}")
        print(f"    last trade:  entry={last['entry_dt'].date()} @ {last['entry_price']:.2f} -> "
              f"exit={last['exit_dt'].date()} @ {last['exit_price']:.2f}  pnl={last['pnl']:.2f}")

    print("[4] Forecast: kronos_stub forward prediction (horizon=30)...")
    fc = forecast.predict(df, "kronos_stub", horizon=30)
    assert len(fc.predictions) == 30
    assert fc.predictions.index.min() > df.index.max()
    print(f"    {len(fc.predictions)} predictions from {fc.predictions.index.min().date()} "
          f"to {fc.predictions.index.max().date()}  model={fc.model_name}")

    print("[5] Forecast: naive_drift walk-forward (horizon=10, step=20, train_window=200)...")
    wf = forecast.walk_forward_evaluate(df, "naive_drift", horizon=10, step=20, train_window=200)
    assert {"mae", "rmse", "mape", "directional_acc"} <= set(wf.metrics)
    assert not wf.pred_vs_actual.empty
    m = wf.metrics
    print(f"    rows={len(wf.pred_vs_actual)}  MAE={m['mae']:.3f}  RMSE={m['rmse']:.3f}  "
          f"MAPE={m['mape']:.2f}%  dir={m['directional_acc']:.1f}%")

    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
