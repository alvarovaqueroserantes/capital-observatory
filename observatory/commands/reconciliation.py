"""Field reconciliation command."""

from __future__ import annotations

from ..reconciliation import reconcile

COMMANDS = ("reconcile",)


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "reconcile",
        help="Reproducible read-only reconciliation report for one captured accession",
    )
    parser.add_argument("source_id", help="F01 or F02")
    parser.add_argument("accession", help="SEC accession 0000000000-00-000000")


def run(args, parser):
    return reconcile(args.source_id, args.accession)
