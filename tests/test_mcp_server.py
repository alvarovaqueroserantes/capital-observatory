import json

import pytest

from observatory import cli, mcp_server


def test_filing_tool_uses_only_the_accession_scoped_read_route(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {
            "observations": [{"field_name": f"row-{index}"} for index in range(2)],
            "total_observations": 4,
            "page_offset": 0,
            "returned_observations": 2,
            "next_offset": 2,
            "truncated": True,
        }

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.get_filing_evidence("0001193125-26-352200", 2))

    assert calls == [(
        "/evidence/filings/0001193125-26-352200",
        {"limit": "2", "offset": "0"},
    )]
    assert result["available_observations"] == 4
    assert result["returned_observations"] == 2
    assert result["page_offset"] == 0
    assert result["truncated"] is True
    assert result["next_offset"] == 2
    assert result["review_status"] == "unreviewed source evidence; not an approved event"


def test_filing_tool_requests_the_requested_page_and_reports_next_offset(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {
            "observations": [{"field_name": "last-page-row"}],
            "total_observations": 4,
            "page_offset": 3,
            "returned_observations": 1,
            "next_offset": None,
            "truncated": False,
        }

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.get_filing_evidence("0001193125-26-352200", 2, 3))

    assert calls == [(
        "/evidence/filings/0001193125-26-352200",
        {"limit": "2", "offset": "3"},
    )]
    assert result["page_offset"] == 3
    assert result["returned_observations"] == 1
    assert result["available_observations"] == 4
    assert result["next_offset"] is None
    assert result["truncated"] is False


def test_filing_tool_preserves_total_for_an_empty_page_past_the_end(monkeypatch):
    monkeypatch.setattr(
        mcp_server,
        "_get_json",
        lambda *_args, **_kwargs: {
            "observations": [],
            "total_observations": 3,
            "page_offset": 5,
            "returned_observations": 0,
            "next_offset": None,
            "truncated": False,
        },
    )

    result = json.loads(
        mcp_server.get_filing_evidence("0001193125-26-352200", 2, 5)
    )

    assert result["available_observations"] == 3
    assert result["returned_observations"] == 0
    assert result["page_offset"] == 5
    assert result["truncated"] is False
    assert result["next_offset"] is None


def test_filing_tool_rejects_an_api_response_that_exceeds_the_requested_bound(monkeypatch):
    monkeypatch.setattr(
        mcp_server,
        "_get_json",
        lambda *_args, **_kwargs: {
            "observations": [{"field_name": f"row-{index}"} for index in range(3)],
            "total_observations": 3,
            "page_offset": 0,
            "returned_observations": 3,
            "next_offset": None,
            "truncated": False,
        },
    )

    with pytest.raises(RuntimeError, match="inconsistent filing evidence bounds"):
        mcp_server.get_filing_evidence("0001193125-26-352200", 2)


def test_filing_tool_rejects_a_boolean_next_offset(monkeypatch):
    monkeypatch.setattr(
        mcp_server,
        "_get_json",
        lambda *_args, **_kwargs: {
            "observations": [{"field_name": "row"}],
            "total_observations": 2,
            "page_offset": 0,
            "returned_observations": 1,
            "next_offset": True,
            "truncated": True,
        },
    )

    with pytest.raises(RuntimeError, match="inconsistent filing evidence bounds"):
        mcp_server.get_filing_evidence("0001193125-26-352200", 2)


@pytest.mark.parametrize("accession", ["", "0001193125/26/352200", "0001193125-26-35220x"])
def test_filing_tool_rejects_non_sec_accession_values(accession):
    with pytest.raises(ValueError, match="SEC format"):
        mcp_server.get_filing_evidence(accession)


@pytest.mark.parametrize("offset", [-1, 100_001, True, 2.5, "2"])
def test_filing_tool_rejects_invalid_offsets(offset):
    with pytest.raises(ValueError, match="offset must be between 0 and 100000"):
        mcp_server.get_filing_evidence("0001193125-26-352200", offset=offset)


@pytest.mark.parametrize("timestamp", ["2026-08-15T04:00:00", "not-a-date"])
def test_as_of_tool_requires_a_timezone_aware_instant(timestamp):
    with pytest.raises(ValueError, match="timezone"):
        mcp_server.get_evidence_as_of(timestamp)


@pytest.mark.parametrize("max_items", [0, 101, True, 2.5, "2"])
def test_as_of_tool_rejects_invalid_limits(max_items):
    with pytest.raises(ValueError, match="max_items must be between 1 and 100"):
        mcp_server.get_evidence_as_of("2026-08-15T04:00:00Z", max_items)


