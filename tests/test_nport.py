import pytest

from observatory.sources import nport as nport_module

N_PORT_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<edgarSubmission xmlns="http://www.sec.gov/edgar/nport">
  <formData>
    <genInfo>
      <seriesName>Example Equity ETF</seriesName>
      <seriesId>S000012345</seriesId>
      <className>Example Equity ETF</className>
      <classId>C000099999</classId>
      <repPdDate>2026-06-30</repPdDate>
      <totAssets>1000000</totAssets>
      <totLiabs>1000</totLiabs>
      <netAssets>999000</netAssets>
    </genInfo>
    <invstOrSecs>
      <invstOrSec>
        <name>APPLE INC</name>
        <lei>HWUPKR0MPOU8FGXBT394</lei>
        <title>Common Stock</title>
        <cusip>037833100</cusip>
        <identifiers><isin value="US0378331005"/></identifiers>
        <balance>1000</balance>
        <valUSD>200000</valUSD>
        <pctVal>20.02</pctVal>
        <assetCat>EC</assetCat>
        <invCountry>US</invCountry>
      </invstOrSec>
      <invstOrSec>
        <name>MICROSOFT CORP</name>
        <cusip>594918104</cusip>
        <identifiers><isin value="US5949181045"/></identifiers>
        <balance>500</balance>
        <valUSD>150000</valUSD>
        <pctVal>15.01</pctVal>
        <assetCat>EC</assetCat>
        <invCountry>US</invCountry>
      </invstOrSec>
      <invstOrSec>
        <name>BUNDESREPUBLIK DEUTSCHLAND</name>
        <cusip>D1815R4S8</cusip>
        <balance>100</balance>
        <valUSD>50000</valUSD>
        <pctVal>5.0</pctVal>
        <assetCat>DBT</assetCat>
        <invCountry>DE</invCountry>
      </invstOrSec>
    </invstOrSecs>
  </formData>
