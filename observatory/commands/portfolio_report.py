"""Combined portfolio report command."""

from __future__ import annotations

from datetime import datetime

from ..portfolio import load_holdings_file
from ..portfolio_report import build_report

COMMANDS = ("portfolio-report",)


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "portfolio-report",
        help="Concentration, disclosed-holding overlap and PIT manager context for supplied holdings",
    )
    parser.add_argument("--holdings", required=True, help="JSON/CSV of user holdings (outside Git)")
    parser.add_argument("--cik", help="Optional F01 manager CIK to compare")
    parser.add_argument("--as-of", help="Optional ISO-8601 instant for point-in-time evidence")
    parser.add_argument("--max-filings", type=int, default=8, help="Snapshots to consider (1-40)")
    parser.add_argument("--top-n", type=int, default=5, help="Top-N concentration window")


def run(args, parser):
    holdings = load_holdings_file(args.holdings)
    as_of = None
    if args.as_of:
        as_of = datetime.fromisoformat(args.as_of.replace("Z", "+00:00"))
        if as_of.tzinfo is None:
            parser.error("--as-of must include timezone")
    return build_report(
        holdings, cik=args.cik, as_of=as_of, max_filings=args.max_filings, top_n=args.top_n
    )