@pytest.mark.parametrize("offset", [-1, 100_001, True, 2.5, "2"])
def test_as_of_tool_rejects_invalid_offsets(offset):
    with pytest.raises(ValueError, match="offset must be between 0 and 100000"):
        mcp_server.get_evidence_as_of("2026-08-15T04:00:00Z", offset=offset)


def test_as_of_tool_uses_the_fixed_read_route_and_bounds_output(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {
            "evidence": [{"native_id": "one", "public_time_precision": "minute_proxy"}],
            "returned_items": 1,
            "truncated": True,
            "next_offset": 21,
        }

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.get_evidence_as_of("2026-08-15T04:00:00Z", 2, 20))

    assert calls == [(
        "/evidence/as-of",
        {"timestamp": "2026-08-15T04:00:00Z", "limit": "2", "offset": "20"},
    )]
    assert result["available_by"] == "2026-08-15T04:00:00Z"
    assert result["page_offset"] == 20
    assert result["returned_items"] == 1
    assert result["truncated"] is True
    assert result["next_offset"] == 21
    assert result["evidence"][0]["public_time_precision"] == "minute_proxy"


def test_as_of_tool_discloses_when_the_collector_row_cap_is_reached(monkeypatch):
    monkeypatch.setattr(
        mcp_server,
        "_get_json",
        lambda *_args, **_kwargs: {
            "evidence": [{"native_id": str(index)} for index in range(100)],
            "returned_items": 100,
            "truncated": False,
            "next_offset": None,
        },
    )

    result = json.loads(mcp_server.get_evidence_as_of("2026-08-15T04:00:00Z", 100))

    assert result["returned_items"] == 100
    assert result["truncated"] is False
    assert result["next_offset"] is None


def test_as_of_tool_rejects_inconsistent_pagination_metadata(monkeypatch):
    monkeypatch.setattr(
        mcp_server,
        "_get_json",
        lambda *_args, **_kwargs: {
            "evidence": [{"native_id": "one"}],
            "returned_items": 1,
            "truncated": True,
            "next_offset": 99,
        },
    )

    with pytest.raises(RuntimeError, match="inconsistent as-of pagination"):
        mcp_server.get_evidence_as_of("2026-08-15T04:00:00Z", 10, 20)


def test_source_status_tool_reads_source_status(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append(path)
        return {"sources": [{"source_id": "F01", "state": "research"}]}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)

    assert json.loads(mcp_server.get_source_status())["sources"][0]["state"] == "research"
    assert calls == ["/status"]


def test_source_profile_tool_reads_only_bounded_registry_metadata(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {
            "source_id": "F05",
            "state": "research",
            "status": "not_connected",
            "gates": {"G1": False, "G2": False},
            "stored_documents": 0,
            "stored_document_versions": 0,
            "stored_observations": 0,
        }

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.get_source_profile("F05"))

    assert result["state"] == "research"
    assert result["stored_documents"] == 0
    assert calls == [("/sources/F05", None)]


def test_source_profile_tool_accepts_identity_sources(monkeypatch):
    def fake_get_json(path, query=None):
        return {
            "source_id": path.rsplit("/", 1)[1], "state": "research",
            "status": "not_connected", "gates": {"G1": False},
            "stored_documents": 0, "stored_document_versions": 0, "stored_observations": 0,
        }

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    for source_id in ("F19", "F28", "F33"):
        assert json.loads(mcp_server.get_source_profile(source_id))["source_id"] == source_id


@pytest.mark.parametrize("source_id", ["F03", "", "F05/../status"])
def test_source_profile_tool_rejects_unregistered_source_ids(source_id):
    with pytest.raises(ValueError, match="source_id must be one of F01"):
        mcp_server.get_source_profile(source_id)


def test_history_coverage_tool_uses_the_source_scoped_read_route(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"source_id": "F01", "stored_documents": 2, "scope_excluded_filings": 225,
                "state": "research"}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.get_history_coverage("F01"))

    assert result["stored_documents"] == 2
    assert result["scope_excluded_filings"] == 225
    assert calls == [("/evidence/coverage/F01", None)]


@pytest.mark.parametrize("source_id", ["F03", "", "F01/../status"])
def test_history_coverage_rejects_sources_outside_the_sample_allowlist(source_id):
    with pytest.raises(ValueError, match="source_id must be F01 or F02"):
        mcp_server.get_history_coverage(source_id)


