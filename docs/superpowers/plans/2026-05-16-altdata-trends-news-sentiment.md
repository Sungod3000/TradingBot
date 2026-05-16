# Alternative-Data Signals (Trends + News + LLM Sentiment) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add three new modules that produce time-series signals from non-OHLCV sources (Google Trends, news articles, LLM-scored sentiment), each aligned to the existing OHLCV index.

**Architecture:** Three parallel top-level modules following the same three-layer shape (`fetch_*` → `load_*` → `*_signal`) as the existing `data_loader.py`. All caches live in the existing `data/cache.sqlite`. No subpackages, no shared base class — payloads are too different. UI gets a minimal placeholder Signals tab; full integration is future work.

**Tech Stack:** Python 3.12, pandas, pytrends (new), requests (existing, used for GDELT + Ollama HTTP), SQLite, Streamlit. Ollama runs locally on `http://localhost:11434`.

**Testing convention:** The project has no pytest setup; testing is done via runnable smoke scripts (see existing `smoke_test.py`). Each new module gets its own `smoke_<module>.py` that prints `OK` on success and raises on failure. The "failing test" step in TDD becomes "run the smoke script and watch it fail with ImportError / AttributeError / AssertionError".

**Spec:** [docs/superpowers/specs/2026-05-16-altdata-trends-news-sentiment-design.md](../specs/2026-05-16-altdata-trends-news-sentiment-design.md)

---

## File Structure

**Create:**
- `trends_loader.py` — pytrends adapter + cache + signal aggregator
- `news_loader.py` — GDELT 2.0 adapter + cache
- `sentiment.py` — Ollama-backed article scoring + cache + signal aggregator
- `smoke_trends.py` — runnable smoke test for trends_loader
- `smoke_news.py` — runnable smoke test for news_loader
- `smoke_sentiment.py` — runnable smoke test for sentiment

**Modify:**
- `config.json` — add `signals.*` section (keyword_sets, trends, news, sentiment configs)
- `database.py` — add three SQLite tables and helper functions
- `ui.py` — add minimal Signals tab/section
- `README.md` — note new pytrends dependency and Ollama prerequisite

---

## Task 1: Add `signals` section to config & install pytrends

**Files:**
- Modify: `config.json`
- Modify: `README.md` (install instructions only)

- [ ] **Step 1: Install pytrends**

Run:
```bash
pip install pytrends
```

Expected: pytrends installs alongside existing deps. No version pin needed for scaffolding.

- [ ] **Step 2: Add `signals` section to `config.json`**

Open `config.json` and add a new top-level `signals` key after the `backtest` section. The resulting file should look like:

```json
{
  "data": { ... existing ... },
  "indicators": { ... existing ... },
  "strategy": { ... existing ... },
  "backtest": { ... existing ... },
  "signals": {
    "keyword_sets": {
      "ai_hype":         ["artificial intelligence", "ChatGPT", "AI stocks"],
      "recession_fears": ["recession", "layoffs", "unemployment"]
    },
    "trends": {
      "geo": "",
      "rate_limit_sleep_sec": 1.0
    },
    "news": {
      "source": "gdelt",
      "max_results_per_query": 250
    },
    "sentiment": {
      "provider": "ollama",
      "ollama_url": "http://localhost:11434",
      "ollama_model": "llama3.2:3b",
      "batch_size": 8
    }
  }
}
```

Leave the other sections exactly as they were.

- [ ] **Step 3: Verify config loads**

Run:
```bash
python -c "import config; cfg = config.load(); print(sorted(cfg['signals'].keys()))"
```

Expected output:
```
['keyword_sets', 'news', 'sentiment', 'trends']
```

- [ ] **Step 4: Update README install line**

In `README.md`, find the line:
```
pip install streamlit plotly backtrader yfinance scikit-learn pandas numpy requests
```

Change it to:
```
pip install streamlit plotly backtrader yfinance scikit-learn pandas numpy requests pytrends
```

Also add a new short note below it:
```
Sentiment scoring requires Ollama running locally with a small model pulled, e.g.:
    ollama pull llama3.2:3b
```

- [ ] **Step 5: Commit**

```bash
git add config.json README.md
git commit -m "feat(signals): add signals config section + pytrends dep"
```

---

## Task 2: Add `trends_cache` table & helpers in `database.py`

**Files:**
- Modify: `database.py`

