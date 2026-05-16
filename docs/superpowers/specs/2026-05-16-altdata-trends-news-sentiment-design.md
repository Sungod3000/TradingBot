# Alternative-Data Signals: Google Trends, News, and LLM Sentiment

**Status:** Design / baseline scaffolding
**Date:** 2026-05-16
**Scope:** Add three new modules that produce time-series signals from non-OHLCV data sources, aligned to the existing OHLCV index so they can later feed strategies, charts, and (eventually) a screener.

---

## 1. Goals & non-goals

### Goals

- Add a Google Trends signal driven by named keyword sets.
- Add a news article pipeline that pulls topic-relevant articles and scores them with a local LLM.
- Expose each as a `pd.Series` aligned to the OHLCV `DatetimeIndex`, so downstream code can treat them like any other indicator.
- Cache aggressively so repeated runs don't hammer external services or re-spend LLM compute.
- Match the existing project shape: flat top-level modules, < 500 LOC each, pluggable providers behind a stable function signature.

### Non-goals (this spec)

- A stock screener / cross-sectional ranker. Tracked as a separate follow-up spec.
- Wiring these signals into a strategy or backtest. The signal series exist; consumption is future work.
- Multiple providers per signal type. We scaffold one provider each (pytrends, GDELT, Ollama) behind interfaces that can be swapped later.
- A polished Streamlit UI for the new signals. We add only a minimal placeholder so the modules are reachable from the running app.

---

## 2. Architecture overview

Three new top-level modules, plus small edits to existing files. No new subfolders, no shared base class.

```
TradingBot/
  trends_loader.py   NEW
  news_loader.py     NEW
  sentiment.py       NEW
  database.py        EDIT  (three new tables)
  config.py          EDIT  (load new signals.* section)
  config.json        EDIT  (signals.keyword_sets + provider configs)
  ui.py              EDIT  (placeholder Signals tab)
  smoke_test.py      EDIT  (smoke-test one path through each new module)
```

Each new module follows the same three-layer shape:

| Layer | Function | Responsibility |
|---|---|---|
| Raw fetch | `fetch_*` | Talk to the external service, return a DataFrame. No caching. |
| Cached load | `load_*` | Resolve keyword-set name to keyword list, read cache, fetch only the missing window, upsert. |
| Aligned signal | `*_signal` | Reduce/aggregate to one `pd.Series` reindexed to a caller-supplied OHLCV `DatetimeIndex`. |

This shape mirrors `data_loader.py`'s existing `fetch_yfinance` / `load_ohlcv` split, so the mental model is consistent across the codebase.

**Why no shared `altdata/` subpackage:** the three modules share a *pattern* but not a *payload*. Trends produces numeric time series; news produces text rows; sentiment annotates text rows. A base class would save zero lines of real logic and add an abstraction layer `PROJECT.md` explicitly warns against.

**Why `sentiment.py` is separate from `news_loader.py`:** scoring is independent of fetching. Re-scoring with a different Ollama model must not re-fetch articles; re-fetching articles must not invalidate prior scores. The caches have different invalidation rules, so the modules stay separate.

---

## 3. Configuration

### `config.json` additions

```json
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
```

**Design rationale:**

- `keyword_sets` is shared between Trends and News so the same named topic can be correlated across both sources ("search interest in AI" vs. "news sentiment about AI").
- Two seed sets ship by default so `smoke_test.py` has something concrete to exercise.
- `geo=""` means worldwide for pytrends; the field is exposed so users can scope by region later without code changes.
- `rate_limit_sleep_sec` is a deliberate throttle between pytrends calls because pytrends hits Google's unofficial endpoint and 429s are common.
- LLM defaults to `llama3.2:3b` because it runs comfortably on CPU on a typical Windows 11 desktop. Users with a GPU can swap to a larger model via config.

### `config.py` change

Extend the existing loader so `config["signals"]` is exposed alongside `config["data"]`, `config["indicators"]`, etc. No structural change.

---

## 4. SQLite schema additions

All three caches live in the existing `data/cache.sqlite` (one cache file is simpler to inspect, back up, and delete). Added in `database.py` next to the existing OHLCV table.

### `trends_cache`

| Column | Type | Notes |
|---|---|---|
| `keyword` | TEXT | PK part 1 |
| `date` | DATE | PK part 2 |
| `interest` | INTEGER | 0–100 Google Trends scale |
| `geo` | TEXT | Empty string = worldwide |
| `fetched_at` | TIMESTAMP | For staleness checks later |

PK: `(keyword, geo, date)`. Keyed by **individual keyword**, not by keyword set — so editing a set's membership only invalidates cache for genuinely-new keywords. Geo is part of the key because the same keyword has different interest scores by region.

### `news_cache`

| Column | Type | Notes |
|---|---|---|
| `query_hash` | TEXT | sha1 of normalized `(query, start, end)` |
| `query` | TEXT | Human-readable original query |
| `article_url` | TEXT | Deduplicated within a query |
| `published_at` | TIMESTAMP | From GDELT |
| `title` | TEXT | |
| `domain` | TEXT | GDELT-provided domain |
| `snippet` | TEXT | Short excerpt if available |
| `fetched_at` | TIMESTAMP | |

PK: `(query_hash, article_url)`. The same article URL can legitimately appear under multiple keyword queries, so the URL alone is not unique.

### `sentiment_cache`

| Column | Type | Notes |
|---|---|---|
| `article_url` | TEXT | PK part 1 |
| `model` | TEXT | PK part 2 — e.g., `"llama3.2:3b"` |
| `score` | REAL | -1.0 (very negative) to 1.0 (very positive) |
| `label` | TEXT | `"negative" \| "neutral" \| "positive"` |
| `reasoning` | TEXT | LLM's one-sentence rationale, for transparency |
| `scored_at` | TIMESTAMP | |

