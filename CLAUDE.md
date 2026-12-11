# Learning platform recommender

A learning platform for videos and PDFs whose team can switch, compare and tune recommendation algorithms.

- Requirements: `Learning platform recommender specification.md`
- Current work: `scrum/board.md`
- All items: `scrum/backlog.md`

## Workflow: follow it for every feature and bug fix

1. Read `scrum/board.md`, then present a short plan for **one** item: goal, files, acceptance criteria, tests.
   Name any scope beyond the backlog item before "go".
2. **Wait for "go".** Do not implement before it. One "go" covers one item.
3. Create the branch (`feature/…`, `fix/…`, `chore/…`), implement, and run `scripts/check.sh`.
4. Update the item file, `scrum/board.md` and `scrum/backlog.md`.
5. Report the test results honestly and give the commit message, such as `feat(auth): add login (FEAT-003)`.

**Never run `git commit`, `git merge` or `git push`.** The user does this.

A bug found along the way gets a file in `scrum/bugs/` and its own plan, unless the current item caused it.

## Skills

Load the matching project skill before working: `backend`, `frontend-ui`, `devops`, `security`, `data-science`.
Also use `dataviz` for charts and `security-review` for authentication, upload and export changes.

## Notes

- The folder path contains spaces: quote it in commands.
