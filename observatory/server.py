"""Internal-only evidence API; one-filing samples do not activate a source and remain unreviewed."""

from __future__ import annotations

import hmac
import json
import os
import re
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .sec import collect
from .form4 import collect_form4
from .form13f import collect_form13f
from .digest import build_digest
from .graph import entity_edges
from .lead_search import search_leads_evidence
from .opinion import assemble_evidence, synthesize_opinion
from .refresh import refresh_approved
from .retrieval import search_captured_originals
from .trends import manager_trend
from .storage import migrate
from .cli import (
    evidence_as_of,
    filing_evidence,
    fund_exposure_isin,
    fund_exposure_view,
    history_coverage,
    manager_overlap,
    portfolio_analysis_view,
    portfolio_risk_view,
    resolve_instruments,
    resolve_symbol_view,
    search_filing_evidence,
    source_profile,
    status,
)


def _parse_evidence_query(query: str) -> dict[str, int]:
    values = parse_qs(query, keep_blank_values=True)
    if set(values) - {"limit", "offset"}:
        raise ValueError("unsupported_query_parameter")
    limit_values = values.get("limit", [])
    if len(limit_values) > 1:
        raise ValueError("one_limit_required")
    limit_text = limit_values[0] if limit_values else "100"
    if not re.fullmatch(r"[0-9]+", limit_text):
        raise ValueError("limit_must_be_integer")
    limit = int(limit_text)
    if not 1 <= limit <= 250:
        raise ValueError("limit_out_of_range")
    offset_values = values.get("offset", [])
    if len(offset_values) > 1:
        raise ValueError("one_offset_required")
    offset_text = offset_values[0] if offset_values else "0"
    if not re.fullmatch(r"[0-9]+", offset_text):
        raise ValueError("offset_must_be_integer")
    offset = int(offset_text)
    if not 0 <= offset <= 100_000:
        raise ValueError("offset_out_of_range")
    return {"limit": limit, "offset": offset}


