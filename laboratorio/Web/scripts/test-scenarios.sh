#!/usr/bin/env bash
source "$(dirname -- "$0")/common.sh" dev
"${compose[@]}" exec -T mock-api python - < tests/scenarios.py
