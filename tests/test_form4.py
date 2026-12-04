import pytest

from observatory.form4 import parse_form4_submission


FIXTURE = b"""<SEC-DOCUMENT>sample.txt
<XML>
<ownershipDocument>
  <documentType>4</documentType>
  <periodOfReport>2026-09-30</periodOfReport>
  <dateOfOriginalSubmission>2025-12-23</dateOfOriginalSubmission>
  <issuer><issuerCik>0000320193</issuerCik><issuerName>Example Inc</issuerName></issuer>
  <reportingOwner><reportingOwnerId><rptOwnerCik>0000000001</rptOwnerCik><rptOwnerName>Example Person</rptOwnerName></reportingOwnerId></reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <securityTitle><value>Common Stock</value></securityTitle>
      <transactionDate><value>2026-09-29</value></transactionDate>
      <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
      <transactionAmounts><transactionShares><value>12</value></transactionShares><transactionPricePerShare><value>10.50</value></transactionPricePerShare></transactionAmounts>
      <ownershipNature><directOrIndirectOwnership><value>D</value></directOrIndirectOwnership></ownershipNature>
    </nonDerivativeTransaction>
    <nonDerivativeHolding>
      <securityTitle><value>Class A Common Stock</value></securityTitle>
      <postTransactionAmounts><sharesOwnedFollowingTransaction><value>8</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
      <ownershipNature><directOrIndirectOwnership><value>I</value></directOrIndirectOwnership><natureOfOwnership><value>Held by Trust</value><footnoteId id="F2" /></natureOfOwnership></ownershipNature>
    </nonDerivativeHolding>
  </nonDerivativeTable>
</ownershipDocument>
</XML>
</SEC-DOCUMENT>"""


def test_form4_parser_keeps_literal_xml_and_does_not_calculate_amounts():
    rows = parse_form4_submission(FIXTURE)
    assert len(rows) == 3
    assert rows[0]["parsed_value"]["dateOfOriginalSubmission"] == "2025-12-23"
    transaction = rows[1]
    assert transaction["source_location"].endswith("nonDerivativeTransaction[1]")
    assert transaction["parsed_value"]["transactionCoding"]["transactionCode"] == "P"
    assert transaction["parsed_value"]["transactionAmounts"]["transactionShares"]["value"] == "12"
    assert transaction["parsed_value"]["transactionAmounts"]["transactionPricePerShare"]["value"] == "10.50"
    assert "<transactionCode>P</transactionCode>" in transaction["literal_value"]
    holding = rows[2]
    assert holding["field_name"] == "holding_record"
    assert holding["source_location"].endswith("nonDerivativeHolding[1]")
    assert holding["parsed_value"]["postTransactionAmounts"][
        "sharesOwnedFollowingTransaction"]["value"] == "8"
    assert holding["parsed_value"]["ownershipNature"]["natureOfOwnership"][
        "footnoteId"]["_attributes"]["id"] == "F2"


def test_form4_parser_rejects_missing_or_malformed_ownership_document():
    with pytest.raises(ValueError, match="no ownershipDocument"):
        parse_form4_submission(b"<SEC-DOCUMENT>no structured block</SEC-DOCUMENT>")
    with pytest.raises(ValueError, match="malformed"):
        parse_form4_submission(b"<ownershipDocument><documentType>4</ownershipDocument>")
