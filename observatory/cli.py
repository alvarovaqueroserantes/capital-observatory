"""Local research and evidence operations for Codex tasks and human review."""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime

from .storage import connect, migrate
from . import exposure
from . import instruments
from . import portfolio as portfolio_engine
from . import risk
from .form4 import collect_form4
from .sources.nport import NportError
from .form13f import backfill_approved_13f, collect_form13f
from .form345 import backfill_approved_f02
from .r03_import import import_r03_13f_sample, import_r03_form345_sample
from .commands import command_map, iter_command_modules


SEC_SAMPLE_SOURCE_IDS = {"F01", "F02"}
SOURCE_PROFILE_IDS = {"F01", "F02", "F05", "F06", "F07", "F19", "F28", "F33", "F34", "F35"}


def _source_health(state, status, last_checked, last_success) -> str:
    """Derive a truthful health label so a never-run source is not read as covered."""
    if status == "running":
        return "running"
    if last_checked is None and last_success is None:
        return "never_run"
    if status == "failed":
        return "failed"
    if last_success is not None:
        return "ok"
    return "unverified"


def status() -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """SELECT r.source_id,r.name,r.state,s.status,s.last_checked_at,
                      s.last_success_at,s.incident
               FROM source_registry r JOIN source_status s USING(source_id)
               ORDER BY r.source_id"""
        ).fetchall()
    records = []
    for row in rows:
        record = dict(zip(("source_id", "name", "state", "status", "last_checked_at",
                           "last_success_at", "incident"), row))
        record["health"] = _source_health(
            record["state"], record["status"], record["last_checked_at"], record["last_success_at"]
        )
        records.append(record)
    return records


def source_profile(source_id: str) -> dict:
    """Return registry, rights-gate, and local-record metadata for a known source."""
    if source_id not in SOURCE_PROFILE_IDS:
        raise ValueError("source_id must be one of F01, F02, F05, F06, F07, F19, F28, F33, F34, or F35")
    with connect() as conn:
        row = conn.execute(
            """SELECT r.source_id,r.name,r.authority_url,r.jurisdiction,r.state,
                      r.access_method,r.rights_storage,r.rights_display,
                      r.rights_redistribution,r.cadence,r.rate_limit,
                      r.amendment_signal,r.history_window,r.scope_note,r.cost_note,
                      r.gates,r.updated_at,s.status,s.last_checked_at,
                      s.last_success_at,s.last_publication_at,s.incident,
                      COUNT(DISTINCT d.document_id),
                      COUNT(DISTINCT dv.document_version_id),
                      COUNT(DISTINCT o.observation_id)
               FROM source_registry r
               JOIN source_status s USING(source_id)
               LEFT JOIN document d ON d.source_id=r.source_id
               LEFT JOIN document_version dv USING(document_id)
               LEFT JOIN observation o USING(document_version_id)
               WHERE r.source_id=%s
               GROUP BY r.source_id,s.source_id""",
            (source_id,),
        ).fetchone()
    if row is None:
        raise RuntimeError("source profile is unavailable")
    names = (
        "source_id", "name", "authority_url", "jurisdiction", "state",
        "access_method", "rights_storage", "rights_display", "rights_redistribution",
        "cadence", "rate_limit", "amendment_signal", "history_window", "scope_note",
        "cost_note", "gates", "updated_at", "status", "last_checked_at",
        "last_success_at", "last_publication_at", "incident", "stored_documents",
        "stored_document_versions", "stored_observations",
    )
    return {
        **dict(zip(names, row)),
        "coverage_scope": "source registry and local captured-record counts only; not proof of source completeness or operational collection",
    }


