# Soulplex 1.1.2 • Local release evidence

For 1.3.5 see [RELEASE_1_3_5.md](RELEASE_1_3_5.md). For 1.3.4 see [RELEASE_1_3_4.md](RELEASE_1_3_4.md). For 1.3.3 see [RELEASE_1_3_3.md](RELEASE_1_3_3.md). For 1.3.2 see [RELEASE_1_3_2.md](RELEASE_1_3_2.md). For 1.3.1 see [RELEASE_1_3_1.md](RELEASE_1_3_1.md). For 1.3.0 see [RELEASE_1_3_0.md](RELEASE_1_3_0.md). For 1.2.5 see [RELEASE_1_2_5.md](RELEASE_1_2_5.md). For 1.2.4 see [RELEASE_1_2_4.md](RELEASE_1_2_4.md). For 1.2.3 see [RELEASE_1_2_3.md](RELEASE_1_2_3.md). For 1.2.2 see [RELEASE_1_2_2.md](RELEASE_1_2_2.md). For 1.2.1 see [RELEASE_1_2_1_TESTS.md](RELEASE_1_2_1_TESTS.md). For 1.2.0 see [RELEASE_1_2_0.md](RELEASE_1_2_0.md). This page is the record for 1.1.2.

## Corrected 1.1.2 package

The incremental patch applies to the original 1.1.2 Pilot release. Apply it once with git apply after git apply --check, or use the corrected full ZIP. The older main-12 patch targets an earlier baseline. This correction updates the expected appearance wording in test_readiness.py and retains the discovery block assertion. Runtime code is unchanged.

The original release failed this assertion after a final copy edit. After correction the entire backend suite ran in six isolated SQLite groups with 567 passes and one PostgreSQL-only skip. The readiness and launch privacy modules passed all 13 tests on disposable PostgreSQL. Starlette emitted a TestClient deprecation warning. Other checks below describe prior runs. Live staging is outstanding.

## Original release record


**Recommended scope is supervised web staging.** The patch covers the original soulplex-main (12) v1.0.0 through this build. Use the complete ZIP or the patch, once. Apply the patch from the clean v1.0.0 project root with git apply --check followed by git apply. If your team already changed the same files, review the diff on a branch before merging. Check the source with sha256sum -c SOURCE_MANIFEST.sha256. Use docs/MOBILE-LAUNCH.md for rollout and docs/LIVE_TEST_SCRIPT.md for live acceptance.

## Checks performed for this revision

- TypeScript and Vite production build passed using locally available dependencies. The Three.js chunk was about 593 kB before gzip. A production build is separate from a Docker deployment.
- SQLite coverage was split across six isolated pytest processes plus the local mail test. 567 passed, one PostgreSQL-specific skip. An initial isolated AI test failed because the budget table had not been created. The module now initializes its schema and its entire group passed on rerun. The suite emitted a Starlette TestClient deprecation warning.
- PostgreSQL 17.12 on local disposable databases passed 150 focused checks plus five additional AI and mail checks. The local dump, restore and deletion reapplication drill passed. This is a subset of backend coverage. Do not add the SQLite and PostgreSQL counts together.
- Chromium with WebGL disabled passed Studio at widths 320, 360, 390 and 1440. Width 375 covered interrupted save, simulated keyboard height, retry and resume. The two-member browser test exercised 390 and 360 together and 320 and 360 together, including pause, single-step replay, voice preview, consent, messages, block and persistence checks. Error and provider fixtures use fictional accounts.
- The browser test enrolled a disposable operator using the actual setup CLI, checked refusal before proof, supplied a locally computed authenticator code through the UI and confirmed access. No manually inserted session proof. Use a real authenticator on staging.
- The new mail test uses an ephemeral local TLS certificate and a loopback SMTP server. It exercises STARTTLS, both links, single use and invalidation of the original session. It requires OpenSSL. It does not contact an external mailbox.
- After the suite, wording about choosing a face was aligned with the illustration-only option. The web build, a focused backend group and the 320/360 browser flow were repeated for this edit.

## Still open before invitations

