"""Korea OpenDART (FSS) disclosure listings.

Bounded, key-gated, read-only access to the official OpenDART REST API. It
returns disclosure **metadata** for a company and date range; it does not parse
rows or write to the observatory (the source stays ``research`` until its gates
pass). The API key is read from ``OPENDART_API_KEY`` and is never logged.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

OPENDART_API_BASE = "https://opendart.fss.or.kr/api"
USER_AGENT = "capital-observatory-opendart/0.1 (manual research)"
REQUEST_TIMEOUT_SECONDS = 20
MAX_RESPONSE_BYTES = 5_000_000


class OpenDartError(RuntimeError):
    """Raised when the OpenDART request is malformed, unauthorized or unreachable."""


def _api_key(api_key: str | None) -> str:
    key = api_key or os.environ.get("OPENDART_API_KEY")
    if not key or not str(key).strip():
        raise OpenDartError("OPENDART_API_KEY is required (register a free key at opendart.fss.or.kr)")
    return str(key).strip()


def _http_json(url: str, *, retries: int = 2, backoff: float = 2.0, sleep=time.sleep) -> dict:
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    attempt = 0
    while True:
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:  # noqa: S310
                raw = response.read(MAX_RESPONSE_BYTES + 1)
            break
        except urllib.error.HTTPError as exc:
            if exc.code in {429, 500, 502, 503, 504} and attempt < retries:
                sleep(backoff * (2 ** attempt))
                attempt += 1
                continue
            raise OpenDartError(f"OpenDART returned HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError):
            if attempt < retries:
                sleep(backoff * (2 ** attempt))
                attempt += 1
                continue
            raise OpenDartError("OpenDART is unreachable") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise OpenDartError("OpenDART response exceeded the size limit")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        raise OpenDartError("OpenDART returned invalid JSON") from None
    if not isinstance(payload, dict):
        raise OpenDartError("OpenDART returned an unexpected response")
    return payload


def parse_disclosures(payload: dict | None) -> list[dict]:
    """Reduce an OpenDART ``list.json`` response to disclosure metadata rows."""
    if not isinstance(payload, dict):
        raise OpenDartError("OpenDART response is empty")
    status = str(payload.get("status", "")).strip()
    if status == "013":  # no data
        return []
    if status != "000":
        message = str(payload.get("message", "unknown")).strip()
        raise OpenDartError(f"OpenDART error {status}: {message}")
    rows = payload.get("list") or []
    result = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("rcept_no"):
            continue
        result.append({
            "corp_name": (row.get("corp_name") or "").strip() or None,
            "report_name": (row.get("report_nm") or "").strip() or None,
            "receipt_no": str(row.get("rcept_no")).strip(),
            "receipt_date": (row.get("rcept_dt") or "").strip() or None,
            "corp_cls": (row.get("corp_cls") or "").strip() or None,
            "stock_code": (row.get("stock_code") or "").strip() or None,
        })
    return result


def list_disclosures(
    corp_code: str,
    bgn_de: str,
    end_de: str,
    api_key: str | None = None,
    fetch=_http_json,
) -> list[dict]:
    """List one company's OpenDART disclosures for a YYYYMMDD date range."""
    if not re.fullmatch(r"[0-9]{8}", str(corp_code)):
        raise OpenDartError("corp_code must be the 8-digit OpenDART company code")
    for name, value in (("bgn_de", bgn_de), ("end_de", end_de)):
        if not re.fullmatch(r"[0-9]{8}", str(value)):
            raise OpenDartError(f"{name} must be YYYYMMDD")
    if str(bgn_de) > str(end_de):
        raise OpenDartError("bgn_de must not be later than end_de")
    key = _api_key(api_key)
    url = (
        f"{OPENDART_API_BASE}/list.json?crtfc_key={key}&corp_code={corp_code}"
        f"&bgn_de={bgn_de}&end_de={end_de}"
    )
    return parse_disclosures(fetch(url))
