"""GLEIF LEI identity command (preview by default, write on --execute)."""

from __future__ import annotations

from ..sources import cvm, gleif
from ..storage import connect

COMMANDS = ("identity-lei", "identity-search", "identity-refresh")


def identity_refresh(limit: int = 500) -> dict:
    """Re-fetch stored LEIs (GLEIF) and re-import the CVM issuer registry (idempotent)."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 5000:
        raise ValueError("limit must be an integer between 1 and 5000")
    summary = {"lei_refreshed": 0, "lei_failed": 0, "cnpj_processed": 0}
    with connect() as conn:
        leis = [row[0] for row in conn.execute(
            "SELECT identifier FROM entity_identifier WHERE scheme='LEI'"
        ).fetchall()]
    for lei in leis:
        try:
            record = gleif.fetch_lei_record(lei)
            if record:
                gleif.store_identity_record(record)
                summary["lei_refreshed"] += 1
        except Exception:
            summary["lei_failed"] += 1
    try:
        summary["cnpj_processed"] = cvm.store_companies(cvm.fetch_companies(limit=limit))
    except Exception:
        summary["cvm_failed"] = True
    return {"source": "F28/F19", "state": "research", "status": "refreshed", **summary}


def register(subparsers) -> None:
    parser = subparsers.add_parser(
        "identity-lei",
        help="Preview (default) or store one GLEIF LEI identity record",
    )
    parser.add_argument("lei", help="20-character LEI")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Store the record in the local entity tables; default is a no-write preview",
    )

    search = subparsers.add_parser(
        "identity-search",
        help="Search GLEIF legal-entity records by name (preview only)",
    )
    search.add_argument("name", help="Legal-entity name to search")
    search.add_argument("--limit", type=int, default=5, help="Max results (1-20)")

    refresh = subparsers.add_parser(
        "identity-refresh",
        help="Re-fetch stored LEIs (GLEIF) and the CVM issuer registry (idempotent)",
    )
    refresh.add_argument("--limit", type=int, default=500, help="Max CVM issuer rows (1-5000)")


def run(args, parser):
    if getattr(args, "command", None) == "identity-refresh":
        return identity_refresh(args.limit)
    if getattr(args, "command", None) == "identity-search":
        if isinstance(args.limit, bool) or not 1 <= args.limit <= 20:
            parser.error("--limit must be between 1 and 20")
        return {
            "source": "F28",
            "state": "research",
            "status": "search",
            "results": gleif.search_lei_records(args.name, limit=args.limit),
        }
    record = gleif.fetch_lei_record(args.lei)
    if record is None:
        return {"source": "F28", "state": "research", "status": "not_found", "lei": args.lei}
    if not args.execute:
        return {"source": "F28", "state": "research", "status": "preview", "record": record}
    entity_id = gleif.store_identity_record(record)
    return {
        "source": "F28",
        "state": "research",
        "status": "stored_identity",
        "entity_id": entity_id,
        "record": record,
    }
