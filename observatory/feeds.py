"""Global, multilingual RSS/Atom news ingestion.

Reads a curated worldwide feed catalog (central banks, wires, national business
press, blogs) plus arbitrary Google News queries in any language/country, and
stores items as discovery **leads** (never facts) with source URL/id, language,
region, hash and a minimal snippet. Headlines + links + a short snippet only
(EU press-publisher right, per docs/research/16).
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from . import discovery
from .storage import connect

CATALOG_PATH = Path(__file__).with_name("data") / "feeds.json"
TOPICS_PATH = Path(__file__).with_name("data") / "news_topics.json"
USER_AGENT = "capital-observatory-feeds/0.1 (manual research)"
REQUEST_TIMEOUT_SECONDS = 20
MAX_RESPONSE_BYTES = 4_000_000
SNIPPET_LIMIT = 400


class FeedError(RuntimeError):
    """Raised when a feed is unreachable or malformed."""


def load_catalog() -> list[dict]:
    data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return [feed for feed in data if isinstance(feed, dict) and feed.get("id") and feed.get("url")]


def load_topics() -> list[dict]:
    """Investment/market Google News queries across languages and countries."""
    if not TOPICS_PATH.is_file():
        return []
    data = json.loads(TOPICS_PATH.read_text(encoding="utf-8"))
    return [
        topic for topic in data
        if isinstance(topic, dict) and topic.get("query") and topic.get("language") and topic.get("country")
    ]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _first_text(element, names: tuple[str, ...]) -> str | None:
    for child in element:
        if _local(child.tag) in names and child.text and child.text.strip():
            return child.text.strip()
    return None


def _link(element) -> str | None:
    for child in element:
        if _local(child.tag) != "link":
            continue
        href = child.get("href")
        if href and child.get("rel") in (None, "alternate"):
            return href.strip()
        if child.text and child.text.strip():
            return child.text.strip()
    return None


def parse_feed(content: bytes) -> list[dict]:
    """Parse RSS 2.0 or Atom bytes into {title, link, guid, date, summary} items."""
    if b"<!ENTITY" in content.upper():
        raise FeedError("feed contains a forbidden entity declaration")
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise FeedError("feed XML is malformed") from exc
    items = []
    for node in root.iter():
        if _local(node.tag) not in ("item", "entry"):
            continue
        link = _link(node)
        guid = _first_text(node, ("guid", "id"))
        if not link and not guid:
            continue
        items.append({
            "title": _first_text(node, ("title",)) or "",
            "link": link,
            "guid": guid,
            "date": _first_text(node, ("pubDate", "published", "updated", "date")),
            "summary": _first_text(node, ("description", "summary", "content")),
        })
    return items


def _http_bytes(url: str, *, retries: int = 2, backoff: float = 2.0, sleep=time.sleep) -> bytes:
    request = urllib.request.Request(
        url, headers={"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml", "User-Agent": USER_AGENT}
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
            raise FeedError(f"feed returned HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError):
            if attempt < retries:
                sleep(backoff * (2 ** attempt))
                attempt += 1
                continue
            raise FeedError("feed is unreachable") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise FeedError("feed response exceeded the size limit")
    return raw


def _content_hash(*parts: str) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update((part or "").encode("utf-8", "replace"))
        digest.update(b"\x1f")
    return digest.hexdigest()


def _clip(text: str | None) -> str | None:
    if not text:
        return None
    return " ".join(str(text).split())[:SNIPPET_LIMIT]


def detect_script(text: str) -> str:
    """Coarse script tag used only when a feed declares no language."""
    if not text:
        return "unknown"
    sample = text[:500]
    for tag, low, high in (
        ("cyrl", 0x0400, 0x04FF), ("hebr", 0x0590, 0x05FF), ("arab", 0x0600, 0x06FF),
        ("deva", 0x0900, 0x097F), ("thai", 0x0E00, 0x0E7F),
        ("hang", 0xAC00, 0xD7AF), ("jpan_kana", 0x3040, 0x30FF),
        ("hans", 0x4E00, 0x9FFF),
    ):
        if any(low <= ord(char) <= high for char in sample):
            return tag
    return "latn"


def _item_to_lead(item: dict, *, source_id: str, language: str | None, region: str | None, metadata: dict) -> dict | None:
    link = item.get("link")
    guid = item.get("guid")
    title = item.get("title")
    if not title and not link:
        return None
    native_id = guid or _content_hash(link or "", title or "")[:32]
    snippet = _clip(item.get("summary"))
    return {
        "source_id": source_id,
        "native_id": str(native_id),
        "url": link or guid or "",
        "title": (title or "").strip() or None,
        "snippet": snippet,
        "occurred_at": item.get("date"),
        "language": language or detect_script(title or snippet or ""),
        "region": region,
        "content_sha256": _content_hash(source_id, str(native_id), title or "", snippet or ""),
        "metadata": {**metadata, "guid": guid, "feed_language": language},
    }


def collect_feed(feed: dict, limit: int = 25, fetch=_http_bytes) -> list[dict]:
    content = fetch(feed["url"])
    items = parse_feed(content)
    leads = []
    for item in items[:limit]:
        lead = _item_to_lead(
            item, source_id=feed["id"], language=feed.get("language"), region=feed.get("region"),
            metadata={"feed": feed.get("name"), "kind": feed.get("kind"), "feed_url": feed["url"]},
        )
        if lead:
            leads.append(lead)
    return leads


def google_news_url(query: str, language: str, country: str) -> str:
    return (
        "https://news.google.com/rss/search?q=" + urllib.parse.quote(query)
        + f"&hl={language}&gl={country}&ceid={country}:{language}"
    )


def collect_google_news(query: str, language: str, country: str, limit: int = 25, fetch=_http_bytes) -> list[dict]:
    content = fetch(google_news_url(query, language, country))
    items = parse_feed(content)
    leads = []
    for item in items[:limit]:
        lead = _item_to_lead(
            item, source_id=f"GNEWS:{language}:{country}", language=language, region=country,
            metadata={"query": query, "provider": "google_news"},
        )
        if lead:
            leads.append(lead)
    return leads


def refresh_feeds(
    *,
    feed_ids: list[str] | None = None,
    region: str | None = None,
    language: str | None = None,
    kind: str | None = None,
    limit: int = 25,
    execute: bool = False,
    google_news: list[dict] | None = None,
    topics: bool = False,
    fetch=_http_bytes,
) -> dict:
    """Fetch and (optionally) store leads from the catalog and Google News queries."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise FeedError("limit must be between 1 and 100")
    if topics:
        google_news = list(google_news or []) + load_topics()
    catalog = load_catalog()
    if feed_ids is not None:
        wanted = {str(feed_id) for feed_id in feed_ids}
        catalog = [feed for feed in catalog if feed["id"] in wanted]
    if region is not None:
        catalog = [feed for feed in catalog if (feed.get("region") or "").upper() == region.upper()]
    if language is not None:
        catalog = [feed for feed in catalog if (feed.get("language") or "").lower() == language.lower()]
    if kind is not None:
        catalog = [feed for feed in catalog if (feed.get("kind") or "").lower() == kind.lower()]

    results: dict[str, dict] = {}
    stored_total = 0
    for feed in catalog:
        try:
            leads = collect_feed(feed, limit=limit, fetch=fetch)
        except FeedError as exc:
            results[feed["id"]] = {"status": "error", "error": str(exc)}
            continue
        if execute:
            with connect() as conn:
                new = discovery.store_leads(leads, conn=conn)
            stored_total += new
            results[feed["id"]] = {"status": "ok", "collected": len(leads), "stored": new}
        else:
            results[feed["id"]] = {"status": "preview", "collected": len(leads), "sample": leads[:3]}

    if google_news:
        for spec in google_news:
            label = f"GNEWS:{spec.get('language')}:{spec.get('country')}"
            try:
                leads = collect_google_news(
                    spec["query"], spec.get("language", "en"), spec.get("country", "US"),
                    limit=limit, fetch=fetch,
                )
            except FeedError as exc:
                results[label] = {"status": "error", "error": str(exc)}
                continue
            if execute:
                with connect() as conn:
                    new = discovery.store_leads(leads, conn=conn)
                stored_total += new
                results[label] = {"status": "ok", "collected": len(leads), "stored": new}
            else:
                results[label] = {"status": "preview", "collected": len(leads), "sample": leads[:3]}

    return {
        "feeds_considered": len(catalog) + len(google_news or []),
        "stored": stored_total,
        "executed": execute,
        "results": results,
        "scope": discovery.LEAD_SCOPE,
    }
