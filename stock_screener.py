"""Stock screener orchestrator.

Takes a universe of tickers and a declarative ruleset, applies each rule,
and returns a per-ticker pass/fail breakdown. The screener never picks
trades — it produces *candidate lists* that downstream scoring can rank.

Ruleset shape (typically loaded from config.json):

    [
        {"name": "below_sma200"},
        {"name": "positive_fcf"},
        {"name": "revenue_growth", "min_pct": 0.10},
        {"name": "distance_to_sma200", "min_pct": -0.25, "max_pct": -0.05},
    ]
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

import pandas as pd

from fundamentals import Fundamentals, load_fundamentals
from screening_rules import RULES

# Callable that fetches OHLCV for a single ticker. The screener stays pure —
# the UI passes in a partial of `data_loader.load_ohlcv` with provider /
# cache_db already bound, so this module never imports vendor plumbing.
OhlcvLoader = Callable[..., pd.DataFrame]


@dataclass
class ScreenResult:
    ticker: str
    passed: bool
    rule_results: dict[str, tuple[bool, str]] = field(default_factory=dict)
    fundamentals: Fundamentals | None = None

    @property
    def pass_count(self) -> int:
        return sum(1 for p, _ in self.rule_results.values() if p)


def _apply_rule(spec: dict, fund: Fundamentals | None, ohlcv: pd.DataFrame | None) -> tuple[bool, str]:
    name = spec["name"]
    entry = RULES.get(name)
    if entry is None:
        return (False, f"unknown rule '{name}'")

    fn = entry["fn"]
    kwargs = {k: spec[k] for k in entry["kwargs"] if k in spec}
    args = []
    if "fund" in entry["needs"]:
        if fund is None:
            return (False, f"{name}: no fundamentals")
        args.append(fund)
    if "ohlcv" in entry["needs"]:
        if ohlcv is None or ohlcv.empty:
            return (False, f"{name}: no OHLCV")
        args.append(ohlcv)
    try:
        return fn(*args, **kwargs)
    except NotImplementedError as e:
        return (False, f"{name}: {e}")
    except Exception as e:  # noqa: BLE001 - surface rule errors without crashing the screen
        return (False, f"{name}: error {e!r}")


def screen_one(
    ticker: str,
    ruleset: list[dict],
    *,
    load_fn: OhlcvLoader,
    start: str,
    end: str,
    interval: str = "1d",
    fund: Fundamentals | None = None,
    cache_db: Path | None = None,
) -> ScreenResult:
    """Run all rules for a single ticker. Loads OHLCV/fundamentals lazily.

    `load_fn` must accept (ticker, start=, end=, interval=) and return a
    DataFrame. The UI binds the provider/cache details via `functools.partial`.
    `cache_db` is passed through to `load_fundamentals` for SQLite caching —
    critical when screening hundreds of tickers.
    """
    needs_fund = any("fund" in RULES.get(r["name"], {}).get("needs", ()) for r in ruleset)
    needs_ohlcv = any("ohlcv" in RULES.get(r["name"], {}).get("needs", ()) for r in ruleset)

    if needs_fund and fund is None:
        try:
            fund = load_fundamentals(ticker, cache_db=cache_db)
        except Exception:  # noqa: BLE001
            fund = None

    ohlcv = None
    if needs_ohlcv:
        try:
            ohlcv = load_fn(ticker=ticker, start=start, end=end, interval=interval)
        except Exception:  # noqa: BLE001
            ohlcv = None

    results: dict[str, tuple[bool, str]] = {}
    for spec in ruleset:
        results[spec["name"]] = _apply_rule(spec, fund, ohlcv)

    all_passed = all(p for p, _ in results.values()) if results else False
    return ScreenResult(ticker=ticker, passed=all_passed, rule_results=results, fundamentals=fund)


def screen(
    universe: Iterable[str],
    ruleset: list[dict],
    *,
    load_fn: OhlcvLoader,
    start: str,
    end: str,
    interval: str = "1d",
    cache_db: Path | None = None,
) -> list[ScreenResult]:
    """Run the screen across a universe of tickers."""
    return [
        screen_one(
            t, ruleset, load_fn=load_fn,
            start=start, end=end, interval=interval,
            cache_db=cache_db,
        )
        for t in universe
    ]


def to_dataframe(results: list[ScreenResult]) -> pd.DataFrame:
    """Flatten a list of ScreenResults into a UI-friendly DataFrame."""
    rows = []
    for r in results:
        row: dict = {"ticker": r.ticker, "passed": r.passed, "pass_count": r.pass_count}
        for rule_name, (ok, note) in r.rule_results.items():
            row[f"{rule_name}__ok"] = ok
            row[f"{rule_name}__note"] = note
        rows.append(row)
    return pd.DataFrame(rows).set_index("ticker")
