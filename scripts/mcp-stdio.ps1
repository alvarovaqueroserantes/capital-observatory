# Run the read-only MCP over stdio (for clients that spawn a command).
# The stack must be running (docker compose up -d).
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
docker compose --env-file (Join-Path $root '.env') -f (Join-Path $root 'infra/compose.yaml') `
  exec -T observatory_mcp python -m observatory.mcp_server --stdio
