"""Lead clustering, entity linking and search commands."""

from __future__ import annotations

from ..dedup import cluster_leads
from ..entity_link import link_leads
from ..retrieval import search_leads

COMMANDS = ("cluster-leads", "link-leads", "search-leads")


def register(subparsers) -> None:
    clustering = subparsers.add_parser(
        "cluster-leads", help="Cluster leads into independent origins (dry-run unless --execute)"
    )
    clustering.add_argument("--source")
    clustering.add_argument("--language")
    clustering.add_argument("--region")
    clustering.add_argument("--threshold", type=int, default=4)
    clustering.add_argument("--limit", type=int)
    clustering.add_argument("--execute", action="store_true")

    linking = subparsers.add_parser(
        "link-leads", help="Link leads to canonical entities (dry-run unless --execute)"
    )
    linking.add_argument("--limit", type=int, default=500)
    linking.add_argument("--execute", action="store_true")

    search = subparsers.add_parser("search-leads", help="Search captured leads (BM25)")
    search.add_argument("query")
    search.add_argument("--language")
    search.add_argument("--region")
    search.add_argument("--limit", type=int, default=10)


def run(args, parser):
    if args.command == "cluster-leads":
        return cluster_leads(
            source_id=args.source, language=args.language, region=args.region,
            threshold=args.threshold, limit=args.limit, execute=args.execute,
        )
    if args.command == "link-leads":
        return link_leads(limit=args.limit, execute=args.execute)
    return search_leads(args.query, language=args.language, region=args.region, limit=args.limit)
