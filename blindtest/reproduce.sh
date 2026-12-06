#!/usr/bin/env bash
# Hermetic reproduction of the blind-test protocol (no Postgres/Redis/API needed).
# Uses the repository's own CA engine from /workspace/backend.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-/opt/solo2611/python/bin/python}"
[ -x "$PY" ] || PY="$(command -v python3)"
"$PY" -m pytest tests/ -q
"$PY" run.py --no-api
"$PY" -m blindtest.cli verify --ledger output/ledger.jsonl
echo "OK: see output/run_report.md and output/verdict.json"
