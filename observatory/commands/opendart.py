"""Korea OpenDART disclosure listing command (read-only, key-gated)."""

from __future__ import annotations

from ..sources.opendart import list_disclosures

COMMANDS = ("opendart-filings",)


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "opendart-filings",
        help="List OpenDART disclosures for a company and date range (requires OPENDART_API_KEY)",
    )
    parser.add_argument("--corp-code", required=True, help="8-digit OpenDART company code")
    parser.add_argument("--bgn-de", required=True, help="Start date YYYYMMDD")
    parser.add_argument("--end-de", required=True, help="End date YYYYMMDD")


def run(args, parser):
    return {
        "source": "F18",
        "state": "research",
        "filings": list_disclosures(args.corp_code, args.bgn_de, args.end_de),
    }