def test_search_tool_uses_only_the_bounded_search_route(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {
            "source_id": "F02",
            "total_matching_versions": 1,
            "returned_versions": 1,
            "truncated": False,
            "coverage_scope": "captured filing versions only",
            "records": [{"accession": "0000919574-25-001652"}],
        }

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(
        mcp_server.search_filing_evidence(
            "F02", cik="0001067983", available_from="2025-01-01T00:00:00Z", max_results=5
        )
    )

    assert result["records"][0]["accession"] == "0000919574-25-001652"
    assert calls == [(
        "/evidence/search",
        {
            "source_id": "F02",
            "limit": "5",
            "cik": "0001067983",
            "available_from": "2025-01-01T00:00:00Z",
        },
    )]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"source_id": "F03"}, "source_id must be F01 or F02"),
        ({"source_id": "F01", "cik": "../status"}, "positive SEC CIK"),
        ({"source_id": "F01", "available_from": "2026-01-01"}, "timezone"),
        ({"source_id": "F01", "available_from": "2026-02-01T00:00:00Z", "available_through": "2026-01-01T00:00:00Z"}, "must not be later"),
        ({"source_id": "F01", "max_results": 51}, "max_results must be between 1 and 50"),
    ],
)
def test_search_tool_rejects_unbounded_or_invalid_filters(kwargs, message):
    with pytest.raises(ValueError, match=message):
        mcp_server.search_filing_evidence(**kwargs)


def test_search_tool_rejects_inconsistent_api_bounds(monkeypatch):
    monkeypatch.setattr(
        mcp_server,
        "_get_json",
        lambda *_args, **_kwargs: {
            "source_id": "F01",
            "total_matching_versions": 2,
            "returned_versions": 1,
            "truncated": False,
            "records": [{"accession": "0001193125-26-352200"}],
        },
    )

    with pytest.raises(RuntimeError, match="malformed filing search"):
        mcp_server.search_filing_evidence("F01")


def test_http_helper_uses_get_and_accepts_only_read_routes(monkeypatch):
    requests = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, _size):
            return b'{"sources": []}'

    def fake_open_request(request):
        requests.append(request)
        return FakeResponse()

    monkeypatch.setattr(mcp_server, "_open_request", fake_open_request)
    assert mcp_server._get_json("/status") == {"sources": []}
    assert requests[0].get_method() == "GET"
    assert requests[0].full_url == "http://collector:8080/status"

    with pytest.raises(ValueError, match="Unsupported read route"):
        mcp_server._get_json("/sample/sec-form4")

    assert mcp_server._get_json("/evidence/search", {"source_id": "F01"}) == {"sources": []}
    assert mcp_server._get_json("/evidence/coverage/F01") == {"sources": []}
    assert mcp_server._get_json("/sources/F05") == {"sources": []}
    assert mcp_server._get_json("/sources/F28") == {"sources": []}
    assert mcp_server._get_json("/sources/F33") == {"sources": []}
    assert mcp_server._get_json("/analysis/graph-edges") == {"sources": []}
    assert mcp_server._get_json("/analysis/trends/1067983") == {"sources": []}
    assert mcp_server._get_json("/analysis/resolve") == {"sources": []}
    assert mcp_server._get_json("/analysis/symbol") == {"sources": []}
    assert mcp_server._get_json("/analysis/leads") == {"sources": []}
    assert mcp_server._get_json("/analysis/overlap") == {"sources": []}
    assert mcp_server._get_json("/analysis/fund-exposure") == {"sources": []}
    assert mcp_server._get_json("/analysis/portfolio") == {"sources": []}
    assert mcp_server._get_json("/analysis/risk") == {"sources": []}

    with pytest.raises(ValueError, match="Unsupported read route"):
        mcp_server._get_json("/sources/F03")
    with pytest.raises(ValueError, match="Unsupported read route"):
        mcp_server._get_json("/analysis/trends/../status")


@pytest.mark.parametrize(
    "base",
    ["https://attacker.example", "http://collector:8081", "http://user:pass@collector:8080"],
)
def test_api_base_cannot_be_redirected_outside_the_internal_collector(monkeypatch, base):
    monkeypatch.setattr(mcp_server, "API_BASE", base)

    with pytest.raises(RuntimeError, match="internal HTTP collector"):
        mcp_server._check_api_base()


def test_redirect_handler_refuses_redirect_targets():
    handler = mcp_server._NoRedirectHandler()

    assert handler.redirect_request(
        mcp_server.Request("http://collector:8080/status"),
        None,
        302,
        "Found",
        {"Location": "https://attacker.example/"},
        "https://attacker.example/",
    ) is None


