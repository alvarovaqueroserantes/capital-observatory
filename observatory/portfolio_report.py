"""Combined portfolio report: user concentration, disclosed-holding overlap and
point-in-time manager context.

Descriptive and evidence-linked. It records where each number came from and
never converts a 13F holding into a transaction.
"""

from __future__ import annotations

from . import portfolio as portfolio_engine
from . import trends as trends_engine

NOT_ADVICE = (
    "Descriptive report over supplied holdings and public snapshots. Not "
    "investment advice and not a recommendation on its own."
)

LIMITATIONS = [
    "13F evidence is an unreviewed, delayed (up to 45 days after quarter-end) "
    "long-only snapshot; overlap is exposure comparison, not a trade or a forecast.",
    "Identifier matching can miss or mispair securities.",
]


def build_report(
    holdings,
    *,
    cik: str | None = None,
    as_of=None,
    max_filings: int = 8,
    top_n: int = 5,
) -> dict:
    positions = portfolio_engine.normalize_holdings(holdings)
    weights = {item["key"]: item["weight"] for item in positions}
    concentration = portfolio_engine.concentration(weights, top_n=top_n)
    report: dict = {
        "concentration": concentration,
        "positions": positions,
        "narrative": [
            f"Supplied portfolio has {concentration['holdings']} holdings; "
            f"effective-N is {concentration['effective_n']} and top-{top_n} weight "
            f"is {concentration[f'top{top_n}_weight']}."
        ],
        "notice": NOT_ADVICE,
        "limitations": LIMITATIONS,
        "is_recommendation": False,
    }
    if cik is None:
        return report

    try:
        fund = portfolio_engine.fund_holdings_from_captured_13f(cik, as_of=as_of)
        fund_weights = {item["key"]: item["weight"] for item in fund["holdings"]}
        report["overlap"] = portfolio_engine.overlap(weights, fund_weights)
        report["fund_source"] = fund["holdings_source"]
        report["narrative"].append(
            f"Overlap with the captured 13F of CIK {int(cik)} is "
            f"{report['overlap']['weight_overlap']} (coverage "
            f"{report['overlap']['coverage_ratio']})."
        )
    except portfolio_engine.PortfolioInputError:
        report["overlap"] = None
        report["narrative"].append(
            f"No captured 13F holdings were available for CIK {int(cik)} to compare."
        )

    trend = trends_engine.manager_trend(cik, as_of=as_of, max_filings=max_filings, top_n=top_n)
    report["manager_trend"] = trend
    if trend["periods"]:
        latest = trend["periods"][-1]
        report["narrative"].append(
            f"Latest captured 13F period is {latest['period_end_at']} with "
            f"{latest['feature']['positions']} positions."
        )
    return report
