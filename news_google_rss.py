"""Google News RSS — fallback news source when GDELT is rate-limited.

Google News RSS:
- No API key, no auth header
- Lower rate limits than GDELT (effectively unlimited for normal use)
- Smaller universe than GDELT (mainstream publishers only)
- One feed per language via the `hl` / `gl` / `ceid` parameters

We default to English + German feeds to match the project's `allowed_languages`
config. Results land in the same DataFrame shape as `news_loader.fetch_articles`
so callers don't care which source produced them.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pandas as pd
import requests

_BASE_URL = "https://news.google.com/rss/search"
_HEADERS = {"User-Agent": "Mozilla/5.0 (TradingBot-Research/0.1)"}

# (hl, gl, ceid) per supported language. hl = host language, gl = geo,
# ceid = combined country/language code that Google News uses internally.
_LANG_PARAMS: dict[str, tuple[str, str, str]] = {
    "english": ("en-US", "US", "US:en"),
    "german":  ("de-DE", "DE", "DE:de"),
}

_NEWS_COLS = ["published_at", "title", "url", "domain", "snippet", "language", "query"]


def fetch_google_rss(
    keyword: str,
    *,
    allowed_languages: list[str] | None = None,
    timeout_sec: int = 20,
) -> pd.DataFrame:
    """Fetch Google News RSS for one keyword in each requested language.

    Issues one HTTP request per language. Results are concatenated and
    deduplicated by URL. Languages we don't have feed parameters for are
    silently skipped.
    """
    langs = [l for l in (allowed_languages or ["english", "german"]) if l in _LANG_PARAMS]
    if not langs:
        return pd.DataFrame(columns=_NEWS_COLS)

    rows: list[dict] = []
    for lang in langs:
        hl, gl, ceid = _LANG_PARAMS[lang]
        params = {"q": keyword, "hl": hl, "gl": gl, "ceid": ceid}
        try:
            resp = requests.get(_BASE_URL, params=params, headers=_HEADERS, timeout=timeout_sec)
            resp.raise_for_status()
        except requests.RequestException:
            continue
        rows.extend(_parse_rss(resp.text, keyword=keyword, language=lang))

    if not rows:
        return pd.DataFrame(columns=_NEWS_COLS)
    df = pd.DataFrame(rows)
    df = df[df["url"].astype(bool)].drop_duplicates(subset=["url"])
    return df.reset_index(drop=True)


def _parse_rss(xml_text: str, *, keyword: str, language: str) -> list[dict]:
    """Pull title / link / pubDate / source out of an RSS <channel><item>."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    out: list[dict] = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_date_raw = item.findtext("pubDate") or ""
        source_elem = item.find("source")
        domain = ((source_elem.text if source_elem is not None else "") or "").strip()
        ts = pd.to_datetime(pub_date_raw, errors="coerce", utc=True)
        if pd.isna(ts):
            ts = pd.Timestamp.utcnow()
        else:
            ts = ts.tz_convert(None)
        if not title or not link:
            continue
        out.append({
            "query": keyword,
            "title": title,
            "url": link,
            "domain": domain,
            "snippet": "",
            "published_at": ts,
            "language": language,
        })
    return out