def test_registered_mcp_tools_are_marked_read_only():
    tools = mcp_server.mcp._tool_manager._tools

    assert set(tools) == set(mcp_server.READ_ONLY_TOOL_NAMES)
    for tool in tools.values():
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False
        assert tool.annotations.open_world_hint is False


def test_mcp_tool_contract_matches_the_documented_surface():
    assert mcp_server.READ_ONLY_TOOL_NAMES == frozenset({
        "get_source_status", "get_source_profile", "get_history_coverage",
        "search_filing_evidence", "get_filing_evidence", "get_evidence_as_of",
        "get_manager_trend", "get_graph_edges", "resolve_instrument", "search_leads",
        "get_portfolio_overlap", "get_fund_exposure", "get_portfolio_analysis",
        "get_portfolio_risk", "get_evidence_opinion", "search_documents",
        "resolve_symbol",
    })
    # A mutable or duplicated contract would defeat the guarantee.
    assert isinstance(mcp_server.READ_ONLY_TOOL_NAMES, frozenset)


def test_select_transport_stdio_and_http(monkeypatch):
    assert mcp_server._select_transport(["--stdio"]) == ("stdio", {})
    monkeypatch.delenv("MCP_HOST", raising=False)
    monkeypatch.delenv("MCP_PORT", raising=False)
    transport, kwargs = mcp_server._select_transport([])
    assert transport == "streamable-http"
    assert kwargs["port"] == 8811
    assert kwargs["stateless_http"] is True
    monkeypatch.setenv("MCP_HOST", "127.0.0.1")
    monkeypatch.setenv("MCP_PORT", "9000")
    _, kwargs = mcp_server._select_transport([])
    assert kwargs["host"] == "127.0.0.1"
    assert kwargs["port"] == 9000


def test_main_calls_run_with_the_selected_transport(monkeypatch):
    calls = {}
    monkeypatch.setattr(mcp_server.mcp, "run", lambda **kwargs: calls.update(kwargs))
    mcp_server.main(["--stdio"])
    assert calls["transport"] == "stdio"
    calls.clear()
    mcp_server.main([])
    assert calls["transport"] == "streamable-http"


def test_manager_trend_tool_uses_the_bounded_analysis_route(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"cik": "1067983", "periods": [{"period_end_at": "2026-06-30"}]}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.get_manager_trend("1067983", as_of="2026-09-01T00:00:00Z"))
    assert result["cik"] == "1067983"
    assert calls == [("/analysis/trends/1067983", {
        "max_filings": "8", "top_n": "5", "as_of": "2026-09-01T00:00:00Z",
    })]


@pytest.mark.parametrize("cik", ["", "abc", "0", "../status"])
def test_manager_trend_tool_rejects_invalid_cik(cik):
    with pytest.raises(ValueError, match="positive SEC CIK"):
        mcp_server.get_manager_trend(cik)


def test_manager_trend_tool_rejects_naive_instant():
    with pytest.raises(ValueError, match="timezone"):
        mcp_server.get_manager_trend("1067983", as_of="2026-09-01T00:00:00")


def test_graph_edges_tool_forwards_bounded_filters(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"edges": [{"edge_kind": "entity_link"}]}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.get_graph_edges(entity_id=7, as_of="2026-01-01", limit=10))
    assert result["edges"][0]["edge_kind"] == "entity_link"
    assert calls == [("/analysis/graph-edges", {"limit": "10", "offset": "0",
                                                "entity_id": "7", "as_of": "2026-01-01"})]


@pytest.mark.parametrize("entity_id", [0, -1, True, "7"])
def test_graph_edges_tool_rejects_invalid_entity_id(entity_id):
    with pytest.raises(ValueError, match="entity_id must be a positive integer"):
        mcp_server.get_graph_edges(entity_id=entity_id)


@pytest.mark.parametrize("as_of", ["2026/01/01", "2026-13-01"])
def test_graph_edges_tool_rejects_invalid_date(as_of):
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        mcp_server.get_graph_edges(as_of=as_of)


def test_opinion_tool_forwards_a_bounded_query(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"is_recommendation": True, "evidence_ref_ids": ["status:F01"], "stance": "x"}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.get_evidence_opinion(
        "How does this overlap Berkshire?",
        cik="1067983",
        holdings_json='[{"ticker": "AAA", "weight": 1}]',
    ))
    assert result["is_recommendation"] is True
    assert calls == [("/analysis/opinion", {
        "question": "How does this overlap Berkshire?",
        "max_filings": "8",
        "cik": "1067983",
        "holdings": '[{"ticker": "AAA", "weight": 1}]',
    })]


