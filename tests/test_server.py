import json
import threading
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

from observatory import server


ACCESSION = "0000919574-25-001652"


@pytest.fixture
def evidence_api(monkeypatch):
    calls = []

    def fake_filing_evidence(accession, limit=100, offset=0):
        calls.append((accession, limit, offset))
        next_offset = offset + 1 if offset + 1 < 3 else None
        return {
            "observations": [{"accession": accession}],
            "total_observations": 3,
            "page_offset": offset,
            "returned_observations": 1,
            "next_offset": next_offset,
            "truncated": next_offset is not None,
        }

    def fake_search_filing_evidence(**kwargs):
        calls.append(("search", kwargs))
        return {
            "source_id": kwargs["source_id"],
            "total_matching_versions": 1,
            "returned_versions": 1,
            "truncated": False,
            "records": [{"accession": ACCESSION}],
        }

    def fake_history_coverage(source_id):
        calls.append(("coverage", source_id))
        return {"source_id": source_id, "stored_documents": 1}

    def fake_source_profile(source_id):
        calls.append(("profile", source_id))
        return {"source_id": source_id, "state": "research", "stored_documents": 0}

    def fake_evidence_as_of(cut, limit=100, offset=0):
        calls.append(("as-of", cut, limit, offset))
        return [{"native_id": str(offset + index)} for index in range(limit)]

    def fake_manager_trend(cik, as_of=None, max_filings=8, top_n=5):
        calls.append(("trend", cik, as_of, max_filings, top_n))
        return {"cik": cik, "periods": []}

    def fake_entity_edges(entity_id=None, as_of=None, limit=100, offset=0):
        calls.append(("graph", entity_id, as_of, limit, offset))
        return {"edges": [], "returned_edges": 0, "truncated": False, "next_offset": None}

    def fake_assemble_evidence(question, **kwargs):
        calls.append(("opinion-assemble", question, kwargs))
        return {"question": question, "evidence_refs": [{"id": "status:F01"}], "limitations": []}

    def fake_synthesize_opinion(_evidence):
        calls.append(("opinion-synthesize",))
        return {"is_recommendation": True, "evidence_ref_ids": ["status:F01"], "stance": "x"}

    def fake_search_captured_originals(**kwargs):
        calls.append(("docsearch", kwargs))
        return {"results": [{"native_id": "acc"}], "documents_indexed": 1}

    monkeypatch.setattr(server, "filing_evidence", fake_filing_evidence)
    monkeypatch.setattr(server, "evidence_as_of", fake_evidence_as_of)
    monkeypatch.setattr(server, "search_filing_evidence", fake_search_filing_evidence)
    monkeypatch.setattr(server, "history_coverage", fake_history_coverage)
    monkeypatch.setattr(server, "source_profile", fake_source_profile)
    monkeypatch.setattr(server, "manager_trend", fake_manager_trend)
    monkeypatch.setattr(server, "entity_edges", fake_entity_edges)
    monkeypatch.setattr(server, "assemble_evidence", fake_assemble_evidence)
    monkeypatch.setattr(server, "synthesize_opinion", fake_synthesize_opinion)
    monkeypatch.setattr(server, "search_captured_originals", fake_search_captured_originals)
    monkeypatch.setattr(server.Handler, "log_message", lambda *_args: None)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    worker = threading.Thread(target=httpd.serve_forever, daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}", calls
    finally:
        httpd.shutdown()
        httpd.server_close()
        worker.join(timeout=2)


def request_json(url):
    with urlopen(url, timeout=2) as response:
        return response.status, json.loads(response.read())


def test_as_of_route_returns_a_page_and_cursor(evidence_api):
    base_url, calls = evidence_api

    status, payload = request_json(
        f"{base_url}/evidence/as-of?timestamp=2026-08-15T04%3A00%3A00Z&limit=2&offset=7"
    )

    assert status == 200
    assert payload == {
        "evidence": [{"native_id": "7"}, {"native_id": "8"}],
        "returned_items": 2,
        "truncated": True,
        "next_offset": 9,
    }
    assert len(calls) == 1
    assert calls[0][0] == "as-of"
    assert calls[0][1].isoformat() == "2026-08-15T04:00:00+00:00"
    assert calls[0][2:] == (3, 7)