- [ ] **Step 1: Add the new schema constant**

In `database.py`, just below the existing `SCHEMA = """..."""` block (which defines the `ohlcv` table), add a new constant:

```python
TRENDS_SCHEMA = """
CREATE TABLE IF NOT EXISTS trends_cache (
    keyword     TEXT NOT NULL,
    geo         TEXT NOT NULL,
    date        TEXT NOT NULL,
    interest    INTEGER NOT NULL,
    fetched_at  TEXT NOT NULL,
    PRIMARY KEY (keyword, geo, date)
);
"""
```

- [ ] **Step 2: Apply the new schema on connect**

Find `_connect()`. Currently it executes only `SCHEMA`. Change it to also execute `TRENDS_SCHEMA`:

```python
def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    with closing(conn.cursor()) as cur:
        cur.execute(SCHEMA)
        cur.execute(TRENDS_SCHEMA)
    conn.commit()
    return conn
```

- [ ] **Step 3: Add `upsert_trends` and `read_trends` helpers**

At the bottom of `database.py`, append:

```python
def upsert_trends(
    db_path: Path,
    keyword: str,
    geo: str,
    series: pd.Series,
) -> None:
    """Upsert one keyword's interest series (index = dates, values = 0-100 int)."""
    if series.empty:
        return

    fetched_at = pd.Timestamp.utcnow().isoformat()
    rows = [
        (keyword, geo, idx.isoformat(), int(val), fetched_at)
        for idx, val in series.items()
        if pd.notna(val)
    ]

    with closing(_connect(db_path)) as conn, closing(conn.cursor()) as cur:
        cur.executemany(
            """
            INSERT INTO trends_cache (keyword, geo, date, interest, fetched_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(keyword, geo, date) DO UPDATE SET
                interest=excluded.interest, fetched_at=excluded.fetched_at
            """,
            rows,
        )
        conn.commit()


def read_trends(
    db_path: Path,
    keywords: list[str],
    geo: str,
    start: str,
    end: str,
) -> pd.DataFrame:
    """Return wide DataFrame indexed by Date, columns = keywords, values = interest 0-100."""
    if not db_path.exists() or not keywords:
        return pd.DataFrame()

    placeholders = ",".join("?" for _ in keywords)
    with closing(_connect(db_path)) as conn:
        long_df = pd.read_sql_query(
            f"""
            SELECT keyword, date, interest
            FROM trends_cache
            WHERE keyword IN ({placeholders}) AND geo = ? AND date >= ? AND date < ?
            ORDER BY date ASC
            """,
            conn,
            params=(*keywords, geo, start, end),
        )

    if long_df.empty:
        return pd.DataFrame()

    long_df["date"] = pd.to_datetime(long_df["date"])
    wide = long_df.pivot(index="date", columns="keyword", values="interest")
    wide.index.name = "Date"
    return wide
```

- [ ] **Step 4: Sanity-check the migration runs**

Run:
```bash
python -c "from pathlib import Path; from database import _connect; _connect(Path('data/cache.sqlite')); print('ok')"
```

Expected: prints `ok`. The new table is created idempotently in the existing cache file.

- [ ] **Step 5: Commit**

```bash
git add database.py
git commit -m "feat(signals): add trends_cache table + upsert/read helpers"
```

---

## Task 3: Build `trends_loader.py`

**Files:**
- Create: `trends_loader.py`
- Create: `smoke_trends.py`

- [ ] **Step 1: Write the failing smoke test**

Create `smoke_trends.py`:

```python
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
```

- [ ] **Step 2: Run smoke test to verify it fails**

Run:
```bash
python smoke_trends.py
```

Expected: `ModuleNotFoundError: No module named 'trends_loader'`.

- [ ] **Step 3: Implement `trends_loader.py`**

Create `trends_loader.py`:

