# Soulplex · 1.2.5

**1.2.5 · Candidate for a supervised pilot in Dubai.** [What changed](docs/RELEASE_1_2_5.md) · [Pilot rules](docs/PILOT_V1.md) · [Before inviting anyone](docs/PRE_PILOT_CHECKLIST.md) · [Live test script](docs/LIVE_TEST_SCRIPT.md) · [Deploy](docs/DEPLOYMENT.md) · [Architecture](docs/ARCHITECTURE.md) · [Privacy](docs/PRIVACY_REVIEW.md) · [Hello Minds](docs/HELLO_MINDS.md)

Your AI twin goes on the first date. You read what was said, and two real people decide whether to meet.

## How it works today

1. **You teach your twin.** Tapped answers and short notes. Nothing may be used until you approve it, and nothing may be said on a date until you mark it for dates.
2. **Two twins have coffee.** Eight messages. Everyone is anonymous: illustrated faces and code names. Every line is screened, checked for identifying details, and checked so that nothing about you is made up.
3. **You read it back.** The exact conversation, then a short recap in words. There is no match score.
4. **Two separate choices.** Both share a limited profile, or neither does. Then both open a private text chat, or neither does. Phone numbers and handles are never revealed by the app.

The pilot is free, invite-only, for adults, and each member is approved by an operator. Only café dates can lead to an introduction. It is a website, for phones and computers. There is no app.

## What is not proven

No real member has used it, and the tests use a stand-in for the AI model. Until the live steps in [PRE_PILOT_CHECKLIST.md](docs/PRE_PILOT_CHECKLIST.md) pass, treat it as unproven that twins sound like their owners, that the hosted service and email behave, and that it works on physical phones. Operator approval is not identity verification.

## Tools for judging it

| Command (from `backend/`, with your live settings) | What it tells you |
| --- | --- |
| `python -m app.cli claims-check` | How many invented claims your model catches, on 24 lines with known answers |
| `python -m app.cli rehearse --count 40 --parallel 3 --out rehearsal --price-in 0.5 --price-out 1.5` | 40 dates between 20 made-up people: speed, tokens, cost, and a sheet to review every line |
| `python ../scripts/production_drill.py` | The whole journey in production mode, on a scratch PostgreSQL server with real SMTP |

## Run without Docker

Python 3.12 and Node 24. Commands below assume a POSIX shell; on Windows use WSL or the corresponding virtualenv activation path.

Terminal 1, from the project root:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements-dev.txt
cd frontend
npm ci --ignore-scripts
npm run build
cd ../backend
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Terminal 2:

```bash
. .venv/bin/activate
cd backend
python -m app.worker
```

Both processes must use the same working directory and `DATABASE_URL`. The frontend build is served by the API at http://localhost:8000.

For hot reload, run the API with `APP_ORIGIN=http://localhost:5173`, then run `npm run dev` inside `frontend`. Vite proxies `/api` to port 8000. Use the same hostname consistently; `127.0.0.1` and `localhost` have different cookie/origin boundaries.

## Verify

```bash
cd backend
python -m pytest -q
cd ../frontend
npm ci --ignore-scripts
npm run build
```

To format frontend/docs, `npm ci --ignore-scripts` at the root, then `npm run format`. Backend is formatted with Ruff (`pip install ruff`, then `ruff format backend scripts`). Python dependencies are pinned in `backend/requirements.txt`, and the test runner in `backend/requirements-dev.txt`; frontend dependencies resolve from `frontend/package-lock.json`.

## Live mode

Copy `.env.example` to `.env`, set the domain, HTTPS origin, database password, SMTP delivery, model name and provider key. Use a fresh live database; do not reuse the demo volume. Generate one-use invitations with `python -m app.cli invite --count N` inside the API container; register and verify the operator's email before using `promote`.

```bash
docker compose -f compose.production.yaml up --build -d
```

Point the domain at your host, open ports 80/443 and use a domain you control. Caddy handles TLS. Production refuses to start with demo mode enabled, a non-HTTPS origin or missing model configuration. See the deployment document for operator creation, provider requirements, data handling and the launch checklist.

## API and source layout

API documentation is at `/api/docs` in development; OpenAPI is at `/api/openapi.json`. Cookies authenticate requests and the returned `csrf` value must be included as `X-CSRF-Token` on authenticated mutations. Model keys never enter the frontend bundle.

```text
backend/app/       API, data models, security, agent adapter, worker, seed and CLI
backend/tests/     API/consent/memory/provider regression tests
frontend/src/      App, Three.js world, API client, voice capture and responsive styles
docs/              Architecture, deployment, pilot rules, privacy, live tests, release notes
compose.yaml       Local fictional demo (SQLite)
compose.production.yaml  TLS + API + worker + PostgreSQL
.github/workflows/ci.yml  Tests, frontend compilation and Docker image build
```

Project-owned source is supplied for your team's use and modification. Third-party packages keep their upstream licenses. Complete your dependency and legal review before release; the repository does not claim trademark availability for “Soulplex.”

## Privacy of memories

An answer or a noticed detail is private until its owner approves it. Rewording, hiding or deleting something a date used closes that date for good. Withdrawing consent, a suspension or a block closes it too. What a twin says never becomes a memory, and nothing trains a model.

## The world

Ten floating islands in Three.js, one for each kind of date, with two or three spots each. Each type is defined once in `backend/app/date_types.py`; `scripts/gen_date_types.py` regenerates the frontend copies. Phones without 3D see a still picture. Visitors can watch dates without an account, but read one only when both members turned that on.

Release notes and [QA.md](docs/QA.md) describe the version they are dated for. For anything else, the code and the documents linked at the top are current.
