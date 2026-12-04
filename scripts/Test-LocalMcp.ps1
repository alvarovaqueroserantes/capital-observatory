param()

$ErrorActionPreference = "Stop"
$composeFile = Join-Path $PSScriptRoot "..\infra\compose.yaml"
$envFile = Join-Path $PSScriptRoot "..\.env"
. (Join-Path $PSScriptRoot "Compose.ps1")
$probe = @'
import asyncio
import json
import logging
import re
import socket
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
from urllib.error import HTTPError

from mcp import Client
import uvicorn
from observatory import mcp_server as local_mcp_server

logging.disable(logging.CRITICAL)


EXPECTED_TOOLS = {
    "get_source_status",
    "get_source_profile",
    "get_filing_evidence",
    "get_evidence_as_of",
    "get_history_coverage",
    "search_filing_evidence",
    "get_manager_trend",
    "get_graph_edges",
    "get_evidence_opinion",
    "search_documents",
}
ACCESSION = "0000919574-25-001652"
MAX_OBSERVATIONS = 50
MAX_AS_OF_ITEMS = 100


def fail(message):
    raise SystemExit(message)


def content_text(result):
    return "\n".join(
        item.text for item in result.content if hasattr(item, "text")
    )


def parse_tool_json(result, name):
    if getattr(result, "is_error", False):
        fail(f"{name} returned an MCP tool error: {content_text(result)}")
    try:
        return json.loads(content_text(result))
    except (json.JSONDecodeError, TypeError) as exc:
        fail(f"{name} did not return valid JSON: {exc}")


def parse_instant(value, label):
    if not isinstance(value, str) or not value:
        fail(f"{label} is missing.")
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        fail(f"{label} is not an ISO-8601 instant: {value!r}")
    if instant.tzinfo is None or instant.utcoffset() is None:
        fail(f"{label} must include a timezone: {value!r}")
    return instant


def as_utc_z(instant):
    return instant.astimezone(timezone.utc).isoformat(timespec="microseconds").replace(
        "+00:00", "Z"
    )


def is_selected_document(item, source_id, original_url, sha256):
    return (
        item.get("source_id") == source_id
        and item.get("original_url") == original_url
        and item.get("sha256") == sha256
    )


async def assert_as_of_response(client, cut, expected_present, source_id, original_url, sha256):
    cut_instant = parse_instant(cut, "as-of cut")
    matching_items = []
    total_items = 0
    offset = 0
    seen_items = set()

    for _page in range(1000):
        result = await client.call_tool(
            "get_evidence_as_of",
            {"timestamp": cut, "max_items": MAX_AS_OF_ITEMS, "offset": offset},
        )
        payload = parse_tool_json(result, "get_evidence_as_of(page)")
        if payload.get("available_by") != cut:
            fail(f"As-of response changed the requested cut: {payload.get('available_by')!r}")
        if payload.get("page_offset") != offset:
            fail("As-of response changed the requested page offset.")
        items = payload.get("evidence")
        if not isinstance(items, list) or payload.get("returned_items") != len(items):
            fail("As-of response has a malformed evidence page or item count.")
        if len(items) > MAX_AS_OF_ITEMS:
            fail("As-of response exceeded its requested page bound.")

        for item in items:
            if not isinstance(item, dict):
                fail("As-of response contains a malformed evidence row.")
            if item.get("source_id") not in {"F01", "F02"}:
                fail("As-of response exposed a source outside the SEC-only MCP boundary.")
            available_at = parse_instant(item.get("available_at"), "as-of evidence available_at")
            if available_at > cut_instant:
                fail("As-of response included evidence later than its requested cut.")
            identity = (item.get("source_id"), item.get("original_url"), item.get("sha256"))
            if identity in seen_items:
                fail("As-of pagination returned a duplicate evidence row.")
            seen_items.add(identity)
            if is_selected_document(item, source_id, original_url, sha256):
                matching_items.append(item)
        total_items += len(items)

        if not payload.get("truncated"):
            if payload.get("next_offset") is not None:
                fail("As-of final page unexpectedly returned a next offset.")
            break
        next_offset = payload.get("next_offset")
        if not isinstance(next_offset, int) or isinstance(next_offset, bool):
            fail("As-of page is truncated but has no valid next offset.")
        if next_offset != offset + len(items) or not items:
            fail("As-of response returned an invalid or non-advancing next offset.")
        offset = next_offset
    else:
        fail("As-of pagination exceeded the acceptance-test page limit.")

    if bool(matching_items) != expected_present:
        condition = "include" if expected_present else "exclude"
        fail(f"As-of query did not {condition} the selected filing at cut {cut}.")
    return total_items


