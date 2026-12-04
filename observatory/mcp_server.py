"""Private read-only MCP tools for the local Observatory evidence API."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from mcp.server import MCPServer
from mcp.types import ToolAnnotations


API_BASE = os.environ.get("OBSERVATORY_API_BASE", "http://collector:8080").rstrip("/")
REQUEST_TIMEOUT_SECONDS = 8
MAX_API_RESPONSE_BYTES = 5 * 1024 * 1024
ACCESSION_PATTERN = re.compile(r"\d{10}-\d{2}-\d{6}\Z")
SAMPLE_SOURCE_PATTERN = re.compile(r"F0[12]\Z")
READ_ONLY_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    openWorldHint=False,
)

# Contract: this is the complete, intentional read-only MCP surface. Any change
# to the exposed tools must update this set and tests/test_mcp_server.py in the
# same pull request; adding a new tool is a deliberate, reviewed decision, never
# an accidental side effect. Keep the surface free of collection, write,
# recommendation and broker actions.
READ_ONLY_TOOL_NAMES = frozenset({
    "get_source_status",
    "get_source_profile",
    "get_history_coverage",
    "search_filing_evidence",
    "get_filing_evidence",
    "get_evidence_as_of",
    "get_manager_trend",
    "get_graph_edges",
    "resolve_instrument",
    "resolve_symbol",
    "search_leads",
    "get_portfolio_overlap",
    "get_fund_exposure",
    "get_portfolio_analysis",
    "get_portfolio_risk",
    "get_evidence_opinion",
    "search_documents",
})


class _NoRedirectHandler(HTTPRedirectHandler):
    """Keep a collector response from redirecting requests outside the allowlist."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open_request(request: Request):
    return build_opener(_NoRedirectHandler()).open(request, timeout=REQUEST_TIMEOUT_SECONDS)

mcp = MCPServer(
    "Capital Observatory (read-only)",
    instructions=(
        "Read-only access to locally stored source status and SEC filing evidence. "
        "History coverage and search tools describe captured database records only; "
        "they do not prove complete or operational source coverage. Evidence is not "
        "necessarily reviewed or approved. A 13F is a reported holding snapshot, "
        "not a transaction. Cite original URLs and preserve review flags, hashes, "
        "availability precision, timestamps, result bounds, and source incidents. "
        "Never interpret a failed source as no activity. Source profiles describe "
        "official routes, known limits, rights gates, and local record counts; a "
        "profile is not a connected feed. F05 House, F06 Senate, and F07 OGE remain "
        "research-only until their separate access, rights, sample, temporal, output, "
        "and cost gates pass. As-of evidence is restricted to SEC sources F01/F02; "
        "political-source documents and person-level outputs must never be returned "
        "through this remote MCP. Analysis tools (manager trend, graph edges) are "
        "read-only projections over captured, unreviewed local evidence; they do "
        "not collect data or change state. get_evidence_opinion assembles evidence "
        "and returns an evidence-bound opinion for the owner's personal use; it "
        "resolves any supplied holdings to captured entities, cites real evidence ids "
        "(matched entities, latest filings, linked leads), processes holdings in memory "
        "only, lists unmatched holdings explicitly, and "
        "executes no order. resolve_instrument links an ISIN/CUSIP/ticker/CIK/LEI/CNPJ/name "
        "to a captured entity and reports the captured evidence for it; an unmatched "
        "identifier stays explicitly unmatched, a match is not a filing fact, and a "
        "registered fund such as a UCITS has no SEC look-through here. "
        "resolve_symbol resolves an ISIN/CUSIP/ticker/name to a stored price symbol, "
        "a price-provider search candidate, or an OpenFIGI mapping candidate for the "
        "price feed; it prefers the provider-servable symbol (so a UCITS fund maps to "
        "the symbol the feed actually serves) and a proposed symbol is a provider key "
        "to verify, not a validated feed, and F34 prices are research-only. "
        "get_portfolio_overlap computes a descriptive overlap between supplied holdings "
        "and up to five captured 13F managers; an overlap means a security appeared in a "
        "reported snapshot, not that anyone bought it, and it is not a forecast. "
        "get_fund_exposure looks through a fund to issuer, country and "
        "asset-category weights: for a US fund it reads the latest SEC N-PORT by "
        "CIK, and for a European/UCITS fund it reads a stored (F35) holdings "
        "schedule by ISIN. A schedule is a period-end snapshot and never a "
        "transaction; an unknown or uncovered fund is reported as such. "
        "get_portfolio_analysis returns one cited result that combines direct and "
        "fund look-through into concentration, country/category exposure and "
        "issuer-level overlap with the chosen 13F managers, with coverage and "
        "evidence references, and descriptive risk metrics when price symbols are "
        "present. "
        "get_portfolio_risk returns descriptive risk metrics (volatility, drawdown, "
        "Sharpe, beta) computed from stored open daily prices; it is not advice and "
        "produces no forecast or order. "
        "search_leads returns cited news/community leads with bm25, cross-lingual "
        "semantic or hybrid ranking; a lead is a pointer for verification, never a "
        "filing fact. Every source reports a derived health of ok, running, failed, "
        "unverified or never_run; never read a never_run source as covered or as no "
        "activity. search_documents locates passages in captured original "
        "documents and returns their citations; a passage is located, not endorsed."
    ),
)


