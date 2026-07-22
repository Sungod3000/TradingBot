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
import news_google_rss
from database import read_articles, upsert_articles


GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
# Defaults — overridable from config.json → signals.news. GDELT's documented
# rate limit is 1 query per 5 seconds; conservative defaults avoid 429s and
# read-timeouts on large queries.
_DEFAULT_RATE_LIMIT_SLEEP_SEC = 15.0
_DEFAULT_TIMEOUT_SEC = 60
_GDELT_HEADERS = {"User-Agent": "TradingBot/0.1 (research workbench)"}
# Just one quick retry — if GDELT is angry we fall over to Google News RSS
# rather than blocking the UI for minutes.
_GDELT_RETRY_DELAYS_SEC = (15.0,)
_last_request_monotonic: float = 0.0


class GdeltUnavailable(Exception):
    """Raised when GDELT consistently fails (429 / timeout / connection error).

    Caller is expected to switch to a fallback source rather than retry harder.
    """


def _load_news_cfg() -> tuple[float, int]:
    """Read throttle + timeout from config.json with safe fallbacks."""
    try:
        ncfg = config.load().get("signals", {}).get("news", {})
        rate = float(ncfg.get("rate_limit_sleep_sec", _DEFAULT_RATE_LIMIT_SLEEP_SEC))
        timeout = int(ncfg.get("request_timeout_sec", _DEFAULT_TIMEOUT_SEC))
        return rate, timeout
    except Exception:  # noqa: BLE001
        return _DEFAULT_RATE_LIMIT_SLEEP_SEC, _DEFAULT_TIMEOUT_SEC


def _allowed_languages() -> list[str]:
    """Languages to keep in GDELT results. Default: english + german."""
    try:
        langs = config.load().get("signals", {}).get("news", {}).get("allowed_languages")
        return [str(l).lower() for l in langs] if langs else ["english", "german"]
    except Exception:  # noqa: BLE001
        return ["english", "german"]


def _build_query(keyword: str, allowed_languages: list[str]) -> str:
    """Combine the keyword with a GDELT sourcelang filter.

    GDELT syntax: spaces = AND, parenthesized OR for alternatives. Filtering
    server-side keeps the result set focused; we also filter client-side as
    belt-and-suspenders since GDELT occasionally returns off-language hits.
    """
    if not allowed_languages:
        return keyword
    lang_filter = " OR ".join(f"sourcelang:{l}" for l in allowed_languages)
    return f"{keyword} ({lang_filter})"


def _gdelt_rate_limit(min_sleep_sec: float) -> None:
    """Block until at least min_sleep_sec has passed since the last call."""
    global _last_request_monotonic
    elapsed = time.monotonic() - _last_request_monotonic
    if elapsed < min_sleep_sec:
        time.sleep(min_sleep_sec - elapsed)
    _last_request_monotonic = time.monotonic()


def _gdelt_get(params: dict) -> requests.Response:
    """GET against GDELT with one quick retry; raises GdeltUnavailable on failure.

    GDELT throttles aggressively — after a burst of queries it returns 429
    or stops responding entirely (read timeout). With Google News RSS as a
    fallback (see `news_google_rss`), there's no point waiting minutes for
    GDELT to recover; we try once, retry after 15s, then bail out.
    """
    rate_sec, timeout_sec = _load_news_cfg()
    last_err: str = ""
    for attempt in range(len(_GDELT_RETRY_DELAYS_SEC) + 1):
        _gdelt_rate_limit(rate_sec)
        try:
            resp = requests.get(GDELT_URL, params=params, headers=_GDELT_HEADERS, timeout=timeout_sec)
        except requests.exceptions.ReadTimeout:
            last_err = f"read timeout ({timeout_sec}s)"
        except requests.exceptions.ConnectionError as e:
            last_err = f"connection error: {e}"
        else:
            if resp.status_code != 429:
                resp.raise_for_status()
                return resp
            last_err = "429 rate-limited"
        if attempt < len(_GDELT_RETRY_DELAYS_SEC):
            time.sleep(_GDELT_RETRY_DELAYS_SEC[attempt])
    raise GdeltUnavailable(last_err)


