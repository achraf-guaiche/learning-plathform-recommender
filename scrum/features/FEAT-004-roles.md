# FEAT-004: Roles and audit log

**Status:** Review · **Sprint:** 1 · **Points:** 3 · **Branch:** `feature/FEAT-004-roles`
**Specification section:** Goals and scope; API endpoints; Security

## User story

As an admin, I want each role limited to its own actions and sensitive ones recorded, so that the platform can be trusted.

## Acceptance criteria

- [x] Each role gets the right answer on every admin route
- [x] A role change takes effect on the next request
- [x] Every role change is recorded
- [x] The database refuses to edit or delete audit entries
- [x] The log stores user ids, never emails

## Result

- `require_developer` and `require_admin`; every route on the admin router refuses learners by default
- A test fails when an admin route is missing from the access table, or answers the wrong role
- `audit_log` table (migration 0003) and `GET /api/v1/admin/audit-log`, for admins
- `python -m app.set_role` changes a role; the last admin cannot be removed

Limit: the trigger stops mistakes and the application, not someone with full database access.

**Commit message:** `feat(auth): add role checks, audit log and role command (FEAT-004)`
