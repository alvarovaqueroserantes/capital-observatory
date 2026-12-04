"""SEC N-PORT fund-holdings commands (read-only, research source F33)."""

from __future__ import annotations

import json
import re

from ..exposure import fund_exposure, manager_overlap
from ..portfolio import load_holdings_file
from ..sec import fetch_json
from ..settings import all_values, set_value
from ..sources import nport, nport_gates, ucits
from ..watchlist import add as watch_add
from ..watchlist import list_watchlist
from ..watchlist import remove as watch_remove

COMMANDS = ("nport-filings", "nport-preview", "nport-fund", "fund-search",
            "fund-exposure", "fund-overlap", "nport-gate-check", "nport-gate-report",
            "nport-collect", "nport-watch-add", "nport-watch-remove", "nport-watch-list",
            "nport-refresh", "nport-config", "portfolio-analysis", "fund-holdings-import")


def register(subparsers) -> None:
    listings = subparsers.add_parser(
        "nport-filings",
        help="List a registered fund's N-PORT filings (read-only; requires SEC_USER_AGENT)",
    )
    listings.add_argument("--cik", required=True, help="Fund SEC CIK (1-10 digits)")
    listings.add_argument("--start", help="Earliest filing date YYYY-MM-DD")
    listings.add_argument("--end", help="Latest filing date YYYY-MM-DD")

    preview = subparsers.add_parser(
        "nport-preview",
        help="Fetch and summarize one official N-PORT XML (read-only, writes nothing)",
    )
    preview.add_argument("url", help="Official https://www.sec.gov/ N-PORT XML URL")
    preview.add_argument("--top", type=int, default=25, help="Largest positions to show (1-200)")

    fund = subparsers.add_parser(
        "nport-fund",
        help="Resolve a fund's N-PORT schedule by CIK; with --latest, summarize the latest (read-only)",
    )
    fund.add_argument("--cik", required=True, help="Fund SEC CIK (1-10 digits)")
    fund.add_argument("--latest", action="store_true", help="Fetch and summarize the latest public schedule")
    fund.add_argument("--start", help="Earliest filing date YYYY-MM-DD")
    fund.add_argument("--end", help="Latest filing date YYYY-MM-DD")
    fund.add_argument("--top", type=int, default=25, help="Largest positions to show (1-200)")

    search = subparsers.add_parser(
        "fund-search",
        help="Find candidate fund CIKs that mention a name in N-PORT-P filings (read-only)",
    )
    search.add_argument("query", help="Fund name, family or security identifier")
    search.add_argument("--limit", type=int, default=100, help="Max full-text hits to read (1-100)")

    exposure = subparsers.add_parser(
        "fund-exposure",
        help="Look through a fund by CIK (SEC N-PORT) or ISIN (stored UCITS holdings)",
    )
    exposure.add_argument("--cik", help="Fund SEC CIK (1-10 digits)")
    exposure.add_argument("--isin", help="European/UCITS fund ISIN (stored F35 holdings)")
    exposure.add_argument("--top", type=int, default=20, help="Issuers to show (1-200)")
    exposure.add_argument("--captured", action="store_true",
                          help="Read the schedule from stored F33 evidence instead of a live SEC fetch")

    holdings_import = subparsers.add_parser(
        "fund-holdings-import",
        help="Preview (default) or store a UCITS fund-holdings schedule (F35)",
    )
    holdings_import.add_argument("--isin", required=True, help="European/UCITS fund ISIN (12 alphanumeric)")
    holdings_import.add_argument("--file", required=True, help="Path to a holdings JSON/CSV file")
    holdings_import.add_argument("--name", help="Fund name")
    holdings_import.add_argument("--as-of", help="Schedule date YYYY-MM-DD")
    holdings_import.add_argument("--adapter", choices=ucits.available_adapters(), default="generic",
                                 help="Local normalization adapter (default: generic)")
    holdings_import.add_argument("--column-map", dest="column_map",
                                 help="JSON object mapping source columns to canonical fields "
                                      "(name/isin/cusip/weight/value/country/category)")
    holdings_import.add_argument("--execute", action="store_true", help="Store the schedule (default is a preview)")

    overlap = subparsers.add_parser(
        "fund-overlap",
        help="Issuer-level overlap between a holdings file (with fund_cik) and 13F managers (read-only)",
    )
    overlap.add_argument("--holdings", required=True, help="Path to a holdings JSON/CSV file")
    overlap.add_argument("--managers", required=True, help="Comma-separated manager CIKs")
    overlap.add_argument("--top", type=int, default=20, help="Reserved: issuer rows to show (1-200)")

    gate = subparsers.add_parser(
        "nport-gate-check",
        help="Measure F33 G2/G3/G4 evidence over funds (read-only; never marks a gate passed)",
    )
    gate.add_argument("--cik", required=True, help="Comma-separated fund CIKs")
    gate.add_argument("--tolerance", type=float, default=1.0, help="Pct-sum tolerance for G2 (default 1.0)")

    report = subparsers.add_parser(
        "nport-gate-report",
        help="Build a stratified F33 gate-evidence report from a discovery query (read-only)",
    )
    report.add_argument("--query", required=True, help="Discovery term (for example a fund family or index)")
    report.add_argument("--sample", type=int, default=6, help="Funds to evaluate (1-10)")
    report.add_argument("--tolerance", type=float, default=1.0, help="Pct-sum tolerance for G2 (default 1.0)")

    collect = subparsers.add_parser(
        "nport-collect",
        help="Preview (default) or capture a fund's N-PORT filings as unreviewed F33 evidence",
    )
    collect.add_argument("--cik", required=True, help="Fund SEC CIK (1-10 digits)")
    collect.add_argument("--start", help="Earliest filing date YYYY-MM-DD")
    collect.add_argument("--end", help="Latest filing date YYYY-MM-DD")
    collect.add_argument("--execute", action="store_true", help="Store the documents (default is a preview)")
    collect.add_argument("--max-filings", type=int, default=None, help="Cap recent filings per fund (1-500)")

    watch_add_parser = subparsers.add_parser(
        "nport-watch-add", help="Add a fund CIK to the F33 watchlist (no collection)"
    )
    watch_add_parser.add_argument("--cik", required=True, help="Fund SEC CIK (1-10 digits)")
    watch_add_parser.add_argument("--label", help="Optional human label")

    watch_remove_parser = subparsers.add_parser(
        "nport-watch-remove", help="Remove a fund CIK from the F33 watchlist"
    )
    watch_remove_parser.add_argument("--cik", required=True, help="Fund SEC CIK (1-10 digits)")

    subparsers.add_parser("nport-watch-list", help="List the F33 watchlist")

    refresh = subparsers.add_parser(
        "nport-refresh", help="Collect every watched F33 fund over a bounded recent window"
    )
    refresh.add_argument("--execute", action="store_true", help="Store documents (default is a dry run)")
    refresh.add_argument("--since-days", type=int, default=None, help="Recent window in days (default from F33 settings)")
    refresh.add_argument("--max-filings", type=int, default=None, help="Cap recent filings per fund (default from F33 settings)")

    config = subparsers.add_parser(
        "nport-config", help="Show or set F33 collection settings (since_days, max_filings)"
    )
    config.add_argument("--since-days", type=int, default=None, help="Set the default recent window in days")
    config.add_argument("--max-filings", type=int, default=None, help="Set the default filings-per-fund cap")

    analysis = subparsers.add_parser(
        "portfolio-analysis",
        help="One cited result: look-through exposure plus issuer-level manager overlap",
    )
    analysis.add_argument("--holdings", required=True, help="Path to a holdings JSON/CSV file (fund_cik marks funds)")
    analysis.add_argument("--managers", help="Comma-separated manager CIKs")
    analysis.add_argument("--as-of", help="ISO-8601 instant with timezone")
    analysis.add_argument("--top", type=int, default=20, help="Issuers to show (1-200)")
    analysis.add_argument("--benchmark", help="Benchmark symbol for risk beta/correlation (F34 prices)")


