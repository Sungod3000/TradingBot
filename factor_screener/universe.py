"""
Universum-Loader: holt Ticker-Listen von Wikipedia (gratis, kein API-Key).

Rueckgabe sind immer yfinance-taugliche Ticker:
  - US-Klassenaktien: 'BRK.B' -> 'BRK-B'
  - EU: EURO STOXX 50 liefert bereits fertige Yahoo-Ticker (z.B. 'AI.PA') -> unveraendert.

Braucht `lxml` (fuer pandas.read_html) und `requests`.
"""
from __future__ import annotations
import io
import pandas as pd
import requests

from config import HTTP_HEADERS

_SP500 = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
_ESTOXX50 = "https://en.wikipedia.org/wiki/EURO_STOXX_50"


def _read_tables(url: str) -> list[pd.DataFrame]:
    resp = requests.get(url, headers=HTTP_HEADERS, timeout=20)
    resp.raise_for_status()
    return pd.read_html(io.StringIO(resp.text))


def _find_column(tables: list[pd.DataFrame], name: str) -> pd.Series:
    """Erste Tabelle mit passender Spalte finden und diese Spalte zurueckgeben."""
    for tbl in tables:
        cols = {str(c).strip().lower(): c for c in tbl.columns}
        if name.lower() in cols:
            return tbl[cols[name.lower()]].dropna().astype(str)
    raise RuntimeError(f"Spalte '{name}' auf Wikipedia-Seite nicht gefunden "
                       f"(Layout evtl. geaendert).")


def load_sp500() -> list[str]:
    """~500 US-Large-Caps. Punkt-Ticker fuer Yahoo normalisieren (BRK.B -> BRK-B)."""
    symbols = _find_column(_read_tables(_SP500), "Symbol")
    out = {s.split("[")[0].strip().upper().replace(".", "-") for s in symbols}
    return sorted(t for t in out if t)


def load_eurostoxx50() -> list[str]:
    """50 EU-Large-Caps. Wikipedia liefert die Ticker schon im Yahoo-Format."""
    tickers = _find_column(_read_tables(_ESTOXX50), "Ticker")
    out = {t.split("[")[0].strip().upper() for t in tickers}
    return sorted(t for t in out if t and "." in t)  # muessen eine Boersen-Endung haben


# Registry: Name -> Loader. Neue Universen hier ergaenzen.
_LOADERS = {
    "sp500": load_sp500,
    "eu": load_eurostoxx50,
}


def load(name: str) -> list[str]:
    """Universum per Name laden. 'all' = S&P 500 + EURO STOXX 50."""
    name = name.lower()
    if name == "all":
        return sorted(set(load_sp500()) | set(load_eurostoxx50()))
    if name not in _LOADERS:
        raise KeyError(f"Unbekanntes Universum '{name}'. Optionen: {list(_LOADERS) + ['all']}")
    return _LOADERS[name]()