```python
"""Google Trends signals via pytrends.

Three layers, mirroring data_loader.py:
- fetch_trends: raw pytrends call, no caching
- load_trends:  resolves keyword-set name, reads cache, fetches missing, upserts
- trends_signal: aggregates a keyword set into one Series aligned to OHLCV index
"""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
from pytrends.request import TrendReq

import config
from database import read_trends, upsert_trends


# pytrends caps payloads at 5 keywords per request
_PYTRENDS_BATCH_SIZE = 5


def _timeframe(start: str, end: str) -> str:
    """pytrends accepts 'YYYY-MM-DD YYYY-MM-DD' as a custom timeframe."""
    return f"{start} {end}"


def fetch_trends(
    keywords: list[str],
    start: str,
    end: str,
    geo: str = "",
    rate_limit_sleep_sec: float = 1.0,
) -> pd.DataFrame:
    """Fetch interest-over-time for one or more keywords.

    Returns a DataFrame indexed by Date with one column per keyword (interest 0-100).
    Batches calls to respect pytrends' 5-keyword-per-request limit.
    """
    if not keywords:
        return pd.DataFrame()

    pytrends = TrendReq(hl="en-US", tz=0)
    frames: list[pd.DataFrame] = []

    for i in range(0, len(keywords), _PYTRENDS_BATCH_SIZE):
        batch = keywords[i : i + _PYTRENDS_BATCH_SIZE]
        pytrends.build_payload(batch, timeframe=_timeframe(start, end), geo=geo)
        df = pytrends.interest_over_time()
        if df.empty:
            continue
        if "isPartial" in df.columns:
            df = df.drop(columns=["isPartial"])
        frames.append(df)
        if i + _PYTRENDS_BATCH_SIZE < len(keywords):
            time.sleep(rate_limit_sleep_sec)

    if not frames:
        return pd.DataFrame()

    out = pd.concat(frames, axis=1)
    out.index.name = "Date"
    return out


def load_trends(
    keyword_set: str,
    start: str,
    end: str,
    cache_db: Path,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Load a keyword set's trends with SQLite caching."""
    cfg = config.load()
    sets = cfg["signals"]["keyword_sets"]
    if keyword_set not in sets:
        raise KeyError(f"Unknown keyword set: {keyword_set!r}. Known: {list(sets)}")
    keywords = sets[keyword_set]
    geo = cfg["signals"]["trends"]["geo"]
    sleep = cfg["signals"]["trends"]["rate_limit_sleep_sec"]

    if not force_refresh:
        cached = read_trends(cache_db, keywords, geo, start, end)
        if not cached.empty and set(keywords).issubset(set(cached.columns)):
            return cached[keywords]

    fresh = fetch_trends(keywords, start, end, geo=geo, rate_limit_sleep_sec=sleep)
    if fresh.empty:
        raise RuntimeError(
            f"pytrends returned no data for {keyword_set!r} ({start}..{end}, geo={geo!r})"
        )

    for kw in fresh.columns:
        upsert_trends(cache_db, kw, geo, fresh[kw])

    return fresh[keywords] if set(keywords).issubset(fresh.columns) else fresh


def trends_signal(
    keyword_set: str,
    ohlcv_index: pd.DatetimeIndex,
    cache_db: Path,
    agg: str = "mean",
) -> pd.Series:
    """Composite trend signal aligned to an OHLCV DatetimeIndex.

    `agg` is one of: 'mean', 'sum', 'max'. Reindexes with forward-fill so the
    signal is defined on every OHLCV bar even if Trends returns weekly data.
    """
    start = ohlcv_index.min().strftime("%Y-%m-%d")
    end = (ohlcv_index.max() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    df = load_trends(keyword_set, start, end, cache_db)

    if agg == "mean":
        composite = df.mean(axis=1)
    elif agg == "sum":
        composite = df.sum(axis=1)
    elif agg == "max":
        composite = df.max(axis=1)
    else:
        raise ValueError(f"Unsupported agg: {agg!r}")

    composite.name = f"trends_{keyword_set}_{agg}"
    return composite.reindex(ohlcv_index, method="ffill")
```

- [ ] **Step 4: Run smoke test to verify it passes**

Run:
```bash
python smoke_trends.py
```

Expected: prints `[1] ...`, `[2] ...`, `[3] ...`, then `OK`. Exit code 0.

If pytrends 429s (Google rate-limiting), wait 5–10 minutes and retry. If it consistently fails, pytrends has likely broken against a Google change — log this as a known fragility, not a code bug.

- [ ] **Step 5: Commit**

```bash
git add trends_loader.py smoke_trends.py
git commit -m "feat(signals): add trends_loader (pytrends adapter + signal)"
```

---

## Task 4: Add `news_cache` table & helpers in `database.py`

**Files:**
- Modify: `database.py`

- [ ] **Step 1: Add the news schema constant**

In `database.py`, just below the `TRENDS_SCHEMA` constant, add:

