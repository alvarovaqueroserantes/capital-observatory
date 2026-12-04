import json

import pytest

from observatory import opinion
from observatory.commands import opinion as opinion_command


class FakeStatusResult:
    def fetchall(self):
        return [("F01", "SEC 13F", "research", "sample_only")]


class FakeConnection:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, _query):
        return FakeStatusResult()


TREND = {
    "cik": "1067983",
    "as_of": None,
    "periods": [
        {
            "period_end_at": "2026-06-30",
            "public_at": "2026-08-14",
            "original_url": "https://www.sec.gov/x",
            "feature": {"positions": 2, "effective_n": 2.0, "top5_weight": 1.0},
            "change_vs_previous": {
                "new_positions": ["cusip:B"], "exited_positions": ["cusip:C"],
                "increased": [{"key": "cusip:A"}], "decreased": [],
            },
        }
    ],
    "scope": "x",
    "notice": "not advice",
}


def _patch(monkeypatch):
    monkeypatch.setattr(opinion, "connect", lambda: FakeConnection())
    monkeypatch.setattr(opinion.trends_engine, "manager_trend", lambda cik, as_of=None, max_filings=8: dict(TREND))
    monkeypatch.setattr(opinion.portfolio_engine, "fund_holdings_from_captured_13f",
                        lambda cik, as_of=None: {"holdings": [
                            {"key": "ticker:AAA", "label": "AAA", "weight": 0.5},
                            {"key": "ticker:ZZZ", "label": "ZZZ", "weight": 0.5},
                        ], "holdings_source": "unreviewed"})


def test_assemble_evidence_collects_citable_refs(monkeypatch):
    _patch(monkeypatch)
    evidence = opinion.assemble_evidence(
        "How does my portfolio overlap Berkshire?",
        cik="1067983",
        portfolio_holdings=[{"ticker": "AAA", "weight": 1}, {"ticker": "BBB", "weight": 1}],
    )
    ref_ids = {ref["id"] for ref in evidence["evidence_refs"]}
    assert "trend:1067983:2026-06-30" in ref_ids
    assert "portfolio:concentration" in ref_ids
    assert "portfolio:overlap" in ref_ids
    assert "status:F01" in ref_ids
    assert evidence["portfolio"]["overlap"]["weight_overlap"] > 0


def test_assemble_evidence_adds_real_entity_and_filing_refs(monkeypatch):
    _patch(monkeypatch)
    monkeypatch.setattr(opinion.instruments, "resolve_holdings", lambda holdings: {
        "resolved": [{"key": "ticker:AAA", "label": "AAA", "weight": 0.5,
                      "entity_id": 7, "entity_name": "Apple Inc", "entity_type": "legal_entity",
                      "match_type": "identifier:CIK", "confidence": 1.0,
                      "coverage": {"cik": "320193",
                                   "filings": {"count": 5, "latest": {"accession": "0001", "url": "u", "public_at": "2026-10-02"}},
                                   "leads": {"count": 2}}}],
        "unmatched": [{"key": "ticker:ZZZ", "label": "ZZZ", "weight": 0.5, "reason": "no captured entity"}],
        "counts": {"identifiers": 2, "resolved": 1, "unmatched": 1},
    })
    evidence = opinion.assemble_evidence(
        "q", portfolio_holdings=[{"ticker": "AAA", "weight": 1}, {"ticker": "ZZZ", "weight": 1}],
    )
    ref_ids = {ref["id"] for ref in evidence["evidence_refs"]}
    assert "entity:7" in ref_ids
    assert "filing:0001" in ref_ids
    assert "entity-leads:7" in ref_ids
    assert evidence["portfolio"]["resolution"]["counts"]["resolved"] == 1


def test_deterministic_opinion_reports_resolved_holdings():
    evidence = {
        "question": "q",
        "evidence_refs": [{"id": "entity:7"}, {"id": "filing:0001"}, {"id": "portfolio:concentration"}],
        "portfolio": {
            "concentration": {"holdings": 2, "effective_n": 2.0, "top5_weight": 1.0},
            "resolution": {
                "resolved": [{"label": "Apple Inc", "weight": 0.75, "match_type": "identifier:CIK",
                              "entity_name": "Apple Inc",
                              "coverage": {"cik": "320193",
                                           "filings": {"count": 5, "latest": {"accession": "0001", "public_at": "2026-10-02"}},
                                           "leads": {"count": 3}}}],
                "unmatched": [{"label": "Fund X", "reason": "no captured entity"}],
            },
        },
        "limitations": [],
    }
    result = opinion.synthesize_opinion(evidence)
    assert result["stance"] == "partial evidence coverage across the portfolio"
    assert any("Apple Inc" in finding and "5 SEC filing" in finding for finding in result["findings"])
    assert any("No captured entity matched" in finding for finding in result["findings"])
    assert "entity:7" in result["evidence_ref_ids"]


