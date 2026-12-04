"""Deterministic, descriptive portfolio-analysis command."""

from __future__ import annotations

from datetime import datetime

from ..portfolio import (
    analyze_portfolio,
    fund_holdings_from_captured_13f,
    load_holdings_file,
)

COMMANDS = ("analyze-portfolio",)


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "analyze-portfolio",
        help="Deterministic descriptive analysis of user-supplied holdings; never advice",
    )
    parser.add_argument(
        "--holdings", required=True,
        help="Path to a JSON array or CSV of user holdings (keep it outside Git)",
    )
    parser.add_argument(
        "--fund-cik",
        help="Optional F01 manager CIK to compare against captured 13F evidence",
    )
    parser.add_argument(
        "--as-of",
        help="Optional ISO-8601 instant to select the 13F available at that time",
    )
    parser.add_argument(
        "--top-n", type=int, default=5,
        help="Top-N concentration window (default 5)",
    )


def run(args, parser):
    holdings = load_holdings_file(args.holdings)
    fund_holdings = None
    fund_metadata = None
    if args.fund_cik:
        as_of = None
        if args.as_of:
            as_of = datetime.fromisoformat(args.as_of.replace("Z", "+00:00"))
            if as_of.tzinfo is None:
                parser.error("--as-of must include timezone")
        loaded = fund_holdings_from_captured_13f(args.fund_cik, as_of=as_of)
        fund_holdings = loaded["holdings"]
        fund_metadata = {
            key: loaded[key] for key in ("cik", "as_of", "holdings_source")
        }
    return analyze_portfolio(
        holdings, fund_holdings, top_n=args.top_n, fund_metadata=fund_metadata
    )