def resolve_instruments(identifiers, limit: int = 20) -> dict:
    """Resolve supplied instruments to captured entities (read-only, no network)."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50")
    if isinstance(identifiers, str):
        try:
            identifiers = json.loads(identifiers)
        except json.JSONDecodeError:
            identifiers = [identifiers]
    if not isinstance(identifiers, list) or not identifiers:
        raise ValueError("identifiers must be a non-empty list")
    if len(identifiers) > 50:
        raise ValueError("at most 50 identifiers are allowed")
    result = instruments.resolve_identifiers(identifiers)
    return {
        **result,
        "resolved": result["resolved"][:limit],
        "unmatched": result["unmatched"][:limit],
        "limit": limit,
    }


def resolve_symbol_view(identifier, scheme: str = "ISIN", provider=None) -> dict:
    """Resolve an identifier to a price symbol: stored mapping first, then OpenFIGI (read-only)."""
    from .sources import symbols as symbols_module

    if not identifier or not str(identifier).strip():
        raise ValueError("identifier is required")
    scheme_value = str(scheme).strip().upper() if scheme is not None and str(scheme).strip() else "ISIN"
    if scheme_value not in symbols_module.SCHEMES:
        raise ValueError(f"scheme must be one of {sorted(symbols_module.SCHEMES)}")
    provider_value = str(provider).strip().lower() if provider is not None and str(provider).strip() else None
    stored = symbols_module.resolve_symbol(identifier, scheme=scheme_value, provider=provider_value)
    provider_name = provider_value or symbols_module.DEFAULT_PROVIDER
    candidates: list[dict] = []
    lookup_error = None
    if scheme_value in symbols_module.ID_TYPE_BY_SCHEME:
        try:
            candidates = symbols_module.lookup_openfigi(identifier, scheme=scheme_value)
        except symbols_module.SymbolError as exc:
            lookup_error = str(exc)
    provider_candidates: list[dict] = []
    provider_error = None
    if provider_name == "yahoo":
        try:
            provider_candidates = symbols_module.lookup_yahoo_symbol(identifier)
        except symbols_module.SymbolError as exc:
            provider_error = str(exc)
    if stored is not None:
        symbol, symbol_source, status = stored["symbol"], "stored", "stored"
    elif provider_candidates and provider_candidates[0].get("symbol"):
        symbol, symbol_source, status = provider_candidates[0]["symbol"], "provider", "proposed"
    elif candidates and candidates[0].get("ticker"):
        symbol, symbol_source, status = candidates[0]["ticker"], "openfigi", "proposed"
    else:
        symbol, symbol_source, status = None, None, "unmatched"
    result = {
        "source": "F34",
        "state": "research",
        "status": status,
        "scheme": scheme_value,
        "identifier": str(identifier).strip().upper(),
        "symbol": symbol,
        "symbol_source": symbol_source,
        "provider": provider_name,
        "stored": stored,
        "provider_candidates": provider_candidates,
        "candidates": candidates,
        "scope": (
            "a proposed price symbol is a provider key, not a validated feed; F34 is "
            "research-only and a candidate may not resolve at the price provider"
        ),
    }
    if lookup_error is not None:
        result["lookup_error"] = lookup_error
    if provider_error is not None:
        result["provider_error"] = provider_error
    return result


def manager_overlap(holdings, manager_ciks, as_of=None, max_managers: int = 5) -> dict:
    """Descriptive overlap between user holdings and several captured 13F managers."""
    if isinstance(as_of, str):
        try:
            as_of = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("as_of must be an ISO-8601 instant with a timezone") from None
    if as_of is not None and (as_of.tzinfo is None or as_of.utcoffset() is None):
        raise ValueError("as_of must include a timezone")
    return portfolio_engine.multi_manager_overlap(
        holdings, manager_ciks, as_of=as_of, max_managers=max_managers
    )


def fund_exposure_view(cik, top_n: int = 20) -> dict:
    """Look through a fund's latest N-PORT schedule to issuer/country/category exposure."""
    if not re.fullmatch(r"[0-9]{1,10}", str(cik)) or int(cik) == 0:
        raise ValueError("cik must be a positive SEC CIK with 1 to 10 digits")
    if isinstance(top_n, bool) or not isinstance(top_n, int) or not 1 <= top_n <= 200:
        raise ValueError("top_n must be between 1 and 200")
    try:
        return exposure.fund_exposure(str(cik), top_n=top_n, use_captured=True)
    except (NportError, RuntimeError, KeyError):
        return exposure.fund_exposure(str(cik), top_n=top_n)


def portfolio_risk_view(holdings, source=None, start=None, end=None, benchmark=None) -> dict:
    """Descriptive risk metrics over stored prices (F34)."""
    if not isinstance(holdings, list) or not holdings:
        raise ValueError("holdings must be a non-empty list")
    return risk.portfolio_risk(holdings, source=source, start=start, end=end, benchmark=benchmark)


def fund_exposure_isin(isin, top_n: int = 20) -> dict:
    """Look through a stored European/UCITS fund-holdings schedule by ISIN (F35)."""
    if not isin or not str(isin).strip():
        raise ValueError("isin is required")
    if isinstance(top_n, bool) or not isinstance(top_n, int) or not 1 <= top_n <= 200:
        raise ValueError("top_n must be between 1 and 200")
    return exposure.fund_exposure_identifier("ISIN", str(isin).strip().upper(), top_n=top_n)


