"""Read-only graph projection commands."""

from __future__ import annotations

from ..graph import entity_edges, graph_summary

COMMANDS = ("graph-edges", "graph-summary")


def register(subparsers) -> None:
    edges = subparsers.add_parser(
        "graph-edges",
        help="Read a bounded page of the read-only projected entity-graph edges",
    )
    edges.add_argument("--entity-id", type=int, help="Only edges touching this local entity id")
    edges.add_argument("--as-of", help="Only edges valid at this YYYY-MM-DD date")
    edges.add_argument("--limit", type=int, default=100, help="Max edges per page (1-200)")
    edges.add_argument("--offset", type=int, default=0, help="Pagination offset")

    subparsers.add_parser(
        "graph-summary", help="Count entities, links, events and projected edges"
    )


def run(args, parser):
    if args.command == "graph-edges":
        return entity_edges(args.entity_id, args.as_of, args.limit, args.offset)
    if args.command == "graph-summary":
        return graph_summary()
    raise ValueError(f"graph command module cannot handle {args.command!r}")