```python
NEWS_SCHEMA = """
CREATE TABLE IF NOT EXISTS news_cache (
    query_hash    TEXT NOT NULL,
    query         TEXT NOT NULL,
    article_url   TEXT NOT NULL,
    published_at  TEXT NOT NULL,
    title         TEXT NOT NULL,
    domain        TEXT,
    snippet       TEXT,
    fetched_at    TEXT NOT NULL,
    PRIMARY KEY (query_hash, article_url)
);
"""
```

- [ ] **Step 2: Apply the new schema on connect**

Update `_connect()` to also execute `NEWS_SCHEMA`:

```python
def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    with closing(conn.cursor()) as cur:
        cur.execute(SCHEMA)
        cur.execute(TRENDS_SCHEMA)
        cur.execute(NEWS_SCHEMA)
    conn.commit()
    return conn
```

- [ ] **Step 3: Add `upsert_articles` and `read_articles` helpers**

Append to `database.py`:

```python
def upsert_articles(
    db_path: Path,
    query_hash: str,
    query: str,
    articles: pd.DataFrame,
) -> None:
    """Upsert articles for a (query_hash) keyed query.

    `articles` must have columns: published_at, title, url, domain, snippet.
    """
    if articles.empty:
        return

    fetched_at = pd.Timestamp.utcnow().isoformat()
    rows = [
        (
            query_hash,
            query,
            row["url"],
            pd.Timestamp(row["published_at"]).isoformat(),
            row["title"] or "",
            row.get("domain") or "",
            row.get("snippet") or "",
            fetched_at,
        )
        for _, row in articles.iterrows()
        if row.get("url")
    ]

    with closing(_connect(db_path)) as conn, closing(conn.cursor()) as cur:
        cur.executemany(
            """
            INSERT INTO news_cache (query_hash, query, article_url, published_at,
                                    title, domain, snippet, fetched_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(query_hash, article_url) DO UPDATE SET
                published_at=excluded.published_at,
                title=excluded.title, domain=excluded.domain, snippet=excluded.snippet,
                fetched_at=excluded.fetched_at
            """,
            rows,
        )
        conn.commit()


def read_articles(
    db_path: Path,
    query_hash: str,
) -> pd.DataFrame:
    """Return all articles cached under this query_hash."""
    if not db_path.exists():
        return pd.DataFrame()

    with closing(_connect(db_path)) as conn:
        df = pd.read_sql_query(
            """
            SELECT query, article_url AS url, published_at, title, domain, snippet
            FROM news_cache WHERE query_hash = ?
            ORDER BY published_at ASC
            """,
            conn,
            params=(query_hash,),
        )

    if df.empty:
        return df
    df["published_at"] = pd.to_datetime(df["published_at"])
    return df
```

- [ ] **Step 4: Verify schema applies**

Run:
```bash
python -c "from pathlib import Path; from database import _connect; _connect(Path('data/cache.sqlite')); print('ok')"
```

Expected: prints `ok`.

- [ ] **Step 5: Commit**

```bash
git add database.py
git commit -m "feat(signals): add news_cache table + upsert/read helpers"
```

---

## Task 5: Build `news_loader.py`

**Files:**
- Create: `news_loader.py`
- Create: `smoke_news.py`

- [ ] **Step 1: Write the failing smoke test**

Create `smoke_news.py`:

```python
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
```

- [ ] **Step 2: Run smoke test to verify it fails**

Run:
```bash
python smoke_news.py
```

Expected: `ModuleNotFoundError: No module named 'news_loader'`.

- [ ] **Step 3: Implement `news_loader.py`**

Create `news_loader.py`:

```python
"""News article retrieval via GDELT 2.0 DOC API.

GDELT 2.0 DOC API is free, no key required. We use ArtList mode and request JSON.
Each row in the returned DataFrame represents one article (title + url + metadata).
Snippet text is not provided by GDELT's basic ArtList response — that column is
left as empty string for now; richer text would require scraping article URLs.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd
import requests

import config
from database import read_articles, upsert_articles


GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"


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
        params = {
            "query": kw,
            "mode": "ArtList",
            "format": "json",
            "startdatetime": _to_gdelt_datetime(start),
            "enddatetime": _to_gdelt_datetime(end, end_of_day=True),
            "maxrecords": max_results,
        }
        resp = requests.get(GDELT_URL, params=params, timeout=30)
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
```