def portfolio_analysis_view(holdings, manager_ciks=None, as_of=None, top_n: int = 20,
                            benchmark=None) -> dict:
    """One cited result: look-through exposure plus issuer-level manager overlap."""
    if not isinstance(holdings, list) or not holdings:
        raise ValueError("holdings must be a non-empty list")
    if isinstance(top_n, bool) or not isinstance(top_n, int) or not 1 <= top_n <= 200:
        raise ValueError("top_n must be between 1 and 200")
    if isinstance(manager_ciks, str):
        manager_ciks = [item.strip() for item in manager_ciks.split(",") if item.strip()]
    as_of_dt = None
    if as_of is not None:
        if isinstance(as_of, str):
            try:
                as_of_dt = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
            except ValueError:
                raise ValueError("as_of must be an ISO-8601 instant with a timezone") from None
        else:
            as_of_dt = as_of
        if as_of_dt.tzinfo is None or as_of_dt.utcoffset() is None:
            raise ValueError("as_of must include a timezone")

    from .sources import nport as nport_module
    from .sources import ucits as ucits_module

    schedules: dict = {}
    for holding in holdings:
        if not isinstance(holding, dict):
            continue
        fund_cik = str(holding.get("fund_cik") or "").strip()
        if fund_cik and fund_cik not in schedules:
            try:
                schedules[fund_cik] = nport_module.captured_fund_schedule(fund_cik, as_of=as_of_dt)
            except Exception:
                try:
                    schedules[fund_cik] = nport_module.latest_fund_schedule(fund_cik)["parsed"]
                except Exception:
                    pass
        for field in ("fund_isin", "fund_id", "isin"):
            identifier = str(holding.get(field) or "").strip().upper()
            if identifier and identifier not in schedules:
                try:
                    schedules[identifier] = ucits_module.fund_schedule("ISIN", identifier)
                except Exception:
                    pass
    return exposure.portfolio_analysis(
        holdings, manager_ciks=manager_ciks or None, fund_schedules=schedules,
        as_of=as_of_dt, top_n=top_n, benchmark=benchmark,
    )


def events_as_of(cut: datetime) -> list[dict]:
    """Only approved versions demonstrably available by the requested time."""
    with connect() as conn:
        rows = conn.execute(
            """SELECT e.event_id,e.event_kind,e.economic_at,e.period_end_at,
                      v.event_version_id,v.facts,v.available_at
               FROM economic_event e
               JOIN LATERAL (
                 SELECT * FROM event_version v
                 WHERE v.event_id=e.event_id AND v.review_status='approved'
                   AND v.available_at IS NOT NULL AND v.available_at <= %s
                   AND (v.superseded_at IS NULL OR v.superseded_at > %s)
                 ORDER BY v.version_number DESC LIMIT 1
               ) v ON true ORDER BY v.available_at DESC LIMIT 100""",
            (cut, cut),
        ).fetchall()
    return [dict(zip(("event_id", "event_kind", "economic_at", "period_end_at",
                      "event_version_id", "facts", "available_at"), row)) for row in rows]


def evidence_as_of(cut: datetime, limit: int = 100, offset: int = 0) -> list[dict]:
    """List bounded F01/F02 SEC evidence available by the requested instant."""
    if cut.tzinfo is None or cut.utcoffset() is None:
        raise ValueError("timestamp must include timezone")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 101:
        raise ValueError("limit must be between 1 and 101")
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 100_000:
        raise ValueError("offset must be between 0 and 100000")
    with connect() as conn:
        rows = conn.execute(
            """SELECT d.source_id,d.native_id,d.canonical_url,dv.sha256,dv.filed_at,
                      dv.filed_time_precision,dv.public_at,dv.public_time_precision,
                      dv.period_end_at,dv.period_end_precision,
                      COUNT(o.observation_id),
                      COALESCE(BOOL_OR('unreviewed_sample'=ANY(o.error_flags)),false)
               FROM document d
               JOIN document_version dv USING(document_id)
               LEFT JOIN observation o USING(document_version_id)
               WHERE d.source_id IN ('F01','F02')
                 AND dv.public_at IS NOT NULL AND dv.public_at <= %s
                 AND dv.public_time_precision <> 'unknown'
               GROUP BY d.source_id,d.native_id,d.canonical_url,dv.sha256,dv.filed_at,
                        dv.filed_time_precision,dv.public_at,dv.public_time_precision,
                        dv.period_end_at,dv.period_end_precision
               ORDER BY dv.public_at DESC,d.source_id,d.native_id,d.canonical_url,dv.sha256,
                        dv.filed_at,dv.filed_time_precision,dv.public_time_precision,
                        dv.period_end_at,dv.period_end_precision LIMIT %s OFFSET %s""",
            (cut, limit, offset),
        ).fetchall()
    names = ("source_id", "native_id", "original_url", "sha256", "filed_at",
             "filed_time_precision", "available_at", "public_time_precision",
             "period_end_at", "period_end_precision", "observation_count",
             "contains_unreviewed_sample")
    return [dict(zip(names, row)) for row in rows]


