"""Per-source readiness and the auditable gate register (G1-G6).

Reads the registry, rights fields, local counts and recorded gate decisions into
one readiness view, and records human gate decisions with evidence. Recording a
decision never activates a source: activation remains a separate, explicit step.
"""

from __future__ import annotations

import json
import re

from .storage import connect

GATES = ("G1", "G2", "G3", "G4", "G5", "G6")
STATUSES = frozenset({"pass", "fail", "pending"})


class GateError(ValueError):
    """Raised when a gate request is malformed."""


def _check_source(source_id: str) -> str:
    if not re.fullmatch(r"F[0-9]{2}", source_id or ""):
        raise GateError("source_id must look like F01")
    return source_id


def _latest_decisions(conn, source_id: str) -> dict:
    rows = conn.execute(
        """SELECT DISTINCT ON (gate) gate, status, evidence, reviewer, decided_at
           FROM source_gate_decision WHERE source_id=%s
           ORDER BY gate, decided_at DESC""",
        (source_id,),
    ).fetchall()
    return {
        row[0]: {"status": row[1], "evidence": row[2], "reviewer": row[3], "decided_at": row[4]}
        for row in rows
    }


def _gate_view(decisions: dict) -> dict:
    return {
        gate: decisions.get(gate, {"status": "pending", "evidence": None,
                                   "reviewer": None, "decided_at": None})
        for gate in GATES
    }


def source_readiness(source_id: str) -> dict:
    """Readiness view for one source: gates, rights, counts and open items."""
    source_id = _check_source(source_id)
    with connect() as conn:
        row = conn.execute(
            """SELECT r.source_id, r.name, r.state, r.authority_url, r.access_method,
                      r.rights_storage, r.rights_display, r.rights_redistribution,
                      r.cadence, r.scope_note, r.gates,
                      COUNT(DISTINCT d.document_id), COUNT(DISTINCT dv.document_version_id),
                      COUNT(DISTINCT o.observation_id)
               FROM source_registry r
               LEFT JOIN document d ON d.source_id = r.source_id
               LEFT JOIN document_version dv USING(document_id)
               LEFT JOIN observation o USING(document_version_id)
               WHERE r.source_id = %s
               GROUP BY r.source_id""",
            (source_id,),
        ).fetchone()
        if row is None:
            raise GateError("source is not registered")
        decisions = _latest_decisions(conn, source_id)

    names = (
        "source_id", "name", "state", "authority_url", "access_method",
        "rights_storage", "rights_display", "rights_redistribution", "cadence",
        "scope_note", "registry_gates", "stored_documents", "stored_document_versions",
        "stored_observations",
    )
    record = dict(zip(names, row))
    gate_view = _gate_view(decisions)
    open_gates = [gate for gate, value in gate_view.items() if value["status"] != "pass"]
    return {
        **record,
        "gates": gate_view,
        "open_gates": open_gates,
        "ready_for_activation": not open_gates,
        "scope": (
            "readiness is derived from recorded gate decisions; it does not "
            "activate the source and does not certify coverage"
        ),
    }


def record_gate_decision(
    source_id: str, gate: str, status: str, evidence: str, reviewer: str
) -> int:
    """Record a gate decision; never enables or schedules a source."""
    source_id = _check_source(source_id)
    if gate not in GATES:
        raise GateError(f"gate must be one of {GATES}")
    if status not in STATUSES:
        raise GateError(f"status must be one of {sorted(STATUSES)}")
    if not evidence or not str(evidence).strip():
        raise GateError("evidence is required")
    if not reviewer or not str(reviewer).strip():
        raise GateError("reviewer is required")
    with connect() as conn:
        row = conn.execute(
            """INSERT INTO source_gate_decision(source_id, gate, status, evidence, reviewer)
               VALUES (%s, %s, %s, %s, %s) RETURNING decision_id""",
            (source_id, gate, status, str(evidence).strip(), str(reviewer).strip()),
        ).fetchone()
    return row[0]


def activate_source(source_id: str, reviewer: str) -> dict:
    """Enable a source only when every gate has a passing decision."""
    source_id = _check_source(source_id)
    if not reviewer or not str(reviewer).strip():
        raise GateError("reviewer is required")
    reviewer = str(reviewer).strip()
    with connect() as conn:
        decisions = _latest_decisions(conn, source_id)
        open_gates = [gate for gate in GATES if decisions.get(gate, {}).get("status") != "pass"]
        if open_gates:
            raise GateError(f"cannot activate {source_id}; open gates: {open_gates}")
        gates_json = json.dumps({gate: True for gate in GATES})
        conn.execute(
            "UPDATE source_registry SET state='enabled', gates=%s::jsonb, updated_at=now() "
            "WHERE source_id=%s",
            (gates_json, source_id),
        )
        conn.execute(
            "UPDATE source_status SET status='ok', incident=%s WHERE source_id=%s",
            (f"activated by {reviewer}", source_id),
        )
    return {
        "source_id": source_id,
        "state": "enabled",
        "gates": {gate: True for gate in GATES},
        "reviewer": reviewer,
    }


def gate_summary() -> dict:
    """Per-source state plus the latest decision per gate."""
    with connect() as conn:
        rows = conn.execute(
            """SELECT r.source_id, r.state,
                      COALESCE(agg.decisions, '{}'::jsonb)
               FROM source_registry r
               LEFT JOIN LATERAL (
                   SELECT jsonb_object_agg(decided.gate, decided.status) AS decisions
                   FROM (
                       SELECT DISTINCT ON (gate) gate, status
                       FROM source_gate_decision d
                       WHERE d.source_id = r.source_id
                       ORDER BY gate, decided_at DESC
                   ) decided
               ) agg ON true
               ORDER BY r.source_id"""
        ).fetchall()
    sources = []
    for source_id, state, decisions in rows:
        decisions = decisions or {}
        open_gates = [gate for gate in GATES if decisions.get(gate) != "pass"]
        sources.append({
            "source_id": source_id,
            "state": state,
            "gates": {gate: decisions.get(gate, "pending") for gate in GATES},
            "open_gates": open_gates,
            "ready_for_activation": not open_gates,
        })
    return {
        "sources": sources,
        "scope": "gate status is derived from recorded decisions; not an activation",
    }
