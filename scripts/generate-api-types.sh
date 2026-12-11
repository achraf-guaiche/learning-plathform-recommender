#!/usr/bin/env bash
# Regenerate frontend/src/api/schema.d.ts from the API. Run it after changing a route or schema.
set -euo pipefail
cd "$(dirname "$0")/.."

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

docker compose run --rm -T --no-deps api python -c \
  'import json; from app.main import app; print(json.dumps(app.openapi()))' 2>/dev/null \
  | tail -n 1 > "$tmp/openapi.json"

# The generator does not support TypeScript 7 yet, so it runs outside the project.
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -w /tmp \
  -v "$tmp:/in:ro" -v "$PWD/frontend/src/api:/out" node:24.24.0-alpine \
  npx -y -p openapi-typescript@7.13.0 -p typescript@5.9.3 \
  openapi-typescript /in/openapi.json -o /out/schema.d.ts
