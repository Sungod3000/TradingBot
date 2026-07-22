"""SQLite cache layer.

Stores five kinds of data in one cache file:
- `ohlcv`: price bars keyed by (provider, ticker, interval, ts)
- `trends_cache`: Google Trends interest by (keyword, geo, date)
- `news_cache`: GDELT articles keyed by (query_hash, article_url)
- `sentiment_cache`: LLM scores keyed by (article_url, model)
- `fundamentals_cache`: yfinance fundamentals snapshot per ticker

Repeated requests for the same window read from disk instead of hitting the
external service.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS ohlcv (
    provider TEXT NOT NULL,
    ticker   TEXT NOT NULL,
    interval TEXT NOT NULL,
    ts       TEXT NOT NULL,
    open     REAL NOT NULL,
    high     REAL NOT NULL,
    low      REAL NOT NULL,
    close    REAL NOT NULL,
    volume   REAL NOT NULL,
    PRIMARY KEY (provider, ticker, interval, ts)
);
"""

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

FUNDAMENTALS_SCHEMA = """
CREATE TABLE IF NOT EXISTS fundamentals_cache (
    ticker      TEXT PRIMARY KEY,
    fetched_at  TEXT NOT NULL,
    data_json   TEXT NOT NULL
);
"""

FORECAST_BACKTEST_SCHEMA = """
CREATE TABLE IF NOT EXISTS forecast_backtest_results (
    run_key       TEXT PRIMARY KEY,
    ticker        TEXT NOT NULL,
    interval      TEXT NOT NULL,
    data_start    TEXT NOT NULL,
    data_end      TEXT NOT NULL,
    model         TEXT NOT NULL,
    horizons      TEXT NOT NULL,
    step          INTEGER NOT NULL,
    train_window  INTEGER NOT NULL,
    bootstrap_n   INTEGER NOT NULL,
    created_at    TEXT NOT NULL,
    payload       BLOB NOT NULL
);
"""


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    with closing(conn.cursor()) as cur:
        cur.execute(SCHEMA)
        cur.execute(TRENDS_SCHEMA)
        cur.execute(NEWS_SCHEMA)
        cur.execute(SENTIMENT_SCHEMA)
        cur.execute(FUNDAMENTALS_SCHEMA)
        cur.execute(FORECAST_BACKTEST_SCHEMA)
    conn.commit()
    return conn


def upsert_bars(
    db_path: Path,
    provider: str,
    ticker: str,
    interval: str,
    bars: pd.DataFrame,
) -> None:
    if bars.empty:
        return

    rows = [
        (
            provider,
            ticker,
            interval,
            ts.isoformat(),
            float(row.Open),
            float(row.High),
            float(row.Low),
            float(row.Close),
            float(row.Volume),
        )
        for ts, row in bars.iterrows()
    ]

    with closing(_connect(db_path)) as conn, closing(conn.cursor()) as cur:
        cur.executemany(
            """
            INSERT INTO ohlcv (provider, ticker, interval, ts, open, high, low, close, volume)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(provider, ticker, interval, ts) DO UPDATE SET
                open=excluded.open, high=excluded.high, low=excluded.low,
                close=excluded.close, volume=excluded.volume
            """,
            rows,
        )
        conn.commit()


def read_bars(
    db_path: Path,
    provider: str,
    ticker: str,
    interval: str,
    start: str,
    end: str,
) -> pd.DataFrame:
    if not db_path.exists():
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])

    with closing(_connect(db_path)) as conn:
        df = pd.read_sql_query(
            """
            SELECT ts, open as Open, high as High, low as Low, close as Close, volume as Volume
            FROM ohlcv
            WHERE provider = ? AND ticker = ? AND interval = ?
              AND ts >= ? AND ts < ?
            ORDER BY ts ASC
            """,
            conn,
            params=(provider, ticker, interval, start, end),
        )

    if df.empty:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])

    df["ts"] = pd.to_datetime(df["ts"])
    df = df.set_index("ts").sort_index()
    df.index.name = "Date"
    return df


def covered_range(
    db_path: Path, provider: str, ticker: str, interval: str
) -> tuple[str | None, str | None]:
    """Return (min_ts, max_ts) currently cached for this ticker, or (None, None)."""
    if not db_path.exists():
        return (None, None)

    with closing(_connect(db_path)) as conn, closing(conn.cursor()) as cur:
        cur.execute(
            "SELECT MIN(ts), MAX(ts) FROM ohlcv WHERE provider = ? AND ticker = ? AND interval = ?",
            (provider, ticker, interval),
        )
        row = cur.fetchone()
    return (row[0], row[1]) if row else (None, None)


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


