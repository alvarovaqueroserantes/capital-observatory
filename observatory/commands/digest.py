"""Daily digest command."""

from __future__ import annotations

from ..digest import build_digest

COMMANDS = ("digest",)


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "digest", help="Summarize source health and recent capture activity (read-only)"
    )
    parser.add_argument("--hours", type=int, default=24, help="Look-back window (1-168)")


def run(args, parser):
    return build_digest(hours=args.hours)
