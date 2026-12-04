"""Promotion commands (plan by default, write on promote)."""

from __future__ import annotations

from ..promotion import batch_promote, promote, promotion_plan

COMMANDS = ("promotion-plan", "promote", "promote-batch")


def register(subparsers) -> None:
    plan = subparsers.add_parser(
        "promotion-plan",
        help="Read-only: what approved observations would become events for an accession",
    )
    plan.add_argument("source_id", help="F01 or F02")
    plan.add_argument("accession", help="SEC accession 0000000000-00-000000")

    promote_parser = subparsers.add_parser(
        "promote",
        help="Promote an accession's approved observations into economic events",
    )
    promote_parser.add_argument("source_id", help="F01 or F02")
    promote_parser.add_argument("accession", help="SEC accession 0000000000-00-000000")
    promote_parser.add_argument("--reviewer", required=True, help="Reviewer recorded on promotion")

    batch = subparsers.add_parser(
        "promote-batch",
        help="Promote every approved, not-yet-promoted observation in scope",
    )
    batch.add_argument("--sources", default="F01,F02", help="Comma-separated sources (default F01,F02)")
    batch.add_argument("--reviewer", default="policy-v1")


def run(args, parser):
    if args.command == "promotion-plan":
        return promotion_plan(args.source_id, args.accession)
    if args.command == "promote-batch":
        sources = tuple(part.strip() for part in args.sources.split(",") if part.strip())
        return batch_promote(sources, reviewer=args.reviewer)
    return promote(args.source_id, args.accession, args.reviewer)
