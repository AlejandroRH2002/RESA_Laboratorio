#!/usr/bin/env bash
source "$(dirname -- "$0")/common.sh"
trap 'echo "El despliegue falló. Revisa los servicios con: docker compose --env-file $env_file -f compose.yaml -f compose.$mode.yaml logs --tail=80" >&2' ERR
docker info >/dev/null
"${compose[@]}" config --quiet

if [[ $mode != dev ]]; then
  echo 'Comprobando los tres endpoints del Monitor desde el host…'
  # Compose resuelve las variables. Python lee JSON sin imprimir credenciales.
  command -v python3 >/dev/null || { echo 'Falta python3.' >&2; exit 1; }
  if ! "${compose[@]}" config --format json | python3 scripts/probe-monitor.py; then
    echo 'Monitor sin verificar. Grafana arrancará y mostrará el estado de integración.' >&2
  fi
fi

"${compose[@]}" build --pull
"${compose[@]}" up -d --wait --wait-timeout 180
"${compose[@]}" ps
"${compose[@]}" exec -T grafana wget -qO- http://127.0.0.1:3000/api/health
echo
if [[ $mode == prod ]]; then
  base=$("${compose[@]}" exec -T grafana printenv GF_SERVER_ROOT_URL)
else
  address=$("${compose[@]}" port grafana 3000)
  base="http://$address"
fi
echo "Dashboard disponible en ${base%/}/d/ospf-monitor"
