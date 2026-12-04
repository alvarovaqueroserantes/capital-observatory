#!/usr/bin/env bash
# Cross-platform local bootstrap: create a private .env and optionally start the stack.
# Usage: ./scripts/initialize-local.sh [-s|--start]
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
env_file="$root/.env"
start=0
for arg in "$@"; do
  case "$arg" in -s|--start) start=1 ;; esac
done

gen_secret() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex 24
  else
    head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n'
  fi
}

if [ ! -f "$env_file" ]; then
  umask 077
  printf 'POSTGRES_PASSWORD=%s\nCOLLECTOR_TOKEN=%s\nSEC_USER_AGENT=\n' \
    "$(gen_secret)" "$(gen_secret)" > "$env_file"
  echo "Created private .env. Set SEC_USER_AGENT to your operator name and contact email before SEC access."
else
  echo "Existing .env retained."
fi

if [ "$start" = 1 ]; then
  docker compose --env-file "$env_file" -f "$root/infra/compose.yaml" up -d --build
  echo "Stack starting. Check with: make status"
fi
