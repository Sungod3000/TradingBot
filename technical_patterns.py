"""Pattern detectors beyond the basic indicators in `indicators.py`.

Each detector returns a `pd.Series[bool]` aligned to the input frame (or a
single bool for spot checks). Detectors that depend on still-open
definitions raise `NotImplementedError` with a comment pointing to
ARCHITECTURE.md.
"""

from __future__ import annotations

import pandas as pd
import talib


# ----- mvp_ready ---------------------------------------------------------

def obv(ohlcv: pd.DataFrame) -> pd.Series:
    """On-Balance Volume.

    Rising OBV during flat price suggests accumulation; falling OBV during
    flat price suggests distribution. The accumulation/distribution
    classification on top of OBV is in `accumulation()` below — see
    that for the operationalization gap.
    """
    return pd.Series(
        talib.OBV(ohlcv["Close"].astype(float), ohlcv["Volume"].astype(float)),
        index=ohlcv.index,
        name="OBV",
    )


def volume_spike(ohlcv: pd.DataFrame, lookback: int = 20, multiplier: float = 2.0) -> pd.Series:
    """True where today's volume > multiplier * rolling(`lookback`) average."""
    avg = ohlcv["Volume"].rolling(lookback).mean()
    return (ohlcv["Volume"] > multiplier * avg).rename("VolumeSpike")


def oversold(close: pd.Series, rsi_period: int = 14, rsi_threshold: float = 30.0) -> pd.Series:
    """RSI-based oversold flag. Lower band of Bollinger is checked separately."""
    rsi = pd.Series(talib.RSI(close.astype(float), timeperiod=rsi_period), index=close.index)
    return (rsi < rsi_threshold).rename("Oversold")


# ----- needs_operationalization ------------------------------------------

def support_resistance(ohlcv: pd.DataFrame, lookback: int = 60) -> dict[str, float]:
    """Identify nearby support / resistance zones.

    Open decisions:
      - Which method? (swing pivots, fractals, volume profile, Donchian?)
      - How close is "near"? (% distance, ATR multiples?)
      - How many levels do we surface?

    Naming the inputs and outputs early so callers can wire UI / scoring
    around it before we commit to a specific algorithm.
    """
    raise NotImplementedError(
        "support_resistance needs a chosen method (pivots vs. Donchian vs. "
        "volume profile) and a 'near' threshold. See ARCHITECTURE.md Module 4."
    )


def bottoming_pattern(ohlcv: pd.DataFrame, lookback: int = 60) -> pd.Series:
    """Detect 'higher lows' / double-bottom-style basing.

    Open decision: minimum number of confirming lows, allowed retracement
    depth between them, time window. Common starting point is 2-3 higher
    lows over 4-12 weeks, but the exact rule isn't picked yet.
    """
    raise NotImplementedError(
        "bottoming_pattern needs swing-low definition + 'higher lows' count "
        "+ allowed retracement. See ARCHITECTURE.md Module 4."
    )


def accumulation(ohlcv: pd.DataFrame, lookback: int = 30) -> pd.Series:
    """Rising OBV during sideways price.

    Open decision: what counts as 'sideways'? (close-to-close range within X
    ATR? rolling regression slope near zero?). Once defined, the body is
    roughly: regress price slope ~ 0 AND regress OBV slope > 0.
    """
    raise NotImplementedError(
        "accumulation needs a 'sideways price' definition (slope band / ATR "
        "range). See ARCHITECTURE.md Module 4."
    )
