"""News article retrieval via GDELT 2.0 DOC API.

GDELT 2.0 DOC API is free, no key required. We use ArtList mode and request JSON.
Each row in the returned DataFrame represents one article (title + url + metadata).
Snippet text is not provided by GDELT's basic ArtList response — that column is
left as empty string for now; richer text would require scraping article URLs.
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import pandas as pd
import requests

import config
from database import read_articles, upsert_articles


GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
# GDELT's documented rate limit is 1 query per 5 seconds; use 8s for safety margin.
_GDELT_RATE_LIMIT_SLEEP_SEC = 8.0
_GDELT_HEADERS = {"User-Agent": "TradingBot/0.1 (research workbench)"}
_last_request_monotonic: float = 0.0


def _gdelt_rate_limit() -> None:
    """Block until at least _GDELT_RATE_LIMIT_SLEEP_SEC has passed since the last call."""
    global _last_request_monotonic
    elapsed = time.monotonic() - _last_request_monotonic
    if elapsed < _GDELT_RATE_LIMIT_SLEEP_SEC:
        time.sleep(_GDELT_RATE_LIMIT_SLEEP_SEC - elapsed)
    _last_request_monotonic = time.monotonic()


def _query_hash(query: str, start: str, end: str) -> str:
    raw = f"{query.strip().lower()}|{start}|{end}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _to_gdelt_datetime(date_str: str, end_of_day: bool = False) -> str:
    """Convert YYYY-MM-DD to GDELT's YYYYMMDDHHMMSS."""
    ts = pd.Timestamp(date_str)
    if end_of_day:
        ts = ts + pd.Timedelta(hours=23, minutes=59, seconds=59)
    return ts.strftime("%Y%m%d%H%M%S")


def _parse_seendate(raw: str) -> pd.Timestamp:
    """GDELT 'seendate' is formatted YYYYMMDDTHHMMSSZ."""
    try:
        return pd.to_datetime(raw, format="%Y%m%dT%H%M%SZ", utc=True).tz_convert(None)
    except (ValueError, TypeError):
        return pd.Timestamp.utcnow()


def fetch_articles(
    keywords: list[str],
    start: str,
    end: str,
    max_results: int = 250,
) -> pd.DataFrame:
    """Fetch articles for each keyword from GDELT 2.0.

    Returns one row per (query, article) pair. The same URL can appear under
    multiple keywords if both queries hit it.
    """
    rows: list[dict] = []

    for kw in keywords:
        _gdelt_rate_limit()
        params = {
            "query": kw,
            "mode": "ArtList",
            "format": "json",
            "startdatetime": _to_gdelt_datetime(start),
            "enddatetime": _to_gdelt_datetime(end, end_of_day=True),
            "maxrecords": max_results,
        }
        resp = requests.get(GDELT_URL, params=params, headers=_GDELT_HEADERS, timeout=30)
        resp.raise_for_status()
        try:
            payload = resp.json()
        except ValueError:
            # GDELT occasionally returns empty body on no-results
            continue

        for art in payload.get("articles", []):
            rows.append(
                {
                    "query": kw,
                    "title": art.get("title", "") or "",
                    "url": art.get("url", ""),
                    "domain": art.get("domain", "") or "",
                    "snippet": "",  # not provided by GDELT ArtList JSON
                    "published_at": _parse_seendate(art.get("seendate", "")),
                }
            )

    if not rows:
        return pd.DataFrame(
            columns=["published_at", "title", "url", "domain", "snippet", "query"]
        )

    df = pd.DataFrame(rows)
    df = df[df["url"].astype(bool)].drop_duplicates(subset=["query", "url"])
    return df.reset_index(drop=True)


def load_articles(
    keyword_set: str,
    start: str,
    end: str,
    cache_db: Path,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Load a keyword set's articles with SQLite caching.

    Caches per-(keyword, window) so editing the set's membership only re-fetches
    new members. Returns the union of all members' articles.
    """
    cfg = config.load()
    sets = cfg["signals"]["keyword_sets"]
    if keyword_set not in sets:
        raise KeyError(f"Unknown keyword set: {keyword_set!r}. Known: {list(sets)}")
    keywords = sets[keyword_set]
    max_results = cfg["signals"]["news"]["max_results_per_query"]

    frames: list[pd.DataFrame] = []
    keywords_to_fetch: list[str] = []

    if not force_refresh:
        for kw in keywords:
            cached = read_articles(cache_db, _query_hash(kw, start, end))
            if not cached.empty:
                frames.append(cached)
            else:
                keywords_to_fetch.append(kw)
    else:
        keywords_to_fetch = list(keywords)

    if keywords_to_fetch:
        fresh = fetch_articles(keywords_to_fetch, start, end, max_results=max_results)
        for kw in keywords_to_fetch:
            kw_rows = fresh[fresh["query"] == kw]
            upsert_articles(cache_db, _query_hash(kw, start, end), kw, kw_rows)
        if not fresh.empty:
            frames.append(fresh)

    if not frames:
        return pd.DataFrame(
            columns=["published_at", "title", "url", "domain", "snippet", "query"]
        )

    out = pd.concat(frames, ignore_index=True)
    return out.drop_duplicates(subset=["query", "url"]).reset_index(drop=True)