PK: `(article_url, model)`. Switching Ollama models yields fresh scores without nuking the old ones — useful for A/B comparing models.

---

## 5. Module specifications

### 5.1 `trends_loader.py`

```python
def fetch_trends(keywords: list[str], start: str, end: str, geo: str = "") -> pd.DataFrame:
    """Raw pytrends call. Returns DataFrame indexed by Date, columns = each keyword (0-100)."""

def load_trends(keyword_set: str, start: str, end: str, cache_db: Path,
                force_refresh: bool = False) -> pd.DataFrame:
    """Resolve set name -> keyword list via config, read cache, fetch missing, upsert."""

def trends_signal(keyword_set: str, ohlcv_index: pd.DatetimeIndex, cache_db: Path,
                  agg: str = "mean") -> pd.Series:
    """Composite series (mean/sum/max across member keywords) reindexed to OHLCV with ffill."""
```

**Notes:**
- pytrends is unofficial; expect intermittent failures. `fetch_trends` raises on hard failures; `load_trends` should surface those clearly rather than silently returning empty data.
- pytrends has a 5-keyword-per-request limit; if a keyword set has more than 5, batch the requests with `rate_limit_sleep_sec` between batches.

### 5.2 `news_loader.py`

```python
def fetch_articles(keywords: list[str], start: str, end: str,
                   max_results: int = 250) -> pd.DataFrame:
    """GDELT 2.0 DOC API. Returns one row per article:
    [published_at, title, url, domain, snippet, query]."""

def load_articles(keyword_set: str, start: str, end: str, cache_db: Path,
                  force_refresh: bool = False) -> pd.DataFrame:
    """Resolve set name -> keyword list, query each keyword, dedupe by URL within a query,
    cache, return combined DataFrame."""
```

**Notes:**
- GDELT 2.0 DOC API needs no key. Query format: `mode=ArtList&query=<keywords>&startdatetime=...&enddatetime=...&maxrecords=...&format=json`.
- "Articles about a topic" maps to one GDELT query per keyword, then union the results. Caller-visible DataFrame is the union; `query` column preserves which keyword pulled each row.
- No full article text from GDELT — only metadata + snippet. Good enough for LLM sentiment on title+snippet, which is what most retail sentiment work uses anyway.

### 5.3 `sentiment.py`

```python
def score_articles(articles: pd.DataFrame, model: str, ollama_url: str,
                   cache_db: Path, batch_size: int = 8) -> pd.DataFrame:
    """Add columns [score, label, reasoning]. Only un-cached rows hit Ollama.
    Score is -1..1, label is one of negative|neutral|positive."""

def sentiment_signal(scored_articles: pd.DataFrame, ohlcv_index: pd.DatetimeIndex,
                     agg: str = "mean") -> pd.Series:
    """Daily aggregate (default mean) of article scores, reindexed to OHLCV with ffill."""
```

**Notes:**
- Ollama HTTP API: `POST {ollama_url}/api/generate` with a JSON body. We use a structured prompt asking for `{"score": float, "label": str, "reasoning": str}` and parse the response.
- `batch_size` controls in-flight requests — Ollama is single-threaded by default, so `batch_size` mostly affects retry/queue logic, not parallelism.
- Articles failing to parse get `score=0.0, label="neutral", reasoning="parse_error: <detail>"` and are still cached, to avoid re-burning compute on a known-broken article.

---

## 6. Smoke test additions

Extend `smoke_test.py` with one tiny path per new module so wiring is verified end-to-end without abusing rate limits:

1. `load_trends("ai_hype", start=<30 days ago>, end=<today>, cache_db)` — assert non-empty DataFrame with expected columns.
2. `load_articles("ai_hype", start=<7 days ago>, end=<today>, cache_db)` with `max_results=20` — assert non-empty.
3. `score_articles(articles.head(3), model, ollama_url, cache_db)` — assert score columns present, values in `[-1, 1]`.

Tests run only when explicitly invoked (existing smoke-test pattern). The Ollama step is gated by a connectivity check; if Ollama isn't reachable it skips with a clear message rather than failing.

---

## 7. UI scaffolding (minimal)

Add a "Signals" tab/section to `ui.py` containing:

- A keyword-set picker (dropdown of `signals.keyword_sets` keys).
- Three buttons: "Load Trends", "Load News", "Score Sentiment".
- A status line and progress bar (per project UI standards).
- Each button calls the corresponding loader and renders a tiny preview (line chart for trends, table for news/sentiment).

Deliberately minimal — the user said "we'll formulate everything out later." The point is a clickable entry to the new modules so they're not dead code while the strategy/backtest integration is still being designed.

---

## 8. Open questions deferred to plan / future specs

- Strategy integration: how do signals get composed with TA indicators in `strategy.py`? Out of scope for this spec.
- Screener: cross-sectional filtering across many tickers. Separate brainstorm + spec.
- Provider swap mechanics: when we add a second Trends or News provider, do we use a `provider` config field like `data_loader` does, or pick a different pattern? Deferred until we actually need a second provider.
- Sentiment prompt tuning: the initial prompt is a starting point; iterating prompt quality is a follow-up task once we have real article data flowing.

---

## 9. Success criteria for the baseline implementation

- All three modules exist and import cleanly.
- `config.json` and `config.py` expose the new `signals.*` section.
- New SQLite tables are created on first run and populated by `load_*` calls.
- Smoke test passes end-to-end with Ollama running locally.
- A Streamlit user can pick a keyword set, click each button, and see real data come back.
- No file exceeds 500 LOC. Existing files remain unchanged in shape; edits are additive only.
