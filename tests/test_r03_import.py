import csv
import io
import zipfile

from observatory.r03_import import (
    R03_FORM345_PARSER_VERSION,
    R03_PARSER_VERSION,
    _date,
    _form345_archive_rows,
    _form345_comparison,
    _form345_holding_comparison,
    _form345_holding_identity,
    _form345_identity,
    _form345_metadata,
    _r03_key,
    _xml_key,
)


def test_r03_dataset_row_reconciles_to_original_xml_without_unit_conversion():
    xml = {
        "nameOfIssuer": "EXAMPLE CORP", "titleOfClass": "COM", "cusip": " 123456789 ",
        "value": "001,234", "shrsOrPrnAmt": {"sshPrnamt": "000100", "sshPrnamtType": "SH"},
        "putCall": "Call", "investmentDiscretion": "SOLE", "otherManager": "",
        "votingAuthority": {"Sole": "100", "Shared": "0", "None": "0"},
    }
    r03 = {
        "NAMEOFISSUER": "EXAMPLE CORP", "TITLEOFCLASS": "COM", "CUSIP": "123456789",
        "VALUE": "1,234", "SSHPRNAMT": "100", "SSHPRNAMTTYPE": "SH", "PUTCALL": "Call",
        "INVESTMENTDISCRETION": "SOLE", "OTHERMANAGER": "", "VOTING_AUTH_SOLE": "100",
        "VOTING_AUTH_SHARED": "0", "VOTING_AUTH_NONE": "0",
    }

    assert _xml_key(xml) == _r03_key(r03)
    assert R03_PARSER_VERSION == "r03-sec-ownership-disclosures-aaa6e7a8d8a0"
    assert _date("14-AUG-2026") == "2026-08-14"


def test_form345_reconciliation_reports_source_price_rounding_explicitly():
    xml = {
        "securityTitle": {"value": "Common Stock"},
        "transactionDate": {"value": "2026-06-08"},
        "deemedExecutionDate": None,
        "transactionCoding": {"transactionFormType": "4", "transactionCode": "S",
                               "equitySwapInvolved": "0"},
        "transactionAmounts": {"transactionShares": {"value": "2605.5"},
                                "transactionPricePerShare": {"value": "402.197"},
                                "transactionAcquiredDisposedCode": {"value": "D"}},
        "postTransactionAmounts": {"sharesOwnedFollowingTransaction": {"value": "22039"}},
        "ownershipNature": {"directOrIndirectOwnership": {"value": "D"}},
    }
    r03 = {
        "SECURITY_TITLE": "Common Stock", "TRANS_DATE": "08-JUN-2026",
        "DEEMED_EXECUTION_DATE": "", "TRANS_FORM_TYPE": "4", "TRANS_CODE": "S",
        "EQUITY_SWAP_INVOLVED": "0", "TRANS_SHARES": "2605.5",
        "TRANS_PRICEPERSHARE": "402.2", "TRANS_ACQUIRED_DISP_CD": "D",
        "SHRS_OWND_FOLWNG_TRANS": "22039.0", "DIRECT_INDIRECT_OWNERSHIP": "D",
    }

    comparison = _form345_comparison(xml, r03, "NONDERIV_TRANS.tsv")
    assert _form345_identity(xml, "NONDERIV_TRANS.tsv", xml=True) == _form345_identity(
        r03, "NONDERIV_TRANS.tsv", xml=False
    )
    assert comparison["transaction_price_per_share"] == {
        "status": "rounded_match", "xml": "402.197", "r03": "402.2"
    }
    assert all(value["status"] in {"match", "both_missing", "rounded_match"}
               for value in comparison.values())
    assert R03_FORM345_PARSER_VERSION == "r03-sec-form345-aaa6e7a8d8a0-0.4.0"