- [ ] **Step 4: Run smoke test to verify it passes**

Run:
```bash
python smoke_news.py
```

Expected: prints `[1] ...`, `[2] ...`, then `OK`. Exit code 0.

If GDELT returns zero articles for "ChatGPT" over the last 3 days (extremely unlikely), broaden the query in the smoke test to `["AI"]`. Don't broaden it in `news_loader.py` itself.

- [ ] **Step 5: Commit**

```bash
git add news_loader.py smoke_news.py
git commit -m "feat(signals): add news_loader (GDELT 2.0 adapter + cache)"
```

---

## Task 6: Add `sentiment_cache` table & helpers in `database.py`

**Files:**
- Modify: `database.py`

- [ ] **Step 1: Add the sentiment schema constant**

In `database.py`, just below `NEWS_SCHEMA`, add:

```python
SENTIMENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS sentiment_cache (
    article_url  TEXT NOT NULL,
    model        TEXT NOT NULL,
    score        REAL NOT NULL,
    label        TEXT NOT NULL,
    reasoning    TEXT,
    scored_at    TEXT NOT NULL,
    PRIMARY KEY (article_url, model)
);
"""
```

- [ ] **Step 2: Apply the new schema on connect**

Update `_connect()` to execute `SENTIMENT_SCHEMA`:

```python
def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    with closing(conn.cursor()) as cur:
        cur.execute(SCHEMA)
        cur.execute(TRENDS_SCHEMA)
        cur.execute(NEWS_SCHEMA)
        cur.execute(SENTIMENT_SCHEMA)
    conn.commit()
    return conn
```

- [ ] **Step 3: Add `upsert_sentiment` and `read_sentiment` helpers**

Append to `database.py`:

```python
def upsert_sentiment(
    db_path: Path,
    article_url: str,
    model: str,
    score: float,
    label: str,
    reasoning: str,
) -> None:
    with closing(_connect(db_path)) as conn, closing(conn.cursor()) as cur:
        cur.execute(
            """
            INSERT INTO sentiment_cache (article_url, model, score, label, reasoning, scored_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(article_url, model) DO UPDATE SET
                score=excluded.score, label=excluded.label, reasoning=excluded.reasoning,
                scored_at=excluded.scored_at
            """,
            (
                article_url,
                model,
                float(score),
                label,
                reasoning or "",
                pd.Timestamp.utcnow().isoformat(),
            ),
        )
        conn.commit()


def read_sentiment(
    db_path: Path,
    urls: list[str],
    model: str,
) -> pd.DataFrame:
    """Return sentiment rows for the given URLs under one model."""
    if not db_path.exists() or not urls:
        return pd.DataFrame(columns=["url", "score", "label", "reasoning"])

    placeholders = ",".join("?" for _ in urls)
    with closing(_connect(db_path)) as conn:
        df = pd.read_sql_query(
            f"""
            SELECT article_url AS url, score, label, reasoning
            FROM sentiment_cache
            WHERE article_url IN ({placeholders}) AND model = ?
            """,
            conn,
            params=(*urls, model),
        )
    return df
```

- [ ] **Step 4: Verify schema applies**

Run:
```bash
python -c "from pathlib import Path; from database import _connect; _connect(Path('data/cache.sqlite')); print('ok')"
```

Expected: prints `ok`.

- [ ] **Step 5: Commit**

```bash
git add database.py
git commit -m "feat(signals): add sentiment_cache table + upsert/read helpers"
```

---

## Task 7: Build `sentiment.py`

**Files:**
- Create: `sentiment.py`
- Create: `smoke_sentiment.py`

- [ ] **Step 1: Write the failing smoke test**

Create `smoke_sentiment.py`:

```python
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
```

- [ ] **Step 2: Run smoke test to verify it fails**

Run:
```bash
python smoke_sentiment.py
```

Expected: `ModuleNotFoundError: No module named 'sentiment'`.

- [ ] **Step 3: Implement `sentiment.py`**

Create `sentiment.py`:

```python
"""LLM-based sentiment scoring for news articles via local Ollama.

score_articles takes a DataFrame of articles, returns the same DataFrame with
added (score, label, reasoning) columns. Results are cached by (url, model).
sentiment_signal aggregates scored articles into a daily signal aligned to OHLCV.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import requests

from database import read_sentiment, upsert_sentiment


_PROMPT_TEMPLATE = (
    "You are a financial-news sentiment analyst. Read the headline below and decide "
    "whether it is negative, neutral, or positive for the markets/companies it concerns.\n\n"
    "Respond with a JSON object only, no prose around it, with these exact keys:\n"
    "  score:     float between -1.0 (very negative) and 1.0 (very positive)\n"
    "  label:     one of \"negative\", \"neutral\", \"positive\"\n"
    "  reasoning: a single short sentence explaining the score\n\n"
    "Headline: {title}\n"
)


def _score_one(title: str, model: str, ollama_url: str) -> dict:
    """Send one article title to Ollama, parse the JSON response.

    Returns dict with score/label/reasoning. On parse failure, returns a
    neutral fallback so the caller can still cache and skip.
    """
    body = {
        "model": model,
        "prompt": _PROMPT_TEMPLATE.format(title=title),
        "stream": False,
        "format": "json",
    }
    try:
        resp = requests.post(f"{ollama_url}/api/generate", json=body, timeout=60)
        resp.raise_for_status()
        raw = resp.json().get("response", "")
        parsed = json.loads(raw)
        score = float(parsed.get("score", 0.0))
        score = max(-1.0, min(1.0, score))
        label = parsed.get("label", "neutral")
        if label not in {"negative", "neutral", "positive"}:
            label = "neutral"
        reasoning = str(parsed.get("reasoning", ""))[:500]
        return {"score": score, "label": label, "reasoning": reasoning}
    except (requests.RequestException, ValueError, KeyError) as exc:
        return {
            "score": 0.0,
            "label": "neutral",
            "reasoning": f"parse_error: {type(exc).__name__}: {exc}",
        }


def score_articles(
    articles: pd.DataFrame,
    model: str,
    ollama_url: str,
    cache_db: Path,
    batch_size: int = 8,  # reserved for future parallelism; Ollama is single-threaded by default
) -> pd.DataFrame:
    """Annotate articles with sentiment columns, using cache to avoid re-scoring."""
    if articles.empty:
        out = articles.copy()
        for col in ["score", "label", "reasoning"]:
            out[col] = pd.Series(dtype="object")
        return out

    urls = articles["url"].astype(str).tolist()
    cached = read_sentiment(cache_db, urls, model)
    cached_by_url = (
        cached.set_index("url")[["score", "label", "reasoning"]].to_dict("index")
        if not cached.empty
        else {}
    )

    scores: list[float] = []
    labels: list[str] = []
    reasonings: list[str] = []

    for _, row in articles.iterrows():
        url = str(row["url"])
        if url in cached_by_url:
            r = cached_by_url[url]
            scores.append(float(r["score"]))
            labels.append(str(r["label"]))
            reasonings.append(str(r["reasoning"] or ""))
            continue

        result = _score_one(str(row["title"]), model=model, ollama_url=ollama_url)
        upsert_sentiment(
            cache_db,
            article_url=url,
            model=model,
            score=result["score"],
            label=result["label"],
            reasoning=result["reasoning"],
        )
        scores.append(result["score"])
        labels.append(result["label"])
        reasonings.append(result["reasoning"])

    out = articles.copy()
    out["score"] = scores
    out["label"] = labels
    out["reasoning"] = reasonings
    return out


def sentiment_signal(
    scored_articles: pd.DataFrame,
    ohlcv_index: pd.DatetimeIndex,
    agg: str = "mean",
) -> pd.Series:
    """Aggregate scored articles by day and reindex to the OHLCV index.

    `agg` is one of: 'mean', 'sum', 'max'. NaN where no articles for a date,
    forward-filled to keep the signal defined on every bar.
    """
    if scored_articles.empty or "score" not in scored_articles.columns:
        return pd.Series(index=ohlcv_index, dtype=float, name=f"sentiment_{agg}")

    df = scored_articles.copy()
    df["date"] = pd.to_datetime(df["published_at"]).dt.normalize()
    grouped = df.groupby("date")["score"]
    if agg == "mean":
        daily = grouped.mean()
    elif agg == "sum":
        daily = grouped.sum()
    elif agg == "max":
        daily = grouped.max()
    else:
        raise ValueError(f"Unsupported agg: {agg!r}")

    daily.name = f"sentiment_{agg}"
    return daily.reindex(ohlcv_index, method="ffill")
```

- [ ] **Step 4: Run smoke test to verify it passes**

