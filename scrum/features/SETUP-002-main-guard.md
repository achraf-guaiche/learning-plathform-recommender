# SETUP-002: Git hook refusing commits on `main`

**Status:** Review · **Sprint:** 2 · **Points:** 1 · **Branch:** `chore/SETUP-002-main-guard`
**Origin:** sprint 1 retrospective (FEAT-005 was committed directly on `main`)

## Acceptance criteria

- [x] A commit on `main` is refused, with a message that gives the branch command
- [x] Commits on other branches work
- [x] `git merge --no-ff` into `main` works, including finishing a merge after a conflict
- [x] `git commit --no-verify` still works; a detached HEAD is not blocked
- [x] Tested in a throwaway repository: `scripts/test-githooks.sh` (7 checks), shellcheck clean

## Result

- `.githooks/pre-commit`, versioned with the project
- Turned on once per clone with `git config core.hooksPath .githooks` (git never enables hooks by itself)

**Commit message:** `chore(git): refuse commits on main with a versioned hook (SETUP-002)`
