"""Community/news discovery leads.

Collects public discussion and news as **leads for human review only**. Nothing
here is a filing fact, and a lead never becomes an approved event. Every lead
keeps its source URL/ID, a minimal snippet and a content hash so it can be
checked against an official source later.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from .storage import connect

HN_SEARCH_URL = "https://hn.algolia.com/api/v1/search"
GDELT_DOC_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
VALUEPICKR_LATEST_URL = "https://forum.valuepickr.com/latest.json"
USER_AGENT = "capital-observatory-discovery/0.1 (manual research)"
REQUEST_TIMEOUT_SECONDS = 15
MAX_RESPONSE_BYTES = 5_000_000

LEAD_SCOPE = (
    "Community/news discovery lead for verification only; not a filing fact and "
    "not an approved event"
)


class DiscoveryError(RuntimeError):
    """Raised when a discovery source is unreachable or rate limits us."""


def _http_json(
    url: str,
    params: dict | None = None,
    *,
    retries: int = 2,
    backoff: float = 2.0,
    sleep=time.sleep,
) -> dict | None:
    target = url + ("?" + urllib.parse.urlencode(params) if params else "")
    request = urllib.request.Request(
        target, headers={"Accept": "application/json", "User-Agent": USER_AGENT}
    )
    attempt = 0
    while True:
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:  # noqa: S310
                raw = response.read(MAX_RESPONSE_BYTES + 1)
            break
        except urllib.error.HTTPError as exc:
            if exc.code in {429, 500, 502, 503, 504} and attempt < retries:
                sleep(backoff * (2 ** attempt))
                attempt += 1
                continue
            raise DiscoveryError(f"discovery source returned HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError):
            if attempt < retries:
                sleep(backoff * (2 ** attempt))
                attempt += 1
                continue
            raise DiscoveryError("discovery source is unreachable") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise RuntimeError("discovery response exceeded the size limit")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _content_hash(*parts: str) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update((part or "").encode("utf-8", "replace"))
        digest.update(b"\x1f")
    return digest.hexdigest()


def _clip(text: str | None, limit: int = 500) -> str | None:
    if not text:
        return None
    collapsed = " ".join(str(text).split())
    return collapsed[:limit]


def parse_hn_hit(hit: dict) -> dict | None:
    if not isinstance(hit, dict):
        return None
    object_id = hit.get("objectID")
    title = hit.get("title") or hit.get("story_title")
    if not object_id or not title:
        return None
    native_id = str(object_id)
    url = hit.get("url") or f"https://news.ycombinator.com/item?id={native_id}"
    snippet = _clip(hit.get("story_text"))
    return {
        "source_id": "HN",
        "native_id": native_id,
        "url": url,
        "title": str(title).strip(),
        "snippet": snippet,
        "occurred_at": hit.get("created_at"),
        "content_sha256": _content_hash("HN", native_id, title, snippet or ""),
        "metadata": {
            "points": hit.get("points"),
            "num_comments": hit.get("num_comments"),
            "author": hit.get("author"),
            "permalink": f"https://news.ycombinator.com/item?id={native_id}",
        },
    }


def parse_gdelt_article(article: dict) -> dict | None:
    if not isinstance(article, dict):
        return None
    url = article.get("url")
    title = article.get("title")
    if not url or not title:
        return None
    native_id = _content_hash(url)[:32]
    return {
        "source_id": "GDELT",
        "native_id": native_id,
        "url": url,
        "title": str(title).strip(),
        "snippet": None,
        "occurred_at": article.get("seendate"),
        "content_sha256": _content_hash("GDELT", url, title or ""),
        "metadata": {
            "domain": article.get("domain"),
            "language": article.get("language"),
            "sourcecountry": article.get("sourcecountry"),
        },
    }


def parse_valuepickr_topic(topic: dict) -> dict | None:
    if not isinstance(topic, dict):
        return None
    topic_id = topic.get("id")
    title = topic.get("title")
    slug = topic.get("slug")
    if not topic_id or not title:
        return None
    native_id = str(topic_id)
    url = f"https://forum.valuepickr.com/t/{slug or 'topic'}/{native_id}"
    return {
        "source_id": "VALUEPICKR",
        "native_id": native_id,
        "url": url,
        "title": str(title).strip(),
        "snippet": None,
        "occurred_at": topic.get("created_at"),
        "content_sha256": _content_hash("VALUEPICKR", native_id, title or ""),
        "metadata": {"posts_count": topic.get("posts_count")},
    }


def collect_hn(query: str, limit: int = 20, fetch=_http_json) -> list[dict]:
    payload = fetch(HN_SEARCH_URL, {"query": query, "tags": "story", "hitsPerPage": limit})
    hits = (payload or {}).get("hits") or []
    return [lead for lead in (parse_hn_hit(hit) for hit in hits) if lead][:limit]


def collect_gdelt(query: str, limit: int = 20, fetch=_http_json) -> list[dict]:
    payload = fetch(
        GDELT_DOC_URL,
        {"query": query, "mode": "artlist", "format": "json", "maxrecords": limit},
    )
    articles = (payload or {}).get("articles") or []
    return [lead for lead in (parse_gdelt_article(item) for item in articles) if lead][:limit]


def collect_valuepickr(limit: int = 20, fetch=_http_json) -> list[dict]:
    payload = fetch(VALUEPICKR_LATEST_URL)
    topics = ((payload or {}).get("topic_list") or {}).get("topics") or []
    return [lead for lead in (parse_valuepickr_topic(item) for item in topics) if lead][:limit]


def store_leads(leads: list[dict], conn=None) -> int:
    """Insert leads idempotently; return how many rows were newly written."""
    if conn is not None:
        return _store(conn, leads)
    with connect() as connection:
        return _store(connection, leads)


def _store(conn, leads: list[dict]) -> int:
    stored = 0
    for lead in leads:
        result = conn.execute(
            """INSERT INTO discovery_lead(
                   source_id, native_id, url, title, snippet, occurred_at,
                   language, region, content_sha256, metadata, review_status)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'lead')
               ON CONFLICT (source_id, native_id) DO NOTHING""",
            (
                lead["source_id"], lead["native_id"], lead["url"], lead.get("title"),
                lead.get("snippet"), lead.get("occurred_at"), lead.get("language"),
                lead.get("region"), lead.get("content_sha256"),
                json.dumps(lead.get("metadata") or {}),
            ),
        )
        if getattr(result, "rowcount", None):
            stored += 1
    return stored
