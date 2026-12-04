"""Descriptive risk metrics over stored prices (F34).

Deterministic arithmetic on daily closes: returns, volatility, drawdown, Sharpe
and (optionally) beta/correlation against a benchmark. Descriptive only: no
forecast, no target allocation, no buy/sell signal.
"""

from __future__ import annotations

import math

from .evaluation import sharpe_ratio
from .sources import prices as prices_module
from .sources import symbols as symbols_module

DEFAULT_PERIODS_PER_YEAR = 252

PRICE_PROVENANCE_METHOD = (
    "Stored close values are kept exactly as returned by each provider; the "
    "price store does not record a distribution-adjustment policy."
)


class RiskError(ValueError):
    """Raised when a risk request is malformed."""


def returns_from_closes(closes: list[float]) -> list[float]:
    out = []
    for index in range(1, len(closes)):
        previous = closes[index - 1]
        if previous:
            out.append(closes[index] / previous - 1.0)
    return out


def volatility(returns: list[float], periods_per_year: float = DEFAULT_PERIODS_PER_YEAR):
    n = len(returns)
    if n < 2:
        return None
    mean = sum(returns) / n
    variance = sum((value - mean) ** 2 for value in returns) / (n - 1)
    return round(math.sqrt(variance) * math.sqrt(periods_per_year), 8)


def max_drawdown(closes: list[float]) -> float:
    peak = None
    worst = 0.0
    for close in closes:
        peak = close if peak is None or close > peak else peak
        if peak:
            worst = min(worst, close / peak - 1.0)
    return round(worst, 8)


def correlation(first: list[float], second: list[float]):
    n = min(len(first), len(second))
    if n < 2:
        return None
    first, second = first[-n:], second[-n:]
    ma, mb = sum(first) / n, sum(second) / n
    cov = sum((a - ma) * (b - mb) for a, b in zip(first, second)) / n
    va = sum((a - ma) ** 2 for a in first) / n
    vb = sum((b - mb) ** 2 for b in second) / n
    if va == 0 or vb == 0:
        return None
    return round(cov / math.sqrt(va * vb), 8)


def beta(asset_returns: list[float], benchmark_returns: list[float]):
    n = min(len(asset_returns), len(benchmark_returns))
    if n < 2:
        return None
    asset, bench = asset_returns[-n:], benchmark_returns[-n:]
    mb = sum(bench) / n
    var = sum((b - mb) ** 2 for b in bench) / n
    if var == 0:
        return None
    ma = sum(asset) / n
    cov = sum((a - ma) * (b - mb) for a, b in zip(asset, bench)) / n
    return round(cov / var, 8)


def _aligned(series_by_symbol: dict[str, list[tuple[str, float]]]):
    maps = {symbol: {bar_date: close for bar_date, close in series} for symbol, series in series_by_symbol.items()}
    if not maps:
        return [], maps
    dates = set.intersection(*(set(m) for m in maps.values()))
    return sorted(dates), maps


