"""Macro context orchestrator + simple regime score.

Pulls the FRED series listed in `macro_indicators.SERIES`, the sector
rotation table from `sector_rotation`, and produces a compact regime
snapshot. The snapshot is *informational* — by design it never returns a
buy/sell signal.

Open decision (see ARCHITECTURE.md Module 8): how to weight individual
factors into a single regime label. The MVP version below uses a simple
sum of binary flags; refine when there's a reason to.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

import macro_indicators as mi
import sector_rotation as sr


@dataclass
class RegimeSnapshot:
    """One-shot macro picture for display in the UI."""

    inflation_yoy: float | None = None
    fed_funds: float | None = None
    unemployment: float | None = None
    yield_curve: float | None = None  # 10Y - 2Y (negative = inverted)
    vix: float | None = None
    label: str = "unknown"            # "risk-on" / "risk-off" / "mixed"
    flags: dict[str, bool] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _latest_value(series: pd.Series) -> float | None:
    latest = mi.latest(series)
    return latest[1] if latest else None


def snapshot() -> RegimeSnapshot:
    """Fetch the headline macro series and classify the regime.

    Each fetch is wrapped so one failing series doesn't take down the
    whole snapshot — missing fields stay None and produce a note.
    """
    snap = RegimeSnapshot()

    def _try(name: str, transform=lambda s: _latest_value(s)):
        try:
            series = mi.fetch_named(name)
            return transform(series)
        except Exception as e:  # noqa: BLE001
            snap.notes.append(f"{name}: {e!r}")
            return None

    snap.fed_funds    = _try("fed_funds")
    snap.unemployment = _try("unemployment")
    snap.yield_curve  = _try("yield_curve")
    snap.vix          = _try("vix")
    snap.inflation_yoy = _try("cpi", transform=lambda s: _latest_value(mi.inflation_yoy(s)))

    # Simple binary flags — easy to refine, easy to read in a UI badge.
    snap.flags = {
        "yield_curve_inverted":  snap.yield_curve is not None and snap.yield_curve < 0,
        "inflation_above_3pct":  snap.inflation_yoy is not None and snap.inflation_yoy > 3.0,
        "high_volatility":       snap.vix is not None and snap.vix > 25.0,
        "rates_above_4pct":      snap.fed_funds is not None and snap.fed_funds > 4.0,
    }

    risk_off_count = sum(snap.flags.values())
    if risk_off_count >= 3:
        snap.label = "risk-off"
    elif risk_off_count == 0:
        snap.label = "risk-on"
    else:
        snap.label = "mixed"
    return snap


def sector_table(*, load_fn, start: str, end: str, lookback_days: int = 63) -> pd.DataFrame:
    """Pass-through to `sector_rotation.relative_strength` for the UI."""
    return sr.relative_strength(
        load_fn=load_fn, start=start, end=end, lookback_days=lookback_days,
    )
