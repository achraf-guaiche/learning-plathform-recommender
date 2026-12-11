# Decision 004: one check script for local runs and CI

**Date:** 2026-12-11 · **Status:** Accepted

| Topic | Decision | Reason |
| --- | --- | --- |
| Definition | `scripts/check.sh`; the workflow only calls it | Local and CI results cannot drift apart |
| Isolation | Separate Compose project, removed afterwards | Developers' data is never touched |
| Frontend under test | Production image (nginx) | Tests what would be deployed |
| Browser tests | Playwright in its official image, sharing the frontend's network | The browser sees `localhost`, so secure cookies work without https |
| Frontend lint | Biome | ESLint's TypeScript support needs TypeScript 5's compiler API, which TypeScript 7 removed |
| Retries | None | A test that passes only sometimes must be fixed, not hidden |

Not yet: Docker layer caching on GitHub. Each run builds from scratch, which takes several minutes.
