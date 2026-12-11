# Decision 001: technical foundations

**Date:** 2026-12-11 · **Status:** Accepted

| Topic | Decision | Reason |
| --- | --- | --- |
| Repository | One, with `backend/`, `frontend/` and `infra/` | One developer and one release; the worker shares backend code |
| Stack | As in the specification | Already chosen |
| Compose | Explicit project name, pinned images | The folder path contains spaces; builds stay repeatable |
| Logs | Grafana, Loki, Alloy and Prometheus, in an optional Compose profile | Background jobs and the 300 ms target need visibility, without slowing daily work |
| Email | Mailpit in development | Password reset needs email, but no real service |
| File storage | MinIO through the S3 API only (replaced by [decision 002](002-file-storage.md)) | It can be replaced without code changes |
