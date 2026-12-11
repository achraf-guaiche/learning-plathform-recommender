# FEAT-009: Admin content and uploads

**Status:** Review · **Sprint:** 2 · **Points:** 8 · **Branch:** `feature/FEAT-009-admin-content`
**Specification section:** Admin requirement 1; `POST /admin/contents`; Security (uploads, audit)

## User story

As an admin, I want to add a video or PDF with its file, edit it, publish, hide or delete it, so that learners
find up-to-date content.

## Acceptance criteria

- [x] A renamed program (`.exe` as `.mp4`), an HTML file, a PDF sent as a video and an oversized file are refused
- [x] Learners and developers get 403 on every content admin route (`ALLOWED_ROLES` updated)
- [x] A published item appears in the learner catalog, and disappears when hidden
- [x] Deleting an item removes its file; replacing a file removes the previous one
- [x] Publish, hide and delete are in the audit log (ids only)
- [x] The whole journey works in a browser, upload included
- [x] All checks pass

## Result

- API (admins only): `GET/POST /admin/contents`, `GET/PUT/DELETE /admin/contents/{id}`,
  `PUT /admin/contents/{id}/file` (raw body), `POST /admin/contents/{id}/publish` and `/hide`
- Uploads: the first bytes must match the type (`ftyp` box for MP4, `%PDF-`); limits of 500 MB for videos
  and 50 MB for PDFs, checked from the declared length and again while reading; staged on disk above 8 MB;
  stored as `contents/{id}/{random}.mp4|pdf` with the server's content type; the content row is locked while
  its file changes
- Rules: publishing needs a file; a content hidden and published again keeps its first date; the type cannot
  change while a file is attached
- Migration `0006_content_files`: file size, with a constraint that key and size are set together
- Screens: contents list (status filter, title search, pages) and one page per content (status, file with
  upload progress and cancel, details, delete with confirmation); "Contents" in the admin navigation
- Production nginx accepts up to 510 MB on the upload route only, without buffering; other API routes 2 MB

**Scope beyond the backlog item, agreed before "go":** the admin screens, file clean-up, a security review.

## Tests

25 new backend tests (lifecycle, forged files, limits with and without Content-Length, editing, list filters,
roles), 26 new frontend tests (forms, publish, delete confirmation, access, duration and size formats), one
Playwright journey with a real upload and axe, and the two new screens in the accessibility sweep.
Live: a 120 MB video uploaded in about 1 s with the API under 170 MB of memory; a 60 MB PDF refused;
no file left in storage after deletion; no file content in logs.

## Security review (manual; the `security-review` skill needs a git remote)

- Admin role and CSRF checked on every route; storage names never come from the client
- Error messages do not echo the file or its name; logs hold ids only
- To do in FEAT-011 and FEAT-012: serve files with `X-Content-Type-Options: nosniff` and a fixed content type
  through short-lived signed links; display PDFs in a sandboxed viewer, since a PDF can contain scripts

## Found along the way

[BUG-003](../bugs/BUG-003-doubled-constraint-names.md): the check constraints of migration 0005 have doubled
names. Not fixed here: 0005 is merged, and the fix is its own migration.

**Commit message:** `feat(admin): manage contents and upload video and pdf files (FEAT-009)`
