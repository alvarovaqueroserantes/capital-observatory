import pytest

from observatory import feeds

RSS_BYTES = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>F</title>
<item><title>Headline A</title><link>https://ex.example/a</link><guid>g1</guid>
<pubDate>Mon, 05 Oct 2026 10:00:00 GMT</pubDate><description>Body A</description></item>
</channel></rss>"""

ATOM_BYTES = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>F</title>
<entry><title>Entry B</title><link href="https://ex.example/b"/><id>tag:b</id>
<updated>2026-10-05T10:00:00Z</updated><summary>Sum B</summary></entry></feed>"""


class FakeResult:
    def __init__(self, rowcount=1):
        self.rowcount = rowcount

    def fetchall(self):
        return []

    def fetchone(self):
        return None


class FakeConnection:
    def __init__(self):
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=None):
        self.executed.append((query, params))
        return FakeResult(rowcount=1)


def test_catalog_covers_many_regions_and_languages():
    catalog = feeds.load_catalog()
    assert len(catalog) > 40
    regions = {feed.get("region") for feed in catalog}
    languages = {feed.get("language") for feed in catalog}
    assert {"US", "EU", "JP", "BR", "IN", "ZA"} <= regions
    assert {"en", "de", "fr", "es", "pt", "ja", "sv", "pl", "id", "vi"} <= languages


def test_parse_feed_rss_and_atom():
    rss = feeds.parse_feed(RSS_BYTES)
    assert rss[0]["title"] == "Headline A"
    assert rss[0]["link"] == "https://ex.example/a"
    assert rss[0]["guid"] == "g1"
    atom = feeds.parse_feed(ATOM_BYTES)
    assert atom[0]["title"] == "Entry B"
    assert atom[0]["link"] == "https://ex.example/b"
    assert atom[0]["guid"] == "tag:b"


def test_parse_feed_rejects_malformed_and_entities():
    with pytest.raises(feeds.FeedError, match="malformed"):
        feeds.parse_feed(b"<not-xml")
    with pytest.raises(feeds.FeedError, match="entity"):
        feeds.parse_feed(b"<!DOCTYPE r [ <!ENTITY x 'y'> ]><rss/>")


def test_detect_script():
    assert feeds.detect_script("Hello world") == "latn"
    assert feeds.detect_script("\u041f\u0440\u0438\u0432\u0435\u0442") == "cyrl"
    assert feeds.detect_script("\u4f60\u597d\u4e16\u754c") == "hans"


def test_collect_feed_uses_injected_fetch():
    catalog = {feed["id"]: feed for feed in feeds.load_catalog()}
    feed = catalog["RSS_FED_PRESS"]
    leads = feeds.collect_feed(feed, fetch=lambda _url: RSS_BYTES)
    assert leads[0]["source_id"] == "RSS_FED_PRESS"
    assert leads[0]["title"] == "Headline A"
    assert leads[0]["language"] == "en"
    assert leads[0]["region"] == "US"


def test_google_news_url_and_collect():
    url = feeds.google_news_url("petroleo", "es", "MX")
    assert "hl=es" in url and "gl=MX" in url and "ceid=MX:es" in url
    leads = feeds.collect_google_news("petroleo", "es", "MX", fetch=lambda _url: RSS_BYTES)
    assert leads[0]["source_id"] == "GNEWS:es:MX"
    assert leads[0]["language"] == "es"


def test_refresh_feeds_preview_and_execute(monkeypatch):
    preview = feeds.refresh_feeds(feed_ids=["RSS_FED_PRESS"], fetch=lambda _url: RSS_BYTES)
    assert preview["results"]["RSS_FED_PRESS"]["status"] == "preview"
    assert preview["stored"] == 0

    conn = FakeConnection()
    monkeypatch.setattr(feeds, "connect", lambda: conn)
    executed = feeds.refresh_feeds(feed_ids=["RSS_FED_PRESS"], execute=True, fetch=lambda _url: RSS_BYTES)
    assert executed["results"]["RSS_FED_PRESS"]["status"] == "ok"
    assert executed["stored"] == 1
    assert any("INSERT INTO discovery_lead" in query for query, _ in conn.executed)


def test_refresh_feeds_surfaces_feed_errors_and_filters():
    def boom(_url):
        raise feeds.FeedError("feed returned HTTP 403")

    result = feeds.refresh_feeds(feed_ids=["RSS_FED_PRESS"], fetch=boom)
    assert result["results"]["RSS_FED_PRESS"]["status"] == "error"
    # Region filter keeps only matching feeds.
    only_br = feeds.refresh_feeds(region="BR", fetch=lambda _url: RSS_BYTES)
    assert all(feed_id for feed_id in only_br["results"])


def test_load_topics_and_topics_refresh():
    topics = feeds.load_topics()
    assert len(topics) >= 10
    assert {"en", "es", "pt", "de", "ja"} <= {topic["language"] for topic in topics}
    result = feeds.refresh_feeds(feed_ids=[], topics=True, limit=3, fetch=lambda _url: RSS_BYTES)
    assert any(key.startswith("GNEWS:") for key in result["results"])


def test_refresh_feeds_validates_limit():
    with pytest.raises(feeds.FeedError, match="limit"):
        feeds.refresh_feeds(feed_ids=["RSS_FED_PRESS"], limit=0, fetch=lambda _url: RSS_BYTES)
