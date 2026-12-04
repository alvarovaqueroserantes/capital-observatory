"""Incremental refresh of the approved SEC universe.

Runs the existing resumable, idempotent backfills over a recent filing-date
window for the approved F01/F02 CIKs. It captures only new originals and skips
what is already stored. Manual/bounded operation; it is what a scheduled job
calls once the sources are activated.
"""

from __future__ import annotations

from datetime import date, timedelta

from .form13f import backfill_approved_13f
from .form345 import backfill_approved_f02


def refresh_approved(since_days: int = 7) -> dict:
    """Capture new approved-universe SEC filings from the last ``since_days``."""
    if isinstance(since_days, bool) or not isinstance(since_days, int) or not 1 <= since_days <= 30:
        raise ValueError("since_days must be an integer between 1 and 30")
    through = date.today()
    since = through - timedelta(days=since_days)
    f01 = backfill_approved_13f(since, through, batch_size=100, execute=True)
    f02 = backfill_approved_f02(since, through, batch_size=2000, execute=True)
    return {
        "since": since.isoformat(),
        "through": through.isoformat(),
        "f01": {
            "eligible": f01["eligible_filings"],
            "captured": f01["captured_filings"],
            "remaining": f01["remaining_filings"],
        },
        "f02": {
            "eligible": f02["eligible_filings"],
            "captured": f02["captured_filings"],
            "remaining": f02["remaining_filings"],
        },
        "note": (
            "incremental and idempotent over the approved CIKs; captures only new "
            "SEC originals and leaves every observation unreviewed"
        ),
    }
