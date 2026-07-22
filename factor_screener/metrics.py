"""
Kennzahlen-Mathe: aus RawFinancials die vier Faktoren rechnen.

Alle vier sind Ratios und damit waehrungsneutral (Zaehler und Nenner in
derselben Waehrung), also brauchen wir keinen Wechselkurs fuer US vs. EU.

  quality  = Gross Profitability = (Revenue - COGS) / Total Assets   (hoeher besser)
  value    = EV / EBIT                                               (niedriger besser)
  accruals = (Net Income - Operating Cash Flow) / Total Assets       (niedriger besser)
  issuance = (Shares_now - Shares_prev) / Shares_prev                (niedriger besser)
"""
from __future__ import annotations
from dataclasses import dataclass

from data_source import RawFinancials


@dataclass
class Metrics:
    ticker: str
    quality: float | None = None      # gross profitability
    value: float | None = None        # EV/EBIT
    accruals: float | None = None
    issuance: float | None = None
    market_cap: float | None = None
    enterprise_value: float | None = None
    currency: str | None = None


def _div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def compute(raw: RawFinancials) -> Metrics:
    m = Metrics(ticker=raw.ticker, currency=raw.currency)

    # Quality: Gross Profitability (Novy-Marx)
    if raw.revenue is not None and raw.cogs is not None:
        m.quality = _div(raw.revenue - raw.cogs, raw.total_assets)

    # Value: EV/EBIT. EV = MarketCap + Debt - Cash. EBIT muss positiv sein,
    # sonst ist das Multiple sinnlos (negative Gewinne) -> None (nicht rankbar).
    if raw.price is not None and raw.shares_now is not None:
        m.market_cap = raw.price * raw.shares_now
        m.enterprise_value = m.market_cap + (raw.total_debt or 0.0) - (raw.cash or 0.0)
        if raw.ebit is not None and raw.ebit > 0:
            m.value = _div(m.enterprise_value, raw.ebit)

    # Accruals: (Net Income - Operating Cash Flow) / Assets. Hoch = "schmutzige" Gewinne.
    if raw.net_income is not None and raw.op_cash_flow is not None:
        m.accruals = _div(raw.net_income - raw.op_cash_flow, raw.total_assets)

    # Net Share Issuance: YoY-Veraenderung der Aktienanzahl. Positiv = Verwaesserung.
    if raw.shares_now is not None and raw.shares_prev is not None and raw.shares_prev > 0:
        m.issuance = (raw.shares_now - raw.shares_prev) / raw.shares_prev

    return m
