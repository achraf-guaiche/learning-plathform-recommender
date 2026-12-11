# Sprint 1: Foundation

**Dates:** 2026-12-11 to 2026-12-24 (two weeks)
**Goal:** three roles can log in to the application running in Docker, and CI passes.
**Result:** goal met locally; CI awaits its first run on GitHub.

| ID | Item | Points | Result |
| --- | --- | --- | --- |
| SETUP-001 | Scrum workspace | 2 | Done |
| FEAT-001 | Compose stack | 5 | Done |
| FEAT-002 | Database and migrations | 3 | Done |
| FEAT-003 | Authentication | 8 | Done |
| FEAT-004 | Roles and audit log | 3 | Done |
| FEAT-005 | Design system and auth screens | 5 | Done (committed on `main`, no branch) |
| FEAT-006 | CI | 3 | Review: green locally, not yet run on GitHub |
| FEAT-007 | Logs and metrics | 5 | Done |

**Velocity:** 31 of 34 points. **Bugs:** 2 found, 2 fixed.

## Review

What the product does now:

- Learners register, choose topics, log in and out, and reset a password by email.
- Learners, developers and admins each see only their own pages; the server checks every admin route.
- Every role change is recorded in an audit log that the application cannot change.
- One command runs 10 checks: lint, types, 114 backend tests (95% coverage), 22 frontend tests, 13 browser tests
  including accessibility at 3 widths and 2 themes, and both production images.
- Grafana shows response time against the 300 ms target, traffic, errors, the job queue and searchable logs.

Changes to the plan:

| Change | Reason | Recorded in |
| --- | --- | --- |
| SeaweedFS replaces MinIO | MinIO's images were withdrawn and its repository archived | Decision 002 |
| Server-side sessions, CSRF tokens, Redis rate limits | Specification asks for secure cookies and rate limits | Decision 003 |
| Biome instead of ESLint | ESLint's TypeScript support does not work with TypeScript 7 | Decision 004 |
| Two staff pages added (system status, activity log) | Each role needed something real to see | FEAT-005 |

## Retrospective

**What went well**

- Plan, "go", build, then commit: each item was small enough to review, and the scrum files stayed current.
- Tests caught real bugs before commit: login screen not reacting after login, every background job about to
  fail after an RQ change, route labels without their prefix.
- Privacy checks found real leaks, not hypothetical ones: Uvicorn's access log (search text), RQ's failure log
  (job arguments), PostgreSQL's error details (emails).

**What went badly**

| Problem | Cost | Action |
| --- | --- | --- |
| Switching branches deleted folders that running containers used | API and worker down twice | Fixed: code mounts stay inside folders that exist on every branch; README gives the restart command |
| FEAT-005 committed directly on `main` | No merge commit; harmless this time | SETUP-002 (below): a git hook that refuses commits on `main` |
| FEAT-005 grew beyond its 5 points (two extra pages, one migration) | Larger review | Split items above 8 points; mention any extra scope in the plan before "go" |
| Bug found mid-item (BUG-002) fixed inside FEAT-007 | Workflow rule bent | Acceptable when the item's own criteria require the fix; always give it a bug file |
| CI never ran on GitHub | Last criterion of FEAT-006 open | Create the repository at the start of sprint 2 |
| A full check takes about 5 minutes | Slower feedback | Run single steps while working (`scripts/check.sh backend`); everything before commit |

**Proposed improvement:** SETUP-002, 1 point: a versioned git hook (`.githooks/pre-commit`) that refuses
commits on `main`, enabled once with `git config core.hooksPath .githooks`.
