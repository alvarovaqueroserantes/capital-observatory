"""Human review queue and decision commands."""

from __future__ import annotations

from .. import review

COMMANDS = ("review-queue", "review-worklist", "review-summary", "review-decide", "review-batch")


def register(subparsers) -> None:
    queue = subparsers.add_parser("review-queue", help="List unreviewed captured document versions")
    queue.add_argument("--source", help="Optional source id, e.g. F01")
    queue.add_argument("--limit", type=int, default=50, help="Max rows (1-200)")
    queue.add_argument("--offset", type=int, default=0, help="Pagination offset")

    worklist = subparsers.add_parser(
        "review-worklist", help="Rank unreviewed document versions by review risk"
    )
    worklist.add_argument("--source", help="Optional source id, e.g. F01")
    worklist.add_argument("--limit", type=int, default=20, help="Max rows (1-100)")

    subparsers.add_parser("review-summary", help="Count review decisions and the queue size")

    batch = subparsers.add_parser(
        "review-batch",
        help="Apply the policy-v1 machine review to unreviewed versions (dry-run unless --execute)",
    )
    batch.add_argument("--sources", default="F01,F02", help="Comma-separated sources (default F01,F02)")
    batch.add_argument("--reviewer", default="policy-v1")
    batch.add_argument("--execute", action="store_true")

    decide = subparsers.add_parser("review-decide", help="Record a human review decision")
    decide.add_argument("--document-version-id", type=int, required=True)
    decide.add_argument("--status", required=True, choices=sorted(review.REVIEW_STATUSES))
    decide.add_argument("--reviewer", required=True)
    decide.add_argument("--reason", required=True)
    decide.add_argument("--observation-id", type=int)


def run(args, parser):
    if args.command == "review-queue":
        return review.review_queue(args.source, limit=args.limit, offset=args.offset)
    if args.command == "review-worklist":
        return review.review_worklist(args.source, limit=args.limit)
    if args.command == "review-summary":
        return review.review_summary()
    if args.command == "review-batch":
        sources = tuple(part.strip() for part in args.sources.split(",") if part.strip())
        return review.batch_review(sources, reviewer=args.reviewer, execute=args.execute)
    decision_id = review.record_decision(
        args.document_version_id,
        args.status,
        args.reviewer,
        args.reason,
        observation_id=args.observation_id,
    )
    return {
        "decision_id": decision_id,
        "document_version_id": args.document_version_id,
        "review_status": args.status,
        "note": "decision recorded; no economic event was created",
    }
