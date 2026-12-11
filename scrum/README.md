# Scrum guide

| File | Purpose |
| --- | --- |
| [backlog.md](backlog.md) | Every item, with priority, points, sprint and status |
| [board.md](board.md) | Current sprint only |
| [sprints/](sprints/) | Goal, items, review and retrospective of each sprint |
| [features/](features/) | One file per feature or setup item, written when it is planned |
| [bugs/](bugs/) | One file per bug |
| [decisions/](decisions/) | Architecture decisions and their reasons |

## Workflow

1. **Plan.** Claude presents the goal, files, acceptance criteria and tests.
2. **Go.** The product owner approves. Nothing is implemented before this.
3. **Build.** Claude creates the branch, implements, tests and updates these files. The item moves to Review.
4. **Report.** Claude gives the test results and a commit message.
5. **Commit.** The product owner commits and merges. Claude never commits or pushes.
6. **Close.** The item moves to Done once merged.

## Naming

| Kind | ID | Branch | Commit |
| --- | --- | --- | --- |
| Feature | FEAT-001 | `feature/FEAT-001-compose-stack` | `feat(infra): add compose stack (FEAT-001)` |
| Bug | BUG-001 | `fix/BUG-001-short-name` | `fix(auth): correct cookie expiry (BUG-001)` |
| Setup | SETUP-001 | `chore/SETUP-001-short-name` | `chore(scrum): set up workspace (SETUP-001)` |

SETUP-001 is committed directly on `main`, because the repository has no history yet.

**Statuses:** To do, In progress, Review, Done, Blocked.
**Priorities:** Must, Should, Could.
**Points:** 1, 2, 3, 5, 8, 13. They measure relative effort, not days. Items above 8 are split before planning.

## Definition of Ready

- Acceptance criteria can be tested.
- Dependencies are done.
- The plan has been approved.

## Definition of Done

- Acceptance criteria are met.
- Tests pass, and backend coverage is at least 80%.
- Lint and type checks pass.
- New screens work on mobile and with the keyboard.
- No secret is in the repository; admin routes check the role on the server.
- Scrum files are up to date.
