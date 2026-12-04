#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

mode=${1:-dev}
case "$mode" in
  dev) default_env=.env ;;
  integration|prod) default_env=.env.$mode ;;
  *) echo 'Uso: scripts/<comando>.sh [dev|integration|prod]' >&2; exit 2 ;;
esac
command -v docker >/dev/null || { echo 'Falta Docker Engine.' >&2; exit 1; }
docker compose version >/dev/null || { echo 'Falta Docker Compose v2.' >&2; exit 1; }
env_file=${OSPF_ENV_FILE:-$default_env}
[[ -f "$env_file" ]] || { printf 'Falta %s. Copia %s.example y configura las credenciales.\n' "$env_file" "$default_env" >&2; exit 1; }
compose=(docker compose --env-file "$env_file" -f compose.yaml -f "compose.$mode.yaml")
