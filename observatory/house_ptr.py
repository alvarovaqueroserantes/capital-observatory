"""Conservative parsing of U.S. House Periodic Transaction Report (PTR) text.

Best-effort and layout-dependent: it recognises transaction lines that contain a
date, a standalone transaction-type token (``P`` purchase, ``S`` sale, ``E``
exchange) and an amount phrase. Amounts are kept as the literal printed range.
This runs only inside the private/local House pipeline; a parsed row is a filed
range, never an exact amount, and it is not an approved event.
"""

from __future__ import annotations

import re

DATE = re.compile(r"\b(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})\b")
TYPE = re.compile(r"\s([PSE])\s")
AMOUNT = re.compile(
    r"\$\s?[\d,]+(?:\.\d+)?(?:\s*[-–]\s*\$\s?[\d,]+(?:\.\d+)?)?|Over\s+\$\s?[\d,]+",
    re.IGNORECASE,
)
TYPE_NAMES = {"P": "purchase", "S": "sale", "E": "exchange"}


def parse_ptr_rows(text: str) -> list[dict]:
    """Extract conservative transaction rows from PTR text."""
    rows: list[dict] = []
    for raw_line in str(text).splitlines():
        line = " ".join(raw_line.split())
        if not line:
            continue
        date_match = DATE.search(line)
        type_match = TYPE.search(line)
        if not date_match or not type_match:
            continue
        amount_match = AMOUNT.search(line)
        asset = DATE.sub(" ", line)
        asset = TYPE.sub(" ", asset)
        if amount_match:
            asset = asset.replace(amount_match.group(0), " ")
        asset = " ".join(asset.split()).strip(" .-|")
        rows.append({
            "date": date_match.group(1),
            "transaction_type": TYPE_NAMES[type_match.group(1)],
            "amount_range": amount_match.group(0).strip() if amount_match else None,
            "asset": asset or None,
        })
    return rows


def summarize(rows: list[dict]) -> dict:
    """Aggregate row metadata without exposing person-level content."""
    by_type: dict[str, int] = {}
    for row in rows:
        by_type[row["transaction_type"]] = by_type.get(row["transaction_type"], 0) + 1
    return {
        "rows": len(rows),
        "by_type": by_type,
        "with_amount_range": sum(1 for row in rows if row.get("amount_range")),
    }
