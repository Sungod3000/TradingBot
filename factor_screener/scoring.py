"""
Scoring: querschnittliche Perzentil-Raenge + gewichteter Value x Quality Score.

Wichtig (und anders als absolute Scores): Faktor-Scoring ist RELATIV. Jede
Kennzahl wird ueber das ganze Universum in einen Perzentil-Rang 0..1 gebracht
(1 = beste Auspraegung IN DIESER RUNDE). Der Score ist damit nur innerhalb
desselben Laufs vergleichbar, nicht ueber die Zeit.

Erklaerbarkeit: die Einzel-Raenge bleiben als Spalten erhalten, damit man
sieht, WARUM ein Ticker oben steht (gleiche Philosophie wie das Hauptprojekt).
"""
from __future__ import annotations
import pandas as pd

from config import WEIGHTS, REQUIRE

# Richtung je Kennzahl: True = hoeher ist besser.
_HIGHER_BETTER = {
    "quality": True,
    "value": False,      # EV/EBIT niedriger = billiger = besser
    "accruals": False,   # niedriger = sauberere Gewinne = besser
    "issuance": False,   # niedriger = weniger Verwaesserung = besser
}


def _percentile(series: pd.Series, higher_better: bool) -> pd.Series:
    """0..1 Perzentil-Rang. Fehlende Werte bleiben NaN."""
    pct = series.rank(pct=True, na_option="keep")
    return pct if higher_better else (1.0 - pct)


def score_frame(metrics_df: pd.DataFrame) -> pd.DataFrame:
    """Nimmt Metrik-DataFrame (Index=Ticker), gibt gerankte Tabelle zurueck.

    Fuegt je Faktor eine `<name>_pct`-Spalte + Gesamt-`score` hinzu, sortiert
    absteigend. Aktien ohne die Pflicht-Faktoren (REQUIRE) fliegen raus.
    Fehlende optionale Filter werden neutral (0.5) gewertet, nicht bestraft.
    """
    df = metrics_df.copy()

    # Pflicht-Faktoren muessen vorhanden sein.
    for f in REQUIRE:
        df = df[df[f].notna()]
    if df.empty:
        return df

    pct_cols = []
    for factor, hb in _HIGHER_BETTER.items():
        col = f"{factor}_pct"
        df[col] = _percentile(df[factor], hb)
        pct_cols.append((factor, col))

    def _row_score(row) -> float:
        num, wsum = 0.0, 0.0
        for factor, col in pct_cols:
            p = row[col]
            w = WEIGHTS[factor]
            if pd.isna(p):
                if factor in REQUIRE:
                    return float("nan")
                p = 0.5  # fehlender optionaler Filter -> neutral
            num += w * p
            wsum += w
        return num / wsum if wsum > 0 else float("nan")

    df["score"] = df.apply(_row_score, axis=1)
    df = df[df["score"].notna()].sort_values("score", ascending=False)
    df.insert(0, "rank", range(1, len(df) + 1))
    return df
