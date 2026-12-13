# FEAT-014: Admin management of users and roles

**Status:** Review · **Sprint:** 4 · **Points:** 3 · **Branch:** `feature/FEAT-014-user-management`
**Specification section:** "Manage users and roles"; roles table. The endpoints were missing from the specification

## User story

As an admin, I want to see who has an account and change their role, so that I do not need the command line.

## Acceptance criteria

- [x] An admin lists accounts page by page, searches by email and filters by role
- [x] An admin changes a role after confirming, and it applies from that person's next request
- [x] The last admin cannot be removed, and the page explains why
- [x] Every change appears in the activity log, with ids and never emails
- [x] Developers and learners have no access, which the server checks
- [x] The page works with a keyboard, on a phone and in both themes
- [x] All checks pass

## Result

- `POST /admin/users/search` and `PUT /admin/users/{id}/role`, for admins only
- A Users page. Each account shows the short id that the activity log uses
- The role command still works: `python -m app.set_role`

## Decisions

Approved with the plan: simulated learners are hidden; admins cannot change their own role on the page; the search text
is sent in the request body, so that emails stay out of addresses. Not included: creating, blocking or deleting someone
else's account.

Made while building:

- **An admin who was just removed cannot change anyone**, even when their request was already allowed. This is checked
  again once the admins are locked. Before, two admins could remove each other at the same moment, if a third existed.
- Only the email, role, id and date are sent to the page: not the topics, the consent nor the activity.

## Security review (by hand)

| Risk | Answer |
| --- | --- |
| Someone gives themselves a role | Admins only, checked on the server for both routes; a test covers each role |
| A forged request from another site | CSRF token required, tested |
| No admin left | An admin cannot change their own role; changes are made one at a time |
| Emails in logs or addresses | Sent in the body; tested in the application logs and in the browser |
| Special characters in the search | `%`, `_` and `\` mean themselves; the value is a parameter, never part of the query |

## Header

The seventh link made the admin's menu 44 px too wide on a tablet. Below 1152 px, the menu now has its own line, for
every role.
