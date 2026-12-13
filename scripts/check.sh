#!/usr/bin/env bash
# Run the same checks as CI, in a separate stack that leaves your data alone.
#   scripts/check.sh               every check
#   scripts/check.sh backend e2e   only these: backend, frontend, types, e2e, images
set -euo pipefail
cd "$(dirname "$0")/.."

export COMPOSE_PROJECT_NAME=learning-recommender-check
export COMPOSE_FILE=compose.yaml:compose.test.yaml
[[ -f .env ]] || cp .env.example .env

steps=("$@")
(( ${#steps[@]} )) || steps=(backend frontend types e2e images)

failed=()
step() { printf '\n\033[1m== %s\033[0m\n' "$1"; }
run() {
  local name=$1; shift
  if "$@"; then echo "passed: $name"; else echo "FAILED: $name"; failed+=("$name"); fi
}

cleanup() { docker compose --profile e2e down -v --remove-orphans >/dev/null 2>&1 || true; }
trap cleanup EXIT

step "Starting the check stack"
if ! docker compose up -d --build --wait --quiet-pull; then
  echo "FAILED: starting the check stack (an image did not build or a service is unhealthy, see above)"
  exit 1
fi

for name in "${steps[@]}"; do
  step "$name"
  case $name in
    backend)
      run "backend lint" docker compose exec -T api sh -c "ruff check app tests && ruff format --check app tests"
      run "backend types" docker compose exec -T api mypy
      run "demo script" docker compose run --rm --no-deps -T -v "$PWD/scripts/demo:/demo:ro" api \
        sh -c "ruff check /demo && ruff format --check /demo && mypy --strict /demo/build.py"
      run "backend tests" docker compose run --rm -T -e ENVIRONMENT=test api pytest -q
      ;;
    frontend)
      # The production image has no tools: the development image has them, and a copy of the code.
      docker build -q --target dev -t learning-recommender-frontend:dev frontend >/dev/null
      run "frontend lint" docker run --rm learning-recommender-frontend:dev npm run -s lint
      run "frontend types" docker run --rm learning-recommender-frontend:dev npm run -s typecheck
      run "frontend tests" docker run --rm learning-recommender-frontend:dev npm test
      ;;
    types)
      run "API types up to date" scripts/generate-api-types.sh --check
      ;;
    e2e)
      docker compose exec -T api python -m app.seed >/dev/null
      # After a failure, print what was on the page: the reports disappear with the container.
      # shellcheck disable=SC2016,SC2086 # expanded in the container; several arguments on purpose
      run "browser tests" docker compose --profile e2e run --rm --build e2e sh -c '
        npx playwright test "$@" && exit 0
        find /tmp/test-results -name error-context.md | sort | while read -r file; do
          printf "\n-- On the page: %s\n" "$(basename "$(dirname "$file")")"
          cat "$file"
        done
        exit 1' sh ${E2E_ARGS:-}
      ;;
    images)
      run "backend production image" docker build -q --target prod -t learning-recommender-backend:prod backend
      run "frontend production image" docker compose build -q frontend
      ;;
    *) echo "Unknown step: $name"; failed+=("$name") ;;
  esac
done

step "Result"
if (( ${#failed[@]} )); then
  printf 'FAILED: %s\n' "${failed[@]}"
  exit 1
fi
echo "All checks passed."