def filing_evidence(accession: str, limit: int = 100, offset: int = 0) -> dict:
    """Read bounded first-party sample observations for one filing accession."""
    if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
        raise ValueError("Invalid SEC accession format")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 250:
        raise ValueError("limit must be between 1 and 250")
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 100_000:
        raise ValueError("offset must be between 0 and 100000")
    evidence_scope = """FROM document d
               JOIN document_version dv USING(document_id)
               JOIN observation o USING(document_version_id)
               WHERE d.source_id IN ('F01','F02')
               AND (d.native_id=%s OR d.native_id LIKE %s)
               AND (o.parser_version LIKE 'sec-form4-xml-%%'
                      OR o.parser_version LIKE 'sec-form345-xml-%%'
                      OR o.parser_version LIKE 'sec-13f-info-table-xml-%%'
                      OR o.parser_version LIKE 'r03-sec-ownership-disclosures-%%'
                      OR o.parser_version LIKE 'r03-sec-form345-%%')"""
    accession_params = (accession, accession + ":%")
    with connect() as conn:
        rows = conn.execute(
            """SELECT d.source_id,d.native_id,d.canonical_url,dv.sha256,dv.filed_at,
                      dv.filed_time_precision,dv.public_at,dv.public_time_precision,
                      dv.period_end_at,dv.period_end_precision,o.source_location,o.field_name,
                      o.literal_value,o.parsed_value,o.parser_version,o.error_flags,
                      COUNT(*) OVER() AS total_observations """ + evidence_scope + """
               ORDER BY d.native_id,dv.document_version_id,o.source_location,o.observation_id
               LIMIT %s OFFSET %s""",
            (*accession_params, limit, offset),
        ).fetchall()
        if rows:
            total = rows[0][-1]
        else:
            # A window count has no row to carry its value when offset is past the end.
            count_row = conn.execute(
                "SELECT COUNT(*) " + evidence_scope,
                accession_params,
            ).fetchone()
            total = count_row[0] if count_row else 0
    names = ("source_id", "accession", "original_url", "sha256", "filed_at",
             "filed_time_precision", "available_at", "public_time_precision",
             "period_end_at", "period_end_precision", "source_location", "field_name",
             "literal_value", "parsed_value", "parser_version", "review_flags")
    observations = [dict(zip(names, row[:-1])) for row in rows]
    next_offset = offset + len(observations) if offset + len(observations) < total else None
    return {
        "observations": observations,
        "total_observations": total,
        "page_offset": offset,
        "returned_observations": len(observations),
        "next_offset": next_offset,
        "truncated": next_offset is not None,
    }


def _validate_sample_source(source_id: str) -> None:
    if source_id not in SEC_SAMPLE_SOURCE_IDS:
        raise ValueError("source_id must be F01 or F02")


def history_coverage(source_id: str) -> dict:
    """Describe records stored locally without implying operational source coverage."""
    _validate_sample_source(source_id)
    with connect() as conn:
        row = conn.execute(
            """SELECT r.source_id,r.name,r.state,s.status,
                      COUNT(DISTINCT d.document_id),
                      COUNT(DISTINCT dv.document_version_id),
                      COUNT(DISTINCT o.observation_id),
                      COUNT(DISTINCT CASE
                          WHEN 'unreviewed_sample'=ANY(o.error_flags)
                          THEN dv.document_version_id END),
                      MIN(dv.filed_at),MAX(dv.filed_at),
                      MIN(dv.public_at),MAX(dv.public_at),
                      MIN(dv.period_end_at),MAX(dv.period_end_at),
                      (SELECT COUNT(*) FROM ingestion_run ir
                        WHERE ir.source_id=r.source_id AND ir.status='skipped'
                          AND LEFT(ir.error_text,15)='scope_excluded:')
               FROM source_registry r
               JOIN source_status s USING(source_id)
               LEFT JOIN document d ON d.source_id=r.source_id
               LEFT JOIN document_version dv USING(document_id)
               LEFT JOIN observation o USING(document_version_id)
               WHERE r.source_id=%s
               GROUP BY r.source_id,r.name,r.state,s.status""",
            (source_id,),
        ).fetchone()
    if row is None:
        raise RuntimeError("source status is unavailable for the requested source")
    names = (
        "source_id", "name", "state", "status", "stored_documents",
        "stored_document_versions", "stored_observations", "unreviewed_versions",
        "first_filed_at", "last_filed_at", "first_available_at", "last_available_at",
        "first_period_end_at", "last_period_end_at", "scope_excluded_filings",
    )
    return {
        **dict(zip(names, row)),
        "coverage_scope": "records captured in the local database; not operational source coverage",
    }


