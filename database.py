"""SQLite OHLCV cache.

Stores bars keyed by (provider, ticker, interval, date) so repeated requests
for the same window read from disk instead of hitting the network.
"""

from __future__ import annotations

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


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    with closing(conn.cursor()) as cur:
        cur.execute(SCHEMA)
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