def upsert_fundamentals(db_path: Path, ticker: str, data: dict) -> None:
    """Cache a fundamentals snapshot under the ticker key."""
    with closing(_connect(db_path)) as conn, closing(conn.cursor()) as cur:
        cur.execute(
            """
            INSERT INTO fundamentals_cache (ticker, fetched_at, data_json)
            VALUES (?, ?, ?)
            ON CONFLICT(ticker) DO UPDATE SET
                fetched_at=excluded.fetched_at, data_json=excluded.data_json
            """,
            (ticker, pd.Timestamp.utcnow().isoformat(), json.dumps(data, default=str)),
        )
        conn.commit()


def read_fundamentals(
    db_path: Path,
    ticker: str,
    max_age_hours: int | None = None,
) -> dict | None:
    """Read a cached fundamentals snapshot.

    Returns None if not present, or if `max_age_hours` is set and the
    cached entry is older than that threshold.
    """
    if not db_path.exists():
        return None
    with closing(_connect(db_path)) as conn, closing(conn.cursor()) as cur:
        cur.execute(
            "SELECT fetched_at, data_json FROM fundamentals_cache WHERE ticker = ?",
            (ticker,),
        )
        row = cur.fetchone()
    if not row:
        return None
    fetched_at_str, data_json = row
    if max_age_hours is not None:
        fetched_at = pd.Timestamp(fetched_at_str)
        # Make both timezone-aware UTC for comparison.
        if fetched_at.tzinfo is None:
            fetched_at = fetched_at.tz_localize("UTC")
        age = pd.Timestamp.utcnow().tz_convert("UTC") - fetched_at
        if age > pd.Timedelta(hours=max_age_hours):
            return None
    try:
        return json.loads(data_json)
    except (TypeError, ValueError):
        return None


def clear_fundamentals_cache(db_path: Path) -> int:
    """Drop every cached fundamentals row. Returns rows deleted."""
    if not db_path.exists():
        return 0
    with closing(_connect(db_path)) as conn, closing(conn.cursor()) as cur:
        cur.execute("DELETE FROM fundamentals_cache")
        deleted = cur.rowcount
        conn.commit()
    return deleted


def upsert_forecast_backtest(
    db_path: Path,
    run_key: str,
    ticker: str,
    interval: str,
    data_start: str,
    data_end: str,
    model: str,
    horizons: list[int],
    step: int,
    train_window: int,
    bootstrap_n: int,
    payload: bytes,
) -> None:
    """Cache one (ticker, model, params) backtest run.

    `payload` is a pickled dict[int, HorizonReport] — the caller decides
    serialization (we keep this layer opaque about result internals).
    """
    with closing(_connect(db_path)) as conn, closing(conn.cursor()) as cur:
        cur.execute(
            """
            INSERT INTO forecast_backtest_results (
                run_key, ticker, interval, data_start, data_end, model,
                horizons, step, train_window, bootstrap_n, created_at, payload
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_key) DO UPDATE SET
                created_at=excluded.created_at,
                payload=excluded.payload
            """,
            (
                run_key, ticker, interval, data_start, data_end, model,
                ",".join(str(h) for h in horizons), step, train_window, bootstrap_n,
                pd.Timestamp.utcnow().isoformat(), payload,
            ),
        )
        conn.commit()


def read_forecast_backtest(db_path: Path, run_key: str) -> bytes | None:
    """Return the cached payload bytes for this run_key, or None."""
    if not db_path.exists():
        return None
    with closing(_connect(db_path)) as conn, closing(conn.cursor()) as cur:
        cur.execute(
            "SELECT payload FROM forecast_backtest_results WHERE run_key = ?",
            (run_key,),
        )
        row = cur.fetchone()
    return row[0] if row else None


def clear_forecast_backtest_cache(db_path: Path) -> int:
    """Drop every cached backtest row. Returns rows deleted."""
    if not db_path.exists():
        return 0
    with closing(_connect(db_path)) as conn, closing(conn.cursor()) as cur:
        cur.execute("DELETE FROM forecast_backtest_results")
        deleted = cur.rowcount
        conn.commit()
    return deleted
