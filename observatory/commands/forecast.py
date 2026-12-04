"""Point-in-time forecasting baselines command."""

from __future__ import annotations

from ..forecast import evaluate, evaluate_learned, forecast_next

COMMANDS = ("forecast",)


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "forecast",
        help="Walk-forward baselines and naive next-quarter 13F weights (no edge claimed)",
    )
    parser.add_argument("cik", help="F01 manager CIK")
    parser.add_argument("--max-filings", type=int, default=8, help="Snapshots to consider (2-40)")
    parser.add_argument("--top-n", type=int, default=5, help="Top holdings to show")


def run(args, parser):
    return {
        "evaluation": evaluate(args.cik, max_filings=args.max_filings),
        "learned_evaluation": evaluate_learned(args.cik, max_filings=max(args.max_filings, 12)),
        "next_quarter": forecast_next(args.cik, max_filings=args.max_filings, top_n=args.top_n),
    }