Make sure Ollama is running first:
```bash
ollama serve
```
(in another terminal)
```bash
ollama pull llama3.2:3b
```

Then run:
```bash
python smoke_sentiment.py
```

Expected: `[1] score_articles(...)` shows three rows with scores. `[2] sentiment_signal(...)` shows a non-empty signal. Final line `OK`.

If Ollama is not running, the smoke test self-skips with a clear message — that is a pass for this task.

- [ ] **Step 5: Commit**

```bash
git add sentiment.py smoke_sentiment.py
git commit -m "feat(signals): add LLM sentiment scoring via Ollama + cache + signal"
```

---

## Task 8: Add minimal Signals tab to `ui.py`

**Files:**
- Modify: `ui.py`

This task wires the three new modules into the Streamlit app so the user can click through them. Intentionally minimal — full integration into charts and strategies is future work.

- [ ] **Step 1: Add new imports at the top of `ui.py`**

Find the import block (currently lines 14–18). Add three new lines:

```python
import backtest
import chart
import config
import data_loader
import indicators
import news_loader
import sentiment
import trends_loader
```

- [ ] **Step 2: Initialize signal state**

In `_init_state()`, at the end of the function (right after `ss.setdefault("status", "Ready.")`), add:

```python
    ss.setdefault("signal_keyword_set", None)
    ss.setdefault("trends_df", None)
    ss.setdefault("news_df", None)
    ss.setdefault("sentiment_df", None)
```

- [ ] **Step 3: Add a `_signals_panel` function**

At the bottom of `ui.py`, just above the `render()` function, insert:

```python
def _signals_panel(cfg: dict) -> None:
    ss = st.session_state
    st.markdown("---")
    st.markdown("### Signals (Trends / News / Sentiment) ⓘ")
    st.caption(
        "Alternative-data signals. Pick a keyword set and click the buttons to load. "
        "Full integration with charts and strategies is upcoming."
    )

    sets = list(cfg["signals"]["keyword_sets"].keys())
    if not sets:
        st.info("Define keyword sets in `config.json` under `signals.keyword_sets`.")
        return

    default_idx = 0 if ss.signal_keyword_set not in sets else sets.index(ss.signal_keyword_set)
    ss.signal_keyword_set = st.selectbox(
        "Keyword set",
        options=sets,
        index=default_idx,
        help="Named groups of keywords defined in config.json -> signals.keyword_sets.",
    )

    col1, col2, col3 = st.columns(3)
    cache_db = Path(cfg["data"]["cache_db_path"])

    if col1.button("Load Trends", use_container_width=True):
        _run_with_progress(
            label=f"Fetching Google Trends for '{ss.signal_keyword_set}'...",
            fn=lambda: trends_loader.load_trends(
                ss.signal_keyword_set,
                str(ss.start), str(ss.end),
                cache_db,
            ),
            target_attr="trends_df",
        )

    if col2.button("Load News", use_container_width=True):
        _run_with_progress(
            label=f"Fetching GDELT news for '{ss.signal_keyword_set}'...",
            fn=lambda: news_loader.load_articles(
                ss.signal_keyword_set,
                str(ss.start), str(ss.end),
                cache_db,
            ),
            target_attr="news_df",
        )

    if col3.button("Score Sentiment", use_container_width=True):
        if ss.news_df is None or ss.news_df.empty:
            st.warning("Load News first.")
        else:
            scfg = cfg["signals"]["sentiment"]
            _run_with_progress(
                label=f"Scoring sentiment with {scfg['ollama_model']}...",
                fn=lambda: sentiment.score_articles(
                    ss.news_df,
                    model=scfg["ollama_model"],
                    ollama_url=scfg["ollama_url"],
                    cache_db=cache_db,
                    batch_size=scfg["batch_size"],
                ),
                target_attr="sentiment_df",
            )

    if ss.trends_df is not None and not ss.trends_df.empty:
        with st.expander("Trends", expanded=True):
            st.line_chart(ss.trends_df)

    if ss.news_df is not None and not ss.news_df.empty:
        with st.expander(f"News articles ({len(ss.news_df)})", expanded=False):
            st.dataframe(
                ss.news_df[["published_at", "query", "title", "domain", "url"]],
                use_container_width=True, hide_index=True,
            )

    if ss.sentiment_df is not None and not ss.sentiment_df.empty:
        with st.expander(f"Sentiment ({len(ss.sentiment_df)} scored)", expanded=True):
            st.dataframe(
                ss.sentiment_df[["published_at", "title", "score", "label", "reasoning"]],
                use_container_width=True, hide_index=True,
            )


def _run_with_progress(label: str, fn, target_attr: str) -> None:
    """Shared progress-bar wrapper for the signals panel."""
    ss = st.session_state
    status = st.empty()
    progress = st.progress(0, text=label)
    try:
        status.info(label)
        progress.progress(30, text=label)
        result = fn()
        progress.progress(100, text="Done.")
        setattr(ss, target_attr, result)
        rows = len(result) if hasattr(result, "__len__") else "?"
        ss.status = f"{label} done ({rows} rows)."
        status.success(ss.status)
    except Exception as e:
        ss.status = f"{label} failed: {e}"
        status.error(ss.status)
    finally:
        progress.empty()
```