async def read_complete_filing(client, accession, page_size):
    pages = []
    all_rows = []
    seen_rows = set()
    offset = 0
    total = None

    for _page in range(1000):
        result = await client.call_tool(
            "get_filing_evidence",
            {"accession": accession, "max_observations": page_size, "offset": offset},
        )
        payload = parse_tool_json(result, f"get_filing_evidence({accession}, page)")
        rows = payload.get("observations")
        if payload.get("accession") != accession or not isinstance(rows, list):
            fail("Filing evidence page did not match the requested accession.")
        page_offset = payload.get("page_offset")
        returned = payload.get("returned_observations")
        if (
            isinstance(page_offset, bool)
            or not isinstance(page_offset, int)
            or page_offset != offset
            or isinstance(returned, bool)
            or not isinstance(returned, int)
            or returned != len(rows)
        ):
            fail("Filing evidence page has inconsistent offset or row count metadata.")
        if len(rows) > page_size:
            fail("Filing evidence exceeded its requested page bound.")
        page_total = payload.get("available_observations")
        if not isinstance(page_total, int) or isinstance(page_total, bool) or page_total < offset + len(rows):
            fail("Filing evidence has an invalid total observation count.")
        if total is None:
            total = page_total
        elif total != page_total:
            fail("Filing evidence total changed while the acceptance test was paging.")
        truncated = payload.get("truncated")
        if not isinstance(truncated, bool) or truncated != (total > offset + len(rows)):
            fail("Filing evidence truncation flag does not match its page and total count.")

        for row in rows:
            if not isinstance(row, dict):
                fail("Filing evidence contains a malformed row.")
            identity = (
                row.get("source_id"), row.get("accession"), row.get("sha256"),
                row.get("source_location"), row.get("field_name"), row.get("parser_version"),
            )
            if identity in seen_rows:
                fail("Filing evidence pagination returned a duplicate row.")
            seen_rows.add(identity)
            all_rows.append(row)
        pages.append(payload)

        if not truncated:
            if payload.get("next_offset") is not None:
                fail("Final filing evidence page unexpectedly returned a next offset.")
            if len(all_rows) != total:
                fail("Filing evidence pagination stopped before returning every observation.")
            return pages, all_rows

        next_offset = payload.get("next_offset")
        if not isinstance(next_offset, int) or isinstance(next_offset, bool):
            fail("Truncated filing evidence page has no valid next offset.")
        if next_offset != offset + len(rows) or not rows:
            fail("Filing evidence returned an invalid or non-advancing next offset.")
        offset = next_offset

    fail("Filing evidence pagination exceeded the acceptance-test page limit.")


async def assert_expected_tool_error(client):
    try:
        result = await client.call_tool(
            "get_evidence_as_of",
            {"timestamp": "not-a-date", "max_items": 1},
        )
    except Exception as exc:
        message = str(exc).lower()
        if "timezone" not in message and "iso-8601" not in message and "timestamp" not in message:
            fail(f"The expected validation failure was not surfaced as a tool error: {exc}")
        return "raised tool error"

    if not getattr(result, "is_error", False):
        fail("Invalid as-of input was silently accepted instead of surfacing a tool error.")
    message = content_text(result).lower()
    if not message:
        return "MCP is_error=true; runtime omitted error details"
    return "MCP is_error=true"


async def assert_api_failure_is_tool_error():
    original_open_request = local_mcp_server._open_request

    def fail_with_http_503(request):
        raise HTTPError(request.full_url, 503, "POC injected upstream failure", {}, None)

    local_mcp_server._open_request = fail_with_http_503
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    app = local_mcp_server.mcp.streamable_http_app()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="critical")
    )
    server_task = asyncio.create_task(server.serve())
    try:
        while not server.started:
            await asyncio.sleep(0.02)
        async with Client(f"http://127.0.0.1:{port}/mcp") as fault_client:
            result = await fault_client.call_tool("get_source_status", {})
        if not getattr(result, "is_error", False):
            fail("Injected HTTP 503 was returned as a successful source-status result.")
        if '"sources"' in content_text(result):
            fail("Failed source-status call was converted into a successful empty source list.")
    finally:
        server.should_exit = True
        await server_task
        local_mcp_server._open_request = original_open_request
    return "MCP is_error=true for injected upstream HTTP 503"


