"""Instrument resolution command (read-only, no network)."""

from __future__ import annotations

COMMANDS = ("resolve-instruments",)


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "resolve-instruments",
        help="Resolve ISIN/CUSIP/ticker/CIK/LEI/CNPJ/name to captured entities (read-only)",
    )
    parser.add_argument(
        "identifiers",
        nargs="+",
        help="Identifiers such as CIK:0001067983, LEI:..., an ISIN/CUSIP/ticker or a name",
    )
    parser.add_argument("--limit", type=int, default=20, help="Max results per list (1-50)")


def run(args, parser):
    from ..cli import resolve_instruments

    return resolve_instruments(list(args.identifiers), limit=args.limit)
