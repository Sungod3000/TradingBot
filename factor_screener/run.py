"""
Einstiegspunkt fuer den Faktor-Screener.

Beispiele (aus dem Ordner factor_screener/ ausfuehren):
  python run.py                       # S&P 500
  python run.py --universe eu         # EURO STOXX 50
  python run.py --universe all        # beide zusammen
  python run.py --limit 30            # nur die ersten 30 (schneller Test)
  python run.py --refresh             # Cache ignorieren, alles neu holen
"""
from __future__ import annotations
import argparse

import screener


def main() -> None:
    p = argparse.ArgumentParser(description="Value x Quality Faktor-Screener (US + EU)")
    p.add_argument("--universe", default="sp500", choices=["sp500", "eu", "all"],
                   help="Aktien-Universum (Standard: sp500)")
    p.add_argument("--limit", type=int, default=None,
                   help="Nur die ersten N Ticker (fuer schnelle Tests)")
    p.add_argument("--refresh", action="store_true",
                   help="Cache ignorieren und frisch von Yahoo holen")
    p.add_argument("--top", type=int, default=15, help="Wie viele Top/Flop zeigen")
    args = p.parse_args()

    ranked = screener.run(args.universe, limit=args.limit, refresh=args.refresh)
    screener.show(ranked, top=args.top)


if __name__ == "__main__":
    main()