def search_filing_evidence(
    source_id: str,
    cik: str | None = None,
    available_from: datetime | None = None,
    available_through: datetime | None = None,
    limit: int = 25,
) -> dict:
    """Search bounded metadata for captured F01/F02 filing versions."""
    _validate_sample_source(source_id)
    if cik is not None:
        if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
            raise ValueError("cik must be a positive SEC CIK with 1 to 10 digits")
        cik = str(int(cik))
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    for name, value in (("available_from", available_from), ("available_through", available_through)):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError(f"{name} must include a timezone")
    if (
        available_from is not None
        and available_through is not None
        and available_from > available_through
    ):
        raise ValueError("available_from must not be later than available_through")

    cik_pattern = f"%/data/{cik}/%" if cik is not None else None
    with connect() as conn:
        rows = conn.execute(
            """WITH matched AS (
                 SELECT d.source_id,d.native_id,d.canonical_url,dv.sha256,dv.filed_at,
                        dv.filed_time_precision,dv.public_at,dv.public_time_precision,
                        dv.period_end_at,dv.period_end_precision,
                        COUNT(DISTINCT o.observation_id) AS observation_count,
                        COALESCE(BOOL_OR('unreviewed_sample'=ANY(o.error_flags)),false)
                          AS contains_unreviewed_sample
                 FROM document d
                 JOIN document_version dv USING(document_id)
                 LEFT JOIN observation o USING(document_version_id)
                 WHERE d.source_id=%s
                   AND (%s::text IS NULL OR d.canonical_url LIKE %s)
                   AND (%s::timestamptz IS NULL OR dv.public_at >= %s)
                   AND (%s::timestamptz IS NULL OR dv.public_at <= %s)
                 GROUP BY d.source_id,d.native_id,d.canonical_url,dv.sha256,dv.filed_at,
                          dv.filed_time_precision,dv.public_at,dv.public_time_precision,
                          dv.period_end_at,dv.period_end_precision,dv.document_version_id
               )
               SELECT *,COUNT(*) OVER() AS total_records FROM matched
               ORDER BY public_at DESC NULLS LAST,filed_at DESC NULLS LAST,native_id,sha256
               LIMIT %s""",
            (
                source_id, cik, cik_pattern,
                available_from, available_from,
                available_through, available_through,
                limit,
            ),
        ).fetchall()
    names = (
        "source_id", "accession", "original_url", "sha256", "filed_at",
        "filed_time_precision", "available_at", "public_time_precision",
        "period_end_at", "period_end_precision", "observation_count",
        "contains_unreviewed_sample",
    )
    total = rows[0][-1] if rows else 0
    records = [dict(zip(names, row[:-1])) for row in rows]
    return {
        "source_id": source_id,
        "cik_filter": cik,
        "available_from": available_from,
        "available_through": available_through,
        "total_matching_versions": total,
        "returned_versions": len(records),
        "truncated": total > len(records),
        "coverage_scope": "captured filing versions only; results do not establish complete source coverage",
        "records": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Capital Observatory local research and evidence operations")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    asof = sub.add_parser("events-as-of")
    asof.add_argument("timestamp", help="ISO-8601 timestamp with timezone")
    sample = sub.add_parser("sample-form4", help="Capture one SEC Form 4/4/A as unreviewed evidence")
    sample.add_argument("cik", help="Issuer CIK, 1 to 10 digits")
    sample.add_argument("--accession", help="Capture this filing instead of the latest Form 4")
    sample_13f = sub.add_parser("sample-form13f", help="Capture one SEC 13F-HR as unreviewed evidence")
    sample_13f.add_argument("cik", help="Manager CIK, 1 to 10 digits")
    sample_13f.add_argument("--accession", help="Capture this filing instead of the latest 13F-HR")
    history_13f = sub.add_parser(
        "backfill-approved-13f",
        help="Dry-run or resumably capture approved F01 manager filings from the XML-era history",
    )
    history_13f.add_argument("--since", required=True, help="First filing date (YYYY-MM-DD; not before 2013-07-01)")
    history_13f.add_argument("--through", required=True, help="Last filing date (YYYY-MM-DD)")
    history_13f.add_argument("--batch-size", type=int, default=25, help="Maximum filings per run (1 to 100)")
    history_13f.add_argument("--execute", action="store_true", help="Fetch and store originals; default is a no-write dry run")
    history_f02 = sub.add_parser(
        "backfill-approved-f02",
        help="Dry-run or resumably capture approved SEC Forms 3/4/5 issuer filings",
    )
    history_f02.add_argument("--since", required=True, help="First filing date (YYYY-MM-DD; not before 2006-01-01)")
    history_f02.add_argument("--through", required=True, help="Last filing date (YYYY-MM-DD)")
    history_f02.add_argument("--batch-size", type=int, default=100, help="Maximum filings per run (1 to 2000)")
    history_f02.add_argument("--execute", action="store_true", help="Fetch and store originals; default is a no-write dry run")
    r03_sample = sub.add_parser("import-r03-13f", help="Import one R03 13F filing after SEC-original capture")
    r03_sample.add_argument("archive", help="Path to the retained official SEC ZIP")
    r03_sample.add_argument("accession", help="SEC filing accession to import")
    r03_sample.add_argument("--window", required=True, help="SEC data-set window label")
    r03_form345 = sub.add_parser("import-r03-form345",
                                 help="Import one R03 Form 4 filing after SEC-original capture")
    r03_form345.add_argument("archive", help="Path to the retained official SEC ZIP")
    r03_form345.add_argument("accession", help="SEC filing accession to import")
    r03_form345.add_argument("--window", required=True, help="SEC Form 3/4/5 data-set label")
    evidence = sub.add_parser("filing-evidence", help="Read one captured Form 4 or 13F and its source evidence")
    evidence.add_argument("accession", help="SEC accession number")
    sub.add_parser("migrate")
    evidence_asof = sub.add_parser("evidence-as-of", help="List filing evidence public by an ISO-8601 instant")
    evidence_asof.add_argument("timestamp", help="ISO-8601 timestamp with timezone")
    for module in iter_command_modules():
        module.register(sub)
    args = parser.parse_args()
    if args.command == "migrate":
        migrate()
        return
    command = command_map().get(args.command)
    if command is not None:
        result = command.run(args, parser)
    elif args.command == "status":
        result = status()
    elif args.command == "sample-form4":
        result = collect_form4(args.cik, args.accession)
    elif args.command == "sample-form13f":
        result = collect_form13f(args.cik, args.accession)
    elif args.command == "backfill-approved-13f":
        try:
            since = date.fromisoformat(args.since)
            through = date.fromisoformat(args.through)
        except ValueError as exc:
            parser.error(f"--since and --through must be YYYY-MM-DD dates: {exc}")
        result = backfill_approved_13f(
            since, through, batch_size=args.batch_size, execute=args.execute
        )
    elif args.command == "backfill-approved-f02":
        try:
            since = date.fromisoformat(args.since)
            through = date.fromisoformat(args.through)
        except ValueError as exc:
            parser.error(f"--since and --through must be YYYY-MM-DD dates: {exc}")
        result = backfill_approved_f02(
            since, through, batch_size=args.batch_size, execute=args.execute
        )
    elif args.command == "import-r03-13f":
        result = import_r03_13f_sample(args.archive, args.accession, args.window)
    elif args.command == "import-r03-form345":
        result = import_r03_form345_sample(args.archive, args.accession, args.window)
    elif args.command == "filing-evidence":
        result = filing_evidence(args.accession)
    elif args.command == "evidence-as-of":
        cut = datetime.fromisoformat(args.timestamp.replace("Z", "+00:00"))
        if cut.tzinfo is None:
            parser.error("timestamp must include timezone")
        result = evidence_as_of(cut)
    else:
        cut = datetime.fromisoformat(args.timestamp)
        if cut.tzinfo is None:
            parser.error("timestamp must include timezone")
        result = events_as_of(cut)
    print(json.dumps(result, default=str, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
