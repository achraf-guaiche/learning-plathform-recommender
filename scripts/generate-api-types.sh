#!/usr/bin/env bash
# Regenerate frontend/src/api/schema.d.ts from the API. Run it after changing a route or schema.
# With --check, change nothing and fail if the file is out of date.
set -euo pipefail
cd "$(dirname "$0")/.."

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

docker compose run --rm -T --no-deps api python -c \
  'import json; from app.main import app; print(json.dumps(app.openapi()))' 2>/dev/null \
  | tail -n 1 > "$tmp/openapi.json"

# The generator does not support TypeScript 7 yet, so it runs outside the project.
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e npm_config_update_notifier=false \
  -v "$tmp:/work" node:24.24.0-alpine \
  npx -y -p openapi-typescript@7.13.0 -p typescript@5.9.3 \
  openapi-typescript /work/openapi.json -o /work/schema.d.ts >/dev/null

target=frontend/src/api/schema.d.ts
if [[ "${1:-}" == "--check" ]]; then
  if ! diff -u "$target" "$tmp/schema.d.ts"; then
    echo "API types are out of date: run scripts/generate-api-types.sh" >&2
    exit 1
  fi
else
  cp "$tmp/schema.d.ts" "$target"
fi