def _query_hash(query: str, start: str, end: str, allowed_languages: list[str] | None = None) -> str:
    """Cache key — includes language filter so changing it invalidates old rows."""
    langs = "|".join(sorted(allowed_languages)) if allowed_languages else ""
    raw = f"{query.strip().lower()}|{start}|{end}|{langs}"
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
    allowed_languages: list[str] | None = None,
) -> tuple[pd.DataFrame, set[str]]:
    """Fetch articles for each keyword, with Google News RSS as fallback.

    Returns `(df, fallback_keywords)` — the set names which keywords were
    served by Google News RSS instead of GDELT. Once GDELT fails for any
    keyword in the batch, we skip it for the remaining keywords too (no
    point hammering a banned endpoint).
    """
    if allowed_languages is None:
        allowed_languages = _allowed_languages()
    rows: list[dict] = []
    fallback_used: set[str] = set()
    skip_gdelt = False

    for kw in keywords:
        kw_rows: list[dict] = []

        if not skip_gdelt:
            params = {
                "query": _build_query(kw, allowed_languages),
                "mode": "ArtList",
                "format": "json",
                "startdatetime": _to_gdelt_datetime(start),
                "enddatetime": _to_gdelt_datetime(end, end_of_day=True),
                "maxrecords": max_results,
            }
            try:
                resp = _gdelt_get(params)
                try:
                    payload = resp.json()
                except ValueError:
                    payload = {}
                for art in payload.get("articles", []):
                    lang = (art.get("language") or "").lower()
                    if allowed_languages and lang and lang not in allowed_languages:
                        continue
                    kw_rows.append({
                        "query": kw,
                        "title": art.get("title", "") or "",
                        "url": art.get("url", ""),
                        "domain": art.get("domain", "") or "",
                        "snippet": "",
                        "published_at": _parse_seendate(art.get("seendate", "")),
                        "language": lang or "",
                    })
            except (GdeltUnavailable, requests.HTTPError):
                skip_gdelt = True  # entire remainder of batch goes to fallback

        if skip_gdelt or not kw_rows:
            # GDELT failed for this keyword (or returned nothing). Try Google News RSS.
            try:
                fb_df = news_google_rss.fetch_google_rss(kw, allowed_languages=allowed_languages)
            except Exception:  # noqa: BLE001
                fb_df = pd.DataFrame()
            if not fb_df.empty:
                # Date-filter Google RSS results to the requested window.
                start_ts, end_ts = pd.Timestamp(start), pd.Timestamp(end) + pd.Timedelta(days=1)
                fb_df = fb_df[
                    (pd.to_datetime(fb_df["published_at"]) >= start_ts)
                    & (pd.to_datetime(fb_df["published_at"]) < end_ts)
                ]
                if not fb_df.empty:
                    kw_rows = fb_df.to_dict("records")
                    fallback_used.add(kw)

        rows.extend(kw_rows)

    if not rows:
        empty = pd.DataFrame(
            columns=["published_at", "title", "url", "domain", "snippet", "language", "query"]
        )
        return empty, fallback_used

    df = pd.DataFrame(rows)
    df = df[df["url"].astype(bool)].drop_duplicates(subset=["query", "url"])
    return df.reset_index(drop=True), fallback_used


def load_articles(
    keyword_set: str,
    start: str,
    end: str,
    cache_db: Path,
    force_refresh: bool = False,
) -> tuple[pd.DataFrame, set[str]]:
    """Load a keyword set's articles with SQLite caching.

    Returns `(df, fallback_keywords)` — the set of keywords served from
    Google News RSS this call (cached rows count as not-fallback for the
    current call).
    """
    cfg = config.load()
    sets = cfg["signals"]["keyword_sets"]
    if keyword_set not in sets:
        raise KeyError(f"Unknown keyword set: {keyword_set!r}. Known: {list(sets)}")
    keywords = sets[keyword_set]
    ncfg = cfg["signals"]["news"]
    max_results = ncfg.get("max_results_per_query", 250)
    allowed = _allowed_languages()

    frames: list[pd.DataFrame] = []
    keywords_to_fetch: list[str] = []
    fallback_used: set[str] = set()

    if not force_refresh:
        for kw in keywords:
            cached = read_articles(cache_db, _query_hash(kw, start, end, allowed))
            if not cached.empty:
                frames.append(cached)
            else:
                keywords_to_fetch.append(kw)
    else:
        keywords_to_fetch = list(keywords)

    if keywords_to_fetch:
        fresh, fallback_used = fetch_articles(
            keywords_to_fetch, start, end,
            max_results=max_results, allowed_languages=allowed,
        )
        for kw in keywords_to_fetch:
            kw_rows = fresh[fresh["query"] == kw]
            upsert_articles(cache_db, _query_hash(kw, start, end, allowed), kw, kw_rows)
        if not fresh.empty:
            frames.append(fresh)

    if not frames:
        empty = pd.DataFrame(
            columns=["published_at", "title", "url", "domain", "snippet", "language", "query"]
        )
        return empty, fallback_used

    out = pd.concat(frames, ignore_index=True)
    return out.drop_duplicates(subset=["query", "url"]).reset_index(drop=True), fallback_used


def load_recent_articles(
    keyword_set: str,
    cache_db: Path,
    *,
    lookback_days: int | None = None,
    min_articles: int | None = None,
    max_lookback_days: int | None = None,
) -> tuple[pd.DataFrame, int, set[str]]:
    """Load articles over a recent window, expanding until `min_articles` is met.

    Returns `(df, effective_lookback_days, fallback_keywords)`. The expansion
    doubles the window each step (7 → 14 → 28 → ...) up to `max_lookback_days`.
    `fallback_keywords` is the union over all attempts of keywords that used
    the Google News RSS fallback.
    """
    cfg = config.load().get("signals", {}).get("news", {})
    lookback = int(lookback_days if lookback_days is not None else cfg.get("default_lookback_days", 7))
    min_n = int(min_articles if min_articles is not None else cfg.get("min_articles_per_query", 10))
    max_lookback = int(max_lookback_days if max_lookback_days is not None else cfg.get("max_lookback_days", 90))

    end = pd.Timestamp.today().normalize().date()
    all_fallback: set[str] = set()
    while True:
        start = end - pd.Timedelta(days=lookback).to_pytimedelta()
        df, fb = load_articles(keyword_set, str(start), str(end), cache_db)
        all_fallback |= fb
        if len(df) >= min_n or lookback >= max_lookback:
            return df, lookback, all_fallback
        lookback = min(lookback * 2, max_lookback)
