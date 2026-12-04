# Local development

## Requirements

- **Docker Desktop** (or Podman with Compose v2) — runs PostgreSQL, the collector,
  the read-only MCP server and the Windmill scheduler/worker.
- **Python 3.11+** — only for running the tests or the CLI outside the container.
- **PowerShell 7+** — only for the Windows helper scripts (macOS/Linux use the
  shell scripts).

## Get started

```bash
git clone 
cd capital-observatory

# macOS/Linux
./scripts/initialize-local.sh -s
# Windows (PowerShell 7)
# pwsh -File scripts/Initialize-Local.ps1 -Start
```

This creates a git-ignored `.env` with generated secrets and starts the stack.
Set `SEC_USER_AGENT` (your name and contact email) before SEC collection. The
database migrates automatically when the collector starts.

## Everyday commands

Use the `Makefile` (or the equivalent `docker compose` calls):

```bash
make status           # source status from the collector
make logs             # tail service logs
make cli ARGS="--help"
make migrate
make nport-refresh    # incremental N-PORT collection (uses stored depth settings)
make test             # run the test suite locally
```

## Layout

```
observatory/      Python package: collectors, analysis, MCP server, CLI, migrations
infra/            Dockerfile and Compose files
scripts/          setup, refresh and helper scripts (PowerShell + shell)
tests/            pytest suite
docs/             context, research notes, roadmap and operations
windmill/         scheduler scripts (optional)
```

## Connecting an MCP client

See [operations](operations.md#connect-any-mcp-client-stdio-or-loopback-http) for
the two local paths (**stdio** or **loopback HTTP**), and the OpenAI Secure MCP
Tunnel setup for the hosted ChatGPT app.

## Notes

- Keep the repository public-safe: no credentials, private notes, screenshots or
  downloaded personal data.
- Data rights are per source; see [data and licensing](data-and-licensing.md).
