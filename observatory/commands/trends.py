"""Point-in-time 13F trend command."""

from __future__ import annotations

from datetime import datetime

from ..trends import manager_trend

COMMANDS = ("manager-trend",)


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "manager-trend",
        help="Deterministic PIT-safe 13F features and quarter-over-quarter changes for a CIK",
    )
    parser.add_argument("cik", help="F01 manager CIK")
    parser.add_argument(
        "--as-of",
        help="ISO-8601 instant; only filings demonstrably public by then are used",
    )
    parser.add_argument("--max-filings", type=int, default=8, help="Most recent snapshots (1-40)")
    parser.add_argument("--top-n", type=int, default=5, help="Top-N concentration window")


def run(args, parser):
    as_of = None
    if args.as_of:
        as_of = datetime.fromisoformat(args.as_of.replace("Z", "+00:00"))
        if as_of.tzinfo is None:
            parser.error("--as-of must include timezone")
    return manager_trend(
        args.cik, as_of=as_of, max_filings=args.max_filings, top_n=args.top_n
    )