</edgarSubmission>
"""


def test_parse_nport_extracts_fund_and_holdings():
    parsed = nport_module.parse_nport(N_PORT_XML)
    assert parsed["fund"]["series_name"] == "Example Equity ETF"
    assert parsed["fund"]["series_id"] == "S000012345"
    assert parsed["fund"]["report_date"] == "2026-06-30"
    assert parsed["fund"]["net_assets"] == 999000.0
    assert parsed["holdings_count"] == 3
    first = parsed["holdings"][0]
    assert first["name"] == "APPLE INC"
    assert first["cusip"] == "037833100"
    assert first["isin"] == "US0378331005"
    assert first["pct_value"] == 20.02
    assert first["investment_country"] == "US"


def test_summarize_nport_ranks_and_aggregates():
    summary = nport_module.summarize_nport(nport_module.parse_nport(N_PORT_XML), top_n=2)
    assert summary["holdings_count"] == 3
    assert [item["name"] for item in summary["top_holdings"]] == ["APPLE INC", "MICROSOFT CORP"]
    assert summary["value_usd_by_country"]["US"] == 350000.0
    assert summary["count_by_asset_category"]["EC"] == 2


@pytest.mark.parametrize("payload", [b"", b"not xml", b"<root/>"])
def test_parse_nport_rejects_malformed_documents(payload):
    with pytest.raises(nport_module.NportError):
        nport_module.parse_nport(payload)


def test_parse_nport_rejects_entity_declarations():
    bad = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><edgarSubmission><formData/></edgarSubmission>'
    with pytest.raises(nport_module.NportError, match="entity"):
        nport_module.parse_nport(bad)


def test_recent_nport_filings_filters_forms_and_dates():
    submissions = {
        "cik": "12345",
        "filings": {"recent": {
            "accessionNumber": [
                "0001234567-26-000001", "0001234567-26-000002", "0001234567-26-000003",
            ],
            "form": ["N-PORT-P", "10-Q", "N-PORT-P/A"],
            "primaryDocument": ["primary_doc.xml", "q.htm", "primary_doc.xml"],
            "filingDate": ["2026-08-01", "2026-08-02", "2026-09-01"],
            "reportDate": ["2026-06-30", "2026-06-30", "2026-06-30"],
        }},
    }
    rows = nport_module.recent_nport_filings(submissions, "2026-08-15")
    assert [row["accession"] for row in rows] == ["0001234567-26-000003"]
    assert rows[0]["form"] == "N-PORT-P/A"


def test_recent_nport_filings_accepts_the_undashed_sec_form_string():
    submissions = {"cik": "12345", "filings": {"recent": {
        "accessionNumber": ["0001234567-26-000009"],
        "form": ["NPORT-P"],
        "primaryDocument": ["primary_doc.xml"],
        "filingDate": ["2026-08-01"],
        "reportDate": ["2026-06-30"],
    }}}
    rows = nport_module.recent_nport_filings(submissions)
    assert rows and rows[0]["form"] == "NPORT-P"


SHARD_SUBMISSIONS = {"cik": "12345", "filings": {
    "recent": {
        "accessionNumber": ["0001234567-26-000001"],
        "form": ["NPORT-P"],
        "primaryDocument": ["a.xml"],
        "filingDate": ["2026-08-01"],
        "reportDate": ["2026-06-30"],
    },
    "files": [{
        "name": "CIK0000012345-submissions-001.json",
        "filingFrom": "2019-01-01",
        "filingTo": "2025-12-31",
    }],
}}

SHARD_PAYLOAD = {
    "accessionNumber": ["0001234567-20-000002"],
    "form": ["NPORT-P"],
    "primaryDocument": ["b.xml"],
    "filingDate": ["2020-05-01"],
    "reportDate": ["2020-03-31"],
}


def test_company_nport_filings_merges_recent_and_shards():
    rows = nport_module.company_nport_filings(SHARD_SUBMISSIONS, fetch_json=lambda url: SHARD_PAYLOAD)
    assert [row["accession"] for row in rows] == [
        "0001234567-20-000002", "0001234567-26-000001",
    ]
    assert rows[0]["filing_date"] == "2020-05-01"


def test_company_nport_filings_skips_a_shard_outside_the_window():
    def deny(_url):
        raise AssertionError("shard should not be fetched")

    rows = nport_module.company_nport_filings(
        SHARD_SUBMISSIONS, start_date="2026-01-01", fetch_json=deny
    )
    assert [row["accession"] for row in rows] == ["0001234567-26-000001"]


def test_company_nport_filings_rejects_an_unsafe_archive_name():
    bad = {"cik": "12345", "filings": {"recent": SHARD_SUBMISSIONS["filings"]["recent"],
                                       "files": [{"name": "../evil.json",
                                                  "filingFrom": "2019-01-01", "filingTo": "2020-01-01"}]}}
    with pytest.raises(nport_module.NportError, match="unsafe"):
        nport_module.company_nport_filings(bad, fetch_json=lambda url: SHARD_PAYLOAD)


@pytest.mark.parametrize("start,end", [("2026-13-01", None), ("2026-02-01", "2026-01-01")])
def test_company_nport_filings_validates_dates(start, end):
    with pytest.raises(nport_module.NportError):
        nport_module.company_nport_filings(SHARD_SUBMISSIONS, start_date=start, end_date=end)


def test_collect_fund_discovers_across_shards(monkeypatch):
    monkeypatch.setattr(nport_module, "begin_run", lambda *a: 1)
    monkeypatch.setattr(nport_module, "finish_run", lambda *a, **k: None)
    monkeypatch.setattr(nport_module, "_captured_f33_accessions", lambda: set())
    monkeypatch.setattr(
        nport_module, "resolve_schedule_url",
        lambda cik, accession, fetch_json=None: "https://www.sec.gov/x",
    )
    monkeypatch.setattr(
        nport_module, "store_schedule",
        lambda parsed, filing, cik, content, url: {"is_new": True, "observations": 1},
    )

    def fetch_json(url):
        return SHARD_PAYLOAD if "submissions-001" in url else SHARD_SUBMISSIONS

    result = nport_module.collect_fund(
        "12345", execute=True, fetch_json=fetch_json,
        fetch_bytes=lambda url, accept: N_PORT_XML,
    )
    assert result["discovered"] == 2
    assert result["stored_documents"] == 2


def test_fetch_and_parse_rejects_a_non_official_url():
    with pytest.raises(nport_module.NportError, match="official"):
        nport_module.fetch_and_parse("https://evil.example/x.xml")


def test_fetch_and_parse_uses_the_injected_reader():
    parsed = nport_module.fetch_and_parse(
        "https://www.sec.gov/Archives/edgar/data/1/2/primary_doc.xml",
        fetch=lambda url, accept: N_PORT_XML,
    )
    assert parsed["holdings_count"] == 3


SUBMISSIONS = {
    "cik": "12345",
    "filings": {"recent": {
        "accessionNumber": ["0001234567-26-000001"],
        "form": ["N-PORT-P"],
        "primaryDocument": ["primary_doc.xml"],
        "filingDate": ["2026-08-01"],
        "reportDate": ["2026-06-30"],
    }},
}


def test_nport_filings_command_lists_read_only(monkeypatch):
    from observatory.commands import nport as cmd

    monkeypatch.setattr(cmd, "fetch_json", lambda url: SUBMISSIONS)

    class Args:
        command = "nport-filings"
        cik = "12345"
        start = None
        end = None

    result = cmd.run(Args(), parser=None)
    assert result["source"] == "F33"
    assert result["state"] == "research"
    assert result["filings"][0]["accession"] == "0001234567-26-000001"


def test_nport_preview_command_summarizes(monkeypatch):
    from observatory.commands import nport as cmd

    monkeypatch.setattr(
        cmd.nport, "fetch_and_parse", lambda url: nport_module.parse_nport(N_PORT_XML)
    )

    class Args:
        command = "nport-preview"
        url = "https://www.sec.gov/Archives/edgar/data/1/2/primary_doc.xml"
        top = 2

    result = cmd.run(Args(), parser=None)
    assert result["status"] == "preview"
    assert result["holdings_count"] == 3


INDEX_PAYLOAD = {"directory": {"item": [
    {"name": "primary_doc.xml"}, {"name": "R1.htm"}, {"name": "../evil.xml"},
]}}


def test_nport_index_files_keeps_only_safe_names():
    files = nport_module.nport_index_files("12345", "0001234567-26-000001",
                                           fetch_json=lambda url: INDEX_PAYLOAD)
    assert files == ["primary_doc.xml", "R1.htm"]


def test_resolve_schedule_url_prefers_primary_doc():
    url = nport_module.resolve_schedule_url(
        "12345", "0001234567-26-000001", fetch_json=lambda u: INDEX_PAYLOAD
    )
    assert url == (
        "https://www.sec.gov/Archives/edgar/data/12345/000123456726000001/primary_doc.xml"
    )


def test_latest_fund_schedule_resolves_and_parses():
    def fetch_json(url):
        return SUBMISSIONS if "submissions" in url else INDEX_PAYLOAD

    result = nport_module.latest_fund_schedule(
        "12345", fetch_json=fetch_json, fetch_bytes=lambda url, accept: N_PORT_XML
    )
    assert result["filing"]["accession"] == "0001234567-26-000001"
    assert result["parsed"]["holdings_count"] == 3


def test_nport_fund_command_latest(monkeypatch):
    from observatory.commands import nport as cmd

    monkeypatch.setattr(cmd, "fetch_json", lambda url: SUBMISSIONS)
    monkeypatch.setattr(
        cmd.nport, "resolve_schedule_url", lambda cik, accession: "https://www.sec.gov/x/primary_doc.xml"
    )
    monkeypatch.setattr(
        cmd.nport, "fetch_and_parse", lambda url: nport_module.parse_nport(N_PORT_XML)
    )

    class Args:
        command = "nport-fund"
        cik = "12345"
        latest = True
        start = None
        end = None
        top = 2

    result = cmd.run(Args(), parser=None)
    assert result["status"] == "preview"
    assert result["url"].endswith("primary_doc.xml")
    assert result["holdings_count"] == 3


FTS_PAYLOAD = {"hits": {"total": {"value": 3}, "hits": [
    {"_source": {"ciks": ["0001331971"], "display_names": ["John Hancock Funds II  (CIK 0001331971)"],
                 "adsh": "a1", "form": "NPORT-P", "file_date": "2020-01-28", "period_ending": "2019-11-30"}},
    {"_source": {"ciks": ["0001331971"], "display_names": ["John Hancock Funds II  (CIK 0001331971)"],
                 "adsh": "a2", "form": "NPORT-P", "file_date": "2020-04-28", "period_ending": "2020-02-29"}},
    {"_source": {"ciks": ["0000880195"], "display_names": ["FIDELITY ABERDEEN STREET TRUST  (CIK 0000880195)"],
                 "adsh": "a3", "form": "NPORT-P", "file_date": "2026-05-26", "period_ending": "2026-03-31"}},
]}}


def test_search_fund_ciks_aggregates_and_ranks():
    result = nport_module.search_fund_ciks("Vanguard", fetch_json=lambda url: FTS_PAYLOAD)
    assert result["query"] == "Vanguard"
    assert result["total_hits"] == 3
    assert result["candidates"][0]["cik"] == "1331971"
    assert result["candidates"][0]["matches"] == 2
    assert result["candidates"][1]["cik"] == "880195"


@pytest.mark.parametrize("query", ["", "   ", "x" * 201])
def test_search_fund_ciks_validates_query(query):
    with pytest.raises(nport_module.NportError):
        nport_module.search_fund_ciks(query)


def test_search_fund_ciks_reports_unavailable():
    def boom(_url):
        raise RuntimeError("HTTP 500")

    with pytest.raises(nport_module.NportError, match="unavailable"):
        nport_module.search_fund_ciks("Vanguard", fetch_json=boom)


def test_fund_search_command(monkeypatch):
    from observatory.commands import nport as cmd

    monkeypatch.setattr(
        cmd.nport, "search_fund_ciks",
        lambda query, limit: {"query": query, "candidates": [{"cik": "880195"}]},
    )

    class Args:
        command = "fund-search"
        query = "Vanguard"
        limit = 100

    result = cmd.run(Args(), parser=None)
    assert result["status"] == "search"
    assert result["candidates"][0]["cik"] == "880195"


FILING2 = {"accession": "0001234567-26-000001", "form": "NPORT-P",
           "filing_date": "2026-08-01", "report_date": "2026-06-30"}


def test_store_schedule_writes_document_and_observations(monkeypatch):
    inserts = {"count": 0}
    monkeypatch.setattr(nport_module, "store_document", lambda **kwargs: (11, True))

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _query, _params):
            inserts["count"] += 1

    monkeypatch.setattr(nport_module, "connect", lambda: Conn())
    parsed = nport_module.parse_nport(N_PORT_XML)
    result = nport_module.store_schedule(
        parsed, FILING2, cik="12345", content=N_PORT_XML, url="https://www.sec.gov/x"
    )
    assert result["is_new"] is True
    assert result["observations"] == 4  # 1 fund header + 3 holdings
    assert inserts["count"] == 4


def test_store_schedule_skips_observations_for_an_existing_version(monkeypatch):
    monkeypatch.setattr(nport_module, "store_document", lambda **kwargs: (11, False))
    monkeypatch.setattr(nport_module, "connect", lambda: (_ for _ in ()).throw(AssertionError()))
    parsed = nport_module.parse_nport(N_PORT_XML)
    result = nport_module.store_schedule(
        parsed, FILING2, cik="12345", content=N_PORT_XML, url="https://www.sec.gov/x"
    )
    assert result == {"document_version_id": 11, "is_new": False, "observations": 0}


def test_collect_fund_preview_lists_filings(monkeypatch):
    result = nport_module.collect_fund("12345", fetch_json=lambda url: SUBMISSIONS)
    assert result["status"] == "preview"
    assert result["eligible_filings"] == 1


def test_collect_fund_execute_stores(monkeypatch):
    def fetch_json(url):
        return SUBMISSIONS if "submissions" in url else INDEX_PAYLOAD

    monkeypatch.setattr(nport_module, "begin_run", lambda *a: 1)
    monkeypatch.setattr(nport_module, "finish_run", lambda *a, **k: None)
    monkeypatch.setattr(nport_module, "_captured_f33_accessions", lambda: set())
    monkeypatch.setattr(
        nport_module, "store_schedule",
        lambda parsed, filing, cik, content, url: {"is_new": True, "observations": 4},
    )
    result = nport_module.collect_fund(
        "12345", execute=True, fetch_json=fetch_json,
        fetch_bytes=lambda url, accept: N_PORT_XML,
    )
    assert result["status"] == "captured"
    assert result["stored_documents"] == 1
    assert result["results"][0]["holdings"] == 3


def test_collect_fund_skips_already_captured(monkeypatch):
    monkeypatch.setattr(nport_module, "begin_run", lambda *a: 1)
    monkeypatch.setattr(nport_module, "finish_run", lambda *a, **k: None)
    monkeypatch.setattr(
        nport_module, "_captured_f33_accessions", lambda: {"0001234567-26-000001"}
    )
    result = nport_module.collect_fund(
        "12345", execute=True, fetch_json=lambda url: SUBMISSIONS,
        fetch_bytes=lambda url, accept: N_PORT_XML,
    )
    assert result["already_captured"] == 1
    assert result["stored_documents"] == 0
    assert result["results"] == []


def test_captured_fund_schedule_reconstructs(monkeypatch):
    rows = [
        ("fund_header", {"series_name": "Fund", "series_id": "S1"}),
        ("holding_record", {"name": "A", "cusip": "1", "pct_value": 1.0}),
    ]

    class Result:
        def fetchall(self):
            return rows

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _query, _params):
            return Result()

    monkeypatch.setattr(nport_module, "connect", lambda: Conn())
    out = nport_module.captured_fund_schedule("12345")
    assert out["holdings_count"] == 1
    assert out["fund"]["series_name"] == "Fund"


def test_nport_collect_command_preview(monkeypatch):
    from observatory.commands import nport as cmd

    monkeypatch.setattr(
        cmd.nport, "collect_fund",
        lambda cik, execute, start_date, end_date, max_filings=None:
            {"source": "F33", "status": "preview", "cik": cik},
    )

    class Args:
        command = "nport-collect"
        cik = "12345"
        start = None
        end = None
        execute = False

    result = cmd.run(Args(), parser=None)
    assert result["status"] == "preview"
    assert result["cik"] == "12345"


def test_refresh_watched_collects_each_watched_fund(monkeypatch):
    from observatory import settings, watchlist

    monkeypatch.setattr(
        watchlist, "list_watchlist",
        lambda source_id=None: [{"scheme": "CIK", "identifier": "1331971", "label": "X"}],
    )
    monkeypatch.setattr(settings, "get_value", lambda *a, **k: None)
    monkeypatch.setattr(
        nport_module, "collect_fund",
        lambda cik, execute, start_date, fetch_json=None, fetch_bytes=None, max_filings=None:
            {"status": "captured", "discovered": 3, "stored_documents": 2},
    )
    result = nport_module.refresh_watched(execute=True, since_days=30)
    assert result["watched"] == 1
    assert result["stored_documents"] == 2
    assert result["results"][0]["cik"] == "1331971"


def test_refresh_watched_reads_depth_from_settings(monkeypatch):
    from observatory import settings, watchlist

    monkeypatch.setattr(
        watchlist, "list_watchlist",
        lambda source_id=None: [{"scheme": "CIK", "identifier": "1331971", "label": "X"}],
    )
    monkeypatch.setattr(
        settings, "get_value",
        lambda source_id, key, default=None: {"nport.since_days": "200", "nport.max_filings": "25"}.get(key, default),
    )
    captured = {}

    def fake_collect(cik, execute, start_date, fetch_json=None, fetch_bytes=None, max_filings=None):
        captured["max_filings"] = max_filings
        return {"status": "preview", "discovered": 0, "stored_documents": 0}

    monkeypatch.setattr(nport_module, "collect_fund", fake_collect)
    result = nport_module.refresh_watched(execute=False)
    assert result["settings"] == {"since_days": 200, "max_filings": 25}
    assert captured["max_filings"] == 25


def test_collect_fund_caps_the_number_of_filings(monkeypatch):
    submissions = {"cik": "12345", "filings": {"recent": {
        "accessionNumber": ["0001234567-26-000001", "0001234567-26-000002"],
        "form": ["NPORT-P", "NPORT-P"],
        "primaryDocument": ["a.xml", "b.xml"],
        "filingDate": ["2026-07-01", "2026-08-01"],
        "reportDate": ["2026-06-30", "2026-07-31"],
    }}}
    monkeypatch.setattr(nport_module, "begin_run", lambda *a: 1)
    monkeypatch.setattr(nport_module, "finish_run", lambda *a, **k: None)
    monkeypatch.setattr(nport_module, "_captured_f33_accessions", lambda: set())
    monkeypatch.setattr(
        nport_module, "store_schedule",
        lambda parsed, filing, cik, content, url: {"is_new": True, "observations": 1},
    )
    result = nport_module.collect_fund(
        "12345", execute=True, max_filings=1,
        fetch_json=lambda url: submissions if "submissions" in url else INDEX_PAYLOAD,
        fetch_bytes=lambda url, accept: N_PORT_XML,
    )
    assert result["discovered"] == 1
    assert result["results"][0]["accession"] == "0001234567-26-000002"


def test_nport_watch_commands(monkeypatch):
    from observatory.commands import nport as cmd

    monkeypatch.setattr(cmd, "watch_add", lambda s, scheme, i, label: {"added": True})
    monkeypatch.setattr(cmd, "watch_remove", lambda s, scheme, i: {"removed": True})
    monkeypatch.setattr(cmd, "list_watchlist", lambda sid: [{"identifier": "1"}])
    monkeypatch.setattr(cmd, "nport", type("N", (), {"refresh_watched": staticmethod(lambda execute, since_days, max_filings=None: {"mode": "dry_run"})}))

    class AddArgs:
        command = "nport-watch-add"
        cik = "1331971"
        label = "X"

    assert cmd.run(AddArgs(), parser=None)["added"] is True

    class ListArgs:
        command = "nport-watch-list"

    assert cmd.run(ListArgs(), parser=None)["watchlist"][0]["identifier"] == "1"

    class RefreshArgs:
        command = "nport-refresh"
        execute = False
        since_days = 30

    assert cmd.run(RefreshArgs(), parser=None)["mode"] == "dry_run"


def test_nport_config_command(monkeypatch):
    from observatory.commands import nport as cmd

    monkeypatch.setattr(cmd, "all_values", lambda sid: [{"key": "nport.max_filings", "value": "25"}])
    monkeypatch.setattr(
        cmd, "set_value", lambda sid, key, value: {"source_id": sid, "key": key, "value": str(value)}
    )

    class Show:
        command = "nport-config"
        since_days = None
        max_filings = None

    assert cmd.run(Show(), parser=None)["settings"][0]["key"] == "nport.max_filings"

    class SetArgs:
        command = "nport-config"
        since_days = None
        max_filings = 25

    result = cmd.run(SetArgs(), parser=None)
    assert result["changed"][0]["key"] == "nport.max_filings"


def test_portfolio_analysis_command(monkeypatch):
    from observatory.commands import nport as cmd

    monkeypatch.setattr(cmd, "load_holdings_file", lambda path: [{"cusip": "1", "weight": 1}])
    monkeypatch.setattr(
        "observatory.cli.portfolio_analysis_view",
        lambda holdings, manager_ciks=None, as_of=None, top_n=20, benchmark=None: {"issuers": [{"key": "x"}]},
    )

    class Args:
        command = "portfolio-analysis"
        holdings = "h.json"
        managers = None
        as_of = None
        top = 20

    result = cmd.run(Args(), parser=None)
    assert result["status"] == "analysis"
    assert result["issuers"][0]["key"] == "x"


def test_fund_holdings_import_command(monkeypatch):
    from observatory.commands import nport as cmd

    monkeypatch.setattr(cmd, "load_holdings_file", lambda path: [{"name": "A", "weight": 1}])
    monkeypatch.setattr(
        cmd.ucits, "import_fund_holdings",
        lambda scheme, identifier, holdings, fund_name=None, as_of=None, execute=False, **kwargs:
            {"status": "preview", "holdings_count": 1},
    )

    class Args:
        command = "fund-holdings-import"
        isin = "IE00B4L5Y983"
        file = "h.json"
        name = None
        as_of = None
        adapter = "generic"
        column_map = None
        execute = False

    result = cmd.run(Args(), parser=None)
    assert result["status"] == "preview"


def test_fund_exposure_command_by_isin(monkeypatch):
    from observatory.commands import nport as cmd
    import observatory.cli as cli_mod

    monkeypatch.setattr(
        cli_mod, "fund_exposure_isin",
        lambda isin, top_n=20: {"source": "F35", "status": "preview"},
    )

    class Args:
        command = "fund-exposure"
        cik = None
        isin = "IE00B4L5Y983"
        top = 20
        captured = False

    result = cmd.run(Args(), parser=None)
    assert result["source"] == "F35"
