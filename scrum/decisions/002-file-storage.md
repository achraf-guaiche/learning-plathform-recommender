# Decision 002: SeaweedFS replaces MinIO

**Date:** 2026-12-11 · **Status:** Accepted · **Replaces:** the MinIO choice in the specification and decision 001

**Why:** the MinIO repository is archived and its images are no longer on Docker Hub or Quay.

**Decision:** SeaweedFS (Apache 2.0, maintained), used only through its S3 API. Garage (AGPL, more setup) and
building the archived MinIO source (no security fixes) were rejected.

**Consequences:**

- Where the specification says MinIO, read SeaweedFS.
- SeaweedFS accepts any key when no identity is configured, so Compose always defines one. Tests check that
  anonymous requests and wrong keys are refused.
- Its other ports have no login and must never be published.
