#!/usr/bin/env bash
# Run the read-only MCP over stdio (for clients that spawn a command).
# The stack must be running (docker compose up -d).
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec docker compose --env-file "$root/.env" -f "$root/infra/compose.yaml" \
  exec -T observatory_mcp python -m observatory.mcp_server --stdio