def run(args, parser):
    if args.command == "portfolio-analysis":
        from ..cli import portfolio_analysis_view

        holdings = load_holdings_file(args.holdings)
        return {
            "source": "F33",
            "state": "research",
            "status": "analysis",
            **portfolio_analysis_view(
                holdings, manager_ciks=args.managers, as_of=args.as_of, top_n=args.top,
                benchmark=getattr(args, "benchmark", None),
            ),
        }
    if args.command == "nport-watch-list":
        return {"source": "F33", "state": "research", "watchlist": list_watchlist("F33")}
    if args.command in {"nport-watch-add", "nport-watch-remove"}:
        cik = str(args.cik)
        if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
            parser.error("--cik must be a positive SEC CIK with 1 to 10 digits")
        if args.command == "nport-watch-add":
            return {"source": "F33", "state": "research", **watch_add("F33", "CIK", cik, args.label)}
        return {"source": "F33", "state": "research", **watch_remove("F33", "CIK", cik)}
    if args.command == "nport-config":
        if args.since_days is None and args.max_filings is None:
            return {"source": "F33", "settings": all_values("F33")}
        changed = []
        if args.since_days is not None:
            changed.append(set_value("F33", "nport.since_days", args.since_days))
        if args.max_filings is not None:
            changed.append(set_value("F33", "nport.max_filings", args.max_filings))
        return {"source": "F33", "changed": changed, "settings": all_values("F33")}
    if args.command == "nport-refresh":
        return nport.refresh_watched(
            execute=args.execute, since_days=args.since_days,
            max_filings=getattr(args, "max_filings", None),
        )
    if args.command == "nport-collect":
        cik = str(args.cik)
        if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
            parser.error("--cik must be a positive SEC CIK with 1 to 10 digits")
        return nport.collect_fund(
            cik, execute=args.execute, start_date=args.start, end_date=args.end,
            max_filings=getattr(args, "max_filings", None),
        )
    if args.command == "nport-gate-report":
        if isinstance(args.sample, bool) or not 1 <= args.sample <= nport_gates.MAX_FUNDS:
            parser.error(f"--sample must be between 1 and {nport_gates.MAX_FUNDS}")
        discovery = nport.search_fund_ciks(args.query, limit=100)
        ciks = [candidate["cik"] for candidate in discovery["candidates"]][:args.sample]
        per_fund = []
        failed = []
        for cik in ciks:
            try:
                schedule = nport.latest_fund_schedule(cik)
                evaluation = nport_gates.evaluate_fund(
                    schedule["parsed"], schedule["filing"], tolerance=args.tolerance
                )
                evaluation["classification"] = nport_gates.classify_fund(
                    schedule["parsed"], tolerance=args.tolerance
                )
                per_fund.append(evaluation)
            except Exception as exc:
                failed.append({"cik": cik, "error": f"{type(exc).__name__}: {exc}"})
        result = {
            "source": "F33",
            "state": "research",
            "status": "gate_report",
            "query": args.query,
            "sample": len(per_fund),
            "funds_failed": failed,
            "per_fund": per_fund,
        }
        if per_fund:
            result["summary"] = nport_gates.summarize(per_fund)
            result["stratified"] = nport_gates.stratified_summary(per_fund)
        return result
    if args.command == "nport-gate-check":
        ciks = [item.strip() for item in str(args.cik).split(",") if item.strip()]
        if not ciks:
            parser.error("--cik must list at least one fund CIK")
        if len(ciks) > nport_gates.MAX_FUNDS:
            parser.error(f"--cik accepts at most {nport_gates.MAX_FUNDS} fund CIKs")
        per_fund = []
        failed = []
        for cik in ciks:
            try:
                schedule = nport.latest_fund_schedule(cik)
                per_fund.append(nport_gates.evaluate_fund(
                    schedule["parsed"], schedule["filing"], tolerance=args.tolerance
                ))
            except Exception as exc:
                failed.append({"cik": cik, "error": f"{type(exc).__name__}: {exc}"})
        result = {
            "source": "F33",
            "state": "research",
            "status": "gate_check",
            "funds_evaluated": len(per_fund),
            "funds_failed": failed,
            "per_fund": per_fund,
        }
        if per_fund:
            result["summary"] = nport_gates.summarize(per_fund)
        return result
    if args.command == "fund-overlap":
        if isinstance(args.top, bool) or not 1 <= args.top <= 200:
            parser.error("--top must be between 1 and 200")
        holdings = load_holdings_file(args.holdings)
        managers = [item.strip() for item in str(args.managers).split(",") if item.strip()]
        schedules: dict = {}
        failed = []
        wanted = sorted({
            str(holding.get("fund_cik"))
            for holding in holdings
            if isinstance(holding, dict) and holding.get("fund_cik")
        })
        for fund_cik in wanted:
            try:
                schedules[fund_cik] = nport.latest_fund_schedule(fund_cik)["parsed"]
            except Exception as exc:  # surface the fund that could not be loaded
                failed.append({"fund_cik": fund_cik, "error": f"{type(exc).__name__}: {exc}"})
        return {
            "source": "F33",
            "state": "research",
            "status": "overlap",
            "funds_loaded": len(schedules),
            "funds_failed": failed,
            **manager_overlap(holdings, schedules, managers),
        }
    if args.command == "fund-holdings-import":
        holdings = load_holdings_file(args.file)
        column_map = None
        raw_map = getattr(args, "column_map", None)
        if raw_map:
            try:
                column_map = json.loads(raw_map)
            except json.JSONDecodeError:
                parser.error("--column-map must be a JSON object string")
            if not isinstance(column_map, dict):
                parser.error("--column-map must be a JSON object string")
        return {
            "state": "research",
            **ucits.import_fund_holdings(
                "ISIN", args.isin, holdings, fund_name=args.name,
                as_of=args.as_of, execute=args.execute,
                adapter=getattr(args, "adapter", "generic"), column_map=column_map,
            ),
        }
    if args.command == "fund-exposure":
        cik = str(args.cik) if getattr(args, "cik", None) else None
        isin = str(args.isin) if getattr(args, "isin", None) else None
        if bool(cik) == bool(isin):
            parser.error("provide exactly one of --cik or --isin")
        if isinstance(args.top, bool) or not 1 <= args.top <= 200:
            parser.error("--top must be between 1 and 200")
        if isin:
            from ..cli import fund_exposure_isin

            return fund_exposure_isin(isin, top_n=args.top)
        return fund_exposure(cik, top_n=args.top, use_captured=getattr(args, "captured", False))
    if args.command == "fund-search":
        if isinstance(args.limit, bool) or not 1 <= args.limit <= 100:
            parser.error("--limit must be between 1 and 100")
        return {
            "source": "F33",
            "state": "research",
            "status": "search",
            **nport.search_fund_ciks(args.query, limit=args.limit),
        }
    if args.command in {"nport-filings", "nport-fund"}:
        cik = str(args.cik)
        if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
            parser.error("--cik must be a positive SEC CIK with 1 to 10 digits")
        submissions = fetch_json(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
        filings = nport.recent_nport_filings(submissions, args.start, args.end)
        result = {"source": "F33", "state": "research", "filings": filings}
        if args.command == "nport-filings" or not args.latest:
            return result
        if isinstance(args.top, bool) or not 1 <= args.top <= 200:
            parser.error("--top must be between 1 and 200")
        if not filings:
            return {**result, "status": "no_filings"}
        url = nport.resolve_schedule_url(cik, filings[-1]["accession"])
        parsed = nport.fetch_and_parse(url)
        return {**result, "status": "preview", "url": url,
                **nport.summarize_nport(parsed, top_n=args.top)}
    if isinstance(args.top, bool) or not 1 <= args.top <= 200:
        parser.error("--top must be between 1 and 200")
    parsed = nport.fetch_and_parse(args.url)
    return {
        "source": "F33",
        "state": "research",
        "status": "preview",
        **nport.summarize_nport(parsed, top_n=args.top),
    }