- [ ] **Step 4: Call `_signals_panel` from `render`**

`_main_panel` returns early when no OHLCV is loaded, so we cannot hang the signals UI off the bottom of it — Signals should be reachable before the user has even picked a ticker.

Find the existing `render()` function at the bottom of `ui.py`:

```python
def render() -> None:
    cfg = config.load()
    _init_state(cfg)
    _sidebar(cfg)
    _main_panel(cfg)
```

Change it to:

```python
def render() -> None:
    cfg = config.load()
    _init_state(cfg)
    _sidebar(cfg)
    _main_panel(cfg)
    _signals_panel(cfg)
```

- [ ] **Step 5: Run the app and click through**

Run:
```bash
streamlit run app.py
```

In the browser:
1. Sidebar: pick any ticker (e.g. SPY) with a short range, click **Load data**.
2. Scroll to the bottom — you should see a "Signals" section.
3. Pick `ai_hype` from the dropdown.
4. Click **Load Trends** → after a few seconds a line chart of the three AI keywords appears.
5. Click **Load News** → a table of recent articles appears.
6. (If Ollama is running) Click **Score Sentiment** → the articles get score / label / reasoning columns.

Expected: no exceptions in the Streamlit terminal; each button populates its own panel. Status messages appear at the top.

If a button fails, the error surfaces inline in red — fix the underlying module (don't paper over it in the UI).

- [ ] **Step 6: Commit**

```bash
git add ui.py
git commit -m "feat(signals): wire trends/news/sentiment into UI as a Signals panel"
```

---

## Task 9: Smoke-test the whole pipeline & update PROJECT.md

**Files:**
- Modify: `PROJECT.md`
- (Run-only) `smoke_trends.py`, `smoke_news.py`, `smoke_sentiment.py`, `smoke_test.py`

- [ ] **Step 1: Run all four smoke scripts in sequence**

Run:
```bash
python smoke_test.py
python smoke_trends.py
python smoke_news.py
python smoke_sentiment.py
```

Expected: each ends with `OK` (or `SKIP` for sentiment if Ollama isn't running). No tracebacks.

- [ ] **Step 2: Add a short note to PROJECT.md**

Open `PROJECT.md`, find the `# Future Expansion Possibilities` section. Just below the existing bullets but above `But these are NOT phase 1 goals.`, add:

```markdown
- Alternative-data signals: Google Trends (pytrends), news articles (GDELT 2.0),
  LLM-based news sentiment (local Ollama). See
  `docs/superpowers/specs/2026-05-16-altdata-trends-news-sentiment-design.md`.
```

- [ ] **Step 3: Commit**

```bash
git add PROJECT.md
git commit -m "docs: note alt-data signals in future expansion section"
```

---

## Done. What you should now be able to do:

1. Define a named keyword set in `config.json`.
2. Run `python smoke_trends.py` / `smoke_news.py` / `smoke_sentiment.py` and watch each print `OK`.
3. In the Streamlit UI, pick a keyword set, click three buttons, see Trends as a chart, News as a table, and Sentiment as a scored table.
4. Re-run any of the above and notice the cache hits — no network or LLM calls for already-fetched/scored items.

## What is explicitly *not* done (deferred):

- Wiring these signals into `strategy.py` or `chart.py` overlays.
- Multiple providers per signal (pytrends/GDELT/Ollama are the only adapters).
- A stock screener mode — separate brainstorm/spec in a follow-up session.
- Prompt tuning for sentiment quality (the baseline prompt works but is not optimized).
