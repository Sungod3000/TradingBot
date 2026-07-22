"""Cross-sectional sort of TickerScores into a ranked DataFrame.

Adds a per-row traffic-light band and surfaces the components dict so the
UI can drill into "why is this ticker ranked here".
"""

from __future__ import annotations

import pandas as pd

from scoring import TickerScore
from traffic_light import Bands, classify


def rank(scores: list[TickerScore], bands: Bands | None = None) -> pd.DataFrame:
    """Return a DataFrame sorted by final score, with traffic-light band."""
    rows = []
    for s in scores:
        row = {
            "ticker": s.ticker,
            "final": s.final,
            "band": classify(s.final, bands),
            "missing": ",".join(s.missing) if s.missing else "",
        }
        for c in s.components:
            row[f"{c.name}_score"] = c.score
            row[f"{c.name}_weight"] = c.weight
        rows.append(row)

    if not rows:
        return pd.DataFrame()

    return (
        pd.DataFrame(rows)
        .set_index("ticker")
        .sort_values("final", ascending=False)
    )


def explain(score: TickerScore) -> pd.DataFrame:
    """Per-component breakdown for a single ticker — pass to st.dataframe."""
    return score.explain()
