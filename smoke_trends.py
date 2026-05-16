"""Smoke test for trends_loader. Hits Google Trends live via pytrends.

Run: python smoke_trends.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

import config
import trends_loader


def main() -> int:
    cfg = config.load()
    cache_db = Path(cfg["data"]["cache_db_path"])

    end = pd.Timestamp.utcnow().normalize()
    start = end - pd.Timedelta(days=30)
    start_s, end_s = start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")

    print(f"[1] fetch_trends(['python'], {start_s}..{end_s}) ...")
    raw = trends_loader.fetch_trends(["python"], start_s, end_s, geo="")
    assert not raw.empty, "fetch_trends returned empty DataFrame"
    assert "python" in raw.columns, f"missing 'python' column, got: {list(raw.columns)}"
    print(f"    {len(raw)} rows, columns={list(raw.columns)}")

    print(f"[2] load_trends('ai_hype', {start_s}..{end_s}) ...")
    df = trends_loader.load_trends("ai_hype", start_s, end_s, cache_db)
    assert not df.empty, "load_trends returned empty"
    expected_keywords = set(cfg["signals"]["keyword_sets"]["ai_hype"])
    assert expected_keywords.issubset(set(df.columns)), (
        f"missing keywords: {expected_keywords - set(df.columns)}"
    )
    print(f"    {len(df)} rows, columns={list(df.columns)}")

    print(f"[3] trends_signal('ai_hype', ohlcv_index) ...")
    ohlcv_index = pd.date_range(start_s, end_s, freq="D")
    sig = trends_loader.trends_signal("ai_hype", ohlcv_index, cache_db, agg="mean")
    assert isinstance(sig, pd.Series), f"expected Series, got {type(sig)}"
    assert sig.index.equals(ohlcv_index), "signal index does not match OHLCV index"
    print(f"    signal length={len(sig)}  mean={sig.mean():.1f}  non-null={sig.notna().sum()}")

    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
