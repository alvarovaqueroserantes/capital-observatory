# Capital Observatory — common local tasks.
# Requires Docker (or Podman) with Compose v2. Uses the git-ignored .env.

COMPOSE := docker compose --env-file .env -f infra/compose.yaml

.PHONY: init up down restart logs ps status test cli migrate nport-refresh mcp-http mcp-http-down

init: ## create .env and start the stack
	./scripts/initialize-local.sh -s

up: ## start (build) the stack
	$(COMPOSE) up -d --build

down: ## stop the stack
	$(COMPOSE) down

restart: down up

logs: ## tail logs
	$(COMPOSE) logs -f --tail=100

ps: ## show service status
	$(COMPOSE) ps

status: ## source status from the collector
	$(COMPOSE) exec -T collector python -m observatory.cli status

cli: ## open the CLI (pass ARGS=... to run one command)
	$(COMPOSE) exec -T collector python -m observatory.cli $(ARGS)

migrate: ## apply database migrations
	$(COMPOSE) exec -T collector python -m observatory.cli migrate

nport-refresh: ## incremental N-PORT refresh (uses stored depth settings)
	$(COMPOSE) exec -T collector python -m observatory.cli nport-refresh --execute

test: ## run the test suite
	pytest -q

mcp-http: ## expose the read-only MCP on 127.0.0.1:8811 (loopback only)
	docker compose --env-file .env -f infra/compose.yaml -f infra/compose.mcp-local.yaml up -d observatory_mcp

mcp-http-down: ## stop publishing the MCP port
	docker compose --env-file .env -f infra/compose.yaml up -d observatory_mcp
