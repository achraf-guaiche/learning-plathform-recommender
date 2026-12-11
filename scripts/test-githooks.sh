#!/usr/bin/env bash
# Tests .githooks in a throwaway repository: this one is never touched.
set -euo pipefail
hooks="$(cd "$(dirname "$0")/../.githooks" && pwd)"
repo="$(mktemp -d)"
trap 'rm -rf "$repo"' EXIT
cd "$repo"

failures=0
expect() {  # expect <ok|refused> <description> <command...>
  local want=$1 what=$2; shift 2
  if "$@" >/dev/null 2>"$repo/.err"; then got=ok; else got=refused; fi
  if [[ $got == "$want" ]]; then echo "ok    $what"; else echo "FAIL  $what (got $got)"; cat "$repo/.err"; failures=$((failures + 1)); fi
}

git init -q -b main .
git config user.email test@example.com
git config user.name Test
git config core.hooksPath "$hooks"
git commit -q --allow-empty --no-verify -m "initial"

echo a > file && git add file
expect refused "commit on main" git commit -q -m "on main"
if grep -q "git switch -c" "$repo/.err"; then
  echo "ok    message suggests a branch"
else
  echo "FAIL  message does not suggest a branch"; failures=$((failures + 1))
fi
expect ok "commit on main with --no-verify" git commit -q --no-verify -m "forced"

git switch -q -c feature/one
echo b >> file && git add file
expect ok "commit on a feature branch" git commit -q -m "feature"
git switch -q main
expect ok "merge --no-ff into main" git merge -q --no-ff feature/one -m "merge one"

git switch -q -c feature/two && echo two > file && git add file && git commit -q -m two
git switch -q main && git switch -q -c feature/three && echo three > file && git add file && git commit -q -m three
git switch -q main && git merge -q --no-ff feature/two -m "merge two"
git merge -q --no-ff feature/three -m "merge three" >/dev/null 2>&1 || true
echo resolved > file && git add file
expect ok "finish a merge after a conflict" git commit -q --no-edit

git switch -q --detach HEAD
echo c >> file && git add file
expect ok "commit on a detached HEAD" git commit -q -m detached

echo
if (( failures )); then echo "$failures FAILED"; exit 1; fi
echo "All hook tests passed."