def _parse_search_evidence_query(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    allowed = {"source_id", "cik", "available_from", "available_through", "limit"}
    if set(values) - allowed:
        raise ValueError("unsupported_query_parameter")
    if len(values.get("source_id", [])) != 1 or not values["source_id"][0]:
        raise ValueError("one_source_id_required")
    for key, items in values.items():
        if len(items) != 1 or not items[0]:
            raise ValueError(f"one_{key}_required")
    limit_value = values.get("limit", ["25"])[0]
    if not re.fullmatch(r"[0-9]+", limit_value):
        raise ValueError("limit_must_be_integer")
    limit = int(limit_value)
    if not 1 <= limit <= 100:
        raise ValueError("limit_out_of_range")

    source_id = values["source_id"][0]
    if source_id not in {"F01", "F02"}:
        raise ValueError("source_id must be F01 or F02")
    parsed = {"source_id": source_id, "limit": limit}
    if "cik" in values:
        cik = values["cik"][0]
        if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
            raise ValueError("cik must be a positive SEC CIK with 1 to 10 digits")
        parsed["cik"] = cik
    for key in ("available_from", "available_through"):
        if key in values:
            try:
                instant = datetime.fromisoformat(values[key][0].replace("Z", "+00:00"))
            except ValueError:
                raise ValueError(f"{key}_must_be_iso8601") from None
            if instant.tzinfo is None or instant.utcoffset() is None:
                raise ValueError(f"{key}_must_include_timezone")
            parsed[key] = instant
    if (
        parsed.get("available_from") is not None
        and parsed.get("available_through") is not None
        and parsed["available_from"] > parsed["available_through"]
    ):
        raise ValueError("available_from_must_not_be_later_than_available_through")
    return parsed


def _parse_as_of_query(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    allowed = {"timestamp", "limit", "offset"}
    if set(values) - allowed:
        raise ValueError("unsupported_query_parameter")
    for key, items in values.items():
        if len(items) != 1 or not items[0]:
            raise ValueError(f"one_{key}_required")
    if len(values.get("timestamp", [])) != 1:
        raise ValueError("one_timestamp_required")
    timestamp = values["timestamp"][0]
    try:
        cut = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("timestamp_must_be_iso8601") from None
    if cut.tzinfo is None or cut.utcoffset() is None:
        raise ValueError("timestamp_must_include_timezone")
    for key, default, minimum, maximum in (("limit", 50, 1, 100), ("offset", 0, 0, 100_000)):
        value = values.get(key, [str(default)])[0]
        if not re.fullmatch(r"[0-9]+", value):
            raise ValueError(f"{key}_must_be_integer")
        parsed_value = int(value)
        if not minimum <= parsed_value <= maximum:
            raise ValueError(f"{key}_out_of_range")
        values[key] = [parsed_value]
    return {"timestamp": timestamp, "cut": cut, "limit": values["limit"][0], "offset": values["offset"][0]}


def _parse_trend_query(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    allowed = {"as_of", "max_filings", "top_n"}
    if set(values) - allowed:
        raise ValueError("unsupported_query_parameter")
    parsed: dict = {}
    if "as_of" in values:
        if len(values["as_of"]) != 1 or not values["as_of"][0]:
            raise ValueError("one_as_of_required")
        try:
            instant = datetime.fromisoformat(values["as_of"][0].replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("as_of_must_be_iso8601") from None
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError("as_of_must_include_timezone")
        parsed["as_of"] = instant
    for key, default, maximum in (("max_filings", 8, 40), ("top_n", 5, 20)):
        value = values.get(key, [str(default)])[0]
        if not re.fullmatch(r"[0-9]+", value):
            raise ValueError(f"{key}_must_be_integer")
        number = int(value)
        if not 1 <= number <= maximum:
            raise ValueError(f"{key}_out_of_range")
        parsed[key] = number
    return parsed


def _parse_graph_query(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    allowed = {"entity_id", "as_of", "limit", "offset"}
    if set(values) - allowed:
        raise ValueError("unsupported_query_parameter")
    parsed: dict = {}
    if "entity_id" in values:
        value = values["entity_id"][0]
        if not re.fullmatch(r"[0-9]+", value) or int(value) < 1:
            raise ValueError("entity_id_must_be_positive_integer")
        parsed["entity_id"] = int(value)
    if "as_of" in values:
        value = values["as_of"][0]
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("as_of_must_be_a_date")
        try:
            date.fromisoformat(value)
        except ValueError:
            raise ValueError("as_of_must_be_a_date") from None
        parsed["as_of"] = value
    for key, default, minimum, maximum in (("limit", 100, 1, 200), ("offset", 0, 0, 100_000)):
        value = values.get(key, [str(default)])[0]
        if not re.fullmatch(r"[0-9]+", value):
            raise ValueError(f"{key}_must_be_integer")
        number = int(value)
        if not minimum <= number <= maximum:
            raise ValueError(f"{key}_out_of_range")
        parsed[key] = number
    return parsed


def _parse_opinion_query(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    allowed = {"question", "cik", "as_of", "holdings", "max_filings"}
    if set(values) - allowed:
        raise ValueError("unsupported_query_parameter")
    if len(values.get("question", [])) != 1 or not values["question"][0]:
        raise ValueError("one_question_required")
    question = values["question"][0]
    if len(question) > 500:
        raise ValueError("question_too_long")
    parsed: dict = {"question": question}
    if "cik" in values:
        cik = values["cik"][0]
        if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
            raise ValueError("cik_must_be_a_positive_integer")
        parsed["cik"] = cik
    if "as_of" in values:
        if len(values["as_of"]) != 1 or not values["as_of"][0]:
            raise ValueError("one_as_of_required")
        try:
            instant = datetime.fromisoformat(values["as_of"][0].replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("as_of_must_be_iso8601") from None
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError("as_of_must_include_timezone")
        parsed["as_of"] = instant
    if "holdings" in values:
        raw = values["holdings"][0]
        if len(raw) > 20_000:
            raise ValueError("holdings_too_large")
        try:
            holdings = json.loads(raw)
        except json.JSONDecodeError:
            raise ValueError("holdings_must_be_json") from None
        if not isinstance(holdings, list):
            raise ValueError("holdings_must_be_a_list")
        if len(holdings) > 1000:
            raise ValueError("too_many_holdings")
        parsed["holdings"] = holdings
    value = values.get("max_filings", ["8"])[0]
    if not re.fullmatch(r"[0-9]+", value):
        raise ValueError("max_filings_must_be_integer")
    max_filings = int(value)
    if not 1 <= max_filings <= 40:
        raise ValueError("max_filings_out_of_range")
    parsed["max_filings"] = max_filings
    return parsed


def _parse_resolve_query(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    allowed = {"identifiers", "limit"}
    if set(values) - allowed:
        raise ValueError("unsupported_query_parameter")
    if len(values.get("identifiers", [])) != 1 or not values["identifiers"][0]:
        raise ValueError("one_identifiers_required")
    try:
        identifiers = json.loads(values["identifiers"][0])
    except json.JSONDecodeError:
        raise ValueError("identifiers_must_be_json") from None
    if not isinstance(identifiers, list) or not identifiers:
        raise ValueError("identifiers_must_be_a_non_empty_list")
    if len(identifiers) > 50:
        raise ValueError("too_many_identifiers")
    limit_value = values.get("limit", ["20"])[0]
    if not re.fullmatch(r"[0-9]+", limit_value):
        raise ValueError("limit_must_be_integer")
    limit = int(limit_value)
    if not 1 <= limit <= 50:
        raise ValueError("limit_out_of_range")
    return {"identifiers": identifiers, "limit": limit}


def _parse_symbol_query(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    allowed = {"identifier", "scheme", "provider"}
    if set(values) - allowed:
        raise ValueError("unsupported_query_parameter")
    if len(values.get("identifier", [])) != 1 or not values["identifier"][0]:
        raise ValueError("one_identifier_required")
    parsed: dict = {"identifier": values["identifier"][0]}
    for key in ("scheme", "provider"):
        if key in values:
            if len(values[key]) != 1 or not values[key][0]:
                raise ValueError(f"one_{key}_required")
            parsed[key] = values[key][0]
    return parsed


def _parse_risk_query(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    allowed = {"holdings", "source", "start", "end", "benchmark"}
    if set(values) - allowed:
        raise ValueError("unsupported_query_parameter")
    if len(values.get("holdings", [])) != 1 or not values["holdings"][0]:
        raise ValueError("one_holdings_required")
    try:
        holdings = json.loads(values["holdings"][0])
    except json.JSONDecodeError:
        raise ValueError("holdings_must_be_json") from None
    if not isinstance(holdings, list) or not holdings:
        raise ValueError("holdings_must_be_a_non_empty_list")
    parsed: dict = {"holdings": holdings}
    for key in ("source", "benchmark"):
        if key in values and values[key][0]:
            parsed[key] = values[key][0][:64]
    for key in ("start", "end"):
        if key in values and values[key][0]:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", values[key][0]):
                raise ValueError(f"{key}_must_be_a_date")
            parsed[key] = values[key][0]
    return parsed


def _parse_portfolio_query(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    allowed = {"holdings", "managers", "as_of", "top", "benchmark"}
    if set(values) - allowed:
        raise ValueError("unsupported_query_parameter")
    if len(values.get("holdings", [])) != 1 or not values["holdings"][0]:
        raise ValueError("one_holdings_required")
    try:
        holdings = json.loads(values["holdings"][0])
    except json.JSONDecodeError:
        raise ValueError("holdings_must_be_json") from None
    if not isinstance(holdings, list) or not holdings:
        raise ValueError("holdings_must_be_a_non_empty_list")
    if len(holdings) > 1000:
        raise ValueError("too_many_holdings")
    parsed: dict = {"holdings": holdings}
    if "managers" in values:
        managers = [item.strip() for item in values["managers"][0].split(",") if item.strip()]
        if not 1 <= len(managers) <= 5:
            raise ValueError("managers_out_of_range")
        for cik in managers:
            if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
                raise ValueError("manager_cik_must_be_a_positive_integer")
        parsed["manager_ciks"] = managers
    if "as_of" in values:
        try:
            instant = datetime.fromisoformat(values["as_of"][0].replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("as_of_must_be_iso8601") from None
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError("as_of_must_include_timezone")
        parsed["as_of"] = instant
    if "benchmark" in values and values["benchmark"][0]:
        parsed["benchmark"] = values["benchmark"][0][:64]
    top_value = values.get("top", ["20"])[0]
    if not re.fullmatch(r"[0-9]+", top_value):
        raise ValueError("top_must_be_integer")
    top = int(top_value)
    if not 1 <= top <= 200:
        raise ValueError("top_out_of_range")
    parsed["top"] = top
    return parsed


def _parse_fund_exposure_query(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    allowed = {"cik", "isin", "top"}
    if set(values) - allowed:
        raise ValueError("unsupported_query_parameter")
    if len(values.get("cik", [])) > 1 or len(values.get("isin", [])) > 1:
        raise ValueError("one_identifier_required")
    cik = values.get("cik", [None])[0]
    isin = values.get("isin", [None])[0]
    if bool(cik) == bool(isin):
        raise ValueError("exactly_one_of_cik_or_isin_required")
    parsed: dict = {}
    if cik:
        if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
            raise ValueError("cik_must_be_a_positive_integer")
        parsed["cik"] = cik
    if isin:
        if not re.fullmatch(r"[A-Za-z0-9]{12}", isin):
            raise ValueError("isin_must_be_12_alphanumeric")
        parsed["isin"] = isin
    top_value = values.get("top", ["20"])[0]
    if not re.fullmatch(r"[0-9]+", top_value):
        raise ValueError("top_must_be_integer")
    top = int(top_value)
    if not 1 <= top <= 200:
        raise ValueError("top_out_of_range")
    parsed["top"] = top
    return parsed


def _parse_lead_search_query(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    allowed = {"query", "language", "region", "mode",
               "published_from", "published_through", "limit", "offset"}
    if set(values) - allowed:
        raise ValueError("unsupported_query_parameter")
    if len(values.get("query", [])) != 1 or not values["query"][0]:
        raise ValueError("one_query_required")
    text = values["query"][0]
    if len(text) > 500:
        raise ValueError("query_too_long")
    parsed: dict = {"query": text}
    for key in ("language", "region"):
        if key in values:
            if len(values[key]) != 1 or not values[key][0]:
                raise ValueError(f"one_{key}_required")
            parsed[key] = values[key][0][:32]
    mode = values.get("mode", ["bm25"])[0]
    if mode not in {"bm25", "semantic", "hybrid"}:
        raise ValueError("mode_must_be_bm25_semantic_or_hybrid")
    parsed["mode"] = mode
    for key in ("published_from", "published_through"):
        if key in values:
            try:
                instant = datetime.fromisoformat(values[key][0].replace("Z", "+00:00"))
            except ValueError:
                raise ValueError(f"{key}_must_be_iso8601") from None
            if instant.tzinfo is None or instant.utcoffset() is None:
                raise ValueError(f"{key}_must_include_timezone")
            parsed[key] = instant
    if (
        parsed.get("published_from") is not None
        and parsed.get("published_through") is not None
        and parsed["published_from"] > parsed["published_through"]
    ):
        raise ValueError("published_from_must_not_be_later_than_published_through")
    for key, default, minimum, maximum in (("limit", 10, 1, 50), ("offset", 0, 0, 100_000)):
        value = values.get(key, [str(default)])[0]
        if not re.fullmatch(r"[0-9]+", value):
            raise ValueError(f"{key}_must_be_integer")
        number = int(value)
        if not minimum <= number <= maximum:
            raise ValueError(f"{key}_out_of_range")
        parsed[key] = number
    return parsed


def _parse_overlap_query(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    allowed = {"holdings", "managers", "as_of"}
    if set(values) - allowed:
        raise ValueError("unsupported_query_parameter")
    if len(values.get("holdings", [])) != 1 or not values["holdings"][0]:
        raise ValueError("one_holdings_required")
    try:
        holdings = json.loads(values["holdings"][0])
    except json.JSONDecodeError:
        raise ValueError("holdings_must_be_json") from None
    if not isinstance(holdings, list) or not holdings:
        raise ValueError("holdings_must_be_a_non_empty_list")
    if len(holdings) > 1000:
        raise ValueError("too_many_holdings")
    if len(values.get("managers", [])) != 1 or not values["managers"][0]:
        raise ValueError("one_managers_required")
    managers = [item.strip() for item in values["managers"][0].split(",") if item.strip()]
    if not 1 <= len(managers) <= 5:
        raise ValueError("managers_out_of_range")
    for cik in managers:
        if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
            raise ValueError("manager_cik_must_be_a_positive_integer")
    parsed: dict = {"holdings": holdings, "manager_ciks": managers}
    if "as_of" in values:
        if len(values["as_of"]) != 1 or not values["as_of"][0]:
            raise ValueError("one_as_of_required")
        try:
            instant = datetime.fromisoformat(values["as_of"][0].replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("as_of_must_be_iso8601") from None
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError("as_of_must_include_timezone")
        parsed["as_of"] = instant
    return parsed


def _parse_document_search_query(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    allowed = {"query", "source_id", "cik", "accession", "limit"}
    if set(values) - allowed:
        raise ValueError("unsupported_query_parameter")
    if len(values.get("query", [])) != 1 or not values["query"][0]:
        raise ValueError("one_query_required")
    text = values["query"][0]
    if len(text) > 500:
        raise ValueError("query_too_long")
    parsed: dict = {"query": text}
    if "source_id" in values:
        source_id = values["source_id"][0]
        if source_id not in {"F01", "F02"}:
            raise ValueError("source_id must be F01 or F02")
        parsed["source_id"] = source_id
    if "cik" in values:
        cik = values["cik"][0]
        if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0:
            raise ValueError("cik_must_be_a_positive_integer")
        parsed["cik"] = cik
    if "accession" in values:
        accession = values["accession"][0]
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
            raise ValueError("accession_must_be_sec_format")
        parsed["accession"] = accession
    if not any(key in parsed for key in ("source_id", "cik", "accession")):
        raise ValueError("one_scope_required")
    limit_value = values.get("limit", ["10"])[0]
    if not re.fullmatch(r"[0-9]+", limit_value):
        raise ValueError("limit_must_be_integer")
    limit = int(limit_value)
    if not 1 <= limit <= 50:
        raise ValueError("limit_out_of_range")
    parsed["limit"] = limit
    return parsed


class Handler(BaseHTTPRequestHandler):
    def _reply(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path == "/evidence/as-of":
            try:
                query = _parse_as_of_query(parsed.query)
                rows = evidence_as_of(query["cut"], query["limit"] + 1, query["offset"])
                has_more = len(rows) > query["limit"]
                evidence = rows[:query["limit"]]
                self._reply(200, {
                    "evidence": evidence,
                    "returned_items": len(evidence),
                    "truncated": has_more,
                    "next_offset": query["offset"] + len(evidence) if has_more else None,
                })
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif parsed.path == "/evidence/search":
            try:
                self._reply(200, search_filing_evidence(**_parse_search_evidence_query(parsed.query)))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif re.fullmatch(r"/evidence/coverage/F0[12]", parsed.path):
            if parsed.query:
                self._reply(400, {"error": "unsupported_query_parameter"})
                return
            try:
                self._reply(200, history_coverage(parsed.path.rsplit("/", 1)[1]))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif parsed.path == "/health":
            self._reply(200, {"status": "ok"})
        elif parsed.path == "/digest":
            if parsed.query:
                self._reply(400, {"error": "unsupported_query_parameter"})
                return
            try:
                self._reply(200, build_digest())
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif re.fullmatch(r"/analysis/trends/[0-9]{1,10}", parsed.path):
            try:
                cik = parsed.path.rsplit("/", 1)[1]
                self._reply(200, manager_trend(cik, **_parse_trend_query(parsed.query)))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif parsed.path == "/analysis/graph-edges":
            try:
                self._reply(200, entity_edges(**_parse_graph_query(parsed.query)))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif parsed.path == "/analysis/resolve":
            try:
                options = _parse_resolve_query(parsed.query)
                self._reply(200, resolve_instruments(options["identifiers"], options["limit"]))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif parsed.path == "/analysis/overlap":
            try:
                options = _parse_overlap_query(parsed.query)
                self._reply(200, manager_overlap(
                    options["holdings"], options["manager_ciks"], as_of=options.get("as_of"),
                ))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif parsed.path == "/analysis/risk":
            try:
                options = _parse_risk_query(parsed.query)
                self._reply(200, portfolio_risk_view(
                    options["holdings"], source=options.get("source"),
                    start=options.get("start"), end=options.get("end"),
                    benchmark=options.get("benchmark"),
                ))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif parsed.path == "/analysis/portfolio":
            try:
                options = _parse_portfolio_query(parsed.query)
                self._reply(200, portfolio_analysis_view(
                    options["holdings"], manager_ciks=options.get("manager_ciks"),
                    as_of=options.get("as_of"), top_n=options["top"],
                    benchmark=options.get("benchmark"),
                ))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif parsed.path == "/analysis/fund-exposure":
            try:
                options = _parse_fund_exposure_query(parsed.query)
                if "isin" in options:
                    self._reply(200, fund_exposure_isin(options["isin"], top_n=options["top"]))
                else:
                    self._reply(200, fund_exposure_view(options["cik"], top_n=options["top"]))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif parsed.path == "/analysis/symbol":
            try:
                options = _parse_symbol_query(parsed.query)
                self._reply(200, resolve_symbol_view(
                    options["identifier"], scheme=options.get("scheme", "ISIN"),
                    provider=options.get("provider"),
                ))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif parsed.path == "/analysis/leads":
            try:
                self._reply(200, search_leads_evidence(**_parse_lead_search_query(parsed.query)))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif parsed.path == "/evidence/documents/search":
            try:
                self._reply(200, search_captured_originals(**_parse_document_search_query(parsed.query)))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif parsed.path == "/analysis/opinion":
            try:
                options = _parse_opinion_query(parsed.query)
                evidence = assemble_evidence(
                    options["question"],
                    cik=options.get("cik"),
                    portfolio_holdings=options.get("holdings"),
                    as_of=options.get("as_of"),
                    max_filings=options.get("max_filings", 8),
                )
                self._reply(200, synthesize_opinion(evidence))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        elif parsed.path == "/status":
            self._reply(200, {"sources": status()})
        elif re.fullmatch(r"/sources/F(?:01|02|05|06|07|19|28|33|34|35)", parsed.path):
            if parsed.query:
                self._reply(400, {"error": "unsupported_query_parameter"})
                return
            try:
                self._reply(200, source_profile(parsed.path.rsplit("/", 1)[1]))
            except ValueError as exc:
                self._reply(400, {"error": str(exc)})
        else:
            match = re.fullmatch(r"/evidence/filings/(\d{10}-\d{2}-\d{6})", parsed.path)
            if match:
                try:
                    result = filing_evidence(
                        match.group(1), **_parse_evidence_query(parsed.query)
                    )
                    self._reply(200, result)
                except ValueError as exc:
                    self._reply(400, {"error": str(exc)})
            else:
                self._reply(404, {"error": "not_found"})

    def do_POST(self) -> None:
        candidate = self.headers.get("Authorization", "")
        expected = "Bearer " + os.environ["COLLECTOR_TOKEN"]
        if not hmac.compare_digest(candidate, expected):
            self._reply(401, {"error": "unauthorized"})
            return
        if self.path not in {
            "/collect/sec", "/collect/refresh", "/sample/sec-form4", "/sample/sec-form13f"
        }:
            self._reply(404, {"error": "not_found"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        if length < 1 or length > 4096:
            self._reply(413, {"error": "invalid_request_size"})
            return
        try:
            args = json.loads(self.rfile.read(length))
            if self.path == "/collect/sec":
                result = collect(args["cik"], args["source_id"])
            elif self.path == "/collect/refresh":
                result = refresh_approved(args.get("since_days", 7))
            elif self.path == "/sample/sec-form13f":
                result = collect_form13f(args["cik"], args.get("accession"))
            else:
                result = collect_form4(args["cik"], args.get("accession"))
            self._reply(200, result)
        except (KeyError, ValueError) as exc:
            self._reply(400, {"error": str(exc)})
        except Exception:
            self._reply(500, {"error": "collection_failed; inspect local logs"})
            raise


def main() -> None:
    migrate()
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()


if __name__ == "__main__":
    main()