def portfolio_risk(holdings, *, source: str | None = None, start: str | None = None,
                   end: str | None = None, benchmark: str | None = None,
                   periods_per_year: float = DEFAULT_PERIODS_PER_YEAR) -> dict:
    """Descriptive risk metrics for a weighted set of symbols with stored prices."""
    if not isinstance(holdings, list) or not holdings:
        raise RiskError("holdings must be a non-empty list")
    entries: list[tuple[str, float]] = []
    missing: list[str] = []
    declared_total = 0.0
    for holding in holdings:
        if not isinstance(holding, dict):
            raise RiskError("each holding must be an object")
        symbol = holding.get("symbol") or holding.get("ticker")
        if symbol and str(symbol).strip():
            symbol = str(symbol).strip()
        else:
            symbol = None
            identifiers = [
                (value, scheme)
                for value, scheme in ((holding.get("isin"), "ISIN"), (holding.get("cusip"), "CUSIP"))
                if value is not None and str(value).strip()
            ]
            if not identifiers:
                raise RiskError("each holding needs a symbol or ticker")
            for value, scheme in identifiers:
                try:
                    mapping = symbols_module.resolve_symbol(value, scheme=scheme)
                except symbols_module.SymbolError:
                    mapping = None
                if mapping and mapping.get("symbol"):
                    symbol = str(mapping["symbol"]).strip()
                    break
            if not symbol:
                try:
                    declared_total += abs(float(holding.get("weight")))
                except (TypeError, ValueError):
                    pass
                missing.append(str(identifiers[0][0]).strip())
                continue
        weight = holding.get("weight")
        try:
            weight = float(weight)
        except (TypeError, ValueError):
            raise RiskError("each holding needs a numeric weight") from None
        declared_total += abs(weight)
        entries.append((symbol, weight))

    series: dict[str, list[tuple[str, float]]] = {}
    providers_by_symbol: dict[str, set[str]] = {}
    for symbol, _weight in entries:
        stored = prices_module.price_series(symbol, source=source, start=start, end=end)
        if stored:
            series[symbol] = [(row["bar_date"], row["close"]) for row in stored]
            providers_by_symbol[symbol] = {
                str(provider) for provider in (row.get("source") for row in stored) if provider is not None
            }
        else:
            missing.append(symbol)

    present = [(symbol, weight) for symbol, weight in entries if symbol in series]
    total_weight = declared_total or 1.0
    if not present:
        return {
            "source": "F34", "state": "research", "status": "no_data",
            "symbols": [symbol for symbol, _ in entries], "missing": missing,
            "excluded": [],
            "provenance": {}, "price_sources": [], "method": PRICE_PROVENANCE_METHOD,
            "coverage_ratio": 0.0,
            "notice": "Descriptive risk metrics only; not investment advice.",
            "is_recommendation": False,
        }

    # A symbol with a thin or misaligned history can collapse the common window
    # for the whole portfolio. Drop the shortest such symbol and retry, reporting
    # it explicitly, instead of failing the entire calculation.
    excluded: list[dict] = []
    working = {symbol: series[symbol] for symbol, _weight in present}
    while len(working) > 1:
        aligned, _maps = _aligned(working)
        if len(aligned) >= 2:
            break
        victim = min(working, key=lambda name: len(working[name]))
        excluded.append({"symbol": victim, "reason": "insufficient overlapping price history"})
        del working[victim]

    dates, maps = _aligned(working)
    if len(dates) < 2:
        for symbol in working:
            excluded.append({"symbol": symbol, "reason": "insufficient overlapping price history"})
        return {
            "source": "F34", "state": "research", "status": "no_data",
            "symbols": [symbol for symbol, _ in entries], "missing": missing,
            "excluded": excluded,
            "provenance": {}, "price_sources": [], "method": PRICE_PROVENANCE_METHOD,
            "coverage_ratio": 0.0,
            "notice": "Descriptive risk metrics only; not investment advice.",
            "is_recommendation": False,
        }

    included = [(symbol, weight) for symbol, weight in present if symbol in working]
    coverage = round(sum(abs(weight) for _symbol, weight in included) / total_weight, 8)
    included_total = sum(abs(weight) for _symbol, weight in included) or 1.0
    normalized = [(symbol, weight / included_total) for symbol, weight in included]

    portfolio_returns = []
    for index in range(1, len(dates)):
        previous, current = dates[index - 1], dates[index]
        daily = 0.0
        for symbol, weight in normalized:
            c0, c1 = maps[symbol][previous], maps[symbol][current]
            if c0:
                daily += weight * (c1 / c0 - 1.0)
        portfolio_returns.append(daily)

    cumulative = [1.0]
    for value in portfolio_returns:
        cumulative.append(cumulative[-1] * (1.0 + value))

    per_asset = {}
    for symbol, _weight in included:
        closes = [maps[symbol][bar_date] for bar_date in dates]
        per_asset[symbol] = {
            "volatility": volatility(returns_from_closes(closes), periods_per_year),
            "max_drawdown": max_drawdown(closes),
        }

    result: dict = {
        "source": "F34", "state": "research", "status": "ok",
        "symbols": [symbol for symbol, _ in entries],
        "missing": missing,
        "excluded": excluded,
        "provenance": {
            symbol: {
                "providers": sorted(providers_by_symbol.get(symbol, set())),
                "observations": len(dates),
            }
            for symbol, _weight in included
        },
        "price_sources": sorted(
            {provider for symbol, _weight in included for provider in providers_by_symbol.get(symbol, set())}
        ),
        "method": PRICE_PROVENANCE_METHOD,
        "coverage_ratio": coverage,
        "observations": len(portfolio_returns),
        "from": dates[0], "to": dates[-1],
        "portfolio": {
            "total_return": round(cumulative[-1] - 1.0, 8),
            "volatility_annualized": volatility(portfolio_returns, periods_per_year),
            "max_drawdown": max_drawdown(cumulative),
            "sharpe": round(sharpe_ratio(portfolio_returns, periods_per_year), 8) if len(portfolio_returns) > 1 else None,
        },
        "per_asset": per_asset,
        "notice": "Descriptive risk metrics only; not investment advice; no forecast or order.",
        "is_recommendation": False,
    }

    if benchmark:
        bench = prices_module.price_series(benchmark, source=source, start=start, end=end)
        if bench:
            bench_map = {row["bar_date"]: row["close"] for row in bench}
            bench_returns = [
                bench_map[dates[index]] / bench_map[dates[index - 1]] - 1.0
                for index in range(1, len(dates))
                if dates[index] in bench_map and dates[index - 1] in bench_map and bench_map[dates[index - 1]]
            ]
            n = min(len(bench_returns), len(portfolio_returns))
            if n >= 2:
                result["benchmark"] = {
                    "symbol": benchmark,
                    "beta": beta(portfolio_returns[-n:], bench_returns[-n:]),
                    "correlation": correlation(portfolio_returns[-n:], bench_returns[-n:]),
                    "providers": sorted(
                        {str(row.get("source")) for row in bench if row.get("source") is not None}
                    ),
                }
        else:
            result.setdefault("missing", []).append(benchmark)

    return result
