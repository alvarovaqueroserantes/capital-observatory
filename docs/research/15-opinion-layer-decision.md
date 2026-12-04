# Decision 15 — Personal-use opinion and recommendation layer

**Date:** 2026-10-05. **Status:** owner-authorized; implemented as research tooling over unreviewed evidence.

## Decision

The owner explicitly authorized the tool to move beyond purely descriptive output and to express **opinions and recommendations for the owner's personal, private use**. For that personal scope only, this supersedes the earlier "no investment recommendations" posture used throughout Research 04 and the roadmap.

## What this changes

- `observatory/opinion.py` assembles citable evidence and returns an opinion with `is_recommendation: true`, `stance`, `confidence`, `findings`, `assumptions`, `limitations`, and `evidence_ref_ids`. It is deterministic by default; an optional local LLM may draft it, and any LLM-cited evidence id that is absent from the bundle is rejected.
- It is exposed read-only through the private MCP (`get_evidence_opinion`). Holdings supplied as `holdings_json` are processed in memory only and are not persisted.

## Boundaries that still hold

- Personal, private use only: not a solicitation or third-party investment advice, no fiduciary relationship, no order execution, no broker credentials.
- Every statement is bound to evidence references; a 13F snapshot is never described as a transaction and unreviewed evidence is labelled.
- If the tool is ever opened to third parties or commercialized, this decision does **not** extend; separate legal review (for example, Advisers Act / suitability) is required.
- Source gates G1–G6 still govern any operational collection, coverage claim, or scheduled feed.

## Rationale

The owner wants an intelligent tool that can form a view while staying honest about uncertainty. An evidence-bound, citation-validated opinion is the compromise: it is useful, and it cannot invent a filing fact. The existing evidence core, review workflow, and evaluation harness remain the guardrails.