@pytest.mark.parametrize("question", ["", "   "])
def test_opinion_tool_requires_a_question(question):
    with pytest.raises(ValueError, match="question is required"):
        mcp_server.get_evidence_opinion(question)


def test_opinion_tool_rejects_bad_holdings_json():
    with pytest.raises(ValueError, match="valid JSON"):
        mcp_server.get_evidence_opinion("q", holdings_json="{not-json")
    with pytest.raises(ValueError, match="JSON array"):
        mcp_server.get_evidence_opinion("q", holdings_json='{"ticker": "A"}')


def test_opinion_tool_rejects_malformed_api_response(monkeypatch):
    monkeypatch.setattr(mcp_server, "_get_json", lambda *_a, **_k: {"is_recommendation": False})
    with pytest.raises(RuntimeError, match="malformed opinion"):
        mcp_server.get_evidence_opinion("q")


def test_opinion_tool_accepts_holdings_as_a_list(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"is_recommendation": True, "evidence_ref_ids": ["entity:1"]}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    mcp_server.get_evidence_opinion(
        "q", holdings_json=[{"ticker": "AAA", "value_eur": 100}]
    )
    assert calls == [("/analysis/opinion", {
        "question": "q", "max_filings": "8",
        "holdings": '[{"ticker": "AAA", "value_eur": 100}]',
    })]


def test_resolve_instrument_tool_forwards_a_bounded_query(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"resolved": [{"entity_id": 1}], "unmatched": []}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(
        mcp_server.resolve_instrument(["CIK:0001067983", "Apple Inc"], max_identifiers=10)
    )
    assert result["resolved"][0]["entity_id"] == 1
    assert calls == [(
        "/analysis/resolve",
        {"identifiers": '["CIK:0001067983", "Apple Inc"]', "limit": "10"},
    )]


def test_resolve_instrument_tool_accepts_a_single_bare_string(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"resolved": [], "unmatched": []}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    mcp_server.resolve_instrument("Apple Inc")
    assert calls == [("/analysis/resolve", {"identifiers": '["Apple Inc"]', "limit": "20"})]


def test_resolve_instrument_tool_rejects_malformed_response(monkeypatch):
    monkeypatch.setattr(mcp_server, "_get_json", lambda *_a, **_k: {"resolved": []})
    with pytest.raises(RuntimeError, match="malformed instrument resolution"):
        mcp_server.resolve_instrument(["CIK:1"])


def test_resolve_symbol_tool_forwards_a_bounded_query(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"status": "proposed", "symbol": "AAPL"}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.resolve_symbol("US0378331005"))
    assert result["symbol"] == "AAPL"
    assert calls == [("/analysis/symbol", {"identifier": "US0378331005", "scheme": "ISIN"})]


def test_resolve_symbol_tool_uppercases_scheme_and_forwards_provider(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"status": "unmatched", "symbol": None}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    mcp_server.resolve_symbol("apple", scheme="name", provider="yahoo")
    assert calls == [(
        "/analysis/symbol",
        {"identifier": "apple", "scheme": "NAME", "provider": "yahoo"},
    )]


def test_resolve_symbol_tool_rejects_invalid_input():
    with pytest.raises(ValueError, match="identifier is required"):
        mcp_server.resolve_symbol("   ")
    with pytest.raises(ValueError, match="scheme must be one of"):
        mcp_server.resolve_symbol("X", scheme="WKN")
    with pytest.raises(ValueError, match="provider must be a short token"):
        mcp_server.resolve_symbol("X", provider="a" * 40)


def test_resolve_symbol_tool_rejects_malformed_response(monkeypatch):
    monkeypatch.setattr(mcp_server, "_get_json", lambda *_a, **_k: {"status": "weird"})
    with pytest.raises(RuntimeError, match="malformed symbol resolution"):
        mcp_server.resolve_symbol("US0378331005")


def test_search_leads_tool_forwards_a_bounded_query(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"results": [{"lead_id": 1, "url": "u"}]}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.search_leads(
        "oil", language="es", mode="hybrid", max_results=5,
    ))
    assert result["results"][0]["lead_id"] == 1
    assert calls == [("/analysis/leads", {
        "query": "oil", "mode": "hybrid", "limit": "5", "offset": "0", "language": "es",
    })]


