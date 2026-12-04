"""Open price and descriptive risk commands (F34)."""

from __future__ import annotations

from pathlib import Path

from ..portfolio import load_holdings_file
from ..sources import prices as prices_module

COMMANDS = ("prices-refresh", "risk")


def register(subparsers) -> None:
    refresh = subparsers.add_parser(
        "prices-refresh",
        help="Fetch (stooq) or import (local CSV) daily prices into the F34 store",
    )
    refresh.add_argument("--symbol", required=True, help="Provider symbol (e.g. aapl.us)")
    refresh.add_argument("--source", choices=sorted(prices_module.PROVIDERS), default=prices_module.DEFAULT_PROVIDER)
    refresh.add_argument("--file", help="CSV path when --source local")
    refresh.add_argument("--execute", action="store_true", help="Store the bars (default is a preview)")

    risk = subparsers.add_parser(
        "risk",
        help="Descriptive risk metrics (volatility, drawdown, Sharpe, beta) over stored prices",
    )
    risk.add_argument("--holdings", required=True, help="Path to a holdings JSON/CSV file (symbol/ticker + weight)")
    risk.add_argument("--source", help="Restrict to one price source")
    risk.add_argument("--start", help="Start date YYYY-MM-DD")
    risk.add_argument("--end", help="End date YYYY-MM-DD")
    risk.add_argument("--benchmark", help="Benchmark symbol for beta/correlation")


def run(args, parser):
    if args.command == "prices-refresh":
        if args.source == "local":
            if not args.file:
                parser.error("--file is required when --source local")
            content = Path(args.file).read_bytes()
            bars = prices_module.parse_daily_csv(content)
            return prices_module.import_prices(
                args.symbol, bars, source="local", execute=args.execute
            )
        return prices_module.refresh_prices(args.symbol, source=args.source, execute=args.execute)

    from ..cli import portfolio_risk_view

    holdings = load_holdings_file(args.holdings)
    return {
        "source": "F34",
        "state": "research",
        "status": "risk",
        **portfolio_risk_view(
            holdings, source=args.source, start=args.start, end=args.end, benchmark=args.benchmark
        ),
    }
