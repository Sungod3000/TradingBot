"""
Orchestrierung: Universum -> Rohdaten (mit Cache) -> Kennzahlen -> Score -> CSV.

Cache: metrics_cache.csv haelt pro Ticker die berechneten Kennzahlen plus
Zeitstempel. Nur Ticker, die fehlen oder aelter als CACHE_TTL_HOURS sind,
werden neu von Yahoo geholt - so dauert ein zweiter Lauf Sekunden statt Minuten.
"""
from __future__ import annotations
import time
from datetime import datetime, timezone
from dataclasses import asdict

import pandas as pd

import config
import universe
from data_source import DATA_SOURCE
from metrics import compute
from scoring import score_frame

_CACHE_FILE = config.CACHE_DIR / "metrics_cache.csv"
_METRIC_FIELDS = ["quality", "value", "accruals", "issuance",
                  "market_cap", "enterprise_value", "currency"]


def _load_cache() -> pd.DataFrame:
    if _CACHE_FILE.exists():
        return pd.read_csv(_CACHE_FILE, parse_dates=["fetched_at"]).set_index("ticker")
    return pd.DataFrame(columns=["fetched_at", *_METRIC_FIELDS])


def _is_fresh(ts) -> bool:
    if pd.isna(ts):
        return False
    age_h = (datetime.now(timezone.utc) - ts.to_pydatetime().replace(tzinfo=timezone.utc)).total_seconds() / 3600
    return age_h < config.CACHE_TTL_HOURS


def gather(tickers: list[str], *, refresh: bool = False) -> pd.DataFrame:
    """Kennzahlen fuer alle Ticker sammeln (Cache nutzen wo moeglich)."""
    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = _load_cache()
    rows = {}
    n = len(tickers)

    for i, t in enumerate(tickers, 1):
        if (not refresh and t in cache.index and _is_fresh(cache.loc[t, "fetched_at"])):
            rows[t] = cache.loc[t, _METRIC_FIELDS].to_dict()
            continue
        print(f"  [{i}/{n}] {t} ...", flush=True)
        m = compute(DATA_SOURCE.fetch(t))
        d = asdict(m)
        d.pop("ticker", None)
        rows[t] = {k: d.get(k) for k in _METRIC_FIELDS}
        rows[t]["fetched_at"] = datetime.now(timezone.utc)
        time.sleep(config.SLEEP_BETWEEN_TICKERS)

    # Cache aktualisieren (frisch geholte Zeilen ueberschreiben alte).
    fresh = pd.DataFrame.from_dict(
        {t: r for t, r in rows.items() if "fetched_at" in r}, orient="index"
    )
    if not fresh.empty:
        fresh.index.name = "ticker"
        cache = fresh.combine_first(cache) if not cache.empty else fresh
        cache.reset_index().to_csv(_CACHE_FILE, index=False)

    out = pd.DataFrame.from_dict(rows, orient="index")[_METRIC_FIELDS]
    out.index.name = "ticker"
    num_cols = [c for c in _METRIC_FIELDS if c != "currency"]
    out[num_cols] = out[num_cols].apply(pd.to_numeric, errors="coerce")
    return out


def run(universe_name: str = "sp500", *, limit: int | None = None,
        refresh: bool = False) -> pd.DataFrame:
    config.check_weights()
    tickers = universe.load(universe_name)
    if limit:
        tickers = tickers[:limit]
    print(f"Universum '{universe_name}': {len(tickers)} Ticker")

    metrics_df = gather(tickers, refresh=refresh)
    ranked = score_frame(metrics_df)

    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d")
    out_path = config.OUTPUT_DIR / f"screen_{universe_name}_{stamp}.csv"
    ranked.to_csv(out_path)
    print(f"\nRangliste gespeichert: {out_path}")
    print(f"Bewertet: {len(ranked)} von {len(metrics_df)} Tickern "
          f"(Rest ohne Quality/Value-Daten aussortiert)")
    return ranked


def show(ranked: pd.DataFrame, top: int = 15) -> None:
    """Kompakte Konsolenausgabe: Top- und Flop-Namen."""
    if ranked.empty:
        print("Keine Ergebnisse.")
        return
    cols = ["rank", "score", "quality", "value", "accruals", "issuance"]
    cols = [c for c in cols if c in ranked.columns]
    pd.set_option("display.float_format", lambda x: f"{x:,.3f}")
    print(f"\n=== TOP {top} (Value x Quality) ===")
    print(ranked[cols].head(top).to_string())
    print(f"\n=== FLOP {min(top, len(ranked))} (schlechteste zuerst) ===")
    print(ranked[cols].tail(top).iloc[::-1].to_string())
