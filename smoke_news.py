"""Smoke test for news_loader. Hits GDELT 2.0 live (no API key needed).

Run: python smoke_news.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

import config
import news_loader


def main() -> int:
    cfg = config.load()
    cache_db = Path(cfg["data"]["cache_db_path"])

    end = pd.Timestamp.utcnow().normalize()
    start = end - pd.Timedelta(days=3)
    start_s, end_s = start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")

    print(f"[1] fetch_articles(['ChatGPT'], {start_s}..{end_s}, max=20) ...")
    raw = news_loader.fetch_articles(["ChatGPT"], start_s, end_s, max_results=20)
    assert not raw.empty, "fetch_articles returned empty DataFrame"
    expected_cols = {"published_at", "title", "url", "domain", "snippet", "query"}
    assert expected_cols.issubset(raw.columns), (
        f"missing columns: {expected_cols - set(raw.columns)}"
    )
    print(f"    {len(raw)} articles, columns={list(raw.columns)}")

    print(f"[2] load_articles('ai_hype', {start_s}..{end_s}) ...")
    df = news_loader.load_articles("ai_hype", start_s, end_s, cache_db)
    assert not df.empty, "load_articles returned empty"
    assert "query" in df.columns
    print(f"    {len(df)} articles across queries: {sorted(df['query'].unique())}")

    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