def test_form345_zip_reader_scopes_all_tables_to_one_accession():
    target = "0001104659-26-071970"
    other = "0001193125-26-000001"
    headers = {
        "SUBMISSION.tsv": ["ACCESSION_NUMBER", "FILING_DATE", "PERIOD_OF_REPORT",
                           "DATE_OF_ORIG_SUB", "DOCUMENT_TYPE", "ISSUERCIK", "ISSUERNAME",
                           "ISSUERTRADINGSYMBOL"],
        "REPORTINGOWNER.tsv": ["ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNERNAME"],
        "NONDERIV_TRANS.tsv": ["ACCESSION_NUMBER", "NONDERIV_TRANS_SK", "SECURITY_TITLE",
                                "TRANS_DATE", "TRANS_FORM_TYPE", "TRANS_CODE", "TRANS_SHARES",
                                "TRANS_PRICEPERSHARE", "TRANS_ACQUIRED_DISP_CD"],
        "DERIV_TRANS.tsv": ["ACCESSION_NUMBER", "DERIV_TRANS_SK", "SECURITY_TITLE",
                            "TRANS_DATE", "TRANS_FORM_TYPE", "TRANS_CODE", "TRANS_SHARES",
                            "TRANS_PRICEPERSHARE", "TRANS_ACQUIRED_DISP_CD"],
        "NONDERIV_HOLDING.tsv": ["ACCESSION_NUMBER", "NONDERIV_HOLDING_SK", "SECURITY_TITLE",
                                  "SHRS_OWND_FOLWNG_TRANS"],
        "DERIV_HOLDING.tsv": ["ACCESSION_NUMBER", "DERIV_HOLDING_SK", "SECURITY_TITLE",
                              "SHRS_OWND_FOLWNG_TRANS"],
        "FOOTNOTES.tsv": ["ACCESSION_NUMBER", "FOOTNOTE_ID", "FOOTNOTE_TXT"],
        "OWNER_SIGNATURE.tsv": ["ACCESSION_NUMBER", "OWNERSIGNATURENAME", "OWNERSIGNATUREDATE"],
    }
    rows = {
        "SUBMISSION.tsv": [
            {"ACCESSION_NUMBER": target, "FILING_DATE": "09-JUN-2026",
             "PERIOD_OF_REPORT": "05-JUN-2026", "DOCUMENT_TYPE": "4",
             "ISSUERCIK": "1318605", "ISSUERNAME": "Tesla, Inc.",
             "ISSUERTRADINGSYMBOL": "TSLA"},
            {"ACCESSION_NUMBER": other, "FILING_DATE": "10-JUN-2026",
             "PERIOD_OF_REPORT": "09-JUN-2026", "DOCUMENT_TYPE": "4",
             "ISSUERCIK": "1067983"},
        ],
        "NONDERIV_TRANS.tsv": [
            {"ACCESSION_NUMBER": target, "NONDERIV_TRANS_SK": "8999989",
             "SECURITY_TITLE": "Common Stock", "TRANS_DATE": "08-JUN-2026",
             "TRANS_FORM_TYPE": "4", "TRANS_CODE": "S", "TRANS_SHARES": "2605.5",
             "TRANS_PRICEPERSHARE": "402.2", "TRANS_ACQUIRED_DISP_CD": "D"},
            {"ACCESSION_NUMBER": other, "NONDERIV_TRANS_SK": "9000001"},
        ],
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, fieldnames in headers.items():
            text = io.StringIO(newline="")
            writer = csv.DictWriter(text, fieldnames=fieldnames, delimiter="\t", lineterminator="\n")
            writer.writeheader()
            for row in rows.get(name, []):
                writer.writerow(row)
            archive.writestr(name, text.getvalue())

    with zipfile.ZipFile(io.BytesIO(buffer.getvalue())) as archive:
        filing = _form345_metadata(archive, "SUBMISSION.tsv", target)
        scoped = _form345_archive_rows(archive, target)

    assert filing["cik"] == "0001318605"
    assert filing["filing_date"] == "2026-06-09"
    assert filing["period_of_report"] == "2026-06-05"
    assert len(scoped["SUBMISSION.tsv"]["rows"]) == 1
    assert scoped["NONDERIV_TRANS.tsv"]["rows"][0][1]["TRANS_PRICEPERSHARE"] == "402.2"
    assert all(not table["rows"] for name, table in scoped.items()
               if name not in {"SUBMISSION.tsv", "NONDERIV_TRANS.tsv"})


def test_form345_holding_reconciliation_checks_owner_and_footnote_fields():
    xml = {
        "securityTitle": {"value": "Class A Common Stock"},
        "postTransactionAmounts": {
            "sharesOwnedFollowingTransaction": {
                "value": "2", "footnoteId": {"_attributes": {"id": "F8"}}
            }
        },
        "ownershipNature": {
            "directOrIndirectOwnership": {"value": "I"},
            "natureOfOwnership": {
                "value": "Held by Trust", "footnoteId": {"_attributes": {"id": "F2"}}
            },
        },
    }
    r03 = {
        "SECURITY_TITLE": "Class A Common Stock", "SHRS_OWND_FOLWNG_TRANS": "2.0",
        "SHRS_OWND_FOLWNG_TRANS_FN": "F8", "DIRECT_INDIRECT_OWNERSHIP": "I",
        "NATURE_OF_OWNERSHIP": "Held by Trust", "NATURE_OF_OWNERSHIP_FN": "F2",
    }

    comparison = _form345_holding_comparison(xml, r03, "NONDERIV_HOLDING.tsv")
    assert _form345_holding_identity(xml, "NONDERIV_HOLDING.tsv", xml=True) == (
        _form345_holding_identity(r03, "NONDERIV_HOLDING.tsv", xml=False)
    )
    assert all(value["status"] in {"match", "both_missing"}
               for value in comparison.values())
    r03["NATURE_OF_OWNERSHIP_FN"] = "F3"
    flagged = _form345_holding_comparison(xml, r03, "NONDERIV_HOLDING.tsv")
    assert flagged["ownership_footnote"]["status"] == "mismatch"
