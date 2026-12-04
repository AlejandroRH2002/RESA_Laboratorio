#!/usr/bin/env bash
source "$(dirname -- "$0")/common.sh"
"${compose[@]}" ps
"${compose[@]}" exec -T grafana wget -qO- http://127.0.0.1:3000/api/health
echo
if [[ $mode == dev ]]; then
  "${compose[@]}" exec -T mock-api python -c 'from urllib.request import urlopen; print(urlopen("http://127.0.0.1:8000/health", timeout=3).read().decode())'
fi