def test_search_leads_tool_rejects_invalid_input():
    with pytest.raises(ValueError, match="query is required"):
        mcp_server.search_leads("   ")
    with pytest.raises(ValueError, match="mode must be one of"):
        mcp_server.search_leads("oil", mode="fuzzy")
    with pytest.raises(ValueError, match="max_results must be between 1 and 50"):
        mcp_server.search_leads("oil", max_results=51)


def test_portfolio_overlap_tool_forwards_a_bounded_query(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"managers": [{"cik": "1067983", "status": "ok"}]}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.get_portfolio_overlap(
        [{"ticker": "AAA", "weight": 1}], ["1067983", "1350694"],
    ))
    assert result["managers"][0]["cik"] == "1067983"
    assert calls == [("/analysis/overlap", {
        "holdings": '[{"ticker": "AAA", "weight": 1}]',
        "managers": "1067983,1350694",
    })]


def test_portfolio_overlap_tool_accepts_a_comma_separated_string(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"managers": []}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    mcp_server.get_portfolio_overlap([{"ticker": "AAA", "weight": 1}], "1067983")
    assert calls[0][1]["managers"] == "1067983"


def test_portfolio_overlap_tool_rejects_invalid_input():
    with pytest.raises(ValueError, match="non-empty list of SEC CIKs"):
        mcp_server.get_portfolio_overlap([{"ticker": "A", "weight": 1}], [])
    with pytest.raises(ValueError, match="positive SEC CIK"):
        mcp_server.get_portfolio_overlap([{"ticker": "A", "weight": 1}], ["abc"])
    with pytest.raises(ValueError, match="at most 5 manager_ciks"):
        mcp_server.get_portfolio_overlap([{"ticker": "A", "weight": 1}], ["1", "2", "3", "4", "5", "6"])


def test_fund_exposure_tool_forwards_a_bounded_query(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"issuers": [{"name": "APPLE INC"}], "countries": []}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.get_fund_exposure("1331971", max_issuers=5))
    assert result["issuers"][0]["name"] == "APPLE INC"
    assert calls == [("/analysis/fund-exposure", {"cik": "1331971", "top": "5"})]


@pytest.mark.parametrize("cik", ["abc", "0"])
def test_fund_exposure_tool_rejects_invalid_cik(cik):
    with pytest.raises(ValueError, match="positive SEC CIK"):
        mcp_server.get_fund_exposure(cik)


def test_fund_exposure_tool_requires_exactly_one_identifier():
    with pytest.raises(ValueError, match="exactly one"):
        mcp_server.get_fund_exposure()
    with pytest.raises(ValueError, match="exactly one"):
        mcp_server.get_fund_exposure(cik="1331971", isin="IE00B4L5Y983")


def test_fund_exposure_tool_forwards_isin(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"issuers": [{"name": "X"}]}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    mcp_server.get_fund_exposure(isin="ie00b4l5y983", max_issuers=5)
    assert calls == [("/analysis/fund-exposure", {"isin": "IE00B4L5Y983", "top": "5"})]


@pytest.mark.parametrize("isin", ["short", "has space!"])
def test_fund_exposure_tool_rejects_bad_isin(isin):
    with pytest.raises(ValueError, match="12 alphanumeric"):
        mcp_server.get_fund_exposure(isin=isin)


def test_portfolio_analysis_tool_forwards_a_bounded_query(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"issuers": [{"key": "cusip:1", "weight": 1.0}]}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.get_portfolio_analysis(
        [{"ticker": "A", "weight": 1}], manager_ciks=["1067983"], max_issuers=10,
    ))
    assert result["issuers"][0]["key"] == "cusip:1"
    assert calls == [("/analysis/portfolio", {
        "holdings": '[{"ticker": "A", "weight": 1}]', "top": "10", "managers": "1067983",
    })]


def test_portfolio_analysis_tool_rejects_malformed_response(monkeypatch):
    monkeypatch.setattr(mcp_server, "_get_json", lambda *_a, **_k: {"issuers": "nope"})
    with pytest.raises(RuntimeError, match="malformed portfolio analysis"):
        mcp_server.get_portfolio_analysis({"holdings": [{"ticker": "A", "weight": 1}]})


def test_portfolio_analysis_tool_forwards_benchmark(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"issuers": []}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    mcp_server.get_portfolio_analysis([{"ticker": "SPY", "weight": 1}], benchmark="SPY")
    assert calls[0][1]["benchmark"] == "SPY"


