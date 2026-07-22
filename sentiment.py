"""LLM-based sentiment scoring for news articles via local Ollama.

score_articles takes a DataFrame of articles, returns the same DataFrame with
added (score, label, reasoning) columns. Results are cached by (url, model).
sentiment_signal aggregates scored articles into a daily signal aligned to OHLCV.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import pandas as pd
import requests

from database import read_sentiment, upsert_sentiment

# Callback fired after each article is scored:
#   callback(partial_scored_df, scored_count, total_count)
# Used by the UI to stream results into a live-updating table.
ProgressCallback = Callable[[pd.DataFrame, int, int], None]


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
    progress_callback: ProgressCallback | None = None,
) -> pd.DataFrame:
    """Annotate articles with sentiment columns, using cache to avoid re-scoring.

    `progress_callback`, when set, is invoked after each row with the partial
    DataFrame (containing only the rows scored so far), the count, and the
    total. Used by the UI to stream results into a live-updating table.
    """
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
    total = len(articles)

    for i, (_, row) in enumerate(articles.iterrows(), start=1):
        url = str(row["url"])
        if url in cached_by_url:
            r = cached_by_url[url]
            scores.append(float(r["score"]))
            labels.append(str(r["label"]))
            reasonings.append(str(r["reasoning"] or ""))
        else:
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

        if progress_callback is not None:
            partial = articles.iloc[:i].copy()
            partial["score"] = scores
            partial["label"] = labels
            partial["reasoning"] = reasonings
            progress_callback(partial, i, total)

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
