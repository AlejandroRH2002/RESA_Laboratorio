#!/usr/bin/env bash
source "$(dirname -- "$0")/common.sh" dev
"${compose[@]}" config --format json | python3 tests/grafana.py
