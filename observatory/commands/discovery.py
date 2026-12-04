"""Community/news discovery command (preview by default, store on --execute)."""

from __future__ import annotations

from .. import discovery

COMMANDS = ("discovery-collect", "discovery-refresh")

_COLLECTORS = {
    "hn": lambda query, limit: discovery.collect_hn(query, limit),
    "gdelt": lambda query, limit: discovery.collect_gdelt(query, limit),
    "valuepickr": lambda query, limit: discovery.collect_valuepickr(limit),
}


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "discovery-collect",
        help="Collect community/news discovery leads (never filing facts); preview unless --execute",
    )
    parser.add_argument("--source", required=True, choices=sorted(_COLLECTORS))
    parser.add_argument("--query", help="Search query (required for hn and gdelt)")
    parser.add_argument("--limit", type=int, default=20, help="Maximum leads (1-100)")
    parser.add_argument(
        "--execute", action="store_true",
        help="Store the leads locally; default is a no-write preview",
    )

    refresh = subparsers.add_parser(
        "discovery-refresh",
        help="Collect and store discovery leads for a query across sources (failures surfaced)",
    )
    refresh.add_argument("--query", default="13F holdings")
    refresh.add_argument("--sources", default="hn,valuepickr", help="Comma-separated sources")
    refresh.add_argument("--limit", type=int, default=10, help="Maximum leads per source (1-100)")


def _refresh(args, parser):
    sources = tuple(part.strip() for part in args.sources.split(",") if part.strip())
    if not sources or any(source not in _COLLECTORS for source in sources):
        parser.error(f"--sources must be a subset of {sorted(_COLLECTORS)}")
    if isinstance(args.limit, bool) or not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100")
    results = {}
    stored = 0
    for source in sources:
        try:
            leads = _COLLECTORS[source](args.query, args.limit)
        except discovery.DiscoveryError as exc:
            results[source] = {"status": "error", "error": str(exc)}
            continue
        new = discovery.store_leads(leads)
        stored += new
        results[source] = {"status": "ok", "collected": len(leads), "stored": new}
    return {
        "query": args.query,
        "sources": list(sources),
        "stored": stored,
        "results": results,
        "scope": discovery.LEAD_SCOPE,
    }


def run(args, parser):
    if getattr(args, "command", None) == "discovery-refresh":
        return _refresh(args, parser)
    if isinstance(args.limit, bool) or not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100")
    if args.source in {"hn", "gdelt"} and not args.query:
        parser.error("--query is required for hn and gdelt")
    try:
        leads = _COLLECTORS[args.source](args.query, args.limit)
    except discovery.DiscoveryError as exc:
        return {
            "source": args.source,
            "status": "error",
            "error": str(exc),
            "scope": discovery.LEAD_SCOPE,
        }
    result = {
        "source": args.source,
        "collected": len(leads),
        "scope": discovery.LEAD_SCOPE,
    }
    if args.execute:
        result["status"] = "stored"
        result["stored"] = discovery.store_leads(leads)
    else:
        result["status"] = "preview"
        result["leads"] = leads
    return result
