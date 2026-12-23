# 1.2.1 local release evidence

22 December 2026. Actual fresh runs on the updated source, disposable databases and fictional users. Provider calls in the browser and test suite were stubbed; no real messages, payments or member data were used.

| Check | Result |
|---|---|
| SQLite full suite (unmodified apart from the added regression tests and intentional Minds slot expectation) | **610 passed, 1 expected PostgreSQL-only skip**; 269.03 seconds |
| PostgreSQL 17.12 full suite | **611 passed**; 345.64 seconds |
| Focused lease, pool, worker, concurrency, release tests | 26 passed, 1 expected skip before full rerun |
| Python package versions | Installed runtime package versions match backend/requirements.txt |
| TypeScript / Vite | Production build passed, Node 24.24.0, npm 11.21.3 |
| Frontend dependency tree | npm ls --all successful |
| Shipped mobile Studio | 320, 360 quick start, 390, 1440 and 375 keyboard/interrupted-save path passed |
| Shipped two-session pair test (320/360) | Passed with simulated expired lease and explicit renewed acceptance; private compare, review, voice, mutual reveal/chat and block |
| Independent pair run (390/360) with real worker scheduler | Passed all pair checks; local provider stubs |
| Invite link | Prefill, reject wrong code, correct code, quick start and resume passed |
| Lease renewal probe | Accelerated lease 0.6s, renewal 0.15s, provider 1.5s; completed with 9 renewals, lease removed |
| PostgreSQL browsing probe | 40 concurrent sessions across eight fixture accounts; 360/360 reads successful, 17/17 health samples successful |
| PostgreSQL 17.12 restore drill | Passed; actual pg_dump/pg_restore and reapply deletion fingerprint; deleted user, memories and dates absent |
| Source ZIP / manifest | Recomputed for 1.2.1; final archive verified separately |

The browsing probe is a synthetic local load exercise, not a production SLA. 120 requests to each endpoint; p95 0.93s candidates, 0.834s scenes, 1.873s search. No provider dates were generated in that load test. Full suites retain a non-failing Starlette/httpx TestClient deprecation warning.

## Reproduce

From a pristine checkout with the pinned environment and dependencies:
- `cd backend && python -m pytest -q` (SQLite)
- `cd backend && TEST_DATABASE_URL=<disposable-postgresql-17-url> python -m pytest -q` (destroys tables in that database; never use production)
- `cd frontend && npm ci --ignore-scripts && npm run build`
- `python scripts/mobile_studio.py`
- `python scripts/mobile_pair.py`
- `TEST_INTERRUPTED_DATE=1 WIDTH=320 python scripts/mobile_pair.py`
- `PGBIN=<pg17-bin> PGURL=<scratch-server-url> bash scripts/backup_drill.sh`
- `docker compose build` on a host with Docker
- `sha256sum -c SOURCE_MANIFEST.sha256 --quiet` on source archive

## Limits

Clean offline npm ci could not fetch uncached yallist 3.1.1; the successful build used the installed locked dependency tree from the 1.2.0 test environment. The exactly pinned container toolchain and Docker could not be built here. Hosted CI, real email/verification flows, live Animoca Minds and model fidelity, moderation-provider live behavior, physical iPhone Safari/Android Chrome, screen readers, live staging and real hosting load are outstanding. Browser tests used Chromium at phone-sized viewports with WebGL disabled. Do not claim these are native phone tests.

The release is ready for developer staging deployment, not a blanket public launch approval. Complete LIVE_TEST_SCRIPT.md before real user invitations.
