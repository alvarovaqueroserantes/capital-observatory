"""Semantic embedding and cross-lingual lead search commands."""

from __future__ import annotations

from ..embeddings import embed_leads, semantic_search

COMMANDS = ("embed-leads", "search-leads-semantic")


def register(subparsers) -> None:
    embed = subparsers.add_parser(
        "embed-leads", help="Embed discovery leads for semantic search (dry-run unless --execute)"
    )
    embed.add_argument("--model", help="Embedding model (else OBSERVATORY_EMBEDDING_MODEL or hashing)")
    embed.add_argument("--limit", type=int)
    embed.add_argument("--execute", action="store_true")

    search = subparsers.add_parser(
        "search-leads-semantic", help="Cosine-similarity (cross-lingual) search over leads"
    )
    search.add_argument("query")
    search.add_argument("--language")
    search.add_argument("--region")
    search.add_argument("--top-k", type=int, default=10)
    search.add_argument("--model")


def run(args, parser):
    if args.command == "embed-leads":
        return embed_leads(limit=args.limit, model=args.model, execute=args.execute)
    return semantic_search(
        args.query, language=args.language, region=args.region, top_k=args.top_k, model=args.model
    )