Run hosted CI with the full sequential suites and Docker. Validate live provider dialogue, owner feedback on two dates, moderation, real inbox delivery, operator device enrollment, real device keyboards, assistive technology, WebGL, load, budget limits and recovery on the intended host. Check any existing photos separately. No photo content classifier is included. Do not claim that ratings train the twin. The new tone preview uses fixed examples.

## Historical 1.1.1 local evidence

**Decision — supervised web staging.** The owner comparison and the permission checks work locally. No production deployment was made. Whether real owners recognise their own voice in an Animoca Minds conversation is still unmeasured.

## What ran

| Check | Measured result |
| --- | --- |
| Python 3.12.16 on disposable SQLite | 563 passed, 1 skipped, 1 warning in 565.28s (0:09:25). The skipped row-lock test requires PostgreSQL. |
| Full suite on disposable PostgreSQL 17.12 | 564 passed, 1 warning in 590.66s (0:09:50). Separately, all 121 focused checks passed. The counts overlap. |
| Frontend clean install, TypeScript and Vite | Passed with Node 24.24.0 and npm 11.21.3. A second build from extracted sources produced byte-identical dist files. Docker pins Node 24.23.0. |
| Chromium with WebGL disabled | Studio passed at 320, 360, 390 and 1440 CSS pixels. Interrupted save, retry, viewport-height reduction and resume passed at 375. |
| Two independent browser contexts | Passed the two-person journey at 390 and 360. The date and blocking flow also passed with the first viewport reduced to 320. |
| Offline walkthrough | 24 screenshots loaded. Screen selector and navigation checked at 320, 390 and 1360. |
| Upgrade on PostgreSQL | The 1.1.0 seed produced 212 approved About records. One was marked edited. On first API start 211 became private, one remained shared. After deliberately re-enabling one, the second start preserved both shared records. |
| Backup drill on local PostgreSQL | A real custom-format dump restored a deleted test account and 19 memories. Applying the deletion list removed them. Live and restored counts agreed at 18 users and 259 memories. |
| Release workflow | Local YAML and job dependency checks only. Hosted CI, container build and deployed restore remain open. |

### Scope of the tests

The backend runs use `python -m pytest -q` with the repository fixtures. PostgreSQL uses a separate empty test database. Each run uses the standard test order. Screening also runs independently with an initialised schema. A fictional cast shares one password hash per seed when the test-only credential is explicitly configured. Real password hashing and verification are unchanged. There is one Starlette TestClient deprecation warning.

During development, an early run caught old assumptions about automatic sharing and a chosen illustration being replaced on reload. We changed the assertions to check private first, opt-in and withdrawal, and fixed the appearance check. A file-name collision briefly displaced the older account tests. The final source retains the six original checks in `test_hardening.py` and places the seven new privacy and review checks in `test_launch_privacy.py`. The additional Minds test checks the next conversation with a simulated provider transport. Earlier partial and interrupted runs are excluded from the table.

- Discovery checks cover every single-age cut point across the supported age bands. They also exercise legacy query parameters, a unique phrase before and after permission changes, identifying legacy text and account-level withdrawal. They cover the reported paths. They cannot guarantee anonymity against inferences from a small pool or details people deliberately share.
- The browser test uses fictional members, simulated dialogue, email and screening. It exercises an invitation, acceptance, replay, a draft comparison and clearing, a private review, a voice change, mutual profile reveal, mutual chat, message delivery, blocking and the cancel-and-reload path for a specific memory. It checks for the test draft in outgoing requests and browser storage. Device keyboards and operating-system features are outside that test.
- The owner can assess a sentence and request a tone. The test verifies that the instruction reaches the intended representative on a subsequent simulated date. It cannot establish that a live model obeys or that the owner prefers its answer. A replay can help the person decide to pass.

## Before an invitation

Use [the deployment handoff](MOBILE-LAUNCH.md) and [the existing 26-step live script](LIVE_TEST_SCRIPT.md). Require a live, independently confirmed Minds route, provider screening, real email recovery, operator and adult checks, measured spend, worker recovery, private withdrawal, physical Safari and Chrome, and a restoration exercise on the actual hosting stack. Collect a first and repeat assessment before making a fidelity claim. Do not count fallback conversations as live Minds. Keep the old image, protect the database and leave the older phone export out of the invitation path.