@pytest.mark.parametrize(
    ("query", "expected_error"),
    [
        ("timestamp=2026-08-15T04%3A00%3A00", "timestamp_must_include_timezone"),
        ("timestamp=2026-08-15T04%3A00%3A00Z&limit=101", "limit_out_of_range"),
        ("timestamp=2026-08-15T04%3A00%3A00Z&offset=-1", "offset_must_be_integer"),
        ("timestamp=2026-08-15T04%3A00%3A00Z&offset=100001", "offset_out_of_range"),
        ("timestamp=2026-08-15T04%3A00%3A00Z&extra=yes", "unsupported_query_parameter"),
    ],
)
def test_as_of_route_rejects_invalid_pagination(evidence_api, query, expected_error):
    base_url, calls = evidence_api

    with pytest.raises(HTTPError) as error:
        urlopen(f"{base_url}/evidence/as-of?{query}", timeout=2)

    assert error.value.code == 400
    assert json.loads(error.value.read()) == {"error": expected_error}
    assert calls == []


def test_filing_evidence_route_defaults_limit_and_returns_structured_counts(evidence_api):
    base_url, calls = evidence_api

    status, payload = request_json(f"{base_url}/evidence/filings/{ACCESSION}")

    assert status == 200
    assert calls == [(ACCESSION, 100, 0)]
    assert payload == {
        "observations": [{"accession": ACCESSION}],
        "total_observations": 3,
        "page_offset": 0,
        "returned_observations": 1,
        "next_offset": 1,
        "truncated": True,
    }


def test_filing_evidence_route_passes_a_valid_limit(evidence_api):
    base_url, calls = evidence_api

    status, payload = request_json(f"{base_url}/evidence/filings/{ACCESSION}?limit=250")

    assert status == 200
    assert calls == [(ACCESSION, 250, 0)]
    assert payload["observations"] == [{"accession": ACCESSION}]


def test_filing_evidence_route_passes_a_valid_offset(evidence_api):
    base_url, calls = evidence_api

    status, payload = request_json(
        f"{base_url}/evidence/filings/{ACCESSION}?limit=2&offset=1"
    )

    assert status == 200
    assert calls == [(ACCESSION, 2, 1)]
    assert payload["page_offset"] == 1
    assert payload["next_offset"] == 2


@pytest.mark.parametrize(
    ("query", "expected_error"),
    [
        ("limit=", "limit_must_be_integer"),
        ("limit=1.5", "limit_must_be_integer"),
        ("limit=1&limit=2", "one_limit_required"),
        ("limit=0", "limit_out_of_range"),
        ("limit=251", "limit_out_of_range"),
        ("offset=", "offset_must_be_integer"),
        ("offset=1.5", "offset_must_be_integer"),
        ("offset=1&offset=2", "one_offset_required"),
        ("offset=100001", "offset_out_of_range"),
        ("other=value", "unsupported_query_parameter"),
    ],
)
def test_filing_evidence_route_rejects_bad_limits_with_http_400(
    evidence_api, query, expected_error
):
    base_url, calls = evidence_api

    with pytest.raises(HTTPError) as error:
        urlopen(f"{base_url}/evidence/filings/{ACCESSION}?{query}", timeout=2)

    assert error.value.code == 400
    assert json.loads(error.value.read()) == {"error": expected_error}
    assert calls == []


def test_search_evidence_route_parses_bounded_filters(evidence_api):
    base_url, calls = evidence_api

    status, payload = request_json(
        f"{base_url}/evidence/search?source_id=F02&cik=0001067983&available_from=2025-01-01T00%3A00%3A00Z&limit=7"
    )

    assert status == 200
    assert payload["records"][0]["accession"] == ACCESSION
    assert calls[0][0] == "search"
    assert calls[0][1]["source_id"] == "F02"
    assert calls[0][1]["cik"] == "0001067983"
    assert calls[0][1]["limit"] == 7
    assert calls[0][1]["available_from"].isoformat() == "2025-01-01T00:00:00+00:00"


