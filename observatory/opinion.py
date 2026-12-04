"""Evidence-bound opinion and recommendation layer.

The owner has authorized this tool to express opinions and recommendations for
**personal, private use**. Every opinion must still be bound to assembled
evidence: it cites evidence ids, states its method, confidence, assumptions and
limitations, and never invents a filing fact. A deterministic rule-based
synthesizer is the default; an optional LLM hook may draft the opinion but its
cited evidence ids are validated against the bundle and rejected if unknown.
"""

from __future__ import annotations

import json

from . import instruments
from . import portfolio as portfolio_engine
from . import trends as trends_engine
from .storage import connect

PERSONAL_USE_NOTICE = (
    "Opinion for the owner's personal, private use. Not a solicitation or "
    "third-party investment advice, and no order is executed. Every claim is "
    "bound to the cited evidence; verify the underlying filing before acting."
)


def _source_status(conn) -> list[dict]:
    rows = conn.execute(
        """SELECT r.source_id, r.name, r.state, s.status
           FROM source_registry r JOIN source_status s USING(source_id)
           ORDER BY r.source_id"""
    ).fetchall()
    return [
        {"source_id": row[0], "name": row[1], "state": row[2], "status": row[3]}
        for row in rows
    ]


def assemble_evidence(
    question: str,
    *,
    cik: str | None = None,
    portfolio_holdings: list[dict] | None = None,
    as_of=None,
    max_filings: int = 8,
) -> dict:
    """Collect the citable evidence an opinion may reference. Read-only."""
    if not question or not str(question).strip():
        raise ValueError("question is required")
    refs: list[dict] = []
    limitations: list[str] = []

    with connect() as conn:
        status = _source_status(conn)

    evidencias: dict = {"question": str(question).strip(), "as_of": as_of}

    if cik is not None:
        trend = trends_engine.manager_trend(cik, as_of=as_of, max_filings=max_filings)
        evidencias["manager_trend"] = trend
        for period in trend["periods"]:
            refs.append({
                "id": f"trend:{trend['cik']}:{period['period_end_at']}",
                "kind": "13f_snapshot",
                "source_id": "F01",
                "as_of": str(period["public_at"]),
                "url": period["original_url"],
            })
        if not trend["periods"]:
            limitations.append("no captured 13F snapshots were available for this CIK")

    if portfolio_holdings is not None:
        positions = portfolio_engine.normalize_holdings(portfolio_holdings)
        weights = {item["key"]: item["weight"] for item in positions}
        concentration = portfolio_engine.concentration(weights)
        portfolio_block: dict = {"concentration": concentration, "positions": positions}
        refs.append({"id": "portfolio:concentration", "kind": "user_portfolio", "source_id": "USER"})
        try:
            resolution = instruments.resolve_holdings(portfolio_holdings)
        except (instruments.InstrumentError, RuntimeError, KeyError):
            resolution = {
                "resolved": [], "unmatched": [],
                "counts": {"identifiers": len(positions), "resolved": 0, "unmatched": 0},
                "error": "instrument resolution unavailable in this environment",
            }
            limitations.append("instrument resolution was unavailable; holdings were not matched to captured entities")
        portfolio_block["resolution"] = resolution
        for item in resolution.get("resolved", []):
            refs.append({
                "id": f"entity:{item['entity_id']}", "kind": "entity",
                "source_id": item["coverage"].get("cik") or None,
                "name": item.get("entity_name"),
            })
            latest = (item["coverage"].get("filings") or {}).get("latest")
            if latest and latest.get("accession"):
                refs.append({
                    "id": f"filing:{latest['accession']}", "kind": "filing",
                    "source_id": "F01/F02", "url": latest.get("url"),
                    "as_of": str(latest.get("public_at")),
                })
            if (item["coverage"].get("leads") or {}).get("count"):
                refs.append({
                    "id": f"entity-leads:{item['entity_id']}", "kind": "community_lead_link",
                    "source_id": "F32",
                })
        if cik is not None:
            try:
                fund = portfolio_engine.fund_holdings_from_captured_13f(cik, as_of=as_of)
                fund_weights = {item["key"]: item["weight"] for item in fund["holdings"]}
                result = portfolio_engine.overlap(weights, fund_weights)
                portfolio_block["overlap"] = result
                portfolio_block["fund_source"] = fund["holdings_source"]
                refs.append({
                    "id": "portfolio:overlap",
                    "kind": "13f_overlap",
                    "source_id": "F01",
                    "as_of": str(as_of) if as_of else None,
                })
            except portfolio_engine.PortfolioInputError:
                limitations.append("no captured 13F holdings were available to compute overlap")
        evidencias["portfolio"] = portfolio_block

    evidencias["source_status"] = status
    for item in status:
        refs.append({"id": f"status:{item['source_id']}", "kind": "source_status", "source_id": item["source_id"]})
    evidencias["evidence_refs"] = refs
    evidencias["limitations"] = limitations
    return evidencias


_OVERLAP_STANCE = (
    (0.5, "meaningful alignment with the disclosed snapshot"),
    (0.2, "partial alignment with the disclosed snapshot"),
    (0.0, "limited alignment with the disclosed snapshot"),
)


