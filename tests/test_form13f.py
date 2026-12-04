import pytest
from datetime import date

from observatory import form13f
from observatory.form13f import (
    _availability_proxy, _day_at_utc, backfill_approved_13f,
    collect_form13f, parse_information_table,
)


FIXTURE = b"""<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<informationTable>
  <infoTable>
    <nameOfIssuer>EXAMPLE CORP</nameOfIssuer>
    <titleOfClass>COM</titleOfClass>
    <cusip>123456789</cusip>
    <value>001,234</value>
    <shrsOrPrnAmt><sshPrnamt>000100</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt>
    <putCall>Call</putCall>
  </infoTable>
</informationTable>"""


def test_parses_13f_rows_as_filed_strings_and_keeps_xml_evidence():
    rows = parse_information_table(FIXTURE)

    assert len(rows) == 1
    row = rows[0]
    assert row["source_location"] == "/informationTable/infoTable[1]"
    assert row["field_name"] == "holding_record"
    assert row["parsed_value"]["value"] == "001,234"
    assert row["parsed_value"]["shrsOrPrnAmt"]["sshPrnamt"] == "000100"
    assert row["parsed_value"]["putCall"] == "Call"
    assert "<value>001,234</value>" in row["literal_value"]


def test_supports_empty_information_table_without_inventing_rows():
    assert parse_information_table(b"<informationTable />") == []


@pytest.mark.parametrize("content, message", [
    (b"<informationTable>", "malformed"),
    (b"<submissionType>13F-HR</submissionType>", "not an informationTable"),
    (b"<!DOCTYPE informationTable [<!ENTITY x 'bad'>]><informationTable />", "entity"),
])
def test_rejects_invalid_or_unsafe_xml(content, message):
    with pytest.raises(ValueError, match=message):
        parse_information_table(content)


def test_date_precision_and_conservative_filing_day_availability():
    assert _day_at_utc("2026-06-30").isoformat() == "2026-06-30T00:00:00+00:00"
    assert _availability_proxy("2026-08-14").isoformat() == "2026-08-15T03:59:59.999000+00:00"


def test_backfill_is_dry_run_by_default_and_limited_to_approved_managers(monkeypatch):
    def submissions(cik, rows):
        return {"cik": cik, "filings": {"recent": {
            "accessionNumber": [row[0] for row in rows],
            "form": ["13F-HR"] * len(rows),
            "primaryDocument": ["primary.xml"] * len(rows),
            "filingDate": [row[1] for row in rows],
            "reportDate": [row[2] for row in rows],
            "acceptanceDateTime": [f"{row[1]}T12:00:00.000Z" for row in rows],
        }}}

    payloads = {
        "1067983": submissions("1067983", [
            ("0001067983-25-000001", "2025-02-14", "2024-12-31"),
            ("0001067983-26-000001", "2026-02-14", "2025-12-31"),
        ]),
        "1350694": submissions("1350694", [
            ("0001350694-25-000001", "2025-02-14", "2024-12-31"),
        ]),
    }
    def fake_fetch_json(url):
        cik = url.rsplit("CIK", 1)[1].split(".json", 1)[0].lstrip("0")
        return payloads[cik]

    monkeypatch.setattr(form13f, "fetch_json", fake_fetch_json)
    monkeypatch.setattr(form13f, "_captured_13f_accessions", lambda: set())
    monkeypatch.setattr(form13f, "collect_form13f", lambda *args: pytest.fail("dry run must not capture"))

    result = backfill_approved_13f(date(2025, 1, 1), date(2026, 10, 4), batch_size=2)

    assert result["mode"] == "dry_run"
    assert result["status"] == "sample_only"
    assert result["eligible_filings"] == 3
    assert result["selected_filings"] == 2
    assert result["remaining_filings"] == 3
    assert result["resume_safe"] is True
    assert result["coverage_scope"].startswith("approved CIKs")
    assert [row["filing_date"] for row in result["planned_accessions"]] == [
        "2025-02-14", "2025-02-14"
    ]


def test_backfill_rejects_13f_history_before_xml_dataset_era():
    with pytest.raises(ValueError, match="separate legacy-format parser"):
        backfill_approved_13f(date(2013, 6, 30), date(2026, 10, 4))


def test_single_filing_capture_finds_accession_in_archived_submissions(monkeypatch):
    accession = "0001067983-16-000001"
    submissions = {"cik": "1067983", "filings": {"recent": {
        "accessionNumber": [], "form": [], "primaryDocument": [],
        "filingDate": [], "reportDate": [], "acceptanceDateTime": [],
    }}}
    filing = {"accession": accession, "form": "13F-HR", "filing_date": "2016-05-16",
              "report_date": "2016-03-31", "accepted": "2016-05-16T20:00:00.000Z",
              "url": "https://www.sec.gov/Archives/edgar/data/1067983/000106798316000001/primary.xml"}
    monkeypatch.setattr(form13f, "fetch_json", lambda _url: submissions)
    monkeypatch.setattr(form13f, "company_filings", lambda *_args: [filing])
    monkeypatch.setattr(form13f, "_capture_form13f_filing", lambda cik, row: {
        "status": "sample_only", "cik": cik, "accession": row["accession"]
    })

    result = collect_form13f("0001067983", accession)

    assert result == {"status": "sample_only", "cik": 1067983, "accession": accession}
