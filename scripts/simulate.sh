#!/usr/bin/env bash
# Creates simulated learners in the running stack, replacing the previous ones. Real accounts are not touched.
#   scripts/simulate.sh                              300 learners, 60 days, seed 1
#   scripts/simulate.sh --learners 50 --days 30 --seed 7 --end 2026-12-01
#   scripts/simulate.sh --delete                     removes them all
# Needs: the stack running (docker compose up --wait) and published content (scripts/demo-catalog.sh).
set -euo pipefail
cd "$(dirname "$0")/.."
exec docker compose exec -T api python -m app.simulate "$@"
