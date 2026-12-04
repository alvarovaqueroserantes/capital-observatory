"""Brazil CVM issuer registry command (preview by default, write on --execute)."""

from __future__ import annotations

from ..sources import cvm

COMMANDS = ("cvm-companies",)


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "cvm-companies",
        help="Preview (default) or store Brazil CVM listed-company identities",
    )
    parser.add_argument("--limit", type=int, default=100, help="Maximum rows (1-5000)")
    parser.add_argument(
        "--execute", action="store_true",
        help="Store issuer identities locally; default is a no-write preview",
    )


def run(args, parser):
    if isinstance(args.limit, bool) or not 1 <= args.limit <= 5000:
        parser.error("--limit must be between 1 and 5000")
    rows = cvm.fetch_companies(limit=args.limit)
    if not args.execute:
        return {"source": "F19", "state": "research", "status": "preview", "rows": rows}
    stored = cvm.store_companies(rows)
    return {"source": "F19", "state": "research", "status": "stored_identities", "stored": stored}
