"""Backend smoke-test for the Phase-2 research modules.

Runs the full Screener → Fundamentals → Ranking pipeline on a tiny universe
without booting Streamlit, so I can verify the pieces fit together before
manually clicking through the UI. Also exercises the macro snapshot + sector
rotation paths in isolation.

Run from the repo root:
    python scripts/smoke_research.py
"""

from __future__ import annotations

import sys
from functools import partial
from pathlib import Path

# Make repo-root imports work when this script is run from anywhere.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config
import data_loader
import fundamentals as fund_mod
import macro_context
import ranking
import scoring
import stock_screener
import traffic_light


UNIVERSE = ["AAPL", "MSFT", "KO"]  # small + diverse + reliable yfinance coverage
START = "2023-01-01"
END = "2024-12-31"
INTERVAL = "1d"


def main() -> int:
    cfg = config.load()
    cache_db = Path(cfg["data"]["cache_db_path"])
    loader = partial(
        data_loader.load_ohlcv,
        provider="yfinance",
        cache_db=cache_db,
        api_key_env=cfg["data"]["alpha_vantage_api_key_env"],
    )

    print(f"[1/4] Screening {len(UNIVERSE)} tickers...")
    ruleset = cfg.get("screener", {}).get("default_ruleset", [])
    results = stock_screener.screen(
        UNIVERSE, ruleset,
        load_fn=loader,
        start=START, end=END, interval=INTERVAL,
    )
    for r in results:
        print(f"   {r.ticker}: {'PASS' if r.passed else 'fail'} ({r.pass_count}/{len(ruleset)} rules ok)")

    print("[2/4] Building scores...")
    weights = cfg.get("scoring", {}).get("weights", {})
    scores = []
    for r in results:
        ohlcv = loader(ticker=r.ticker, start=START, end=END, interval=INTERVAL)
        s = scoring.score_ticker(
            r.ticker,
            fund=r.fundamentals, ohlcv=ohlcv,
            sentiment=None, regime_label="unknown",
            weights=weights,
        )
        scores.append(s)
        print(f"   {r.ticker}: final={s.final:.3f}  components={[f'{c.name}={c.score:.2f}' for c in s.components]}")

    print("[3/4] Ranking...")
    bands_cfg = cfg.get("scoring", {}).get("traffic_light", {})
    bands = traffic_light.Bands(green=bands_cfg.get("green", 0.7), yellow=bands_cfg.get("yellow", 0.4))
    rank_df = ranking.rank(scores, bands)
    print(rank_df[["final", "band"]].to_string())

    print("[4/4] Macro snapshot + sector rotation (network)...")
    try:
        snap = macro_context.snapshot()
        print(f"   regime={snap.label}, flags={snap.flags}")
    except Exception as e:  # noqa: BLE001
        print(f"   macro snapshot failed: {e!r}")

    try:
        sectors = macro_context.sector_table(load_fn=loader, start=START, end=END, lookback_days=63)
        print(f"   sectors loaded: {len(sectors)} rows, top: {sectors.head(3).index.tolist()}")
    except Exception as e:  # noqa: BLE001
        print(f"   sector rotation failed: {e!r}")

    print("\nDONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
