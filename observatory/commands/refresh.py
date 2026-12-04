"""Incremental SEC refresh command."""

from __future__ import annotations

from ..refresh import refresh_approved

COMMANDS = ("refresh",)


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "refresh", help="Capture new approved-universe SEC filings from a recent window"
    )
    parser.add_argument("--since-days", type=int, default=7, help="Look-back window in days (1-30)")


def run(args, parser):
    return refresh_approved(args.since_days)
