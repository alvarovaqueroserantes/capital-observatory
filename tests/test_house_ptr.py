from observatory import house_ptr

SAMPLE = """Hon. Example Member Periodic Transaction Report
Apple Inc. Common Stock P 05/13/2025 $1,001 - $15,000
NVIDIA Corp S 04/02/2025 Over $1,000,000
Filed in the U.S. House of Representatives
Microsoft Corp 06/01/2025 $15,001 - $50,000
Tesla Inc. Common Stock E 07/07/2025 $250,001 - $500,000
"""


def test_parse_ptr_rows_extracts_conservative_rows():
    rows = house_ptr.parse_ptr_rows(SAMPLE)
    assert len(rows) == 3
    assert rows[0]["transaction_type"] == "purchase"
    assert rows[0]["date"] == "05/13/2025"
    assert rows[0]["amount_range"] == "$1,001 - $15,000"
    assert "Apple" in (rows[0]["asset"] or "")
    assert rows[1]["transaction_type"] == "sale"
    assert rows[1]["amount_range"] == "Over $1,000,000"
    assert rows[2]["transaction_type"] == "exchange"


def test_parse_ptr_rows_ignores_lines_without_a_type_token():
    # The "U.S." token is not preceded by whitespace and is not a transaction type.
    assert house_ptr.parse_ptr_rows("Filed in the U.S. House 06/01/2025 $1 - $2") == []
    assert house_ptr.parse_ptr_rows("") == []


def test_summarize_is_aggregate_only():
    rows = house_ptr.parse_ptr_rows(SAMPLE)
    summary = house_ptr.summarize(rows)
    assert summary["rows"] == 3
    assert summary["by_type"] == {"purchase": 1, "sale": 1, "exchange": 1}
    assert summary["with_amount_range"] == 3
    assert "Apple" not in str(summary)
