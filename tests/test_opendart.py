import pytest

from observatory.sources import opendart

SAMPLE = {
    "status": "000",
    "message": "정상",
    "list": [
        {"corp_name": "Example Co", "report_nm": "주요사항보고서", "rcept_no": "20260101000001",
         "rcept_dt": "20260101", "corp_cls": "Y", "stock_code": "123456"},
        {"corp_name": "Example Co", "report_nm": "정기보고서", "rcept_no": "20260101000002",
         "rcept_dt": "20260102", "corp_cls": "Y", "stock_code": "123456"},
    ],
}


def test_parse_disclosures_returns_metadata_rows():
    rows = opendart.parse_disclosures(SAMPLE)
    assert rows[0]["receipt_no"] == "20260101000001"
    assert rows[0]["report_name"] == "주요사항보고서"
    assert rows[1]["receipt_date"] == "20260102"


def test_parse_disclosures_handles_no_data_and_errors():
    assert opendart.parse_disclosures({"status": "013", "message": "no data"}) == []
    with pytest.raises(opendart.OpenDartError, match="020"):
        opendart.parse_disclosures({"status": "020", "message": "rate limited"})
    with pytest.raises(opendart.OpenDartError, match="empty"):
        opendart.parse_disclosures(None)


def test_list_disclosures_builds_a_keyed_query():
    seen = []

    def fetch(url):
        seen.append(url)
        return SAMPLE

    rows = opendart.list_disclosures("00126380", "20260101", "20260131", api_key="KEY", fetch=fetch)
    assert len(rows) == 2
    assert "crtfc_key=KEY" in seen[0]
    assert "corp_code=00126380" in seen[0]
    assert "bgn_de=20260101" in seen[0] and "end_de=20260131" in seen[0]


def test_list_disclosures_requires_a_key(monkeypatch):
    monkeypatch.delenv("OPENDART_API_KEY", raising=False)
    with pytest.raises(opendart.OpenDartError, match="OPENDART_API_KEY"):
        opendart.list_disclosures("00126380", "20260101", "20260131", fetch=lambda _url: SAMPLE)


@pytest.mark.parametrize(
    ("corp_code", "bgn_de", "end_de", "message"),
    [
        ("bad", "20260101", "20260131", "corp_code"),
        ("00126380", "2026-01-01", "20260131", "bgn_de"),
        ("00126380", "20260201", "20260101", "must not be later"),
    ],
)
def test_list_disclosures_validates_input(corp_code, bgn_de, end_de, message):
    with pytest.raises(opendart.OpenDartError, match=message):
        opendart.list_disclosures(corp_code, bgn_de, end_de, api_key="K", fetch=lambda _url: SAMPLE)
