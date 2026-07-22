"""Map a final score in [0, 1] to a 'green / yellow / red' band.

Thresholds are deliberately external — pulled from config or passed in —
so the UI can let the user re-tune them without code edits.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Bands:
    """Score thresholds. A score >= `green` is green; >= `yellow` is yellow."""
    green: float = 0.70
    yellow: float = 0.40


def classify(score: float, bands: Bands | None = None) -> str:
    """Return 'green' | 'yellow' | 'red'."""
    b = bands or Bands()
    if score >= b.green:
        return "green"
    if score >= b.yellow:
        return "yellow"
    return "red"


# UI hex codes — kept here so chart.py and ui.py share them.
COLORS = {
    "green":  "#22c55e",
    "yellow": "#eab308",
    "red":    "#ef4444",
}
