"""Smoke test for sentiment.py. Requires Ollama running locally.

Run: python smoke_sentiment.py

If Ollama is not running, this script prints a clear skip message and exits 0.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import requests

import config
import sentiment


def _ollama_up(url: str) -> bool:
    try:
        r = requests.get(f"{url}/api/tags", timeout=2)
        return r.status_code == 200
    except requests.RequestException:
        return False


def main() -> int:
    cfg = config.load()
    cache_db = Path(cfg["data"]["cache_db_path"])
    ollama_url = cfg["signals"]["sentiment"]["ollama_url"]
    model = cfg["signals"]["sentiment"]["ollama_model"]

    if not _ollama_up(ollama_url):
        print(f"SKIP: Ollama not reachable at {ollama_url}. Start it and pull '{model}'.")
        return 0

    articles = pd.DataFrame(
        [
            {"url": "https://example.com/a", "title": "Company beats earnings, stock surges",
             "snippet": "", "query": "test", "published_at": pd.Timestamp("2026-05-15"),
             "domain": "example.com"},
            {"url": "https://example.com/b", "title": "Massive layoffs hit tech sector",
             "snippet": "", "query": "test", "published_at": pd.Timestamp("2026-05-15"),
             "domain": "example.com"},
            {"url": "https://example.com/c", "title": "Quarterly report released today",
             "snippet": "", "query": "test", "published_at": pd.Timestamp("2026-05-15"),
             "domain": "example.com"},
        ]
    )

    print(f"[1] score_articles(3 articles, model={model}) ...")
    scored = sentiment.score_articles(articles, model=model, ollama_url=ollama_url, cache_db=cache_db)
    assert {"score", "label", "reasoning"}.issubset(scored.columns), (
        f"missing sentiment columns, got: {list(scored.columns)}"
    )
    assert scored["score"].between(-1.0, 1.0).all(), "score out of [-1, 1]"
    assert scored["label"].isin({"negative", "neutral", "positive"}).all(), (
        f"unexpected labels: {scored['label'].unique()}"
    )
    print(scored[["title", "score", "label"]].to_string(index=False))

    print(f"[2] sentiment_signal(scored, daily index) ...")
    idx = pd.date_range("2026-05-14", "2026-05-16", freq="D")
    sig = sentiment.sentiment_signal(scored, idx, agg="mean")
    assert isinstance(sig, pd.Series)
    assert sig.index.equals(idx)
    print(f"    signal length={len(sig)}  non-null={sig.notna().sum()}")

    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
