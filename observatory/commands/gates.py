"""Source readiness and gate-register commands."""

from __future__ import annotations

from ..gates import (
    GATES,
    STATUSES,
    activate_source,
    gate_summary,
    record_gate_decision,
    source_readiness,
)

COMMANDS = ("source-readiness", "source-gates", "source-gate-decide", "source-activate")


def register(subparsers) -> None:
    readiness = subparsers.add_parser(
        "source-readiness", help="Readiness view for one source: gates, rights, counts"
    )
    readiness.add_argument("source_id", help="Source id, e.g. F01")

    subparsers.add_parser("source-gates", help="Gate status for every source")

    decide = subparsers.add_parser(
        "source-gate-decide", help="Record a source gate decision with evidence (never activates)"
    )
    decide.add_argument("source_id", help="Source id, e.g. F01")
    decide.add_argument("gate", choices=sorted(GATES), help="Gate to decide")
    decide.add_argument("--status", required=True, choices=sorted(STATUSES))
    decide.add_argument("--evidence", required=True, help="Evidence reference for the decision")
    decide.add_argument("--reviewer", required=True)

    activate = subparsers.add_parser(
        "source-activate", help="Enable a source once every gate has a passing decision"
    )
    activate.add_argument("source_id", help="Source id, e.g. F01")
    activate.add_argument("--reviewer", required=True)


def run(args, parser):
    if args.command == "source-readiness":
        return source_readiness(args.source_id)
    if args.command == "source-gates":
        return gate_summary()
    if args.command == "source-activate":
        return activate_source(args.source_id, args.reviewer)
    decision_id = record_gate_decision(
        args.source_id, args.gate, args.status, args.evidence, args.reviewer
    )
    return {
        "decision_id": decision_id,
        "source_id": args.source_id,
        "gate": args.gate,
        "status": args.status,
        "note": "decision recorded; the source state was not changed",
    }
