#!/usr/bin/env bash
# Time lists at the target size, over HTTP, in a separate stack that leaves your data alone.
# Writes reports/load-test.md. Takes about 25 minutes and 3 GB of memory.
#   scripts/load-test.sh                 with 1, 2 and 4 API processes
#   PROCESSES="1 4" scripts/load-test.sh only these
set -euo pipefail
cd "$(dirname "$0")/.."

export COMPOSE_PROJECT_NAME=learning-recommender-load
export COMPOSE_FILE=compose.yaml:compose.load.yaml
[[ -f .env ]] || cp .env.example .env

results=reports/load-test.jsonl.part
cleanup() {
  docker compose down -v --remove-orphans >/dev/null 2>&1 || true
  rm -f "$results" reports/load-test.md.part
}
trap cleanup EXIT
loadtest() { docker compose run --rm --no-deps -T api python -m app.loadtest "$@"; }

mkdir -p reports
: > "$results"
docker compose up -d --build --wait --quiet-pull api >&2
echo "Filling the database" >&2
loadtest fill >> "$results"
loadtest train >> "$results"
for processes in ${PROCESSES:-1 2 4}; do
  # Another number of processes is another container.
  API_PROCESSES=$processes docker compose up -d --wait api >&2
  loadtest run --workers "$processes" >> "$results"
  used=$(docker stats --no-stream --format '{{.MemUsage}}' "$(docker compose ps -q api)")
  mb=$(python3 -c '
import re, sys
value, unit = re.match(r"([\d.]+)(\w+)", sys.argv[1]).groups()
print(float(value) * {"KiB": 1 / 1024, "MiB": 1, "GiB": 1024}[unit])' "$used")
  printf '{"kind": "memory", "workers": %s, "mb": %s}\n' "$processes" "$mb" >> "$results"
done
loadtest report < "$results" > reports/load-test.md.part
mv reports/load-test.md.part reports/load-test.md
echo "Written: reports/load-test.md" >&2