@pytest.mark.parametrize(
    ("query", "expected_error"),
    [
        ("", "one_source_id_required"),
        ("source_id=F03", "source_id must be F01 or F02"),
        ("source_id=F01&limit=101", "limit_out_of_range"),
        ("source_id=F01&cik=bad", "cik must be a positive SEC CIK with 1 to 10 digits"),
        ("source_id=F01&available_from=2025-01-01", "available_from_must_include_timezone"),
        ("source_id=F01&available_from=2026-02-01T00%3A00%3A00Z&available_through=2026-01-01T00%3A00%3A00Z", "available_from_must_not_be_later_than_available_through"),
        ("source_id=F01&unknown=yes", "unsupported_query_parameter"),
    ],
)
def test_search_evidence_route_rejects_invalid_filters(evidence_api, query, expected_error):
    base_url, calls = evidence_api

    with pytest.raises(HTTPError) as error:
        urlopen(f"{base_url}/evidence/search?{query}", timeout=2)

    assert error.value.code == 400
    assert json.loads(error.value.read()) == {"error": expected_error}
    assert calls == []


def test_history_coverage_route_is_source_allowlisted(evidence_api):
    base_url, calls = evidence_api

    status, payload = request_json(f"{base_url}/evidence/coverage/F01")

    assert status == 200
    assert payload == {"source_id": "F01", "stored_documents": 1}
    assert calls == [("coverage", "F01")]

    with pytest.raises(HTTPError) as error:
        urlopen(f"{base_url}/evidence/coverage/F03", timeout=2)
    assert error.value.code == 404


def test_source_profile_route_returns_only_known_sources(evidence_api):
    base_url, calls = evidence_api

    status, payload = request_json(f"{base_url}/sources/F05")

    assert status == 200
    assert payload == {"source_id": "F05", "state": "research", "stored_documents": 0}
    assert calls == [("profile", "F05")]

    status, payload = request_json(f"{base_url}/sources/F28")
    assert status == 200
    assert payload["source_id"] == "F28"
    assert calls[-1] == ("profile", "F28")

    with pytest.raises(HTTPError) as error:
        urlopen(f"{base_url}/sources/F03", timeout=2)
    assert error.value.code == 404

    with pytest.raises(HTTPError) as error:
        urlopen(f"{base_url}/sources/F05?unexpected=yes", timeout=2)
    assert error.value.code == 400
    assert json.loads(error.value.read()) == {"error": "unsupported_query_parameter"}


def test_trend_route_parses_bounded_filters(evidence_api):
    base_url, calls = evidence_api

    status, payload = request_json(f"{base_url}/analysis/trends/1067983?max_filings=4&top_n=3")

    assert status == 200
    assert payload == {"cik": "1067983", "periods": []}
    assert calls == [("trend", "1067983", None, 4, 3)]


@pytest.mark.parametrize(
    ("query", "expected_error"),
    [
        ("max_filings=0", "max_filings_out_of_range"),
        ("top_n=abc", "top_n_must_be_integer"),
        ("as_of=2026-01-01", "as_of_must_include_timezone"),
        ("other=1", "unsupported_query_parameter"),
    ],
)
def test_trend_route_rejects_invalid_query(evidence_api, query, expected_error):
    base_url, calls = evidence_api

    with pytest.raises(HTTPError) as error:
        urlopen(f"{base_url}/analysis/trends/1067983?{query}", timeout=2)

    assert error.value.code == 400
    assert json.loads(error.value.read()) == {"error": expected_error}
    assert calls == []


def test_graph_route_parses_filters_and_defaults(evidence_api):
    base_url, calls = evidence_api

    status, payload = request_json(
        f"{base_url}/analysis/graph-edges?entity_id=7&as_of=2026-01-01&limit=10"
    )

    assert status == 200
    assert payload["edges"] == []
    assert calls == [("graph", 7, "2026-01-01", 10, 0)]


