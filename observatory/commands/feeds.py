"""Global multilingual news-feed commands."""

from __future__ import annotations

from .. import feeds

COMMANDS = ("feeds-list", "feeds-refresh")


def register(subparsers) -> None:
    listing = subparsers.add_parser("feeds-list", help="List the global news-feed catalog")
    listing.add_argument("--region", help="Filter by region, e.g. BR, JP, EU")
    listing.add_argument("--language", help="Filter by language, e.g. es, ja")
    listing.add_argument("--kind", choices=["central_bank", "wire", "press", "blog"])

    refresh = subparsers.add_parser(
        "feeds-refresh",
        help="Fetch global/multilingual feeds as leads (preview unless --execute)",
    )
    refresh.add_argument("--region")
    refresh.add_argument("--language")
    refresh.add_argument("--kind", choices=["central_bank", "wire", "press", "blog"])
    refresh.add_argument("--feed", action="append", dest="feed_ids", help="Specific feed id (repeatable)")
    refresh.add_argument("--limit", type=int, default=25, help="Max items per feed (1-100)")
    refresh.add_argument("--google-news", help="Arbitrary Google News query (any language)")
    refresh.add_argument("--gn-language", default="en")
    refresh.add_argument("--gn-country", default="US")
    refresh.add_argument("--topics", action="store_true",
                         help="Also run the multilingual investment topic queries")
    refresh.add_argument("--execute", action="store_true")


def run(args, parser):
    if args.command == "feeds-list":
        catalog = feeds.load_catalog()
        if args.region:
            catalog = [f for f in catalog if (f.get("region") or "").upper() == args.region.upper()]
        if args.language:
            catalog = [f for f in catalog if (f.get("language") or "").lower() == args.language.lower()]
        if args.kind:
            catalog = [f for f in catalog if (f.get("kind") or "").lower() == args.kind.lower()]
        return {
            "count": len(catalog),
            "regions": sorted({f.get("region") for f in catalog if f.get("region")}),
            "languages": sorted({f.get("language") for f in catalog if f.get("language")}),
            "feeds": catalog,
        }
    google_news = None
    if args.google_news:
        google_news = [{
            "query": args.google_news,
            "language": args.gn_language,
            "country": args.gn_country,
        }]
    return feeds.refresh_feeds(
        feed_ids=args.feed_ids,
        region=args.region,
        language=args.language,
        kind=args.kind,
        limit=args.limit,
        execute=args.execute,
        google_news=google_news,
        topics=args.topics,
    )
