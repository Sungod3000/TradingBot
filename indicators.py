"""Technical indicators via TA-Lib.

Each function returns a pandas Series (or tuple of Series) aligned to the
input Close. `apply_selected()` is the UI-friendly entrypoint that returns
a DataFrame containing the requested indicators.
"""

from __future__ import annotations

from typing import Iterable

import pandas as pd
import talib


def sma(close: pd.Series, period: int) -> pd.Series:
    return pd.Series(talib.SMA(close.astype(float), timeperiod=period), index=close.index, name=f"SMA_{period}")


def ema(close: pd.Series, period: int) -> pd.Series:
    return pd.Series(talib.EMA(close.astype(float), timeperiod=period), index=close.index, name=f"EMA_{period}")


def rsi(close: pd.Series, period: int) -> pd.Series:
    return pd.Series(talib.RSI(close.astype(float), timeperiod=period), index=close.index, name=f"RSI_{period}")


def macd(close: pd.Series, fast: int, slow: int, signal: int) -> tuple[pd.Series, pd.Series, pd.Series]:
    m, s, h = talib.MACD(close.astype(float), fastperiod=fast, slowperiod=slow, signalperiod=signal)
    return (
        pd.Series(m, index=close.index, name="MACD"),
        pd.Series(s, index=close.index, name="MACD_SIGNAL"),
        pd.Series(h, index=close.index, name="MACD_HIST"),
    )


def bollinger(close: pd.Series, period: int, stddev: float) -> tuple[pd.Series, pd.Series, pd.Series]:
    upper, middle, lower = talib.BBANDS(close.astype(float), timeperiod=period, nbdevup=stddev, nbdevdn=stddev)
    return (
        pd.Series(upper, index=close.index, name="BB_UPPER"),
        pd.Series(middle, index=close.index, name="BB_MIDDLE"),
        pd.Series(lower, index=close.index, name="BB_LOWER"),
    )


def momentum(close: pd.Series, period: int) -> pd.Series:
    return pd.Series(talib.MOM(close.astype(float), timeperiod=period), index=close.index, name=f"MOM_{period}")


def stochastic(high: pd.Series, low: pd.Series, close: pd.Series, k_period: int, d_period: int) -> tuple[pd.Series, pd.Series]:
    k, d = talib.STOCH(
        high.astype(float), low.astype(float), close.astype(float),
        fastk_period=k_period, slowk_period=d_period, slowd_period=d_period,
    )
    return (
        pd.Series(k, index=close.index, name="STOCH_K"),
        pd.Series(d, index=close.index, name="STOCH_D"),
    )


def atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int) -> pd.Series:
    return pd.Series(
        talib.ATR(high.astype(float), low.astype(float), close.astype(float), timeperiod=period),
        index=close.index,
        name=f"ATR_{period}",
    )


def apply_selected(df: pd.DataFrame, selected: Iterable[str], cfg: dict) -> pd.DataFrame:
    """Return a copy of df with the requested indicators appended as columns.

    `selected` is an iterable of indicator keys: sma_fast, sma_slow, ema, rsi,
    macd, bollinger, momentum, stochastic, atr. Unknown keys are ignored.
    """
    out = df.copy()
    selected = set(selected)

    if "sma_fast" in selected:
        out[f"SMA_FAST"] = sma(out["Close"], cfg["sma_fast"])
    if "sma_slow" in selected:
        out[f"SMA_SLOW"] = sma(out["Close"], cfg["sma_slow"])
    if "ema" in selected:
        out["EMA"] = ema(out["Close"], cfg["ema_period"])
    if "rsi" in selected:
        out["RSI"] = rsi(out["Close"], cfg["rsi_period"])
    if "macd" in selected:
        m, s, h = macd(out["Close"], cfg["macd_fast"], cfg["macd_slow"], cfg["macd_signal"])
        out["MACD"], out["MACD_SIGNAL"], out["MACD_HIST"] = m, s, h
    if "bollinger" in selected:
        u, mid, lo = bollinger(out["Close"], cfg["bb_period"], cfg["bb_stddev"])
        out["BB_UPPER"], out["BB_MIDDLE"], out["BB_LOWER"] = u, mid, lo
    if "momentum" in selected:
        out["MOMENTUM"] = momentum(out["Close"], cfg["momentum_period"])
    if "stochastic" in selected:
        k, d = stochastic(out["High"], out["Low"], out["Close"], cfg["stochastic_period"], cfg["stochastic_d"])
        out["STOCH_K"], out["STOCH_D"] = k, d
    if "atr" in selected:
        out["ATR"] = atr(out["High"], out["Low"], out["Close"], cfg["atr_period"])

    return out
