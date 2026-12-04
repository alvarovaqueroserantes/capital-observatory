"""Entity-relation extraction command (plan by default, write on --execute)."""

from __future__ import annotations

from ..relations import extract_relations

COMMANDS = ("extract-relations",)


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "extract-relations",
        help="Plan or record person->issuer relations from Forms 3/4/5 (dry-run unless --execute)",
    )
    parser.add_argument("--source", default="F02", choices=["F01", "F02"])
    parser.add_argument("--limit", type=int, help="Maximum filings to consider")
    parser.add_argument("--execute", action="store_true")


def run(args, parser):
    return extract_relations(args.source, limit=args.limit, execute=args.execute)
