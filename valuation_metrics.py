"""Valuation multiples and fair-value heuristics.

These are deliberately simple. They are decision *aids*, not models — they
expose the assumptions (target P/E, growth rate) so the user can disagree.
"""

from __future__ import annotations


def fair_value_pe(eps: float | None, target_pe: float) -> float | None:
    """Implied price at a target P/E multiple. Returns None on missing EPS."""
    if eps is None or eps <= 0:
        return None
    return eps * target_pe


def peg_band(peg: float | None) -> str:
    """Classify a PEG ratio into a simple band.

    PEG < 1   : potentially undervalued vs. growth
    1 <= PEG < 2 : fair
    PEG >= 2  : expensive vs. growth
    """
    if peg is None:
        return "unknown"
    if peg < 1.0:
        return "cheap"
    if peg < 2.0:
        return "fair"
    return "expensive"


def ev_to_ebitda(enterprise_value: float | None, ebitda: float | None) -> float | None:
    if enterprise_value is None or ebitda is None or ebitda <= 0:
        return None
    return enterprise_value / ebitda