def _deterministic_opinion(evidence: dict) -> dict:
    ref_ids = {ref["id"] for ref in evidence["evidence_refs"]}
    findings: list[str] = []
    confidence = 0.5
    stance = "insufficient evidence"

    trend = evidence.get("manager_trend")
    if trend and trend["periods"]:
        latest = trend["periods"][-1]
        feature = latest["feature"]
        findings.append(
            f"Latest captured 13F for CIK {trend['cik']} is {latest['period_end_at']} "
            f"with {feature['positions']} positions and effective-N {feature['effective_n']}."
        )
        change = latest.get("change_vs_previous")
        if change:
            findings.append(
                f"Versus the prior snapshot: {len(change['new_positions'])} new, "
                f"{len(change['exited_positions'])} exited, {len(change['increased'])} increased, "
                f"{len(change['decreased'])} decreased."
            )
        confidence = 0.6

    portfolio_block = evidence.get("portfolio")
    if portfolio_block:
        conc = portfolio_block["concentration"]
        findings.append(
            f"Supplied portfolio: {conc['holdings']} holdings, effective-N {conc['effective_n']}, "
            f"top-5 weight {conc['top5_weight']}."
        )
        resolution = portfolio_block.get("resolution") or {}
        resolved = resolution.get("resolved") or []
        unmatched = resolution.get("unmatched") or []
        for item in resolved:
            coverage = item.get("coverage") or {}
            filings = coverage.get("filings") or {}
            leads = (coverage.get("leads") or {}).get("count", 0)
            label = item.get("label")
            pct = round(item["weight"] * 100, 2)
            if filings.get("count"):
                latest = filings.get("latest") or {}
                findings.append(
                    f"{label} ({pct}% of the portfolio) matched {item['match_type']} -> "
                    f"{item.get('entity_name')}; captured evidence: {filings['count']} SEC filing "
                    f"version(s) (latest {latest.get('accession')}, public {latest.get('public_at')}) "
                    f"and {leads} linked lead(s)."
                )
            else:
                findings.append(
                    f"{label} ({pct}% of the portfolio) matched {item['match_type']} -> "
                    f"{item.get('entity_name')}, but there are no captured SEC filing versions; "
                    f"{leads} linked lead(s)."
                )
        if unmatched:
            findings.append(
                "No captured entity matched for: "
                + "; ".join(f"{u.get('label')} ({u.get('reason')})" for u in unmatched)
                + ". Registered funds such as UCITS have no SEC look-through here."
            )
        if resolved:
            stance = "partial evidence coverage across the portfolio"
            confidence = max(confidence, 0.55)
        overlap = portfolio_block.get("overlap")
        if overlap:
            weight = overlap["weight_overlap"]
            coverage = overlap["coverage_ratio"]
            for threshold, label in _OVERLAP_STANCE:
                if weight >= threshold:
                    stance = label
                    break
            findings.append(
                f"Overlap with the manager's disclosed snapshot is {weight} "
                f"(coverage {coverage}); this is a reported-holdings overlap, not a transaction."
            )
            confidence = round(0.4 + 0.5 * coverage, 4)
        elif not resolved:
            stance = "portfolio assessed without a manager comparison"

    return {
        "method": "deterministic",
        "is_recommendation": True,
        "stance": stance,
        "confidence": confidence,
        "findings": findings,
        "assumptions": [
            "13F figures are quarter-end snapshots filed up to 45 days later.",
            "Input weights are the user's own and are taken at face value.",
        ],
        "limitations": evidence.get("limitations", []) + [
            "Unreviewed local evidence; identifier matching can miss or mispair securities.",
        ],
        "evidence_ref_ids": sorted(ref_ids),
        "notice": PERSONAL_USE_NOTICE,
    }


def synthesize_opinion(evidence: dict, llm=None) -> dict:
    """Produce an opinion; validate any LLM citations against the evidence bundle."""
    if not isinstance(evidence, dict) or "evidence_refs" not in evidence:
        raise ValueError("evidence bundle is malformed")
    if llm is None:
        return _deterministic_opinion(evidence)

    ref_ids = {ref["id"] for ref in evidence["evidence_refs"]}
    prompt = (
        "You are an evidence-bound research analyst. Using ONLY the JSON evidence "
        "below, return a JSON object with keys: stance (string), confidence (0-1), "
        "findings (list of strings), assumptions (list), limitations (list), "
        "evidence_ref_ids (list of ids that appear in evidence.evidence_refs). "
        "Do not invent facts or ids.\n\nEVIDENCE:\n" + json.dumps(evidence, default=str)
    )
    raw = llm(prompt)
    try:
        parsed = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        raise ValueError("LLM opinion was not valid JSON") from None
    cited = set(parsed.get("evidence_ref_ids") or [])
    unknown = cited - ref_ids
    if unknown:
        raise ValueError(f"LLM opinion cited unknown evidence ids: {sorted(unknown)}")
    return {
        "method": "llm",
        "is_recommendation": True,
        "stance": str(parsed.get("stance") or ""),
        "confidence": parsed.get("confidence"),
        "findings": list(parsed.get("findings") or []),
        "assumptions": list(parsed.get("assumptions") or []),
        "limitations": list(parsed.get("limitations") or []),
        "evidence_ref_ids": sorted(cited),
        "notice": PERSONAL_USE_NOTICE,
    }