def test_deterministic_opinion_is_bound_and_flagged():
    evidence = {
        "question": "q",
        "evidence_refs": [{"id": "trend:1:2026-06-30"}, {"id": "portfolio:overlap"}],
        "manager_trend": dict(TREND),
        "portfolio": {
            "concentration": {"holdings": 2, "effective_n": 2.0, "top5_weight": 1.0},
            "overlap": {"weight_overlap": 0.5, "coverage_ratio": 0.5},
        },
        "limitations": [],
    }
    result = opinion.synthesize_opinion(evidence)
    assert result["is_recommendation"] is True
    assert result["method"] == "deterministic"
    assert result["stance"] == "meaningful alignment with the disclosed snapshot"
    assert set(result["evidence_ref_ids"]) == {"trend:1:2026-06-30", "portfolio:overlap"}
    assert "personal" in result["notice"].lower()


def test_llm_opinion_rejects_unknown_evidence_ids():
    evidence = {
        "question": "q",
        "evidence_refs": [{"id": "status:F01"}],
        "limitations": [],
    }

    def bad_llm(_prompt):
        return json.dumps({"stance": "x", "evidence_ref_ids": ["made-up:id"]})

    with pytest.raises(ValueError, match="unknown evidence ids"):
        opinion.synthesize_opinion(evidence, llm=bad_llm)


def test_llm_opinion_accepts_valid_citations():
    evidence = {"question": "q", "evidence_refs": [{"id": "status:F01"}], "limitations": []}

    def good_llm(_prompt):
        return json.dumps({
            "stance": "cautious", "confidence": 0.4, "findings": ["f"],
            "assumptions": [], "limitations": [], "evidence_ref_ids": ["status:F01"],
        })

    result = opinion.synthesize_opinion(evidence, llm=good_llm)
    assert result["method"] == "llm"
    assert result["evidence_ref_ids"] == ["status:F01"]


def test_llm_opinion_rejects_non_json():
    evidence = {"question": "q", "evidence_refs": [{"id": "status:F01"}], "limitations": []}
    with pytest.raises(ValueError, match="valid JSON"):
        opinion.synthesize_opinion(evidence, llm=lambda _prompt: "not json")


def test_command_returns_an_opinion(monkeypatch):
    monkeypatch.setattr(opinion, "assemble_evidence", lambda *a, **k: {
        "question": "q", "evidence_refs": [{"id": "status:F01"}], "limitations": [],
    })

    class Args:
        question = "q"
        cik = None
        holdings = None
        as_of = None
        max_filings = 8
        llm = False

    result = opinion_command.run(Args(), parser=None)
    assert result["is_recommendation"] is True
    assert result["method"] == "deterministic"


def test_command_uses_llm_when_requested(monkeypatch):
    monkeypatch.setattr(opinion, "assemble_evidence", lambda *a, **k: {
        "question": "q", "evidence_refs": [{"id": "status:F01"}], "limitations": [],
    })
    sentinel = object()
    monkeypatch.setattr(opinion_command, "build_llm_from_env", lambda: sentinel)
    captured = {}
    monkeypatch.setattr(
        opinion, "synthesize_opinion",
        lambda evidence, llm=None: captured.update(llm=llm) or {"ok": True},
    )

    class Args:
        question = "q"
        cik = None
        holdings = None
        as_of = None
        max_filings = 8
        llm = True

    opinion_command.run(Args(), parser=None)
    assert captured["llm"] is sentinel


def test_command_errors_when_llm_is_not_configured(monkeypatch):
    monkeypatch.setattr(opinion, "assemble_evidence", lambda *a, **k: {
        "question": "q", "evidence_refs": [], "limitations": [],
    })
    monkeypatch.setattr(opinion_command, "build_llm_from_env", lambda: None)

    class Parser:
        def error(self, message):
            raise ValueError(message)

    class Args:
        question = "q"
        cik = None
        holdings = None
        as_of = None
        max_filings = 8
        llm = True

    with pytest.raises(ValueError, match="OBSERVATORY_LLM_URL"):
        opinion_command.run(Args(), parser=Parser())