@pytest.mark.parametrize(
    ("query", "expected_error"),
    [
        ("entity_id=0", "entity_id_must_be_positive_integer"),
        ("as_of=2026/01/01", "as_of_must_be_a_date"),
        ("limit=300", "limit_out_of_range"),
    ],
)
def test_graph_route_rejects_invalid_query(evidence_api, query, expected_error):
    base_url, calls = evidence_api

    with pytest.raises(HTTPError) as error:
        urlopen(f"{base_url}/analysis/graph-edges?{query}", timeout=2)

    assert error.value.code == 400
    assert json.loads(error.value.read()) == {"error": expected_error}
    assert calls == []


def test_opinion_route_parses_bounded_input(evidence_api):
    base_url, calls = evidence_api

    status, payload = request_json(
        f"{base_url}/analysis/opinion?question=Why%20overlap%3F&cik=1067983&max_filings=4"
    )

    assert status == 200
    assert payload["is_recommendation"] is True
    assert calls == [
        ("opinion-assemble", "Why overlap?", {"cik": "1067983", "portfolio_holdings": None,
                                              "as_of": None, "max_filings": 4}),
        ("opinion-synthesize",),
    ]


@pytest.mark.parametrize(
    ("query", "expected_error"),
    [
        ("cik=1067983", "one_question_required"),
        ("question=q&cik=0", "cik_must_be_a_positive_integer"),
        ("question=q&holdings=notjson", "holdings_must_be_json"),
        ("question=q&holdings=%7B%7D", "holdings_must_be_a_list"),
        ("question=q&max_filings=0", "max_filings_out_of_range"),
        ("question=q&other=1", "unsupported_query_parameter"),
    ],
)
def test_opinion_route_rejects_invalid_query(evidence_api, query, expected_error):
    base_url, calls = evidence_api

    with pytest.raises(HTTPError) as error:
        urlopen(f"{base_url}/analysis/opinion?{query}", timeout=2)

    assert error.value.code == 400
    assert json.loads(error.value.read()) == {"error": expected_error}
    assert calls == []


def test_refresh_route_requires_auth_and_calls_refresh(evidence_api, monkeypatch):
    from urllib.request import Request

    base_url, _calls = evidence_api
    monkeypatch.setenv("COLLECTOR_TOKEN", "secret")
    monkeypatch.setattr(server, "refresh_approved", lambda since_days: {"since_days": since_days})

    with pytest.raises(HTTPError) as error:
        urlopen(Request(f"{base_url}/collect/refresh", data=b'{"since_days": 3}', method="POST"), timeout=2)
    assert error.value.code == 401

    request = Request(
        f"{base_url}/collect/refresh", data=b'{"since_days": 3}',
        headers={"Authorization": "Bearer secret"}, method="POST",
    )
    with urlopen(request, timeout=2) as response:
        assert response.status == 200
        assert json.loads(response.read()) == {"since_days": 3}


def test_document_search_route_parses_scope(evidence_api):
    base_url, calls = evidence_api

    status, payload = request_json(
        f"{base_url}/evidence/documents/search?query=Apple&cik=1067983&limit=5"
    )

    assert status == 200
    assert payload["results"][0]["native_id"] == "acc"
    assert calls == [("docsearch", {"query": "Apple", "cik": "1067983", "limit": 5})]


@pytest.mark.parametrize(
    ("query", "expected_error"),
    [
        ("", "one_query_required"),
        ("query=q", "one_scope_required"),
        ("query=q&source_id=F03", "source_id must be F01 or F02"),
        ("query=q&cik=0", "cik_must_be_a_positive_integer"),
        ("query=q&accession=bad", "accession_must_be_sec_format"),
        ("query=q&cik=1&limit=0", "limit_out_of_range"),
        ("query=q&cik=1&other=1", "unsupported_query_parameter"),
    ],
)
def test_document_search_route_rejects_invalid_query(evidence_api, query, expected_error):
    base_url, calls = evidence_api

    with pytest.raises(HTTPError) as error:
        urlopen(f"{base_url}/evidence/documents/search?{query}", timeout=2)

    assert error.value.code == 400
    assert json.loads(error.value.read()) == {"error": expected_error}
    assert calls == []
