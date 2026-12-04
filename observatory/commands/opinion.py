"""Evidence-bound opinion command (personal use)."""

from __future__ import annotations

from datetime import datetime

from .. import opinion
from ..llm import build_llm_from_env
from ..portfolio import load_holdings_file

COMMANDS = ("opinion",)


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "opinion",
        help="Assemble evidence and return an evidence-bound opinion/recommendation (personal use)",
    )
    parser.add_argument("--question", required=True, help="The question to answer")
    parser.add_argument("--cik", help="Optional F01 manager CIK to analyze")
    parser.add_argument("--holdings", help="Optional JSON/CSV of the user's holdings")
    parser.add_argument("--as-of", help="Optional ISO-8601 instant for point-in-time evidence")
    parser.add_argument("--max-filings", type=int, default=8, help="Snapshots to consider (1-40)")
    parser.add_argument(
        "--llm", action="store_true",
        help="Draft the opinion with the local LLM (requires OBSERVATORY_LLM_URL)",
    )


def run(args, parser):
    holdings = None
    if args.holdings:
        holdings = load_holdings_file(args.holdings)
    as_of = None
    if args.as_of:
        as_of = datetime.fromisoformat(args.as_of.replace("Z", "+00:00"))
        if as_of.tzinfo is None:
            parser.error("--as-of must include timezone")
    evidence = opinion.assemble_evidence(
        args.question,
        cik=args.cik,
        portfolio_holdings=holdings,
        as_of=as_of,
        max_filings=args.max_filings,
    )
    llm = None
    if getattr(args, "llm", False):
        llm = build_llm_from_env()
        if llm is None:
            parser.error("--llm requires OBSERVATORY_LLM_URL to be set")
    return opinion.synthesize_opinion(evidence, llm=llm)