async def main():
    async with Client("http://observatory_mcp:8811/mcp") as client:
        tool_result = await client.list_tools()
        tools = {tool.name: tool for tool in tool_result.tools}
        if set(tools) != EXPECTED_TOOLS:
            fail(f"Unexpected MCP tool set: {sorted(tools)}")
        for name, tool in tools.items():
            annotations = getattr(tool, "annotations", None)
            if (
                annotations is None
                or getattr(annotations, "read_only_hint", None) is not True
                or getattr(annotations, "destructive_hint", None) is not False
                or getattr(annotations, "open_world_hint", None) is not False
            ):
                fail(f"{name} is not explicitly annotated as read-only and non-destructive.")

        status_result = await client.call_tool("get_source_status", {})
        status = parse_tool_json(status_result, "get_source_status")
        sources = status.get("sources")
        if not isinstance(sources, list):
            fail("Source-status tool did not return its source list.")
        by_id = {row.get("source_id"): row for row in sources if isinstance(row, dict)}
        source_state = {}
        for source_id in ("F01", "F02"):
            row = by_id.get(source_id)
            if row is None:
                fail(f"Source status is missing {source_id}.")
            if row.get("state") != "research" or row.get("status") != "sample_only":
                fail(
                    f"{source_id} must remain research/sample_only; got "
                    f"{row.get('state')!r}/{row.get('status')!r}."
                )
            source_state[source_id] = {
                "state": row["state"],
                "status": row["status"],
                "incident": row.get("incident"),
            }

        political_profiles = {}
        for source_id in ("F05", "F06", "F07"):
            if source_id not in by_id:
                fail(f"Source status is missing the research-only {source_id} registry entry.")
            row = by_id[source_id]
            if row.get("state") != "research" or row.get("status") != "not_connected":
                fail(f"{source_id} must remain research/not_connected until its gates pass.")
            profile_result = await client.call_tool("get_source_profile", {"source_id": source_id})
            profile = parse_tool_json(profile_result, f"get_source_profile({source_id})")
            if profile.get("source_id") != source_id or profile.get("state") != "research":
                fail(f"{source_id} profile does not preserve its research-only state.")
            if profile.get("status") != "not_connected":
                fail(f"{source_id} profile must report not_connected.")
            if any(profile.get(field) != 0 for field in (
                "stored_documents", "stored_document_versions", "stored_observations"
            )):
                fail(f"{source_id} unexpectedly reports local source documents or observations.")
            gates = profile.get("gates")
            if not isinstance(gates, dict) or any(gates.get(f"G{i}") is not False for i in range(1, 7)):
                fail(f"{source_id} must keep all six source gates open.")
            if gates.get("automated_collection_implemented") is not False:
                fail(f"{source_id} must not imply an automated collector is implemented.")
            political_profiles[source_id] = {
                "state": profile["state"],
                "status": profile["status"],
                "stored_documents": profile["stored_documents"],
                "history_window": profile.get("history_window"),
                "scope_note": profile.get("scope_note"),
                "all_gates_open": True,
            }

        coverage_result = await client.call_tool(
            "get_history_coverage", {"source_id": "F02"}
        )
        coverage_f02 = parse_tool_json(coverage_result, "get_history_coverage(F02)")
        if coverage_f02.get("state") != "research" or coverage_f02.get("status") != "sample_only":
            fail("History coverage must preserve the F02 research/sample_only state.")
        if not isinstance(coverage_f02.get("stored_documents"), int) or coverage_f02["stored_documents"] < 900:
            fail("History coverage did not report the approved historical F02 pilot records.")
        if coverage_f02.get("scope_excluded_filings") != 225:
            fail("F02 history coverage did not report the 225 durable issuer-CIK scope exclusions.")
        if "not operational source coverage" not in coverage_f02.get("coverage_scope", ""):
            fail("History coverage did not distinguish stored rows from source coverage.")

        f01_coverage_result = await client.call_tool(
            "get_history_coverage", {"source_id": "F01"}
        )
        coverage_f01 = parse_tool_json(f01_coverage_result, "get_history_coverage(F01)")
        if coverage_f01.get("state") != "research" or coverage_f01.get("status") != "sample_only":
            fail("F01 history coverage must remain research/sample_only.")
        if not isinstance(coverage_f01.get("stored_documents"), int) or coverage_f01["stored_documents"] < 116:
            fail("F01 coverage does not include the approved historical pilot documents.")
        if "not operational source coverage" not in coverage_f01.get("coverage_scope", ""):
            fail("F01 history coverage must distinguish stored rows from source coverage.")

        historic_pages, historic_rows = await read_complete_filing(
            client, "0001140361-13-031944", 100
        )
        historic_filing = historic_pages[0]
        if historic_filing.get("available_observations", 0) <= 100 or len(historic_pages) < 2:
            fail("Historical 13F fixture no longer exercises accession pagination.")
        if not isinstance(historic_rows, list) or not any(
            isinstance(row, dict)
            and row.get("source_id") == "F01"
            and str(row.get("original_url", "")).startswith("https://www.sec.gov/Archives/")
            and re.fullmatch(r"[0-9a-f]{64}", str(row.get("sha256", "")).lower())
            for row in historic_rows
        ):
            fail("The first approved historical 13F accession lacks a bounded SEC original and SHA-256.")
        if historic_filing.get("review_status") != "unreviewed source evidence; not an approved event":
            fail("Historical 13F must remain explicitly unreviewed evidence.")

        historic_f02_pages, historic_f02_rows = await read_complete_filing(
            client, "0001140361-12-029708", 10
        )
        historic_f02 = historic_f02_pages[0]
        if historic_f02.get("accession") != "0001140361-12-029708" or not isinstance(historic_f02_rows, list) or not historic_f02_rows:
            fail("The captured historical F02 Form 4 was not readable through the MCP.")
        if historic_f02.get("review_status") != "unreviewed source evidence; not an approved event":
            fail("Historical F02 evidence must remain explicitly unreviewed.")
        if not any(
            isinstance(row, dict)
            and row.get("source_id") == "F02"
            and row.get("accession") == "0001140361-12-029708"
            and row.get("parser_version") == "sec-form345-xml-0.1.0"
            and row.get("original_url", "").startswith("https://www.sec.gov/Archives/")
            and re.fullmatch(r"[0-9a-f]{64}", str(row.get("sha256", "")).lower())
            for row in historic_f02_rows
        ):
            fail("Historical F02 evidence lacks its expected parser, official URL, or SHA-256.")

        search_result = await client.call_tool(
            "search_filing_evidence",
            {
                "source_id": "F02", "cik": "0001067983",
                "available_from": "2025-02-26T00:00:00Z",
                "available_through": "2025-02-27T00:00:00Z",
                "max_results": 50,
            },
        )
        search = parse_tool_json(search_result, "search_filing_evidence")
        search_rows = search.get("records")
        if not isinstance(search_rows, list) or not any(
            isinstance(row, dict) and row.get("accession") == ACCESSION for row in search_rows
        ):
            fail("Bounded F02 search did not find the selected captured filing.")
        if search.get("truncated"):
            fail("Bounded F02 acceptance search unexpectedly returned truncated results.")

        filing_pages, observations = await read_complete_filing(
            client, ACCESSION, MAX_OBSERVATIONS
        )
        filing = filing_pages[0]
        if filing.get("accession") != ACCESSION or not observations:
            fail("Selected Form 4 did not return stored evidence for the expected accession.")
        if filing.get("review_status") != "unreviewed source evidence; not an approved event":
            fail("Selected Form 4 is not explicitly marked as unreviewed source evidence.")
        total_observations = filing.get("available_observations")
        if not isinstance(total_observations, int) or total_observations != len(observations):
            fail("Filing total observation count is missing or smaller than the returned rows.")

        provenance = None
        for row in observations:
            if not isinstance(row, dict):
                continue
            if row.get("source_id") != "F02" or row.get("accession") != ACCESSION:
                continue
            original_url = row.get("original_url")
            parsed_url = urlparse(original_url or "")
            digest = row.get("sha256")
            availability_precision = row.get("public_time_precision") or row.get("availability_method")
            if (
                parsed_url.scheme == "https"
                and parsed_url.hostname == "www.sec.gov"
                and "/Archives/edgar/data/" in parsed_url.path
                and re.fullmatch(r"[0-9a-fA-F]{64}", str(digest or ""))
                and row.get("filed_at")
                and row.get("available_at")
                and availability_precision
                and availability_precision != "unknown"
            ):
                filed_at = parse_instant(row["filed_at"], "SEC filing filed_at")
                available_at = parse_instant(row["available_at"], "SEC filing available_at")
                if available_at < filed_at:
                    fail("SEC availability timestamp precedes the filing timestamp.")
                provenance = {
                    "source_id": row["source_id"],
                    "accession": row["accession"],
                    "original_url": original_url,
                    "sha256": digest.lower(),
                    "filed_at": row["filed_at"],
                    "available_at": row["available_at"],
                    "availability_precision": availability_precision,
                }
                break
        if provenance is None:
            fail("No selected Form 4 row carried a valid SEC original URL, SHA-256, and dated provenance.")

        availability = parse_instant(provenance["available_at"], "SEC filing available_at")
        before_cut = as_utc_z(availability - timedelta(microseconds=1))
        at_cut = as_utc_z(availability)

        before_count = await assert_as_of_response(
            client,
            before_cut,
            False,
            provenance["source_id"],
            provenance["original_url"],
            provenance["sha256"],
        )

        at_count = await assert_as_of_response(
            client,
            at_cut,
            True,
            provenance["source_id"],
            provenance["original_url"],
            provenance["sha256"],
        )

        tool_error = await assert_expected_tool_error(client)
        api_error = await assert_api_failure_is_tool_error()
        print(json.dumps({
            "result": "passed",
            "tools": sorted(tools),
            "all_tools_read_only": True,
            "source_status": source_state,
            "political_source_profiles": political_profiles,
            "history_coverage": {
                "F01": {
                    "state": coverage_f01["state"],
                    "status": coverage_f01["status"],
                    "stored_documents": coverage_f01["stored_documents"],
                    "stored_document_versions": coverage_f01["stored_document_versions"],
                    "stored_observations": coverage_f01["stored_observations"],
                    "unreviewed_versions": coverage_f01["unreviewed_versions"],
                    "first_filed_at": coverage_f01["first_filed_at"],
                    "last_filed_at": coverage_f01["last_filed_at"],
                    "first_period_end_at": coverage_f01["first_period_end_at"],
                    "last_period_end_at": coverage_f01["last_period_end_at"],
                    "coverage_scope": coverage_f01["coverage_scope"],
                },
                "F02": {
                    "state": coverage_f02["state"],
                    "status": coverage_f02["status"],
                    "stored_documents": coverage_f02["stored_documents"],
                    "stored_document_versions": coverage_f02.get("stored_document_versions"),
                    "stored_observations": coverage_f02.get("stored_observations"),
                    "unreviewed_versions": coverage_f02.get("unreviewed_versions"),
                    "first_filed_at": coverage_f02.get("first_filed_at"),
                    "last_filed_at": coverage_f02.get("last_filed_at"),
                    "scope_excluded_filings": coverage_f02["scope_excluded_filings"],
                    "coverage_scope": coverage_f02["coverage_scope"],
                },
            },
            "historic_13f_accession": {
                "accession": historic_filing["accession"],
                "source_id": "F01",
                "observations_completed": len(historic_rows),
                "page_count": len(historic_pages),
                "unreviewed": True,
                "original_url_and_sha256_returned": True,
            },
            "historic_f02_accession": {
                "accession": historic_f02["accession"],
                "source_id": "F02",
                "unreviewed": True,
                "original_url_and_sha256_returned": True,
            },
            "bounded_search": {
                "source_id": search["source_id"],
                "cik_filter": search.get("cik_filter"),
                "matched_versions": search["total_matching_versions"],
                "returned_versions": search["returned_versions"],
                "selected_accession_found": True,
            },
            "filing": {
                **provenance,
                "returned_observations": len(observations),
                "total_observations": total_observations,
                "review_status": filing["review_status"],
            },
            "as_of_replay": {
                "before_cut": before_cut,
                "evidence_items_before_cut": before_count,
                "at_availability_cut": at_cut,
                "evidence_items_at_cut": at_count,
                "selected_filing_excluded_before_and_included_at_cut": True,
            },
            "invalid_input_error_surfaced": tool_error,
            "upstream_api_error_surfaced": api_error,
        }, ensure_ascii=False, default=str))


asyncio.run(main())
'@

$engine = Get-ContainerEngine
$probe | & $engine compose --env-file $envFile -f $composeFile exec -T observatory_mcp python -
if ($LASTEXITCODE -ne 0) {
    throw "Local MCP acceptance test failed with exit code $LASTEXITCODE."
}
