"""Instrument-to-price-symbol mapping commands (F34)."""

from __future__ import annotations

from ..sources import symbols as symbols_module

COMMANDS = ("symbol-map", "symbol-lookup", "symbol-resolve")


def register(subparsers) -> None:
    map_parser = subparsers.add_parser(
        "symbol-map",
        help="Preview (default) or store an identifier-to-symbol mapping (F34)",
    )
    map_parser.add_argument("--identifier", required=True, help="ISIN, CUSIP, ticker or name")
    map_parser.add_argument("--symbol", required=True, help="Provider price symbol")
    map_parser.add_argument("--scheme", choices=sorted(symbols_module.SCHEMES), default="ISIN")
    map_parser.add_argument("--provider", default=symbols_module.DEFAULT_PROVIDER)
    map_parser.add_argument("--execute", action="store_true",
                            help="Store the mapping (default is a preview)")

    lookup = subparsers.add_parser(
        "symbol-lookup",
        help="List OpenFIGI ticker candidates for an ISIN or CUSIP (read-only)",
    )
    lookup.add_argument("--identifier", required=True, help="ISIN or CUSIP")
    lookup.add_argument("--scheme", choices=("ISIN", "CUSIP"), default="ISIN")

    resolve = subparsers.add_parser(
        "symbol-resolve",
        help="Resolve an identifier: stored mapping first, otherwise OpenFIGI (read-only)",
    )
    resolve.add_argument("--identifier", required=True, help="ISIN, CUSIP or ticker")
    resolve.add_argument("--scheme", choices=sorted(symbols_module.SCHEMES), default="ISIN")
    resolve.add_argument("--provider", default=symbols_module.DEFAULT_PROVIDER)


def run(args, parser):
    if args.command == "symbol-map":
        return symbols_module.map_symbol(
            args.scheme, args.identifier, args.symbol,
            provider=args.provider, execute=args.execute,
        )
    if args.command == "symbol-lookup":
        return {
            "source": "F34", "state": "research", "status": "lookup",
            "scheme": args.scheme, "identifier": args.identifier,
            "candidates": symbols_module.lookup_openfigi(args.identifier, scheme=args.scheme),
        }
    return symbols_module.resolve_or_store(
        args.identifier, scheme=args.scheme, provider=args.provider, execute=False
    )