def test_portfolio_risk_tool_forwards_a_bounded_query(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"status": "ok", "portfolio": {"total_return": 0.1}}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.get_portfolio_risk(
        [{"ticker": "A", "weight": 1}], benchmark="SPY",
    ))
    assert result["status"] == "ok"
    assert calls == [("/analysis/risk", {
        "holdings": '[{"ticker": "A", "weight": 1}]', "benchmark": "SPY",
    })]


def test_portfolio_risk_tool_rejects_malformed_response(monkeypatch):
    monkeypatch.setattr(mcp_server, "_get_json", lambda *_a, **_k: {"status": "weird"})
    with pytest.raises(RuntimeError, match="malformed risk"):
        mcp_server.get_portfolio_risk([{"ticker": "A", "weight": 1}])


@pytest.mark.parametrize("identifiers", ["", [], ["x"] * 51])
def test_resolve_instrument_tool_rejects_invalid_identifiers(identifiers):
    with pytest.raises(ValueError):
        mcp_server.resolve_instrument(identifiers)


def test_search_documents_tool_forwards_a_bounded_query(monkeypatch):
    calls = []

    def fake_get_json(path, query=None):
        calls.append((path, query))
        return {"results": [{"native_id": "acc", "url": "u"}]}

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.search_documents("Apple holdings", cik="1067983", max_results=5))
    assert result["results"][0]["native_id"] == "acc"
    assert calls == [("/evidence/documents/search", {
        "query": "Apple holdings", "limit": "5", "cik": "1067983",
    })]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"query": "   ", "cik": "1"}, "query is required"),
        ({"query": "q"}, "at least one of source_id"),
        ({"query": "q", "source_id": "F03"}, "source_id must be F01 or F02"),
        ({"query": "q", "cik": "x"}, "positive SEC CIK"),
        ({"query": "q", "accession": "bad"}, "SEC format"),
        ({"query": "q", "max_results": 51}, "max_results must be between 1 and 50"),
    ],
)
def test_search_documents_tool_rejects_invalid_input(kwargs, message):
    with pytest.raises(ValueError, match=message):
        mcp_server.search_documents(**kwargs)


def test_cli_filing_evidence_bounds_database_query_and_reports_total(monkeypatch):
    accession = "0001193125-26-352200"
    calls = []
    rows = [
        (
            "F01", accession, "https://www.sec.gov/Archives/filing.txt", "abc123",
            "2026-08-15T04:00:00+00:00", "second", "2026-08-15T04:01:00+00:00",
            "minute_proxy", None, "unknown", f"row-{index}", "field_name", f"literal-{index}",
            f"parsed-{index}", "sec-13f-info-table-xml-0.3.0", [], 3,
        )
        for index in range(2)
    ]

    class FakeResult:
        def fetchall(self):
            return rows

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params):
            calls.append((query, params))
            return FakeResult()

    monkeypatch.setattr(cli, "connect", FakeConnection)
    result = cli.filing_evidence(accession, limit=2, offset=0)

    query, params = calls[0]
    assert "COUNT(*) OVER() AS total_observations" in query
    assert "sec-form345-xml-%%" in query
    assert "LIMIT %s" in query
    assert "OFFSET %s" in query
    assert params == (accession, accession + ":%", 2, 0)
    assert result["total_observations"] == 3
    assert len(result["observations"]) == 2
    assert result["page_offset"] == 0
    assert result["returned_observations"] == 2
    assert result["next_offset"] == 2
    assert result["truncated"] is True
    assert result["observations"][0]["public_time_precision"] == "minute_proxy"


def test_cli_filing_evidence_preserves_total_for_an_empty_page_past_the_end(monkeypatch):
    accession = "0001193125-26-352200"
    calls = []

    class EmptyPage:
        def fetchall(self):
            return []

    class CountResult:
        def fetchone(self):
            return (3,)

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params):
            calls.append((query, params))
            return CountResult() if query.startswith("SELECT COUNT(*)") else EmptyPage()

    monkeypatch.setattr(cli, "connect", FakeConnection)
    result = cli.filing_evidence(accession, limit=2, offset=5)

    assert len(calls) == 2
    assert "OFFSET %s" in calls[0][0]
    assert calls[0][1] == (accession, accession + ":%", 2, 5)
    assert calls[1][1] == (accession, accession + ":%")
    assert result == {
        "observations": [],
        "total_observations": 3,
        "page_offset": 5,
        "returned_observations": 0,
        "next_offset": None,
        "truncated": False,
    }


