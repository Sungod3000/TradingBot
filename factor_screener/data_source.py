"""
Datenschicht (austauschbar).

Holt pro Ticker die Roh-Zahlen aus den Finanz-Statements und gibt sie als
`RawFinancials` zurueck. Bewusst KEINE Kennzahlen-Mathe hier - die lebt in
metrics.py. So kann man spaeter fuer den Backtest die Quelle tauschen
(z.B. EODHD/FMP mit toten Firmen), ohne Metrik- oder Scoring-Code anzufassen.

Wichtig: wir rechnen aus den Statements, nicht aus yfinance `.info` - denn
`.info` ist unzuverlaessig und liefert v.a. bei EU-Tickern oft leere Felder
(z.B. market_cap = None bei SAP.DE).
"""
from __future__ import annotations
from dataclasses import dataclass, field

import pandas as pd
import yfinance as yf


@dataclass
class RawFinancials:
    """Roh-Zahlen eines Tickers. None = Quelle hatte den Wert nicht."""
    ticker: str
    price: float | None = None
    shares_now: float | None = None
    shares_prev: float | None = None
    revenue: float | None = None
    cogs: float | None = None
    ebit: float | None = None
    net_income: float | None = None
    total_assets: float | None = None
    total_debt: float | None = None
    cash: float | None = None
    op_cash_flow: float | None = None
    currency: str | None = None
    missing: list[str] = field(default_factory=list)


def _row(df: pd.DataFrame | None, candidates: list[str], col: int = 0) -> float | None:
    """Wert der `col`-ten Periode (0 = neueste) fuer das erste passende Zeilen-Label.

    yfinance-Statements haben Kennzahlen als Index und Perioden-Enddaten als
    Spalten (neueste zuerst). Zeilen-Labels sind versionsabhaengig -> mehrere
    Kandidaten probieren.
    """
    if df is None or df.empty or col >= df.shape[1]:
        return None
    for label in candidates:
        if label in df.index:
            try:
                val = df.loc[label].iloc[col]
            except (IndexError, KeyError):
                continue
            if val is None or pd.isna(val):
                continue
            try:
                return float(val)
            except (TypeError, ValueError):
                continue
    return None


class YFinanceSource:
    """Standard-Adapter: liest Statements ueber yfinance."""

    name = "yfinance"

    def fetch(self, ticker: str) -> RawFinancials:
        tk = yf.Ticker(ticker)
        inc = _safe(lambda: tk.income_stmt)
        bs = _safe(lambda: tk.balance_sheet)
        cf = _safe(lambda: tk.cashflow)

        r = RawFinancials(ticker=ticker)
        r.revenue = _row(inc, ["Total Revenue", "Operating Revenue"])
        r.cogs = _row(inc, ["Cost Of Revenue", "Reconciled Cost Of Revenue"])
        r.ebit = _row(inc, ["EBIT", "Operating Income"])
        r.net_income = _row(inc, ["Net Income",
                                  "Net Income From Continuing Operation Net Minority Interest"])
        r.total_assets = _row(bs, ["Total Assets"])
        r.total_debt = _row(bs, ["Total Debt", "Long Term Debt"])
        r.cash = _row(bs, ["Cash And Cash Equivalents", "Cash And Cash Equivalents And Short Term Investments", "Cash"])
        r.op_cash_flow = _row(cf, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"])
        r.shares_now = _row(bs, ["Ordinary Shares Number", "Share Issued"], col=0)
        r.shares_prev = _row(bs, ["Ordinary Shares Number", "Share Issued"], col=1)

        # Preis aus der Kurshistorie (fast_info.last_price ist oft None).
        h = _safe(lambda: tk.history(period="5d"))
        if h is not None and not h.empty:
            r.price = float(h["Close"].iloc[-1])

        # Waehrung nur informativ - alle unsere Kennzahlen sind Ratios und
        # damit waehrungsneutral pro Firma.
        fi = _safe(lambda: tk.fast_info)
        if fi is not None:
            try:
                r.currency = fi.get("currency")
                if r.shares_now is None:
                    r.shares_now = fi.get("shares")
            except Exception:
                pass

        for name in ("price", "shares_now", "revenue", "cogs", "ebit",
                     "net_income", "total_assets", "op_cash_flow"):
            if getattr(r, name) is None:
                r.missing.append(name)
        return r


def _safe(fn):
    """yfinance wirft gern mal - Fehler zu None schlucken."""
    try:
        return fn()
    except Exception:
        return None


# Aktive Quelle. Fuer Phase 2 (Backtest) hier gegen einen anderen Adapter tauschen.
DATA_SOURCE = YFinanceSource()