def _check_api_base() -> None:
    parsed = urlsplit(API_BASE)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"collector", "127.0.0.1", "localhost"}
        or parsed.port != 8080
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError("Observatory API base must be an internal HTTP collector endpoint.")


def _get_json(path: str, query: dict[str, str] | None = None) -> dict:
    """Fetch only fixed, allowlisted GET routes from the internal collector."""
    _check_api_base()
    if (
        path not in {
            "/status", "/evidence/as-of", "/evidence/search",
            "/evidence/documents/search", "/analysis/graph-edges", "/analysis/opinion",
            "/analysis/resolve", "/analysis/leads", "/analysis/overlap",
            "/analysis/fund-exposure", "/analysis/portfolio", "/analysis/risk",
            "/analysis/symbol",
        }
        and not re.fullmatch(r"/evidence/filings/\d{10}-\d{2}-\d{6}", path)
        and not re.fullmatch(r"/evidence/coverage/F0[12]", path)
        and not re.fullmatch(r"/sources/F(?:01|02|05|06|07|19|28|33|34|35)", path)
        and not re.fullmatch(r"/analysis/trends/\d{1,10}", path)
    ):
        raise ValueError("Unsupported read route")

    url = API_BASE + path
    if query:
        url += "?" + urlencode(query)
    request = Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with _open_request(request) as response:
            raw = response.read(MAX_API_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        raise RuntimeError(f"Observatory read API returned HTTP {exc.code}.") from None
    except (URLError, TimeoutError):
        raise RuntimeError("Observatory read API is unreachable.") from None

    if len(raw) > MAX_API_RESPONSE_BYTES:
        raise RuntimeError("Observatory read API response exceeded the size limit.")
    try:
        payload = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError("Observatory read API returned invalid JSON.") from None
    if not isinstance(payload, dict):
        raise RuntimeError("Observatory read API returned an unexpected response.")
    return payload


def _check_limit(value: int, name: str, maximum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise ValueError(f"{name} must be between 1 and {maximum}.")


def _check_instant(value: str, name: str) -> None:
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{name} must be an ISO-8601 instant with a timezone.") from None
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError(f"{name} must be an ISO-8601 instant with a timezone.")


def _coerce_holdings(value) -> str:
    """Accept holdings as a JSON string, a list, or a dict; return a JSON array string."""
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            raise ValueError("holdings_json must be valid JSON when supplied as a string") from None
    else:
        parsed = value
    if isinstance(parsed, dict):
        parsed = parsed.get("holdings", parsed)
    if not isinstance(parsed, list):
        raise ValueError("holdings_json must be a JSON array of holding objects")
    return json.dumps(parsed)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_source_status() -> str:
    """Read each source's state, last check, last success, and current incident."""
    return json.dumps(_get_json("/status"), ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_source_profile(source_id: str) -> str:
    """Read a source's official access route, limits, rights gates, and local record counts."""
    if source_id not in {"F01", "F02", "F05", "F06", "F07", "F19", "F28", "F33", "F34", "F35"}:
        raise ValueError("source_id must be one of F01, F02, F05, F06, F07, F19, F28, F33, F34, or F35")
    payload = _get_json(f"/sources/{source_id}")
    if (
        payload.get("source_id") != source_id
        or not isinstance(payload.get("state"), str)
        or not isinstance(payload.get("gates"), dict)
        or any(
            isinstance(payload.get(key), bool)
            or not isinstance(payload.get(key), int)
            or payload[key] < 0
            for key in ("stored_documents", "stored_document_versions", "stored_observations")
        )
    ):
        raise RuntimeError("Observatory read API returned a malformed source profile.")
    return json.dumps(payload, ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_history_coverage(source_id: str) -> str:
    """Summarize local F01/F02 records and durable scope exclusions; not source coverage."""
    if not SAMPLE_SOURCE_PATTERN.fullmatch(source_id):
        raise ValueError("source_id must be F01 or F02")
    payload = _get_json(f"/evidence/coverage/{source_id}")
    excluded = payload.get("scope_excluded_filings", 0)
    if (
        payload.get("source_id") != source_id
        or isinstance(payload.get("stored_documents"), bool)
        or not isinstance(payload.get("stored_documents"), int)
        or isinstance(excluded, bool)
        or not isinstance(excluded, int)
        or excluded < 0
    ):
        raise RuntimeError("Observatory read API returned malformed history coverage.")
    return json.dumps(payload, ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def search_filing_evidence(
    source_id: str,
    cik: str | None = None,
    available_from: str | None = None,
    available_through: str | None = None,
    max_results: int = 25,
) -> str:
    """Search bounded metadata for already captured F01/F02 filing versions."""
    if not SAMPLE_SOURCE_PATTERN.fullmatch(source_id):
        raise ValueError("source_id must be F01 or F02")
    if cik is not None and (not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0):
        raise ValueError("cik must be a positive SEC CIK with 1 to 10 digits")
    _check_limit(max_results, "max_results", 50)

    query: dict[str, str] = {"source_id": source_id, "limit": str(max_results)}
    if cik is not None:
        query["cik"] = cik
    parsed_instants = []
    for name, value in (("available_from", available_from), ("available_through", available_through)):
        if value is None:
            parsed_instants.append(None)
            continue
        try:
            instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError(f"{name} must be an ISO-8601 instant with a timezone.") from None
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError(f"{name} must be an ISO-8601 instant with a timezone.")
        query[name] = value
        parsed_instants.append(instant)
    if (
        parsed_instants[0] is not None
        and parsed_instants[1] is not None
        and parsed_instants[0] > parsed_instants[1]
    ):
        raise ValueError("available_from must not be later than available_through")

    payload = _get_json("/evidence/search", query)
    rows = payload.get("records")
    total = payload.get("total_matching_versions")
    truncated = payload.get("truncated")
    if (
        payload.get("source_id") != source_id
        or not isinstance(rows, list)
        or isinstance(total, bool)
        or not isinstance(total, int)
        or total < len(rows)
        or len(rows) > max_results
        or not isinstance(truncated, bool)
        or truncated != (total > len(rows))
    ):
        raise RuntimeError("Observatory read API returned malformed filing search results.")
    return json.dumps(payload, ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_filing_evidence(
    accession: str, max_observations: int = 100, offset: int = 0
) -> str:
    """Read one bounded evidence page; continue with next_offset while truncated is true."""
    if not ACCESSION_PATTERN.fullmatch(accession):
        raise ValueError("Accession must use the SEC format 0000000000-00-000000.")
    _check_limit(max_observations, "max_observations", 250)
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 100_000:
        raise ValueError("offset must be between 0 and 100000.")
    payload = _get_json(
        f"/evidence/filings/{accession}",
        {"limit": str(max_observations), "offset": str(offset)},
    )
    rows = payload.get("observations")
    if not isinstance(rows, list):
        raise RuntimeError("Observatory read API returned malformed filing evidence.")
    total = payload.get("total_observations")
    page_offset = payload.get("page_offset")
    returned = payload.get("returned_observations")
    truncated = payload.get("truncated")
    next_offset = payload.get("next_offset")
    if (
        isinstance(total, bool)
        or not isinstance(total, int)
        or (rows and total < offset + len(rows))
        or (not rows and total > offset)
        or len(rows) > max_observations
        or isinstance(page_offset, bool)
        or not isinstance(page_offset, int)
        or page_offset != offset
        or isinstance(returned, bool)
        or not isinstance(returned, int)
        or returned != len(rows)
        or not isinstance(truncated, bool)
        or truncated != (total > offset + len(rows))
        or (
            truncated
            and (
                isinstance(next_offset, bool)
                or not isinstance(next_offset, int)
                or next_offset != offset + len(rows)
            )
        )
        or (not truncated and next_offset is not None)
    ):
        raise RuntimeError("Observatory read API returned inconsistent filing evidence bounds.")
    return json.dumps(
        {
            "accession": accession,
            "available_observations": total,
            "returned_observations": len(rows),
            "page_offset": offset,
            "truncated": truncated,
            "next_offset": next_offset,
            "review_status": "unreviewed source evidence; not an approved event",
            "observations": rows,
        },
        ensure_ascii=False,
        default=str,
    )


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_evidence_as_of(timestamp: str, max_items: int = 50, offset: int = 0) -> str:
    """List one bounded F01/F02 SEC evidence page as of an instant."""
    try:
        cut = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("timestamp must be an ISO-8601 instant with a timezone.") from None
    if cut.tzinfo is None or cut.utcoffset() is None:
        raise ValueError("timestamp must be an ISO-8601 instant with a timezone.")
    _check_limit(max_items, "max_items", 100)
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 100_000:
        raise ValueError("offset must be between 0 and 100000.")
    payload = _get_json("/evidence/as-of", {
        "timestamp": timestamp, "limit": str(max_items), "offset": str(offset),
    })
    rows = payload.get("evidence")
    returned = payload.get("returned_items")
    truncated = payload.get("truncated")
    next_offset = payload.get("next_offset")
    if not isinstance(rows, list):
        raise RuntimeError("Observatory read API returned malformed as-of evidence.")
    if (
        len(rows) > max_items
        or isinstance(returned, bool)
        or not isinstance(returned, int)
        or returned != len(rows)
        or not isinstance(truncated, bool)
        or (truncated and next_offset != offset + len(rows))
        or (not truncated and next_offset is not None)
    ):
        raise RuntimeError("Observatory read API returned inconsistent as-of pagination metadata.")
    return json.dumps(
        {
            "available_by": timestamp,
            "page_offset": offset,
            "returned_items": len(rows),
            "truncated": truncated,
            "next_offset": next_offset,
            "coverage_scope": "captured filing versions only; paginate until truncated is false",
            "evidence": rows,
        },
        ensure_ascii=False,
        default=str,
    )


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_manager_trend(
    cik: str,
    as_of: str | None = None,
    max_filings: int = 8,
    top_n: int = 5,
) -> str:
    """Point-in-time 13F concentration and quarter-over-quarter changes for one CIK."""
    if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
        raise ValueError("cik must be a positive SEC CIK with 1 to 10 digits")
    _check_limit(max_filings, "max_filings", 40)
    _check_limit(top_n, "top_n", 20)
    query: dict[str, str] = {"max_filings": str(max_filings), "top_n": str(top_n)}
    if as_of is not None:
        _check_instant(as_of, "as_of")
        query["as_of"] = as_of
    payload = _get_json(f"/analysis/trends/{cik}", query)
    if not isinstance(payload.get("periods"), list):
        raise RuntimeError("Observatory read API returned malformed trend results.")
    return json.dumps(payload, ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_graph_edges(
    entity_id: int | None = None,
    as_of: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> str:
    """Bounded page of the read-only projected entity-graph edges."""
    if entity_id is not None and (
        isinstance(entity_id, bool) or not isinstance(entity_id, int) or entity_id < 1
    ):
        raise ValueError("entity_id must be a positive integer")
    _check_limit(limit, "limit", 200)
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 100_000:
        raise ValueError("offset must be between 0 and 100000.")
    query: dict[str, str] = {"limit": str(limit), "offset": str(offset)}
    if entity_id is not None:
        query["entity_id"] = str(entity_id)
    if as_of is not None:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", as_of):
            raise ValueError("as_of must be a YYYY-MM-DD date.")
        try:
            datetime.fromisoformat(as_of)
        except ValueError:
            raise ValueError("as_of must be a YYYY-MM-DD date.") from None
        query["as_of"] = as_of
    payload = _get_json("/analysis/graph-edges", query)
    if not isinstance(payload.get("edges"), list):
        raise RuntimeError("Observatory read API returned malformed graph edges.")
    return json.dumps(payload, ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def resolve_instrument(identifiers: str | list, max_identifiers: int = 20) -> str:
    """Resolve ISIN/CUSIP/ticker/CIK/LEI/CNPJ/name to captured entities and their evidence."""
    if isinstance(identifiers, str):
        text = identifiers.strip()
        if not text:
            raise ValueError("identifiers must not be blank")
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            parsed = [text]
        identifiers = parsed if isinstance(parsed, list) else [parsed]
    if not isinstance(identifiers, list) or not identifiers:
        raise ValueError("identifiers must be a non-empty list or a single string")
    if len(identifiers) > 50:
        raise ValueError("at most 50 identifiers are allowed")
    _check_limit(max_identifiers, "max_identifiers", 50)
    query = {"identifiers": json.dumps(identifiers), "limit": str(max_identifiers)}
    payload = _get_json("/analysis/resolve", query)
    if (
        not isinstance(payload.get("resolved"), list)
        or not isinstance(payload.get("unmatched"), list)
    ):
        raise RuntimeError("Observatory read API returned malformed instrument resolution.")
    return json.dumps(payload, ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def resolve_symbol(
    identifier: str,
    scheme: str = "ISIN",
    provider: str | None = None,
) -> str:
    """Resolve an ISIN/CUSIP/ticker/name to a stored, provider or OpenFIGI price symbol."""
    if not identifier or not str(identifier).strip():
        raise ValueError("identifier is required")
    if len(str(identifier)) > 64:
        raise ValueError("identifier is too long")
    scheme_value = str(scheme).strip().upper() if scheme is not None and str(scheme).strip() else "ISIN"
    if scheme_value not in {"ISIN", "CUSIP", "TICKER", "NAME"}:
        raise ValueError("scheme must be one of ISIN, CUSIP, TICKER, NAME")
    query: dict[str, str] = {"identifier": str(identifier).strip(), "scheme": scheme_value}
    if provider is not None:
        if not str(provider).strip() or len(str(provider)) > 32:
            raise ValueError("provider must be a short token")
        query["provider"] = str(provider).strip()
    payload = _get_json("/analysis/symbol", query)
    if payload.get("status") not in {"stored", "proposed", "unmatched"}:
        raise RuntimeError("Observatory read API returned malformed symbol resolution.")
    return json.dumps(payload, ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_portfolio_overlap(
    holdings_json: str | list | dict,
    manager_ciks: str | list,
    as_of: str | None = None,
) -> str:
    """Descriptive overlap between supplied holdings and several captured 13F managers."""
    holdings_text = _coerce_holdings(holdings_json)
    if len(holdings_text) > 20_000:
        raise ValueError("holdings_json is too large")
    if isinstance(manager_ciks, str):
        manager_ciks = [item.strip() for item in manager_ciks.split(",") if item.strip()]
    if not isinstance(manager_ciks, list) or not manager_ciks:
        raise ValueError("manager_ciks must be a non-empty list of SEC CIKs")
    if len(manager_ciks) > 5:
        raise ValueError("at most 5 manager_ciks are allowed")
    normalized = []
    for cik in manager_ciks:
        text = str(cik)
        if not re.fullmatch(r"[0-9]{1,10}", text) or int(text) == 0:
            raise ValueError("each manager CIK must be a positive SEC CIK with 1 to 10 digits")
        normalized.append(text)
    params: dict[str, str] = {"holdings": holdings_text, "managers": ",".join(normalized)}
    if as_of is not None:
        _check_instant(as_of, "as_of")
        params["as_of"] = as_of
    payload = _get_json("/analysis/overlap", params)
    if not isinstance(payload.get("managers"), list):
        raise RuntimeError("Observatory read API returned malformed overlap results.")
    return json.dumps(payload, ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_fund_exposure(
    cik: str | None = None,
    isin: str | None = None,
    max_issuers: int = 20,
) -> str:
    """Look through a fund: SEC N-PORT by CIK (US) or stored F35 holdings by ISIN (UCITS)."""
    has_cik = cik is not None and str(cik).strip() != ""
    has_isin = isin is not None and str(isin).strip() != ""
    if has_cik == has_isin:
        raise ValueError("provide exactly one of cik (SEC N-PORT) or isin (stored UCITS holdings)")
    _check_limit(max_issuers, "max_issuers", 200)
    if has_cik:
        if not re.fullmatch(r"[0-9]{1,10}", str(cik)) or int(cik) == 0:
            raise ValueError("cik must be a positive SEC CIK with 1 to 10 digits")
        payload = _get_json("/analysis/fund-exposure", {"cik": str(cik), "top": str(max_issuers)})
    else:
        if not re.fullmatch(r"[A-Za-z0-9]{12}", str(isin)):
            raise ValueError("isin must be 12 alphanumeric characters")
        payload = _get_json("/analysis/fund-exposure",
                            {"isin": str(isin).upper(), "top": str(max_issuers)})
    if not isinstance(payload.get("issuers"), list):
        raise RuntimeError("Observatory read API returned malformed fund exposure.")
    return json.dumps(payload, ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_portfolio_analysis(
    holdings_json: str | list | dict,
    manager_ciks: str | list | None = None,
    as_of: str | None = None,
    max_issuers: int = 20,
    benchmark: str | None = None,
) -> str:
    """One cited result: look-through exposure, manager-overlap and (with symbols) risk."""
    holdings_text = _coerce_holdings(holdings_json)
    if len(holdings_text) > 20_000:
        raise ValueError("holdings_json is too large")
    _check_limit(max_issuers, "max_issuers", 200)
    params: dict[str, str] = {"holdings": holdings_text, "top": str(max_issuers)}
    if manager_ciks is not None:
        if isinstance(manager_ciks, str):
            manager_ciks = [item.strip() for item in manager_ciks.split(",") if item.strip()]
        if not isinstance(manager_ciks, list) or not manager_ciks:
            raise ValueError("manager_ciks must be a non-empty list of SEC CIKs")
        if len(manager_ciks) > 5:
            raise ValueError("at most 5 manager_ciks are allowed")
        normalized = []
        for cik in manager_ciks:
            text = str(cik)
            if not re.fullmatch(r"[0-9]{1,10}", text) or int(text) == 0:
                raise ValueError("each manager CIK must be a positive SEC CIK with 1 to 10 digits")
            normalized.append(text)
        params["managers"] = ",".join(normalized)
    if as_of is not None:
        _check_instant(as_of, "as_of")
        params["as_of"] = as_of
    if benchmark is not None:
        if not str(benchmark).strip() or len(str(benchmark)) > 64:
            raise ValueError("benchmark must be a short symbol")
        params["benchmark"] = str(benchmark).strip()
    payload = _get_json("/analysis/portfolio", params)
    if not isinstance(payload.get("issuers"), list):
        raise RuntimeError("Observatory read API returned malformed portfolio analysis.")
    return json.dumps(payload, ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_portfolio_risk(
    holdings_json: str | list | dict,
    benchmark: str | None = None,
    start: str | None = None,
    end: str | None = None,
) -> str:
    """Descriptive risk metrics (volatility, drawdown, Sharpe, beta) over stored prices."""
    holdings_text = _coerce_holdings(holdings_json)
    if len(holdings_text) > 20_000:
        raise ValueError("holdings_json is too large")
    params: dict[str, str] = {"holdings": holdings_text}
    if benchmark is not None:
        if not str(benchmark).strip() or len(str(benchmark)) > 64:
            raise ValueError("benchmark must be a short symbol")
        params["benchmark"] = str(benchmark).strip()
    for name, value in (("start", start), ("end", end)):
        if value is not None:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value)):
                raise ValueError(f"{name} must be a YYYY-MM-DD date")
            params[name] = str(value)
    payload = _get_json("/analysis/risk", params)
    if payload.get("status") not in {"ok", "no_data"}:
        raise RuntimeError("Observatory read API returned malformed risk results.")
    return json.dumps(payload, ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def get_evidence_opinion(
    question: str,
    cik: str | None = None,
    holdings_json: str | list | dict | None = None,
    as_of: str | None = None,
    max_filings: int = 8,
) -> str:
    """Assemble evidence and return an evidence-bound opinion (owner's personal use)."""
    if not question or not str(question).strip():
        raise ValueError("question is required")
    if len(question) > 500:
        raise ValueError("question must be at most 500 characters")
    _check_limit(max_filings, "max_filings", 40)
    query: dict[str, str] = {"question": question, "max_filings": str(max_filings)}
    if cik is not None:
        if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
            raise ValueError("cik must be a positive SEC CIK with 1 to 10 digits")
        query["cik"] = cik
    if as_of is not None:
        _check_instant(as_of, "as_of")
        query["as_of"] = as_of
    if holdings_json is not None:
        holdings_text = _coerce_holdings(holdings_json)
        if len(holdings_text) > 20_000:
            raise ValueError("holdings_json is too large")
        query["holdings"] = holdings_text
    payload = _get_json("/analysis/opinion", query)
    if (
        payload.get("is_recommendation") is not True
        or not isinstance(payload.get("evidence_ref_ids"), list)
    ):
        raise RuntimeError("Observatory read API returned a malformed opinion.")
    return json.dumps(payload, ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def search_leads(
    query: str,
    language: str | None = None,
    region: str | None = None,
    mode: str = "bm25",
    published_from: str | None = None,
    published_through: str | None = None,
    max_results: int = 10,
    offset: int = 0,
) -> str:
    """Search captured news/community leads (bm25, semantic or hybrid) with citations."""
    if not query or not str(query).strip():
        raise ValueError("query is required")
    if len(query) > 500:
        raise ValueError("query must be at most 500 characters")
    if mode not in {"bm25", "semantic", "hybrid"}:
        raise ValueError("mode must be one of bm25, semantic or hybrid")
    _check_limit(max_results, "max_results", 50)
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 100_000:
        raise ValueError("offset must be between 0 and 100000")
    params: dict[str, str] = {"query": query, "mode": mode,
                              "limit": str(max_results), "offset": str(offset)}
    if language is not None:
        params["language"] = language
    if region is not None:
        params["region"] = region
    for name, value in (("published_from", published_from), ("published_through", published_through)):
        if value is not None:
            _check_instant(value, name)
            params[name] = value
    payload = _get_json("/analysis/leads", params)
    if not isinstance(payload.get("results"), list):
        raise RuntimeError("Observatory read API returned malformed lead search results.")
    return json.dumps(payload, ensure_ascii=False, default=str)


@mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
def search_documents(
    query: str,
    source_id: str | None = None,
    cik: str | None = None,
    accession: str | None = None,
    max_results: int = 10,
) -> str:
    """Search captured original documents and return cited passages (not facts)."""
    if not query or not str(query).strip():
        raise ValueError("query is required")
    if len(query) > 500:
        raise ValueError("query must be at most 500 characters")
    _check_limit(max_results, "max_results", 50)
    if source_id is not None and source_id not in {"F01", "F02"}:
        raise ValueError("source_id must be F01 or F02")
    if cik is not None and (not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0):
        raise ValueError("cik must be a positive SEC CIK with 1 to 10 digits")
    if accession is not None and not ACCESSION_PATTERN.fullmatch(accession):
        raise ValueError("Accession must use the SEC format 0000000000-00-000000.")
    if source_id is None and cik is None and accession is None:
        raise ValueError("at least one of source_id, cik or accession is required")
    search: dict[str, str] = {"query": query, "limit": str(max_results)}
    if source_id is not None:
        search["source_id"] = source_id
    if cik is not None:
        search["cik"] = cik
    if accession is not None:
        search["accession"] = accession
    payload = _get_json("/evidence/documents/search", search)
    if not isinstance(payload.get("results"), list):
        raise RuntimeError("Observatory read API returned malformed document search results.")
    return json.dumps(payload, ensure_ascii=False, default=str)


def _select_transport(argv: list[str]) -> tuple[str, dict]:
    """Choose stdio when asked (any client can spawn it), else streamable HTTP."""
    if any(arg in {"--stdio", "stdio"} for arg in argv):
        return "stdio", {}
    host = os.environ.get("MCP_HOST", "0.0.0.0")
    try:
        port = int(os.environ.get("MCP_PORT", "8811"))
    except ValueError:
        port = 8811
    return "streamable-http", {"host": host, "port": port, "stateless_http": True}


def main(argv: list[str] | None = None) -> None:
    import sys

    args = list(sys.argv[1:] if argv is None else argv)
    transport, kwargs = _select_transport(args)
    mcp.run(transport=transport, **kwargs)


if __name__ == "__main__":
    main()