@pytest.mark.parametrize("limit", [0, 251, True, 2.5, "2"])
def test_cli_filing_evidence_rejects_invalid_limits(limit):
    with pytest.raises(ValueError, match="limit must be between 1 and 250"):
        cli.filing_evidence("0001193125-26-352200", limit=limit)


@pytest.mark.parametrize("offset", [-1, 100_001, True, 2.5, "2"])
def test_cli_filing_evidence_rejects_invalid_offsets(offset):
    with pytest.raises(ValueError, match="offset must be between 0 and 100000"):
        cli.filing_evidence("0001193125-26-352200", offset=offset)


def test_cli_history_coverage_describes_only_the_requested_stored_source(monkeypatch):
    row = (
        "F01", "SEC 13F", "research", "sample_only", 2, 3, 179, 3,
        "2026-08-15T04:00:00Z", "2026-08-15T04:00:00Z",
        "2026-08-15T04:01:00Z", "2026-08-15T04:01:00Z",
        "2026-06-30", "2026-06-30", 225,
    )

    class FakeResult:
        def fetchone(self):
            return row

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params):
            assert "COUNT(DISTINCT dv.document_version_id)" in query
            assert "LEFT(ir.error_text,15)='scope_excluded:'" in query
            assert params == ("F01",)
            return FakeResult()

    monkeypatch.setattr(cli, "connect", FakeConnection)
    result = cli.history_coverage("F01")

    assert result["stored_documents"] == 2
    assert result["stored_document_versions"] == 3
    assert result["state"] == "research"
    assert result["scope_excluded_filings"] == 225
    assert "not operational source coverage" in result["coverage_scope"]


@pytest.mark.parametrize("source_id", ["F03", "../../status"])
def test_cli_history_coverage_rejects_sources_outside_the_sample_allowlist(source_id):
    with pytest.raises(ValueError, match="source_id must be F01 or F02"):
        cli.history_coverage(source_id)


def test_cli_search_bounds_query_by_cik_and_availability(monkeypatch):
    from datetime import UTC, datetime

    calls = []
    row = (
        "F02", "0000919574-25-001652", "https://www.sec.gov/Archives/edgar/data/1067983/x.txt",
        "a" * 64, None, "unknown", "2025-02-26T00:48:58Z", "minute_proxy",
        "2025-02-24", "day", 10, True, 1,
    )

    class FakeResult:
        def fetchall(self):
            return [row]

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params):
            calls.append((query, params))
            return FakeResult()

    monkeypatch.setattr(cli, "connect", FakeConnection)
    result = cli.search_filing_evidence(
        "F02",
        cik="0001067983",
        available_from=datetime(2025, 1, 1, tzinfo=UTC),
        available_through=datetime(2025, 12, 31, tzinfo=UTC),
        limit=10,
    )

    query, params = calls[0]
    assert "COUNT(*) OVER() AS total_records" in query
    assert "d.canonical_url LIKE %s" in query
    assert params == (
        "F02", "1067983", "%/data/1067983/%",
        datetime(2025, 1, 1, tzinfo=UTC), datetime(2025, 1, 1, tzinfo=UTC),
        datetime(2025, 12, 31, tzinfo=UTC), datetime(2025, 12, 31, tzinfo=UTC), 10,
    )
    assert result["records"][0]["contains_unreviewed_sample"] is True
    assert result["total_matching_versions"] == 1


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"source_id": "F03"}, "source_id must be F01 or F02"),
        ({"source_id": "F01", "cik": "0000000000"}, "positive SEC CIK"),
        ({"source_id": "F01", "limit": 101}, "limit must be between 1 and 100"),
    ],
)
def test_cli_search_rejects_invalid_or_unapproved_filters(kwargs, message):
    with pytest.raises(ValueError, match=message):
        cli.search_filing_evidence(**kwargs)


def test_cli_as_of_evidence_labels_public_time_precision(monkeypatch):
    from datetime import UTC, datetime

    row = (
        "F01", "0001193125-26-352200", "https://www.sec.gov/Archives/filing.txt", "abc123",
        "2026-08-15T04:00:00+00:00", "second", "2026-08-15T04:01:00+00:00",
        "minute_proxy", None, "unknown", 1, True,
    )

    class FakeResult:
        def fetchall(self):
            return [row]

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _query, _params):
            return FakeResult()

    monkeypatch.setattr(cli, "connect", FakeConnection)
    result = cli.evidence_as_of(datetime(2026, 8, 15, 4, 2, tzinfo=UTC))[0]

    assert result["public_time_precision"] == "minute_proxy"
    assert "availability_method" not in result
